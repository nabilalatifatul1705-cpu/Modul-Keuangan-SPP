"""Billing service: generate tagihan, catat pembayaran, hitung denda, refresh status."""
import math
from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import config
from ..models import OVERDUE, PAID, PARTIAL, UNPAID, Billing, Mahasiswa, Payment, PaymentMethod, Semester


class PaymentError(Exception):
    def __init__(self, status_code: int, message: str):
        self.status_code, self.message = status_code, message
        super().__init__(message)


# ---------- denda & status ----------
def late_fee_for(amount: int, due_date: date, today: date) -> int:
    if today <= due_date:
        return 0
    weeks = math.ceil((today - due_date).days / 7)
    fee = int(amount * config.LATE_FEE_PCT_PER_WEEK * weeks)
    return min(fee, int(amount * config.LATE_FEE_MAX_PCT))


def refresh_billing(b: Billing, today: date | None = None) -> Billing:
    """Hitung ulang denda & status. Billing yang sudah lunas tidak berubah lagi."""
    today = today or date.today()
    if b.status == PAID:
        return b
    b.late_fee = late_fee_for(b.amount, b.due_date, today)
    if b.paid_amount >= b.total:
        b.status = PAID
    elif today > b.due_date:
        b.status = OVERDUE
    elif b.paid_amount > 0:
        b.status = PARTIAL
    else:
        b.status = UNPAID
    return b


def refresh_all(db: Session, today: date | None = None) -> int:
    """Dipakai scheduler harian & sebelum dashboard dihitung. Return jumlah billing overdue."""
    rows = db.scalars(select(Billing).where(Billing.status != PAID)).all()
    for b in rows:
        refresh_billing(b, today)
    db.commit()
    return sum(1 for b in rows if b.status == OVERDUE)


# ---------- generate tagihan ----------
def generate_billing(db: Session, semester_id: int) -> dict:
    sem = db.get(Semester, semester_id)
    if not sem:
        raise PaymentError(404, "Semester tidak ditemukan")
    existing = set(db.scalars(select(Billing.mahasiswa_id).where(Billing.semester_id == semester_id)))
    created = skipped = 0
    for m in db.scalars(select(Mahasiswa).where(Mahasiswa.aktif.is_(True))):
        if m.id in existing:
            skipped += 1
            continue
        db.add(Billing(
            mahasiswa_id=m.id, semester_id=sem.id, amount=m.prodi.tarif_spp, late_fee=0, paid_amount=0,
            status=UNPAID, due_date=sem.start_date + timedelta(days=config.DUE_DAYS_AFTER_SEMESTER_START),
        ))
        created += 1
    sem.billing_generated = True
    db.commit()
    return {"semester": sem.nama, "created": created, "skipped": skipped}


def generate_due_semesters(db: Session, today: date | None = None) -> list[dict]:
    """Job otomatis: semester yang sudah mulai tapi belum punya tagihan -> generate."""
    today = today or date.today()
    sems = db.scalars(select(Semester).where(Semester.start_date <= today, Semester.billing_generated.is_(False))).all()
    return [generate_billing(db, s.id) for s in sems]


# ---------- pembayaran ----------
def get_method(db: Session, kode: str) -> PaymentMethod:
    m = db.scalar(select(PaymentMethod).where(PaymentMethod.kode == kode))
    if not m:
        raise PaymentError(400, f"Metode pembayaran '{kode}' tidak dikenal")
    return m


def process_payment(db: Session, billing_id: int, amount: int, method: str, *, transaction_id: str | None = None,
                    source: str = "manual", paid_at: datetime | None = None) -> tuple[Payment, Billing]:
    """Atomic: insert payment + update billing dalam satu transaksi (rollback jika gagal)."""
    paid_at = paid_at or datetime.now()
    try:
        b = db.scalar(select(Billing).where(Billing.id == billing_id).with_for_update())
        if not b:
            raise PaymentError(404, "Billing tidak ditemukan")
        if amount <= 0:
            raise PaymentError(422, "Jumlah pembayaran harus > 0")
        pm = get_method(db, method)
        refresh_billing(b, paid_at.date())  # denda dihitung pada tanggal bayar
        if b.status == PAID:
            raise PaymentError(409, "Billing sudah lunas")
        if amount > b.remaining:
            raise PaymentError(422, f"Pembayaran melebihi sisa tagihan (sisa Rp {b.remaining:,})".replace(",", "."))
        pay = Payment(billing_id=b.id, method_id=pm.id, amount=amount, transaction_id=transaction_id,
                      source=source, paid_at=paid_at)
        db.add(pay)
        b.paid_amount += amount
        # amount < total -> partial ; amount >= total -> paid
        if b.paid_amount >= b.total:
            b.status = PAID
        elif paid_at.date() > b.due_date:
            b.status = OVERDUE
        else:
            b.status = PARTIAL
        db.commit()
        return pay, b
    except Exception:
        db.rollback()
        raise


def serialize(b: Billing) -> dict:
    return {
        "id": b.id, "nim": b.mahasiswa.nim, "nama": b.mahasiswa.nama, "semester": b.semester.nama,
        "amount": b.amount, "late_fee": b.late_fee, "total": b.total, "paid": b.paid_amount,
        "remaining": b.remaining, "status": b.status, "due_date": b.due_date.isoformat(),
    }
