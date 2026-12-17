"""Simulasi payment gateway webhook: verifikasi signature HMAC-SHA256 + idempotent."""
import hashlib
import hmac
import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import config
from ..models import Payment
from . import billing as svc
from .notify import send_receipt


def sign(raw: bytes) -> str:
    return hmac.new(config.WEBHOOK_SECRET.encode(), raw, hashlib.sha256).hexdigest()


def verify_signature(raw: bytes, signature: str | None) -> bool:
    return bool(signature) and hmac.compare_digest(sign(raw), signature)


def handle_webhook(db: Session, raw: bytes, signature: str | None) -> tuple[int, dict]:
    if not verify_signature(raw, signature):
        return 401, {"ok": False, "error": "Signature tidak valid"}
    try:
        data = json.loads(raw)
        trx, billing_id, amount = str(data["transaction_id"]), int(data["billing_id"]), int(data["amount"])
        status = str(data["status"]).lower()
        method = str(data.get("method", "VA_BCA"))
    except (ValueError, KeyError, TypeError):
        return 400, {"ok": False, "error": "Payload tidak valid (butuh transaction_id, billing_id, amount, status)"}

    if status != "success":  # gateway kirim failed/expired -> catat saja, tidak ada perubahan billing
        return 200, {"ok": True, "result": "ignored", "reason": f"status={status}"}
    if db.scalar(select(Payment).where(Payment.transaction_id == trx)):
        return 200, {"ok": True, "result": "duplicate", "transaction_id": trx}  # gateway boleh retry

    try:
        pay, b = svc.process_payment(db, billing_id, amount, method, transaction_id=trx, source="webhook")
    except svc.PaymentError as e:
        return e.status_code, {"ok": False, "error": e.message}
    send_receipt(db, pay, b)
    return 200, {"ok": True, "result": "processed", "transaction_id": trx, "billing_status": b.status,
                 "paid": b.paid_amount, "remaining": b.remaining, "receipt_sent_to": b.mahasiswa.email}
