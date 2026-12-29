"""Guide d'utilisation de Pollen-i : page publique /aide."""
import re
from pathlib import Path

from fastapi.testclient import TestClient

from pollen_i.depot import DepotMemoire
from pollen_i.serveur import creer_application


def test_le_guide_est_public_et_couvre_chaque_module():
    # La page s'ouvre sans compte et présente les modules attendus
    reponse = TestClient(creer_application(DepotMemoire())).get("/aide")
    assert reponse.status_code == 200 and "text/html" in reponse.headers["content-type"]
    page = reponse.text
    for module in ("demarrer", "horaires", "matieres", "planning", "cours", "lecteur", "expliquer", "evaluations", "progression", "tele",
                   "parents", "classes", "trajets", "journal", "echeances", "medicaments", "concentration", "abonnement", "compte", "questions"):
        assert 'id="%s"' % module in page, module


def test_chaque_lien_du_sommaire_mene_a_un_module_existant():
    # Un lien du sommaire sans module (ou l'inverse) laisserait un clic sans effet
    page = (Path(__file__).parent.parent / "aide.html").read_text(encoding="utf-8")
    sommaire = page[page.index('<nav id="sommaire"'):page.index("</nav>")]
    liens = re.findall(r'href="#([a-z]+)"', sommaire)
    modules = re.findall(r'<section class="module" id="([a-z]+)"', page)
    assert liens == modules and len(set(modules)) == len(modules)


def test_le_guide_ne_contient_ni_prix_ni_adresse_perimee():
    # Les prix se règlent dans SAWALI : le guide renvoie à l'écran « Abonnement » ; l'ancien serveur n'existe plus
    page = (Path(__file__).parent.parent / "aide.html").read_text(encoding="utf-8")
    assert "onrender.com" not in page and "FCFA" not in page and " F par " not in page
