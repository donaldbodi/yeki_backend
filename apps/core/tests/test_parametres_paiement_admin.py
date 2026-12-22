"""
Numéros de paiement du Service Client, réglés par l'administrateur général
(GET/PATCH /api/admin-general/parametres-paiement/) et consommés par
l'écran de paiement manuel (GET /api/parametres/publics/).
"""

import pytest
from django.urls import reverse

from apps.core.models import ParametreSysteme

URL = "admin-general-parametres-paiement"


@pytest.mark.django_db
def test_reserve_a_l_administrateur_general(client_apprenant, api_client):
    assert client_apprenant.get(reverse(URL)).status_code == 403
    assert client_apprenant.patch(reverse(URL), {"numero_depot_orange": "690000000"}, format="json").status_code == 403
    assert api_client.get(reverse(URL)).status_code in (401, 403)


@pytest.mark.django_db
def test_admin_renseigne_les_numeros_et_le_nom(client_admin, api_client):
    reponse = client_admin.patch(
        reverse(URL),
        {"numero_depot_orange": "+237 690 11 22 33", "numero_depot_mtn": "677-44-55-66", "nom_affiche_depot": "  Jean   Dupont "},
        format="json",
    )
    assert reponse.status_code == 200
    assert reponse.data["numero_depot_orange"] == "690112233"
    assert reponse.data["numero_depot_mtn"] == "677445566"
    assert reponse.data["nom_affiche_depot"] == "Jean Dupont"

    publics = api_client.get(reverse("parametres-publics")).data
    assert publics["ussd_orange_money"] == "#150*1*1*690112233*{montant}*2*1#"
    assert publics["ussd_mtn_momo"] == "*126#"
    assert publics["numero_depot_mtn"] == "677445566"
    assert publics["nom_affiche_depot"] == "Jean Dupont"

    # Modification ultérieure : prise en compte immédiatement (cache vidé).
    client_admin.patch(reverse(URL), {"numero_depot_orange": "655000000"}, format="json")
    assert api_client.get(reverse("parametres-publics")).data["ussd_orange_money"] == (
        "#150*1*1*655000000*{montant}*2*1#"
    )
    assert ParametreSysteme.get("numero_depot_mtn") == "677445566"


@pytest.mark.django_db
@pytest.mark.parametrize("numero", ["12345", "590000000", "6900000001", "abc"])
def test_numero_invalide_refuse(client_admin, numero):
    reponse = client_admin.patch(reverse(URL), {"numero_depot_mtn": numero}, format="json")
    assert reponse.status_code == 400
    assert "numero_depot_mtn" in reponse.data


@pytest.mark.django_db
def test_sans_numero_orange_l_ancien_modele_reste_servi(api_client):
    ParametreSysteme.objects.update_or_create(cle="numero_depot_orange", defaults={"valeur": ""})
    ParametreSysteme.objects.update_or_create(cle="ussd_orange_money", defaults={"valeur": "#150*1#"})
    assert api_client.get(reverse("parametres-publics")).data["ussd_orange_money"] == "#150*1#"
