"""Lot 521 — la sauvegarde de 03:00 tourne dans un PROCESSUS SÉPARÉ (sauvegarde_processus.py), qui rend toute sa mémoire en s'arrêtant ;
les hausses de mémoire des appels et des tâches planifiées sont notées (performance_serveur.noter_hausse).

Constat du 10/12/2026 : après la sauvegarde, le serveur gardait ~120 Mo (330 → 454 Mo) ; alerte à 87 % de 512 Mo à 05:00.
MongoDB simulé (mongomock / mongomock_motor), R2 simulé, faux processus : aucune vraie base, aucun vrai R2.
Lancer : cd backend && python -m pytest tests/test_lot521_sauvegarde_processus.py -q
"""
from __future__ import annotations

import asyncio
import base64
import json
import os
import sys
import uuid
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
mongomock = pytest.importorskip("mongomock")
mongomock_motor = pytest.importorskip("mongomock_motor")
pytest.importorskip("cryptography")

os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "sawali_test_lot521")

import performance_serveur as ps  # noqa: E402
import routes.sauvegarde_complete as sc  # noqa: E402
import sauvegarde_format as sf  # noqa: E402
import sauvegarde_processus as sp  # noqa: E402

PHRASE = "phrase secrète de test 2026"
JWT = "jwt-de-test-assez-long-0123456789abcdef"
CFG = {"compte": "0" * 32, "cle": "cle", "secret": "secret", "bucket": "sawali-sauvegardes", "prefixe": "sauvegardes-completes/",
       "source": "R2_SAUVEGARDES_*"}


def run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


class FauxR2:
    def __init__(self):
        self.objets = {}

    def upload_file(self, chemin, bucket, cle, ExtraArgs=None, Config=None):  # noqa: N803
        assert Config.max_concurrency == 2                       # envoi sobre, comme au lot 518
        self.objets[cle] = Path(chemin).read_bytes()

    def head_object(self, Bucket, Key):  # noqa: N803
        return {"ContentLength": len(self.objets[Key])}


# ---------------------------------------------------------------------------
# 1. Le processus produit EXACTEMENT le même format : restauré par l'import du serveur
# ---------------------------------------------------------------------------
def test_reglages_identiques_au_serveur():
    for nom in ("LOT_LECTURE", "LOT_OCTETS", "LOT_CURSEUR", "R2_ENVOIS_PARALLELES", "R2_TAILLE_MORCEAU"):
        assert getattr(sp, nom) == getattr(sc, nom), nom
    assert sp.ligne({"_id": 1, "a": "é"}) == sc._ligne({"_id": 1, "a": "é"})


def test_export_du_processus_restaure_par_le_serveur(tmp_path, monkeypatch, capsys):
    source = mongomock.MongoClient()["source521"]
    source.pieces.insert_many([{"_id": i, "contenu": "P" * 300_000} for i in range(6)])
    source.petits.insert_many([{"_id": i, "n": i, "quand": __import__("datetime").datetime(2026, 12, 10)} for i in range(1200)])
    source.petits.create_index("n")
    source[sc.SUIVI].insert_one({"_id": "verrou"})               # jamais exportée
    r2 = FauxR2()
    params = {"chemin": str(tmp_path / "auto.sawali"), "phrase": PHRASE, "cle": "sauvegardes-completes/sawali-x.sawali", "cfg": CFG,
              "exclues": sorted(sc.EXCLUES), "signature": base64.b64encode(sf.cle_signature(JWT)).decode()}
    fin = sp.executer(params, source, lambda cfg: r2)
    assert fin["collections"] == 2 and fin["total_documents"] == 1206 and fin["taille"] == len(r2.objets[params["cle"]])
    sorties = [json.loads(lg[2:]) for lg in capsys.readouterr().out.splitlines() if lg.startswith("@@")]
    assert any(m.get("etape") == "Envoi vers R2" for m in sorties)
    assert all("phrase" not in json.dumps(m) and PHRASE not in json.dumps(m) for m in sorties)   # jamais la phrase dans les nouvelles

    # Aller-retour : le fichier du processus est importé par le serveur, signature valide
    cible = mongomock_motor.AsyncMongoMockClient()[f"cible521_{uuid.uuid4().hex[:6]}"]
    monkeypatch.setattr(sc, "db", cible)
    monkeypatch.setenv("JWT_SECRET", JWT)
    rapport = run(sc.importer(tmp_path / "auto.sawali", PHRASE, "vide"))
    assert rapport["anomalies"] == [] and rapport["signature"] == "valide"
    assert run(cible.pieces.count_documents({})) == 6 and run(cible.petits.count_documents({})) == 1200
    assert run(cible.pieces.find_one({"_id": 3}))["contenu"] == "P" * 300_000
    assert run(cible[sc.SUIVI].count_documents({})) == 0


def test_echec_du_processus_efface_le_fichier(tmp_path):
    class BaseQuiCasse:
        def list_collection_names(self, **_k):
            return ["a"]

        def __getitem__(self, nom):
            raise RuntimeError("connexion perdue")
    with pytest.raises(RuntimeError):
        sp.exporter(BaseQuiCasse(), tmp_path / "x.sawali", PHRASE, None, [])
    assert not (tmp_path / "x.sawali").exists()


# ---------------------------------------------------------------------------
# 2. Côté serveur : lancement, nouvelles, échec lisible, arrêt brutal
# ---------------------------------------------------------------------------
def _faux_processus(tmp_path, monkeypatch, script: str):
    """Remplace sauvegarde_processus par un petit script qui imite ses réponses."""
    f = tmp_path / "faux.py"
    f.write_text(script, encoding="utf-8")
    monkeypatch.setattr(sc, "COMMANDE_PROCESSUS", [sys.executable, str(f)])
    majs = []

    async def fausse_maj(tache_id, ligne=None, **champs):
        majs.append((ligne, champs))
    monkeypatch.setattr(sc, "_maj", fausse_maj)
    monkeypatch.setenv("SAUVEGARDE_AUTO_PHRASE", PHRASE)
    return majs


def test_processus_suivi_jusqu_au_bout(tmp_path, monkeypatch):
    majs = _faux_processus(tmp_path, monkeypatch, r'''
import json, sys
p = json.loads(sys.stdin.read())
assert p["phrase"] and p["cfg"]["bucket"] and p["cle"].endswith(".sawali")   # paramètres reçus par l'entrée standard
print("avertissement d'une bibliothèque")                                    # ligne ignorée
print("@@" + json.dumps({"ligne": "Export : 2 collections", "progression": {"documents": 5}}), flush=True)
sys.stderr.write("rien de grave\n")
print("@@" + json.dumps({"fin": {"collections": 2, "total_documents": 5, "taille": 123}}), flush=True)
''')
    fin = run(sc._exporter_envoyer_isole(tmp_path / "a.sawali", "pref/sawali-x.sawali", CFG, "tache"))
    assert fin == {"collections": 2, "total_documents": 5, "taille": 123}
    assert majs == [("Export : 2 collections", {"progression": {"documents": 5}})]


def test_erreur_du_processus_rendue_en_clair(tmp_path, monkeypatch):
    _faux_processus(tmp_path, monkeypatch, r'''
import json, sys
sys.stdin.read()
print("@@" + json.dumps({"erreur": "La taille du fichier dans R2 ne correspond pas"}), flush=True)
sys.exit(1)
''')
    with pytest.raises(sf.ErreurSauvegarde, match="ne correspond pas"):
        run(sc._exporter_envoyer_isole(tmp_path / "a.sawali", "k", CFG, None))


def test_arret_brutal_signale_avec_le_code(tmp_path, monkeypatch):
    _faux_processus(tmp_path, monkeypatch, r'''
import os, sys
sys.stdin.read()
sys.stderr.write("MemoryError\n"); sys.stderr.flush()
os._exit(137)
''')
    with pytest.raises(sf.ErreurSauvegarde, match=r"code 137.*MemoryError"):
        run(sc._exporter_envoyer_isole(tmp_path / "a.sawali", "k", CFG, None))


def test_processus_separe_par_defaut_et_variable_de_repli(monkeypatch):
    monkeypatch.delenv("SAUVEGARDE_PROCESSUS_SEPARE", raising=False)
    assert sc.processus_separe_actif()
    monkeypatch.setenv("SAUVEGARDE_PROCESSUS_SEPARE", "0")
    assert not sc.processus_separe_actif()


def test_le_processus_n_importe_pas_le_serveur():
    """Le processus doit rester léger : ni FastAPI, ni Motor, ni le serveur."""
    source = (Path(sp.__file__)).read_text(encoding="utf-8")
    for lourd in ("fastapi", "motor", "import server", "from db import", "routes."):
        assert lourd not in source, lourd


# ---------------------------------------------------------------------------
# 3. Hausses de mémoire notées (appels et tâches planifiées)
# ---------------------------------------------------------------------------
def test_hausse_notee_au_dela_du_seuil(caplog):
    ps.HAUSSES.clear()
    mo = ps.MO
    assert ps.noter_hausse("GET /api/x", 400 * mo, 403 * mo) is None               # +3 Mo : ignoré
    note = ps.noter_hausse("GET /api/rapports/{id}", 400 * mo, 418 * mo)
    assert note["hausse_mo"] == 18.0 and note["processus_mo"] == 418.0
    assert list(ps.HAUSSES) == [note]
    assert any("[memoire] +18.0 Mo pendant GET /api/rapports/{id}" in m for m in caplog.messages)
    assert ps.noter_hausse("x", None, 500 * mo) is None                              # mesure illisible : rien


def test_memoire_processus_lisible(tmp_path):
    f = tmp_path / "statm"
    f.write_text("12345 2560 300 1 0 900 0\n")
    assert ps.memoire_processus(str(f)) == 2560 * ps._PAGE
    assert ps.memoire_processus(str(tmp_path / "absent")) is None


def test_intergiciel_note_la_hausse_d_un_appel(monkeypatch):
    ps.HAUSSES.clear()
    valeurs = iter([300 * ps.MO, 330 * ps.MO])
    monkeypatch.setattr(ps, "memoire_processus", lambda *_a: next(valeurs))

    async def appli(scope, receive, send):
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})

    async def envoyer(_m):
        pass
    run(ps.MesureAppels(appli, ps.SuiviAppels())({"type": "http", "method": "GET", "path": "/api/gros/123"}, None, envoyer))
    assert ps.HAUSSES[-1]["origine"] == "GET /api/gros/{id}" and ps.HAUSSES[-1]["hausse_mo"] == 30.0


def test_suivi_des_taches_planifiees():
    pytest.importorskip("apscheduler")
    from apscheduler.events import EVENT_JOB_EXECUTED, EVENT_JOB_SUBMITTED, JobExecutionEvent, JobSubmissionEvent

    class FauxPlanificateur:
        def add_listener(self, f, masque):
            self.f = f
    ps.HAUSSES.clear()
    pl = FauxPlanificateur()
    assert ps.installer_suivi_taches(pl)
    valeurs = iter([300 * ps.MO, 340 * ps.MO])
    ancien = ps.memoire_processus
    ps.memoire_processus = lambda *_a: next(valeurs)
    try:
        pl.f(JobSubmissionEvent(EVENT_JOB_SUBMITTED, "rapport_quotidien", None, []))
        pl.f(JobExecutionEvent(EVENT_JOB_EXECUTED, "rapport_quotidien", None, None))
    finally:
        ps.memoire_processus = ancien
    assert ps.HAUSSES[-1]["origine"] == "tâche rapport_quotidien" and ps.HAUSSES[-1]["hausse_mo"] == 40.0
