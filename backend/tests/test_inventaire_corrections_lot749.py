# Lot 749 — pages d'écarts : propositions manuscrites, validation, zéro écrit, correction faite dans Aizenta protégée (aucun réseau).
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import inventaire_aizenta as A  # noqa: E402
import inventaire_corrections as C  # noqa: E402

DOC = {"REQ_DétailInventaire": [
    {"Chrono": n, "Code_Produit": f"P{n}", "Libellé": nom, "Mesure": "B/1", "IMagasin": 5, "ISalle": 2, "Peremption1": " ", "StockAvant_SV": 1, "StockAvant_MG": 0, "Diff": 0}
    for n, nom in ((1, "ALPHA 500"), (2, "BETA SIROP"), (3, "GAMMA GEL"))]}


def test_proposer_puis_appliquer_et_planifier():
    lues = [{"n_ordre": 1, "libelle": "ALPHA 500", "inv_mag": 0, "manuscrit": "0"},
            {"n_ordre": 2, "libelle": "BETA SIROP", "inv_mag": 9, "peremption": "06/2028"},
            {"n_ordre": None, "libelle": "INCONNU", "manuscrit": "??"}]
    doc = json.loads(json.dumps(DOC))
    p = C.proposer(lues, doc)
    assert [x["chrono"] for x in p] == [1, 2, None] and p[0]["inv_mag"] == 0 and not p[0]["incertain"] and p[2]["incertain"]

    corrigees = C.appliquer(doc, p[:2])
    lignes = doc["REQ_DétailInventaire"]
    assert lignes[0]["IMagasin"] == 0 and lignes[0]["ISalle"] == 2 and lignes[1]["Peremption1"] == "20280601"

    # Ligne 1 : encore la valeur envoyée → le zéro est écrit. Ligne 2 : changée directement dans Aizenta → protégée.
    aizenta = [["1", "P1", "5", "2", "", ""], ["2", "P2", "7", "2", "", ""]]
    plan = A.planifier(lignes[:2], aizenta, {"1": {"IMagasin": 5.0}, "2": {"IMagasin": 5.0}}, False, corrigees)
    assert [(l["chrono"], l["valeurs"]) for l in plan["a_ecrire"]] == [(1, {"IMagasin": 0.0})]
    assert [l["chrono"] for l in plan["deja_saisies"]] == [2]
