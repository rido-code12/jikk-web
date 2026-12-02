from __future__ import annotations

from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import db
from app.util import utcnow


class ClusterRun(db.Model):
    """Satu kali analisis K-Means atas titik rumah keluarga. Hasilnya disimpan agar dapat
    dibuka kembali dan dibandingkan, walaupun data keluarga berubah sesudahnya."""
    __tablename__ = "cluster_run"
    __table_args__ = (CheckConstraint("k >= 2", name="ck_cluster_k"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    k: Mapped[int]
    jumlah_kk: Mapped[int]
    jumlah_jemaat: Mapped[int]
    wcss: Mapped[float]
    silhouette: Mapped[float | None] = mapped_column(default=None)
    n_init: Mapped[int]
    seed: Mapped[int]
    catatan: Mapped[str] = mapped_column(String(200), default="")
    dibuat_oleh_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), default=None
    )
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    dibuat_oleh = relationship("User")
    pusat: Mapped[list[ClusterPusat]] = relationship(
        back_populates="run", cascade="all, delete-orphan", order_by="ClusterPusat.nomor"
    )
    anggota: Mapped[list[ClusterAnggota]] = relationship(
        back_populates="run", cascade="all, delete-orphan"
    )


class ClusterPusat(db.Model):
    __tablename__ = "cluster_pusat"
    __table_args__ = (UniqueConstraint("run_id", "nomor", name="uq_cluster_pusat"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("cluster_run.id", ondelete="CASCADE"), index=True)
    nomor: Mapped[int]            # 1..k, cluster terbesar = 1
    lat: Mapped[float]
    lng: Mapped[float]
    jumlah_kk: Mapped[int]
    jumlah_jemaat: Mapped[int]

    run: Mapped[ClusterRun] = relationship(back_populates="pusat")


class ClusterAnggota(db.Model):
    __tablename__ = "cluster_anggota"
    __table_args__ = (UniqueConstraint("run_id", "keluarga_id", name="uq_cluster_anggota"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("cluster_run.id", ondelete="CASCADE"), index=True)
    keluarga_id: Mapped[int] = mapped_column(
        ForeignKey("keluarga.id", ondelete="CASCADE"), index=True
    )
    nomor: Mapped[int]
    jarak_km: Mapped[float]       # jarak ke pusat cluster-nya

    run: Mapped[ClusterRun] = relationship(back_populates="anggota")
    keluarga = relationship("Keluarga")
