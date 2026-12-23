"""Plan B local Ollama provider (non-stream & stream)."""
from collections.abc import Iterator
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
import json

from backend.providers.gemini import ProviderError


class OllamaProvider:
    name = "ollama-local"
    supports_streaming = True

    def __init__(self, host: str, model: str = "qwen3.5:4b", timeout: int = 90) -> None:
        self.host = host.rstrip("/")
        self.model = model
        self.timeout = timeout

    def check_available(self) -> tuple[bool, list[str]]:
        try:
            req = Request(f"{self.host}/api/tags", method="GET")
            with urlopen(req, timeout=3) as resp:
                tags = json.loads(resp.read().decode("utf-8"))
            names = [m.get("name", "") for m in tags.get("models", [])]
            ready = any(
                n == self.model or (n.split(":")[0] == self.model.split(":")[0] and self.model.endswith(":latest"))
                for n in names
            )
            return ready, names
        except Exception:
            return False, []

    def _build_body(self, messages: list[dict[str, str]], system_prompt: str, stream: bool) -> bytes:
        payload = {
            "model": self.model,
            "messages": [{"role": "system", "content": system_prompt}, *messages[-12:]],
            "stream": stream,
            "think": False,
            "keep_alive": "15m",
            "options": {"temperature": 0.7, "num_predict": 220},
        }
        return json.dumps(payload, ensure_ascii=False).encode("utf-8")

    def generate(self, messages: list[dict[str, str]], system_prompt: str) -> str:
        req = Request(
            f"{self.host}/api/chat",
            data=self._build_body(messages, system_prompt, stream=False),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urlopen(req, timeout=self.timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except HTTPError as err:
            if err.code == 404:
                raise ProviderError(f"Model lokal {self.model} belum tersedia di Ollama.", 503) from err
            raise ProviderError("Ollama gagal memproses pesan.", 502) from err
        except URLError as err:
            raise ProviderError("Ollama belum berjalan di perangkat ini.", 503) from err
        except TimeoutError as err:
            raise ProviderError("Model lokal terlalu lama membalas.", 504) from err

        answer = (data.get("message") or {}).get("content", "").strip()
        if not answer:
            raise ProviderError("Model lokal belum memberikan balasan.", 502)
        return answer

    def stream(self, messages: list[dict[str, str]], system_prompt: str) -> Iterator[str]:
        req = Request(
            f"{self.host}/api/chat",
            data=self._build_body(messages, system_prompt, stream=True),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urlopen(req, timeout=self.timeout) as resp:
                for raw_line in resp:
                    line = raw_line.decode("utf-8", errors="ignore").strip()
                    if not line:
                        continue
                    try:
                        chunk = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    text = (chunk.get("message") or {}).get("content", "")
                    if text:
                        yield text
                    if chunk.get("done"):
                        break
        except HTTPError as err:
            raise ProviderError("Ollama gagal memproses streaming.", 502) from err
        except URLError as err:
            raise ProviderError("Ollama belum berjalan di perangkat ini.", 503) from err
        except TimeoutError as err:
            raise ProviderError("Streaming Ollama timeout.", 504) from err
