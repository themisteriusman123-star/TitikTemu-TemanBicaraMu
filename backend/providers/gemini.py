"""Google Gemini API provider (REST v1beta, stdlib urllib, non-stream & SSE stream)."""
from collections.abc import Iterator
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen
import json


GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"


class ProviderError(Exception):
    def __init__(self, message: str, status_code: int = 502) -> None:
        super().__init__(message)
        self.status_code = status_code


def _to_gemini_contents(messages: list[dict[str, str]]) -> list[dict]:
    """Convert normalized [{role: user|assistant, content: str}] to Gemini contents.

    Gemini requires alternating user/model turns and must start with a user turn.
    """
    converted: list[dict] = []
    for msg in messages[-12:]:
        role = "model" if msg["role"] == "assistant" else "user"
        text = msg["content"]
        if not converted and role == "model":
            # Drop leading assistant greeting so conversation begins with user
            continue
        if converted and converted[-1]["role"] == role:
            converted[-1]["parts"].append({"text": text})
        else:
            converted.append({"role": role, "parts": [{"text": text}]})
    return converted


def _build_payload(messages: list[dict[str, str]], system_prompt: str) -> bytes:
    payload = {
        "system_instruction": {"parts": [{"text": system_prompt}]},
        "contents": _to_gemini_contents(messages),
        "generationConfig": {
            "temperature": 0.75,
            "maxOutputTokens": 360,
        },
        "safetySettings": [
            {"category": "HARM_CATEGORY_HARASSMENT", "threshold": "BLOCK_MEDIUM_AND_ABOVE"},
            {"category": "HARM_CATEGORY_HATE_SPEECH", "threshold": "BLOCK_MEDIUM_AND_ABOVE"},
            {"category": "HARM_CATEGORY_SEXUALLY_EXPLICIT", "threshold": "BLOCK_MEDIUM_AND_ABOVE"},
            {"category": "HARM_CATEGORY_DANGEROUS_CONTENT", "threshold": "BLOCK_MEDIUM_AND_ABOVE"},
        ],
    }
    return json.dumps(payload, ensure_ascii=False).encode("utf-8")


def _extract_text(data: dict) -> str:
    candidates = data.get("candidates") or []
    if not candidates:
        return ""
    parts = (candidates[0].get("content") or {}).get("parts") or []
    chunks = [p.get("text", "") for p in parts if isinstance(p, dict) and p.get("text")]
    return "".join(chunks)


def _map_http_error(error: HTTPError) -> ProviderError:
    try:
        detail = error.read().decode("utf-8", errors="ignore")[:300]
    except Exception:
        detail = ""
    print(f"[Gemini API Error] HTTP {error.code}: {detail}")
    if error.code in (401, 403):
        return ProviderError("Konfigurasi API Key Gemini tidak valid atau belum diaktifkan.", 503)
    if error.code == 429:
        return ProviderError("Kuota sementara Gemini sedang penuh. Coba lagi sebentar.", 429)
    if error.code == 404:
        return ProviderError("Model Gemini yang dipilih tidak ditemukan.", 503)
    return ProviderError("Layanan Gemini sedang tidak merespons dengan baik.", 502)


class GeminiProvider:
    name = "gemini"
    supports_streaming = True

    def __init__(self, api_key: str, model: str = "gemini-3.5-flash-lite", timeout: int = 45) -> None:
        self.api_key = api_key
        self.model = model
        self.timeout = timeout

    def is_configured(self) -> bool:
        return bool(self.api_key)

    def _request(self, action: str, body: bytes, query: str = "") -> Request:
        safe_model = quote(self.model, safe="-._")
        url = f"{GEMINI_API_BASE}/{safe_model}:{action}{query}"
        return Request(
            url,
            data=body,
            headers={
                "Content-Type": "application/json; charset=utf-8",
                "x-goog-api-key": self.api_key,
            },
            method="POST",
        )

    def generate(self, messages: list[dict[str, str]], system_prompt: str) -> str:
        if not self.is_configured():
            raise ProviderError("GEMINI_API_KEY belum diatur di server.", 503)
        req = self._request("generateContent", _build_payload(messages, system_prompt))
        try:
            with urlopen(req, timeout=self.timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except HTTPError as err:
            raise _map_http_error(err) from err
        except URLError as err:
            raise ProviderError("Tidak dapat terhubung ke layanan Gemini.", 503) from err
        except TimeoutError as err:
            raise ProviderError("Gemini terlalu lama membalas. Coba kirim pesan lagi.", 504) from err

        text = _extract_text(data).strip()
        if not text:
            raise ProviderError("Gemini tidak mengembalikan teks balasan.", 502)
        return text

    def stream(self, messages: list[dict[str, str]], system_prompt: str) -> Iterator[str]:
        if not self.is_configured():
            raise ProviderError("GEMINI_API_KEY belum diatur di server.", 503)
        req = self._request(
            "streamGenerateContent",
            _build_payload(messages, system_prompt),
            query="?alt=sse",
        )
        try:
            with urlopen(req, timeout=self.timeout) as resp:
                for raw_line in resp:
                    line = raw_line.decode("utf-8", errors="ignore").strip()
                    if not line.startswith("data:"):
                        continue
                    data_str = line[5:].strip()
                    if not data_str or data_str == "[DONE]":
                        continue
                    try:
                        chunk = json.loads(data_str)
                    except json.JSONDecodeError:
                        continue
                    text = _extract_text(chunk)
                    if text:
                        yield text
        except HTTPError as err:
            raise _map_http_error(err) from err
        except URLError as err:
            raise ProviderError("Tidak dapat terhubung ke layanan Gemini.", 503) from err
        except TimeoutError as err:
            raise ProviderError("Koneksi streaming Gemini terputus karena timeout.", 504) from err
