"""Lot 561 : bandeau « limite de dépense atteinte » — calcul du résumé du compte publicitaire (aucun accès réseau)."""
import meta_ads_outils as mao

TAUX = {"EUR": 655.957}


def _compte(plafond, depense):
    # Meta rend les montants en plus petite unité (centimes) sous forme de chaînes
    return {"id": "act_1", "name": "Compte", "currency": "EUR", "account_status": 1, "spend_cap": plafond, "amount_spent": depense}


def test_limite_atteinte():
    r = mao.resume_compte(_compte("10000", "10000"), TAUX)
    assert r["plafond_atteint"] is True and r["plafond_proche"] is False


def test_limite_depassee():
    assert mao.resume_compte(_compte("10000", "10500"), TAUX)["plafond_atteint"] is True


def test_limite_proche_a_90_pour_cent():
    r = mao.resume_compte(_compte("10000", "9100"), TAUX)
    assert r["plafond_atteint"] is False and r["plafond_proche"] is True


def test_limite_loin():
    r = mao.resume_compte(_compte("10000", "2000"), TAUX)
    assert not r["plafond_atteint"] and not r["plafond_proche"]


def test_sans_limite_jamais_d_alerte():
    # spend_cap à 0 = aucun plafond chez Meta
    for cap in ("0", None, ""):
        r = mao.resume_compte(_compte(cap, "99999"), TAUX)
        assert not r["plafond_atteint"] and not r["plafond_proche"]
