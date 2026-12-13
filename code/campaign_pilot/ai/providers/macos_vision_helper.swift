import Foundation
import Vision
import AVFoundation
import CoreGraphics
import ImageIO

struct FrameResult: Codable {
    let timestamp: String
    let ocr_lines: [String]
    let labels: [String]
}

struct MediaInspectionResult: Codable {
    let media_type: String
    let duration_sec: Double?
    let frames: [FrameResult]
}

func analyzeCGImage(_ cgImage: CGImage) -> ([String], [String]) {
    var ocrLines: [String] = []
    var labels: [String] = []

    let textReq = VNRecognizeTextRequest()
    textReq.recognitionLevel = .accurate
    textReq.usesLanguageCorrection = true

    let classReq = VNClassifyImageRequest()

    let handler = VNImageRequestHandler(cgImage: cgImage, options: [:])
    do {
        try handler.perform([textReq, classReq])
        if let obs = textReq.results {
            for item in obs {
                if let top = item.topCandidates(1).first, !top.string.isEmpty {
                    ocrLines.append(top.string)
                }
            }
        }
        if let cObs = classReq.results {
            for item in cObs where item.confidence >= 0.25 {
                labels.append(String(format: "%@ (%.2f)", item.identifier, item.confidence))
                if labels.count >= 8 { break }
            }
        }
    } catch {
        // Return empty arrays on Vision error
    }
    return (ocrLines, labels)
}

func formatTimestamp(_ seconds: Double) -> String {
    let total = max(0, Int(seconds.rounded()))
    return String(format: "%02d:%02d", total / 60, total % 60)
}

let args = CommandLine.arguments
guard args.count >= 3 else {
    fputs("Usage: macos_vision_helper --image|--video <path>\n", stderr)
    exit(2)
}

let mode = args[1]
let path = args[2]
let url = URL(fileURLWithPath: path)

if mode == "--image" {
    guard let src = CGImageSourceCreateWithURL(url as CFURL, nil),
          let cgImg = CGImageSourceCreateImageAtIndex(src, 0, nil) else {
        fputs("Failed to load image: \(path)\n", stderr)
        exit(1)
    }
    let (ocr, lbl) = analyzeCGImage(cgImg)
    let out = MediaInspectionResult(
        media_type: "image",
        duration_sec: nil,
        frames: [FrameResult(timestamp: "00:00", ocr_lines: ocr, labels: lbl)]
    )
    let data = try JSONEncoder().encode(out)
    print(String(data: data, encoding: .utf8)!)
} else if mode == "--video" {
    let asset = AVURLAsset(url: url)
    let dur = CMTimeGetSeconds(asset.duration)
    let safeDur = (dur.isFinite && dur > 0) ? dur : 0.0
    let gen = AVAssetImageGenerator(asset: asset)
    gen.appliesPreferredTrackTransform = true
    gen.requestedTimeToleranceBefore = CMTime(seconds: 0.2, preferredTimescale: 600)
    gen.requestedTimeToleranceAfter = CMTime(seconds: 0.2, preferredTimescale: 600)

    let count = 4
    var times: [Double] = [0.0]
    if safeDur > 0.5 {
        times = (0..<count).map { i in safeDur * Double(i) / Double(count) }
    }
    var frameResults: [FrameResult] = []
    for t in times {
        let cmTime = CMTime(seconds: t, preferredTimescale: 600)
        if let cgImg = try? gen.copyCGImage(at: cmTime, actualTime: nil) {
            let (ocr, lbl) = analyzeCGImage(cgImg)
            frameResults.append(FrameResult(timestamp: formatTimestamp(t), ocr_lines: ocr, labels: lbl))
        }
    }
    let out = MediaInspectionResult(media_type: "video", duration_sec: safeDur, frames: frameResults)
    let data = try JSONEncoder().encode(out)
    print(String(data: data, encoding: .utf8)!)
} else {
    fputs("Unknown mode: \(mode)\n", stderr)
    exit(2)
}
