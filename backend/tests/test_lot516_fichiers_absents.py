"""Lot 516 — /api/files/{id} : un fichier ABSENT du stockage ne fait plus attendre jusqu'à 13 s.

Constat en production (journaux Render du 09/12/2026) : presque tous les appels lents de /api/files/{id} étaient des
404 — des fichiers enregistrés en base mais présents nulle part. Chaque absence coûtait 4 à 6 lectures R2 (~1 s),
2 à la fois seulement, et le souvenir de l'absence ne durait que 10 min, en mémoire (perdu à chaque déploiement).

1. storage.rehydrater_statut dit POURQUOI la recherche échoue : "absent" (R2 répond « n'existe pas » partout),
   "erreur" (R2 en panne : rien n'est prouvé), "memoire" (déjà constaté il y a moins de 10 min), "ok".
2. serve_file note l'absence EN BASE (absent_stockage_le) : après un redéploiement, plus aucune lecture R2 pendant 24 h.
3. Une panne R2 n'écrit JAMAIS cette marque ; une marque de plus de 24 h est revérifiée, et effacée si le fichier revient.
MongoDB simulé, R2 simulé, aucun réseau. Lancer : cd backend && python -m pytest tests/test_lot516_fichiers_absents.py -q
"""
from __future__ import annotations

import asyncio
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
mongomock_motor = pytest.importorskip("mongomock_motor")

import fichiers_absents as fa  # noqa: E402
import storage  # noqa: E402

RACINE = Path(__file__).resolve().parents[1]


def _run(coro):
    return asyncio.get_event_loop().run_until_complete(coro)


class FauxR2:
    """Bucket R2 en mémoire : compte les lectures ; `panne` simule une erreur réseau (autre que « absent »)."""

    def __init__(self):
        self.objets, self.lectures, self.panne = {}, 0, False

    def get_object(self, Bucket, Key):  # noqa: N803
        from botocore.exceptions import ClientError
        self.lectures += 1
        if self.panne:
            raise ClientError({"Error": {"Code": "InternalError", "Message": "panne"},
                               "ResponseMetadata": {"HTTPStatusCode": 500}}, "GetObject")
        if Key not in self.objets:
            raise ClientError({"Error": {"Code": "NoSuchKey", "Message": "absent"},
                               "ResponseMetadata": {"HTTPStatusCode": 404}}, "GetObject")

        class Corps:
            def __init__(self, octets):
                self.octets, self.pos = octets, 0

            def read(self, taille=None):
                bloc = self.octets[self.pos:self.pos + taille]
                self.pos += len(bloc)
                return bloc

            def close(self):
                pass
        return {"Body": Corps(self.objets[Key]), "ContentType": "image/jpeg"}


@pytest.fixture()
def env(monkeypatch, tmp_path):
    """R2 simulé + base simulée + dossier de fichiers vide (comme un conteneur Render juste redéployé)."""
    seau = FauxR2()
    for nom in list(os.environ):
        if nom.startswith(("R2_FICHIERS_", "R2_SAUVEGARDES_", "R2_STOCKS_")):
            monkeypatch.delenv(nom)
    monkeypatch.setenv("R2_FICHIERS_BUCKET", "sawali-fichiers")
    monkeypatch.setenv("R2_FICHIERS_PREFIXE", "migration-20261003-190000")
    monkeypatch.setenv("R2_SAUVEGARDES_ACCOUNT_ID", "compte")
    monkeypatch.setenv("R2_SAUVEGARDES_ACCESS_KEY_ID", "cle")
    monkeypatch.setenv("R2_SAUVEGARDES_SECRET_ACCESS_KEY", "secret")
    monkeypatch.delenv("EMERGENT_LLM_KEY", raising=False)
    monkeypatch.setattr(storage, "EMERGENT_KEY", None)
    monkeypatch.setattr(storage, "_storage_key", None)
    monkeypatch.setattr(storage, "_r2_client", None)
    monkeypatch.setattr(storage, "_nouveau_client_r2", lambda cfg: seau)
    storage._missing.clear()
    base = mongomock_motor.AsyncMongoMockClient()[f"lot516_{os.getpid()}_{id(seau)}"]
    seau.base, seau.dossier = base, tmp_path
    return seau


def _servir(env, fid):
    """Reproduit la route : document lu en base, fichier cherché sur le disque puis rapatrié ; renvoie 200 ou 404."""
    meta = _run(env.base.files.find_one({"id": fid.split(".", 1)[0]}, {"_id": 0}))
    chemin = env.dossier / meta["stored_name"]
    if chemin.exists() or _run(fa.rapatrier_fichier(env.base, meta, chemin)):
        return 200
    return 404


def _fichier(env, fid, **extra):
    _run(env.base.files.insert_one({"id": fid, "stored_name": f"{fid}.jpg", "filename": "photo.jpg",
                                    "content_type": "image/jpeg", "size": 3, **extra}))


# ------------------------------------------------------------------ 1. storage dit pourquoi
def test_statut_absent_erreur_memoire_ok(env):
    local = env.dossier / "a.jpg"
    assert storage.rehydrater_statut(local_path=local, remote_path="files/a.jpg") == "absent"
    assert storage.rehydrater_statut(local_path=local, remote_path="files/a.jpg") == "memoire"   # 10 min en mémoire
    env.panne = True
    assert storage.rehydrater_statut(local_path=env.dossier / "b.jpg", remote_path="files/b.jpg") == "erreur"
    env.panne = False
    env.objets[storage.cle_r2_ecriture("files/c.jpg")] = b"abc"
    assert storage.rehydrater_statut(local_path=env.dossier / "c.jpg", remote_path="files/c.jpg") == "ok"
    # l'ancienne fonction garde exactement sa réponse (True / False)
    assert storage.rehydrate_from_storage(local_path=env.dossier / "c.jpg", remote_path="files/c.jpg") is True
    assert storage.rehydrate_from_storage(local_path=env.dossier / "d.jpg", remote_path="files/d.jpg") is False


# ------------------------------------------------------------------ 2. absence mémorisée en base
def test_absence_memorisee_en_base_survit_au_redeploiement(env):
    """Échoue sur l'ancien code : après un redéploiement (mémoire vidée), R2 était relu pour le même fichier absent."""
    _fichier(env, "f-absent")
    assert _servir(env, "f-absent") == 404
    assert env.lectures > 0
    assert _run(env.base.files.find_one({"id": "f-absent"}))["absent_stockage_le"]
    storage._missing.clear()                       # redéploiement : le cache en mémoire est perdu
    avant = env.lectures
    assert _servir(env, "f-absent") == 404
    assert _servir(env, "f-absent.jpg") == 404          # avec l'extension (liens WhatsApp) : même fichier
    assert env.lectures == avant                   # aucune lecture R2 : réponse immédiate


def test_panne_r2_ne_marque_jamais_le_fichier_absent(env):
    _fichier(env, "f-panne")
    env.panne = True
    assert _servir(env, "f-panne") == 404
    assert "absent_stockage_le" not in _run(env.base.files.find_one({"id": "f-panne"}))
    # le réseau revient : le fichier (qui existe bien) est servi
    storage._missing.clear()
    env.panne = False
    env.objets[storage.cle_r2_ecriture("files/f-panne.jpg")] = b"abc"
    assert _servir(env, "f-panne") == 200


def test_marque_de_plus_de_24h_revérifiee_et_effacee_si_le_fichier_revient(env):
    vieux = (datetime.now(timezone.utc) - timedelta(hours=25)).isoformat()
    _fichier(env, "f-revenu", absent_stockage_le=vieux)
    env.objets[storage.cle_r2_ecriture("files/f-revenu.jpg")] = b"abc"     # restauré entre-temps
    assert _servir(env, "f-revenu") == 200
    assert "absent_stockage_le" not in _run(env.base.files.find_one({"id": "f-revenu"}))


def test_marque_recente_mais_fichier_sur_le_disque_toujours_servi(env):
    """La marque ne sert QUE si le fichier manque sur le disque : un fichier présent est servi normalement."""
    _fichier(env, "f-disque", absent_stockage_le=datetime.now(timezone.utc).isoformat())
    (env.dossier / "f-disque.jpg").write_bytes(b"abc")
    assert _servir(env, "f-disque") == 200


def test_absence_recente_fonction_pure():
    maintenant = datetime(2026, 12, 9, 20, 0, tzinfo=timezone.utc)
    assert fa.absence_recente("2026-12-09T08:00:00+00:00", maintenant) is True
    assert fa.absence_recente("2026-12-08T19:00:00+00:00", maintenant) is False      # plus de 24 h
    assert fa.absence_recente(None, maintenant) is False
    assert fa.absence_recente("pas une date", maintenant) is False
    assert fa.absence_recente("2026-12-09T08:00:00", maintenant) is True             # sans fuseau = UTC


def test_branche_dans_la_route_et_index_etat():
    """La route /api/files/{id} passe par fichiers_absents ; l'état des postes Loois a ses index et ses lectures parallèles."""
    p05 = (RACINE / "server_parts/p05_admin_crm_documents.py").read_text(encoding="utf-8")
    assert "from fichiers_absents import rapatrier_fichier" in p05 and "await rapatrier_fichier(db, meta, path)" in p05
    p17 = (RACINE / "server_parts/p17_demarrage_planificateur.py").read_text(encoding="utf-8")
    assert '[("client_id", 1), ("recipient_id", 1), ("created_at", -1)]' in p17
    assert '[("contact_id", 1), ("canal", 1), ("created_at", 1)]' in p17
    sondages = (RACINE / "routes/support_loois_sondages.py").read_text(encoding="utf-8")
    assert "await asyncio.gather(" in sondages
