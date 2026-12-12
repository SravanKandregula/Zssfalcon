from __future__ import annotations

import json
import socket
from typing import Iterator, List, Optional, Sequence
import urllib.error
import urllib.request

from config import settings
from core.ai.types import (
    AIRequestError,
    AIResponse,
    ChatMessage,
    DEFAULT_SYSTEM_PROMPT,
    StreamChunk,
    TaskLimitExceededError,
)
from core.logger import get_logger

logger = get_logger("ai.ollama")


class OllamaProvider:
    """Optional local inference client talking to a local Ollama server."""

    def __init__(
        self,
        base_url: Optional[str] = None,
        model: Optional[str] = None,
        timeout: Optional[int] = None,
    ) -> None:
        self.base_url = (
            settings.OLLAMA_BASE_URL if base_url is None else base_url
        ).strip().rstrip("/")
        self.model = (
            settings.OLLAMA_MODEL if model is None else model
        ).strip() or "llama3.2"
        self.timeout = settings.OLLAMA_TIMEOUT if timeout is None else timeout

    @property
    def provider_name(self) -> str:
        """Return canonical provider name."""
        return "ollama"

    @property
    def active_model(self) -> str:
        """Return configured local Ollama model."""
        return self.model

    def _build_request(
        self,
        messages: Sequence[ChatMessage],
        model: Optional[str],
        system_prompt: Optional[str],
        stream: bool,
    ) -> tuple[str, urllib.request.Request]:
        target_model = (model if model is not None else self.model).strip()
        payload_messages: List[ChatMessage] = []
        if system_prompt:
            payload_messages.append({"role": "system", "content": system_prompt})
        payload_messages.extend(
            {"role": msg["role"], "content": msg["content"]} for msg in messages
        )
        body = json.dumps(
            {
                "model": target_model,
                "messages": payload_messages,
                "stream": stream,
            }
        ).encode("utf-8")
        request = urllib.request.Request(
            f"{self.base_url}/api/chat",
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        return (target_model, request)

    def chat(
        self,
        messages: Sequence[ChatMessage],
        model: Optional[str] = None,
        system_prompt: Optional[str] = DEFAULT_SYSTEM_PROMPT,
    ) -> AIResponse:
        """Send a non-streaming request to a local Ollama server."""
        target_model, request = self._build_request(messages, model, system_prompt, stream=False)
        logger.info("Sending local Ollama request using model '%s'", target_model)
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                raw = response.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            raise AIRequestError(f"Ollama request failed (HTTP {exc.code}).") from exc
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, (socket.timeout, TimeoutError)):
                raise TaskLimitExceededError(
                    f"Limit exceeded: Local Ollama request timed out after {self.timeout}s."
                ) from exc
            raise AIRequestError(
                f"Ollama is unavailable at {self.base_url}. Start Ollama or set AI_PROVIDER=openrouter."
            ) from exc
        except OSError as exc:
            if isinstance(exc, (socket.timeout, TimeoutError)):
                raise TaskLimitExceededError(
                    f"Limit exceeded: Local Ollama request timed out after {self.timeout}s."
                ) from exc
            raise AIRequestError(f"Ollama request failed: {exc}") from exc

        try:
            data = json.loads(raw)
            content = data["message"]["content"]
            if not isinstance(content, str) or not content.strip():
                raise ValueError("Empty response")
            used_model = data.get("model") if isinstance(data.get("model"), str) else target_model
        except (ValueError, KeyError, TypeError) as exc:
            raise AIRequestError("Received an unexpected response format from Ollama.") from exc

        return AIResponse(
            content=content.strip(),
            model=used_model,
            truncated=False,
            provider=self.provider_name,
        )

    def stream_chat(
        self,
        messages: Sequence[ChatMessage],
        model: Optional[str] = None,
        system_prompt: Optional[str] = DEFAULT_SYSTEM_PROMPT,
    ) -> Iterator[StreamChunk]:
        """Stream NDJSON response chunks from a local Ollama server."""
        target_model, request = self._build_request(messages, model, system_prompt, stream=True)
        logger.info("Streaming local Ollama request using model '%s'", target_model)
        try:
            response_cm = urllib.request.urlopen(request, timeout=self.timeout)
        except urllib.error.HTTPError as exc:
            raise AIRequestError(f"Ollama request failed (HTTP {exc.code}).") from exc
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, (socket.timeout, TimeoutError)):
                raise TaskLimitExceededError(
                    f"Limit exceeded: Local Ollama request timed out after {self.timeout}s."
                ) from exc
            raise AIRequestError(
                f"Ollama is unavailable at {self.base_url}. Start Ollama or set AI_PROVIDER=openrouter."
            ) from exc
        except OSError as exc:
            raise AIRequestError(f"Ollama request failed: {exc}") from exc

        used_model = target_model
        emitted = False
        with response_cm as response:
            for raw_line in response:
                line = raw_line.decode("utf-8", errors="replace").strip()
                if not line:
                    continue
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                if isinstance(event.get("model"), str):
                    used_model = event["model"]
                msg_obj = event.get("message") or {}
                delta = msg_obj.get("content")
                done = bool(event.get("done", False))
                if isinstance(delta, str) and delta:
                    emitted = True
                    yield StreamChunk(delta=delta, model=used_model, done=done)
                elif done:
                    break

        if not emitted:
            raise AIRequestError("Received an empty streaming response from Ollama.")
        yield StreamChunk(delta="", model=used_model, done=True)
