import re

from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import current_user
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload

from app.auth.decorators import permission_required
from app.extensions import db
from app.models import Role, User
from app.pengguna import bp

POLA_USERNAME = re.compile(r"^[a-z0-9._-]{3,30}$")


def _izin_roles(roles) -> set[str]:
    return {p.kode for r in roles for p in r.permissions}


def _peran_boleh() -> list[Role]:
    """Peran yang boleh diberikan oleh pengguna saat ini: hanya peran yang
    seluruh izinnya juga dimiliki si pemberi (cegah naik hak akses)."""
    milik = _izin_roles(current_user.roles)
    semua = db.session.scalars(
        select(Role).options(selectinload(Role.permissions)).order_by(Role.id)
    ).all()
    return [r for r in semua if _izin_roles([r]) <= milik]


def _boleh_kelola(target: User) -> bool:
    return _izin_roles(target.roles) <= _izin_roles(current_user.roles)


def _ambil_target(user_id: int) -> User:
    target = db.get_or_404(User, user_id)
    if not _boleh_kelola(target):
        abort(403)
    return target


def _cek_password(baru: str, ulang: str) -> str | None:
    if not 8 <= len(baru) <= 128:
        return "Password harus 8-128 karakter."
    if baru != ulang:
        return "Konfirmasi password tidak sama."
    return None


def _peran_dari_form(boleh: list[Role]) -> tuple[list[Role], str | None]:
    kode_boleh = {r.kode: r for r in boleh}
    dipilih = request.form.getlist("roles")
    if not dipilih:
        return [], "Pilih minimal satu peran."
    if any(k not in kode_boleh for k in dipilih):
        return [], "Peran yang dipilih tidak diizinkan."
    return [kode_boleh[k] for k in dict.fromkeys(dipilih)], None


@bp.route("/")
@permission_required("user.manage")
def daftar():
    users = db.session.scalars(
        select(User).options(selectinload(User.roles).selectinload(Role.permissions))
        .order_by(User.username)
    ).all()
    bisa = {u.id: _boleh_kelola(u) for u in users}
    return render_template("pengguna/daftar.html", users=users, bisa=bisa)


@bp.route("/baru", methods=["GET", "POST"])
@permission_required("user.manage")
def baru():
    boleh = _peran_boleh()
    if request.method == "POST":
        username = request.form.get("username", "").strip().lower()
        nama = request.form.get("nama_lengkap", "").strip()
        pw = request.form.get("password", "")
        ulang = request.form.get("password_ulang", "")
        peran, err_peran = _peran_dari_form(boleh)
        err = None
        if not POLA_USERNAME.match(username):
            err = "Username 3-30 karakter: huruf kecil, angka, titik, garis bawah, atau strip."
        elif not nama or len(nama) > 120:
            err = "Nama lengkap wajib diisi (maksimal 120 karakter)."
        elif db.session.scalar(select(User).where(User.username == username)):
            err = f"Username '{username}' sudah dipakai."
        else:
            err = _cek_password(pw, ulang) or err_peran
        if err:
            flash(err, "danger")
            terpilih = set(request.form.getlist("roles"))
            return render_template(
                "pengguna/form.html", u=None, peran=boleh, terpilih=terpilih,
                diri=False, form=request.form,
            ), 400
        u = User(username=username, nama_lengkap=nama)
        u.set_password(pw)
        u.roles = peran
        db.session.add(u)
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            flash(f"Username '{username}' sudah dipakai.", "danger")
            return redirect(url_for("pengguna.baru"))
        flash(f"Akun '{username}' dibuat.", "success")
        return redirect(url_for("pengguna.daftar"))
    return render_template(
        "pengguna/form.html", u=None, peran=boleh, terpilih=set(), diri=False, form={},
    )


@bp.route("/<int:user_id>/ubah", methods=["GET", "POST"])
@permission_required("user.manage")
def ubah(user_id):
    u = _ambil_target(user_id)
    diri = u.id == current_user.id
    boleh = _peran_boleh()
    if request.method == "POST":
        nama = request.form.get("nama_lengkap", "").strip()
        if not nama or len(nama) > 120:
            flash("Nama lengkap wajib diisi (maksimal 120 karakter).", "danger")
            return render_template(
                "pengguna/form.html", u=u, peran=boleh,
                terpilih={r.kode for r in u.roles}, diri=diri, form=request.form,
            ), 400
        if not diri:
            # Akun sendiri hanya boleh ganti nama: peran & status diubah admin lain.
            peran, err = _peran_dari_form(boleh)
            if err:
                flash(err, "danger")
                return render_template(
                    "pengguna/form.html", u=u, peran=boleh,
                    terpilih=set(request.form.getlist("roles")), diri=diri,
                    form=request.form,
                ), 400
            u.roles = peran
            u.aktif = request.form.get("aktif") == "1"
        u.nama_lengkap = nama
        db.session.commit()
        flash("Perubahan disimpan.", "success")
        return redirect(url_for("pengguna.daftar"))
    return render_template(
        "pengguna/form.html", u=u, peran=boleh,
        terpilih={r.kode for r in u.roles}, diri=diri, form={},
    )


@bp.route("/<int:user_id>/password", methods=["GET", "POST"])
@permission_required("user.manage")
def reset_password(user_id):
    u = _ambil_target(user_id)
    if u.id == current_user.id:
        return redirect(url_for("auth.ganti_password"))
    if request.method == "POST":
        err = _cek_password(
            request.form.get("password", ""), request.form.get("password_ulang", "")
        )
        if err:
            flash(err, "danger")
            return render_template("pengguna/password.html", u=u), 400
        u.set_password(request.form["password"])
        db.session.commit()
        flash(f"Password '{u.username}' diganti. Sampaikan password baru secara langsung.", "success")
        return redirect(url_for("pengguna.daftar"))
    return render_template("pengguna/password.html", u=u)