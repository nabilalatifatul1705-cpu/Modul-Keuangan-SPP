import json, os, tempfile
from datetime import date, timedelta

os.environ["DATABASE_URL"] = f"sqlite:///{tempfile.mkdtemp()}/t.db"
os.environ["DISABLE_SCHEDULER"] = "1"

import pytest
from fastapi.testclient import TestClient

import seed
from app.main import app
from app.services.webhook import sign

seed.main()
client = TestClient(app)


def hook(payload, sig=None):
    raw = json.dumps(payload, separators=(",", ":")).encode()
    return client.post("/webhook/payment", content=raw, headers={"X-Signature": sig if sig is not None else sign(raw)})


def bills(nim):
    return client.get(f"/api/billings?nim={nim}").json()


def test_new_semester_generates_amount_by_prodi():
    s = client.post("/api/semesters", json={"nama": "Genap 2026/2027", "start_date": date.today().isoformat(),
                                            "end_date": (date.today() + timedelta(days=170)).isoformat()}).json()
    r = client.post("/api/admin/jobs/generate_billing").json()
    assert "Genap 2026/2027: 38 tagihan" in r["hasil"]        # hanya mahasiswa aktif
    ti = [b for b in bills("2024001") if b["semester"] == "Genap 2026/2027"][0]   # Teknik Informatika
    mj = [b for b in bills("2024003") if b["semester"] == "Genap 2026/2027"][0]   # Manajemen
    assert ti["amount"] == 5_000_000 and mj["amount"] == 4_000_000 and ti["status"] == "unpaid"
    assert ti["due_date"] == (date.today() + timedelta(days=14)).isoformat()
    assert client.post("/api/admin/jobs/generate_billing").json()["hasil"].startswith("tidak ada")  # idempotent


def test_partial_then_paid_manual():
    b = [x for x in bills("2024001") if x["semester"] == "Genap 2026/2027"][0]
    r = client.post("/api/payments", json={"billing_id": b["id"], "amount": 2_000_000, "method": "TRANSFER"}).json()
    assert r["billing"]["status"] == "partial"
    r = client.post("/api/payments", json={"billing_id": b["id"], "amount": 3_000_000, "method": "TRANSFER"}).json()
    assert r["billing"]["status"] == "paid"
    assert client.post("/api/payments", json={"billing_id": b["id"], "amount": 1000, "method": "CASH"}).status_code == 409


def test_webhook_signature_duplicate_and_receipt():
    b = [x for x in bills("2024003") if x["semester"] == "Genap 2026/2027"][0]
    p = {"transaction_id": "TRX-T1", "billing_id": b["id"], "amount": 4_000_000, "status": "success", "method": "VA_BCA"}
    assert hook(p, sig="salah").status_code == 401
    r = hook(p)
    assert r.status_code == 200 and r.json()["billing_status"] == "paid"
    assert hook(p).json()["result"] == "duplicate"
    mails = client.get("/api/emails").json()
    assert any(m["to"] == "2024003@student.kampus.ac.id" and m["kind"] == "receipt" for m in mails)


def test_overpay_rejected_and_atomic():
    b = [x for x in bills("2024004") if x["semester"] == "Genap 2026/2027"][0]
    r = hook({"transaction_id": "TRX-T2", "billing_id": b["id"], "amount": 99_000_000, "status": "success"})
    assert r.status_code == 422
    assert [x for x in bills("2024004") if x["id"] == b["id"]][0]["paid"] == 0


def test_krs_blocked_with_overdue_and_unblocked_after_payment():
    assert client.get("/api/krs/2024001/eligibility").json()["boleh_isi_krs"] is True
    r = client.post("/api/krs", json={"nim": "2024001", "kode_mk": ["IF101", "IF202"]})
    assert r.status_code == 200 and r.json()["total_sks"] == 6

    r = client.post("/api/krs", json={"nim": "2024002", "kode_mk": ["IF101"]})
    assert r.status_code == 403 and "tunggakan" in r.json()["detail"].lower()
    for b in bills("2024002"):
        if b["status"] == "overdue":
            assert b["late_fee"] > 0
            hook({"transaction_id": f"TRX-K{b['id']}", "billing_id": b["id"], "amount": b["remaining"], "status": "success"})
    assert client.post("/api/krs", json={"nim": "2024002", "kode_mk": ["IF101"]}).status_code == 200


def test_dashboard_and_ai():
    assert client.get("/api/dashboard/kpi").json()["total_tagihan"] > 0
    assert len(client.get("/api/dashboard/prodi").json()) == 4
    assert len(client.get("/api/dashboard/bulanan").json()) == 12
    ai = client.get("/api/ai/insights").json()
    assert len(ai["top10_tunggakan"]) <= 10 and ai["rekomendasi"]
    assert client.get("/api/export/payments.csv").text.startswith("nim,jumlah,tanggal,status")
