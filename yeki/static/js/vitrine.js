// Site vitrine Yéki : menu mobile, barre collante, apparitions au défilement,
// détection de l'appareil (version recommandée) et message « Bientôt
// disponible » pour une version pas encore publiée. Tout le contenu reste
// lisible sans JS.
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
  var fermerMenu = function () { menu.hidden = true; burger.setAttribute('aria-expanded', 'false'); majNav(); };
  burger.addEventListener('click', function () {
    var ouvert = burger.getAttribute('aria-expanded') === 'true';
    menu.hidden = ouvert;
    burger.setAttribute('aria-expanded', String(!ouvert));
    if (!ouvert) nav.classList.add('colle');
  });
  menu.querySelectorAll('a[href^="#"]').forEach(function (a) { a.addEventListener('click', fermerMenu); });

  var elements = document.querySelectorAll('.revele');
  if ('IntersectionObserver' in window) {
    var obs = new IntersectionObserver(function (entrees) {
      entrees.forEach(function (e) {
        if (e.isIntersecting) { e.target.classList.add('visible'); obs.unobserve(e.target); }
      });
    }, { threshold: 0.12, rootMargin: '0px 0px -40px 0px' });
    elements.forEach(function (el) { obs.observe(el); });
  } else {
    elements.forEach(function (el) { el.classList.add('visible'); });
  }

  // ── Appareil de l'utilisateur ──────────────────────────────
  var ua = navigator.userAgent || '';
  var tactileMac = /Macintosh/.test(ua) && navigator.maxTouchPoints > 1; // iPadOS
  var appareil = /Android/i.test(ua) ? 'android'
    : (/iPhone|iPad|iPod/i.test(ua) || tactileMac) ? 'ios'
    : /Windows|Macintosh|Linux|CrOS/i.test(ua) ? 'desktop'
    : 'web';

  var carte = document.querySelector('.plateforme[data-plateforme="' + appareil + '"]');
  if (carte) carte.classList.add('recommandee');

  // Bouton principal du héros : télécharge directement la version de
  // l'appareil quand elle existe, sinon mène à la section Télécharger.
  var cta = document.getElementById('cta-principal');
  if (cta && carte) {
    var lien = carte.querySelector('a.plateforme__bouton');
    var libelle = cta.getAttribute('data-libelle-' + appareil);
    if (lien && libelle && appareil !== 'web') {
      cta.href = lien.href;
      cta.setAttribute('download', '');
      cta.querySelector('span').textContent = libelle;
    }
  }

  // ── « Bientôt disponible » ─────────────────────────────────
  var toast = document.getElementById('toast');
  var minuteur;
  var montrerToast = function () {
    toast.hidden = false;
    clearTimeout(minuteur);
    minuteur = setTimeout(function () { toast.hidden = true; }, 5000);
  };
  document.querySelectorAll('[data-bientot]').forEach(function (b) { b.addEventListener('click', montrerToast); });
  document.getElementById('toast-fermer').addEventListener('click', function () { toast.hidden = true; });
})();
