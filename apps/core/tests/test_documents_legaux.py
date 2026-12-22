"""Documents légaux du site, liés depuis l'application et le pied de page."""

import pytest
from django.urls import reverse


@pytest.mark.django_db
@pytest.mark.parametrize("nom,titre", [("confidentialite", "Politique de confidentialité"), ("conditions", "Conditions générales d")])
def test_document_legal_publie(client, nom, titre):
    reponse = client.get(reverse(nom))
    assert reponse.status_code == 200
    contenu = reponse.content.decode()
    assert titre in contenu
    assert "contact@yekigroupe.com" in contenu


@pytest.mark.django_db
def test_pied_de_page_et_plan_du_site_les_citent(client):
    accueil = client.get("/").content.decode()
    assert 'href="/conditions/"' in accueil and 'href="/confidentialite/"' in accueil
    plan = client.get("/sitemap.xml").content.decode()
    assert "/conditions/</loc>" in plan and "/confidentialite/</loc>" in plan
