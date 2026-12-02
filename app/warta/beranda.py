from flask import render_template
from sqlalchemy import or_, select
from sqlalchemy.orm import selectinload

from app.extensions import db
from app.models import Pengumuman, Warta
from app.util import hari_ini
from app.warta import bp
from app.warta.foto import hero_aktif
from app.warta.publik import _respon

BATAS_BERANDA = 12


def pengumuman_tayang(batas=BATAS_BERANDA):
    """Pengumuman yang boleh dilihat umum: terbit, dan belum lewat tanggal acaranya."""
    hari = hari_ini()
    return db.session.scalars(
        select(Pengumuman)
        .where(
            Pengumuman.terbit.is_(True),
            or_(Pengumuman.tanggal_acara.is_(None), Pengumuman.tanggal_acara >= hari),
        )
        .options(selectinload(Pengumuman.foto))
        .order_by(Pengumuman.tanggal_acara.is_(None), Pengumuman.tanggal_acara, Pengumuman.id.desc())
        .limit(batas)
    ).all()


def status_tayang(p, hari=None):
    """'draf' | 'tayang' | 'lewat' untuk satu pengumuman (dipakai halaman kelola)."""
    hari = hari or hari_ini()
    if not p.terbit:
        return "draf"
    if p.tanggal_acara is not None and p.tanggal_acara < hari:
        return "lewat"
    return "tayang"


@bp.route("/beranda")
def beranda():
    """Halaman depan publik: tujuan kode QR. Tanpa login, tanpa data pribadi."""
    warta = db.session.scalar(
        select(Warta)
        .where(Warta.status == "terbit")
        .order_by(Warta.tanggal_ibadah.desc(), Warta.published_at.desc(), Warta.id.desc())
        .limit(1)
    )
    return _respon(render_template(
        "warta/beranda.html", warta=warta, daftar=pengumuman_tayang(), hero=hero_aktif(),
    ))
