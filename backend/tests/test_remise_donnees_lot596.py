# Lot 596 — remise des données (Aizenta, Biolog, e-Kol) : logique pure et parcours complet des routes
# (base MongoDB simulée, faux envois WhatsApp, aucun réseau).
import io
import json
import os
import sys
import time
import zipfile
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("JWT_SECRET", "secret-de-test")

from fastapi import APIRouter, FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from mongomock_motor import AsyncMongoMockClient  # noqa: E402

import remise_donnees as R  # noqa: E402
import storage  # noqa: E402
from routes.loois_synchro import nom_collection  # noqa: E402
from routes.remise_donnees import setup_remise_donnees_routes  # noqa: E402


# ---------------------------------------------------------------------------------------------------------------------------
# Logique pure
# ---------------------------------------------------------------------------------------------------------------------------
def test_colonnes_secretes_jamais_exportees_et_sensibles_signalees():
    for c in ("MotDePasse", "Mot de passe", "MotPasse", "password", "MDP", "Code_MDP", "CodePin", "PIN", "JetonAPI", "_hf_cle", "_id", "Hash"):
        assert R.est_secrete(c), c
    for c in ("Nom", "Référence", "Montant", "Adresse", "Passeport", "Opinion"):
        assert not R.est_secrete(c), c
    cols = R.colonnes_de_lignes([{"Nom": "A", "MotDePasse": "x", "Photo": b"1", "Diagnostic": "y"}], exclues=["Photo"])
    assert cols == [{"cle": "Nom", "sensible": False}, {"cle": "Diagnostic", "sensible": True}]
    assert R.colonnes_valides(["Nom", "MotDePasse", "Inconnue", "Nom"], ["Nom", "MotDePasse"]) == ["Nom"]


def test_fichiers_seulement_les_colonnes_choisies_et_jamais_de_formule():
    import openpyxl
    lignes = [{"Nom": "=1+1", "Montant": 1500, "Le": datetime(2026, 12, 23), "Cache": "secret"}]
    donnees = json.loads(R.construire_json(["Nom", "Montant", "Le"], lignes))
    assert donnees == [{"Nom": "=1+1", "Montant": 1500, "Le": "2026-12-23"}]
    feuille = openpyxl.load_workbook(io.BytesIO(R.construire_xlsx(["Nom", "Montant", "Le"], lignes))).active
    assert [c.value for c in feuille[1]] == ["Nom", "Montant", "Le"]
    assert feuille["A2"].value == "=1+1" and feuille["A2"].data_type == "s"       # texte, pas une formule
    assert feuille["B2"].value == 1500


def test_lien_signe_et_numeros():
    fin = datetime(2026, 12, 27, tzinfo=timezone.utc)
    j = R.fabriquer_jeton("s", "p1", fin)
    assert R.lire_jeton("s", j, fin - timedelta(days=1)) == ("p1", "ok")
    assert R.lire_jeton("s", j, fin + timedelta(seconds=1)) == ("p1", "expire")
    assert R.lire_jeton("autre", j, fin) == (None, "invalide")
    assert R.lire_jeton("s", "p1.999.é", fin) == (None, "invalide")
    assert not R.numero_autorise("22670112233", [])                                # liste vide = personne
    assert R.numero_autorise("+226 70 11 22 33", ["70112233"])
    assert R.etat_message("accepte", "read") == "lu" and R.etat_message("refuse", "read") == "refuse"


# ---------------------------------------------------------------------------------------------------------------------------
# Parcours complet
# ---------------------------------------------------------------------------------------------------------------------------
def _serveur(monkeypatch):
    monkeypatch.setattr(storage, "storage_available", lambda: False)      # fichiers gardés en morceaux dans la base simulée
    db = AsyncMongoMockClient()["essai"]
    app, api, recus, envois, qui = FastAPI(), APIRouter(prefix="/api"), [], [], {"role": "admin", "name": "Admin"}

    async def utilisateur():
        return dict(qui)

    async def faux_code(numero, code):
        recus.append((numero, code))
        return True

    async def faux_texte(numero, texte):
        envois.append((numero, texte))
        return {"ok": True, "message_id": f"wamid.{len(envois)}"}

    setup_remise_donnees_routes(db=db, api=api, get_current_user=utilisateur, wa_send_text=faux_texte, envoyer_code=faux_code)

    @app.on_event("startup")
    async def semer():
        col = db[nom_collection("Biolog", "CMC", "Patient")]
        await col.insert_many([{"_hf_cle": str(i), "_hf_maj": datetime(2026, 12, 1), "Numéro_Enreg": i, "Nom": f"PATIENT {i}", "MotDePasse": "x"} for i in range(1, 4)])
        await db.loois_synchro_tables.insert_one({"application": "Biolog", "site": "CMC", "table": "Patient", "nb_documents": 3, "derniere_synchro": "2026-12-22"})
        await db.loois_cles_clients.insert_one({"code": "CMC", "client_nom": "Clinique CMC", "actif": True})

    app.include_router(api)
    return TestClient(app), db, recus, envois, qui


def _attendre(condition):
    for _ in range(100):
        if condition():
            return
        time.sleep(0.02)
    raise AssertionError("tâche d'arrière-plan non terminée")


def test_parcours_complet(monkeypatch):
    client, db, recus, envois, qui = _serveur(monkeypatch)
    with client:
        base = "/api/admin/remise-donnees"
        o = client.get(f"{base}/options").json()
        biolog = next(p for p in o["plateformes"] if p["code"] == "Biolog")
        cmc = biolog["clients"][0]
        assert cmc["nom"] == "Clinique CMC" and cmc["tables"]["Patient"]["lignes"] == 3 and cmc["avec_cle"]
        # Lot 597 : TOUTES les tables du schéma sont proposées, remontées ou non (et la structure complète d'Aizenta)
        assert len(biolog["tables"]) > 700 and len(next(p for p in o["plateformes"] if p["code"] == "Aizenta")["tables"]) > 500
        cible = {"plateforme": "Biolog", "site": "CMC", "table": "Patient"}
        cols = [c["cle"] for c in client.get(f"{base}/colonnes", params=cible).json()["colonnes"]]
        assert {"Numéro_Enreg", "Nom", "Prénoms"} <= set(cols)                     # colonnes du schéma
        assert "MotDePasse" not in cols and "_hf_cle" not in cols                  # ni mot de passe ni clés de synchro

        # Lot 597 : table du schéma pas encore remontée → colonnes visibles, export refusé, synchro demandée d'un clic
        autre = {"plateforme": "Biolog", "site": "CMC", "table": "VenteClinique"}
        v = client.get(f"{base}/colonnes", params=autre).json()
        assert v["lignes"] == 0 and not v["demandee"] and v["colonnes"]
        assert client.post(f"{base}/exports", json={**autre, "colonnes": [v["colonnes"][0]["cle"]], "formats": ["json"]}).status_code == 409
        # Lot 598 : la structure s'exporte même sans ligne remontée (colonnes, types, tailles ; aucune donnée)
        choix = [c["cle"] for c in v["colonnes"][:3]]
        st = client.post(f"{base}/structure", json={**autre, "colonnes": choix, "formats": ["json", "xlsx"]})
        assert st.status_code == 200, st.text
        f0 = next(f for f in st.json()["fichiers"] if f["format"] == "json")
        assert f0["nature"] == "structure" and f0["nb_lignes"] == 0 and "_structure_" in f0["nom"]
        contenu = client.get(f"{base}/exports/{f0['id']}/telecharger").json()
        assert [ligne["Colonne"] for ligne in contenu] == choix and contenu[0]["Type"]
        # Lot 599 : les colonnes exportées sont rappelées pour cette table de ce client, pas pour une autre
        assert client.get(f"{base}/colonnes", params=autre).json()["memorisees"] == choix
        assert client.get(f"{base}/colonnes", params={**autre, "table": "Bon"}).json()["memorisees"] == []
        assert client.post(f"{base}/structure", json={**autre, "colonnes": choix[:1], "formats": ["json"]}).status_code == 200
        v2 = client.get(f"{base}/colonnes", params=autre).json()                  # le dernier choix remplace le précédent
        assert v2["memorisees"] == choix[:1] and v2["memorisees_le"]
        for f in client.get(f"{base}/exports").json()["fichiers"]:
            if f["nature"] == "structure" and f["colonnes"] == choix[:1]:
                assert client.delete(f"{base}/exports/{f['id']}").status_code == 200
        for f in st.json()["fichiers"]:                                           # on repart sans ces fichiers pour la suite
            assert client.delete(f"{base}/exports/{f['id']}").status_code == 200
        assert client.post(f"{base}/synchro", json={**autre, "table": "TableInconnue"}).status_code == 404
        assert client.post(f"{base}/synchro", json=autre).status_code == 200
        assert client.get(f"{base}/colonnes", params=autre).json()["demandee"]
        config = client.portal.call(db.loois_synchro_config.find_one, {"application": "Biolog", "site": "CMC"})
        assert config["actif"] and [t["nom"] for t in config["tables"]] == ["VenteClinique"]
        corps = {**cible, "colonnes": ["Nom", "MotDePasse"], "formats": ["xlsx", "json"]}
        crees = client.post(f"{base}/exports", json=corps).json()["fichiers"]
        assert [f["format"] for f in crees] == ["xlsx", "json"] and crees[0]["colonnes"] == ["Nom"] and crees[0]["nb_lignes"] == 3
        assert client.post(f"{base}/exports", json=corps).status_code == 409         # doublon signalé
        json_id = crees[1]["id"]
        brut = client.get(f"{base}/exports/{json_id}/telecharger").content
        assert json.loads(brut)[0] == {"Nom": "PATIENT 1"}
        z = client.post(f"{base}/exports/archive", json={"ids": [f["id"] for f in crees]})
        assert len(zipfile.ZipFile(io.BytesIO(z.content)).namelist()) == 2

        # Partage : numéros obligatoires
        assert client.post(f"{base}/partages", json={"fichiers": [json_id], "numeros": [" "]}).status_code == 422
        p = client.post(f"{base}/partages", json={"fichiers": [json_id], "numeros": ["70 11 22 33"], "jours": 3}).json()
        jeton = p["lien"].split("/remise/")[1]
        pub = f"/api/public/remise/{jeton}"
        assert client.get(pub).json()["client"] == "Clinique CMC"
        assert client.get(pub + "x").status_code == 404
        assert client.get(f"{pub}/fichiers").status_code == 401

        # Numéro non autorisé : même réponse, aucun code
        intrus = client.post(f"{pub}/code", json={"telephone": "76999999"}).json()
        assert intrus["envoye"] is True and recus == []
        autorise = client.post(f"{pub}/code", json={"telephone": "70112233"}).json()
        assert set(autorise) == set(intrus)
        _attendre(lambda: len(recus) == 1)
        numero, code = recus[0]
        assert numero == "22670112233"
        faux = "000000" if code != "000000" else "111111"
        assert client.post(f"{pub}/verification", json={"telephone": "70112233", "code": faux}).status_code == 401
        s = client.post(f"{pub}/verification", json={"telephone": "70112233", "code": code, "nom": "BADINI Awa"}).json()
        assert client.post(f"{pub}/verification", json={"telephone": "70112233", "code": code}).status_code == 401      # usage unique
        entete = {"X-Remise-Session": s["session"]}
        liste = client.get(f"{pub}/fichiers", headers=entete).json()["fichiers"]
        assert [f["id"] for f in liste] == [json_id] and len(liste[0]["sha256"]) == 64
        assert client.get(f"{pub}/fichiers/{json_id}", headers=entete).content == brut
        assert client.get(f"{pub}/fichiers/{crees[0]['id']}", headers=entete).status_code == 404     # non partagé

        # Message WhatsApp au numéro autorisé, puis accusé de lecture de Meta
        assert client.post(f"{base}/messages", json={"partage": p["id"], "numeros": ["22676999999"]}).status_code == 422
        assert client.post(f"{base}/messages", json={"partage": p["id"], "numeros": ["22670112233"]}).status_code == 200
        _attendre(lambda: client.get(f"{base}/messages").json()["messages"][0]["etat"] == "accepte")
        assert "/remise/" in envois[0][1] and "Clinique CMC" in envois[0][1]
        client.portal.call(db.wa_pending_statuses.insert_one, {"message_id": "wamid.1", "wa_status": "read"})
        assert client.get(f"{base}/messages").json()["messages"][0]["etat"] == "lu"

        # Lot 619 : ajout d'un fichier au lien existant (même lien), refusé s'il y est déjà
        ajout = f"{base}/partages/{p['id']}/fichiers"
        assert client.post(ajout, json={"fichiers": [crees[0]["id"]]}).json()["ajoutes"] == 1
        assert client.get(pub).json()["nb_fichiers"] == 2
        assert client.post(ajout, json={"fichiers": [crees[0]["id"]]}).status_code == 409
        assert client.post(ajout, json={"fichiers": ["inconnu"]}).status_code == 422

        # Blocage : la session tombe et plus aucun code ; puis révocation
        assert client.post(f"{base}/blocages", json={"nature": "numero", "valeur": "70112233"}).status_code == 200
        assert client.get(f"{pub}/fichiers", headers=entete).status_code == 401
        assert client.post(f"{pub}/verification", json={"telephone": "70112233", "code": "123456"}).status_code == 403
        bid = client.get(f"{base}/blocages").json()["blocages"][0]["id"]
        assert client.delete(f"{base}/blocages/{bid}").status_code == 200
        assert client.post(f"{base}/partages/{p['id']}/revoquer").status_code == 200
        assert client.get(pub).status_code == 410
        assert client.post(ajout, json={"fichiers": [json_id]}).status_code == 409   # lien révoqué : plus d'ajout

        evenements = {l["evenement"] for l in client.get(f"{base}/journal").json()["lignes"]}
        assert {"synchro_demandee", "export_cree", "partage_cree", "code_refuse_numero_non_autorise", "code_envoye", "code_refuse", "connexion", "telechargement",
                "telechargement_admin", "message_envoye", "blocage_ajoute", "blocage_retire", "partage_revoque"} <= evenements

        # Suppression d'un export : contenu effacé
        assert client.delete(f"{base}/exports/{json_id}").status_code == 200
        assert client.portal.call(db.remise_morceaux.count_documents, {"fichier": json_id}) == 0

        # Tout autre rôle est refusé
        qui["role"] = "client"
        assert client.get(f"{base}/options").status_code == 403


def test_les_fichiers_ne_sortent_pas_par_l_adresse_publique():
    source = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "server_parts", "p20_branchement_routeurs.py"), encoding="utf-8").read()
    assert 'if "remise-donnees/" in file_path:' in source
