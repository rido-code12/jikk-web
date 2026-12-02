/* Animasi masuk kartu acara saat digulir ke layar. Tanpa JS atau dengan "kurangi gerakan",
   semua kartu langsung tampil. */
(function () {
  var kartu = document.querySelectorAll('.acara');
  if (!kartu.length) return;
  var tampilkan = function (el) { el.classList.add('terlihat'); };
  var kurangiGerak = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  if (!('IntersectionObserver' in window) || kurangiGerak) {
    Array.prototype.forEach.call(kartu, tampilkan);
    return;
  }
  var pengamat = new IntersectionObserver(function (daftar) {
    daftar.forEach(function (d) {
      if (d.isIntersecting) { tampilkan(d.target); pengamat.unobserve(d.target); }
    });
  }, { threshold: 0.15, rootMargin: '0px 0px -8% 0px' });
  Array.prototype.forEach.call(kartu, function (el) { pengamat.observe(el); });
})();
