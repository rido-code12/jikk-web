import click
from sqlalchemy import func, select

from app.extensions import db
from app.models import (
    KategoriAset, KategoriJemaat, KelasSM, Lokasi, Permission, Role, Sektor, User,
)
from app.models.jemaat import WILAYAH_AWAL
from app.models.aset import KATEGORI_ASET_AWAL
from app.models.sm import KELAS_AWAL, KELAS_LAMA
from app.rbac_catalog import PERMISSIONS, ROLES

KATEGORI_JEMAAT = [
    ("SMGT", "Sekolah Minggu (SMGT)"),
    ("PPGT", "Pemuda (PPGT)"),
    ("PWGT", "Wanita (PWGT)"),
    ("PKBGT", "Kaum Bapa (PKBGT)"),
]


def _migrasi_sekretariat():
    """Peran lama 'sekretariat' diganti 'sekretaris'; pengguna lama ikut pindah."""
    lama = db.session.scalar(select(Role).where(Role.kode == "sekretariat"))
    if lama is None:
        return
    baru = db.session.scalar(select(Role).where(Role.kode == "sekretaris"))
    if baru is None:
        lama.kode = "sekretaris"
        lama.nama = "Sekretaris"
        db.session.flush()
        return
    for u in db.session.scalars(select(User).where(User.roles.any(Role.id == lama.id))):
        u.roles = [r for r in u.roles if r.id != lama.id]
        if baru not in u.roles:
            u.roles.append(baru)
    db.session.flush()
    db.session.delete(lama)
    db.session.flush()


def register_cli(app):
    @app.cli.command("init-db")
    def init_db():
        """Buat tabel yang belum ada."""
        db.create_all()
        click.echo("Tabel dibuat.")

    @app.cli.command("seed")
    def seed():
        """Isi data awal (aman dijalankan berulang)."""
        izin = {}
        for kode, deskripsi in PERMISSIONS.items():
            p = db.session.scalar(select(Permission).where(Permission.kode == kode))
            if p is None:
                p = Permission(kode=kode, deskripsi=deskripsi)
                db.session.add(p)
            izin[kode] = p

        _migrasi_sekretariat()

        peran = {}
        for kode, (nama, daftar) in ROLES.items():
            r = db.session.scalar(select(Role).where(Role.kode == kode))
            if r is None:
                r = Role(kode=kode, nama=nama)
                db.session.add(r)
            r.permissions = [izin[k] for k in daftar]
            peran[kode] = r

        for kode, nama in KATEGORI_JEMAAT:
            ada = db.session.scalar(
                select(KategoriJemaat).where(KategoriJemaat.kode == kode)
            )
            if ada is None:
                db.session.add(KategoriJemaat(kode=kode, nama=nama))

        for nama in KATEGORI_ASET_AWAL:
            if db.session.scalar(select(KategoriAset).where(KategoriAset.nama == nama)) is None:
                db.session.add(KategoriAset(nama=nama))

        if db.session.scalar(select(func.count(KelasSM.id))) == 0:  # hanya saat belum ada kelas
            for nama, lo, hi in KELAS_AWAL:
                db.session.add(KelasSM(nama=nama, usia_min=lo, usia_max=hi))

        # Sektor awal hanya dibuat bila belum ada sektor sama sekali (jangan menggandakan
        # sektor yang sudah dibuat manual). Lokasi ditambahkan ke sektor bernama sama.
        if db.session.scalar(select(func.count(Sektor.id))) == 0:
            for nama, _lokasi in WILAYAH_AWAL:
                db.session.add(Sektor(nama=nama))
            db.session.flush()
        for nama, daftar in WILAYAH_AWAL:
            sektor = db.session.scalar(select(Sektor).where(Sektor.nama == nama))
            if sektor is None:
                click.echo(f"Sektor '{nama}' tidak ada; lokasinya dilewati. Buat/ubah nama sektor lalu tambah lokasi lewat menu Sektor.")
                continue
            for lok in daftar:
                if db.session.scalar(select(Lokasi).where(Lokasi.nama == lok)) is None:
                    db.session.add(Lokasi(nama=lok, sektor_id=sektor.id))

        admin = db.session.scalar(select(User).where(User.username == "admin"))
        if admin is None:
            password = click.prompt(
                "Buat password untuk akun admin",
                hide_input=True,
                confirmation_prompt=True,
            )
            if len(password) < 8:
                raise click.ClickException("Password minimal 8 karakter.")
            admin = User(username="admin", nama_lengkap="Administrator")
            admin.set_password(password)
            admin.roles = [peran["admin"]]
            db.session.add(admin)

        db.session.commit()
        click.echo("Seed selesai.")

    @app.cli.command("ganti-kelas-sm")
    def ganti_kelas_sm():
        """Ubah kelas Sekolah Minggu lama (Balita, Kecil, Tengah, Besar) menjadi Indria, Kecil, Besar, Remaja.

        Kelas diubah di tempat (nama dan rentang usia), jadi pertemuan dan presensi yang sudah ada
        tidak hilang: pertemuan Balita jadi Indria, Tengah jadi Besar, Besar jadi Remaja."""
        ada = {k.nama: k for k in db.session.scalars(select(KelasSM))}
        baru = [n for n, _lo, _hi in KELAS_AWAL]
        lama = [n for n, _lo, _hi in KELAS_LAMA]
        if set(ada) == set(baru):
            click.echo("Kelas sudah sesuai (Indria, Kecil, Besar, Remaja). Tidak ada yang diubah.")
            return
        if set(ada) != set(lama):
            raise click.ClickException(
                "Kelas yang ada (" + ", ".join(sorted(ada)) + ") bukan susunan lama. "
                "Ubah lewat menu Sekolah Minggu > Kelas agar tidak merusak pengaturanmu."
            )
        rentang = {n: (lo, hi) for n, lo, hi in KELAS_AWAL}
        # Urutan penting: nama harus unik, jadi 'Besar' lama dipindah dulu sebelum 'Tengah' memakai namanya.
        for nama_lama, nama_baru in (("Besar", "Remaja"), ("Tengah", "Besar"), ("Balita", "Indria"), ("Kecil", "Kecil")):
            k = ada[nama_lama]
            k.nama = nama_baru
            k.usia_min, k.usia_max = rentang[nama_baru]
            db.session.flush()
        db.session.commit()
        for nama, lo, hi in KELAS_AWAL:
            click.echo(f"  {nama}: {lo}\u2013{hi} tahun")
        click.echo("Kelas Sekolah Minggu diperbarui. Pertemuan dan presensi lama tetap ada di kelas barunya.")

    @app.cli.command("create-user")
    @click.option("--username", prompt=True)
    @click.option("--nama", prompt="Nama lengkap")
    @click.option("--role", prompt="Peran", type=click.Choice(list(ROLES)))
    @click.password_option()
    def create_user(username, nama, role, password):
        """Tambah akun pengguna."""
        if db.session.scalar(select(User).where(User.username == username)):
            raise click.ClickException(f"Username '{username}' sudah dipakai.")
        if len(password) < 8:
            raise click.ClickException("Password minimal 8 karakter.")
        user = User(username=username, nama_lengkap=nama)
        user.set_password(password)
        user.roles = [db.session.scalar(select(Role).where(Role.kode == role))]
        db.session.add(user)
        db.session.commit()
        click.echo(f"Akun '{username}' ({role}) dibuat.")
