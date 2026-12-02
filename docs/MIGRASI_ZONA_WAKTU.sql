-- OPSIONAL, jalankan SEKALI saja, setelah backup basis data.
--
-- Latar belakang: sebelum perbaikan ini, kolom yang diisi MySQL (NOW()) memakai jam server
-- (WITA, UTC+8), sedangkan kolom yang diisi kode Python memakai UTC. Mulai sekarang semua cap
-- waktu disimpan sebagai UTC (aplikasi memaksa time_zone sesi = +00:00) dan ditampilkan sebagai WITA.
-- Skrip ini menggeser baris LAMA dari WITA ke UTC agar tampilannya benar.
--
-- Jangan dijalankan bila:
--   * basis data masih kosong / hanya data uji yang boleh diabaikan, atau
--   * server MySQL Anda ternyata berjalan di UTC (cek: SELECT NOW(), UTC_TIMESTAMP(); kalau sama, lewati skrip ini).
--
-- Kolom yang sudah UTC dan TIDAK disentuh: aset.diajukan_at, aset.disahkan_at, cluster_run.created_at,
-- presensi_anak.diubah_at, tugas_guru_sm.status_at, api_token.*

START TRANSACTION;

UPDATE aset            SET created_at = created_at - INTERVAL 8 HOUR,
                           updated_at = updated_at - INTERVAL 8 HOUR;
UPDATE riwayat_kondisi SET created_at = created_at - INTERVAL 8 HOUR;
UPDATE jemaat          SET created_at = created_at - INTERVAL 8 HOUR;
UPDATE keluarga        SET created_at = created_at - INTERVAL 8 HOUR;
UPDATE pertemuan_sm    SET created_at = created_at - INTERVAL 8 HOUR;
UPDATE users           SET created_at = created_at - INTERVAL 8 HOUR;
UPDATE warta           SET created_at   = created_at   - INTERVAL 8 HOUR,
                           updated_at   = updated_at   - INTERVAL 8 HOUR,
                           published_at = published_at - INTERVAL 8 HOUR;   -- NULL tetap NULL

-- Periksa hasilnya, lalu COMMIT (atau ROLLBACK bila ada yang janggal).
COMMIT;
