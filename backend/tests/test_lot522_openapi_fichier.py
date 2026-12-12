"""Lot 522 : la description de l'API est servie depuis un fichier préparé avant le démarrage (openapi_fichier.py).

On vérifie sur une petite application (sans importer tout le serveur) :
  - le fichier écrit par generer() contient la description de l'application ;
  - /api/openapi.json renvoie exactement ce fichier, sans que l'application calcule quoi que ce soit ;
  - repli : sans fichier, la description est calculée comme avant ;
  - Swagger et ReDoc pointent vers /api/openapi.json ;
  - main() ne fait jamais échouer le démarrage, même si l'import du serveur échoue.
"""
import json

from fastapi import FastAPI
from fastapi.testclient import TestClient

import openapi_fichier as of


def _application(chemin):
    # Petite application équivalente au serveur : FastAPI ne calcule rien lui-même, les trois adresses viennent d'installer()
    app = FastAPI(title="Essai", openapi_url=None, docs_url=None, redoc_url=None)

    @app.get("/api/bonjour")
    def bonjour():
        return {"ok": True}

    of.installer(app, chemin)
    return app


def test_fichier_genere_puis_servi_tel_quel(tmp_path):
    chemin = tmp_path / "openapi.json"
    app = _application(chemin)
    taille = of.generer(app, chemin)
    assert taille == chemin.stat().st_size > 0
    assert "/api/bonjour" in json.loads(chemin.read_text())["paths"]
    # Le serveur ne doit plus rien calculer : on l'empêche, la réponse doit venir du fichier
    app.openapi = lambda: (_ for _ in ()).throw(AssertionError("calcul interdit : le fichier doit être servi"))
    r = TestClient(app).get("/api/openapi.json")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/json")
    assert r.content == chemin.read_bytes()


def test_les_adresses_de_documentation_ne_sont_pas_dans_la_description(tmp_path):
    chemin = tmp_path / "openapi.json"
    app = _application(chemin)
    of.generer(app, chemin)
    chemins = json.loads(chemin.read_text())["paths"]
    assert "/api/openapi.json" not in chemins and "/api/docs" not in chemins and "/api/redoc" not in chemins


def test_repli_sans_fichier(tmp_path):
    app = _application(tmp_path / "absent.json")
    r = TestClient(app).get("/api/openapi.json")
    assert r.status_code == 200
    assert "/api/bonjour" in r.json()["paths"]


def test_swagger_et_redoc_lisent_le_fichier(tmp_path):
    client = TestClient(_application(tmp_path / "openapi.json"))
    for adresse in ("/api/docs", "/api/redoc"):
        r = client.get(adresse)
        assert r.status_code == 200 and "/api/openapi.json" in r.text, adresse


def test_main_ne_bloque_jamais_le_demarrage(monkeypatch, capsys):
    # Import du serveur impossible : main() le signale et renvoie 0 (le « ; » de la commande de démarrage lance quand même uvicorn)
    monkeypatch.setattr(of.asyncio, "run", lambda *_a, **_k: (_ for _ in ()).throw(RuntimeError("import impossible")))
    assert of.main() == 0
    assert "génération impossible" in capsys.readouterr().out


def test_commande_de_demarrage_render():
    # render.yaml : la génération précède le serveur, séparée par « ; » (jamais « && », qui empêcherait le démarrage en cas d'échec)
    from pathlib import Path
    texte = (Path(__file__).resolve().parents[2] / "render.yaml").read_text()
    assert "startCommand: python openapi_fichier.py; exec uvicorn server:app" in texte
