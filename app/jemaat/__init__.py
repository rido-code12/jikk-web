from flask import Blueprint

bp = Blueprint("jemaat", __name__, url_prefix="/jemaat")

from app.jemaat import anggota, daftar, keluarga, koordinat, sektor, statistik  # noqa: E402,F401
