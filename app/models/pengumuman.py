from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import ForeignKey, Index, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import db


class Pengumuman(db.Model):
    """Acara atau pengumuman yang tampil di beranda publik (halaman tujuan kode QR)."""
    __tablename__ = "pengumuman"
    __table_args__ = (Index("ix_pengumuman_terbit_tanggal", "terbit", "tanggal_acara"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    judul: Mapped[str] = mapped_column(String(120))
    isi: Mapped[str] = mapped_column(Text, default="")
    # Kosong = pengumuman umum yang tayang sampai ditarik; terisi = otomatis hilang setelah tanggalnya lewat.
    tanggal_acara: Mapped[date | None] = mapped_column(default=None)
    waktu: Mapped[str] = mapped_column(String(40), default="")
    tempat: Mapped[str] = mapped_column(String(120), default="")
    terbit: Mapped[bool] = mapped_column(default=False)
    created_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), default=None
    )
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), onupdate=func.now()
    )

    pembuat = relationship("User", foreign_keys=[created_by_id])
    # Foto sampul (opsional, satu per pengumuman). Ikut terhapus bersama pengumumannya.
    foto = relationship("FotoBeranda", back_populates="pengumuman", uselist=False,
                        cascade="all, delete-orphan", passive_deletes=True)


class FotoBeranda(db.Model):
    """Foto beranda publik: 'hero' (latar judul, satu yang aktif) atau 'acara' (sampul satu pengumuman).
    Berkasnya ada di folder instance/foto_beranda/ dengan nama acak; di sini hanya catatannya."""
    __tablename__ = "foto_beranda"

    id: Mapped[int] = mapped_column(primary_key=True)
    jenis: Mapped[str] = mapped_column(String(10))
    pengumuman_id: Mapped[int | None] = mapped_column(
        ForeignKey("pengumuman.id", ondelete="CASCADE"), unique=True, default=None
    )
    berkas: Mapped[str] = mapped_column(String(40), unique=True)
    lebar: Mapped[int] = mapped_column(default=0)
    tinggi: Mapped[int] = mapped_column(default=0)
    # Keterangan untuk pembaca layar. Kosong = foto dianggap hiasan.
    alt: Mapped[str] = mapped_column(String(160), default="")
    created_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), default=None
    )
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())

    pengumuman = relationship("Pengumuman", back_populates="foto")
