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

  // ── Passage fluide vers Yéki Web ───────────────────────────
  // 1) Dès que l'utilisateur vise un lien Yéki Web (survol, toucher,
  //    clavier), le navigateur commence à télécharger l'application en
  //    arrière-plan (même site yekigroupe.com : le cache est réutilisé).
  // 2) Au clic, un voile bleu nuit avec le logo, identique à l'écran de
  //    démarrage de l'application, recouvre la page : on passe du site à
  //    l'application sans flash blanc ni changement d'ambiance.
  var passage = document.getElementById('passage');
  var urlWeb = passage && passage.getAttribute('data-yeki-web');
  if (passage && urlWeb) {
    var base = urlWeb.replace(/\/+$/, '');
    var lienEstWeb = function (a) { return a.href && a.href.replace(/\/+$/, '') === base; };
    var liensWeb = Array.prototype.filter.call(document.querySelectorAll('a[href]'), lienEstWeb);

    var dejaPrecharge = false;
    var precharger = function () {
      if (dejaPrecharge) return;
      dejaPrecharge = true;
      var economie = navigator.connection && (navigator.connection.saveData || /2g/.test(navigator.connection.effectiveType || ''));
      if (economie) return; // forfait limité : on ne télécharge rien d'avance
      ['/flutter_bootstrap.js', '/main.dart.js'].forEach(function (chemin) {
        var l = document.createElement('link');
        l.rel = 'prefetch';
        l.href = base + chemin;
        document.head.appendChild(l);
      });
    };

    var reduit = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    liensWeb.forEach(function (a) {
      a.addEventListener('pointerenter', precharger, { passive: true });
      a.addEventListener('touchstart', precharger, { passive: true });
      a.addEventListener('focus', precharger);
      a.addEventListener('click', function (e) {
        // Nouvel onglet, clic molette ou touches de modification : comportement normal.
        if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
        if (a.target && a.target !== '_self') return;
        e.preventDefault();
        precharger();
        passage.classList.add('actif');
        setTimeout(function () { window.location.href = a.href; }, reduit ? 0 : 260);
      });
    });

    // Retour arrière depuis l'application (cache de navigation) : on retire le voile.
    window.addEventListener('pageshow', function () { passage.classList.remove('actif'); });
  }
})();
