"""APScheduler: generate tagihan tiap semester, update overdue/denda, kirim reminder."""
from collections import deque
from datetime import date, datetime

from apscheduler.schedulers.background import BackgroundScheduler
from sqlalchemy import select

from .. import config
from ..database import SessionLocal
from ..models import OVERDUE, UNPAID, PARTIAL, Billing
from . import billing as svc
from .notify import rp, send_email

JOB_LOG: deque = deque(maxlen=30)
_scheduler: BackgroundScheduler | None = None


def _log(job: str, msg: str):
    JOB_LOG.appendleft({"waktu": datetime.now().strftime("%H:%M:%S"), "job": job, "hasil": msg})
    print(f"[JOB:{job}] {msg}")


def job_generate_billing() -> str:
    with SessionLocal() as db:
        res = svc.generate_due_semesters(db)
    msg = "; ".join(f"{r['semester']}: {r['created']} tagihan dibuat" for r in res) or "tidak ada semester baru"
    _log("generate_billing", msg)
    return msg


def job_update_overdue() -> str:
    with SessionLocal() as db:
        n = svc.refresh_all(db)
    msg = f"{n} billing overdue (status & denda diperbarui)"
    _log("update_overdue", msg)
    return msg


def job_send_reminders() -> str:
    sent = 0
    with SessionLocal() as db:
        svc.refresh_all(db)
        for b in db.scalars(select(Billing).where(Billing.status.in_([UNPAID, PARTIAL, OVERDUE]))):
            days = (b.due_date - date.today()).days
            if b.status == OVERDUE or 0 <= days <= 3:  # H-3 jatuh tempo atau sudah terlambat
                kind = "TERLAMBAT" if b.status == OVERDUE else f"jatuh tempo {days} hari lagi"
                body = (f"Halo {b.mahasiswa.nama},\n\nSPP {b.semester.nama} ({kind}).\n"
                        f"Sisa tagihan: {rp(b.remaining)} (termasuk denda {rp(b.late_fee)}).\n"
                        f"Jatuh tempo: {b.due_date.isoformat()}. Segera lunasi agar KRS tidak diblokir.")
                send_email(db, b.mahasiswa.email, f"Reminder SPP {b.semester.nama}", body, "reminder")
                sent += 1
    msg = f"{sent} email reminder dikirim"
    _log("send_reminders", msg)
    return msg


JOBS = {"generate_billing": job_generate_billing, "update_overdue": job_update_overdue, "send_reminders": job_send_reminders}


def start_scheduler():
    global _scheduler
    _scheduler = BackgroundScheduler()
    if config.SCHEDULER_DEMO:  # untuk video: jalan tiap beberapa detik
        _scheduler.add_job(job_generate_billing, "interval", seconds=20, id="generate_billing")
        _scheduler.add_job(job_update_overdue, "interval", seconds=30, id="update_overdue")
    else:  # produksi: cek tiap hari; billing hanya dibuat saat tanggal mulai semester tiba
        _scheduler.add_job(job_generate_billing, "cron", hour=0, minute=5, id="generate_billing")
        _scheduler.add_job(job_update_overdue, "cron", hour=0, minute=30, id="update_overdue")
    _scheduler.add_job(job_send_reminders, "cron", hour=8, minute=0, id="send_reminders")
    _scheduler.start()
    _log("scheduler", "mode DEMO (20 dtk/30 dtk)" if config.SCHEDULER_DEMO else "mode normal (cron harian)")


def stop_scheduler():
    if _scheduler:
        _scheduler.shutdown(wait=False)
