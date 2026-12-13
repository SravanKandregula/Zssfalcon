from __future__ import annotations

import json
import os
from pathlib import Path
import sys
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple
from urllib.parse import parse_qs

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from config import settings
from core.ai.ollama_provider import OllamaProvider
from core.ai.openrouter import OpenRouterClient
from core.ai.provider import AIProvider
from core.ai.types import (
    AIError,
    AIRequestError,
    ChatMessage,
    DEFAULT_SYSTEM_PROMPT,
    MissingAPIKeyError,
    PaidModelBlockedError,
    QuotaExceededError,
    TaskLimitExceededError,
    is_free_model,
)
from core.logger import get_logger
from core.services.conversation_service import ConversationService

logger = get_logger("web.api")

PUBLIC_DIR = PROJECT_ROOT / "public"
MAX_BODY_BYTES = 128_000
MAX_HISTORY_ITEMS = 20

_RESPONSE_STYLES: Dict[str, str] = {
    "concise": "Keep responses concise, direct, and easy to scan.",
    "teacher": "Explain concepts step by step with clear beginner-friendly examples.",
    "developer": "Focus on practical technical precision, clean code, and edge cases.",
}

_FREE_MODEL_PRESETS: List[str] = [
    "openrouter/free",
    "meta-llama/llama-3.3-70b-instruct:free",
    "google/gemma-3-27b-it:free",
    "qwen/qwen3-coder:free",
]

WSGIEnviron = Dict[str, Any]
StartResponse = Callable[[str, List[Tuple[str, str]]], Any]

_STATUS_PHRASES: Dict[int, str] = {
    200: "200 OK",
    204: "204 No Content",
    400: "400 Bad Request",
    403: "403 Forbidden",
    404: "404 Not Found",
    405: "405 Method Not Allowed",
    413: "413 Payload Too Large",
    429: "429 Too Many Requests",
    500: "500 Internal Server Error",
    502: "502 Bad Gateway",
    503: "503 Service Unavailable",
}


def _security_headers(content_type: str, no_store: bool = True) -> List[Tuple[str, str]]:
    headers: List[Tuple[str, str]] = [
        ("Content-Type", content_type),
        ("X-Content-Type-Options", "nosniff"),
        ("X-Frame-Options", "DENY"),
        ("Referrer-Policy", "strict-origin-when-cross-origin"),
    ]
    if no_store:
        headers.append(("Cache-Control", "no-store"))
    return headers


def _json_response(
    start_response: StartResponse,
    status_code: int,
    payload: Dict[str, Any],
) -> List[bytes]:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    status_text = _STATUS_PHRASES.get(status_code, f"{status_code} OK")
    headers = _security_headers("application/json; charset=utf-8", no_store=True)
    headers.append(("Content-Length", str(len(body))))
    start_response(status_text, headers)
    return [body]


def _file_response(
    start_response: StartResponse,
    file_path: Path,
    content_type: str,
    cache_control: str = "no-cache",
) -> Optional[List[bytes]]:
    try:
        data = file_path.read_bytes()
    except OSError:
        return None
    headers = _security_headers(content_type, no_store=False)
    headers.append(("Cache-Control", cache_control))
    headers.append(("Content-Length", str(len(data))))
    start_response("200 OK", headers)
    return [data]


def _resolve_route_path(environ: WSGIEnviron) -> str:
    query = parse_qs(environ.get("QUERY_STRING", ""))
    if "route" in query and query["route"]:
        raw_route = query["route"][0].strip().lstrip("/")
        return f"/api/{raw_route}" if raw_route else "/api"

    raw_path = str(environ.get("PATH_INFO", "/") or "/")
    cleaned = "/" + raw_path.strip("/")
    return "/" if cleaned == "/" else cleaned


def _read_json_body(environ: WSGIEnviron) -> Tuple[Optional[Dict[str, Any]], Optional[Tuple[int, str]]]:
    raw_len = str(environ.get("CONTENT_LENGTH", "") or "").strip()
    content_length = 0
    if raw_len:
        try:
            content_length = int(raw_len)
        except ValueError:
            return (None, (400, "Invalid Content-Length header."))
        if content_length < 0:
            return (None, (400, "Invalid Content-Length header."))
        if content_length > MAX_BODY_BYTES:
            return (
                None,
                (
                    413,
                    f"Limit exceeded: Request body exceeds maximum size of {MAX_BODY_BYTES} bytes.",
                ),
            )

    wsgi_input = environ.get("wsgi.input")
    if wsgi_input is None:
        return (None, (400, "Missing request body."))

    raw_bytes = wsgi_input.read(content_length) if content_length else wsgi_input.read(MAX_BODY_BYTES + 1)
    if len(raw_bytes) > MAX_BODY_BYTES:
        return (
            None,
            (
                413,
                f"Limit exceeded: Request body exceeds maximum size of {MAX_BODY_BYTES} bytes.",
            ),
        )
    if not raw_bytes:
        return (None, (400, "Request body must be a non-empty JSON object."))

    try:
        parsed = json.loads(raw_bytes.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return (None, (400, "Invalid JSON payload."))

    if not isinstance(parsed, dict):
        return (None, (400, "JSON body must be an object."))

    return (parsed, None)


def _sanitize_history(raw_history: Any) -> List[ChatMessage]:
    if not isinstance(raw_history, list):
        return []
    cleaned: List[ChatMessage] = []
    for entry in raw_history[-MAX_HISTORY_ITEMS:]:
        if not isinstance(entry, dict):
            continue
        role = entry.get("role")
        content = entry.get("content")
        if role not in ("user", "assistant"):
            continue
        if not isinstance(content, str) or not content.strip():
            continue
        cleaned.append({"role": role, "content": content.strip()})
    return cleaned


def _build_web_system_prompt(response_style: str) -> str:
    style_key = response_style.strip().lower()
    style_note = _RESPONSE_STYLES.get(style_key, _RESPONSE_STYLES["concise"])
    return (
        f"{DEFAULT_SYSTEM_PROMPT} "
        "You are currently assisting the user through the ZSSFALCON web interface. "
        f"{style_note}"
    )


def _build_web_provider(model: Optional[str]) -> AIProvider:
    if settings.AI_PROVIDER == "ollama":
        return OllamaProvider(model=model)
    return OpenRouterClient(model=model)


def _status_payload() -> Dict[str, Any]:
    active_model = (
        settings.OLLAMA_MODEL
        if settings.AI_PROVIDER == "ollama"
        else settings.OPENROUTER_MODEL
    )
    free_allowed = True if settings.AI_PROVIDER == "ollama" else is_free_model(active_model)
    return {
        "appName": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "tagline": "Your Intelligence. Your Terminal.",
        "provider": settings.AI_PROVIDER,
        "model": active_model,
        "freeOnly": settings.AI_PROVIDER == "openrouter",
        "freePolicyAllowed": free_allowed,
        "freeModels": list(_FREE_MODEL_PRESETS),
        "apiKeyConfigured": bool(settings.OPENROUTER_API_KEY),
        "maxInputChars": settings.OPENROUTER_MAX_INPUT_CHARS,
        "maxContextTokens": settings.MAX_CONTEXT_TOKENS,
        "timeoutSeconds": settings.OPENROUTER_TIMEOUT,
        "persistence": "stateless-browser-session",
        "environment": "vercel" if (os.getenv("VERCEL") or os.getenv("VERCEL_ENV")) else "local",
    }


def _handle_chat(environ: WSGIEnviron, start_response: StartResponse) -> List[bytes]:
    payload, parse_err = _read_json_body(environ)
    if parse_err is not None or payload is None:
        status_code, msg = parse_err if parse_err is not None else (400, "Invalid request.")
        return _json_response(
            start_response,
            status_code,
            {"error": msg, "code": "INVALID_REQUEST"},
        )

    raw_message = payload.get("message")
    message = raw_message.strip() if isinstance(raw_message, str) else ""
    if not message:
        return _json_response(
            start_response,
            400,
            {"error": "Field 'message' must be a non-empty string.", "code": "EMPTY_MESSAGE"},
        )

    raw_model = payload.get("model")
    selected_model = (
        raw_model.strip()
        if isinstance(raw_model, str) and raw_model.strip()
        else None
    )
    if selected_model is not None and settings.AI_PROVIDER == "openrouter" and not is_free_model(selected_model):
        return _json_response(
            start_response,
            403,
            {
                "error": (
                    f"Model '{selected_model}' is blocked by ZSSFALCON's free-only policy. "
                    "Use 'openrouter/free' or a model ending with ':free'."
                ),
                "code": "PAID_MODEL_BLOCKED",
            },
        )

    raw_style = payload.get("responseStyle")
    response_style = raw_style if isinstance(raw_style, str) else "concise"
    system_prompt = _build_web_system_prompt(response_style)

    history = _sanitize_history(payload.get("history"))
    messages: List[ChatMessage] = list(history)
    messages.append({"role": "user", "content": message})

    trimmed = ConversationService().trim_messages_to_budget(
        messages,
        max_tokens=settings.MAX_CONTEXT_TOKENS,
        system_prompt=system_prompt,
    )

    try:
        provider = _build_web_provider(selected_model)
        ai_response = provider.chat(trimmed, model=selected_model, system_prompt=system_prompt)
    except MissingAPIKeyError as exc:
        logger.warning("Web chat rejected: API key missing")
        return _json_response(
            start_response,
            503,
            {
                "error": (
                    "OPENROUTER_API_KEY is not configured on the server. "
                    "Set OPENROUTER_API_KEY in Vercel Environment Variables (or local .env)."
                ),
                "code": "MISSING_API_KEY",
            },
        )
    except PaidModelBlockedError as exc:
        return _json_response(
            start_response,
            403,
            {"error": str(exc), "code": "PAID_MODEL_BLOCKED"},
        )
    except QuotaExceededError as exc:
        return _json_response(
            start_response,
            429,
            {"error": str(exc), "code": "QUOTA_EXCEEDED"},
        )
    except TaskLimitExceededError as exc:
        return _json_response(
            start_response,
            413,
            {"error": str(exc), "code": "LIMIT_EXCEEDED"},
        )
    except (AIRequestError, AIError) as exc:
        return _json_response(
            start_response,
            502,
            {"error": str(exc), "code": "AI_REQUEST_FAILED"},
        )
    except Exception as exc:
        logger.exception("Unexpected error in /api/chat: %s", exc)
        return _json_response(
            start_response,
            500,
            {"error": "Unexpected internal error while generating reply.", "code": "INTERNAL_ERROR"},
        )

    return _json_response(
        start_response,
        200,
        {
            "reply": ai_response.content,
            "model": ai_response.model,
            "provider": ai_response.provider,
            "truncated": ai_response.truncated,
        },
    )


def app(environ: WSGIEnviron, start_response: StartResponse) -> Iterable[bytes]:
    """WSGI entrypoint for Vercel Serverless Functions and local HTTP testing."""
    method = str(environ.get("REQUEST_METHOD", "GET")).upper()
    path = _resolve_route_path(environ)

    if method == "OPTIONS" and path.startswith("/api"):
        headers = _security_headers("text/plain; charset=utf-8", no_store=True)
        headers.append(("Allow", "GET, POST, OPTIONS"))
        start_response("204 No Content", headers)
        return [b""]

    if path == "/api/health":
        if method != "GET":
            return _json_response(
                start_response,
                405,
                {"error": "Method not allowed. Use GET.", "code": "METHOD_NOT_ALLOWED"},
            )
        return _json_response(
            start_response,
            200,
            {
                "status": "ok",
                "service": "zssfalcon",
                "version": settings.APP_VERSION,
                "runtime": "python-wsgi",
                "environment": "vercel" if (os.getenv("VERCEL") or os.getenv("VERCEL_ENV")) else "local",
            },
        )

    if path == "/api/status":
        if method != "GET":
            return _json_response(
                start_response,
                405,
                {"error": "Method not allowed. Use GET.", "code": "METHOD_NOT_ALLOWED"},
            )
        return _json_response(start_response, 200, _status_payload())

    if path == "/api/chat":
        if method != "POST":
            return _json_response(
                start_response,
                405,
                {"error": "Method not allowed. Use POST.", "code": "METHOD_NOT_ALLOWED"},
            )
        return _handle_chat(environ, start_response)

    if path in ("/", "/index.html") and method == "GET":
        served = _file_response(
            start_response,
            PUBLIC_DIR / "index.html",
            "text/html; charset=utf-8",
            cache_control="no-cache",
        )
        if served is not None:
            return served

    if path in ("/zssfalcon-logo.png", "/favicon.ico", "/favicon.png") and method == "GET":
        served = _file_response(
            start_response,
            PUBLIC_DIR / "zssfalcon-logo.png",
            "image/png",
            cache_control="public, max-age=86400",
        )
        if served is not None:
            return served

    return _json_response(
        start_response,
        404,
        {"error": f"Route not found: {path}", "code": "NOT_FOUND"},
    )


if __name__ == "__main__":
    from wsgiref.simple_server import make_server

    port = int(os.getenv("PORT", "8000"))
    print(f"ZSSFALCON web server running at http://127.0.0.1:{port}")
    with make_server("127.0.0.1", port, app) as httpd:
        httpd.serve_forever()
