// Navbar atas + mega menu. Klik atau arahkan kursor ke kategori untuk membuka panelnya.
// Di layar sempit: tombol menu membuka laci, kategori menjadi akordeon. Tanpa JS, menu tetap bisa dipakai (hover/fokus, atau tampil penuh di HP).
(function () {
  var bar = document.querySelector('.topbar');
  if (!bar) return;
  var body = document.body;
  var tombol = document.getElementById('tombol-menu');
  var tirai = document.getElementById('tirai');
  var kats = [].slice.call(bar.querySelectorAll('.kategori')).filter(function (k) { return k.querySelector('.kat-tombol'); });
  var lebar = window.matchMedia('(min-width: 960px)');
  var kursor = window.matchMedia('(hover: hover) and (pointer: fine)');
  var timer = null;

  function tombolDari(k) { return k.querySelector('.kat-tombol'); }
  function sinkron() { body.classList.toggle('panel-buka', lebar.matches && kats.some(function (k) { return k.classList.contains('buka'); })); }
  function atur(k, buka, hover) {
    k.classList.toggle('buka', buka);
    tombolDari(k).setAttribute('aria-expanded', buka ? 'true' : 'false');
    k._hover = buka && !!hover;
    sinkron();
  }
  function tutupSemua(kecuali) { kats.forEach(function (k) { if (k !== kecuali) atur(k, false); }); }

  kats.forEach(function (k) {
    var t = tombolDari(k);
    t.addEventListener('click', function () {
      if (k.classList.contains('buka') && !k._hover) { atur(k, false); return; }
      tutupSemua(k); atur(k, true, false);
    });
    k.addEventListener('mouseenter', function () {
      if (!lebar.matches || !kursor.matches) return;
      clearTimeout(timer);
      timer = setTimeout(function () { if (!k.classList.contains('buka')) { tutupSemua(k); atur(k, true, true); } }, 90);
    });
    k.addEventListener('mouseleave', function () {
      if (!lebar.matches || !kursor.matches) return;
      clearTimeout(timer);
      timer = setTimeout(function () { if (k._hover) atur(k, false); }, 220);
    });
    k.addEventListener('focusout', function (e) {
      if (!lebar.matches) return;
      if (e.relatedTarget && k.contains(e.relatedTarget)) return;
      if (k.classList.contains('buka') && !k._hover) atur(k, false);
    });
  });
  // tautan biasa (Dashboard, Pengguna, ...) menutup panel yang terbuka lewat hover
  [].slice.call(bar.querySelectorAll('.kat-link')).forEach(function (a) {
    a.addEventListener('mouseenter', function () { if (lebar.matches && kursor.matches) { clearTimeout(timer); tutupSemua(null); } });
  });

  function laci(buka) {
    body.classList.toggle('menu-buka', buka);
    if (tombol) tombol.setAttribute('aria-expanded', buka ? 'true' : 'false');
    if (buka) { var a = document.querySelector('#sisi .kat-tombol, #sisi a'); if (a) a.focus(); }
    else if (tombol) tombol.focus();
  }
  if (tombol) tombol.addEventListener('click', function () { laci(!body.classList.contains('menu-buka')); });
  var tutup = document.getElementById('tutup-laci');
  if (tutup) tutup.addEventListener('click', function () { laci(false); });
  if (tirai) tirai.addEventListener('click', function () { if (body.classList.contains('menu-buka')) laci(false); tutupSemua(null); });

  document.addEventListener('keydown', function (e) {
    if (e.key !== 'Escape') return;
    var terbuka = kats.filter(function (k) { return k.classList.contains('buka'); });
    if (lebar.matches && terbuka.length) { tutupSemua(null); tombolDari(terbuka[0]).focus(); }
    else if (body.classList.contains('menu-buka')) laci(false);
  });
  document.addEventListener('click', function (e) {
    if (lebar.matches && !bar.contains(e.target)) tutupSemua(null);
  });

  function awal() {
    body.classList.remove('menu-buka');
    tutupSemua(null);
    if (!lebar.matches) {
      var aktif = bar.querySelector('.kategori.aktif');
      if (aktif && tombolDari(aktif)) atur(aktif, false), atur(aktif, true, false);
    }
    if (tombol) tombol.setAttribute('aria-expanded', 'false');
  }
  awal();
  if (lebar.addEventListener) lebar.addEventListener('change', awal);
})();
