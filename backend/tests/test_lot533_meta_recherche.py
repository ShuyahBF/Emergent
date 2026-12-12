"""Lot 533 — Numéro des campagnes Ads, recherche par numéro ou nom, chargement de toutes les campagnes."""
import os

import routes.meta as meta

DOSSIER = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _lire(chemin):
    with open(os.path.join(DOSSIER, chemin), encoding="utf-8") as f:
        return f.read()


def test_campagnes_toutes_les_pages():
    assert meta.MAX_CAMPAGNES == 500
    src = _lire("backend/routes/meta.py")
    debut = src.index("async def ads_campagnes")
    route = src[debut:src.index("@api.get", debut)]
    assert '"after": suivant' in route and '"tronque"' in route and '"limit": 100' in route


def test_interface_numero_et_recherche():
    page = _lire("frontend/src/pages/portal/MetaIntegration.jsx")
    assert "function correspondRecherche" in page and "function NumeroObjet" in page
    assert 'data-testid="meta-ads-recherche"' in page and page.count("<NumeroObjet id=") == 3
    # les compteurs des onglets de filtre suivent la recherche
    assert "trouvees.filter((c) => familleCampagne(c) === cle)" in page
    assert 'normalize("NFD")' in page
