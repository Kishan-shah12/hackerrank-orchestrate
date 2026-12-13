"""Persistent, concurrency-safe local JSON cache keyed by provider, model, prompt, schema, and content."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator, Optional

try:
    import fcntl
except ImportError:  # Windows fallback
    fcntl = None  # type: ignore[assignment]


class PersistentCache:
    """File-backed JSON cache with atomic writes and file locking."""

    def __init__(self, cache_dir: Path) -> None:
        self.cache_dir = cache_dir
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    @contextmanager
    def _locked(self, key: str) -> Iterator[None]:
        lock_path = self.cache_dir / f".{key}.lock"
        with lock_path.open("a+", encoding="utf-8") as lock_fh:
            if fcntl is not None:
                fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                if fcntl is not None:
                    fcntl.flock(lock_fh.fileno(), fcntl.LOCK_UN)

    def _entry_path(self, namespace: str, key: str) -> Path:
        ns_dir = self.cache_dir / namespace
        ns_dir.mkdir(parents=True, exist_ok=True)
        return ns_dir / f"{key}.json"

    @staticmethod
    def hash_bytes_list(
        chunks: list[bytes],
        model_id: str,
        prompt_version: str,
        *,
        provider: str = "gemini",
        schema_version: str = "v1",
    ) -> str:
        h = hashlib.sha256()
        for chunk in chunks:
            h.update(chunk)
            h.update(b"\x00")
        h.update(provider.encode("utf-8"))
        h.update(b"|")
        h.update(model_id.encode("utf-8"))
        h.update(b"|")
        h.update(prompt_version.encode("utf-8"))
        h.update(b"|")
        h.update(schema_version.encode("utf-8"))
        return h.hexdigest()

    @staticmethod
    def hash_text(
        text: str,
        model_id: str,
        prompt_version: str,
        *,
        provider: str = "gemini",
        schema_version: str = "v1",
    ) -> str:
        h = hashlib.sha256()
        h.update(text.encode("utf-8"))
        h.update(b"|")
        h.update(provider.encode("utf-8"))
        h.update(b"|")
        h.update(model_id.encode("utf-8"))
        h.update(b"|")
        h.update(prompt_version.encode("utf-8"))
        h.update(b"|")
        h.update(schema_version.encode("utf-8"))
        return h.hexdigest()

    def get(self, namespace: str, key: str) -> Optional[dict[str, Any]]:
        path = self._entry_path(namespace, key)
        if not path.exists():
            return None
        with self._locked(f"{namespace}_{key}"):
            if not path.exists():
                return None
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(data, dict) and data.get("_cache_ok") is True:
                    return data.get("payload")
                return None
            except Exception:
                return None

    def set(self, namespace: str, key: str, payload: dict[str, Any]) -> None:
        """Persist a successful analysis payload atomically. Never call for errors."""
        path = self._entry_path(namespace, key)
        wrapper = {"_cache_ok": True, "payload": payload}
        raw = json.dumps(wrapper, indent=2, ensure_ascii=False)
        with self._locked(f"{namespace}_{key}"):
            fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=".tmp_", suffix=".json")
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as tmp_fh:
                    tmp_fh.write(raw)
                os.replace(tmp_name, path)
            except Exception:
                if os.path.exists(tmp_name):
                    os.unlink(tmp_name)
                raise
