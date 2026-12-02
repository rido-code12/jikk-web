import os
from urllib.parse import quote_plus

from dotenv import load_dotenv

load_dotenv()


def database_uri():
    user = quote_plus(os.environ.get("DB_USER", "root"))
    password = quote_plus(os.environ.get("DB_PASSWORD", ""))
    host = os.environ.get("DB_HOST", "127.0.0.1")
    port = os.environ.get("DB_PORT", "3306")
    name = os.environ.get("DB_NAME", "gereja_jikk")
    auth = f"{user}:{password}" if password else user
    return f"mysql+pymysql://{auth}@{host}:{port}/{name}?charset=utf8mb4"


class Config:
    SECRET_KEY = os.environ["SECRET_KEY"]
    SQLALCHEMY_DATABASE_URI = database_uri()
    # Alamat publik situs, dipakai untuk kode QR warta (contoh: https://warta.gerejajikk.org).
    # Batas ukuran satu permintaan (unggah foto beranda, impor CSV koordinat).
    MAX_CONTENT_LENGTH = 16 * 1024 * 1024
    PUBLIC_BASE_URL = os.environ.get("PUBLIC_BASE_URL", "").strip().rstrip("/")
    # Peta dasar. Kosong = OpenStreetMap. Bila OSM memblokir (kebijakan penggunaan tile), isi
    # PETA_TILE_URL (contoh: https://{s}.basemaps.cartocdn.com/light_all/{z}/{x}/{y}.png) dan PETA_TILE_ATTR.
    PETA_TILE_URL = os.environ.get("PETA_TILE_URL", "").strip()
    PETA_TILE_ATTR = os.environ.get("PETA_TILE_ATTR", "").strip()
