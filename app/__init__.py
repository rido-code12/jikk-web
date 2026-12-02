import hmac

from flask import Flask

from app.config import Config
from app.extensions import csrf, db, login_manager
from app.util import waktu_lokal


def create_app():
    app = Flask(__name__)
    app.config.from_object(Config)

    db.init_app(app)
    app.add_template_filter(waktu_lokal, "waktu_lokal")
    csrf.init_app(app)
    login_manager.init_app(app)

    from app import models
    from app.aset import bp as aset_bp
    from app.api import bp as api_bp
    from app.cluster import bp as cluster_bp
    from app.ibadah import bp as ibadah_bp
    from app.auth import bp as auth_bp
    from app.cli import register_cli
    from app.jemaat import bp as jemaat_bp
    from app.main import bp as main_bp
    from app.pengguna import bp as pengguna_bp
    from app.sm import bp as sm_bp
    from app.warta import bp as warta_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(aset_bp)
    app.register_blueprint(main_bp)
    app.register_blueprint(jemaat_bp)
    app.register_blueprint(warta_bp)
    app.register_blueprint(pengguna_bp)
    app.register_blueprint(sm_bp)
    app.register_blueprint(api_bp)
    app.register_blueprint(cluster_bp)
    app.register_blueprint(ibadah_bp)
    register_cli(app)

    from app import galat
    galat.daftar(app)

    @login_manager.user_loader
    def load_user(user_id):
        # Format id sesi: "<id>.<potongan hash password>"
        id_, _, token = str(user_id).partition(".")
        if not id_.isdigit():
            return None
        user = db.session.get(models.User, int(id_))
        if user is None or not user.aktif:
            return None  # akun dinonaktifkan -> sesi langsung tidak berlaku
        if not hmac.compare_digest(token, user.password_hash[-12:]):
            return None  # password sudah diganti -> sesi lama tidak berlaku
        return user

    @app.context_processor
    def inject_helpers():
        from flask_login import current_user

        def can(kode):
            return current_user.is_authenticated and current_user.has_permission(kode)

        return {"can": can}

    return app
