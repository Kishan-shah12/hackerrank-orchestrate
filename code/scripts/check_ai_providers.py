"""Check local Ollama and cloud Gemini provider readiness without exposing secrets.

Usage:
    PYTHONPATH=code python3 -m scripts.check_ai_providers
"""

from __future__ import annotations

import json
import sys
from dataclasses import asdict

from campaign_pilot.ai.providers.provider_manager import ProviderManager
from campaign_pilot.ai.providers.routing import RoutingConfig


def main() -> int:
    routing = RoutingConfig.from_env()
    pm = ProviderManager(routing=routing)

    ollama_health = pm.get_ollama().health_check()
    gemini_health = pm.get_gemini().health_check()

    report = {
        "configured_mode": routing.mode.value,
        "allow_cloud_data": routing.allow_cloud_data,
        "task_routing": {k.value: v for k, v in routing.task_providers.items()},
        "providers": {
            "ollama": asdict(ollama_health),
            "gemini": asdict(gemini_health),
        },
    }
    sys.stdout.write(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
