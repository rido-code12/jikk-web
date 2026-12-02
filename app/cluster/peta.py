"""Peta hasil clustering dengan Folium (Leaflet). Dirender di server, ditampilkan lewat iframe."""
import html

import folium

# Palet kategorikal ramah buta warna (Okabe-Ito + pelengkap); cluster ke-11 dst. tidak ada (k <= 10).
WARNA = ["#0072B2", "#E69F00", "#009E73", "#D55E00", "#CC79A7",
         "#56B4E9", "#F0E442", "#7A7A7A", "#8E44AD", "#1ABC9C"]


def warna(nomor):
    return WARNA[(nomor - 1) % len(WARNA)]


def buat_peta(titik, pusat, tampil_nama, tile_url="", tile_attr=""):
    """titik: [{lat,lng,nomor,nama,no_kk,lokasi,sektor,jarak}], pusat: [{nomor,lat,lng,kk,jemaat}].
    Nama keluarga hanya disertakan bila `tampil_nama` (butuh izin jemaat.view)."""
    lat = [t["lat"] for t in titik]; lng = [t["lng"] for t in titik]
    kustom = bool(tile_url and tile_attr)
    m = folium.Map(location=[sum(lat) / len(lat), sum(lng) / len(lng)], zoom_start=13,
                   control_scale=True, tiles=tile_url if kustom else "OpenStreetMap",
                   attr=tile_attr if kustom else None)
    m.fit_bounds([[min(lat), min(lng)], [max(lat), max(lng)]], padding=(30, 30), max_zoom=17)
    grup = {}
    for p in pusat:
        grup[p["nomor"]] = folium.FeatureGroup(name=f"Cluster {p['nomor']} ({p['kk']} KK)").add_to(m)
    for t in titik:
        baris = [f"<b>Cluster {t['nomor']}</b>"]
        if tampil_nama:
            baris.append(html.escape(t["nama"]))
            baris.append("KK " + html.escape(t["no_kk"]))
        baris.append("Lokasi: " + html.escape(t["lokasi"] or "—"))
        baris.append("Sektor: " + html.escape(t["sektor"] or "—"))
        baris.append(f"Jarak ke pusat: {t['jarak']:.2f} km")
        folium.CircleMarker(
            [t["lat"], t["lng"]], radius=7, color="#1d2433", weight=1, fill=True,
            fill_color=warna(t["nomor"]), fill_opacity=0.9,
            popup=folium.Popup("<br>".join(baris), max_width=260),
        ).add_to(grup[t["nomor"]])
    for p in pusat:
        folium.Marker(
            [p["lat"], p["lng"]],
            icon=folium.DivIcon(
                icon_size=(34, 34), icon_anchor=(17, 17),
                html=(f'<div style="width:34px;height:34px;border-radius:50%;background:#fff;'
                      f'border:4px solid {warna(p["nomor"])};color:#1d2433;font:700 14px/26px system-ui;'
                      f'text-align:center;box-shadow:0 1px 4px rgba(0,0,0,.5)">C{p["nomor"]}</div>'),
            ),
            tooltip=f"Pusat cluster {p['nomor']}: {p['kk']} KK, {p['jemaat']} jemaat",
        ).add_to(grup[p["nomor"]])
    folium.LayerControl(collapsed=True).add_to(m)
    return m.get_root().render()
