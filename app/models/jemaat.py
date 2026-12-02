from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import (
    CheckConstraint, ForeignKey, Index, Numeric, SmallInteger, String, Text,
    UniqueConstraint, func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship, validates

from app.extensions import db
from app.util import hari_ini

JENIS_KELAMIN = [("L", "Laki-laki"), ("P", "Perempuan")]
HUBUNGAN = [("kepala", "Kepala keluarga"), ("istri", "Istri"),
            ("anak", "Anak"), ("lainnya", "Lainnya")]
STATUS_NIKAH = [("belum_menikah", "Belum menikah"), ("menikah", "Menikah"),
                ("janda", "Janda"), ("duda", "Duda")]
STATUS = [("aktif", "Aktif"), ("pindah", "Pindah"), ("meninggal", "Meninggal")]


class Sektor(db.Model):
    """Sektor/wilayah pelayanan yang berlaku saat ini."""
    __tablename__ = "sektor"

    id: Mapped[int] = mapped_column(primary_key=True)
    nama: Mapped[str] = mapped_column(String(80), unique=True)
    keterangan: Mapped[str] = mapped_column(String(200), default="")
    pusat_lat: Mapped[float | None] = mapped_column(Numeric(9, 6), default=None)
    pusat_lng: Mapped[float | None] = mapped_column(Numeric(9, 6), default=None)

    keluarga: Mapped[list[Keluarga]] = relationship(back_populates="sektor")
    lokasi: Mapped[list[Lokasi]] = relationship(back_populates="sektor", order_by="Lokasi.nama")


# Wilayah pelayanan (= tabel `sektor`) beserta lokasi di dalamnya, sesuai hasil wawancara.
WILAYAH_AWAL = [
    ("Wilayah 1", ["Rata", "Gang Salak", "Gunung Toraja"]),
    ("Wilayah 2", ["Perumahan Griya", "Gunung Tembus", "Lokasi A", "Lokasi B"]),
    ("Wilayah 3", ["Amd", "Gunung Abadi"]),
    ("Wilayah 4", ["Daya Besar", "Kebun Jeruk", "Bukuan", "Palaran"]),
]


class Lokasi(db.Model):
    """Lokasi/permukiman di dalam satu sektor (wilayah). Satu lokasi hanya masuk satu sektor."""
    __tablename__ = "lokasi"

    id: Mapped[int] = mapped_column(primary_key=True)
    nama: Mapped[str] = mapped_column(String(80), unique=True)
    sektor_id: Mapped[int] = mapped_column(
        ForeignKey("sektor.id", ondelete="RESTRICT"), index=True
    )

    sektor: Mapped[Sektor] = relationship(back_populates="lokasi")
    keluarga: Mapped[list[Keluarga]] = relationship(back_populates="lokasi")


class KategoriJemaat(db.Model):
    """OIG / kelompok kategorial: SMGT, PPGT, PWGT, PKBGT."""
    __tablename__ = "kategori_jemaat"

    id: Mapped[int] = mapped_column(primary_key=True)
    kode: Mapped[str] = mapped_column(String(20), unique=True)
    nama: Mapped[str] = mapped_column(String(80))


class Keluarga(db.Model):
    """Kartu Keluarga (KK) gereja. Alamat dan koordinat disimpan di sini."""
    __tablename__ = "keluarga"

    id: Mapped[int] = mapped_column(primary_key=True)
    no_kk: Mapped[str] = mapped_column(String(30), unique=True)
    nama_kepala: Mapped[str] = mapped_column(String(120))
    alamat: Mapped[str] = mapped_column(Text, default="")
    sektor_id: Mapped[int | None] = mapped_column(
        ForeignKey("sektor.id", ondelete="SET NULL"), index=True, default=None
    )
    # Selalu searah dengan lokasi.sektor_id bila lokasi diisi (dijaga oleh kode, bukan oleh database).
    lokasi_id: Mapped[int | None] = mapped_column(
        ForeignKey("lokasi.id", ondelete="SET NULL"), index=True, default=None
    )
    latitude: Mapped[float | None] = mapped_column(Numeric(9, 6), default=None)
    longitude: Mapped[float | None] = mapped_column(Numeric(9, 6), default=None)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())

    sektor: Mapped[Sektor | None] = relationship(back_populates="keluarga")
    lokasi: Mapped[Lokasi | None] = relationship(back_populates="keluarga")
    anggota: Mapped[list[Jemaat]] = relationship(
        back_populates="keluarga", cascade="all, delete-orphan"
    )


class Jemaat(db.Model):
    __tablename__ = "jemaat"
    __table_args__ = (
        CheckConstraint("jenis_kelamin IN ('L','P')", name="ck_jemaat_jk"),
        CheckConstraint(
            "status_pernikahan IS NULL OR status_pernikahan IN "
            "('belum_menikah','menikah','janda','duda')",
            name="ck_jemaat_nikah",
        ),
        CheckConstraint(
            "status_pernikahan IS NULL OR status_pernikahan IN ('belum_menikah','menikah') "
            "OR (status_pernikahan = 'janda' AND jenis_kelamin = 'P') "
            "OR (status_pernikahan = 'duda' AND jenis_kelamin = 'L')",
            name="ck_jemaat_nikah_jk",
        ),
        Index("ix_jemaat_nama", "nama_lengkap"),
        Index("ix_jemaat_lahir", "tanggal_lahir"),
        Index("ix_jemaat_status", "status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    keluarga_id: Mapped[int] = mapped_column(
        ForeignKey("keluarga.id", ondelete="CASCADE"), index=True
    )
    nik: Mapped[str | None] = mapped_column(String(16), unique=True, default=None)
    nama_lengkap: Mapped[str] = mapped_column(String(120))
    jenis_kelamin: Mapped[str] = mapped_column(String(1))
    tempat_lahir: Mapped[str] = mapped_column(String(80), default="")
    tanggal_lahir: Mapped[date | None] = mapped_column(default=None)
    hubungan: Mapped[str] = mapped_column(String(20), default="lainnya")
    # NULL = belum diisi. Janda hanya untuk perempuan, duda hanya untuk laki-laki.
    status_pernikahan: Mapped[str | None] = mapped_column(String(20), default=None)
    sudah_baptis: Mapped[bool] = mapped_column(default=False)
    tanggal_baptis: Mapped[date | None] = mapped_column(default=None)
    sudah_sidi: Mapped[bool] = mapped_column(default=False)
    tanggal_sidi: Mapped[date | None] = mapped_column(default=None)
    no_hp: Mapped[str] = mapped_column(String(20), default="")
    status: Mapped[str] = mapped_column(String(20), default="aktif")
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())

    keluarga: Mapped[Keluarga] = relationship(back_populates="anggota")
    keanggotaan: Mapped[list[KeanggotaanOIG]] = relationship(
        back_populates="jemaat", cascade="all, delete-orphan"
    )

    @property
    def umur(self) -> int | None:
        if not self.tanggal_lahir:
            return None
        h = hari_ini()
        return h.year - self.tanggal_lahir.year - (
            (h.month, h.day) < (self.tanggal_lahir.month, self.tanggal_lahir.day)
        )


class KeanggotaanOIG(db.Model):
    """Keanggotaan seorang jemaat di satu OIG.

    Satu orang boleh ada di beberapa OIG, tetapi hanya boleh menjadi
    pengurus (memegang jabatan) di SATU OIG; di OIG lain ia anggota.
    Aturan ini dijaga database lewat kolom `slot_pengurus`: bernilai 1 untuk
    pengurus dan NULL untuk anggota, lalu UNIQUE(jemaat_id, slot_pengurus)
    membuat pengurus kedua untuk orang yang sama ditolak.
    """
    __tablename__ = "keanggotaan_oig"
    __table_args__ = (
        UniqueConstraint("jemaat_id", "kategori_id", name="uq_anggota_oig"),
        UniqueConstraint("jemaat_id", "slot_pengurus", name="uq_satu_jabatan"),
        CheckConstraint(
            "(peran = 'pengurus' AND slot_pengurus = 1) OR "
            "(peran = 'anggota' AND slot_pengurus IS NULL)",
            name="ck_peran_slot",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    jemaat_id: Mapped[int] = mapped_column(
        ForeignKey("jemaat.id", ondelete="CASCADE")
    )
    kategori_id: Mapped[int] = mapped_column(
        ForeignKey("kategori_jemaat.id", ondelete="CASCADE"), index=True
    )
    peran: Mapped[str] = mapped_column(String(10), default="anggota")
    jabatan: Mapped[str] = mapped_column(String(60), default="")
    slot_pengurus: Mapped[int | None] = mapped_column(SmallInteger, default=None)

    jemaat: Mapped[Jemaat] = relationship(back_populates="keanggotaan")
    kategori: Mapped[KategoriJemaat] = relationship()

    @validates("peran")
    def _atur_slot(self, _key, value):
        if value not in ("anggota", "pengurus"):
            raise ValueError("Peran harus 'anggota' atau 'pengurus'.")
        self.slot_pengurus = 1 if value == "pengurus" else None
        return value
