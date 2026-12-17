"""Query dashboard keuangan: per mahasiswa, per prodi, per bulan, KPI."""
from collections import defaultdict
from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import OVERDUE, PAID, Billing, Mahasiswa, Payment, ProgramStudi
from .billing import refresh_all


def per_mahasiswa(db: Session) -> list[dict]:
    refresh_all(db)
    agg: dict[int, dict] = {}
    for b in db.scalars(select(Billing)):
        a = agg.setdefault(b.mahasiswa_id, {"tagihan": 0, "bayar": 0, "sisa": 0, "overdue": False, "unpaid_cnt": 0})
        a["tagihan"] += b.total
        a["bayar"] += b.paid_amount
        a["sisa"] += b.remaining
        a["overdue"] |= b.status == OVERDUE
        a["unpaid_cnt"] += b.status != PAID
    out = []
    for m in db.scalars(select(Mahasiswa).order_by(Mahasiswa.nim)):
        a = agg.get(m.id, {"tagihan": 0, "bayar": 0, "sisa": 0, "overdue": False, "unpaid_cnt": 0})
        status = "overdue" if a["overdue"] else ("paid" if a["sisa"] == 0 and a["tagihan"] else
                 ("partial" if a["bayar"] > 0 and a["sisa"] > 0 else ("unpaid" if a["sisa"] > 0 else "-")))
        out.append({"nim": m.nim, "nama": m.nama, "prodi": m.prodi.nama, "aktif": m.aktif,
                    "total_tagihan": a["tagihan"], "sudah_bayar": a["bayar"], "sisa": a["sisa"], "status": status})
    return out


def per_prodi(db: Session) -> list[dict]:
    refresh_all(db)
    rows = []
    for p in db.scalars(select(ProgramStudi)):
        mids = db.scalars(select(Mahasiswa.id).where(Mahasiswa.prodi_id == p.id)).all()
        bills = db.scalars(select(Billing).where(Billing.mahasiswa_id.in_(mids))).all() if mids else []
        tagihan, bayar = sum(b.total for b in bills), sum(b.paid_amount for b in bills)
        lunas = len({b.mahasiswa_id for b in bills}) - len({b.mahasiswa_id for b in bills if b.status != PAID})
        mhs_billed = len({b.mahasiswa_id for b in bills})
        rows.append({"prodi": p.nama, "total_tagihan": tagihan, "terkumpul": bayar, "sisa": tagihan - bayar,
                     "collection_rate": round(bayar / tagihan * 100, 1) if tagihan else 0.0,
                     "mahasiswa": mhs_billed, "mahasiswa_lunas": lunas})
    return rows


def per_bulan(db: Session, months: int = 12, today: date | None = None) -> list[dict]:
    today = today or date.today()
    keys, y, m = [], today.year, today.month
    for _ in range(months):
        keys.append(f"{y}-{m:02d}")
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    keys.reverse()
    totals: dict[str, int] = defaultdict(int)
    for p in db.scalars(select(Payment)):
        totals[p.paid_at.strftime("%Y-%m")] += p.amount
    return [{"bulan": k, "total": totals.get(k, 0)} for k in keys]


def kpi(db: Session) -> dict:
    refresh_all(db)
    bills = db.scalars(select(Billing)).all()
    tagihan, bayar = sum(b.total for b in bills), sum(b.paid_amount for b in bills)
    now = datetime.now()
    bulan_ini = sum(p.amount for p in db.scalars(select(Payment))
                    if p.paid_at.year == now.year and p.paid_at.month == now.month)
    return {"total_tagihan": tagihan, "terkumpul": bayar, "sisa": tagihan - bayar,
            "collection_rate": round(bayar / tagihan * 100, 1) if tagihan else 0.0,
            "mahasiswa_overdue": len({b.mahasiswa_id for b in bills if b.status == OVERDUE}),
            "pendapatan_bulan_ini": bulan_ini, "jumlah_billing": len(bills)}


def payments_csv_rows(db: Session) -> list[dict]:
    """Format CSV sesuai tugas: nim, jumlah, tanggal, status (status billing saat ini)."""
    return [{"nim": p.billing.mahasiswa.nim, "jumlah": p.amount, "tanggal": p.paid_at.date().isoformat(),
             "status": p.billing.status} for p in db.scalars(select(Payment).order_by(Payment.paid_at))]
