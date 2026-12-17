"""AI Financial Report: angka dihitung deterministik, narasi ditulis Claude (jika API key ada)."""
import json
import urllib.request
from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import config
from ..models import OVERDUE, PAID, Billing, Mahasiswa, Payment
from .billing import refresh_all
from .notify import rp

PROMPT = (
    "Kamu analis keuangan kampus. Berdasarkan data JSON berikut, tulis ringkasan eksekutif 3-4 kalimat "
    "dalam Bahasa Indonesia untuk bagian keuangan: kondisi penerimaan SPP, risiko, dan satu tindakan prioritas. "
    "Jangan mengarang angka di luar data.\n\nDATA:\n"
)


def build_insights(db: Session, today: date | None = None) -> dict:
    today = today or date.today()
    refresh_all(db, today)
    bills = db.scalars(select(Billing)).all()
    mhs = {m.id: m for m in db.scalars(select(Mahasiswa).where(Mahasiswa.aktif.is_(True)))}

    revenue = sum(p.amount for p in db.scalars(select(Payment))
                  if p.paid_at.year == today.year and p.paid_at.month == today.month)

    per: dict[int, dict] = {}
    for b in bills:
        if b.mahasiswa_id not in mhs:
            continue
        a = per.setdefault(b.mahasiswa_id, {"tunggakan": 0, "hari_terlambat": 0})
        if b.status != PAID:
            a["tunggakan"] += b.remaining
        if b.status == OVERDUE:
            a["hari_terlambat"] = max(a["hari_terlambat"], (today - b.due_date).days)

    lunas = sum(1 for mid in mhs if per.get(mid, {"tunggakan": 0})["tunggakan"] == 0)
    rate = round(lunas / len(mhs) * 100, 1) if mhs else 0.0
    top = sorted(((mid, a) for mid, a in per.items() if a["tunggakan"] > 0), key=lambda x: -x[1]["tunggakan"])[:10]
    top10 = [{"nim": mhs[mid].nim, "nama": mhs[mid].nama, "prodi": mhs[mid].prodi.nama,
              "tunggakan": a["tunggakan"], "bulan_tunggakan": a["hari_terlambat"] // 30,
              "hari_terlambat": a["hari_terlambat"]} for mid, a in top]
    kritis = [mid for mid, a in per.items() if a["hari_terlambat"] > 60]
    belum = [mid for mid, a in per.items() if a["tunggakan"] > 0]

    rekomendasi = []
    if kritis:
        rekomendasi.append(f"Kirim reminder ke {len(kritis)} mahasiswa dengan tunggakan >2 bulan")
    if belum:
        rekomendasi.append(f"Tawarkan cicilan/dispensasi untuk {len(belum)} mahasiswa yang belum lunas")
    if rate < 80:
        rekomendasi.append("Collection rate di bawah 80%: pertimbangkan reminder H-3 jatuh tempo")
    if not rekomendasi:
        rekomendasi.append("Semua tagihan terkendali, tidak ada tindakan mendesak")

    result = {
        "tanggal": today.isoformat(),
        "total_revenue_bulan_ini": revenue,
        "collection_rate_mahasiswa": rate,
        "mahasiswa_aktif": len(mhs), "mahasiswa_lunas": lunas,
        "top10_tunggakan": top10,
        "rekomendasi": rekomendasi,
    }
    narasi, by_ai = _narasi(result)
    result["ringkasan"], result["ringkasan_oleh_ai"] = narasi, by_ai
    return result


def _narasi(data: dict) -> tuple[str, bool]:
    if config.ANTHROPIC_API_KEY:
        try:
            req = urllib.request.Request(
                "https://api.anthropic.com/v1/messages",
                data=json.dumps({"model": config.ANTHROPIC_MODEL, "max_tokens": 400,
                                 "messages": [{"role": "user", "content": PROMPT + json.dumps(data, ensure_ascii=False)}]}).encode(),
                headers={"content-type": "application/json", "x-api-key": config.ANTHROPIC_API_KEY,
                         "anthropic-version": "2023-06-01"})
            with urllib.request.urlopen(req, timeout=20) as r:
                return json.loads(r.read())["content"][0]["text"].strip(), True
        except Exception as exc:
            print(f"[AI] gagal memanggil Claude, pakai template: {exc}")
    top = data["top10_tunggakan"][0] if data["top10_tunggakan"] else None
    txt = (f"Pendapatan SPP bulan ini {rp(data['total_revenue_bulan_ini'])}. "
           f"{data['mahasiswa_lunas']} dari {data['mahasiswa_aktif']} mahasiswa aktif sudah lunas "
           f"({data['collection_rate_mahasiswa']}%). ")
    if top:
        txt += f"Tunggakan terbesar: {top['nama']} sebesar {rp(top['tunggakan'])}. "
    return txt + data["rekomendasi"][0] + ".", False
