from flask import Blueprint

bp = Blueprint("cluster", __name__, url_prefix="/cluster")

from app.cluster import routes  # noqa: E402,F401
