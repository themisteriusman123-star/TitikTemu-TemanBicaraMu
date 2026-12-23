"""Local SQLite storage for AI reflection backups, student track data, and facilitator sessions."""
from datetime import datetime, timezone
from pathlib import Path
import json
import secrets
import sqlite3
import threading
import time


def _now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M")


class DataStore:
    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=10)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS students (
                    student_id TEXT PRIMARY KEY,
                    display_name TEXT NOT NULL DEFAULT 'Siswa',
                    latest_mood TEXT NOT NULL DEFAULT '',
                    mood_history TEXT NOT NULL DEFAULT '[]',
                    habits TEXT NOT NULL DEFAULT '[]',
                    plan_done TEXT NOT NULL DEFAULT '[]',
                    plan_count INTEGER NOT NULL DEFAULT 0,
                    summary_basic TEXT NOT NULL DEFAULT '{}',
                    summary_detail TEXT NOT NULL DEFAULT '{}',
                    context_note TEXT NOT NULL DEFAULT '',
                    needs_attention INTEGER NOT NULL DEFAULT 0,
                    chat_turns INTEGER NOT NULL DEFAULT 0,
                    facilitator_note TEXT NOT NULL DEFAULT '',
                    is_demo INTEGER NOT NULL DEFAULT 0,
                    updated_at TEXT NOT NULL DEFAULT ''
                );

                CREATE TABLE IF NOT EXISTS facilitator_sessions (
                    token TEXT PRIMARY KEY,
                    username TEXT NOT NULL,
                    expires_at REAL NOT NULL
                );
                """
            )
            count = conn.execute("SELECT COUNT(*) FROM students").fetchone()[0]
            if count == 0:
                self._seed_demo_records(conn)
            conn.commit()

    def _seed_demo_records(self, conn: sqlite3.Connection) -> None:
        now = _now_iso()
        demos = [
            {
                "student_id": "DEMO-01",
                "display_name": "Nadia (Contoh)",
                "latest_mood": "Lelah",
                "mood_history": [
                    {"mood": "Cemas", "emoji": "😟", "date": "20/12/2026 08.15"},
                    {"mood": "Lelah", "emoji": "😔", "date": "22/12/2026 19.40"},
                    {"mood": "Biasa saja", "emoji": "😐", "date": "23/12/2026 07.20"},
                ],
                "habits": [
                    {"name": "Aku sempat beristirahat.", "date": "22/12/2026"},
                    {"name": "Aku tidur cukup.", "date": "23/12/2026"},
                ],
                "plan_done": [True, True, True, False, False, False, False],
                "plan_count": 3,
                "summary_basic": {
                    "headline": "Lagi cukup capek sama tugas minggu ini, tapi sudah mulai coba ambil jeda.",
                    "feelings": ["Lelah", "Sedikit kewalahan"],
                    "main_topics": ["Tugas sekolah", "Waktu istirahat"],
                    "gentle_next_step": "Bagi satu tugas besar jadi dua bagian kecil dan istirahat 5 menit.",
                    "empathy_note": "Wajar banget merasa capek saat banyak hal menumpuk. Kamu sudah mulai langkah yang baik.",
                },
                "summary_detail": {
                    "overview": "Siswa bercerita tentang kelelahan menghadapi beberapa tugas dan ulangan berdekatan. Mulai terbuka untuk mengatur ritme istirahat.",
                    "emotional_pattern": "Cenderung merasa cemas di awal minggu lalu lelah secara energi; membaik sedikit setelah istirahat.",
                    "triggers": ["Tenggat tugas berdekatan", "Begadang mengerjakan PR"],
                    "coping_strengths": ["Mau mengenali rasa lelah", "Sudah menyelesaikan 3 hari Rencana 7 Hari"],
                    "facilitator_guidance": "Cocok diajak ngobrol santai tentang prioritas tugas tanpa menambah tekanan performa.",
                    "follow_up_questions": [
                        "Bagian tugas mana yang paling terasa menguras tenaga minggu ini?",
                        "Apakah waktu tidur beberapa hari terakhir terasa cukup membantu?",
                    ],
                },
                "context_note": "Sebelumnya merasa lelah karena tugas berdekatan dan mulai mencoba mengambil jeda istirahat singkat.",
                "needs_attention": 0,
                "chat_turns": 6,
                "facilitator_note": "Data contoh untuk pratinjau tampilan fasilitator.",
            },
            {
                "student_id": "DEMO-02",
                "display_name": "Raka (Contoh)",
                "latest_mood": "Cemas",
                "mood_history": [
                    {"mood": "Biasa saja", "emoji": "😐", "date": "19/12/2026 14.00"},
                    {"mood": "Cemas", "emoji": "😟", "date": "23/12/2026 10.10"},
                ],
                "habits": [
                    {"name": "Aku berbicara dengan orang lain.", "date": "23/12/2026"},
                ],
                "plan_done": [True, False, False, False, False, False, False],
                "plan_count": 1,
                "summary_basic": {
                    "headline": "Sedang kepikiran presentasi kelas dan hubungan dengan teman.",
                    "feelings": ["Cemas", "Ragu"],
                    "main_topics": ["Presentasi", "Pertemanan"],
                    "gentle_next_step": "Latihan bicara pelan sekali di depan cermin atau bersama teman dekat.",
                    "empathy_note": "Gugup sebelum tampil atau saat hubungan terasa renggang itu sangat manusiawi.",
                },
                "summary_detail": {
                    "overview": "Siswa mengungkapkan rasa gugup menjelang presentasi kelompok dan kekhawatiran soal komunikasi dengan teman.",
                    "emotional_pattern": "Tercatat perasaan cemas terutama menjelang aktivitas sosial di kelas.",
                    "triggers": ["Presentasi di depan kelas", "Miskomunikasi kelompok"],
                    "coping_strengths": ["Mampu mengungkapkan kekhawatiran lewat cerita", "Mulai mencoba berinteraksi dengan orang tepercaya"],
                    "facilitator_guidance": "Tawarkan ruang obrolan suportif dan bantu siswa memilih kalimat sederhana untuk berkomunikasi dengan kelompok.",
                    "follow_up_questions": [
                        "Hal apa yang paling membuatmu merasa tidak nyaman saat presentasi?",
                        "Ada teman atau guru yang membuatmu merasa lebih tenang untuk diajak diskusi?",
                    ],
                },
                "context_note": "Sempat merasa cemas tentang presentasi kelas dan komunikasi dengan teman kelompok.",
                "needs_attention": 0,
                "chat_turns": 4,
                "facilitator_note": "",
            },
        ]
        for item in demos:
            conn.execute(
                """
                INSERT INTO students (
                    student_id, display_name, latest_mood, mood_history, habits,
                    plan_done, plan_count, summary_basic, summary_detail, context_note,
                    needs_attention, chat_turns, facilitator_note, is_demo, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?)
                """,
                (
                    item["student_id"],
                    item["display_name"],
                    item["latest_mood"],
                    json.dumps(item["mood_history"], ensure_ascii=False),
                    json.dumps(item["habits"], ensure_ascii=False),
                    json.dumps(item["plan_done"]),
                    item["plan_count"],
                    json.dumps(item["summary_basic"], ensure_ascii=False),
                    json.dumps(item["summary_detail"], ensure_ascii=False),
                    item["context_note"],
                    item["needs_attention"],
                    item["chat_turns"],
                    item["facilitator_note"],
                    now,
                ),
            )

    # --- Facilitator session management ---
    def create_session(self, username: str, ttl_sec: int = 8 * 3600) -> str:
        token = secrets.token_urlsafe(32)
        expires_at = time.time() + ttl_sec
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM facilitator_sessions WHERE expires_at < ?", (time.time(),))
            conn.execute(
                "INSERT INTO facilitator_sessions (token, username, expires_at) VALUES (?, ?, ?)",
                (token, username, expires_at),
            )
            conn.commit()
        return token

    def verify_session(self, token: str) -> str | None:
        if not token:
            return None
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT username, expires_at FROM facilitator_sessions WHERE token = ?",
                (token,),
            ).fetchone()
            if not row:
                return None
            if row["expires_at"] < time.time():
                conn.execute("DELETE FROM facilitator_sessions WHERE token = ?", (token,))
                conn.commit()
                return None
            return str(row["username"])

    def delete_session(self, token: str) -> None:
        if not token:
            return
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM facilitator_sessions WHERE token = ?", (token,))
            conn.commit()

    # --- Student tracking & AI summary backups ---
    def upsert_student_track(
        self,
        student_id: str,
        display_name: str = "Siswa",
        mood_history: list | None = None,
        habits: list | None = None,
        plan_done: list | None = None,
    ) -> dict:
        sid = (student_id or "").strip()[:32]
        if not sid:
            raise ValueError("student_id tidak boleh kosong.")
        name = (display_name or "Siswa").strip()[:48] or "Siswa"
        now = _now_iso()

        moods = mood_history if isinstance(mood_history, list) else []
        moods = moods[-30:]
        latest_mood = str(moods[-1].get("mood", "")).strip()[:40] if moods and isinstance(moods[-1], dict) else ""

        clean_habits = habits[-30:] if isinstance(habits, list) else []
        clean_plan = [bool(x) for x in plan_done[:7]] if isinstance(plan_done, list) else []
        while len(clean_plan) < 7:
            clean_plan.append(False)
        plan_count = sum(1 for x in clean_plan if x)

        with self._lock, self._connect() as conn:
            existing = conn.execute("SELECT student_id FROM students WHERE student_id = ?", (sid,)).fetchone()
            if existing:
                conn.execute(
                    """
                    UPDATE students
                    SET display_name = ?, latest_mood = ?, mood_history = ?,
                        habits = ?, plan_done = ?, plan_count = ?, updated_at = ?
                    WHERE student_id = ?
                    """,
                    (
                        name,
                        latest_mood,
                        json.dumps(moods, ensure_ascii=False),
                        json.dumps(clean_habits, ensure_ascii=False),
                        json.dumps(clean_plan),
                        plan_count,
                        now,
                        sid,
                    ),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO students (
                        student_id, display_name, latest_mood, mood_history,
                        habits, plan_done, plan_count, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        sid,
                        name,
                        latest_mood,
                        json.dumps(moods, ensure_ascii=False),
                        json.dumps(clean_habits, ensure_ascii=False),
                        json.dumps(clean_plan),
                        plan_count,
                        now,
                    ),
                )
            conn.commit()
        return {"student_id": sid, "updated_at": now}

    def save_student_summary(
        self,
        student_id: str,
        display_name: str,
        summary_basic: dict,
        summary_detail: dict,
        context_note: str,
        needs_attention: bool,
        chat_turns: int,
        mood_history: list | None = None,
        habits: list | None = None,
        plan_done: list | None = None,
    ) -> dict:
        sid = (student_id or "").strip()[:32]
        if not sid:
            raise ValueError("student_id tidak boleh kosong.")
        name = (display_name or "Siswa").strip()[:48] or "Siswa"
        now = _now_iso()

        with self._lock, self._connect() as conn:
            existing = conn.execute(
                "SELECT mood_history, habits, plan_done, plan_count, latest_mood FROM students WHERE student_id = ?",
                (sid,),
            ).fetchone()

            if mood_history is not None:
                moods = mood_history[-30:]
                latest_mood = str(moods[-1].get("mood", "")).strip()[:40] if moods and isinstance(moods[-1], dict) else ""
            elif existing:
                moods = json.loads(existing["mood_history"] or "[]")
                latest_mood = existing["latest_mood"]
            else:
                moods, latest_mood = [], ""

            if habits is not None:
                clean_habits = habits[-30:]
            elif existing:
                clean_habits = json.loads(existing["habits"] or "[]")
            else:
                clean_habits = []

            if plan_done is not None:
                clean_plan = [bool(x) for x in plan_done[:7]]
                while len(clean_plan) < 7:
                    clean_plan.append(False)
                plan_count = sum(1 for x in clean_plan if x)
            elif existing:
                clean_plan = json.loads(existing["plan_done"] or "[]")
                plan_count = int(existing["plan_count"] or 0)
            else:
                clean_plan = [False] * 7
                plan_count = 0

            if existing:
                conn.execute(
                    """
                    UPDATE students
                    SET display_name = ?, latest_mood = ?, mood_history = ?,
                        habits = ?, plan_done = ?, plan_count = ?,
                        summary_basic = ?, summary_detail = ?, context_note = ?,
                        needs_attention = ?, chat_turns = ?, updated_at = ?
                    WHERE student_id = ?
                    """,
                    (
                        name,
                        latest_mood,
                        json.dumps(moods, ensure_ascii=False),
                        json.dumps(clean_habits, ensure_ascii=False),
                        json.dumps(clean_plan),
                        plan_count,
                        json.dumps(summary_basic, ensure_ascii=False),
                        json.dumps(summary_detail, ensure_ascii=False),
                        context_note[:600],
                        1 if needs_attention else 0,
                        int(chat_turns),
                        now,
                        sid,
                    ),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO students (
                        student_id, display_name, latest_mood, mood_history, habits,
                        plan_done, plan_count, summary_basic, summary_detail, context_note,
                        needs_attention, chat_turns, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        sid,
                        name,
                        latest_mood,
                        json.dumps(moods, ensure_ascii=False),
                        json.dumps(clean_habits, ensure_ascii=False),
                        json.dumps(clean_plan),
                        plan_count,
                        json.dumps(summary_basic, ensure_ascii=False),
                        json.dumps(summary_detail, ensure_ascii=False),
                        context_note[:600],
                        1 if needs_attention else 0,
                        int(chat_turns),
                        now,
                    ),
                )
            conn.commit()
        return {"student_id": sid, "updated_at": now}

    def list_students(self) -> list[dict]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM students ORDER BY needs_attention DESC, updated_at DESC"
            ).fetchall()
        result: list[dict] = []
        for r in rows:
            moods = json.loads(r["mood_history"] or "[]")
            habits = json.loads(r["habits"] or "[]")
            basic = json.loads(r["summary_basic"] or "{}")
            result.append(
                {
                    "student_id": r["student_id"],
                    "display_name": r["display_name"],
                    "latest_mood": r["latest_mood"],
                    "mood_count": len(moods),
                    "habit_count": len(habits),
                    "plan_count": r["plan_count"],
                    "chat_turns": r["chat_turns"],
                    "has_summary": bool(basic.get("headline")),
                    "headline": basic.get("headline", ""),
                    "main_topics": basic.get("main_topics", []),
                    "needs_attention": bool(r["needs_attention"]),
                    "is_demo": bool(r["is_demo"]),
                    "updated_at": r["updated_at"],
                }
            )
        return result

    def get_student(self, student_id: str) -> dict | None:
        with self._lock, self._connect() as conn:
            r = conn.execute("SELECT * FROM students WHERE student_id = ?", (student_id,)).fetchone()
        if not r:
            return None
        return {
            "student_id": r["student_id"],
            "display_name": r["display_name"],
            "latest_mood": r["latest_mood"],
            "mood_history": json.loads(r["mood_history"] or "[]"),
            "habits": json.loads(r["habits"] or "[]"),
            "plan_done": json.loads(r["plan_done"] or "[]"),
            "plan_count": r["plan_count"],
            "summary_basic": json.loads(r["summary_basic"] or "{}"),
            "summary_detail": json.loads(r["summary_detail"] or "{}"),
            "context_note": r["context_note"],
            "needs_attention": bool(r["needs_attention"]),
            "chat_turns": r["chat_turns"],
            "facilitator_note": r["facilitator_note"],
            "is_demo": bool(r["is_demo"]),
            "updated_at": r["updated_at"],
        }

    def save_facilitator_note(self, student_id: str, note: str) -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "UPDATE students SET facilitator_note = ? WHERE student_id = ?",
                ((note or "").strip()[:1000], student_id),
            )
            conn.commit()
            return cur.rowcount > 0

    def delete_student(self, student_id: str) -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM students WHERE student_id = ?", (student_id,))
            conn.commit()
            return cur.rowcount > 0
