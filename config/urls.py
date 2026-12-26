"""
URL configuration for the YÉKI project (config/ package).

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/5.1/topics/http/urls/
"""

from django.conf import settings
from django.contrib import admin
from django.urls import path, include, re_path
from django.views.static import serve as serve_static
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView
from apps.core.views import conditions, confidentialite, landing, robots_txt, sitemap_xml, telecharger_android

urlpatterns = [
    path("", landing, name="landing"),
    path("robots.txt", robots_txt, name="robots-txt"),
    path("confidentialite/", confidentialite, name="confidentialite"),
    path("conditions/", conditions, name="conditions"),
    path("sitemap.xml", sitemap_xml, name="sitemap-xml"),
    path("telecharger/android/", telecharger_android, name="telecharger-android"),
    path("admin/", admin.site.urls),
    # ── Documentation API (P1.6) ────────────────────────────────────────────
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui"),
    path("api/", include("apps.core.urls")),
    path("api/", include("apps.accounts.urls")),
    path("api/", include("apps.formation.urls")),
    path("api/", include("apps.evaluation.urls")),
    path("api/", include("apps.forum.urls")),
    path("api/", include("apps.paiement.urls")),
    path("api/", include("apps.ia.urls")),
    path("api/", include("apps.notifications.urls")),
    path("api/", include("apps.repetiteurs.urls")),
    # Route explicite, non conditionnée par `DEBUG` : `static()` n'en génère aucune
    # dès que `DEBUG=False`, et ces requêtes doivent passer par `CorsMiddleware`
    # pour recevoir leurs en-têtes CORS.
    re_path(r"^media/(?P<path>.*)$", serve_static, {"document_root": settings.MEDIA_ROOT}),
]
