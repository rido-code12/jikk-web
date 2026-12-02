from __future__ import annotations

from datetime import date, datetime
from sqlalchemy.dialects.mysql import MEDIUMTEXT
from sqlalchemy import CheckConstraint, ForeignKey, Index, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import db

STATUS_WARTA = [("draf", "Draf"), ("terbit", "Terbit")]


class Warta(db.Model):
    """Satu edisi warta jemaat (biasanya satu per minggu)."""
    __tablename__ = "warta"
    __table_args__ = (
        CheckConstraint("status IN ('draf','terbit')", name="ck_warta_status"),
        Index("ix_warta_status_tanggal", "status", "tanggal_ibadah"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    judul: Mapped[str] = mapped_column(String(150))
    tema: Mapped[str] = mapped_column(String(150), default="")
    tanggal_ibadah: Mapped[date]
    status: Mapped[str] = mapped_column(String(10), default="draf")
    created_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), default=None
    )
    published_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), default=None
    )
    published_at: Mapped[datetime | None] = mapped_column(default=None)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), onupdate=func.now()
    )

    bagian: Mapped[list[WartaBagian]] = relationship(
        back_populates="warta",
        cascade="all, delete-orphan",
        order_by="WartaBagian.urutan",
    )
    pembuat = relationship("User", foreign_keys=[created_by_id])
    penerbit = relationship("User", foreign_keys=[published_by_id])


class WartaBagian(db.Model):
    """Satu bagian dalam warta (Tata Ibadah, Pengumuman, dst), berurutan."""
    __tablename__ = "warta_bagian"
    __table_args__ = (
          CheckConstraint("tipe IN ('teks','tabel')", name="ck_bagian_tipe"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    warta_id: Mapped[int] = mapped_column(
        ForeignKey("warta.id", ondelete="CASCADE"), index=True
    )
    urutan: Mapped[int]
    judul: Mapped[str] = mapped_column(String(120), default="")
      # 'teks': isi berupa teks biasa. 'tabel': isi di `data_tabel` (JSON, lihat warta/tabel.py).
    tipe: Mapped[str] = mapped_column(String(10), default="teks", server_default="teks")    
    isi: Mapped[str] = mapped_column(Text)
    data_tabel: Mapped[str | None] = mapped_column(MEDIUMTEXT, default=None)

    warta: Mapped[Warta] = relationship(back_populates="bagian")