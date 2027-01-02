# Lot 743 — envoi du pointage dans Aizenta : comparaison, écriture ligne par ligne, saisies de la pharmacie protégées (aucun réseau).
import asyncio
import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi import APIRouter, FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from mongomock_motor import AsyncMongoMockClient  # noqa: E402

import inventaire_aizenta as A  # noqa: E402
from routes.inventaire_aizenta import setup_inventaire_aizenta_routes  # noqa: E402

LIGNES = [{"Chrono": n, "Code_Produit": f"P{n}", "Libellé": f"PRODUIT {n}", "IMagasin": mg, "ISalle": sv, "Peremption1": " "}
          for n, mg, sv in ((1, 10, 4), (2, 0, 3), (3, 0, 0), (4, 7, 0))]


def test_plan_protege_la_pharmacie_et_sql():
    aizenta = [["1", "P1", "0", "0", "", ""], ["2", "P2", "0", "3", "", ""], ["4", "P4", "2", "0", "", "Awa"]]
    plan = A.planifier(LIGNES, aizenta, {})
    assert [l["chrono"] for l in plan["a_ecrire"]] == [1]
    assert plan["identiques"] == 1 and plan["absentes"] == [3] and [l["chrono"] for l in plan["deja_saisies"]] == [4]
    sql = A.sql_ecrire("662", {"chrono": 1, "code": "P'1", "valeurs": {"IMagasin": 10.0, "ISalle": 4.0}})
    assert sql == "UPDATE [DInventaire] SET IMagasin = 10, ISalle = 4 WHERE Numero = '662' AND Chrono = 1 AND [Code Produit] = 'P''1'"
    assert A.choisir_numero([["INV662", "1"], ["INV640", "1"]], 1, "WDD - INV662 fin 2026") == ["INV662"]


def test_circuit_comparer_puis_envoyer():
    base = {f"P{n}": [str(n), f"P{n}", "0", "0", "", ""] for n in (1, 2, 3, 4)}
    requetes = {}
    cloture = ["False"]                  # Inventory.Clôturé, tel que le service Loois le rend

    async def creer(corps, ip, auteur="", sans_quota=False):
        assert corps["application"] == "aizenta" and sans_quota
        sql, rid = corps["sql"], str(len(requetes))
        vue = {"id": rid, "etat": "terminee", "lignes": [], "lignes_affectees": 0, "tronque": False}
        if sql.startswith("UPDATE"):
            ligne = base[re.search(r"\[Code Produit\] = '(\w+)'", sql).group(1)]
            for champ, position in (("IMagasin", 2), ("ISalle", 3)):
                trouve = re.search(rf"{champ} = (\d+)", sql.split("WHERE")[0])
                if trouve:
                    ligne[position] = trouve.group(1)
            vue["lignes_affectees"] = 1
        elif sql.startswith("SELECT Numero"):
            vue["lignes"] = [["662", "1"]]
        elif sql.startswith("SELECT [Clôturé]"):
            vue["lignes"] = [[cloture[0]]]
        else:
            vue["lignes"] = list(base.values())[int(sql.rsplit(" ", 1)[1]):]
        requetes[rid] = vue
        return vue

    async def detail(rid):
        return requetes[rid]

    async def assembler(c):
        return {"json": json.dumps({"REQ_DétailInventaire": LIGNES}).encode(), "restants": [3]}

    originale = json.dumps({"REQ_DétailInventaire": LIGNES}).encode()

    db = AsyncMongoMockClient()["essai"]
    boucle = asyncio.new_event_loop()          # sans toucher à la boucle courante des autres tests
    boucle.run_until_complete(db.inventaire_wa.insert_one({"id": "c1", "nom": "WDD - INV662", "client": {"code": "WDD"}, "json": originale}))
    boucle.close()
    app, api = FastAPI(), APIRouter(prefix="/api")
    setup_inventaire_aizenta_routes(db=db, api=api, get_current_user=lambda: {"role": "admin", "email": "a@b.c"},
                                    interne={"assembler": assembler}, loois={"creer": creer, "detail": detail},
                                    est_super_admin=lambda u: True, pause_s=0)
    app.include_router(api)
    url = "/api/admin/inventaire-wa/c1/aizenta"
    with TestClient(app) as client:
        def attendre():
            for _ in range(200):
                d = client.get(url).json()
                if not d["en_cours"]:
                    return d
                time.sleep(0.02)
            raise AssertionError("trop long")

        assert client.post(url + "/envoyer", json={"confirmation": "ECRIRE"}).status_code == 409   # jamais sans comparaison
        cloture[0] = "True"                                                                          # lot 748 : clôturé = rien
        client.post(url + "/comparer", json={})
        d = attendre()
        assert d["erreur"] and "clôturé" in d["message"] and not d["pret"], d
        assert base["P1"][2:4] == ["0", "0"]
        cloture[0] = "False"
        client.post(url + "/comparer", json={})
        d = attendre()
        assert d["pret"] and d["numero"] == "662" and d["a_ecrire"] == 3, d
        assert client.post(url + "/envoyer", json={}).status_code == 409                             # ni sans confirmation
        client.post(url + "/envoyer", json={"confirmation": "ECRIRE"})
        d = attendre()
        assert d["faites"] == 3 and base["P1"][2:4] == ["10", "4"] and base["P4"][2] == "7", d
        assert "1;0;0;" in client.get(url + "/anciennes-valeurs").text
        # Lot 745 : JSON initial, JSON à comparer et contenu d'Aizenta sauvegardés à la comparaison
        copie = client.get(url).json()["sauvegardes"][0]
        for nature, attendu in (("initial", "REQ_D"), ("complet", "REQ_D"), ("aizenta", "Chrono;Code Produit")):
            assert attendu in client.get(f"{url}/sauvegardes/{copie['id']}/{nature}").text
        client.post(url + "/comparer", json={})
        assert attendre()["a_ecrire"] == 0                                                           # relancer n'écrit rien de plus


def test_paquets_et_journal():
    """Lot 747 : avec un service capable, un seul dépôt par paquet ; les erreurs du journal sont reportées."""
    depots = []

    async def creer(corps, ip, auteur="", sans_quota=False, paquet=None):
        sql = corps["sql"]
        vue = {"id": str(len(depots)), "etat": "terminee", "lignes": [], "journal": []}
        if paquet:
            vue["journal"] = [{"i": 1, "message": "Fichier bloqué"}]
        elif sql.startswith("SELECT Numero"):
            vue["lignes"] = [["662", "1"]]
        elif sql.startswith("SELECT [Clôturé]"):
            vue["lignes"] = [["False"]]
        elif sql.endswith("OFFSET 0"):
            vue["lignes"] = [[str(n), f"P{n}", "0", "0", "", ""] for n in (1, 2, 3, 4)]
        depots.append((paquet, vue))
        return vue

    async def detail(rid):
        return depots[int(rid)][1]

    async def assembler(c):
        return {"json": json.dumps({"REQ_DétailInventaire": LIGNES}).encode(), "restants": [3]}

    db = AsyncMongoMockClient()["essai"]
    boucle = asyncio.new_event_loop()
    boucle.run_until_complete(db.inventaire_wa.insert_one({"id": "c1", "nom": "INV662", "client": {"code": "WDD"}, "json": b"{}"}))
    boucle.close()
    app, api = FastAPI(), APIRouter(prefix="/api")
    setup_inventaire_aizenta_routes(db=db, api=api, get_current_user=lambda: {"role": "admin"}, interne={"assembler": assembler},
                                    loois={"creer": creer, "detail": detail, "paquets": lambda c: True}, est_super_admin=lambda u: True, pause_s=0)
    app.include_router(api)
    url = "/api/admin/inventaire-wa/c1/aizenta"
    with TestClient(app) as client:
        def attendre():
            for _ in range(200):
                d = client.get(url).json()
                if not d["en_cours"]:
                    return d
                time.sleep(0.02)
            raise AssertionError("trop long")
        client.post(url + "/comparer", json={})
        assert attendre()["a_ecrire"] == 3
        client.post(url + "/envoyer", json={"confirmation": "ECRIRE"})
        d = attendre()
        assert [len(p) for p, _ in depots if p] == [3] and d["faites"] == 2 and d["echecs"][0]["motif"] == "Fichier bloqué", d
