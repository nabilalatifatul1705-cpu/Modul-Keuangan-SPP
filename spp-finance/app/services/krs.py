"""Blokir KRS jika ada tunggakan (billing berstatus overdue)."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import KRS, OVERDUE, Billing, Mahasiswa
from .billing import PaymentError, refresh_billing

COURSES = [
    ("IF101", "Algoritma dan Pemrograman", 3), ("IF202", "Basis Data", 3), ("IF303", "Rekayasa Perangkat Lunak", 3),
    ("MK110", "Pengantar Akuntansi", 3), ("MK210", "Manajemen Keuangan", 3), ("UM100", "Bahasa Indonesia", 2),
]


def get_mhs(db: Session, nim: str) -> Mahasiswa:
    m = db.scalar(select(Mahasiswa).where(Mahasiswa.nim == nim))
    if not m:
        raise PaymentError(404, f"Mahasiswa {nim} tidak ditemukan")
    return m


def eligibility(db: Session, nim: str) -> dict:
    m = get_mhs(db, nim)
    bills = db.scalars(select(Billing).where(Billing.mahasiswa_id == m.id)).all()
    for b in bills:
        refresh_billing(b)
    db.commit()
    blockers = [{"semester": b.semester.nama, "sisa": b.remaining, "status": b.status, "jatuh_tempo": b.due_date.isoformat()}
                for b in bills if b.status == OVERDUE]
    return {"nim": m.nim, "nama": m.nama, "boleh_isi_krs": not blockers, "tunggakan": blockers}


def enroll(db: Session, nim: str, kode_mk: list[str]) -> dict:
    el = eligibility(db, nim)
    if not el["boleh_isi_krs"]:
        total = sum(t["sisa"] for t in el["tunggakan"])
        raise PaymentError(403, f"KRS diblokir: ada tunggakan SPP sebesar Rp {total:,}. Lunasi terlebih dahulu.".replace(",", "."))
    m = get_mhs(db, nim)
    catalog = {c[0]: c for c in COURSES}
    unknown = [k for k in kode_mk if k not in catalog]
    if unknown or not kode_mk:
        raise PaymentError(422, f"Mata kuliah tidak valid: {unknown or 'kosong'}")
    for k in kode_mk:
        c = catalog[k]
        db.add(KRS(mahasiswa_id=m.id, kode_mk=c[0], nama_mk=c[1], sks=c[2]))
    db.commit()
    return {"ok": True, "nim": nim, "mata_kuliah": kode_mk, "total_sks": sum(catalog[k][2] for k in kode_mk)}
