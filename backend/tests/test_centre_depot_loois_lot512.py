"""Lot 512 — dépôt dans le Centre depuis Loois (enregistreur d'écran) : clé dédiée, arbre des salles / tiroirs, nouveau tiroir, dépôt en BROUILLON, types et tailles contrôlés. Banc d'essai du lot 504."""
import os

import pytest

from tests.test_centre_formation_lot504 import client, ETAT, StockageMemoire, SUPER  # noqa: F401

CLE = "cle-depot-centre-123456"
H = {"X-Cle-Centre": CLE}
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 200
MP4 = b"\x00\x00\x00\x18ftypmp42" + b"0" * 500


@pytest.fixture(autouse=True)
def cle(monkeypatch):
    monkeypatch.setenv("CENTRE_DEPOT_CLE", CLE)


def _salle_et_tiroir(c):
    s = c.post("/api/centre/admin/salles", json={"type": "formation", "nom": "Formation Biolog"}).json()
    t = c.post("/api/centre/admin/tiroirs", json={"salle_id": s["id"], "nom": "Caisse"}).json()
    return s, t


def test_cle_obligatoire_et_non_activee(client, monkeypatch):
    assert client.get("/api/centre/depot/arbre").status_code == 401
    assert client.get("/api/centre/depot/arbre", headers={"X-Cle-Centre": "fausse"}).status_code == 401
    monkeypatch.setenv("CENTRE_DEPOT_CLE", "courte")
    assert client.get("/api/centre/depot/arbre", headers={"X-Cle-Centre": "courte"}).status_code == 503


def test_essais_de_cle_limites(client):
    for _ in range(8):
        assert client.get("/api/centre/depot/arbre", headers={"X-Cle-Centre": "fausse"}).status_code == 401
    assert client.get("/api/centre/depot/arbre", headers=H).status_code == 429          # même la bonne clé : bloquée 15 minutes


def test_arbre_nouveau_tiroir_et_depot_en_brouillon(client):
    s, t = _salle_et_tiroir(client)
    arbre = client.get("/api/centre/depot/arbre", headers=H).json()
    assert arbre["salles"][0]["nom"] == "Formation Biolog" and arbre["salles"][0]["tiroirs"] == [{"id": t["id"], "nom": "Caisse"}]
    # nouveau tiroir en brouillon ; doublon refusé ; salle inconnue refusée
    n = client.post("/api/centre/depot/tiroir", headers=H, json={"salle_id": s["id"], "nom": "Médecins"})
    assert n.status_code == 201 and n.json()["nom"] == "Médecins"
    assert client.post("/api/centre/depot/tiroir", headers=H, json={"salle_id": s["id"], "nom": "Médecins"}).status_code == 409
    assert client.post("/api/centre/depot/tiroir", headers=H, json={"salle_id": "x", "nom": "Autre"}).status_code == 404
    # dépôt d'une image et d'une vidéo : type lu dans l'extension, jamais publié
    r = client.post("/api/centre/depot/contenu", headers=H, data={"tiroir_id": t["id"], "titre": "Ouverture de la caisse"}, files={"fichier": ("capture.png", PNG, "image/png")})
    assert r.status_code == 201 and r.json()["type"] == "image" and r.json()["publie"] is False
    v = client.post("/api/centre/depot/contenu", headers=H, data={"tiroir_id": t["id"], "titre": "Encaisser un reçu", "description": "Pas à pas"}, files={"fichier": ("Video.mp4", MP4, "video/mp4")})
    assert v.status_code == 201 and v.json()["type"] == "video"
    # rien n'est publié : la fiche porte l'origine du dépôt
    import asyncio
    fiche = asyncio.new_event_loop().run_until_complete(ETAT["db"]["cf_contenus"].find_one({"id": r.json()["id"]}))
    assert fiche["publie"] is False and fiche["depose_par"] == "loois"


def test_depot_refuse_ce_qui_n_est_pas_un_contenu(client):
    s, t = _salle_et_tiroir(client)
    for nom, octets in (("virus.exe", b"MZ" + b"0" * 100), ("page.html", b"<html>"), ("sans_extension", b"abc")):
        r = client.post("/api/centre/depot/contenu", headers=H, data={"tiroir_id": t["id"], "titre": "Test"}, files={"fichier": (nom, octets, "application/octet-stream")})
        assert r.status_code == 400
    assert client.post("/api/centre/depot/contenu", headers=H, data={"tiroir_id": "inconnu", "titre": "Test"}, files={"fichier": ("a.png", PNG, "image/png")}).status_code == 404
    assert client.post("/api/centre/depot/contenu", headers=H, data={"tiroir_id": t["id"], "titre": "T"}, files={"fichier": ("a.png", PNG, "image/png")}).status_code == 400     # titre trop court
