"""Lot 518 — la sauvegarde complète de 03:00 ne fait plus tuer le serveur (512 Mo).

Constat (Render, 20/11 → 09/12/2026) : « oomKilled » presque chaque nuit à 03:00:08–03:00:12, juste après le
démarrage de la sauvegarde. Le 05/12 (seule nuit sans arrêt) : 361 Mo à 02:59, 512 Mo de 03:01 à 03:04.
Cause : un lot de 500 documents, quelle que soit leur taille, gardé en 3 à 4 copies ; envoi R2 en 10 morceaux
parallèles. Correctif : lot limité à 1 Mo, curseur par 100, mémoire rendue, envoi R2 en 2 morceaux.

MongoDB simulé (mongomock_motor), R2 simulé : aucune vraie base, aucun vrai R2.
Lancer : cd backend && python -m pytest tests/test_lot518_sauvegarde_sans_pic_memoire.py -q
"""
from __future__ import annotations

import asyncio
import os
import sys
import uuid
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
mongomock_motor = pytest.importorskip("mongomock_motor")
pytest.importorskip("cryptography")

# db.py lit ces variables à l'import (aucune connexion n'est ouverte)
os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "sawali_test_lot518")

import routes.sauvegarde_complete as sc  # noqa: E402
import sauvegarde_format as sf  # noqa: E402

PHRASE = "phrase secrète de test 2026"
JWT = "jwt-de-test-assez-long-0123456789abcdef"
TAILLE_GROS = 300_000  # un « gros » document (photo ou pièce jointe gardée dans la base)


def run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


@pytest.fixture()
def base(monkeypatch, tmp_path):
    """Base simulée : 40 gros documents (~12 Mo au total) + 1 200 petits."""
    b = mongomock_motor.AsyncMongoMockClient()[f"lot518_{uuid.uuid4().hex[:8]}"]
    monkeypatch.setattr(sc, "db", b)
    monkeypatch.setattr(sc, "EXPORTS_DIR", tmp_path)
    monkeypatch.setenv("JWT_SECRET", JWT)

    async def remplir():
        await b.pieces.insert_many([{"_id": i, "contenu": "P" * TAILLE_GROS} for i in range(40)])
        await b.petits.insert_many([{"_id": i, "n": i} for i in range(1200)])
    run(remplir())
    return b


# ---------------------------------------------------------------------------
# 1. Règle du lot : 500 documents OU 1 Mo
# ---------------------------------------------------------------------------
def test_lot_plein_en_nombre_ou_en_octets():
    assert not sc.lot_plein(10, 1000)                      # petit lot : on continue
    assert sc.lot_plein(sc.LOT_LECTURE, 0)                 # 500 petits documents
    assert sc.lot_plein(3, sc.LOT_OCTETS)                  # quelques gros documents
    assert sc.LOT_OCTETS <= 2 * 1024 * 1024                # jamais plus de ~1–2 Mo en attente
    assert sc.LOT_CURSEUR <= 100


# ---------------------------------------------------------------------------
# 2. Export de gros documents : aucun bloc écrit ne dépasse ~1 Mo + 1 document
# ---------------------------------------------------------------------------
def test_gros_documents_ecrits_par_petits_blocs(base, tmp_path, monkeypatch):
    blocs = []  # octets en attente au moment où chaque lot part
    vrai = sc.lot_plein

    def espion(nombre, octets):
        plein = vrai(nombre, octets)
        if plein:
            blocs.append(octets)
        return plein
    monkeypatch.setattr(sc, "lot_plein", espion)

    manifeste = run(sc.exporter(tmp_path / "e.sawali", PHRASE, sf.cle_signature(JWT)))
    assert manifeste["collections"]["pieces"]["documents"] == 40
    assert manifeste["collections"]["petits"]["documents"] == 1200
    assert blocs, "les gros documents doivent partir en plusieurs blocs"
    # Avant le lot 518 : un seul lot de 40 × 300 Ko = 12 Mo (×3 à 4 copies). Désormais ≤ 1 Mo + 1 document.
    assert max(blocs) <= sc.LOT_OCTETS + TAILLE_GROS + 1000


# ---------------------------------------------------------------------------
# 3. Le fichier produit reste identique en contenu : aller-retour complet
# ---------------------------------------------------------------------------
def test_aller_retour_inchange(base, tmp_path):
    run(sc.exporter(tmp_path / "e.sawali", PHRASE, sf.cle_signature(JWT)))
    cible = mongomock_motor.AsyncMongoMockClient()[f"cible518_{uuid.uuid4().hex[:6]}"]
    sc.db = cible
    rapport = run(sc.importer(tmp_path / "e.sawali", PHRASE, "vide"))
    assert rapport["anomalies"] == [] and rapport["signature"] == "valide"
    assert run(cible.pieces.count_documents({})) == 40
    assert run(cible.petits.count_documents({})) == 1200
    doc = run(cible.pieces.find_one({"_id": 7}))
    assert doc["contenu"] == "P" * TAILLE_GROS
    # Même format de ligne qu'avant (les anciennes sauvegardes restent lisibles, et inversement)
    assert sc._ligne({"_id": 1, "a": "é"}) == sc._serialiser([{"_id": 1, "a": "é"}])


# ---------------------------------------------------------------------------
# 4. Envoi R2 sobre : 2 morceaux de 8 Mo en parallèle (boto3 en met 10 par défaut)
# ---------------------------------------------------------------------------
def test_config_transfert_r2_econome():
    cfg = sc.config_transfert_r2()
    assert cfg.max_concurrency == 2
    assert cfg.multipart_chunksize == 8 * 1024 * 1024


class FauxR2:
    def __init__(self):
        self.objets, self.configs = {}, []

    def upload_file(self, chemin, bucket, cle, ExtraArgs=None, Config=None):  # noqa: N803
        self.configs.append(Config)
        self.objets[cle] = Path(chemin).read_bytes()

    def head_object(self, Bucket, Key):  # noqa: N803
        return {"ContentLength": len(self.objets[Key])}

    def list_objects_v2(self, Bucket, Prefix="", ContinuationToken=None):  # noqa: N803
        return {"Contents": [{"Key": k, "Size": len(v)} for k, v in self.objets.items()], "IsTruncated": False}

    def delete_objects(self, Bucket, Delete):  # noqa: N803
        return {}


def test_sauvegarde_automatique_envoie_avec_config_et_journalise(base, monkeypatch, caplog):
    monkeypatch.setenv("SAUVEGARDE_PROCESSUS_SEPARE", "0")     # lot 521 : ce test vérifie l'export DANS le serveur (variable de repli)
    monkeypatch.setenv("SAUVEGARDE_AUTO_PHRASE", PHRASE)
    for nom, val in (("ACCOUNT_ID", "compte"), ("ACCESS_KEY_ID", "cle"), ("SECRET_ACCESS_KEY", "secret")):
        monkeypatch.setenv(f"R2_SAUVEGARDES_{nom}", val)
    r2 = FauxR2()
    monkeypatch.setitem(sc._FABRIQUE_R2, "client", lambda cfg: r2)
    caplog.set_level("INFO", logger="sawali.sauvegarde_complete")
    res = run(sc.sauvegarde_automatique("test"))
    assert res["statut"] == "TERMINE"
    assert r2.configs and r2.configs[0] is not None and r2.configs[0].max_concurrency == 2
    # Ligne lisible dans les journaux Render : la réussite se vérifie sans ouvrir la base
    assert any("sauvegarde automatique RÉUSSIE" in m for m in caplog.messages)


# ---------------------------------------------------------------------------
# 5. MALLOC_ARENA_MAX documenté (variable posée sur Render, pas dans le code)
# ---------------------------------------------------------------------------
def test_liberer_memoire_appele_pendant_l_export():
    source = Path(sc.__file__).read_text(encoding="utf-8")
    debut = source.index("async def exporter(")
    corps = source[debut:source.index("def _nom_export(")]
    assert corps.count("liberer_memoire()") >= 2           # avant l'export et après chaque collection
    assert "batch_size=LOT_CURSEUR" in corps


# ---------------------------------------------------------------------------
# 6. Lot 518.1 — destinataire du rapport : SAUVEGARDE_RAPPORT_EMAIL d'abord
# ---------------------------------------------------------------------------
def test_destinataire_variable_prioritaire(base, monkeypatch):
    run(base.settings.insert_one({"_id": "global", "auto_snapshot_email_to": "reglage@exemple.test"}))
    monkeypatch.delenv("SAUVEGARDE_RAPPORT_EMAIL", raising=False)
    assert run(sc._destinataire()) == "reglage@exemple.test"           # comportement inchangé sans variable
    monkeypatch.setenv("SAUVEGARDE_RAPPORT_EMAIL", " proprietaire@exemple.test ")
    assert run(sc._destinataire()) == "proprietaire@exemple.test"      # la variable passe en premier
    monkeypatch.setenv("SAUVEGARDE_RAPPORT_EMAIL", "pas-une-adresse")
    assert run(sc._destinataire()) == "reglage@exemple.test"           # valeur invalide ignorée
