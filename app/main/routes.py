from flask import render_template
from flask_login import current_user, login_required

from app.main import bp
from app.main.dashboard import kumpulkan


@bp.route("/")
@login_required
def dashboard():
    return render_template("dashboard.html", d=kumpulkan(current_user))
