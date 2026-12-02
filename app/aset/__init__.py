from flask import Blueprint

bp = Blueprint("aset", __name__, url_prefix="/aset")

from app.aset import routes  # noqa: E402,F401
