"""Lot 641 — Pollen-i : formules Basique créées seules, parrainage à points, prolongation au prorata. MongoDB et PawaPay simulés."""
from test_lot227_formules_plateformes import CLE, U, appel, env, payer  # noqa: F401


def apres(c, corps):
    return appel(c, "formules-plateformes/catalogue", {"utilisateur": corps}, "polleni").json()


def test_formules_points_et_prorata(env):  # noqa: F811
    c = env
    c.portal.call(c.db.liluvine_emetteurs.insert_one, {"code": "polleni", "nom": "Pollen-i", "secret": CLE, "actif": True})
    cat = apres(c, U("parrain"))
    assert [(f["prix"], f["duree_jours"]) for f in cat["formules"]] == [(10000, 365), (5000, 183)]
    assert cat["points"] == {"requis": 10, "points": 30, "valeur": 100, "filleuls_en_cours": 0, "solde": 0, "gagnes": 0, "jours_gagnes": 0}
    assert len(apres(c, U("autre"))["formules"]) == 2                     # jamais créées deux fois
    annuelle = cat["formules"][0]

    def acheter(u, f):
        r = appel(c, "formules-plateformes/acheter", {"utilisateur": u, "formule_id": f["id"], "retour": "https://x.test/r"}, "polleni").json()
        p = c.portal.call(c.db.payments.find_one, {"deposit_id": r["deposit_id"]})
        for crochet in c.hooks:
            c.portal.call(crochet, p)

    # Dix filleuls paient AVANT que le parrain soit abonné : les points attendent
    for i in range(10):
        filleul = U(f"f{i}")
        assert appel(c, "formules-plateformes/parrainage", {"utilisateur": filleul, "code": cat["code_parrainage"]}, "polleni").status_code == 200
        acheter(filleul, annuelle)
    etat = apres(c, U("parrain"))["points"]
    assert etat["solde"] == 30 and etat["gagnes"] == 30 and etat["jours_gagnes"] == 0 and etat["filleuls_en_cours"] == 0

    # Premier achat du parrain : 365 jours payés + 3 000 F de points = 109 jours
    acheter(U("parrain"), annuelle)
    cat = apres(c, U("parrain"))
    assert cat["points"]["solde"] == 0 and cat["points"]["jours_gagnes"] == 109
    assert cat["abonnements"][0]["jours_restants"] == 365 + 109
    # Le filleul ne reçoit rien de plus que ce qu'il a payé
    assert apres(c, U("f0"))["abonnements"][0]["jours_restants"] == 365
