# Kontrak API v1 — Sekolah Minggu (untuk aplikasi Android)

Basis alamat: `https://<domain-gereja>/api/v1` (saat uji lokal: `http://<IP-laptop>:5000/api/v1`).
Format: JSON UTF-8. Semua waktu **UTC**, format `2026-10-19T08:30:00Z` (offset seperti `+08:00` juga diterima saat mengirim).
Tanggal pertemuan memakai **tanggal gereja** (WITA, UTC+8), format `YYYY-MM-DD`.
Semua respons membawa `Cache-Control: no-store`.

## Format galat
```json
{"galat": {"kode": "token_tidak_valid", "pesan": "Token tidak valid. Silakan masuk lagi."}}
```
| HTTP | kode | Arti / tindakan aplikasi |
|---|---|---|
| 400 | `permintaan_salah` | Badan/parameter salah. Perbaiki kode, jangan ulangi. |
| 401 | `kredensial_salah` | Username/password salah. |
| 401 | `tidak_terautentikasi` / `token_tidak_valid` / `token_kedaluwarsa` | Hapus token, minta pengguna masuk lagi. **Data lokal yang belum terkirim jangan dibuang.** |
| 403 | `dilarang` | Akun tidak punya izin. |
| 404 / 405 | `tidak_ditemukan` / `metode_tidak_diizinkan` | Alamat/metode salah. |
| 413 | `terlalu_besar` | Maks 1000 item per unggahan; pecah. |
| 429 | `terlalu_banyak_percobaan` | 5 login gagal / 15 menit per IP+username. Tunggu. |
| 409 | `bentrok` | Jarang terjadi; kirim ulang. |

## Autentikasi
Setelah `POST /masuk`, kirim `Authorization: Bearer <token>` di setiap permintaan. Token berlaku 60 hari, mati otomatis bila password diganti, akun dinonaktifkan, atau `POST /keluar`. Simpan token di penyimpanan terenkripsi Android (EncryptedSharedPreferences / Keystore), bukan teks biasa.

## Endpoint

### GET /ping  (tanpa token)
`{"ok":true,"versi_api":1,"waktu_server":"...Z","tanggal_gereja":"2026-10-19"}`
Dipakai mengecek koneksi dan **selisih jam** perangkat vs server.

### POST /masuk
Masuk: `{"username":"gsm1","password":"...","perangkat":"Tab Sekolah Minggu 1"}`
Keluar: `{"token":"...","berlaku_sampai":"...Z","pengguna":{"id":5,"username":"gsm1","nama":"...","izin":["sm.presensi","sm.view"]}}`

### POST /keluar  (token)
Mencabut token ini. `{"ok":true}`

### GET /sm/unduh?dari=YYYY-MM-DD&sampai=YYYY-MM-DD  (izin `sm.view`)
Tanpa parameter: 60 hari ke belakang s.d. 30 hari ke depan. Maks rentang 366 hari.
```json
{
 "waktu_server":"...Z","tanggal_gereja":"2026-10-19","dari":"...","sampai":"...",
 "status_anak":["alpa","hadir","izin","sakit"], "status_guru":["absen","hadir","izin"],
 "anak":[{"id":1,"nama":"Anak A"}],
 "pertemuan":[{
   "id":10,"tanggal":"2026-10-18","kelas_id":2,"kelas":"Kecil","materi":"...","bisa_diisi":true,
   "anak_ids":[1,2],
   "guru":[{"user_id":5,"nama":"...","status":null,"status_at":null}],
   "presensi":[{"jemaat_id":1,"status":"hadir","waktu":"...Z"}]
 }]
}
```
- `anak_ids` = daftar anak yang tampil di pertemuan itu (sekelas menurut usia + yang sudah punya catatan). `anak` = nama semua peserta, dipakai juga bila guru menambah anak dari kelas lain.
- `bisa_diisi=false` untuk tanggal yang belum tiba (presensi ditolak server).
- Hanya id dan nama anak yang dikirim (tanpa data pribadi lain).

### POST /sm/unggah  (izin `sm.presensi`)
```json
{
 "presensi_anak":[{"ref":"uuid-lokal","pertemuan_id":10,"jemaat_id":1,"status":"hadir","waktu":"2026-10-18T02:15:00Z"}],
 "presensi_guru":[{"ref":"uuid-lokal","pertemuan_id":10,"user_id":5,"status":"hadir","waktu":"2026-10-18T02:10:00Z"}]
}
```
- `waktu` **wajib** = kapan guru menekan status di perangkat (UTC). `status: null` = hapus/kosongkan.
- `ref` opsional, dikembalikan apa adanya untuk mencocokkan hasil.
- Respons selalu 200 dengan hasil **per item** (urutan sama dengan permintaan):
```json
{"waktu_server":"...Z",
 "presensi_anak":[{"indeks":0,"ref":"uuid-lokal","status":"disimpan"}],
 "presensi_guru":[{"indeks":0,"status":"ditolak","kode":"guru_tidak_bertugas","pesan":"..."}]}
```
| status | Arti | Tindakan aplikasi |
|---|---|---|
| `disimpan` | Diterapkan | tandai item terkirim |
| `sama` | Server sudah identik (kiriman ulang) | tandai terkirim |
| `diabaikan` (`lebih_baru_di_server`) | Server punya data lebih baru | tandai terkirim; **unduh ulang** untuk melihat nilai server |
| `ditolak` | Tidak sah | jangan kirim ulang; tampilkan pesan. Kode: `item_tidak_valid`, `waktu_tidak_valid`, `pertemuan_tidak_ada`, `belum_waktunya`, `anak_tidak_valid`, `guru_tidak_bertugas` |

### Aturan sinkronisasi
1. **Idempoten**: mengirim item yang sama berulang kali aman (hasil `sama`). Jika koneksi putus di tengah, kirim ulang seluruh antrean.
2. **Yang terbaru menang** (per anak per pertemuan, per guru per pertemuan): item dengan `waktu` lebih lama dari data server diabaikan. Waktu yang melebihi jam server dipotong ke jam server — pastikan jam perangkat benar (gunakan `waktu_server` dari `/ping` untuk mendeteksi selisih).
3. Anak boleh diisi bila peserta SM aktif pada tanggal pertemuan, atau sudah punya catatan di pertemuan itu.
4. Alur yang disarankan: *masuk → unduh → bekerja offline (antrean lokal dengan `waktu`) → unggah → unduh ulang*.
5. Kelemahan yang diketahui: penghapusan (`status:null`) tidak meninggalkan jejak di server; unggahan lama yang terlambat dapat membuat ulang baris yang sudah dihapus pihak lain.
