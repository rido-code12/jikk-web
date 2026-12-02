from flask_login import LoginManager
from flask_sqlalchemy import SQLAlchemy
from flask_wtf.csrf import CSRFProtect

db = SQLAlchemy()
login_manager = LoginManager()
csrf = CSRFProtect()

login_manager.login_view = "auth.login"
login_manager.login_message = "Silakan masuk terlebih dahulu."
login_manager.login_message_category = "warning"


from sqlalchemy import event
from sqlalchemy.engine import Engine


@event.listens_for(Engine, "connect")
def _sesi_mysql_utc(dbapi_connection, _record):
    """Semua cap waktu disimpan sebagai UTC. Tanpa ini, NOW() di MySQL memakai zona server
    (mis. WITA) sedangkan kode Python memakai UTC, sehingga satu tabel bisa berisi dua zona."""
    if type(dbapi_connection).__module__.startswith("pymysql"):
        kursor = dbapi_connection.cursor()
        try:
            kursor.execute("SET time_zone = '+00:00'")
        finally:
            kursor.close()
