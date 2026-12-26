"""Pluggable AI provider layer, configuration resolver, and SmartLib AI service orchestration."""

import os
import time
from abc import ABC, abstractmethod
from pathlib import Path

import requests

try:
    from dotenv import dotenv_values
except ImportError:  # pragma: no cover
    dotenv_values = None

from modules.ai_assistant.ai_database_tools import (
    create_ai_session,
    get_session_messages,
    get_user_ai_session,
    record_ai_usage,
    save_ai_message,
)
from modules.ai_assistant.ai_prompts import build_system_prompt
from modules.ai_assistant.ai_security import (
    authorize_assistant_mode,
    check_rate_limit,
    detect_prompt_injection,
    fence_untrusted_context,
    redact_sensitive_output,
    validate_user_prompt,
)


PROJECT_ROOT = Path(__file__).resolve().parents[3]
ENV_FILE_PATH = PROJECT_ROOT / ".env"

DEFAULT_PROVIDER = "gemini"
DEFAULT_GEMINI_MODEL = "gemini-2.5-flash"
DEFAULT_OPENAI_MODEL = "gpt-4o-mini"
DEFAULT_OPENAI_BASE_URL = "https://api.openai.com/v1"
DEFAULT_TIMEOUT_SECONDS = 20

_SYNCED_AI_KEYS = (
    "AI_PROVIDER",
    "GEMINI_API_KEY",
    "GEMINI_MODEL",
    "OPENAI_API_KEY",
    "OPENAI_MODEL",
    "OPENAI_BASE_URL",
    "AI_RATE_LIMIT_PER_MIN",
    "AI_TIMEOUT_SECONDS",
)


def _sync_ai_env_from_file():
    """Pick up updated non-empty .env settings cleanly without overwriting test monkeypatches."""
    env_path = os.fspath(ENV_FILE_PATH) if ENV_FILE_PATH else ""
    if dotenv_values is None or not env_path or not os.path.isfile(env_path):
        return
    try:
        values = dotenv_values(env_path)
    except Exception:
        return
    for key in _SYNCED_AI_KEYS:
        if os.environ.get(key, "").strip():
            continue
        file_val = (values.get(key) or "").strip()
        if file_val and not file_val.startswith("your-"):
            os.environ[key] = file_val


def _timeout_seconds():
    raw = os.environ.get("AI_TIMEOUT_SECONDS", "").strip()
    try:
        val = int(raw) if raw else DEFAULT_TIMEOUT_SECONDS
        return max(3, min(val, 60))
    except ValueError:
        return DEFAULT_TIMEOUT_SECONDS


class BaseAIProvider(ABC):
    """Common provider interface allowing hot-swappable AI backends."""

    provider_name = "base"

    @abstractmethod
    def is_configured(self):
        """Return True if the provider has required credentials to make calls."""

    @abstractmethod
    def generate(self, system_prompt, user_message, history=None, context_text=""):
        """Return generated assistant reply text or raise RuntimeError on transient failure."""


class GeminiAIProvider(BaseAIProvider):
    """Google Gemini REST API adapter using requests (zero heavy native SDK dependency)."""

    provider_name = "gemini"

    def __init__(self, api_key=None, model=None, timeout=None):
        self.api_key = (api_key if api_key is not None else os.environ.get("GEMINI_API_KEY", "")).strip()
        self.model = (model or os.environ.get("GEMINI_MODEL", "") or DEFAULT_GEMINI_MODEL).strip()
        self.timeout = timeout or _timeout_seconds()

    def is_configured(self):
        return bool(self.api_key and not self.api_key.startswith("your-"))

    def generate(self, system_prompt, user_message, history=None, context_text=""):
        if not self.is_configured():
            raise RuntimeError("Gemini API key is not configured.")

        contents = []
        for item in (history or [])[-8:]:
            role = "model" if item.get("sender") == "assistant" else "user"
            txt = str(item.get("content", "")).strip()
            if txt:
                contents.append({"role": role, "parts": [{"text": txt}]})

        final_turn = user_message
        if context_text:
            final_turn = f"{fence_untrusted_context('LIBRARY_GROUNDING', context_text)}\n\nUser Question: {user_message}"
        contents.append({"role": "user", "parts": [{"text": final_turn}]})

        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"
        payload = {
            "system_instruction": {"parts": [{"text": system_prompt}]},
            "contents": contents,
            "generationConfig": {
                "temperature": 0.3,
                "maxOutputTokens": 900,
            },
        }
        try:
            resp = requests.post(
                url,
                params={"key": self.api_key},
                json=payload,
                timeout=self.timeout,
            )
        except requests.RequestException as exc:
            raise RuntimeError(f"Gemini request failed: {exc.__class__.__name__}") from exc

        if resp.status_code != 200:
            raise RuntimeError(f"Gemini API returned HTTP {resp.status_code}.")

        try:
            data = resp.json()
            candidates = data.get("candidates") or []
            parts = (candidates[0].get("content") or {}).get("parts") or []
            text = "".join(p.get("text", "") for p in parts if isinstance(p, dict)).strip()
        except Exception as exc:
            raise RuntimeError("Malformed response from Gemini API.") from exc

        if not text:
            raise RuntimeError("Gemini API returned an empty response.")
        return text


class OpenAICompatibleProvider(BaseAIProvider):
    """OpenAI / OpenAI-compatible Chat Completions adapter using requests."""

    provider_name = "openai"

    def __init__(self, api_key=None, model=None, base_url=None, timeout=None):
        self.api_key = (api_key if api_key is not None else os.environ.get("OPENAI_API_KEY", "")).strip()
        self.model = (model or os.environ.get("OPENAI_MODEL", "") or DEFAULT_OPENAI_MODEL).strip()
        self.base_url = (base_url or os.environ.get("OPENAI_BASE_URL", "") or DEFAULT_OPENAI_BASE_URL).strip().rstrip("/")
        self.timeout = timeout or _timeout_seconds()

    def is_configured(self):
        return bool(self.api_key and not self.api_key.startswith("your-"))

    def generate(self, system_prompt, user_message, history=None, context_text=""):
        if not self.is_configured():
            raise RuntimeError("OpenAI API key is not configured.")

        messages = [{"role": "system", "content": system_prompt}]
        for item in (history or [])[-8:]:
            role = "assistant" if item.get("sender") == "assistant" else "user"
            txt = str(item.get("content", "")).strip()
            if txt:
                messages.append({"role": role, "content": txt})

        final_turn = user_message
        if context_text:
            final_turn = f"{fence_untrusted_context('LIBRARY_GROUNDING', context_text)}\n\nUser Question: {user_message}"
        messages.append({"role": "user", "content": final_turn})

        url = f"{self.base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": 0.3,
            "max_tokens": 900,
        }
        try:
            resp = requests.post(url, headers=headers, json=payload, timeout=self.timeout)
        except requests.RequestException as exc:
            raise RuntimeError(f"OpenAI request failed: {exc.__class__.__name__}") from exc

        if resp.status_code != 200:
            raise RuntimeError(f"OpenAI API returned HTTP {resp.status_code}.")

        try:
            data = resp.json()
            text = (data["choices"][0]["message"]["content"] or "").strip()
        except Exception as exc:
            raise RuntimeError("Malformed response from OpenAI API.") from exc

        if not text:
            raise RuntimeError("OpenAI API returned an empty response.")
        return text


class LocalGroundedFallbackProvider(BaseAIProvider):
    """Deterministic fallback responder returning grounded library context cleanly when cloud AI is offline/unconfigured."""

    provider_name = "local_grounded"

    def is_configured(self):
        return True

    def generate(self, system_prompt, user_message, history=None, context_text="", reason=""):
        if context_text and context_text.strip():
            header = (
                "Here is the verified Smart Library information matching your request"
                if not reason else
                f"Live AI generation is currently running in offline grounded mode ({reason}). "
                "Here is the verified Smart Library information matching your request"
            )
            return f"{header}:\n\n{context_text.strip()}"

        note = f" ({reason})" if reason else ""
        return (
            f"SmartLib AI is active in grounded fallback mode{note}. "
            "No external generative model key is active right now, and specialized module tools "
            "(AI Librarian, Study Assistant, Reading Companion, and Admin Analytics) are active. "
            "Ask about books, E-Books, reading progress, or configure GEMINI_API_KEY / OPENAI_API_KEY in .env."
        )


def resolve_ai_provider(provider_name=None):
    """Instantiate the configured AI provider adapter."""
    _sync_ai_env_from_file()
    selected = (provider_name or os.environ.get("AI_PROVIDER", "") or DEFAULT_PROVIDER).strip().lower()
    if selected == "openai":
        return OpenAICompatibleProvider()
    if selected in ("local", "local_grounded", "fallback"):
        return LocalGroundedFallbackProvider()
    return GeminiAIProvider()


def get_ai_provider_status():
    """Return safe, secret-free diagnostic status of configured AI providers."""
    _sync_ai_env_from_file()
    selected = (os.environ.get("AI_PROVIDER", "") or DEFAULT_PROVIDER).strip().lower()
    gemini = GeminiAIProvider()
    openai_p = OpenAICompatibleProvider()
    active = resolve_ai_provider(selected)
    return {
        "active_provider": active.provider_name,
        "selected_provider_setting": selected,
        "cloud_configured": active.provider_name != "local_grounded" and active.is_configured(),
        "gemini_configured": gemini.is_configured(),
        "gemini_model": gemini.model,
        "openai_configured": openai_p.is_configured(),
        "openai_model": openai_p.model,
        "fallback_available": True,
    }


class SmartLibAIService:
    """Orchestrates authorization, sanitization, rate limiting, grounding, generation, and logging."""

    def __init__(self, provider=None):
        self.provider_override = provider

    def handle_chat_turn(
        self,
        user_id,
        user_role,
        prompt,
        mode=None,
        session_id=None,
        ebook_id=None,
        page_number=None,
        context_builder=None,
    ):
        started = time.monotonic()

        auth_ok, resolved_mode, auth_err = authorize_assistant_mode(user_role, mode)
        if not auth_ok:
            record_ai_usage(user_id or "anonymous", user_role or "Unknown", "librarian", "security", "rejected", 0)
            return False, auth_err, None, 403

        valid_prompt, prompt_err, clean_prompt = validate_user_prompt(prompt)
        if not valid_prompt:
            return False, prompt_err, None, 400

        within_limit, _recent, limit = check_rate_limit(user_id)
        if not within_limit:
            record_ai_usage(user_id, user_role, resolved_mode, "rate_limiter", "rate_limited", 0)
            return (
                False,
                f"Rate limit reached ({limit} messages per minute). Please wait a moment and try again.",
                None,
                429,
            )

        # Ensure session belongs to authenticated user
        session_obj = None
        if session_id:
            session_obj = get_user_ai_session(session_id, user_id)
            if session_obj is None:
                return False, "Conversation session not found.", None, 404
        else:
            session_obj = create_ai_session(
                user_id=user_id,
                user_role=user_role,
                assistant_mode=resolved_mode,
                ebook_id=ebook_id,
            )

        active_sid = session_obj["session_id"]
        prior_messages = get_session_messages(active_sid, user_id, limit=12) or []
        save_ai_message(active_sid, user_id, "user", clean_prompt, update_title=clean_prompt)

        # Prompt injection / privilege escalation defense
        injected, refusal_msg = detect_prompt_injection(clean_prompt)
        if injected:
            assistant_msg = save_ai_message(active_sid, user_id, "assistant", refusal_msg, citations=[])
            latency_ms = int((time.monotonic() - started) * 1000)
            record_ai_usage(user_id, user_role, resolved_mode, "security_guard", "rejected", latency_ms)
            return True, "Handled safely.", {
                "session": session_obj,
                "message": assistant_msg,
                "provider": "security_guard",
                "used_fallback": False,
            }, 200

        # Build optional module grounding context
        context_text = ""
        citations = []
        if callable(context_builder):
            ctx_result = context_builder(
                user_id=user_id,
                user_role=user_role,
                mode=resolved_mode,
                prompt=clean_prompt,
                ebook_id=ebook_id or session_obj.get("ebook_id"),
                page_number=page_number,
            )
            if isinstance(ctx_result, dict):
                context_text = str(ctx_result.get("context_text", "") or "")
                citations = list(ctx_result.get("citations") or [])

        provider = self.provider_override or resolve_ai_provider()
        system_prompt = build_system_prompt(resolved_mode)
        used_fallback = False
        used_provider_name = provider.provider_name
        usage_status = "ok"

        try:
            if not provider.is_configured():
                raise RuntimeError("API credentials not configured")
            reply_text = provider.generate(
                system_prompt=system_prompt,
                user_message=clean_prompt,
                history=prior_messages,
                context_text=context_text,
            )
        except Exception as exc:
            fallback = LocalGroundedFallbackProvider()
            used_fallback = True
            used_provider_name = fallback.provider_name
            usage_status = "fallback"
            reply_text = fallback.generate(
                system_prompt=system_prompt,
                user_message=clean_prompt,
                history=None,
                context_text=context_text,
                reason=str(exc),
            )

        safe_reply = redact_sensitive_output(reply_text)
        saved_reply = save_ai_message(active_sid, user_id, "assistant", safe_reply, citations=citations)
        latency_ms = int((time.monotonic() - started) * 1000)
        record_ai_usage(user_id, user_role, resolved_mode, used_provider_name, usage_status, latency_ms)

        return True, "OK", {
            "session": get_user_ai_session(active_sid, user_id) or session_obj,
            "message": saved_reply,
            "provider": used_provider_name,
            "used_fallback": used_fallback,
            "resolved_mode": resolved_mode,
        }, 200
