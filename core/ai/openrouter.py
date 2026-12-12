from __future__ import annotations

import json
import socket
import time
from typing import Any, Dict, Iterator, List, Optional, Sequence, Tuple
import urllib.error
import urllib.request

from config import settings
from core.ai.types import (
    AIError,
    AIRequestError,
    AIResponse,
    ChatMessage,
    ChatRole,
    DEFAULT_SYSTEM_PROMPT,
    LimitExceededError,
    MissingAPIKeyError,
    PaidModelBlockedError,
    QuotaExceededError,
    StreamChunk,
    TaskLimitExceededError,
    is_free_model,
)
from core.logger import get_logger

logger = get_logger("ai.openrouter")

_CREDIT_KEYWORDS = (
    "credit",
    "quota",
    "rate limit",
    "too many requests",
    "insufficient",
    "limit exceeded",
    "usage limit",
)
_TASK_SIZE_KEYWORDS = (
    "context length",
    "maximum context",
    "too many tokens",
    "max tokens",
    "token limit",
    "payload too large",
    "too large",
    "exceeds the limit",
)
_RETRYABLE_STATUS_CODES = {429, 502, 503, 504}


def _extract_error_detail(body: str) -> str:
    """Extract a safe error message from an OpenRouter JSON error payload."""
    try:
        parsed = json.loads(body)
        if isinstance(parsed, dict):
            error_obj = parsed.get("error")
            if isinstance(error_obj, dict):
                message = error_obj.get("message")
                if isinstance(message, str) and message.strip():
                    return message.strip()
    except (ValueError, TypeError):
        pass
    return ""


def _classify_http_error(code: int, detail: str) -> AIError:
    """Map an OpenRouter HTTP error status and detail into a safe AIError."""
    detail_lower = detail.lower()
    suffix = f" ({detail})" if detail else ""

    if code in (402, 429) or (
        code in (400, 403) and any(kw in detail_lower for kw in _CREDIT_KEYWORDS)
    ):
        logger.warning("OpenRouter free credits/quota limit reached (HTTP %s)", code)
        return QuotaExceededError(
            "Limit exceeded: Free credits, quota, or rate limits are exhausted. "
            "ZSSFALCON will not switch to a paid model. Please wait or try again later."
            + suffix
        )

    if code == 413 or (
        code == 400 and any(kw in detail_lower for kw in _TASK_SIZE_KEYWORDS)
    ):
        logger.warning("OpenRouter task/context size limit exceeded (HTTP %s)", code)
        return TaskLimitExceededError(
            "Limit exceeded: The task or conversation exceeds the free model's "
            "context limit. Please shorten your prompt, break it into smaller steps, "
            "or run '/clear' in chat." + suffix
        )

    if code in (401, 403):
        logger.error("OpenRouter authentication failed (HTTP %s)", code)
        return AIRequestError(
            "OpenRouter authentication failed. Verify OPENROUTER_API_KEY in your .env file."
        )

    logger.error("OpenRouter HTTP error %s", code)
    return AIRequestError(
        f"OpenRouter request failed (HTTP {code})." + (f" {detail}" if detail else "")
    )


def _is_timeout_error(exc: BaseException) -> bool:
    """Return True if an exception or its URLError reason represents a timeout."""
    if isinstance(exc, (socket.timeout, TimeoutError)):
        return True
    reason = getattr(exc, "reason", None)
    if isinstance(reason, (socket.timeout, TimeoutError)):
        return True
    return "timed out" in str(exc).lower()


class OpenRouterClient:
    """Zero-dependency OpenRouter client enforcing strict free-model usage."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        model: Optional[str] = None,
        base_url: Optional[str] = None,
        timeout: Optional[int] = None,
        max_input_chars: Optional[int] = None,
        max_retries: int = 1,
        retry_delay: float = 0.4,
    ) -> None:
        self.api_key = (
            settings.OPENROUTER_API_KEY if api_key is None else api_key
        ).strip()
        self.model = (
            settings.OPENROUTER_MODEL if model is None else model
        ).strip() or settings.DEFAULT_OPENROUTER_MODEL
        self.base_url = (
            settings.OPENROUTER_BASE_URL if base_url is None else base_url
        ).strip()
        self.timeout = settings.OPENROUTER_TIMEOUT if timeout is None else timeout
        self.max_input_chars = (
            settings.OPENROUTER_MAX_INPUT_CHARS
            if max_input_chars is None
            else max_input_chars
        )
        self.max_retries = max(0, int(max_retries))
        self.retry_delay = max(0.0, float(retry_delay))

    @property
    def provider_name(self) -> str:
        """Return canonical provider name."""
        return "openrouter"

    @property
    def active_model(self) -> str:
        """Return configured free model identifier."""
        return self.model

    def _prepare_request(
        self,
        messages: Sequence[ChatMessage],
        model: Optional[str],
        system_prompt: Optional[str],
        stream: bool,
    ) -> Tuple[str, urllib.request.Request]:
        target_model = (model if model is not None else self.model).strip()
        if not is_free_model(target_model):
            logger.warning("Blocked non-free model request: %s", target_model or "<empty>")
            raise PaidModelBlockedError(
                f"Model '{target_model}' is blocked by ZSSFALCON's free-only policy. "
                "Use 'openrouter/free' or a model ending with ':free'."
            )

        if not self.api_key:
            logger.warning("AI request skipped: OPENROUTER_API_KEY is not set")
            raise MissingAPIKeyError(
                "OPENROUTER_API_KEY is not configured. Run 'setup' inside ZSSFALCON "
                "or add OPENROUTER_API_KEY to your .env file."
            )

        system_chars = len(system_prompt) if system_prompt else 0
        total_chars = system_chars + sum(len(msg["content"]) for msg in messages)
        if total_chars > self.max_input_chars:
            logger.warning(
                "Blocked oversized AI task (%d chars > %d limit)",
                total_chars,
                self.max_input_chars,
            )
            raise TaskLimitExceededError(
                f"Limit exceeded: Task is too large ({total_chars} characters; "
                f"limit is {self.max_input_chars}). Please break it into smaller "
                "steps, shorten the prompt, or run '/clear' in chat."
            )

        payload_messages: List[ChatMessage] = []
        if system_prompt:
            payload_messages.append({"role": "system", "content": system_prompt})
        payload_messages.extend(
            {"role": msg["role"], "content": msg["content"]} for msg in messages
        )

        payload: Dict[str, object] = {
            "model": target_model,
            "messages": payload_messages,
        }
        if stream:
            payload["stream"] = True

        body = json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(
            self.base_url,
            data=body,
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
                "X-Title": settings.APP_NAME,
            },
            method="POST",
        )
        return (target_model, request)

    def _open_with_retry(self, request: urllib.request.Request) -> Any:
        """Open an HTTP request with bounded retry on transient 429/5xx responses."""
        attempts = self.max_retries + 1
        for attempt in range(attempts):
            try:
                return urllib.request.urlopen(request, timeout=self.timeout)
            except urllib.error.HTTPError as exc:
                error_body = ""
                try:
                    error_body = exc.read().decode("utf-8", errors="replace")
                except Exception:
                    pass
                detail = _extract_error_detail(error_body)
                if exc.code in _RETRYABLE_STATUS_CODES and attempt + 1 < attempts:
                    logger.warning(
                        "Transient OpenRouter HTTP %s; retrying (%d/%d)",
                        exc.code,
                        attempt + 1,
                        self.max_retries,
                    )
                    if self.retry_delay > 0:
                        time.sleep(self.retry_delay * (attempt + 1))
                    continue
                raise _classify_http_error(exc.code, detail) from exc
            except urllib.error.URLError as exc:
                if _is_timeout_error(exc):
                    logger.warning("OpenRouter request timed out after %ss", self.timeout)
                    raise TaskLimitExceededError(
                        f"Limit exceeded: Request timed out after {self.timeout}s. "
                        "Try breaking the task into smaller parts."
                    ) from exc
                logger.error("OpenRouter network error: %s", exc.reason)
                raise AIRequestError(
                    f"Network error while contacting OpenRouter: {exc.reason}"
                ) from exc
            except OSError as exc:
                if _is_timeout_error(exc):
                    logger.warning("OpenRouter request timed out after %ss", self.timeout)
                    raise TaskLimitExceededError(
                        f"Limit exceeded: Request timed out after {self.timeout}s. "
                        "Try breaking the task into smaller parts."
                    ) from exc
                logger.error("OpenRouter request I/O error: %s", exc)
                raise AIRequestError(f"Request failed: {exc}") from exc

        raise AIRequestError("OpenRouter request failed after retries.")

    def chat(
        self,
        messages: Sequence[ChatMessage],
        model: Optional[str] = None,
        system_prompt: Optional[str] = DEFAULT_SYSTEM_PROMPT,
    ) -> AIResponse:
        """Send a chat completion request strictly to a free OpenRouter model."""
        target_model, request = self._prepare_request(
            messages,
            model=model,
            system_prompt=system_prompt,
            stream=False,
        )
        logger.info("Sending AI request using free model '%s'", target_model)
        response_cm = self._open_with_retry(request)
        with response_cm as response:
            raw_response = response.read().decode("utf-8")

        try:
            data = json.loads(raw_response)
            first_choice = data["choices"][0]
            content = first_choice["message"]["content"]
            if not isinstance(content, str) or not content.strip():
                raise ValueError("Empty assistant content")
            used_model = data.get("model") if isinstance(data.get("model"), str) else target_model
            truncated = first_choice.get("finish_reason") == "length"
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            logger.error("Invalid OpenRouter JSON response: %s", exc)
            raise AIRequestError("Received an unexpected response format from OpenRouter.") from exc

        logger.info("Received AI response from model '%s'", used_model)
        return AIResponse(
            content=content.strip(),
            model=used_model,
            truncated=truncated,
            provider=self.provider_name,
        )

    def stream_chat(
        self,
        messages: Sequence[ChatMessage],
        model: Optional[str] = None,
        system_prompt: Optional[str] = DEFAULT_SYSTEM_PROMPT,
    ) -> Iterator[StreamChunk]:
        """Stream SSE chat completion chunks strictly from a free OpenRouter model."""
        target_model, request = self._prepare_request(
            messages,
            model=model,
            system_prompt=system_prompt,
            stream=True,
        )
        logger.info("Streaming AI request using free model '%s'", target_model)
        response_cm = self._open_with_retry(request)
        used_model = target_model
        truncated = False
        emitted_any = False

        with response_cm as response:
            for raw_line in response:
                line = raw_line.decode("utf-8", errors="replace").strip()
                if not line or line.startswith(":"):
                    continue
                if line.startswith("{"):
                    # Fallback if server returned non-SSE JSON body
                    data = json.loads(line)
                    choice = data["choices"][0]
                    text = choice["message"]["content"]
                    if isinstance(text, str) and text.strip():
                        used_model = data.get("model") if isinstance(data.get("model"), str) else used_model
                        emitted_any = True
                        yield StreamChunk(
                            delta=text.strip(),
                            model=used_model,
                            done=True,
                            truncated=(choice.get("finish_reason") == "length"),
                        )
                    return

                if not line.startswith("data:"):
                    continue
                payload_str = line[5:].strip()
                if payload_str == "[DONE]":
                    break

                try:
                    event = json.loads(payload_str)
                except ValueError:
                    continue

                if isinstance(event.get("model"), str):
                    used_model = event["model"]
                choices = event.get("choices")
                if not isinstance(choices, list) or not choices:
                    continue
                first_choice = choices[0]
                if first_choice.get("finish_reason") == "length":
                    truncated = True
                delta_obj = first_choice.get("delta") or {}
                delta_text = delta_obj.get("content")
                if isinstance(delta_text, str) and delta_text:
                    emitted_any = True
                    yield StreamChunk(
                        delta=delta_text,
                        model=used_model,
                        done=False,
                        truncated=truncated,
                    )

            if not emitted_any and hasattr(response, "read"):
                raw_fallback = response.read()
                if isinstance(raw_fallback, bytes):
                    raw_fallback = raw_fallback.decode("utf-8", errors="replace")
                if isinstance(raw_fallback, str) and raw_fallback.strip().startswith("{"):
                    data = json.loads(raw_fallback)
                    choice = data["choices"][0]
                    text = choice["message"]["content"]
                    if isinstance(text, str) and text.strip():
                        used_model = (
                            data.get("model") if isinstance(data.get("model"), str) else used_model
                        )
                        emitted_any = True
                        yield StreamChunk(
                            delta=text.strip(),
                            model=used_model,
                            done=True,
                            truncated=(choice.get("finish_reason") == "length"),
                        )
                        return

        if not emitted_any:
            raise AIRequestError("Received an empty streaming response from OpenRouter.")
        yield StreamChunk(delta="", model=used_model, done=True, truncated=truncated)


OpenRouterProvider = OpenRouterClient

__all__ = [
    "AIError",
    "AIRequestError",
    "AIResponse",
    "ChatMessage",
    "ChatRole",
    "DEFAULT_SYSTEM_PROMPT",
    "LimitExceededError",
    "MissingAPIKeyError",
    "OpenRouterClient",
    "OpenRouterProvider",
    "PaidModelBlockedError",
    "QuotaExceededError",
    "StreamChunk",
    "TaskLimitExceededError",
    "is_free_model",
]
