from flask import Blueprint

bp = Blueprint("sm", __name__, url_prefix="/sm")

from app.sm import anak, jadwal, kelas, presensi, rekap  # noqa: E402,F401
