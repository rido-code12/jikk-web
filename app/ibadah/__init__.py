from flask import Blueprint

bp = Blueprint("ibadah", __name__, url_prefix="/ibadah")

from app.ibadah import jadwal, majelis, pola  # noqa: E402,F401
