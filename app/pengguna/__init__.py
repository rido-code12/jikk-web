from flask import Blueprint

bp = Blueprint("pengguna", __name__, url_prefix="/pengguna")

from app.pengguna import routes  # noqa: E402,F401