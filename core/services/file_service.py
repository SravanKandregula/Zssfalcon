from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import List, Set

_BLOCKED_FILENAMES: Set[str] = {
    ".env",
    ".env.local",
    ".env.production",
    "id_rsa",
    "id_ed25519",
    "id_dsa",
    "id_ecdsa",
    ".netrc",
    ".npmrc",
    ".pypirc",
    "credentials",
    "credentials.json",
}
_BLOCKED_SUFFIXES: Set[str] = {
    ".pem",
    ".key",
    ".p12",
    ".pfx",
    ".db",
    ".sqlite",
    ".sqlite3",
    ".bak",
}
_BLOCKED_DIR_PARTS: Set[str] = {".ssh", ".aws", ".gnupg", ".kube", ".git"}


class FileSecurityError(Exception):
    """Raised when a file path points to a blocked secret, key, or database."""


@dataclass(frozen=True)
class LoadedTextFile:
    """Validated text file loaded for AI processing."""

    name: str
    resolved_path: Path
    content: str
    chunks: List[str]


class FileService:
    """Secure file validation, symlink resolution, and overlapping text chunking."""

    def __init__(self, max_chunks: int = 5) -> None:
        self.max_chunks = max(1, int(max_chunks))

    def is_sensitive_path(self, path: Path) -> bool:
        """Check both original and symlink-resolved paths against sensitive patterns."""
        candidates = [path]
        try:
            candidates.append(path.resolve())
        except OSError:
            pass

        for candidate in candidates:
            name_lower = candidate.name.lower()
            if name_lower in _BLOCKED_FILENAMES or name_lower.startswith(".env."):
                return True
            if candidate.suffix.lower() in _BLOCKED_SUFFIXES:
                return True
            if any(part.lower() in _BLOCKED_DIR_PARTS for part in candidate.parts):
                return True
        return False

    def chunk_text(
        self,
        text: str,
        chunk_chars: int,
        overlap: int = 200,
    ) -> List[str]:
        """Split large text into bounded chunks along newline boundaries."""
        limit = max(200, int(chunk_chars))
        if len(text) <= limit:
            return [text]

        safe_overlap = min(max(0, overlap), limit // 4)
        chunks: List[str] = []
        start = 0
        length = len(text)

        while start < length:
            end = min(length, start + limit)
            if end < length:
                newline_pos = text.rfind("\n", start + (limit // 2), end)
                if newline_pos > start:
                    end = newline_pos + 1
            chunk = text[start:end].strip()
            if chunk:
                chunks.append(chunk)
            if end >= length:
                break
            start = max(end - safe_overlap, start + 1)

        return chunks

    def load_text_file(
        self,
        raw_path: str,
        chunk_chars: int = 8000,
    ) -> LoadedTextFile:
        """Validate, resolve symlinks, block secrets, read UTF-8 text, and chunk."""
        path = Path(raw_path.strip()).expanduser()
        if not path.exists():
            raise FileNotFoundError(f"File not found: {path}")
        if not path.is_file():
            raise ValueError(f"Not a regular file: {path}")

        if self.is_sensitive_path(path):
            raise FileSecurityError(
                f"Blocked for privacy/security: '{path.name}' appears to be a secret, "
                "key, sensitive directory file, or database and will not be uploaded."
            )

        resolved = path.resolve()
        content = resolved.read_text(encoding="utf-8")
        if not content.strip():
            raise ValueError(f"File '{path.name}' is empty.")

        chunks = self.chunk_text(content, chunk_chars=chunk_chars)
        return LoadedTextFile(
            name=path.name,
            resolved_path=resolved,
            content=content,
            chunks=chunks,
        )
