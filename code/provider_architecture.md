# CampaignPilot AI — Dual-Provider Architecture

## 1. Operating Modes (`AI_MODE`)

| Mode | Behavior | Cloud Data Sent? | `GEMINI_API_KEY` Required? |
| --- | --- | --- | --- |
| `local` (default) | All AI tasks run on local Ollama (`qwen2.5:3b`, `qwen2.5vl:3b`). | **No** | **No** |
| `gemini` | All AI tasks run on Google Gemini via `google-genai`. | Yes | Yes |
| `hybrid` | Per-task routing across Ollama and Gemini. | Only if a task routes to `gemini` and `ALLOW_CLOUD_DATA=true` | Only if a task routes to `gemini` |

### Default Hybrid Routing
- `campaign_reasoning` → `gemini`
- `creative_image` → `ollama`
- `creative_video` → `ollama`
- `experiment_interpretation` → `gemini`

Per-task overrides: `CAMPAIGN_REASONER_PROVIDER`, `CREATIVE_ANALYZER_PROVIDER`, `EXPERIMENT_ANALYZER_PROVIDER` (`ollama` or `gemini`).

---

## 2. Privacy & No-Silent-Fallback Guarantees

- **Explicit Cloud Gate**: Whenever any task in `hybrid` mode routes to `gemini`, `ALLOW_CLOUD_DATA=true` is required; otherwise `PrivacyBlockedError` is raised before any request leaves the machine.
- **No Silent Fallback**: If a selected provider, model, or tool (e.g., `qwen2.5vl:3b` or `ffmpeg`) is unavailable, `ProviderManager` raises an explicit actionable error (`ProviderUnavailableError`, `ProviderConfigError`, or `PrivacyBlockedError`). It never silently substitutes another provider, mocked response, or `--no-ai` fallback.
- **Secret Protection**: `GEMINI_API_KEY` is read exclusively from backend environment/`.env`, redacted in logs, and never sent to Ollama or exposed in frontend routes.

---

## 3. Provider Modules (`code/campaign_pilot/ai/providers/`)

- `base.py` — `AIProvider` interface, `ProviderResponse`, `ProviderUsage`, `ProviderHealth`, and normalized errors.
- `routing.py` — `AIMode`, `TaskType`, `RoutingConfig`, and privacy enforcement.
- `ollama_provider.py` — Local Ollama REST API (`/api/tags`, `/api/chat` with JSON schema `format`), `prompt_eval_count` / `eval_count` tracking, and FFmpeg timestamped frame extraction (`extract_video_frames_ffmpeg`).
- `gemini_provider.py` — Wraps `GeminiClient` (`google-genai==1.14.0`) with Files API video upload reuse.
- `provider_manager.py` — Resolves `TaskType -> AIProvider`.

---

## 4. Caching & Usage Tracking

- **Cache Keys**: Include `provider`, `model_id`, `prompt_version`, `schema_version`, and content hash (`media_sha256` or `evidence_context_hash`). Switching between `ollama` and `gemini` never reuses another provider's cached output.
- **Usage Tracking**: `UsageTracker` records `provider` and `token_unit` (`ollama_eval_counts` vs `gemini_usage_metadata` vs `unavailable`) separately so Ollama eval counters are never conflated with Gemini API token metadata.

---

## 5. Deployment Notes

- **Local Python + Local Ollama**: Run `ollama serve` locally (`http://localhost:11434`), pull `qwen2.5:3b` and `qwen2.5vl:3b`, and install `ffmpeg` for video frame extraction.
- **Server-Side Gemini**: Deploy Python backend with `GEMINI_API_KEY` stored in server environment secrets (`AI_MODE=gemini` or `AI_MODE=hybrid` with `ALLOW_CLOUD_DATA=true`). A cloud server cannot reach `localhost:11434` on a developer's Mac; remote Ollama requires an explicitly reachable `OLLAMA_BASE_URL` over a secured network.
- **Health Check CLI**: `PYTHONPATH=code python3 -m scripts.check_ai_providers`
