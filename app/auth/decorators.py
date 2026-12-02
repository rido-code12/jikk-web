from functools import wraps

from flask import abort
from flask_login import current_user

from app.extensions import login_manager


def permission_required(*kode):
    """Belum login -> ke halaman login. Login tapi tanpa hak -> 403."""

    def dekorator(view):
        @wraps(view)
        def dibungkus(*args, **kwargs):
            if not current_user.is_authenticated:
                return login_manager.unauthorized()
            if not all(current_user.has_permission(k) for k in kode):
                abort(403)
            return view(*args, **kwargs)

        return dibungkus

    return dekorator

def any_permission_required(*kode: str):
    """Seperti permission_required, tetapi cukup memiliki SALAH SATU permission."""

    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if not current_user.is_authenticated:
                return login_manager.unauthorized()
            if not any(current_user.has_permission(k) for k in kode):
                abort(403)
            return view(*args, **kwargs)

        return wrapped

    return decorator