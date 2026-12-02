from flask import Blueprint

from app.extensions import csrf

bp = Blueprint("api", __name__, url_prefix="/api/v1")
# API memakai header Authorization (bukan cookie), jadi tidak rentan CSRF.
csrf.exempt(bp)


@bp.after_request
def _tanpa_cache(resp):
    resp.headers["Cache-Control"] = "no-store"
    return resp


from app.api import routes  # noqa: E402,F401
