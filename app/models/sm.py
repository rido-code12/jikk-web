from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import CheckConstraint, ForeignKey, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import db
from app.util import utcnow

KELAS_AWAL = [("Indria", 0, 5), ("Kecil", 6, 8), ("Besar", 9, 12), ("Remaja", 13, 17)]
# Susunan kelas sebelum Langkah 28. Dipakai perintah `ganti-kelas-sm` untuk mengubah data yang sudah ada.
KELAS_LAMA = [("Balita", 0, 5), ("Kecil", 6, 8), ("Tengah", 9, 11), ("Besar", 12, 14)]


class KelasSM(db.Model):
    """Kelas Sekolah Minggu menurut rentang usia (inklusif, dalam tahun)."""
    __tablename__ = "kelas_sm"
    __table_args__ = (
        CheckConstraint("usia_min >= 0 AND usia_max >= usia_min AND usia_max <= 25",
                        name="ck_kelas_usia"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    nama: Mapped[str] = mapped_column(String(40), unique=True)
    usia_min: Mapped[int]
    usia_max: Mapped[int]


class PertemuanSM(db.Model):
    """Satu sesi Sekolah Minggu untuk satu kelas pada satu tanggal."""
    __tablename__ = "pertemuan_sm"
    __table_args__ = (UniqueConstraint("tanggal", "kelas_id", name="uq_pertemuan"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    tanggal: Mapped[date] = mapped_column(index=True)
    kelas_id: Mapped[int] = mapped_column(ForeignKey("kelas_sm.id", ondelete="RESTRICT"))
    materi: Mapped[str] = mapped_column(String(150), default="")
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())

    kelas: Mapped[KelasSM] = relationship()
    guru: Mapped[list[TugasGuruSM]] = relationship(
        back_populates="pertemuan", cascade="all, delete-orphan", order_by="TugasGuruSM.id"
    )
    presensi: Mapped[list[PresensiAnak]] = relationship(
        back_populates="pertemuan", cascade="all, delete-orphan"
    )


class TugasGuruSM(db.Model):
    """Penugasan guru pada satu pertemuan (= jadwal GSM). Kolom `status` dipakai
    untuk presensi guru pada Langkah 19: NULL = belum dicatat."""
    __tablename__ = "tugas_guru_sm"
    __table_args__ = (
        UniqueConstraint("pertemuan_id", "user_id", name="uq_tugas_guru"),
        CheckConstraint("status IS NULL OR status IN ('hadir','izin','absen')",
                        name="ck_tugas_status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    pertemuan_id: Mapped[int] = mapped_column(
        ForeignKey("pertemuan_sm.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    status: Mapped[str | None] = mapped_column(String(10), default=None)
    # waktu kejadian status terakhir (UTC); dipakai aturan "yang terbaru menang" saat sinkronisasi
    status_at: Mapped[datetime | None] = mapped_column(default=None)

    pertemuan: Mapped[PertemuanSM] = relationship(back_populates="guru")
    user = relationship("User")


STATUS_ANAK = [("hadir", "Hadir"), ("izin", "Izin"), ("sakit", "Sakit"), ("alpa", "Alpa")]
STATUS_GURU = [("hadir", "Hadir"), ("izin", "Izin"), ("absen", "Absen")]


class PresensiAnak(db.Model):
    """Presensi satu anak pada satu pertemuan. Baris tidak ada = belum dicatat.
    UNIQUE(pertemuan, anak) membuat pengiriman ulang (sinkronisasi Android)
    selalu menjadi pembaruan, bukan data ganda."""
    __tablename__ = "presensi_anak"
    __table_args__ = (
        UniqueConstraint("pertemuan_id", "jemaat_id", name="uq_presensi_anak"),
        CheckConstraint("status IN ('hadir','izin','sakit','alpa')", name="ck_presensi_status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    pertemuan_id: Mapped[int] = mapped_column(
        ForeignKey("pertemuan_sm.id", ondelete="CASCADE"), index=True
    )
    jemaat_id: Mapped[int] = mapped_column(
        ForeignKey("jemaat.id", ondelete="CASCADE"), index=True
    )
    status: Mapped[str] = mapped_column(String(10))
    dicatat_oleh_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), default=None
    )
    # Waktu kejadian (UTC), diisi EKSPLISIT oleh kode (web: utcnow(); API: waktu dari perangkat).
    # Sengaja tanpa onupdate agar tidak menimpa cap waktu perangkat.
    diubah_at: Mapped[datetime] = mapped_column(default=utcnow, server_default=func.now())

    pertemuan: Mapped[PertemuanSM] = relationship(back_populates="presensi")
    jemaat = relationship("Jemaat")
