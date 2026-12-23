"""Secure WebSocket proxy for Google Gemini Live API (real-time bidirectional audio).

Runs directly on /ws/live on the same HTTP port so it works seamlessly both on
localhost and over a single-port HTTPS/WSS tunnel. GEMINI_API_KEY stays strictly
on the backend.
"""
import asyncio
import json

from backend.config import Settings
from backend.safety import (
    CRISIS_REPLY,
    LIVE_VOICE_SYSTEM_PROMPT,
    is_breathing_cue,
    is_crisis_message,
    suggest_actions,
)

GEMINI_LIVE_WS_URL = (
    "wss://generativelanguage.googleapis.com/ws/"
    "google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent"
)

try:
    import websockets
except ImportError:  # pragma: no cover
    websockets = None


import os

def is_live_supported(cfg: Settings) -> bool:
    if os.environ.get("VERCEL"):
        return False
    return bool(websockets is not None and cfg.ai_provider == "gemini" and cfg.gemini_api_key)


def _build_live_instruction(history_summary: str = "") -> str:
    if not history_summary:
        return LIVE_VOICE_SYSTEM_PROMPT
    return (
        f"{LIVE_VOICE_SYSTEM_PROMPT}\n\n"
        "Berikut ringkasan singkat percakapan teks terakhir yang baru saja terjadi bersama pengguna "
        "(lanjutkan obrolan dengan natural tanpa perlu mengulang perkenalan):\n"
        f"{history_summary[:1000]}"
    )


async def handle_live_websocket(client_ws, cfg: Settings, history_summary: str = "") -> None:
    """Bridge a FastAPI WebSocket client on /ws/live to Gemini Live API."""
    await client_ws.accept()
    if websockets is None or not cfg.gemini_api_key:
        await client_ws.send_json({"type": "error", "message": "GEMINI_API_KEY belum diatur di server."})
        await client_ws.close()
        return

    model_name = cfg.gemini_live_model
    if not model_name.startswith("models/"):
        model_name = f"models/{model_name}"

    headers = {"x-goog-api-key": cfg.gemini_api_key}
    try:
        async with websockets.connect(
            GEMINI_LIVE_WS_URL,
            additional_headers=headers,
            max_size=4 * 1024 * 1024,
            open_timeout=15,
        ) as upstream_ws:
            setup_payload = {
                "setup": {
                    "model": model_name,
                    "generationConfig": {
                        "responseModalities": ["AUDIO"],
                        "speechConfig": {
                            "voiceConfig": {
                                "prebuiltVoiceConfig": {
                                    "voiceName": cfg.gemini_live_voice,
                                }
                            }
                        },
                    },
                    "systemInstruction": {
                        "parts": [{"text": _build_live_instruction(history_summary)}],
                    },
                    "inputAudioTranscription": {},
                    "outputAudioTranscription": {},
                }
            }
            await upstream_ws.send(json.dumps(setup_payload))

            first_raw = await asyncio.wait_for(upstream_ws.recv(), timeout=15)
            first_msg = json.loads(first_raw.decode("utf-8") if isinstance(first_raw, bytes) else first_raw)
            if "setupComplete" not in first_msg:
                await client_ws.send_json({"type": "error", "message": "Gagal menyiapkan sesi suara Timu."})
                await client_ws.close()
                return

            await client_ws.send_json(
                {
                    "type": "ready",
                    "model": cfg.gemini_live_model,
                    "voice": cfg.gemini_live_voice,
                }
            )

            user_transcript_buf = ""
            bot_transcript_buf = ""
            breathing_sent_in_turn = False

            async def client_to_upstream() -> None:
                while True:
                    msg = await client_ws.receive_json()
                    kind = msg.get("type")
                    if kind == "audio" and isinstance(msg.get("data"), str):
                        await upstream_ws.send(
                            json.dumps(
                                {
                                    "realtimeInput": {
                                        "mediaChunks": [
                                            {
                                                "mimeType": "audio/pcm;rate=16000",
                                                "data": msg["data"],
                                            }
                                        ]
                                    }
                                }
                            )
                        )
                    elif kind == "text" and isinstance(msg.get("text"), str):
                        txt = msg["text"].strip()[:600]
                        if not txt:
                            continue
                        if is_crisis_message(txt):
                            await client_ws.send_json(
                                {
                                    "type": "crisis",
                                    "reply": CRISIS_REPLY,
                                    "suggested_actions": suggest_actions(txt, crisis=True),
                                }
                            )
                        await upstream_ws.send(
                            json.dumps(
                                {
                                    "clientContent": {
                                        "turns": [{"role": "user", "parts": [{"text": txt}]}],
                                        "turnComplete": True,
                                    }
                                }
                            )
                        )

            async def upstream_to_client() -> None:
                nonlocal user_transcript_buf, bot_transcript_buf, breathing_sent_in_turn
                async for raw in upstream_ws:
                    try:
                        data = json.loads(raw.decode("utf-8") if isinstance(raw, bytes) else raw)
                    except (UnicodeDecodeError, json.JSONDecodeError):
                        continue

                    sc = data.get("serverContent")
                    if not isinstance(sc, dict):
                        continue

                    if sc.get("interrupted"):
                        bot_transcript_buf = ""
                        breathing_sent_in_turn = False
                        await client_ws.send_json({"type": "interrupted"})

                    model_turn = sc.get("modelTurn") or {}
                    for part in model_turn.get("parts") or []:
                        inline = part.get("inlineData") or {}
                        if inline.get("data") and str(inline.get("mimeType", "")).startswith("audio/"):
                            await client_ws.send_json({"type": "audio", "data": inline["data"]})

                    in_tx = (sc.get("inputTranscription") or {}).get("text")
                    if isinstance(in_tx, str) and in_tx:
                        user_transcript_buf = (user_transcript_buf + " " + in_tx).strip()[-500:]
                        await client_ws.send_json({"type": "transcript", "role": "user", "text": in_tx})
                        if is_crisis_message(user_transcript_buf):
                            await client_ws.send_json(
                                {
                                    "type": "crisis",
                                    "reply": CRISIS_REPLY,
                                    "suggested_actions": suggest_actions(user_transcript_buf, crisis=True),
                                }
                            )
                            user_transcript_buf = ""

                    out_tx = (sc.get("outputTranscription") or {}).get("text")
                    if isinstance(out_tx, str) and out_tx:
                        bot_transcript_buf = (bot_transcript_buf + " " + out_tx).strip()[-600:]
                        await client_ws.send_json({"type": "transcript", "role": "bot", "text": out_tx})
                        if not breathing_sent_in_turn and is_breathing_cue(bot_transcript_buf):
                            breathing_sent_in_turn = True
                            await client_ws.send_json(
                                {"type": "activity", "activity": "breathing", "pattern": "4-3-4"}
                            )

                    if sc.get("turnComplete"):
                        user_transcript_buf = ""
                        bot_transcript_buf = ""
                        breathing_sent_in_turn = False
                        await client_ws.send_json({"type": "turn_complete"})

            t1 = asyncio.create_task(client_to_upstream())
            t2 = asyncio.create_task(upstream_to_client())
            done, pending = await asyncio.wait([t1, t2], return_when=asyncio.FIRST_COMPLETED)
            for task in pending:
                task.cancel()
            for task in done:
                _ = task.exception() if not task.cancelled() else None

    except Exception as err:
        if type(err).__name__ != "WebSocketDisconnect":
            print(f"[Gemini Live Proxy] Session error: {type(err).__name__}: {err}")
            try:
                await client_ws.send_json(
                    {"type": "error", "message": "Koneksi suara Timu terputus. Coba klik tombol suara lagi."}
                )
            except Exception:
                pass
