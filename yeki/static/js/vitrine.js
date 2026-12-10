// Site vitrine Yéki : menu mobile, barre collante, apparitions au défilement
// et légère inclinaison du téléphone. Tout le contenu reste lisible sans JS.
(function () {
  document.documentElement.classList.add('js');

  var annee = document.getElementById('annee');
  if (annee) annee.textContent = new Date().getFullYear();

  var nav = document.getElementById('nav');
  var majNav = function () { nav.classList.toggle('colle', window.scrollY > 24); };
  majNav();
  window.addEventListener('scroll', majNav, { passive: true });

  var burger = document.getElementById('burger');
  var menu = document.getElementById('menu-mobile');
  var fermerMenu = function () { menu.hidden = true; burger.setAttribute('aria-expanded', 'false'); nav.classList.toggle('colle', window.scrollY > 24); };
  burger.addEventListener('click', function () {
    var ouvert = burger.getAttribute('aria-expanded') === 'true';
    menu.hidden = ouvert;
    burger.setAttribute('aria-expanded', String(!ouvert));
    if (!ouvert) nav.classList.add('colle');
  });
  menu.querySelectorAll('a').forEach(function (a) { a.addEventListener('click', fermerMenu); });

  var elements = document.querySelectorAll('.revele');
  if ('IntersectionObserver' in window) {
    var obs = new IntersectionObserver(function (entrees) {
      entrees.forEach(function (e) {
        if (e.isIntersecting) { e.target.classList.add('visible'); obs.unobserve(e.target); }
      });
    }, { threshold: 0.12, rootMargin: '0px 0px -40px 0px' });
    elements.forEach(function (el, i) { el.style.transitionDelay = (i % 3) * 90 + 'ms'; obs.observe(el); });
  } else {
    elements.forEach(function (el) { el.classList.add('visible'); });
  }

  var calme = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  var tel = document.querySelector('[data-incline]');
  var zone = document.querySelector('.heros');
  if (tel && zone && !calme && window.matchMedia('(pointer: fine)').matches) {
    zone.addEventListener('mousemove', function (ev) {
      var r = zone.getBoundingClientRect();
      var x = (ev.clientX - r.left) / r.width - 0.5;
      var y = (ev.clientY - r.top) / r.height - 0.5;
      tel.style.transform = 'rotateY(' + (-14 + x * 16) + 'deg) rotateX(' + (6 - y * 10) + 'deg)';
    });
    zone.addEventListener('mouseleave', function () { tel.style.transform = ''; });
  }
})();
