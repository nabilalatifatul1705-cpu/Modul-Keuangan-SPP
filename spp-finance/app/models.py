"""Payment schema: billing, payment, payment_method (+ master data & log)."""
from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base

# Status billing
UNPAID, PARTIAL, PAID, OVERDUE = "unpaid", "partial", "paid", "overdue"


class ProgramStudi(Base):
    __tablename__ = "program_studi"
    id: Mapped[int] = mapped_column(primary_key=True)
    kode: Mapped[str] = mapped_column(String(10), unique=True)
    nama: Mapped[str] = mapped_column(String(100))
    tarif_spp: Mapped[int] = mapped_column(Integer)  # Rupiah per semester


class Mahasiswa(Base):
    __tablename__ = "mahasiswa"
    id: Mapped[int] = mapped_column(primary_key=True)
    nim: Mapped[str] = mapped_column(String(20), unique=True, index=True)
    nama: Mapped[str] = mapped_column(String(100))
    email: Mapped[str] = mapped_column(String(120))
    prodi_id: Mapped[int] = mapped_column(ForeignKey("program_studi.id"))
    aktif: Mapped[bool] = mapped_column(Boolean, default=True)
    prodi: Mapped[ProgramStudi] = relationship()


class Semester(Base):
    __tablename__ = "semester"
    id: Mapped[int] = mapped_column(primary_key=True)
    nama: Mapped[str] = mapped_column(String(50), unique=True)
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    billing_generated: Mapped[bool] = mapped_column(Boolean, default=False)


class PaymentMethod(Base):
    __tablename__ = "payment_method"
    id: Mapped[int] = mapped_column(primary_key=True)
    kode: Mapped[str] = mapped_column(String(20), unique=True)
    nama: Mapped[str] = mapped_column(String(60))


class Billing(Base):
    __tablename__ = "billing"
    __table_args__ = (UniqueConstraint("mahasiswa_id", "semester_id", name="uq_billing_mhs_sem"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    mahasiswa_id: Mapped[int] = mapped_column(ForeignKey("mahasiswa.id"), index=True)
    semester_id: Mapped[int] = mapped_column(ForeignKey("semester.id"))
    amount: Mapped[int] = mapped_column(Integer)          # pokok tagihan
    late_fee: Mapped[int] = mapped_column(Integer, default=0)  # denda
    paid_amount: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(10), default=UNPAID, index=True)
    due_date: Mapped[date] = mapped_column(Date)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)

    mahasiswa: Mapped[Mahasiswa] = relationship()
    semester: Mapped[Semester] = relationship()
    payments: Mapped[list["Payment"]] = relationship(back_populates="billing")

    @property
    def total(self) -> int:
        return self.amount + self.late_fee

    @property
    def remaining(self) -> int:
        return max(self.total - self.paid_amount, 0)


class Payment(Base):
    __tablename__ = "payment"
    id: Mapped[int] = mapped_column(primary_key=True)
    billing_id: Mapped[int] = mapped_column(ForeignKey("billing.id"), index=True)
    method_id: Mapped[int] = mapped_column(ForeignKey("payment_method.id"))
    amount: Mapped[int] = mapped_column(Integer)
    transaction_id: Mapped[str | None] = mapped_column(String(60), unique=True, nullable=True)
    source: Mapped[str] = mapped_column(String(10), default="manual")  # manual | webhook
    paid_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)

    billing: Mapped[Billing] = relationship(back_populates="payments")
    method: Mapped[PaymentMethod] = relationship()


class EmailLog(Base):
    __tablename__ = "email_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    to: Mapped[str] = mapped_column(String(120))
    subject: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(String(4000))
    kind: Mapped[str] = mapped_column(String(20))  # receipt | reminder
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)


class KRS(Base):
    __tablename__ = "krs"
    id: Mapped[int] = mapped_column(primary_key=True)
    mahasiswa_id: Mapped[int] = mapped_column(ForeignKey("mahasiswa.id"), index=True)
    kode_mk: Mapped[str] = mapped_column(String(10))
    nama_mk: Mapped[str] = mapped_column(String(100))
    sks: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
