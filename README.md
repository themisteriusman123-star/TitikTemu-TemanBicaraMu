# TITIK TEMU

Platform digital wellbeing untuk siswa SMA dan mahasiswa di Indonesia. Dilengkapi **Timu** (AI Companion berbasis Google Gemini API + Live Voice real-time), **auto-backup kesimpulan refleksi**, halaman **Ringkasan (`/ringkasan`)**, dan **Laman Fasilitator (`/fasilitator`)** yang dilindungi login.

> **Prinsip Utama**: Privat, empatik, non-diagnostik, tanpa skor risiko, dan aman untuk siswa.

---

## Opsi A — Publikasi Cepat untuk Juri (Render.com, Gratis & HTTPS Otomatis)

Ini cara paling mudah agar juri bisa membuka prototype **kapan pun 24/7** dengan link HTTPS permanen (termasuk dukungan WebSocket untuk suara Timu).

1. **Upload proyek ke GitHub** (pastikan file `.env` TIDAK ikut ter-upload — sudah diabaikan di `.gitignore`).
2. Buka **https://render.com** → login dengan GitHub.
3. Klik **New +** → **Blueprint** (atau **Web Service** → pilih repo GitHub ini).
4. Karena file `render.yaml` sudah tersedia, Render akan mendeteksi konfigurasi Docker otomatis.
5. Isi 2 Environment Variable rahasia saat diminta:
   - `GEMINI_API_KEY` → API Key Google Gemini kamu
   - `FACILITATOR_PASSWORD` → password laman fasilitator (misalnya `titiktemu2026` atau password pilihanmu)
6. Klik **Deploy** → tunggu 2–3 menit sampai status **Live**.
7. Bagikan URL `https://titik-temu-xxxx.onrender.com` ke juri!

*(Catatan: Pada paket gratis Render, server akan tidur jika 15 menit tidak dibuka, lalu bangun otomatis sekitar 20–40 detik saat dibuka pertama kali oleh juri.)*

---

## Opsi B — Publikasi di VPS Linux (Docker + Caddy + Domain Sendiri)

Cocok jika kamu sudah punya VPS Linux & domain sendiri (aktif instan tanpa *cold start*).

1. Salin folder proyek ke VPS (jangan ikut menyalin `.env` lokal).
2. Di VPS, buat `.env`:
   ```bash
   cp .env.example .env
   ```
   Isi `DOMAIN`, `GEMINI_API_KEY`, `FACILITATOR_USERNAME`, dan `FACILITATOR_PASSWORD`.
3. Pastikan DNS `A` record domain mengarah ke IP VPS, lalu jalankan:
   ```bash
   docker compose up -d --build
   ```
4. Buka `https://domain-kamu`. Database SQLite tersimpan aman di volume Docker `app_data`.

---

## Akun Sementara Laman Fasilitator (`/#/fasilitator`)

Default lokal (bisa diubah lewat `.env`):
- **Username**: `fasilitator`
- **Password**: `titiktemu2026`

---

## Menjalankan di Laptop (Pengembangan Lokal)

```bash
pip install -r requirements.txt
cp .env.example .env   # isi GEMINI_API_KEY
python3 server.py
```

Buka **http://localhost:8080**.
