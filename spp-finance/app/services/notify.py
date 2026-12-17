"""Pengiriman email (struk & reminder). Tanpa SMTP -> disimpan ke DB + folder receipts/."""
import smtplib
from email.message import EmailMessage
from pathlib import Path

from sqlalchemy.orm import Session

from .. import config
from ..models import Billing, EmailLog, Payment

RECEIPT_DIR = Path("receipts")


def rp(n: int) -> str:
    return "Rp " + f"{n:,}".replace(",", ".")


def send_email(db: Session, to: str, subject: str, body: str, kind: str) -> EmailLog:
    log = EmailLog(to=to, subject=subject, body=body, kind=kind)
    db.add(log)
    db.commit()
    RECEIPT_DIR.mkdir(exist_ok=True)
    (RECEIPT_DIR / f"{kind}-{log.id}.txt").write_text(f"To: {to}\nSubject: {subject}\n\n{body}\n", encoding="utf-8")
    print(f"[EMAIL:{kind}] to={to} subject={subject}")
    if config.SMTP_HOST:
        try:
            msg = EmailMessage()
            msg["From"], msg["To"], msg["Subject"] = config.MAIL_FROM, to, subject
            msg.set_content(body)
            with smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=10) as s:
                s.starttls()
                if config.SMTP_USER:
                    s.login(config.SMTP_USER, config.SMTP_PASS)
                s.send_message(msg)
        except Exception as exc:  # jangan gagalkan pembayaran karena email
            print(f"[EMAIL] SMTP gagal: {exc}")
    return log


def send_receipt(db: Session, payment: Payment, billing: Billing) -> EmailLog:
    m = billing.mahasiswa
    status = "LUNAS" if billing.status == "paid" else f"sisa {rp(billing.remaining)}"
    body = (
        f"Halo {m.nama} ({m.nim}),\n\n"
        f"Pembayaran SPP {billing.semester.nama} berhasil diterima.\n"
        f"  No. transaksi : {payment.transaction_id or 'MANUAL-' + str(payment.id)}\n"
        f"  Metode        : {payment.method.nama}\n"
        f"  Jumlah dibayar: {rp(payment.amount)}\n"
        f"  Total tagihan : {rp(billing.total)}\n"
        f"  Status        : {status}\n\n"
        f"Terima kasih.\nBagian Keuangan"
    )
    return send_email(db, m.email, f"Bukti pembayaran SPP {billing.semester.nama}", body, "receipt")
