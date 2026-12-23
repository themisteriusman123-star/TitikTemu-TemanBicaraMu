"""Environment and configuration loader for TITIK TEMU backend."""
from pathlib import Path
import os

ROOT_DIR = Path(__file__).resolve().parent.parent


def _read_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip("\"'")
    return values


class Settings:
    def __init__(self) -> None:
        dotenv = _read_env_file(ROOT_DIR / ".env")

        def get(key: str, default: str = "") -> str:
            return os.environ.get(key, dotenv.get(key, default)).strip()

        self.port = int(get("PORT", "8080") or "8080")
        self.ai_provider = get("AI_PROVIDER", "gemini").lower()

        # Primary provider: Google Gemini API
        self.gemini_api_key = get("GEMINI_API_KEY", "")
        self.gemini_model = get("GEMINI_MODEL", "gemini-3.5-flash-lite")
        self.gemini_timeout = int(get("GEMINI_TIMEOUT", "45") or "45")

        # Gemini Live Voice API (real-time audio WebSocket proxy) & REST TTS fallback
        self.gemini_live_model = get("GEMINI_LIVE_MODEL", "gemini-2.5-flash-native-audio-latest")
        self.gemini_tts_model = get("GEMINI_TTS_MODEL", "gemini-3.8-flash-lite-tts")
        self.gemini_live_voice = get("GEMINI_LIVE_VOICE", "Aoede")
        self.live_ws_port = int(get("LIVE_WS_PORT", str(self.port + 1)) or str(self.port + 1))

        # Plan B provider: local Ollama
        self.ollama_host = get("OLLAMA_HOST", "http://127.0.0.1:11434").rstrip("/")
        self.ollama_model = get("OLLAMA_MODEL", "qwen3.5:4b")
        self.ollama_timeout = int(get("OLLAMA_TIMEOUT", "90") or "90")

        # Rate limiting & payload bounds
        self.rate_limit = int(get("CHAT_RATE_LIMIT", "12") or "12")
        self.rate_window = int(get("CHAT_RATE_WINDOW", "60") or "60")
        self.max_body_bytes = 24000
        self.max_messages = 16
        self.max_message_chars = 1200

        # Temporary facilitator dashboard credentials (override in .env)
        self.facilitator_username = get("FACILITATOR_USERNAME", "fasilitator")
        self.facilitator_password = get("FACILITATOR_PASSWORD", "titiktemu2026")
        if os.environ.get("VERCEL"):
            self.db_path = Path("/tmp/titik_temu.db")
        else:
            self.db_path = ROOT_DIR / "backend" / "data" / "titik_temu.db"

        # Static frontend directory (uses public/ when available, otherwise root)
        public_dir = ROOT_DIR / "public"
        self.static_dir = public_dir if public_dir.is_dir() else ROOT_DIR


settings = Settings()
