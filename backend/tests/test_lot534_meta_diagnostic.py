"""Lot 534 — Refus de modification d'une campagne expliqué ; fonds épuisés ; accès en lecture seule ; lien des rôles."""
import os

import meta_ads_outils as m

DOSSIER = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _lire(chemin):
    with open(os.path.join(DOSSIER, chemin), encoding="utf-8") as f:
        return f.read()


def test_publication_boostee():
    assert m.est_publication_boostee({"name": "Publication : « Loois * U… »"})
    assert m.est_publication_boostee({"name": "Campagne", "boosted_object_id": "123_456"})
    assert not m.est_publication_boostee({"name": "Traffic Campaign"})


def test_lecture_seule():
    assert m.acces_lecture_seule({"user_tasks": ["ANALYZE"]})
    assert not m.acces_lecture_seule({"user_tasks": ["ANALYZE", "ADVERTISE"]})
    assert m.acces_lecture_seule({"name": "alphaSOFT-i Engineering (Read-Only)"})       # sans user_tasks : d'après le nom
    assert not m.acces_lecture_seule({"name": "Sawali Portfolio"})


def test_diagnostic_et_fonds():
    causes = m.diagnostic_modification({"name": "Publication : « vidéo »"}, {"user_tasks": ["ANALYZE"], "account_status": 3})
    assert len(causes) == 3 and "BOOSTÉE" in causes[0] and "LECTURE" in causes[1] and "incident" in causes[2]
    assert m.diagnostic_modification({"name": "Traffic Campaign"}, {"user_tasks": ["MANAGE"], "account_status": 1}) == []
    assert m.fonds_a_zero("Solde disponible (0,00 € (EUR))") and not m.fonds_a_zero("Solde disponible (12,50 € (EUR))")
    r = m.resume_compte({"currency": "EUR", "is_prepay_account": True, "account_status": 1, "user_tasks": ["ANALYZE"],
                         "business": {"id": "B1", "name": "Alphasofti"},
                         "funding_source_details": {"display_string": "Solde disponible (0,00 € (EUR))"}}, {"EUR": 655.957})
    assert r["fonds_epuises"] and r["lecture_seule"] and r["business_id"] == "B1"


def test_routes_et_interface():
    src = _lire("backend/routes/meta.py")
    assert "async def _expliquer_refus" in src and src.count("await _expliquer_refus(") == 2
    assert "user_tasks,business{id,name}" in src
    page = _lire("frontend/src/pages/portal/MetaIntegration.jsx")
    assert "latest/settings/ad_accounts?business_id=" in page and "billing_hub/payment_settings" in page
    assert 'data-testid="meta-ads-fonds"' in page and 'data-testid="meta-ads-lecture-seule"' in page and "Publication boostée" in page


def test_lot535_espace_insecable():
    assert m.est_publication_boostee({"name": "Publication : « Loois * Un environnement »"})
    assert m.est_publication_boostee({"name": "Publication : « vidéo »"})
    page = _lire("frontend/src/pages/portal/MetaIntegration.jsx")
    assert "const nomNormalise" in page and "nomNormalise(c.name).startsWith(p)" in page
