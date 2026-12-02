/* Peta pemilih titik rumah. Tambahan saja: tanpa JavaScript/peta, isian manual tetap bekerja. */
(function () {
  var kotak = document.getElementById("peta");
  var lat = document.querySelector('input[name="latitude"]');
  var lng = document.querySelector('input[name="longitude"]');
  if (!kotak || !lat || !lng || typeof L === "undefined") return;
  kotak.hidden = false;

  var PUSAT = [-0.5022, 117.1537]; // Samarinda
  function angka(el) { var v = parseFloat((el.value || "").replace(",", ".")); return isFinite(v) ? v : null; }
  var a = angka(lat), b = angka(lng);
  var ada = a !== null && b !== null;

  var peta = L.map(kotak).setView(ada ? [a, b] : PUSAT, ada ? 17 : 12);
  var ubin = kotak.dataset.tile, hak = kotak.dataset.attr;
  if (ubin && hak) {
    L.tileLayer(ubin, { maxZoom: 19, attribution: hak }).addTo(peta);
  } else {
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19,
      attribution: "&copy; <a href=\"https://www.openstreetmap.org/copyright\">OpenStreetMap</a>"
    }).addTo(peta);
  }
  var penanda = null;

  function taruh(y, x, geser) {
    if (penanda) { penanda.setLatLng([y, x]); } else { penanda = L.marker([y, x], { draggable: true }).addTo(peta); penanda.on("dragend", function () { var p = penanda.getLatLng(); isi(p.lat, p.lng); }); }
    if (geser) peta.setView([y, x], Math.max(peta.getZoom(), 16));
  }
  function isi(y, x) { lat.value = y.toFixed(6); lng.value = x.toFixed(6); }
  if (ada) taruh(a, b, false);

  peta.on("click", function (e) { isi(e.latlng.lat, e.latlng.lng); taruh(e.latlng.lat, e.latlng.lng, false); });
  function dariKolom() {
    var y = angka(lat), x = angka(lng);
    if (y !== null && x !== null && Math.abs(y) <= 90 && Math.abs(x) <= 180) taruh(y, x, true);
  }
  lat.addEventListener("change", dariKolom); lng.addEventListener("change", dariKolom);
  // tempel "lat, lng" dari Google Maps ke kolom latitude
  lat.addEventListener("input", function () {
    var m = /^\s*(-?\d+\.\d+)\s*[,;]\s*(-?\d+\.\d+)\s*$/.exec(lat.value);
    if (m) { lat.value = m[1]; lng.value = m[2]; dariKolom(); }
  });
})();
