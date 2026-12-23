# ROADMAP Pengembangan TITIK TEMU

Dokumen ini berisi rencana pengembangan **TITIK TEMU** dari sisi **arsitektur, endpoint API keseluruhan, pengembangan AI, fitur web, dan kesiapan deploy**. Dirancang sebagai acuan untuk melanjutkan pengerjaan di sesi/chat berikutnya.

> **Prinsip Utama Proyek**: Privat (*local-first*), empatik, non-diagnostik, tanpa skor risiko, dan aman untuk siswa SMA di Indonesia.

---

## 1. Arsitektur Keseluruhan

```mermaid
flowchart LR
    U["Siswa (Browser / PWA)"] --> FE["Frontend SPA (public/)"]
    FE -- "Simpan Lokal (Check-in, Jurnal, Plan)" --> LS[("localStorage")]
    FE -- "HTTPS API Request" --> API["Backend API (server.py / Serverless)"]
    API --> RL["Rate Limiter & Validasi Input"]
    RL --> SG["Safety Guardrails (Deteksi Krisis & Filter)"]
    SG -- "Terdeteksi Krisis" --> CR["Balasan Darurat Statis + Kartu Bantuan"]
    SG -- "Aman" --> PR{"AI Provider Router"}
    PR -- "Utama (Produksi)" --> CLOUD["Cloud LLM API (mis. Gemini API)"]
    PR -- "Plan B (Self-Hosted)" --> OLLAMA["Ollama Lokal (qwen3.5:4b)"]
    FE -. "Jika Offline / Static Mode" .-> FB["Simulasi Lokal (prototypeReply)"]
```

---

## 2. Desain Endpoint Keseluruhan (API Contract)

Semua endpoint berada di bawah prefix `/api/*`, berformat JSON (`UTF-8`), tidak menyimpan isi percakapan pengguna di server/database, dan dilindungi *rate limiting*.

### Ringkasan Endpoint

| Method | Endpoint | Fungsi Utama | Prioritas |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/health` | Cek kesehatan server (untuk Docker `HEALTHCHECK` / monitoring) | **Fase 1 (Wajib)** |
| `GET` | `/api/status` | Cek mode AI aktif (`cloud`, `ollama`, atau `simulation`) & dukungan streaming | **Fase 1 (Wajib)** |
| `GET` | `/api/resources` | Daftar jalur bantuan & nomor darurat Indonesia (terpusat) | **Fase 1 (Wajib)** |
| `POST` | `/api/chat` | Mengirim percakapan ke AI (non-streaming) + konteks mood & saran aksi | **Fase 2 (Wajib)** |
| `POST` | `/api/chat/stream` | Mengirim percakapan ke AI dengan respons *streaming* (SSE / kata per kata) | **Fase 2 (Wajib)** |
| `POST` | `/api/reflect/prompt` | Menghasilkan 1 pertanyaan pemantik jurnal sesuai mood hari ini | Opsional (Fase 3) |
| `POST` | `/api/plan/suggest` | Menghasilkan saran Rencana 7 Hari yang dipersonalisasi sesuai fokus siswa | Opsional (Fase 3) |

---

### Detail Kontrak Endpoint

#### 1. `GET /api/health`
- **Response `200 OK`**:
```json
{
  "ok": true,
  "service": "titik-temu",
  "uptime_sec": 3600
}
```

#### 2. `GET /api/status`
- **Response `200 OK`**:
```json
{
  "available": true,
  "provider": "gemini",
  "model": "gemini-2.5-flash",
  "streaming": true,
  "fallback_mode": "simulation"
}
```

#### 3. `GET /api/resources`
- **Response `200 OK`**:
```json
{
  "emergency": [
    { "name": "Layanan Darurat Nasional", "contact": "112", "note": "Bahaya langsung / kondisi darurat" },
    { "name": "Layanan Medis Darurat", "contact": "119", "note": "Bantuan medis darurat" }
  ],
  "support_tips": [
    "Hubungi guru BK atau wali kelas di sekolahmu.",
    "Ajak teman yang kamu percaya saat menemui orang dewasa."
  ]
}
```

#### 4. `POST /api/chat`
- **Request Body**:
```json
{
  "messages": [
    { "role": "user", "content": "Aku lagi capek banget sama tugas sekolah." }
  ],
  "context": {
    "mood": "Lelah",
    "source": "floating_chat"
  }
}
```
  - Validasi: maks 16 pesan, tiap pesan maks 1.200 karakter, `context` opsional (dikirim hanya jika pengguna mengizinkan).
- **Response `200 OK` (Normal)**:
```json
{
  "reply": "Kedengarannya tugas sekolah sedang cukup menguras tenagamu. Tidak apa-apa kalau kamu perlu jeda sebentar dulu. Tugas mana yang paling bikin kamu merasa berat sekarang?",
  "provider": "gemini",
  "safety": {
    "crisis_detected": false
  },
  "suggested_actions": [
    { "label": "Coba Latihan Napas 1 Menit", "route": "/relaksasi" },
    { "label": "Baca Materi Stres Sekolah", "route": "/materi/stres-sekolah" }
  ]
}
```
- **Response `200 OK` (Jika Terdeteksi Krisis)**:
```json
{
  "reply": "Aku ikut prihatin kamu sedang menghadapi hal seberat ini...",
  "provider": "local-safety-response",
  "safety": {
    "crisis_detected": true
  },
  "suggested_actions": [
    { "label": "Buka Navigasi Bantuan BK & Darurat", "route": "/bantuan" }
  ]
}
```
- **Status Error**: `400` (input tidak valid), `429` (*rate limit*), `502`/`503`/`504` (provider AI tidak tersedia → frontend *fallback* ke simulasi lokal).

#### 5. `POST /api/chat/stream`
Sama seperti `/api/chat`, mengembalikan `Content-Type: text/event-stream` (SSE):
- `event: token` → `data: {"text": "Kedengarannya "}`
- `event: actions` → `data: {"suggested_actions": [...]}`
- `event: done` → `data: {"provider": "gemini", "crisis_detected": false}`
- `event: error` → `data: {"message": "..."}`

#### 6. `POST /api/reflect/prompt` *(Opsional)*
- **Request**: `{ "mood": "Cemas", "topic": "ujian" }`
- **Response**: `{ "prompt": "Hal kecil apa yang masih bisa kamu kendalikan sebelum ujian besok?" }`

#### 7. `POST /api/plan/suggest` *(Opsional)*
- **Request**: `{ "focus": "tidur-dan-fokus", "daily_minutes": 10 }`
- **Response**: `{ "days": ["Hari 1: ...", "Hari 2: ...", "..."] }`

---

## 3. Rencana Pengembangan AI

- [ ] **Multi-Provider Router** via env (`AI_PROVIDER=gemini|ollama|none`) agar mudah pindah antara Cloud API (produksi) dan Ollama (lokal/VPS).
- [ ] **Streaming Real-Time (`POST /api/chat/stream`)** dengan efek mengetik langsung di UI.
- [ ] **Safety Guardrails 2 Lapis**:
  - Pre-check input yang menangkap frasa krisis eksplisit maupun implisit bahasa remaja Indonesia (mis. *"capek hidup"*, *"pengen ilang aja"*, *"nyakitin diri"*).
  - System prompt & batas output agar AI tidak mendiagnosis, tidak memberi skor risiko, dan selalu singkat (2–4 kalimat).
- [ ] **Smart Action Cards**: Mengganti tombol `Navigasi Bantuan BK` yang `disabled` menjadi tombol navigasi aktif sesuai `suggested_actions`.
- [ ] **Upgrade Simulasi Offline (`prototypeReply`)**: Tambah variasi balasan, alur percakapan bertahap, dan topik baru (pertemanan, tekanan orang tua, overthinking, percaya diri).

---

## 4. Rencana Pengembangan Fitur Web

- [ ] **Halaman Relaksasi (`/relaksasi`)**: Latihan napas visual (*4-4-4* / *4-7-8*) dengan animasi + checklist *Grounding 5-4-3-2-1*.
- [ ] **Visualisasi Mood Mingguan**: Ringkasan/kalender mood di `/check-in` & `/tracker` tanpa penilaian/skor.
- [ ] **Rencana 7 Hari Kustom**: Siswa dapat mengedit atau menambah target kebiasaan sendiri.
- [ ] **Alur Antar-Fitur Terhubung**: Setelah *check-in*, tawarkan tombol cepat ke Relaksasi, Materi Edukasi, atau Chatbot (dengan konteks mood opsional).
- [ ] **Sinkronisasi Chat & Kontrol Privasi**:
  - Sinkronkan state antara `/companion` dan `FloatingChat` + tombol *"Obrolan baru"*.
  - Mode Malam (*Dark Mode*).
  - Export jurnal (`.txt`) & tombol *"Hapus semua data di perangkat ini"*.
- [ ] **PWA (*Progressive Web App*)**: `manifest.json` + service worker agar bisa dipasang di HP dan dipakai offline.

---

## 5. Checklist Kesiapan Deploy & Perbaikan Bug

- [ ] Pisahkan file frontend ke folder `public/` dan batasi `server.py` agar hanya melayani `public/` (cegah akses publik ke `server.py`, `.env`, foto WhatsApp, zip, dll.).
- [ ] Perketat `.dockerignore` & `.gitignore` (abaikan foto referensi, `.DS_Store`, `netlify-public.zip`, dll.).
- [ ] Kompres & resize maskot matahari (dari ~1,45 MB base64 menjadi < 15 KB) agar ukuran `index.html` turun dari ~2 MB ke ~50 KB.
- [ ] Perbaiki checkbox *"Simpan riwayat di perangkat"* di `/check-in` agar terhubung ke state React.
- [ ] Tambahkan Kebijakan Privasi singkat, Kontak Pengelola, Favicon, Meta Description, dan Open Graph tags.
- [ ] Tambahkan security headers di `Caddyfile` (atau `netlify.toml`), `HEALTHCHECK`, user non-root di `Dockerfile`, serta jadikan service `ollama` di `docker-compose.yml` bersifat opsional (`profiles: ["ai"]`).

---

## 6. Urutan Fase Eksekusi

1. **Fase 1 — Fondasi Deploy & Keamanan**: Pemisahan folder `public/`, kompresi maskot, perbaikan bug UI, `/api/health`, `/api/resources`, security headers, kebijakan privasi & SEO.
2. **Fase 2 — Upgrade AI Core**: Multi-provider router (Cloud API + Ollama), `/api/chat/stream`, guardrails 2 lapis, `suggested_actions`, sinkronisasi chat & konteks mood.
3. **Fase 3 — Fitur Web Tambahan**: `/relaksasi`, visualisasi mood mingguan, custom Rencana 7 Hari, Dark Mode, Export/Reset data, PWA, serta endpoint opsional (`/api/reflect/prompt`, `/api/plan/suggest`).

---

## 7. Keputusan yang Perlu Ditentukan Saat Mulai Eksekusi

- **Target Deploy**: `[ ] VPS (Docker + Caddy)` / `[ ] Statis + Serverless (Netlify / Cloudflare)`
- **Provider AI Utama**: `[ ] Cloud API (mis. Gemini API)` / `[ ] Ollama Lokal` / `[ ] Simulasi Dulu`
- **Fase yang Dikerjakan Pertama**: `[ ] Fase 1` / `[ ] Fase 1 + 2` / `[ ] Semua (Fase 1–3)`
