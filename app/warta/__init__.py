from flask import Blueprint

bp = Blueprint("warta", __name__)

from app.warta import beranda, foto, kelola, pengumuman, publik  # noqa: E402,F401