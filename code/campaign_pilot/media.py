"""Safe creative media path resolution and metadata inspection (no AI API calls)."""

from __future__ import annotations

from pathlib import Path

from .config import DEFAULT_PATHS, DatasetPaths
from .models import CreativeAsset

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".svg"}
VIDEO_EXTS = {".mp4", ".mov", ".webm", ".mkv", ".avi", ".m4v"}


def resolve_ad_media(
    ad_id: str,
    media_path: str | None,
    paths: DatasetPaths | None = None,
) -> list[CreativeAsset]:
    """
    Resolve `ads.media_path` relative to `dataset/`.

    - Splits newline-separated carousel paths.
    - Prevents path traversal outside `dataset/`.
    - Checks file existence and collects extension and byte size.
    """
    if media_path is None or media_path.strip() == "":
        return []

    p = paths or DEFAULT_PATHS
    dataset_root = p.dataset_dir.resolve()
    parts = [line.strip() for line in media_path.splitlines() if line.strip()]
    is_carousel = len(parts) > 1
    assets: list[CreativeAsset] = []

    for idx, rel in enumerate(parts, start=1):
        ext = Path(rel).suffix.lower()
        candidate = (dataset_root / rel).resolve()
        if not candidate.is_relative_to(dataset_root):
            assets.append(
                CreativeAsset(
                    source_table="ads",
                    primary_key=ad_id,
                    ad_id=ad_id,
                    relative_path=rel,
                    resolved_path=None,
                    exists=False,
                    media_type="missing",
                    extension=ext,
                    size_bytes=None,
                    is_carousel_item=is_carousel,
                    carousel_index=idx if is_carousel else None,
                    error=f"Path escapes dataset directory: {rel}",
                )
            )
            continue

        if not candidate.exists() or not candidate.is_file():
            assets.append(
                CreativeAsset(
                    source_table="ads",
                    primary_key=ad_id,
                    ad_id=ad_id,
                    relative_path=rel,
                    resolved_path=str(candidate),
                    exists=False,
                    media_type="missing",
                    extension=ext,
                    size_bytes=None,
                    is_carousel_item=is_carousel,
                    carousel_index=idx if is_carousel else None,
                    error=f"Referenced media file does not exist: {rel}",
                )
            )
            continue

        if ext in IMAGE_EXTS:
            mtype = "image"
        elif ext in VIDEO_EXTS:
            mtype = "video"
        else:
            mtype = "other"

        assets.append(
            CreativeAsset(
                source_table="ads",
                primary_key=ad_id,
                ad_id=ad_id,
                relative_path=rel,
                resolved_path=str(candidate),
                exists=True,
                media_type=mtype,
                extension=ext,
                size_bytes=candidate.stat().st_size,
                is_carousel_item=is_carousel,
                carousel_index=idx if is_carousel else None,
                error=None,
            )
        )

    return assets
