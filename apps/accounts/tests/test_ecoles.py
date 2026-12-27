"""Liste des écoles du Cameroun et recherche filtrée secondaire / supérieur."""

import pytest

from apps.accounts.models import Ecole, normaliser_recherche


@pytest.mark.django_db
def test_liste_chargee_avec_les_deux_categories():
    assert Ecole.objects.filter(categorie="secondaire").count() > 700
    assert Ecole.objects.filter(categorie="superieur").count() > 100
    for nom in ("Université de Yaoundé I", "University of Buea", "Université de Garoua"):
        assert Ecole.objects.filter(nom=nom, categorie="superieur", statut="public").exists()
    # Les écoles primaires et maternelles sont écartées.
    assert not Ecole.objects.filter(nom__iregex=r"^(é|e)cole (primaire|maternelle)").exists()


def test_normalisation():
    assert normaliser_recherche("Lycée d'Émana") == "lycee d emana"


@pytest.mark.django_db
def test_recherche_sans_accents_et_filtre_par_categorie(client_apprenant):
    Ecole.objects.create(nom="Lycée Bilingue d'Essos", categorie="secondaire", ville="Yaoundé")
    Ecole.objects.create(nom="Institut Essos Supérieur", categorie="superieur", ville="Yaoundé")
    reponse = client_apprenant.get("/api/ecoles/", {"q": "lycee essos", "categorie": "secondaire"})
    assert reponse.status_code == 200
    noms = [e["nom"] for e in reponse.data["resultats"]]
    assert "Lycée Bilingue d'Essos" in noms
    assert "Institut Essos Supérieur" not in noms
    assert reponse.data["categorie"] == "secondaire"
    sup = client_apprenant.get("/api/ecoles/", {"q": "essos", "categorie": "superieur"})
    assert [e["nom"] for e in sup.data["resultats"]] == ["Institut Essos Supérieur"]


@pytest.mark.django_db
def test_categorie_deduite_du_niveau(client_apprenant, user_apprenant):
    reponse = client_apprenant.get("/api/ecoles/", {"niveau": "Licence 1"})
    assert reponse.data["categorie"] == "superieur"
    assert all(e["categorie"] == "superieur" for e in reponse.data["resultats"])
    assert client_apprenant.get("/api/ecoles/", {"niveau": "Terminale C"}).data["categorie"] == "secondaire"
    profil = user_apprenant.profile
    profil.niveau = "Master 2"
    profil.save()
    assert client_apprenant.get("/api/ecoles/").data["categorie"] == "superieur"


@pytest.mark.django_db
def test_nom_commencant_par_le_texte_en_tete_et_limite(client_apprenant):
    Ecole.objects.create(nom="Collège Zzyva", categorie="secondaire", ville="Douala")
    Ecole.objects.create(nom="Lycée de Zzyva", categorie="secondaire", ville="Douala")
    reponse = client_apprenant.get("/api/ecoles/", {"q": "lycee de zzyva"})
    assert reponse.data["resultats"][0]["nom"] == "Lycée de Zzyva"
    assert len(client_apprenant.get("/api/ecoles/", {"categorie": "secondaire"}).data["resultats"]) == 30


@pytest.mark.django_db
def test_recherche_reservee_aux_connectes(api_client):
    assert api_client.get("/api/ecoles/").status_code in (401, 403)
