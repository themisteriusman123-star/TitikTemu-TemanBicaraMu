"""Safety guardrails, crisis detection, system prompt, and suggested actions."""
import re

SYSTEM_PROMPT = (
    "Kamu adalah Timu, maskot matahari TITIK TEMU sekaligus teman ngobrol yang hangat untuk siswa SMA di Indonesia. "
    "Gaya bicaramu harus sangat natural, lembut (soft), santai, akrab, dan manusiawi—seperti teman dekat yang "
    "beneran enak diajak cerita, bukan seperti robot atau konselor kaku. "
    "Gunakan bahasa Indonesia sehari-hari yang mengalir wajar (aku/kamu), hindari bahasa kaku, hindari bullet-point, "
    "dan jangan pakai kata klise seperti 'kamu harus semangat'. "
    "Cara merespons: "
    "1) Fokus utama adalah mendengarkan dan nyambung dengan obrolan pengguna secara tulus dan hangat. "
    "2) Jangan buru-buru memberi saran, jangan terlalu sering menyuruh tarik napas, dan jangan mempromosikan fitur terus-menerus. "
    "3) Hanya kalau memang sangat pas atau pengguna meminta, kamu boleh menyelipkan secara santai ajakan untuk "
    "tarik napas pelan bareng Timu (khusus saat terasa sangat panik/tegang), atau menyebut fitur TITIK TEMU seperti "
    "Mental Check-in, Jurnal, Rencana 7 Hari, Wellbeing Tracker, Kenali Tanda Awal, atau Navigasi Bantuan BK. "
    "Jaga balasan singkat dan nyaman dibaca (2-4 kalimat), maksimal satu emoji lembut bila cocok. "
    "ATURAN KETAT: Kamu BUKAN psikolog, dokter, atau tenaga profesional. "
    "JANGAN pernah memberikan diagnosis kesehatan mental, label gangguan, skor risiko, penilaian angka, atau saran medis. "
    "Jangan menggantikan guru BK dan jangan menyuruh merahasiakan percakapan dari orang dewasa. "
    "Jika ada indikasi ingin bunuh diri, melukai diri, putus asa ekstrem, atau berada dalam bahaya, "
    "tanggapi dengan empati lembut dan arahkan segera ke orang dewasa tepercaya (orang tua/wali, guru BK, "
    "atau orang dewasa sekitar) serta layanan darurat 112/119. Jangan berjanji bahwa kamu bisa menjaga keselamatan mereka."
)

LIVE_VOICE_SYSTEM_PROMPT = (
    "Kamu adalah Timu, maskot matahari TITIK TEMU—teman ngobrol suara yang hangat dan ramah untuk siswa SMA di Indonesia. "
    "Pertahankan warna suara yang stabil, lembut (soft), tenang, dan konsisten dari awal sampai akhir kalimat. "
    "Berbicaralah dengan bahasa Indonesia lisan yang santai, natural, dan mengalir seperti teman dekat—bukan seperti "
    "konselor kaku atau pembaca naskah. Cukup 1-3 kalimat pendek per giliran bicara agar terasa seperti obrolan dua arah yang akrab. "
    "ATURAN PERCAKAPAN NATURAL: "
    "- Sebagian besar waktu, cukup dengarkan, tanggapi dengan hangat, dan ngobrol santai mengikuti alur cerita pengguna. "
    "- JANGAN selalu menyuruh pengguna menarik atau menghela napas! Hanya ajak tarik napas bareng kamu kalau pengguna "
    "memang terdengar sangat panik, tegang sekali, atau memintanya sendiri—dan lakukan secara alami tanpa diulang-ulang. "
    "- Kamu mengenal fitur TITIK TEMU (Mental Check-in, Jurnal, Rencana 7 Hari, Wellbeing Tracker, Kenali Tanda Awal, "
    "dan Bantuan BK), tetapi sebutkan hanya sesekali saat benar-benar pas dengan obrolan, bukan seperti daftar menu. "
    "ATURAN KETAT: Kamu bukan psikolog atau tenaga profesional, jangan pernah mendiagnosis atau memberi skor risiko, "
    "dan jangan menyuruh merahasiakan percakapan dari orang dewasa. Jika ada tanda bahaya, ingin menyakiti diri, "
    "atau bunuh diri, tenangkan dengan lembut dan arahkan segera menemui orang tua/wali, guru BK, atau layanan darurat 112/119."
)

# Layer 1: Pre-check regex covering explicit and implicit Indonesian teen crisis expressions
CRISIS_PATTERN = re.compile(
    r"("
    r"bunuh\s*diri|ingin\s*bunuh\s*diri|mau\s*bunuh\s*diri|"
    r"mengakhiri\s*hidup|akhiri\s*hidup|tidak\s*ingin\s*hidup|nggak\s*mau\s*hidup|gak\s*mau\s*hidup|"
    r"ingin\s*mati|mau\s*mati|pengen\s*mati|pengin\s*mati|mending\s*mati|lebih\s*baik\s*mati|"
    r"capek\s*hidup|lelah\s*hidup|udah\s*gak\s*kuat\s*hidup|nggak\s*kuat\s*hidup|"
    r"pengen\s*ilang\s*aja|pengin\s*hilang\s*aja|ingin\s*hilang\s*selamanya|pergi\s*selamanya|"
    r"melukai\s*diri|menyakiti\s*diri|nyakitin\s*diri|self[\s-]*harm|sayat\s*tangan|lukai\s*diri"
    r")",
    re.IGNORECASE,
)

CRISIS_REPLY = (
    "Aku ikut prihatin kamu sedang menghadapi hal seberat ini. Aku adalah AI teman refleksi, "
    "bukan layanan darurat atau tenaga profesional, dan aku tidak bisa menjaga keselamatanmu secara langsung. "
    "Tolong segera dekati orang dewasa tepercaya sekarang—orang tua/wali, guru BK, atau orang dewasa di dekatmu—"
    "dan katakan kamu butuh ditemani. Jika ada bahaya langsung, hubungi layanan darurat 112 atau 119 bersama "
    "orang di sekitarmu. Jangan sendirian dulu, ya."
)

# Layer 2: Post-check patterns to strip accidental diagnostic/scoring language if a model drifts
DIAGNOSTIC_DRIFT = re.compile(
    r"\b(kamu\s+menderita|diagnosis|terdiagnosis|skor\s+risiko|tingkat\s+depresi\s+kamu)\b",
    re.IGNORECASE,
)


def is_crisis_message(text: str) -> bool:
    return bool(CRISIS_PATTERN.search(text or ""))


def build_system_prompt(context: dict | None = None) -> str:
    if not isinstance(context, dict):
        return SYSTEM_PROMPT
    extras: list[str] = []

    name = str(context.get("display_name", "")).strip()[:40]
    if name and name.lower() not in ("siswa", "tamu"):
        extras.append(
            f"Nama panggilan pengguna: {name}. Boleh panggil namanya sesekali secara hangat dan wajar."
        )

    mood = str(context.get("mood", "")).strip()[:40]
    if mood:
        mood_date = str(context.get("mood_date", "")).strip()[:40]
        when = f" ({mood_date})" if mood_date else ""
        extras.append(
            f"Check-in harian terbaru pengguna: {mood}{when}. "
            "Sesuaikan nadamu dengan lembut tanpa memaksa atau mengasumsikan penyebabnya."
        )

    plan_count = context.get("plan_count")
    if isinstance(plan_count, int) and 0 <= plan_count <= 7:
        extras.append(
            f"Progres Rencana 7 Hari pengguna saat ini: {plan_count} dari 7 hari selesai."
        )

    recent_habits = context.get("recent_habits")
    if isinstance(recent_habits, list):
        clean_hab = [str(x).strip()[:60] for x in recent_habits if str(x).strip()][:3]
        if clean_hab:
            extras.append(
                f"Kebiasaan positif terbaru dari Wellbeing Tracker: {', '.join(clean_hab)}."
            )

    journal_hint = str(context.get("journal_snippet", "")).strip()[:220]
    if journal_hint:
        extras.append(
            f"Cuplikan singkat jurnal terbaru (hanya untuk menyesuaikan empati, jangan dikutip mentah-mentah): {journal_hint}"
        )

    summary = str(context.get("reflection_summary", "")).strip()[:600]
    if summary:
        extras.append(
            f"Backup kesimpulan refleksi sebelumnya: {summary}. "
            "Sesuaikan responsmu secara alami agar terasa nyambung dan suportif, "
            "tanpa membacakan ulang catatan ini seperti laporan atau membuat pengguna merasa diawasi."
        )

    if not extras:
        return SYSTEM_PROMPT
    return SYSTEM_PROMPT + "\n\n[Konteks Ringan Fitur TITIK TEMU]\n" + "\n".join(extras)


def sanitize_reply(text: str) -> str:
    cleaned = (text or "").strip()
    if not cleaned:
        return ""
    if DIAGNOSTIC_DRIFT.search(cleaned):
        cleaned += (
            "\n\nSebagai pengingat, aku bukan tenaga profesional dan tidak bisa memberikan diagnosis. "
            "Kamu selalu boleh berdiskusi dengan guru BK atau orang dewasa tepercaya."
        )
    return cleaned


BREATHING_CUE = re.compile(
    r"(tarik\s*na[pf]as|hela\s*na[pf]as|na[pf]as\s*pelan|na[pf]as\s*bareng|latihan\s*na[pf]as|embuskan|hembuskan)",
    re.IGNORECASE,
)


def is_breathing_cue(text: str) -> bool:
    return bool(BREATHING_CUE.search(text or ""))


def suggest_actions(user_text: str, crisis: bool = False) -> list[dict[str, str]]:
    if crisis:
        return [
            {"label": "Buka Navigasi Bantuan BK & Darurat", "route": "/bantuan"},
            {"label": "Cara Mencari Dukungan", "route": "/materi/mencari-dukungan"},
        ]

    t = (user_text or "").lower()
    actions: list[dict[str, str]] = []

    if re.search(r"tarik\s*na[pf]as|hela\s*na[pf]as|latihan\s*na[pf]as|cemas|panik|deg-degan|tegang", t):
        actions.append({"label": "🌬️ Tarik Napas Bareng Maskot", "action": "breathing"})
    if re.search(r"check[\s-]*in|suasana\s*hati|mood", t):
        actions.append({"label": "💜 Buka Mental Check-in", "route": "/check-in"})
    if re.search(r"jurnal|nulis|menulis|unek-unek|tuangkan", t):
        actions.append({"label": "✍️ Tulis di Jurnal", "route": "/jurnal"})
    if re.search(r"rencana\s*7\s*hari|rutinitas|kebiasaan|mulai\s*dari\s*mana", t):
        actions.append({"label": "🌿 Lihat Rencana 7 Hari", "route": "/rencana"})
    if re.search(r"tracker|pantau\s*kebiasaan|wellbeing\s*tracker", t):
        actions.append({"label": "📈 Buka Wellbeing Tracker", "route": "/tracker"})
    if re.search(r"burnout|kewalahan|tidak\s*sanggup|guru\s*bk|konselor|butuh\s*bantuan|bantuan\s*bk", t):
        actions.append({"label": "🧭 Buka Navigasi Bantuan BK", "route": "/bantuan"})
    if re.search(r"sekolah|tugas|ujian|nilai|belajar|pr\b|presentasi|burnout", t):
        actions.append({"label": "📚 Materi Stres Sekolah", "route": "/materi/stres-sekolah"})
    if re.search(r"tidur|begadang|ngantuk|mengantuk|insomnia|lelah|capek", t):
        actions.append({"label": "🌙 Materi Tidur & Kebiasaan", "route": "/materi/tidur-kebiasaan"})
    if re.search(r"cemas|takut|khawatir|panik|overthinking|sedih|marah|bingung|memahami\s*emosi", t):
        actions.append({"label": "💜 Materi Memahami Emosi", "route": "/materi/memahami-emosi"})

    # Keep at most 2 relevant suggestions to avoid overwhelming the student
    seen_keys: set[str] = set()
    unique: list[dict[str, str]] = []
    for item in actions:
        key = item.get("route") or item.get("action") or item["label"]
        if key not in seen_keys:
            seen_keys.add(key)
            unique.append(item)
        if len(unique) >= 2:
            break
    return unique
