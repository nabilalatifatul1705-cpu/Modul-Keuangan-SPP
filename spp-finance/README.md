# Modul Keuangan SPP (Minggu 11)

FastAPI + SQLite + APScheduler + dashboard web. Tanpa Docker, tanpa konfigurasi database.

## Menjalankan
```bash
pip install -r requirements.txt
python seed.py                                   # isi data demo (40 mahasiswa, 3 semester)
SCHEDULER_DEMO=1 uvicorn app.main:app --port 8000   # Windows PowerShell: $env:SCHEDULER_DEMO=1; uvicorn app.main:app --port 8000
```
Buka http://127.0.0.1:8000 (dashboard) dan http://127.0.0.1:8000/docs (Swagger).
`SCHEDULER_DEMO=1` membuat job scheduler jalan tiap 20-30 detik supaya terlihat di video. Tanpa itu, job jalan harian (cron).
Tes otomatis: `python -m pytest -q tests`

## Pemetaan ke deliverable
| Deliverable | Lokasi |
|---|---|
| Payment schema (billing, payment, payment_method; status unpaid/partial/paid/overdue) | `app/models.py` |
| Generate tagihan per semester, denda, process_payment (transaksi atomik) | `app/services/billing.py` |
| Blokir KRS jika menunggak | `app/services/krs.py` |
| Cron job (APScheduler) generate billing, update overdue, reminder | `app/services/scheduler.py` |
| Webhook (signature HMAC-SHA256, idempotent, kirim struk) | `app/services/webhook.py`, `POST /webhook/payment` |
| Dashboard per mahasiswa / prodi / bulan | `app/services/reports.py`, `app/static/index.html` |
| AI Financial Report (JSON) | `app/services/insights.py`, `GET /api/ai/insights` |

## Aturan bisnis
- Tarif: Teknik Rp 5.000.000, Ekonomi (Manajemen/Akuntansi) Rp 4.000.000 per semester (tabel `program_studi`).
- Jatuh tempo: 14 hari setelah semester mulai. Hanya mahasiswa **aktif** yang ditagih.
- Denda: 1% dari tagihan per minggu keterlambatan, maksimal 10%.
- Status: `unpaid` (belum bayar) -> `partial` (bayar < total) -> `paid` (bayar >= total). Lewat jatuh tempo dan belum lunas -> `overdue`.
- KRS diblokir (HTTP 403) jika ada billing `overdue`.
- Webhook: tanda tangan salah -> 401; transaksi yang sama dikirim ulang -> 200 `duplicate` (tidak dobel); pembayaran melebihi sisa -> 422 dan database tidak berubah.
- Email struk/reminder: disimpan di tabel `email_log` + folder `receipts/`. Isi `SMTP_HOST`, `SMTP_USER`, `SMTP_PASS` untuk kirim sungguhan.
- Narasi AI: isi `ANTHROPIC_API_KEY` agar ringkasan ditulis Claude; tanpa itu pakai template (angka tetap dihitung deterministik).

## Skrip demo video (±5 menit)
1. **Dashboard**: tunjukkan KPI, collection rate per prodi, grafik bulanan, tabel mahasiswa. Data diperbarui tiap 5 detik.
2. **Billing otomatis**: di panel "Semester & scheduler" buat semester `Genap 2026/2027` (tanggal mulai hari ini). Dalam ≤20 detik log scheduler menampilkan "38 tagihan dibuat" dan semua mahasiswa aktif punya tagihan baru. Rp 5 jt untuk Teknik, Rp 4 jt untuk Ekonomi (2 mahasiswa non-aktif tidak ditagih).
3. **Pembayaran sebagian**: klik Bayar pada 2024001, pilih semester baru, klik "Bagi dua". Status menjadi `partial`, email struk muncul di kotak keluar.
4. **Webhook via curl**: di terminal jalankan `./test_webhook.sh <billing_id> <jumlah>` (billing_id lihat di dialog Bayar, atau `GET /api/billings?nim=2024003`). Tunjukkan tiga hasil: signature salah 401, benar 200 `processed`, kirim ulang 200 `duplicate`. Billing berubah di dashboard.
5. **Simulasi gateway di UI**: tombol "Simulasi bayar via gateway" menampilkan payload, signature, dan perintah curl yang setara.
6. **Blokir KRS**: klik "Isi KRS" pada 2024002 (menunggak), centang matkul, Simpan. Ditolak 403 dengan nominal tunggakan. Lalu bayar tunggakannya (ada denda) dan coba lagi. Berhasil. Bandingkan dengan 2024001 yang langsung bisa.
7. **Laporan AI**: panel kiri bawah menampilkan top 10 tunggakan dan rekomendasi; klik "Lihat JSON" untuk format dashboard frontend.
