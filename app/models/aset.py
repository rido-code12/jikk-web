from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, Index, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import db

KONDISI = [("baik", "Baik"), ("perlu_perbaikan", "Perlu perbaikan"), ("rusak_berat", "Rusak berat")]
SUMBER = [("kas", "Kas gereja"), ("hibah", "Hibah / sumbangan")]
STATUS_ASET = [
    ("draf", "Draf"),
    ("diajukan", "Menunggu pengesahan"),
    ("disahkan", "Disahkan"),
    ("ditolak", "Ditolak"),
]

KATEGORI_ASET_AWAL = [
    "Tanah", "Bangunan", "Kendaraan", "Alat musik", "Sound system dan elektronik",
    "Perlengkapan ibadah", "Mebel dan perabot", "Lainnya",
]


class KategoriAset(db.Model):
    __tablename__ = "kategori_aset"

    id: Mapped[int] = mapped_column(primary_key=True)
    nama: Mapped[str] = mapped_column(String(60), unique=True)


class Aset(db.Model):
    __tablename__ = "aset"
    __table_args__ = (
        CheckConstraint("nilai_perolehan >= 0", name="ck_aset_nilai"),
        CheckConstraint("sumber IN ('kas','hibah')", name="ck_aset_sumber"),
        CheckConstraint(
            "kondisi IN ('baik','perlu_perbaikan','rusak_berat')", name="ck_aset_kondisi"
        ),
        CheckConstraint(
            "status IN ('draf','diajukan','disahkan','ditolak')", name="ck_aset_status"
        ),
        Index("ix_aset_status", "status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    kode_barang: Mapped[str] = mapped_column(String(40), unique=True)
    nama: Mapped[str] = mapped_column(String(150))
    kategori_id: Mapped[int] = mapped_column(ForeignKey("kategori_aset.id"))
    lokasi: Mapped[str] = mapped_column(String(120), default="")
    nilai_perolehan: Mapped[int] = mapped_column(BigInteger, default=0)  # rupiah
    tanggal_perolehan: Mapped[date]
    sumber: Mapped[str] = mapped_column(String(10), default="kas")
    kondisi: Mapped[str] = mapped_column(String(20), default="baik")  # = riwayat terakhir
    catatan: Mapped[str] = mapped_column(Text, default="")

    status: Mapped[str] = mapped_column(String(10), default="draf")
    dibuat_oleh_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), default=None
    )
    diajukan_oleh_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), default=None
    )
    diajukan_at: Mapped[datetime | None] = mapped_column(default=None)
    disahkan_oleh_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), default=None
    )
    disahkan_at: Mapped[datetime | None] = mapped_column(default=None)
    alasan_tolak: Mapped[str] = mapped_column(String(255), default="")

    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), onupdate=func.now()
    )

    kategori: Mapped[KategoriAset] = relationship()
    dibuat_oleh = relationship("User", foreign_keys=[dibuat_oleh_id])
    diajukan_oleh = relationship("User", foreign_keys=[diajukan_oleh_id])
    disahkan_oleh = relationship("User", foreign_keys=[disahkan_oleh_id])
    riwayat: Mapped[list[RiwayatKondisi]] = relationship(
        back_populates="aset",
        cascade="all, delete-orphan",
        order_by="RiwayatKondisi.tanggal, RiwayatKondisi.id",
    )


class RiwayatKondisi(db.Model):
    """Setiap perubahan kondisi aset. Sumber variabel 'riwayat kondisi' dan
    'frekuensi kerusakan' pada skor prioritas (Langkah 17)."""
    __tablename__ = "riwayat_kondisi"
    __table_args__ = (
        CheckConstraint(
            "kondisi IN ('baik','perlu_perbaikan','rusak_berat')", name="ck_riwayat_kondisi"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    aset_id: Mapped[int] = mapped_column(
        ForeignKey("aset.id", ondelete="CASCADE"), index=True
    )
    kondisi: Mapped[str] = mapped_column(String(20))
    tanggal: Mapped[date]
    catatan: Mapped[str] = mapped_column(String(255), default="")
    dicatat_oleh_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), default=None
    )
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())

    aset: Mapped[Aset] = relationship(back_populates="riwayat")
    dicatat_oleh = relationship("User", foreign_keys=[dicatat_oleh_id])
