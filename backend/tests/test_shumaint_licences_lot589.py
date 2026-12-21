"""Lot 589 — Licences et codes d'activation de ShuMaint.
Vérifie : code jamais gardé en clair, activation au poste et à la clé USB, places, révocation, échéance, renouvellement,
preuve signée et infalsifiable, limite d'essais, droits. MongoDB simulé, aucun envoi WhatsApp réel.
Lancer : cd backend && python -m pytest tests/test_shumaint_licences_lot589.py -q
"""
from __future__ import annotations

import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
mongomock_motor = pytest.importorskip("mongomock_motor")

from fastapi import APIRouter, FastAPI, HTTPException, Request  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import shumaint_licences as SL  # noqa: E402
import routes.shumaint_licences as R  # noqa: E402

UTILISATEURS = {"admin": {"id": "admin", "role": "admin", "email": "admin@sawali"}, "client": {"id": "c", "role": "client"}}
POSTE_A, POSTE_B, CLE_USB = "a" * 64, "b" * 64, "c" * 64


@pytest.fixture()
def monde(monkeypatch):
    """Application minimale ; `temps["t"]` est l'heure du serveur, `envois` reçoit les codes « envoyés par WhatsApp »."""
    monkeypatch.setenv("JWT_SECRET", "secret-de-test")
    db = mongomock_motor.AsyncMongoMockClient()["test"]
    temps = {"t": datetime(2026, 12, 21, 10, 0, tzinfo=timezone.utc)}
    envois = []

    async def utilisateur(request: Request):
        u = UTILISATEURS.get(request.headers.get("X-User", "admin"))
        if not u:
            raise HTTPException(status_code=401)
        return u

    async def faux_envoi(numero, code, formule):
        envois.append((numero, code, formule))
        return True

    api = APIRouter(prefix="/api")
    R.setup_shumaint_licences_routes(db=db, api=api, get_current_user=utilisateur, envoyer_code=faux_envoi, horloge=lambda: temps["t"])
    app = FastAPI()
    app.include_router(api)
    return TestClient(app), db, temps, envois


def creer(c, **champs):
    corps = {"client": "Clinique Test", "formule": "pro", "mode": "poste", "postes_max": 1, "duree": "an", **champs}
    r = c.post("/api/admin/shumaint-licences", json=corps)
    assert r.status_code == 200, r.text
    return r.json()


def test_code_et_regles_pures():
    code = SL.generer_code()
    assert SL.normaliser_code(code.lower().replace("-", " ")) == code           # saisie libre acceptée
    assert SL.normaliser_code("ABC") == "" and SL.normaliser_code("0000-0000-0000") == ""   # 0 n'est pas dans l'alphabet
    assert code not in SL.empreinte_code(code) and SL.code_masque(code).startswith(code[:4])
    assert SL.empreinte_valide("a" * 64) and not SL.empreinte_valide("A" * 64) and not SL.empreinte_valide("a" * 63)
    jour = date(2026, 12, 21)
    assert SL.etat_licence({"statut": "active", "echeance": "2026-12-21"}, jour) == "active"   # valable le jour de l'échéance
    assert SL.etat_licence({"statut": "active", "echeance": "2026-12-20"}, jour) == "echue"
    assert SL.etat_licence({"statut": "revoquee", "echeance": "2030-01-01"}, jour) == "revoquee"


def test_preuve_signee_et_infalsifiable(monkeypatch):
    monkeypatch.setenv("JWT_SECRET", "secret-de-test")
    cle = SL.lire_cle(SL.generer_cle_chiffree())
    texte = SL.texte_preuve(licence="SML-1", formule="pro", mode="poste", empreinte=POSTE_A, echeance="2027-12-21",
                            emise=datetime(2026, 12, 21, 10, 0, tzinfo=timezone.utc))
    signature = SL.signer(texte, cle)
    assert SL.signature_valide(texte, signature, cle)
    assert not SL.signature_valide(texte.replace("formule=pro", "formule=entreprise"), signature, cle)   # preuve modifiée à la main
    assert SL.lire_preuve(texte)["emise"] == "2026-12-21T10:00:00Z"
    assert SL.lire_preuve("n'importe quoi") is None
    # Clé illisible si le secret du serveur change : jamais d'erreur, None
    monkeypatch.setenv("JWT_SECRET", "autre-secret")
    assert SL.lire_cle(SL.generer_cle_chiffree()[:-4] + "AAAA") is None


def test_creation_code_montre_une_fois_et_envoye(monde):
    c, db, _, envois = monde
    r = creer(c, telephone="70 12 34 56")
    code = r["code"]
    assert SL.normaliser_code(code) == code and r["licence"]["echeance"] == "2027-12-21"
    # En base : ni le code, ni rien qui le contienne
    fiche = db.delegate.shumaint_licences.find_one({"id": r["licence"]["id"]})
    assert code not in str(fiche) and fiche["telephone"] == "22670123456"
    assert envois == [("22670123456", code, "pro")]
    # La liste ne rend jamais le code ni son empreinte
    liste = c.get("/api/admin/shumaint-licences").json()
    assert code not in str(liste) and "code_h" not in str(liste) and liste["licences"][0]["envoi"] == "envoye"
    # Droits : un client n'y a pas accès ; numéro invalide refusé
    assert c.get("/api/admin/shumaint-licences", headers={"X-User": "client"}).status_code == 403
    assert c.post("/api/admin/shumaint-licences", json={"client": "X", "formule": "pro", "mode": "poste", "telephone": "123"}).status_code == 422


def test_activation_au_poste_places_et_renouvellement(monde):
    c, _, temps, _ = monde
    r = creer(c)
    code, lid = r["code"], r["licence"]["id"]
    a = c.post("/api/shumaint/activer", json={"code": code.lower(), "empreinte_poste": POSTE_A, "machine": "PC-CAISSE", "version": "1.4.0"})
    assert a.status_code == 200, a.text
    preuve = a.json()
    champs = SL.lire_preuve(preuve["preuve"])
    assert champs["formule"] == "pro" and champs["empreinte"] == POSTE_A and champs["licence"] == lid
    # Le même poste peut réactiver ; un second poste n'a plus de place
    assert c.post("/api/shumaint/activer", json={"code": code, "empreinte_poste": POSTE_A}).status_code == 200
    refus = c.post("/api/shumaint/activer", json={"code": code, "empreinte_poste": POSTE_B})
    assert refus.status_code == 409 and refus.json()["detail"]["code"] == "plus_de_place"
    # Renouvellement : preuve fraîche, date d'émission avancée
    temps["t"] += timedelta(days=3)
    n = c.post("/api/shumaint/renouveler", json={"preuve": preuve["preuve"], "signature": preuve["signature"], "empreinte_poste": POSTE_A})
    assert n.status_code == 200 and SL.lire_preuve(n.json()["preuve"])["emise"] == "2026-12-24T10:00:00Z"
    # Preuve modifiée, ou présentée par un autre poste : refusée
    truquee = preuve["preuve"].replace("formule=pro", "formule=entreprise")
    assert c.post("/api/shumaint/renouveler", json={"preuve": truquee, "signature": preuve["signature"], "empreinte_poste": POSTE_A}).status_code == 401
    assert c.post("/api/shumaint/renouveler", json={"preuve": preuve["preuve"], "signature": preuve["signature"], "empreinte_poste": POSTE_B}).status_code == 409
    # Poste libéré par l'administrateur : place rendue, renouvellement refusé
    assert c.delete(f"/api/admin/shumaint-licences/{lid}/activations/{POSTE_A}").json()["activations"] == []
    lib = c.post("/api/shumaint/renouveler", json={"preuve": preuve["preuve"], "signature": preuve["signature"], "empreinte_poste": POSTE_A})
    assert lib.status_code == 409 and lib.json()["detail"]["code"] == "liberee"
    assert c.post("/api/shumaint/activer", json={"code": code, "empreinte_poste": POSTE_B}).status_code == 200


def test_licence_cle_usb(monde):
    c, _, _, _ = monde
    code = creer(c, mode="cle", formule="entreprise")["code"]
    # Lancé hors clé USB : refus expliqué
    sans = c.post("/api/shumaint/activer", json={"code": code, "empreinte_poste": POSTE_A})
    assert sans.status_code == 409 and sans.json()["detail"]["code"] == "cle_requise"
    avec = c.post("/api/shumaint/activer", json={"code": code, "empreinte_poste": POSTE_A, "empreinte_cle": CLE_USB})
    assert avec.status_code == 200 and SL.lire_preuve(avec.json()["preuve"])["empreinte"] == CLE_USB
    # La même clé sur un AUTRE poste se renouvelle (la licence suit la clé)
    p = avec.json()
    assert c.post("/api/shumaint/renouveler", json={"preuve": p["preuve"], "signature": p["signature"], "empreinte_poste": POSTE_B, "empreinte_cle": CLE_USB}).status_code == 200


def test_revocation_echeance_et_nouveau_code(monde):
    c, _, temps, _ = monde
    r = creer(c, duree="mois")
    code, lid = r["code"], r["licence"]["id"]
    p = c.post("/api/shumaint/activer", json={"code": code, "empreinte_poste": POSTE_A}).json()
    # Révoquée : ni renouvellement ni activation ; rétablie : de nouveau valable
    assert c.put(f"/api/admin/shumaint-licences/{lid}", json={"statut": "revoquee"}).json()["etat"] == "revoquee"
    rv = c.post("/api/shumaint/renouveler", json={"preuve": p["preuve"], "signature": p["signature"], "empreinte_poste": POSTE_A})
    assert rv.status_code == 409 and rv.json()["detail"]["code"] == "revoquee"
    assert c.post("/api/shumaint/activer", json={"code": code, "empreinte_poste": POSTE_A}).status_code == 409
    c.put(f"/api/admin/shumaint-licences/{lid}", json={"statut": "active"})
    # Échue après 30 jours ; prolongée par l'administrateur
    temps["t"] += timedelta(days=31)
    ech = c.post("/api/shumaint/renouveler", json={"preuve": p["preuve"], "signature": p["signature"], "empreinte_poste": POSTE_A})
    assert ech.status_code == 409 and ech.json()["detail"]["code"] == "echue"
    assert c.put(f"/api/admin/shumaint-licences/{lid}", json={"echeance": "pas une date"}).status_code == 422
    c.put(f"/api/admin/shumaint-licences/{lid}", json={"echeance": "2027-06-30", "formule": "entreprise"})
    ok = c.post("/api/shumaint/renouveler", json={"preuve": p["preuve"], "signature": p["signature"], "empreinte_poste": POSTE_A})
    assert ok.status_code == 200 and ok.json()["formule"] == "entreprise" and ok.json()["echeance"] == "2027-06-30"
    # Nouveau code : l'ancien ne marche plus, le poste déjà activé n'est pas touché
    nouveau = c.post(f"/api/admin/shumaint-licences/{lid}/nouveau-code").json()["code"]
    assert nouveau != code and c.post("/api/shumaint/activer", json={"code": code, "empreinte_poste": POSTE_A}).status_code == 404
    assert c.post("/api/shumaint/activer", json={"code": nouveau, "empreinte_poste": POSTE_A}).status_code == 200
    # Moins de places que de postes activés : refusé
    assert c.put(f"/api/admin/shumaint-licences/{lid}", json={"postes_max": 0}).status_code == 422


def test_limite_d_essais_et_cle_publique(monde):
    c, _, _, _ = monde
    for _ in range(SL.ESSAIS_MAX):
        assert c.post("/api/shumaint/activer", json={"code": "ABCD-EFGH-JKMN", "empreinte_poste": POSTE_A}).status_code == 404
    assert c.post("/api/shumaint/activer", json={"code": "ABCD-EFGH-JKMN", "empreinte_poste": POSTE_A}).status_code == 429
    # La clé publique est stable d'un appel à l'autre (fabriquée une seule fois) et ne contient rien de privé
    k1, k2 = c.get("/api/shumaint/cle-publique").json(), c.get("/api/shumaint/cle-publique").json()
    assert k1 == k2 and k1["e"] == 65537 and k1["bits"] == 2048 and set(k1) == {"n", "e", "bits"}
