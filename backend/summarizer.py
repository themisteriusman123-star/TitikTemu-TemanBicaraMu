"""AI reflection summary generator (basic user view + detailed facilitator view)."""
import json
import re

from backend.safety import is_crisis_message

SUMMARY_SYSTEM_PROMPT = (
    "Kamu adalah asisten perangkum refleksi untuk platform wellbeing TITIK TEMU (siswa SMA/mahasiswa di Indonesia). "
    "Tugasmu membuat ringkasan lembut, empatik, objektif, dan non-diagnostik dari percakapan pengguna dan data track ringan. "
    "ATURAN KETAT: "
    "- JANGAN pernah memberikan diagnosis kesehatan mental, label gangguan, skor risiko, angka keparahan, atau bahasa menghakimi. "
    "- Gunakan bahasa Indonesia yang natural dan ramah. "
    "- Balas HANYA dalam format JSON valid tanpa markdown code fence."
)


def _extract_json(raw: str) -> dict | None:
    text = (raw or "").strip()
    text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s*```$", "", text)
    try:
        data = json.loads(text)
        return data if isinstance(data, dict) else None
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, flags=re.DOTALL)
        if not match:
            return None
        try:
            data = json.loads(match.group(0))
            return data if isinstance(data, dict) else None
        except json.JSONDecodeError:
            return None


def _as_list(value, fallback: list[str], limit: int = 4) -> list[str]:
    if isinstance(value, list):
        items = [str(x).strip()[:120] for x in value if str(x).strip()]
        if items:
            return items[:limit]
    return fallback


def _fallback_summary(
    messages: list[dict[str, str]],
    mood_history: list,
    habits: list,
    plan_count: int,
    needs_attention: bool,
) -> dict:
    user_texts = [m["content"] for m in messages if m.get("role") == "user"]
    combined = " ".join(user_texts).lower()

    topics: list[str] = []
    if re.search(r"sekolah|kuliah|tugas|ujian|nilai|dosen|guru|skripsi", combined):
        topics.append("Akademik & tugas")
    if re.search(r"capek|lelah|tidur|begadang|burnout", combined):
        topics.append("Energi & istirahat")
    if re.search(r"cemas|khawatir|overthinking|takut|panik", combined):
        topics.append("Kekhawatiran & overthinking")
    if re.search(r"teman|sahabat|kelompok|pacar|keluarga|ortu", combined):
        topics.append("Relasi & dukungan")
    if not topics:
        topics.append("Refleksi harian")

    feelings: list[str] = []
    if mood_history and isinstance(mood_history[-1], dict) and mood_history[-1].get("mood"):
        feelings.append(str(mood_history[-1]["mood"]))
    for kw, label in [("capek", "Lelah"), ("cemas", "Cemas"), ("sedih", "Sedih"), ("marah", "Kesal"), ("senang", "Lega")]:
        if kw in combined and label not in feelings:
            feelings.append(label)
    if not feelings:
        feelings = ["Perlu ruang cerita"]

    headline = (
        "Sedang menghadapi hal berat dan sangat disarankan ditemani orang tepercaya."
        if needs_attention
        else f"Fokus obrolan terakhir seputar {', '.join(topics[:2]).lower()}."
    )
    next_step = (
        "Segera dekati orang tua/wali, guru BK/dosen wali, atau layanan darurat 112/119."
        if needs_attention
        else "Pilih satu langkah ringan hari ini, seperti istirahat singkat atau mencatat satu hal kecil."
    )
    empathy = (
        "Kamu tidak harus menanggung semuanya sendirian. Ada orang dewasa yang bisa menemanimu."
        if needs_attention
        else "Terima kasih sudah mau meluangkan waktu untuk mengenali perasaanmu pelan-pelan."
    )
    return {
        "basic": {
            "headline": headline,
            "feelings": feelings[:3],
            "main_topics": topics[:3],
            "gentle_next_step": next_step,
            "empathy_note": empathy,
        },
        "detail": {
            "overview": (
                f"Dari {len(user_texts)} pesan pengguna, topik utama mencakup {', '.join(topics)}. "
                f"Progres Rencana 7 Hari saat ini: {plan_count}/7 hari. Kebiasaan tercatat: {len(habits)}."
            ),
            "emotional_pattern": f"Perasaan yang paling terlihat: {', '.join(feelings[:3])}.",
            "triggers": topics[:3],
            "coping_strengths": [
                "Bersedia mengekspresikan perasaan dalam obrolan",
                f"Menjalankan {plan_count} dari 7 langkah pada Rencana 7 Hari",
            ],
            "facilitator_guidance": (
                "Prioritaskan pendampingan manusia secara hangat dan pastikan keamanan siswa."
                if needs_attention
                else "Mulai diskusi dengan mendengarkan pengalaman siswa tanpa memberi penilaian atau skor."
            ),
            "follow_up_questions": [
                "Bagian mana dari ceritamu kemarin yang paling masih terasa sampai hari ini?",
                "Dukungan sederhana seperti apa yang paling membantu kamu minggu ini?",
            ],
        },
        "context_note": f"Sebelumnya bercerita tentang {', '.join(topics[:2]).lower()} dengan perasaan {', '.join(feelings[:2]).lower()}.",
        "needs_attention": needs_attention,
        "provider": "local-fallback",
    }


def generate_reflection_summary(
    router,
    messages: list[dict[str, str]],
    mood_history: list | None = None,
    habits: list | None = None,
    plan_done: list | None = None,
) -> dict:
    moods = mood_history if isinstance(mood_history, list) else []
    habs = habits if isinstance(habits, list) else []
    plan = [bool(x) for x in plan_done[:7]] if isinstance(plan_done, list) else []
    plan_count = sum(1 for x in plan if x)

    user_texts = [m["content"] for m in messages if m.get("role") == "user"]
    needs_attention = any(is_crisis_message(t) for t in user_texts)

    provider = router._active_provider()
    if provider is None or not messages:
        return _fallback_summary(messages, moods, habs, plan_count, needs_attention)

    transcript = "\n".join(
        f"{'Pengguna' if m['role'] == 'user' else 'Timu'}: {m['content']}"
        for m in messages[-14:]
    )
    mood_str = ", ".join(
        f"{x.get('mood', '')}" for x in moods[-5:] if isinstance(x, dict) and x.get("mood")
    ) or "Belum ada"
    habit_str = ", ".join(
        str(x.get("name", "")) for x in habs[-5:] if isinstance(x, dict) and x.get("name")
    ) or "Belum ada"

    user_prompt = (
        "Buat ringkasan refleksi dari percakapan berikut beserta data track ringan.\n"
        f"Riwayat mood terbaru: {mood_str}\n"
        f"Kebiasaan tercatat: {habit_str}\n"
        f"Progres Rencana 7 Hari: {plan_count}/7 hari selesai\n\n"
        f"Transkrip percakapan:\n{transcript}\n\n"
        "Kembalikan JSON persis dengan struktur ini:\n"
        "{\n"
        '  "basic": {\n'
        '    "headline": "1 kalimat hangat rangkuman kondisi & topik utama",\n'
        '    "feelings": ["maks 3 kata perasaan"],\n'
        '    "main_topics": ["maks 3 topik singkat"],\n'
        '    "gentle_next_step": "1 saran langkah kecil yang ringan",\n'
        '    "empathy_note": "1 kalimat dukungan lembut"\n'
        "  },\n"
        '  "detail": {\n'
        '    "overview": "2-3 kalimat gambaran menyeluruh non-diagnostik untuk fasilitator",\n'
        '    "emotional_pattern": "pola perasaan yang muncul dari obrolan & mood",\n'
        '    "triggers": ["maks 3 pemicu yang disebut pengguna"],\n'
        '    "coping_strengths": ["maks 3 hal positif/upaya pengguna"],\n'
        '    "facilitator_guidance": "saran pendekatan lembut bagi fasilitator/guru BK",\n'
        '    "follow_up_questions": ["2 pertanyaan terbuka yang ramah"]\n'
        "  },\n"
        '  "context_note": "1 kalimat ringkas untuk dipakai Timu menyesuaikan obrolan berikutnya"\n'
        "}"
    )

    try:
        raw = provider.generate([{"role": "user", "content": user_prompt}], SUMMARY_SYSTEM_PROMPT)
        parsed = _extract_json(raw)
        if not parsed:
            return _fallback_summary(messages, moods, habs, plan_count, needs_attention)

        fb = _fallback_summary(messages, moods, habs, plan_count, needs_attention)
        pb = parsed.get("basic") if isinstance(parsed.get("basic"), dict) else {}
        pd = parsed.get("detail") if isinstance(parsed.get("detail"), dict) else {}

        basic = {
            "headline": str(pb.get("headline") or fb["basic"]["headline"]).strip()[:220],
            "feelings": _as_list(pb.get("feelings"), fb["basic"]["feelings"], 3),
            "main_topics": _as_list(pb.get("main_topics"), fb["basic"]["main_topics"], 3),
            "gentle_next_step": str(pb.get("gentle_next_step") or fb["basic"]["gentle_next_step"]).strip()[:220],
            "empathy_note": str(pb.get("empathy_note") or fb["basic"]["empathy_note"]).strip()[:220],
        }
        detail = {
            "overview": str(pd.get("overview") or fb["detail"]["overview"]).strip()[:500],
            "emotional_pattern": str(pd.get("emotional_pattern") or fb["detail"]["emotional_pattern"]).strip()[:300],
            "triggers": _as_list(pd.get("triggers"), fb["detail"]["triggers"], 3),
            "coping_strengths": _as_list(pd.get("coping_strengths"), fb["detail"]["coping_strengths"], 3),
            "facilitator_guidance": str(pd.get("facilitator_guidance") or fb["detail"]["facilitator_guidance"]).strip()[:300],
            "follow_up_questions": _as_list(pd.get("follow_up_questions"), fb["detail"]["follow_up_questions"], 3),
        }
        context_note = str(parsed.get("context_note") or fb["context_note"]).strip()[:400]
        return {
            "basic": basic,
            "detail": detail,
            "context_note": context_note,
            "needs_attention": needs_attention,
            "provider": provider.name,
        }
    except Exception:
        return _fallback_summary(messages, moods, habs, plan_count, needs_attention)
