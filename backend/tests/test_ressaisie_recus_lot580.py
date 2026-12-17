# Lot 580 — ressaisie des reçus et factures perdus : logique pure et parcours complet des routes
# (base MongoDB simulée, faux envoi WhatsApp, aucun réseau).
import os
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("JWT_SECRET", "secret-de-test")

import pytest  # noqa: E402
from fastapi import APIRouter, FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from mongomock_motor import AsyncMongoMockClient  # noqa: E402

import ressaisie_recus as R  # noqa: E402
from routes.ressaisie_recus import setup_ressaisie_recus_routes  # noqa: E402


# ---------------------------------------------------------------------------------------------------------------------------
# Logique pure
# ---------------------------------------------------------------------------------------------------------------------------
def test_jours_colles_dates_et_periodes():
    jours, refus = R.lire_jours("18/03/2026\n20/03/2026 au 22/03/2026\n2026-03-25 → 2026-03-26\n18/03/2026 00:00:00\n")
    assert jours == ["2026-03-18", "2026-03-20", "2026-03-21", "2026-03-22", "2026-03-25", "2026-03-26"] and refus == []
    assert R.lire_jours("31/02/2026\nbonjour\n25/03/2026 au 20/03/2026")[1] == ["31/02/2026", "bonjour", "25/03/2026 au 20/03/2026"]
    assert R.lire_jours("")[0] == []
    assert R.jour_fr("2026-03-18") == "mercredi 18/03/2026"


def test_nature_recu_ou_facture_d_hospitalisation():
    assert R.nature("R-202612345") == "recu" and R.nature(" r-202612345 ") == "recu"
    assert R.nature("0426/2026") == "facture"                      # rappel du propriétaire : une facture contient « / »
    for mauvaise in ("PCR-2026090828", "RGL-R202612345", "0426/26", "A426/2026", "", None, "R-12"):
        assert R.nature(mauvaise) is None


def test_controle_d_une_piece_parts_calculees_et_ecart_refuse():
    p, e = R.controler_piece({"reference": "r-202612345", "patient": " kabore  adjara ", "heure": "9h05", "montant": "22 000", "ppc": 80}, "2026-03-18")
    assert e == [] and p["reference"] == "R-202612345" and p["patient"] == "KABORE ADJARA" and p["date_heure"] == "2026-03-18T09:05"
    assert (p["montant"], p["part_assure"], p["part_assureur"], p["ppc"]) == (22000, 4400, 17600, 80)
    # Sans part ni pourcentage : tout est payé par le patient
    p, e = R.controler_piece({"reference": "0426/2026", "patient": "DAO DRAMANE", "montant": 250000}, "2026-03-18")
    assert e == [] and p["nature"] == "facture" and p["part_assure"] == 250000 and p["part_assureur"] == 0 and p["ppc"] == 0
    # Une seule part saisie : l'autre est déduite, le % PEC calculé
    p, e = R.controler_piece({"reference": "R-202600001", "patient": "X Y", "montant": 10000, "part_assureur": 2500}, "2026-03-18")
    assert e == [] and p["part_assure"] == 7500 and p["ppc"] == 25
    # Montant ≠ Part Assuré + Part Assureur : refusé
    _, e = R.controler_piece({"reference": "R-202600002", "patient": "X Y", "montant": 10000, "part_assure": 5000, "part_assureur": 4000}, "2026-03-18")
    assert len(e) == 1 and "≠" in e[0]
    _, e = R.controler_piece({"reference": "PCR-1", "patient": "", "heure": "25:00", "montant": "abc"}, "2026-03-18")
    assert len(e) == 4                                             # référence, patient, heure, montant
    assert R.controler_piece({"reference": "R-202600003", "patient": "X Y", "montant": 0}, "2026-03-18")[1]


def test_lien_signe_expirable_et_numeros_autorises():
    fin = datetime(2026, 12, 27, tzinfo=timezone.utc)
    j = R.fabriquer_jeton("s", "c1", fin)
    assert R.lire_jeton("s", j, fin - timedelta(days=1)) == ("c1", "ok")
    assert R.lire_jeton("s", j, fin + timedelta(seconds=1)) == ("c1", "expire")
    assert R.lire_jeton("autre", j, fin - timedelta(days=1)) == (None, "invalide")
    assert R.lire_jeton("s", j.replace("c1", "c2"), fin - timedelta(days=1)) == (None, "invalide") and R.lire_jeton("s", "") == (None, "invalide")
    assert R.numero_autorise("+226 70 11 22 33", ["22670112233"]) and R.numero_autorise("70112233", ["+226 70 11 22 33"])
    assert not R.numero_autorise("22670112234", ["22670112233"])
    assert not R.numero_autorise("22670112233", [])               # liste vide = PERSONNE (on écrit des montants)
    assert "123456" not in R.empreinte_code("s", "c1", "22670112233", "123456")
    assert R.empreinte_code("s", "c1", "22670112233", "123456") != R.empreinte_code("s", "c2", "22670112233", "123456")
    assert "70112233" not in R.masquer_numero("22670112233")
    assert R.etat_jour(0, False) == "a_saisir" and R.etat_jour(3, False) == "en_cours" and R.etat_jour(0, True) == "termine"
    assert R.listes("SONAR\nsonar\n  Allianz  Burkina \n") == ["SONAR", "Allianz Burkina"]


# ---------------------------------------------------------------------------------------------------------------------------
# Parcours complet des routes
# ---------------------------------------------------------------------------------------------------------------------------
@pytest.fixture()
def banc():
    base = AsyncMongoMockClient()["sawali"]
    app, api = FastAPI(), APIRouter(prefix="/api")
    utilisateur = {"role": "admin", "email": "admin@sawali.test", "id": "u1"}
    recus = []                                                     # (numéro, code) « envoyés » par WhatsApp

    async def utilisateur_courant():
        return utilisateur

    async def envoyer(numero, code):
        recus.append((numero, code))
        return True

    setup_ressaisie_recus_routes(db=base, api=api, get_current_user=utilisateur_courant, envoyer_code=envoyer)
    app.include_router(api)
    with TestClient(app) as client:
        yield {"client": client, "recus": recus, "utilisateur": utilisateur, "db": base}


def _campagne(c, **plus):
    corps = {"client": "Clinique Test", "libelle": "Panne du 18 mars", "jours": "18/03/2026 au 20/03/2026", "numeros": ["70 11 22 33"],
             "preneurs": "SONAR\nAllianz", "caissiers": "saadia\nsalimata", **plus}
    return c.post("/api/admin/ressaisie-recus/campagnes", json=corps)


def _connexion(banc, jeton, telephone="70112233", nom="BADINI Awa"):
    c = banc["client"]
    assert c.post(f"/api/public/ressaisie/{jeton}/code", json={"telephone": telephone}).status_code == 200
    code = banc["recus"][-1][1]
    r = c.post(f"/api/public/ressaisie/{jeton}/verification", json={"telephone": telephone, "code": code, "nom": nom})
    assert r.status_code == 200, r.text
    return {"X-Ressaisie-Session": r.json()["session"]}


def test_campagne_reservee_a_l_administrateur_et_controlee(banc):
    c = banc["client"]
    r = _campagne(c)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["nb_jours"] == 3 and d["numeros"] == ["22670112233"] and d["lien"].startswith("/ressaisie/") and d["caissiers"] == ["SAADIA", "SALIMATA"]
    assert _campagne(c, jours="bonjour").status_code == 422
    assert _campagne(c, numeros=["12"]).status_code == 422 and _campagne(c, numeros=[]).status_code == 422
    banc["utilisateur"]["role"] = "client"
    assert _campagne(c).status_code == 403 and c.get("/api/admin/ressaisie-recus/campagnes").status_code == 403


def test_parcours_de_saisie_complet(banc):
    c = banc["client"]
    jeton = _campagne(c).json()["lien"].split("/")[-1]
    assert c.get(f"/api/public/ressaisie/{jeton}").json()["client"] == "Clinique Test"
    assert c.get(f"/api/public/ressaisie/{jeton}/jours").status_code == 401            # pas de session : rien
    s = _connexion(banc, jeton)
    jours = c.get(f"/api/public/ressaisie/{jeton}/jours", headers=s).json()
    assert [j["etat"] for j in jours["jours"]] == ["a_saisir"] * 3 and jours["preneurs"] == ["SONAR", "Allianz"] and jours["nom"] == "BADINI Awa"
    base = f"/api/public/ressaisie/{jeton}/jours/2026-03-18"
    p = c.post(f"{base}/pieces", headers=s, json={"reference": "R-202612345", "patient": "kabore adjara", "heure": "09:05", "montant": 22000, "ppc": 80, "preneur": "SONAR", "caissier": "saadia"})
    assert p.status_code == 200, p.text
    assert p.json()["part_assureur"] == 17600 and p.json()["saisi_par"] == "BADINI Awa" and "saisi_tel" not in p.json()
    assert c.post(f"{base}/pieces", headers=s, json={"reference": "0426/2026", "patient": "DAO DRAMANE", "montant": 250000}).status_code == 200
    # Doublon, écart de montants, référence d'un bon, jour hors campagne : refusés avec un message en français
    assert c.post(f"{base}/pieces", headers=s, json={"reference": "R-202612345", "patient": "X Y", "montant": 1}).status_code == 409
    assert c.post(f"{base}/pieces", headers=s, json={"reference": "R-202600009", "patient": "X Y", "montant": 10, "part_assure": 1, "part_assureur": 1}).status_code == 422
    assert c.post(f"{base}/pieces", headers=s, json={"reference": "PCR-1", "patient": "X Y", "montant": 10}).status_code == 422
    assert c.post(f"/api/public/ressaisie/{jeton}/jours/2026-04-01/pieces", headers=s, json={"reference": "R-202600010", "patient": "X Y", "montant": 10}).status_code == 404
    jour = c.get(base, headers=s).json()
    assert jour["totaux"] == {"nombre": 2, "montant": 272000, "part_assure": 254400, "part_assureur": 17600}
    # Modification puis suppression
    pid = p.json()["id"]
    m = c.put(f"/api/public/ressaisie/{jeton}/pieces/{pid}", headers=s, json={"reference": "R-202612345", "patient": "KABORE ADJARA", "montant": 20000})
    assert m.status_code == 200 and m.json()["part_assure"] == 20000 and m.json()["modifie_par"] == "BADINI Awa"
    assert c.put(f"/api/public/ressaisie/{jeton}/pieces/{pid}", headers=s, json={"reference": "0426/2026", "patient": "X Y", "montant": 1}).status_code == 409
    # Jour terminé : plus de saisie, jusqu'à la réouverture par l'administrateur
    assert c.post(f"{base}/etat", headers=s, json={"termine": True}).json() == {"termine": True}
    assert c.post(f"{base}/pieces", headers=s, json={"reference": "R-202600011", "patient": "X Y", "montant": 10}).status_code == 409
    assert c.delete(f"/api/public/ressaisie/{jeton}/pieces/{pid}", headers=s).status_code == 409
    cid = c.get("/api/admin/ressaisie-recus/campagnes").json()["campagnes"][0]["id"]
    detail = c.get(f"/api/admin/ressaisie-recus/campagnes/{cid}").json()
    assert detail["campagne"]["nb_termines"] == 1 and detail["totaux"]["nombre"] == 2 and detail["jours"][0]["termine_par"] == "BADINI Awa"
    assert [x["titre"] for x in detail["colonnes"]][:3] == ["Référence", "Patient", "N° Dossier"]
    assert c.post(f"/api/admin/ressaisie-recus/campagnes/{cid}/jours/2026-03-18/rouvrir").status_code == 200
    assert c.delete(f"/api/public/ressaisie/{jeton}/pieces/{pid}", headers=s).status_code == 200
    evenements = [x["evenement"] for x in c.get(f"/api/admin/ressaisie-recus/campagnes/{cid}/journal").json()["journal"]]
    assert {"campagne_creee", "code_envoye", "connexion", "piece_ajoutee", "piece_modifiee", "jour_termine", "jour_rouvert", "piece_supprimee"} <= set(evenements)


def test_numero_non_autorise_meme_reponse_mais_aucun_code(banc):
    c = banc["client"]
    jeton = _campagne(c).json()["lien"].split("/")[-1]
    autorise = c.post(f"/api/public/ressaisie/{jeton}/code", json={"telephone": "70112233"}).json()
    inconnu = c.post(f"/api/public/ressaisie/{jeton}/code", json={"telephone": "76000000"}).json()
    assert set(autorise) == set(inconnu) and inconnu["envoye"] is True            # aucune fuite sur la liste
    assert [n for n, _ in banc["recus"]] == ["22670112233"]                       # un seul code réellement parti
    assert c.post(f"/api/public/ressaisie/{jeton}/verification", json={"telephone": "76000000", "code": "000000", "nom": "X Y"}).status_code == 401
    # Délai de 60 secondes entre deux codes pour un même numéro
    assert c.post(f"/api/public/ressaisie/{jeton}/code", json={"telephone": "70112233"}).status_code == 429
    # Mauvais code : refusé ; le bon code ne sert qu'une fois
    code = banc["recus"][-1][1]
    faux = "000000" if code != "000000" else "111111"
    assert c.post(f"/api/public/ressaisie/{jeton}/verification", json={"telephone": "70112233", "code": faux, "nom": "X Y"}).status_code == 401
    assert c.post(f"/api/public/ressaisie/{jeton}/verification", json={"telephone": "70112233", "code": code, "nom": "X Y"}).status_code == 200
    assert c.post(f"/api/public/ressaisie/{jeton}/verification", json={"telephone": "70112233", "code": code, "nom": "X Y"}).status_code == 401


def test_lien_faux_revoque_renouvele_et_numero_retire(banc):
    c = banc["client"]
    d = _campagne(c).json()
    jeton, cid = d["lien"].split("/")[-1], d["id"]
    assert c.get(f"/api/public/ressaisie/{jeton[:-3]}abc").status_code == 404
    s = _connexion(banc, jeton)
    # Numéro retiré de la liste : la session tombe tout de suite
    assert c.put(f"/api/admin/ressaisie-recus/campagnes/{cid}", json={"numeros": ["76 00 00 00"], "jours_ajoutes": "25/03/2026"}).json()["nb_jours"] == 4
    assert c.get(f"/api/public/ressaisie/{jeton}/jours", headers=s).status_code == 401
    # Révocation : le lien ne répond plus ; un nouveau lien le rétablit et l'ANCIEN reste inutilisable
    assert c.post(f"/api/admin/ressaisie-recus/campagnes/{cid}/revoquer").status_code == 200
    assert c.get(f"/api/public/ressaisie/{jeton}").status_code == 410
    nouveau = c.post(f"/api/admin/ressaisie-recus/campagnes/{cid}/lien", json={"duree_jours": 5}).json()["lien"].split("/")[-1]
    assert c.get(f"/api/public/ressaisie/{nouveau}").status_code == 200
    if nouveau != jeton:
        assert c.get(f"/api/public/ressaisie/{jeton}").status_code == 410
