PERMISSIONS = {
    "user.manage": "Kelola akun pengguna",
    "jemaat.view": "Lihat data jemaat",
    "jemaat.sensitive": "Lihat data sensitif jemaat (NIK)",
    "jemaat.manage": "Ubah data jemaat dan keluarga",
    "statistik.view": "Lihat statistik jemaat",
    "aset.view": "Lihat data aset",
    "aset.manage": "Input dan ubah data aset",
    "aset.approve": "Sahkan atau tolak data aset",
    "sm.view": "Lihat data Sekolah Minggu",
    "sm.manage": "Kelola anak, kelas, jadwal Sekolah Minggu",
    "sm.presensi": "Catat presensi Sekolah Minggu",
    "warta.manage": "Buat dan ubah draf warta",
    "warta.publish": "Publikasikan warta",
    "cluster.view": "Lihat hasil clustering wilayah",
    "cluster.run": "Jalankan analisis clustering",
    "jadwal.view": "Lihat jadwal ibadah",
    "jadwal.manage": "Kelola jadwal ibadah dan penugasan majelis",
    "jadwal.majelis": "Lihat jadwal dan penugasan majelis pelayanan",
}

# kode peran: (nama, daftar permission)
ROLES = {
    "admin": ("Administrator", list(PERMISSIONS)),
    "sekretaris": (
        "Sekretaris",
        ["jemaat.view", "jemaat.sensitive", "jemaat.manage", "statistik.view",
         "aset.view", "aset.approve", "sm.view", "sm.manage", "warta.manage", "warta.publish",
         "cluster.view", "cluster.run", "jadwal.view", "jadwal.manage", "jadwal.majelis"],
    ),
    "majelis": ("Majelis", ["statistik.view", "aset.view", "cluster.view", "jadwal.view", "jadwal.majelis"]),
    "bendahara": ("Bendahara", ["aset.view", "aset.manage", "statistik.view", "jadwal.view"]),
    "gsm": ("Guru Sekolah Minggu", ["sm.view", "sm.presensi", "jadwal.view"]),
}
