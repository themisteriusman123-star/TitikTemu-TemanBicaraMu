"""AI provider router and chat payload validator."""
from collections.abc import Iterator

from backend.config import Settings
from backend.providers.gemini import GeminiProvider, ProviderError
from backend.providers.gemini_live import is_live_supported
from backend.providers.ollama import OllamaProvider
from backend.safety import (
    CRISIS_REPLY,
    build_system_prompt,
    is_crisis_message,
    sanitize_reply,
    suggest_actions,
)


class ValidationError(Exception):
    pass


class AIRouter:
    def __init__(self, cfg: Settings) -> None:
        self.cfg = cfg
        self.gemini = GeminiProvider(
            api_key=cfg.gemini_api_key,
            model=cfg.gemini_model,
            timeout=cfg.gemini_timeout,
        )
        self.ollama = OllamaProvider(
            host=cfg.ollama_host,
            model=cfg.ollama_model,
            timeout=cfg.ollama_timeout,
        )

    def validate_payload(self, payload: dict) -> tuple[list[dict[str, str]], dict]:
        if not isinstance(payload, dict):
            raise ValidationError("Format permintaan tidak valid.")

        raw_messages = payload.get("messages")
        if not isinstance(raw_messages, list) or not raw_messages or len(raw_messages) > self.cfg.max_messages:
            raise ValidationError("Percakapan tidak valid atau melebihi batas pesan.")

        clean: list[dict[str, str]] = []
        for item in raw_messages:
            if not isinstance(item, dict):
                continue
            role = item.get("role")
            content = item.get("content")
            if role not in ("user", "assistant") or not isinstance(content, str):
                continue
            text = content.strip()[: self.cfg.max_message_chars]
            if text:
                clean.append({"role": role, "content": text})

        if not clean or clean[-1]["role"] != "user":
            raise ValidationError("Kirim pesan terlebih dahulu.")

        raw_ctx = payload.get("context")
        context = raw_ctx if isinstance(raw_ctx, dict) else {}
        return clean, context

    def get_status(self) -> dict:
        live_info = {
            "available": is_live_supported(self.cfg),
            "ws_path": "/ws/live",
            "model": self.cfg.gemini_live_model,
            "voice": self.cfg.gemini_live_voice,
        }
        mode = self.cfg.ai_provider
        if mode == "gemini":
            available = self.gemini.is_configured()
            return {
                "available": available,
                "provider": "gemini" if available else "simulation",
                "configured_provider": "gemini",
                "model": self.gemini.model,
                "streaming": available,
                "fallback_mode": "simulation",
                "live_voice": live_info,
                "note": (
                    "Terhubung ke Google Gemini API."
                    if available
                    else "GEMINI_API_KEY belum diisi. Menggunakan simulasi lokal."
                ),
            }
        if mode == "ollama":
            ready, names = self.ollama.check_available()
            return {
                "available": ready,
                "provider": "ollama-local" if ready else "simulation",
                "configured_provider": "ollama",
                "model": self.ollama.model,
                "streaming": ready,
                "fallback_mode": "simulation",
                "live_voice": live_info,
                "installed_models": names,
            }
        return {
            "available": False,
            "provider": "simulation",
            "configured_provider": mode or "none",
            "model": None,
            "streaming": False,
            "fallback_mode": "simulation",
            "live_voice": live_info,
            "note": "Mode simulasi lokal aktif.",
        }

    def _active_provider(self):
        if self.cfg.ai_provider == "gemini" and self.gemini.is_configured():
            return self.gemini
        if self.cfg.ai_provider == "ollama":
            return self.ollama
        return None

    def chat(self, messages: list[dict[str, str]], context: dict | None = None) -> dict:
        last_user_text = messages[-1]["content"]
        if is_crisis_message(last_user_text):
            return {
                "reply": CRISIS_REPLY,
                "provider": "local-safety-response",
                "safety": {"crisis_detected": True},
                "suggested_actions": suggest_actions(last_user_text, crisis=True),
            }

        provider = self._active_provider()
        if provider is None:
            raise ProviderError(
                "Provider AI belum aktif (GEMINI_API_KEY belum diatur). Gunakan fallback simulasi lokal.",
                503,
            )

        system_prompt = build_system_prompt(context)
        raw_reply = provider.generate(messages, system_prompt)
        reply = sanitize_reply(raw_reply)
        if not reply:
            raise ProviderError("Balasan AI kosong. Coba lagi.", 502)

        return {
            "reply": reply,
            "provider": provider.name,
            "model": provider.model,
            "safety": {"crisis_detected": False},
            "suggested_actions": suggest_actions(f"{last_user_text} {reply}", crisis=False),
        }

    def stream_chat(
        self, messages: list[dict[str, str]], context: dict | None = None
    ) -> tuple[str, list[dict[str, str]], bool, Iterator[str]]:
        """Return (provider_name, suggested_actions, crisis_detected, token_iterator)."""
        last_user_text = messages[-1]["content"]
        if is_crisis_message(last_user_text):
            actions = suggest_actions(last_user_text, crisis=True)

            def _crisis_gen() -> Iterator[str]:
                yield CRISIS_REPLY

            return "local-safety-response", actions, True, _crisis_gen()

        provider = self._active_provider()
        if provider is None:
            raise ProviderError(
                "Provider AI belum aktif (GEMINI_API_KEY belum diatur). Gunakan fallback simulasi lokal.",
                503,
            )

        system_prompt = build_system_prompt(context)
        actions = suggest_actions(last_user_text, crisis=False)
        return provider.name, actions, False, provider.stream(messages, system_prompt)
