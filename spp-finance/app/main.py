import csv
import io
import json
import os
import uuid
from contextlib import asynccontextmanager
from datetime import date

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .database import Base, SessionLocal, engine, get_db
from .models import Billing, EmailLog, Mahasiswa, PaymentMethod, Semester
from .services import billing as svc
from .services import insights, krs, reports
from .services.notify import send_receipt
from .services.scheduler import JOB_LOG, JOBS, start_scheduler, stop_scheduler
from .services.webhook import handle_webhook, sign

METHODS = [("CASH", "Tunai di loket"), ("TRANSFER", "Transfer bank"), ("VA_BCA", "Virtual Account BCA"),
           ("VA_MANDIRI", "Virtual Account Mandiri"), ("QRIS", "QRIS")]


def ensure_methods(db: Session):
    for kode, nama in METHODS:
        if not db.scalar(select(PaymentMethod).where(PaymentMethod.kode == kode)):
            db.add(PaymentMethod(kode=kode, nama=nama))
    db.commit()


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        ensure_methods(db)
    if not os.getenv("DISABLE_SCHEDULER"):
        start_scheduler()
    yield
    stop_scheduler()


app = FastAPI(title="Modul Keuangan SPP", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=os.path.join(os.path.dirname(__file__), "static")), name="static")


@app.exception_handler(svc.PaymentError)
async def payment_error_handler(_: Request, exc: svc.PaymentError):
    return JSONResponse({"detail": exc.message}, status_code=exc.status_code)


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(os.path.join(os.path.dirname(__file__), "static", "index.html"))


# ---------- master ----------
@app.get("/api/meta")
def meta(db: Session = Depends(get_db)):
    return {
        "semesters": [{"id": s.id, "nama": s.nama, "start_date": s.start_date.isoformat(),
                       "billing_generated": s.billing_generated} for s in db.scalars(select(Semester).order_by(Semester.start_date))],
        "methods": [{"kode": m.kode, "nama": m.nama} for m in db.scalars(select(PaymentMethod))],
        "courses": [{"kode": c[0], "nama": c[1], "sks": c[2]} for c in krs.COURSES],
    }


class SemesterIn(BaseModel):
    nama: str
    start_date: date
    end_date: date


@app.post("/api/semesters")
def create_semester(body: SemesterIn, db: Session = Depends(get_db)):
    if db.scalar(select(Semester).where(Semester.nama == body.nama)):
        raise svc.PaymentError(409, "Nama semester sudah ada")
    s = Semester(nama=body.nama, start_date=body.start_date, end_date=body.end_date, billing_generated=False)
    db.add(s)
    db.commit()
    return {"id": s.id, "nama": s.nama, "catatan": "Billing dibuat otomatis oleh scheduler saat start_date tiba"}


# ---------- admin / jobs ----------
@app.post("/api/admin/generate-billing/{semester_id}")
def generate(semester_id: int, db: Session = Depends(get_db)):
    return svc.generate_billing(db, semester_id)


@app.post("/api/admin/jobs/{name}")
def run_job(name: str):
    if name not in JOBS:
        raise HTTPException(404, "Job tidak ada")
    return {"job": name, "hasil": JOBS[name]()}


@app.get("/api/jobs")
def jobs():
    return list(JOB_LOG)


@app.get("/api/emails")
def emails(db: Session = Depends(get_db)):
    rows = db.scalars(select(EmailLog).order_by(EmailLog.id.desc()).limit(15))
    return [{"id": e.id, "to": e.to, "subject": e.subject, "kind": e.kind, "body": e.body,
             "waktu": e.created_at.strftime("%H:%M:%S")} for e in rows]


# ---------- billing & pembayaran manual ----------
@app.get("/api/billings")
def billings(nim: str, db: Session = Depends(get_db)):
    m = krs.get_mhs(db, nim)
    rows = db.scalars(select(Billing).where(Billing.mahasiswa_id == m.id).order_by(Billing.id)).all()
    for b in rows:
        svc.refresh_billing(b)
    db.commit()
    return [svc.serialize(b) for b in rows]


class PaymentIn(BaseModel):
    billing_id: int
    amount: int = Field(gt=0)
    method: str = "CASH"


@app.post("/api/payments")
def pay(body: PaymentIn, db: Session = Depends(get_db)):
    p, b = svc.process_payment(db, body.billing_id, body.amount, body.method, source="manual")
    send_receipt(db, p, b)
    return {"ok": True, "payment_id": p.id, "billing": svc.serialize(b)}


# ---------- webhook ----------
@app.post("/webhook/payment")
async def webhook(request: Request, db: Session = Depends(get_db)):
    raw = await request.body()
    code, body = handle_webhook(db, raw, request.headers.get("X-Signature"))
    return JSONResponse(body, status_code=code)


class SimIn(BaseModel):
    billing_id: int
    amount: int = Field(gt=0)
    method: str = "VA_BCA"


@app.post("/api/gateway/simulate")
def simulate_gateway(body: SimIn, request: Request, db: Session = Depends(get_db)):
    """Meniru 'gateway': bentuk payload + tanda tangan, lalu kirim ke handler webhook yang sama."""
    payload = {"transaction_id": "TRX-" + uuid.uuid4().hex[:10].upper(), "billing_id": body.billing_id,
               "amount": body.amount, "status": "success", "method": body.method}
    raw = json.dumps(payload, separators=(",", ":")).encode()
    sig = sign(raw)
    code, resp = handle_webhook(db, raw, sig)
    url = str(request.base_url).rstrip("/") + "/webhook/payment"
    curl = f"curl -X POST {url} -H 'Content-Type: application/json' -H 'X-Signature: {sig}' -d '{raw.decode()}'"
    return {"http_status": code, "payload": payload, "signature": sig, "response": resp, "curl": curl}


# ---------- dashboard ----------
@app.get("/api/dashboard/kpi")
def d_kpi(db: Session = Depends(get_db)):
    return reports.kpi(db)


@app.get("/api/dashboard/mahasiswa")
def d_mhs(db: Session = Depends(get_db)):
    return reports.per_mahasiswa(db)


@app.get("/api/dashboard/prodi")
def d_prodi(db: Session = Depends(get_db)):
    return reports.per_prodi(db)


@app.get("/api/dashboard/bulanan")
def d_bulan(db: Session = Depends(get_db)):
    return reports.per_bulan(db)


# ---------- AI report ----------
@app.get("/api/ai/insights")
def ai_insights(db: Session = Depends(get_db)):
    return insights.build_insights(db)


@app.get("/api/export/payments.csv")
def export_csv(db: Session = Depends(get_db)):
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=["nim", "jumlah", "tanggal", "status"])
    w.writeheader()
    w.writerows(reports.payments_csv_rows(db))
    return Response(buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": "attachment; filename=payments.csv"})


# ---------- KRS ----------
@app.get("/api/krs/{nim}/eligibility")
def krs_eligibility(nim: str, db: Session = Depends(get_db)):
    return krs.eligibility(db, nim)


class KrsIn(BaseModel):
    nim: str
    kode_mk: list[str]


@app.post("/api/krs")
def krs_enroll(body: KrsIn, db: Session = Depends(get_db)):
    return krs.enroll(db, body.nim, body.kode_mk)
