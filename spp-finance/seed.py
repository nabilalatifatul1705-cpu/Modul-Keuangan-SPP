"""Isi database dengan data demo: 4 prodi, 40 mahasiswa, 3 semester lampau dengan riwayat pembayaran."""
import random
from datetime import date, datetime, timedelta

from app.database import Base, SessionLocal, engine
from app.main import ensure_methods
from app.models import Billing, Mahasiswa, ProgramStudi, Semester
from app.services import billing as svc

rnd = random.Random(42)
NAMA = ["Aditya Pratama", "Bunga Lestari", "Citra Maharani", "Dimas Saputra", "Eka Wijaya", "Fajar Nugroho",
        "Gita Permata", "Hendra Kusuma", "Intan Safitri", "Joko Santoso", "Kartika Dewi", "Lukman Hakim",
        "Maya Anggraini", "Nanda Ramadhan", "Olivia Putri", "Putra Mahendra", "Qori Aulia", "Rizky Firmansyah",
        "Sari Wulandari", "Tegar Prakoso", "Umi Kalsum", "Vina Oktavia", "Wahyu Hidayat", "Xena Amelia",
        "Yoga Pranata", "Zahra Nabila", "Andini Rahma", "Bagas Setiawan", "Cindy Paramitha", "Doni Irawan",
        "Elsa Marlina", "Farhan Azhari", "Gilang Ramadhan", "Hana Salsabila", "Irfan Maulana", "Jihan Fadila",
        "Kevin Alamsyah", "Laras Ayu", "Mario Tanujaya", "Nadia Kirana"]


def pay(db, b, when: date, fraction: float = 1.0):
    svc.refresh_billing(b, when)
    amount = b.remaining if fraction >= 1 else int(b.total * fraction // 1000 * 1000)
    svc.process_payment(db, b.id, amount, rnd.choice(["TRANSFER", "VA_BCA", "VA_MANDIRI", "QRIS", "CASH"]),
                        paid_at=datetime.combine(when, datetime.min.time()).replace(hour=rnd.randint(8, 17)))


def main():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    today = date.today()
    with SessionLocal() as db:
        ensure_methods(db)
        prodi = [ProgramStudi(kode="TI", nama="Teknik Informatika", tarif_spp=5_000_000),
                 ProgramStudi(kode="TS", nama="Teknik Sipil", tarif_spp=5_000_000),
                 ProgramStudi(kode="MJ", nama="Manajemen", tarif_spp=4_000_000),
                 ProgramStudi(kode="AK", nama="Akuntansi", tarif_spp=4_000_000)]
        db.add_all(prodi)
        db.flush()
        mhs = []
        for i, nama in enumerate(NAMA):
            m = Mahasiswa(nim=f"2024{i + 1:03d}", nama=nama, email=f"2024{i + 1:03d}@student.kampus.ac.id",
                          prodi_id=prodi[i % 4].id, aktif=i < 38)  # 2 mahasiswa non-aktif (tidak ditagih)
            mhs.append(m)
        db.add_all(mhs)
        db.flush()

        specs = [("Ganjil 2025/2026", 330), ("Genap 2025/2026", 150), ("Ganjil 2026/2027", 45)]
        for idx, (nama, ago) in enumerate(specs):
            start = today - timedelta(days=ago)
            s = Semester(nama=nama, start_date=start, end_date=start + timedelta(days=170))
            db.add(s)
            db.commit()
            svc.generate_billing(db, s.id)
            for b in db.query(Billing).filter_by(semester_id=s.id).all():
                i = int(b.mahasiswa.nim[-3:]) - 1
                if i == 0:  # demo: selalu lunas -> boleh isi KRS
                    pay(db, b, start + timedelta(days=3)); continue
                if i == 1 and idx == 2:  # demo: sengaja menunggak -> KRS diblokir
                    continue
                if idx == 0:
                    pay(db, b, start + timedelta(days=rnd.randint(1, 40)))
                elif idx == 1:
                    if rnd.random() < 0.88:
                        pay(db, b, start + timedelta(days=rnd.randint(1, 35)))
                else:
                    r = rnd.random()
                    if r < 0.50:
                        pay(db, b, start + timedelta(days=rnd.randint(1, 13)))
                    elif r < 0.65:
                        pay(db, b, start + timedelta(days=rnd.randint(1, 13)), fraction=rnd.choice([0.4, 0.5, 0.7]))
                    elif r < 0.72:  # bayar terlambat bulan ini (kena denda) -> grafik bulan berjalan terisi
                        pay(db, b, today - timedelta(days=rnd.randint(0, min(today.day - 1, 10))))
        svc.refresh_all(db)
        print(f"Seed selesai: {len(mhs)} mahasiswa, {len(specs)} semester. Hari ini: {today}")


if __name__ == "__main__":
    main()
