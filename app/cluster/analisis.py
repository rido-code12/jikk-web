"""Perhitungan K-Means murni (tanpa Flask/database) supaya mudah diuji.

Titik lintang/bujur diproyeksikan ke kilometer (ekuirektangular di sekitar rata-rata)
sehingga jarak Euclid K-Means berarti jarak sebenarnya; memakai derajat mentah akan
membuat arah timur-barat tampak lebih panjang daripada kenyataan.
"""
import math
import warnings
from collections import Counter

import numpy as np
from sklearn.cluster import KMeans
from sklearn.exceptions import ConvergenceWarning
from sklearn.metrics import adjusted_rand_score, silhouette_score

K_MAKS = 10
N_INIT = 10
SEED = 42
MIN_TITIK = 3
KM_PER_DERAJAT_LAT = 110.574
KM_PER_DERAJAT_LNG_EKUATOR = 111.320


def ke_km(lat, lng):
    lat = np.asarray(lat, dtype=float)
    lng = np.asarray(lng, dtype=float)
    skala = KM_PER_DERAJAT_LNG_EKUATOR * math.cos(math.radians(float(lat.mean())))
    return np.column_stack(((lng - lng.mean()) * skala, (lat - lat.mean()) * KM_PER_DERAJAT_LAT))


def jumlah_titik_berbeda(X):
    return len(np.unique(np.round(X, 6), axis=0))


def k_maksimal(X):
    """Batas k yang masuk akal: tidak lebih dari K_MAKS dan tidak melebihi jumlah titik berbeda."""
    return min(K_MAKS, jumlah_titik_berbeda(X))


def _kmeans(X, k):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", ConvergenceWarning)
        return KMeans(n_clusters=k, n_init=N_INIT, random_state=SEED).fit(X)


def kelompokkan(X, k):
    """Kembalikan (label 1..k terurut dari cluster terbesar, wcss, silhouette|None, jarak ke pusat)."""
    X = np.asarray(X, dtype=float)
    if not 2 <= k <= k_maksimal(X) or len(X) < MIN_TITIK:
        raise ValueError("k di luar batas")
    km = _kmeans(X, k)
    ukuran = Counter(km.labels_.tolist())
    # urut: terbesar dulu; seri diputus oleh pusat paling barat agar hasil stabil
    urut = sorted(range(k), key=lambda c: (-ukuran[c], km.cluster_centers_[c][0], km.cluster_centers_[c][1]))
    nomor = {c: i + 1 for i, c in enumerate(urut)}
    label = np.array([nomor[c] for c in km.labels_.tolist()])
    jarak = np.linalg.norm(X - km.cluster_centers_[km.labels_], axis=1)
    sil = float(silhouette_score(X, km.labels_)) if len(X) - 1 >= k >= 2 else None
    return label, float(km.inertia_), sil, jarak


def analisis_elbow(X):
    """[{k, wcss, silhouette}] untuk k = 1..k_maksimal, ditambah saran k."""
    X = np.asarray(X, dtype=float)
    kmax = k_maksimal(X)
    baris = []
    for k in range(1, kmax + 1):
        km = _kmeans(X, k)
        sil = float(silhouette_score(X, km.labels_)) if 2 <= k <= len(X) - 1 else None
        baris.append({"k": k, "wcss": float(km.inertia_), "silhouette": sil})
    return baris, saran_silhouette(baris), saran_siku(baris)


def saran_silhouette(baris):
    ada = [b for b in baris if b["silhouette"] is not None]
    return max(ada, key=lambda b: (round(b["silhouette"], 9), -b["k"]))["k"] if ada else None


def saran_siku(baris):
    """Metode siku: titik kurva WCSS (dinormalkan) yang paling jauh dari garis lurus
    antara k pertama dan k terakhir. None bila kurva terlalu pendek atau datar."""
    if len(baris) < 3:
        return None
    ks = np.array([b["k"] for b in baris], dtype=float)
    w = np.array([b["wcss"] for b in baris], dtype=float)
    if w.max() - w.min() < 1e-12:
        return None
    x = (ks - ks.min()) / (ks.max() - ks.min())
    y = (w - w.min()) / (w.max() - w.min())
    # jarak ke garis (0,y0)-(1,yN); garis turun dari kiri-atas ke kanan-bawah
    jarak = np.abs((y[-1] - y[0]) * x - (x[-1] - x[0]) * (y - y[0])) / math.hypot(x[-1] - x[0], y[-1] - y[0])
    return int(ks[int(np.argmax(jarak))])


def banding(label, sektor):
    """Bandingkan cluster dengan sektor. `sektor` berisi id sektor atau None per titik.
    Kembalikan dict: tabel {cluster: Counter(sektor)}, ari, purity, n (titik bersektor)."""
    tabel = {}
    for c, s in zip(label, sektor):
        tabel.setdefault(int(c), Counter())
        if s is not None:
            tabel[int(c)][s] += 1
    ada = [(int(c), s) for c, s in zip(label, sektor) if s is not None]
    n = len(ada)
    ari = purity = None
    if n >= 2:
        a = [c for c, _ in ada]
        b = [s for _, s in ada]
        if len(set(a)) > 1 or len(set(b)) > 1:
            ari = float(adjusted_rand_score(b, a))
        else:
            ari = 1.0  # satu cluster dan satu sektor: identik
        purity = sum(max(cn.values()) for cn in tabel.values() if cn) / n
    return {"tabel": tabel, "ari": ari, "purity": purity, "n": n}
