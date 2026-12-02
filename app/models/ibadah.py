from __future__ import annotations

from datetime import date, datetime, time

from sqlalchemy import CheckConstraint, ForeignKey, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import db

JENIS_IBADAH = [
    ("minggu", "Ibadah Minggu"),
    ("ppgt", "Ibadah PPGT"),
    ("pwgt", "Ibadah PWGT"),
    ("keluarga", "Ibadah Keluarga"),
]
PERAN_TUGAS = [
    ("firman", "Pelayan Firman"),
    ("liturgis", "Liturgis"),
    ("pendamping", "Majelis Pendamping"),
]


class PolaIbadah(db.Model):
    """Aturan ibadah yang berulang tiap minggu (mis. Minggu 08.00). Pola tidak menampilkan apa pun
    sendiri: tombol "Buat jadwal" menurunkannya menjadi baris `Ibadah` per tanggal, yang
    kemudian bisa diubah atau dibatalkan satu per satu (pengecualian)."""
    __tablename__ = "pola_ibadah"
    __table_args__ = (
        CheckConstraint("hari BETWEEN 0 AND 6", name="ck_pola_hari"),
        CheckConstraint("jam_selesai > jam_mulai", name="ck_pola_jam"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    jenis: Mapped[str] = mapped_column(String(12))
    judul: Mapped[str] = mapped_column(String(120), default="")
    hari: Mapped[int]  # 0 = Senin ... 6 = Minggu (sama dengan date.weekday())
    jam_mulai: Mapped[time]
    jam_selesai: Mapped[time]
    tempat: Mapped[str] = mapped_column(String(120), default="")
    sektor_id: Mapped[int | None] = mapped_column(
        ForeignKey("sektor.id", ondelete="SET NULL"), default=None
    )
    mulai: Mapped[date]
    sampai: Mapped[date | None] = mapped_column(default=None)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())

    sektor = relationship("Sektor")


class Ibadah(db.Model):
    """Satu pelaksanaan ibadah pada satu tanggal."""
    __tablename__ = "ibadah"
    __table_args__ = (
        UniqueConstraint("pola_id", "tanggal", name="uq_ibadah_pola_tanggal"),
        CheckConstraint("jam_selesai > jam_mulai", name="ck_ibadah_jam"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tanggal: Mapped[date] = mapped_column(index=True)
    jam_mulai: Mapped[time]
    jam_selesai: Mapped[time]
    jenis: Mapped[str] = mapped_column(String(12))
    judul: Mapped[str] = mapped_column(String(120), default="")
    tempat: Mapped[str] = mapped_column(String(120), default="")
    sektor_id: Mapped[int | None] = mapped_column(
        ForeignKey("sektor.id", ondelete="SET NULL"), default=None
    )
    pola_id: Mapped[int | None] = mapped_column(
        ForeignKey("pola_ibadah.id", ondelete="SET NULL"), index=True, default=None
    )
    batal: Mapped[bool] = mapped_column(default=False)
    catatan: Mapped[str] = mapped_column(String(255), default="")
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())

    sektor = relationship("Sektor")
    tugas: Mapped[list[TugasIbadah]] = relationship(
        back_populates="ibadah", cascade="all, delete-orphan", order_by="TugasIbadah.id"
    )

    @property
    def nama(self):
        return self.judul or dict(JENIS_IBADAH).get(self.jenis, self.jenis)


class TugasIbadah(db.Model):
    """Penugasan seorang majelis (akun pengguna) pada satu ibadah."""
    __tablename__ = "tugas_ibadah"
    __table_args__ = (UniqueConstraint("ibadah_id", "user_id", name="uq_tugas_ibadah"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    ibadah_id: Mapped[int] = mapped_column(ForeignKey("ibadah.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    peran: Mapped[str] = mapped_column(String(12))

    ibadah: Mapped[Ibadah] = relationship(back_populates="tugas")
    user = relationship("User")
