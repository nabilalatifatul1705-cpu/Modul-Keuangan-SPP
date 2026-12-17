import os

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./spp.db")
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET", "demo-secret-key")

# Denda keterlambatan: 1% dari tagihan per minggu terlambat, maksimal 10%
LATE_FEE_PCT_PER_WEEK = 0.01
LATE_FEE_MAX_PCT = 0.10
DUE_DAYS_AFTER_SEMESTER_START = 14

# Mode demo: job scheduler jalan tiap beberapa detik (bukan harian)
SCHEDULER_DEMO = os.getenv("SCHEDULER_DEMO", "0") == "1"

# Opsional: narasi laporan AI via Claude (jika tidak diisi -> pakai template)
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
ANTHROPIC_MODEL = os.getenv("ANTHROPIC_MODEL", "claude-sonnet-4-6")

# Opsional: kirim email sungguhan via SMTP (jika kosong -> email disimpan di DB + folder receipts/)
SMTP_HOST = os.getenv("SMTP_HOST", "")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER", "")
SMTP_PASS = os.getenv("SMTP_PASS", "")
MAIL_FROM = os.getenv("MAIL_FROM", "keuangan@kampus.ac.id")
