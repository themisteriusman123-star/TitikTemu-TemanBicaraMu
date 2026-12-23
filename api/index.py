"""Vercel serverless entrypoint exposing the FastAPI app with original path restoration."""
from pathlib import Path
from urllib.parse import parse_qs, urlencode
import sys

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from server import app as fastapi_app  # noqa: E402


class VercelPathFixMiddleware:
    """Restore original /api/* request path when Vercel rewrites to /api/index.py."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") == "http":
            raw_qs = scope.get("query_string", b"").decode("utf-8", errors="ignore")
            params = parse_qs(raw_qs, keep_blank_values=True)
            tt_path = params.pop("__tt_path", None)
            if tt_path and tt_path[0]:
                restored = tt_path[0]
                if not restored.startswith("/"):
                    restored = "/" + restored
                scope = dict(scope)
                scope["path"] = restored
                scope["raw_path"] = restored.encode("utf-8")
                scope["query_string"] = urlencode(params, doseq=True).encode("utf-8")
        await self.app(scope, receive, send)


app = VercelPathFixMiddleware(fastapi_app)
