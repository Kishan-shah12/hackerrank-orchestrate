"""ProviderManager: explicit per-task routing with zero silent fallback."""

from __future__ import annotations

from typing import Optional

from .base import AIProvider, ProviderUnavailableError
from .gemini_provider import GeminiProvider
from .macos_vision_provider import MacOSVisionProvider
from .ollama_provider import OllamaProvider
from .routing import RoutingConfig, TaskType


class ProviderManager:
    """Resolves the exact configured AIProvider per TaskType without silent fallback."""

    def __init__(
        self,
        routing: Optional[RoutingConfig] = None,
        ollama_provider: Optional[OllamaProvider] = None,
        gemini_provider: Optional[GeminiProvider] = None,
        macos_vision_provider: Optional[MacOSVisionProvider] = None,
    ) -> None:
        self.routing = routing or RoutingConfig.from_env()
        self._ollama = ollama_provider
        self._gemini = gemini_provider
        self._macos_vision = macos_vision_provider

    def get_ollama(self) -> OllamaProvider:
        if self._ollama is None:
            self._ollama = OllamaProvider()
        return self._ollama

    def get_gemini(self) -> GeminiProvider:
        if self._gemini is None:
            self._gemini = GeminiProvider()
        return self._gemini

    def get_macos_vision(self) -> MacOSVisionProvider:
        if self._macos_vision is None:
            self._macos_vision = MacOSVisionProvider(ollama_text_provider=self.get_ollama())
        return self._macos_vision

    def get_provider(self, task: TaskType) -> AIProvider:
        name = self.routing.resolve_provider_name(task)
        if name == "ollama":
            return self.get_ollama()
        if name == "gemini":
            return self.get_gemini()
        if name == "macos_vision":
            return self.get_macos_vision()
        raise ProviderUnavailableError(f"Unknown provider {name!r} for task {task.value}.")
