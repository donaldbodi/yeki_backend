from django.urls import path

from apps.core.views import (
    landing,
    VisiteWebView,
    HistoriqueActiviteView,
    HistoriqueStatsView,
    LatestVersionView,
    CheckUpdateView,
    AppVersionCheckView,
    AdminVersionCreateView,
    AdminVersionListView,
    ParametresPubliquesView,
    AdminParametresPaiementView,
)

urlpatterns = [
    path("landing/", landing, name="landing"),
    path("frequentation/web/", VisiteWebView.as_view(), name="frequentation-web"),
    path("historique/", HistoriqueActiviteView.as_view(), name="historique"),
    path("historique/stats/", HistoriqueStatsView.as_view(), name="historique-stats"),
    path("latest-version/", LatestVersionView.as_view(), name="latest-version"),
    path("check-update/", CheckUpdateView.as_view(), name="check-update"),
    path("app/version/", AppVersionCheckView.as_view(), name="app-version-check"),
    path("admin/versions/", AdminVersionCreateView.as_view(), name="admin-version-create"),
    path("admin/versions/list/", AdminVersionListView.as_view(), name="admin-version-list"),
    path("parametres/publics/", ParametresPubliquesView.as_view(), name="parametres-publics"),
    path(
        "admin-general/parametres-paiement/",
        AdminParametresPaiementView.as_view(),
        name="admin-general-parametres-paiement",
    ),
]
