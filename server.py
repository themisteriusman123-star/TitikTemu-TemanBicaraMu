"""TITIK TEMU unified HTTP, SSE, and WebSocket server (single port for local & tunnel use)."""
from pathlib import Path
from urllib.parse import unquote
import hmac
import json
import time

from fastapi import FastAPI, HTTPException, Request, WebSocket
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
import uvicorn

from backend.config import settings
from backend.providers.gemini import ProviderError
from backend.providers.gemini_live import handle_live_websocket
from backend.rate_limit import RateLimiter
from backend.resources import RESOURCES_PAYLOAD
from backend.router import AIRouter, ValidationError
from backend.store import DataStore
from backend.summarizer import generate_reflection_summary

STARTED_AT = time.monotonic()
ROUTER = AIRouter(settings)
STORE = DataStore(settings.db_path)
RATE_LIMITER = RateLimiter(limit=settings.rate_limit, window_sec=settings.rate_window)

BLOCKED_PREFIXES = (
    "/backend",
    "/__pycache__",
    "/.git",
    "/.env",
    "/netlify-public",
)
BLOCKED_EXACT = {
    "/server.py",
    "/roadmap.md",
    "/readme.md",
    "/dockerfile",
    "/docker-compose.yml",
    "/caddyfile",
    "/.dockerignore",
    "/.gitignore",
    "/.ds_store",
    "/netlify-public.zip",
}

app = FastAPI(title="TITIK TEMU", docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(GZipMiddleware, minimum_size=500)


def _is_blocked_static_path(raw_path: str) -> bool:
    clean = unquote(raw_path.split("?", 1)[0]).lower()
    if not clean.startswith("/"):
        clean = "/" + clean
    if any(seg in clean for seg in ("/.env", "/.git", "..")):
        return True
    if clean in BLOCKED_EXACT:
        return True
    if clean.endswith((".py", ".pyc", ".env", ".zip")):
        return True
    return any(clean == prefix or clean.startswith(prefix + "/") for prefix in BLOCKED_PREFIXES)


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "").split(",", 1)[0].strip()
    if forwarded:
        return forwarded
    return request.client.host if request.client else "127.0.0.1"


def _sse_frame(event: str, payload: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


@app.get("/api/health")
def api_health():
    return JSONResponse(
        {
            "ok": True,
            "service": "titik-temu",
            "uptime_sec": int(time.monotonic() - STARTED_AT),
        },
        headers={"Cache-Control": "no-store"},
    )


@app.get("/api/status")
def api_status():
    return JSONResponse(ROUTER.get_status(), headers={"Cache-Control": "no-store"})


@app.get("/api/resources")
def api_resources():
    return JSONResponse(RESOURCES_PAYLOAD, headers={"Cache-Control": "no-store"})


@app.post("/api/chat")
async def api_chat(request: Request):
    if not RATE_LIMITER.allow(_client_ip(request)):
        return JSONResponse(
            {"error": "Batas pesan sementara tercapai. Coba lagi sebentar."},
            status_code=429,
            headers={"Cache-Control": "no-store"},
        )
    raw = await request.body()
    if len(raw) < 2 or len(raw) > settings.max_body_bytes:
        return JSONResponse({"error": "Pesan kosong atau terlalu panjang."}, status_code=400)
    try:
        payload = json.loads(raw.decode("utf-8"))
        messages, context = ROUTER.validate_payload(payload)
    except (UnicodeDecodeError, json.JSONDecodeError):
        return JSONResponse({"error": "Format JSON tidak valid."}, status_code=400)
    except ValidationError as err:
        return JSONResponse({"error": str(err)}, status_code=400)

    try:
        result = ROUTER.chat(messages, context)
        return JSONResponse(result, headers={"Cache-Control": "no-store"})
    except ProviderError as err:
        return JSONResponse({"error": str(err)}, status_code=err.status_code)
    except Exception:
        return JSONResponse({"error": "Terjadi kesalahan saat memproses pesan."}, status_code=500)


@app.post("/api/chat/stream")
async def api_chat_stream(request: Request):
    if not RATE_LIMITER.allow(_client_ip(request)):
        return JSONResponse(
            {"error": "Batas pesan sementara tercapai. Coba lagi sebentar."},
            status_code=429,
        )
    raw = await request.body()
    if len(raw) < 2 or len(raw) > settings.max_body_bytes:
        return JSONResponse({"error": "Pesan kosong atau terlalu panjang."}, status_code=400)
    try:
        payload = json.loads(raw.decode("utf-8"))
        messages, context = ROUTER.validate_payload(payload)
    except (UnicodeDecodeError, json.JSONDecodeError):
        return JSONResponse({"error": "Format JSON tidak valid."}, status_code=400)
    except ValidationError as err:
        return JSONResponse({"error": str(err)}, status_code=400)

    try:
        provider_name, actions, crisis, token_iter = ROUTER.stream_chat(messages, context)
    except ProviderError as err:
        return JSONResponse({"error": str(err)}, status_code=err.status_code)
    except Exception:
        return JSONResponse({"error": "Terjadi kesalahan saat menyiapkan streaming."}, status_code=500)

    def _event_gen():
        emitted = False
        try:
            for chunk in token_iter:
                if chunk:
                    emitted = True
                    yield _sse_frame("token", {"text": chunk})
            if not emitted:
                yield _sse_frame("error", {"message": "AI tidak mengembalikan balasan."})
                return
            if actions:
                yield _sse_frame("actions", {"suggested_actions": actions})
            yield _sse_frame("done", {"provider": provider_name, "crisis_detected": crisis})
        except ProviderError as err:
            yield _sse_frame("error", {"message": str(err)})
        except Exception:
            yield _sse_frame("error", {"message": "Terjadi gangguan saat streaming balasan."})

    return StreamingResponse(
        _event_gen(),
        media_type="text/event-stream; charset=utf-8",
        headers={"Cache-Control": "no-cache, no-store", "X-Accel-Buffering": "no"},
    )


def _extract_bearer(request: Request) -> str:
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return ""


def _require_facilitator(request: Request) -> str | None:
    token = _extract_bearer(request)
    return STORE.verify_session(token)


@app.post("/api/tts")
async def api_tts(request: Request):
    if not RATE_LIMITER.allow(_client_ip(request)):
        return JSONResponse(
            {"error": "Batas permintaan suara tercapai. Coba lagi sebentar."},
            status_code=429,
        )
    try:
        payload = json.loads((await request.body()).decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return JSONResponse({"error": "Format JSON tidak valid."}, status_code=400)

    text = str(payload.get("text", "")).strip()[:650]
    if not text:
        return JSONResponse({"error": "Teks kosong."}, status_code=400)

    if not ROUTER.gemini.is_configured():
        return JSONResponse({"error": "Gemini TTS belum aktif."}, status_code=503)

    try:
        audio_bytes, mime = ROUTER.gemini.synthesize_speech(
            text=text,
            voice=settings.gemini_live_voice,
            tts_model=settings.gemini_tts_model,
        )
        return Response(
            content=audio_bytes,
            media_type=mime,
            headers={"Cache-Control": "no-store"},
        )
    except ProviderError as err:
        return JSONResponse({"error": str(err)}, status_code=err.status_code)
    except Exception:
        return JSONResponse({"error": "Gagal membuat suara Timu."}, status_code=500)


@app.post("/api/summary/generate")
async def api_summary_generate(request: Request):
    if not RATE_LIMITER.allow(_client_ip(request)):
        return JSONResponse({"error": "Batas permintaan tercapai. Coba lagi sebentar."}, status_code=429)
    raw = await request.body()
    if len(raw) < 2 or len(raw) > 48000:
        return JSONResponse({"error": "Data terlalu kosong atau terlalu besar."}, status_code=400)
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return JSONResponse({"error": "Format JSON tidak valid."}, status_code=400)

    if not isinstance(payload, dict):
        return JSONResponse({"error": "Payload tidak valid."}, status_code=400)

    student_id = str(payload.get("student_id", "")).strip()[:32]
    display_name = str(payload.get("display_name", "Siswa")).strip()[:48] or "Siswa"
    share_to_facilitator = bool(payload.get("share_to_facilitator", True))

    raw_messages = payload.get("messages", [])
    clean_msgs: list[dict[str, str]] = []
    if isinstance(raw_messages, list):
        for item in raw_messages[-16:]:
            if not isinstance(item, dict):
                continue
            role = item.get("role")
            content = item.get("content")
            if role in ("user", "assistant") and isinstance(content, str) and content.strip():
                clean_msgs.append({"role": role, "content": content.strip()[:1200]})

    moods = payload.get("mood_history") if isinstance(payload.get("mood_history"), list) else []
    habits = payload.get("habits") if isinstance(payload.get("habits"), list) else []
    plan_done = payload.get("plan_done") if isinstance(payload.get("plan_done"), list) else []

    if not clean_msgs and not moods and not habits:
        return JSONResponse(
            {"error": "Belum ada percakapan atau data check-in untuk dirangkum."},
            status_code=400,
        )

    result = generate_reflection_summary(
        ROUTER,
        clean_msgs,
        mood_history=moods,
        habits=habits,
        plan_done=plan_done,
    )

    saved_meta = {"student_id": student_id, "updated_at": time.strftime("%Y-%m-%d %H:%M")}
    if share_to_facilitator and student_id:
        user_turns = sum(1 for m in clean_msgs if m["role"] == "user")
        saved_meta = STORE.save_student_summary(
            student_id=student_id,
            display_name=display_name,
            summary_basic=result["basic"],
            summary_detail=result["detail"],
            context_note=result["context_note"],
            needs_attention=result["needs_attention"],
            chat_turns=user_turns,
            mood_history=moods,
            habits=habits,
            plan_done=plan_done,
        )

    return JSONResponse(
        {
            "ok": True,
            "student_id": saved_meta["student_id"],
            "updated_at": saved_meta["updated_at"],
            "shared": bool(share_to_facilitator and student_id),
            "provider": result["provider"],
            "basic": result["basic"],
            "context_note": result["context_note"],
            "needs_attention": result["needs_attention"],
        },
        headers={"Cache-Control": "no-store"},
    )


@app.post("/api/sync/track")
async def api_sync_track(request: Request):
    raw = await request.body()
    if len(raw) < 2 or len(raw) > 48000:
        return JSONResponse({"error": "Data tidak valid."}, status_code=400)
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return JSONResponse({"error": "Format JSON tidak valid."}, status_code=400)
    if not isinstance(payload, dict):
        return JSONResponse({"error": "Payload tidak valid."}, status_code=400)
    student_id = str(payload.get("student_id", "")).strip()[:32]
    if not student_id:
        return JSONResponse({"error": "ID siswa diperlukan."}, status_code=400)
    meta = STORE.upsert_student_track(
        student_id=student_id,
        display_name=str(payload.get("display_name", "Siswa")),
        mood_history=payload.get("mood_history") if isinstance(payload.get("mood_history"), list) else [],
        habits=payload.get("habits") if isinstance(payload.get("habits"), list) else [],
        plan_done=payload.get("plan_done") if isinstance(payload.get("plan_done"), list) else [],
    )
    return JSONResponse({"ok": True, **meta}, headers={"Cache-Control": "no-store"})


@app.post("/api/facilitator/login")
async def api_facilitator_login(request: Request):
    try:
        payload = json.loads((await request.body()).decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return JSONResponse({"error": "Format JSON tidak valid."}, status_code=400)
    username = str(payload.get("username", "")).strip()
    password = str(payload.get("password", ""))
    user_ok = hmac.compare_digest(username, settings.facilitator_username)
    pass_ok = hmac.compare_digest(password, settings.facilitator_password)
    if not (user_ok and pass_ok):
        return JSONResponse({"error": "Username atau password fasilitator salah."}, status_code=401)
    token = STORE.create_session(username)
    return JSONResponse(
        {"ok": True, "token": token, "username": username},
        headers={"Cache-Control": "no-store"},
    )


@app.post("/api/facilitator/logout")
def api_facilitator_logout(request: Request):
    token = _extract_bearer(request)
    STORE.delete_session(token)
    return JSONResponse({"ok": True}, headers={"Cache-Control": "no-store"})


@app.get("/api/facilitator/overview")
def api_facilitator_overview(request: Request):
    username = _require_facilitator(request)
    if not username:
        return JSONResponse({"error": "Sesi fasilitator tidak valid atau sudah berakhir."}, status_code=401)
    students = STORE.list_students()
    stats = {
        "total_students": len(students),
        "with_summary": sum(1 for s in students if s["has_summary"]),
        "total_moods": sum(s["mood_count"] for s in students),
        "needs_attention": sum(1 for s in students if s["needs_attention"]),
    }
    return JSONResponse(
        {"ok": True, "username": username, "stats": stats, "students": students},
        headers={"Cache-Control": "no-store"},
    )


@app.get("/api/facilitator/students/{student_id}")
def api_facilitator_student_detail(student_id: str, request: Request):
    if not _require_facilitator(request):
        return JSONResponse({"error": "Akses ditolak. Silakan login ulang."}, status_code=401)
    record = STORE.get_student(student_id)
    if not record:
        return JSONResponse({"error": "Data mahasiswa/siswa tidak ditemukan."}, status_code=404)
    return JSONResponse({"ok": True, "student": record}, headers={"Cache-Control": "no-store"})


@app.post("/api/facilitator/students/{student_id}/note")
async def api_facilitator_student_note(student_id: str, request: Request):
    if not _require_facilitator(request):
        return JSONResponse({"error": "Akses ditolak. Silakan login ulang."}, status_code=401)
    try:
        payload = json.loads((await request.body()).decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return JSONResponse({"error": "Format JSON tidak valid."}, status_code=400)
    note = str(payload.get("note", ""))
    if not STORE.save_facilitator_note(student_id, note):
        return JSONResponse({"error": "Data tidak ditemukan."}, status_code=404)
    return JSONResponse({"ok": True}, headers={"Cache-Control": "no-store"})


@app.delete("/api/facilitator/students/{student_id}")
def api_facilitator_delete_student(student_id: str, request: Request):
    if not _require_facilitator(request):
        return JSONResponse({"error": "Akses ditolak. Silakan login ulang."}, status_code=401)
    if not STORE.delete_student(student_id):
        return JSONResponse({"error": "Data tidak ditemukan."}, status_code=404)
    return JSONResponse({"ok": True}, headers={"Cache-Control": "no-store"})


@app.websocket("/ws/live")
async def ws_live(websocket: WebSocket):
    history = websocket.query_params.get("ctx", "")[:1000]
    await handle_live_websocket(websocket, settings, history_summary=history)


@app.get("/")
def serve_root():
    index_path = Path(settings.static_dir) / "index.html"
    if not index_path.is_file():
        raise HTTPException(status_code=404)
    return FileResponse(index_path, headers={"Cache-Control": "no-cache"})


@app.get("/{file_path:path}")
def serve_static(file_path: str):
    if _is_blocked_static_path("/" + file_path):
        raise HTTPException(status_code=404)
    base = Path(settings.static_dir).resolve()
    target = (base / file_path).resolve()
    try:
        target.relative_to(base)
    except ValueError:
        raise HTTPException(status_code=404)
    if not target.is_file():
        raise HTTPException(status_code=404)
    cache = "public, max-age=86400" if target.suffix.lower() in {".js", ".png", ".webp", ".css", ".ico"} else "no-cache"
    return FileResponse(target, headers={"Cache-Control": cache})


if __name__ == "__main__":
    status = ROUTER.get_status()
    print(
        f"TITIK TEMU server running at http://127.0.0.1:{settings.port} "
        f"(provider: {status['provider']}, model: {status['model'] or 'simulation'}, "
        f"live_ws: /ws/live)"
    )
    uvicorn.run(app, host="0.0.0.0", port=settings.port, log_level="info")
