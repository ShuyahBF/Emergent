# Lot 750 — questions « #Aizenta » : analyse, requêtes sans injection, réponses avec pages de pointage (aucun réseau).
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import inventaire_questions as Q  # noqa: E402
import inventaire_wa as I  # noqa: E402,F401


def test_analyse_et_sql():
    q = Q.analyser("#Aizenta Inv622 stock Efferal")
    assert q == {"numero": "622", "sujet": "stock", "terme": "EFFERAL"}
    assert Q.analyser("#aizenta inv622 péremption château")["terme"] == "CHATEAU"
    mechant = Q.analyser("#Aizenta inv622 saisie a' OR '1'='1 %")
    assert "'" not in mechant["terme"] and "%" not in mechant["terme"]
    assert Q.analyser("#Aizenta inv622 supprimer x") is None and Q.analyser("stock efferal") is None
    assert Q.sql("stock", "EFFERAL", "INV622").startswith("SELECT [Libellé], Mesure, [Stock Ouaga], [Stock Bobo] FROM [Produit]")
    assert "Numero = 'INV622'" in Q.sql("saisie", "AMOXIC", "INV622")


def test_reponses():
    feuilles = [{"pied": "12/117", "tous": [5], "sans_numero": False, "expediteur": "Awa"},
                {"pied": "3/12", "tous": [5], "sans_numero": True, "expediteur": "Issa"}]
    r = Q.reponse({"sujet": "saisie", "terme": "AMOXIC"}, "INV622", [["5", "AMOXIC 500", "B/1", "4", "2", ""]], feuilles)
    assert "Magasin 4, salle 2" in r and "12/117 (Awa)" in r and "magasin 3/12 (Issa)" in r
    r = Q.reponse({"sujet": "peremption", "terme": "CH"}, "INV622", [["CHATEAU", "B/1", "7", "1", "20280601", ""]], [])
    assert "salle 7, magasin 1" in r and "01/06/2028" in r
    assert "Aucun produit" in Q.reponse({"sujet": "stock", "terme": "ZZ"}, "INV622", [], [])
