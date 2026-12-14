"""Lot 566 — « Importer un formulaire (fichier) » : contrôle du fichier puis création du brouillon.

Deux parties :
  1. `import_fichier_formulaire.controler` (fonction pure) : ce qui est accepté, refusé ou nettoyé ;
  2. la route `POST /api/me/form-imports-fichier` : création, numérotation, titre unique, refus sans trace.
"""
import json
import os
import sys
import types
from itertools import count

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import import_fichier_formulaire as ctl  # noqa: E402

USERS = {
    "client": {"id": "c1", "role": "client", "full_name": "BADINI Awa", "company": "Cabinet", "client_code": "CAB"},
    "agent": {"id": "a1", "role": "agent", "client_id": "c1", "full_name": "Agent Un"},
}


def _uuid_fn():
    """Fabrique d'identifiants prévisibles : n1, n2, n3…"""
    n = count(1)
    return lambda: f"n{next(n)}"


def _definition(**plus):
    """Petite définition valide : une page, un texte obligatoire, une liste à choix multiples, une capture."""
    base = {"title": "Vérification", "description": "Essai", "pages": [{"id": "p1", "title": "Page 1", "fields": [
        {"id": "nom", "type": "text", "label": "Nom", "required": True, "placeholder": "BADINI Awa"},
        {"id": "ko", "type": "multiselect", "label": "Points en panne", "options": ["1.1 Connexion", "1.2 Profil"]},
        {"id": "cap", "type": "file", "label": "Capture", "accept": "image/*"},
    ]}]}
    base.update(plus)
    return base


# ───────────────────────── 1. Contrôle pur ─────────────────────────

def test_definition_valide_gardee_telle_quelle():
    res = ctl.controler(_definition(), _uuid_fn())
    champs = res["structure"]["pages"][0]["fields"]
    assert res["structure"]["title"] == "Vérification"
    assert [c["id"] for c in champs] == ["nom", "ko", "cap"]          # identifiants sûrs conservés
    assert champs[0]["required"] is True and champs[0]["placeholder"] == "BADINI Awa"
    assert champs[1]["options"] == ["1.1 Connexion", "1.2 Profil"]
    assert champs[2]["accept"] == "image/*"
    assert res["compte_rendu"] == {"pages": 1, "champs": 3, "par_type": {"text": 1, "multiselect": 1, "file": 1}}


def test_cles_inconnues_et_internes_ignorees():
    d = _definition(client_id="autre", number="FORM-X-0001", is_public=True, access_client_ids=["x"])
    d["pages"][0]["fields"][0]["__proto__"] = "x"
    d["pages"][0]["fields"][0]["onclick"] = "alert(1)"
    res = ctl.controler(d, _uuid_fn())
    assert set(res["structure"]) == {"title", "description", "pages"}   # rien d'autre ne passe
    assert "onclick" not in res["structure"]["pages"][0]["fields"][0]
    assert "__proto__" not in res["structure"]["pages"][0]["fields"][0]


def test_identifiants_douteux_ou_en_double_refaits():
    d = _definition()
    d["pages"][0]["fields"][1]["id"] = "nom"                  # doublon
    d["pages"][0]["fields"][2]["id"] = "<script>"             # caractères interdits
    champs = ctl.controler(d, _uuid_fn())["structure"]["pages"][0]["fields"]
    ids = [c["id"] for c in champs]
    assert ids[0] == "nom" and len(set(ids)) == 3 and "<script>" not in ids


def test_required_seulement_si_vrai_booleen():
    d = _definition()
    d["pages"][0]["fields"][0]["required"] = "oui"
    assert ctl.controler(d, _uuid_fn())["structure"]["pages"][0]["fields"][0]["required"] is False


@pytest.mark.parametrize("modif, mot", [
    (lambda d: d.update(title=""), "titre"),
    (lambda d: d.update(pages=[]), "page"),
    (lambda d: d["pages"][0]["fields"][0].update(type="html"), "type"),
    (lambda d: d["pages"][0]["fields"][0].update(label="  "), "libellé"),
    (lambda d: d["pages"][0]["fields"][1].update(options=[]), "option"),
    (lambda d: d["pages"][0]["fields"][1].update(options=["A", "a "]), "même texte"),
    (lambda d: d["pages"][0]["fields"].append({"type": "table", "label": "T"}), "colonne"),
])
def test_refus_en_francais(modif, mot):
    d = _definition()
    modif(d)
    with pytest.raises(ValueError) as e:
        ctl.controler(d, _uuid_fn())
    assert mot in str(e.value).lower()


def test_refus_si_pas_un_objet():
    for brut in (None, [], "texte", 12):
        with pytest.raises(ValueError):
            ctl.controler(brut, _uuid_fn())


def test_trop_de_pages_de_champs_ou_trop_gros():
    d = _definition(pages=[{"title": f"P{i}", "fields": [{"type": "text", "label": "x"}]} for i in range(ctl.PAGES_MAX + 1)])
    with pytest.raises(ValueError):
        ctl.controler(d, _uuid_fn())
    d = _definition(pages=[{"title": "P", "fields": [{"type": "text", "label": f"c{i}"} for i in range(ctl.CHAMPS_MAX + 1)]}])
    with pytest.raises(ValueError):
        ctl.controler(d, _uuid_fn())
    d = _definition(description="x" * (ctl.OCTETS_MAX + 10))
    with pytest.raises(ValueError):
        ctl.controler(d, _uuid_fn())


def test_formulaire_de_verification_albarka():
    """Même forme que le fichier remis au propriétaire : 14 pages, un trio (choix multiples, commentaire, capture) par sous-section."""
    pages = [{"id": "p0", "title": "Identification", "fields": [
        {"id": "nom", "type": "text", "label": "Nom", "required": True, "col_start": 1, "col_span": 12, "row": 1}]}]
    for i in range(1, 13):
        champs = []
        for j in range(1, 4):
            champs += [
                {"id": f"s{i}_{j}_ko", "type": "multiselect", "label": f"{i}.{j} Points", "col_start": 1, "col_span": 12,
                 "options": [f"{i}.{j}.{k} Point" for k in range(1, 6)]},
                {"id": f"s{i}_{j}_com", "type": "textarea", "label": f"{i}.{j} Commentaire"},
                {"id": f"s{i}_{j}_cap", "type": "file", "label": f"{i}.{j} Capture", "accept": "image/*"}]
        pages.append({"id": f"p{i}", "title": f"Section {i}", "fields": champs})
    pages.append({"id": "p99", "title": "Captures", "fields": [{"id": "cap_plus_1", "type": "file", "label": "Capture 1"}]})
    res = ctl.controler({"title": "ALBARKA — Vérification", "pages": pages}, _uuid_fn())
    assert res["compte_rendu"]["pages"] == 14 and res["compte_rendu"]["champs"] == 110
    assert res["structure"]["pages"][1]["fields"][0]["id"] == "s1_1_ko"


# ───────────────────────── 2. Route ─────────────────────────

@pytest.fixture()
def env():
    pytest.importorskip("mongomock_motor")
    from fastapi import APIRouter, FastAPI, Header, HTTPException
    from fastapi.testclient import TestClient
    from mongomock_motor import AsyncMongoMockClient

    db = AsyncMongoMockClient()["sawali_test"]
    compteurs: dict = {}

    async def next_form_number(code):
        compteurs[code] = compteurs.get(code, 0) + 1
        return compteurs[code]

    async def get_current_user(x_user: str = Header(...)):
        if x_user not in USERS:
            raise HTTPException(status_code=401)
        return USERS[x_user]

    from routes.import_fichier_formulaire import attach_import_fichier_formulaire_routes
    api = APIRouter(prefix="/api")
    attach_import_fichier_formulaire_routes(api=api, db=db, get_current_user=get_current_user, uuid_fn=_uuid_fn(),
                                            next_form_number=next_form_number, slugify_code=lambda s: s[:3].upper())
    app = FastAPI()
    app.include_router(api)
    with TestClient(app) as client:
        client.portal.call(db.users.insert_many, [dict(u) for u in USERS.values()])
        yield types.SimpleNamespace(client=client, db=db)


def _importer(env, user, definition):
    return env.client.post("/api/me/form-imports-fichier", headers={"X-User": user}, json=definition)


def _formulaires(env):
    async def lire():
        return await env.db.forms.find({}, {"_id": 0}).to_list(50)
    return env.client.portal.call(lire)


def test_import_cree_un_brouillon_prive(env):
    r = _importer(env, "client", _definition(is_public=True))
    assert r.status_code == 201, r.text
    corps = r.json()
    assert corps["number"] == "FORM-CAB-0001" and corps["compte_rendu"]["champs"] == 3
    (doc,) = _formulaires(env)
    assert doc["id"] == corps["id"] and doc["client_id"] == "c1"
    assert doc["is_public"] is False and doc["access_client_ids"] == []      # jamais public à l'import
    assert doc["imported_from_file"]["pages"] == 1
    assert [c["id"] for c in doc["pages"][0]["fields"]] == ["nom", "ko", "cap"]


def test_agent_rattache_a_son_client_et_titre_unique(env):
    assert _importer(env, "client", _definition()).status_code == 201
    r2 = _importer(env, "agent", _definition())
    r3 = _importer(env, "agent", _definition())
    assert r2.json()["title"] == "Vérification (import)" and r2.json()["number"] == "FORM-CAB-0002"
    assert r3.json()["title"] == "Vérification (import 3)"
    assert {d["client_id"] for d in _formulaires(env)} == {"c1"}


def test_refus_422_en_francais_sans_rien_ecrire(env):
    d = _definition()
    d["pages"][0]["fields"][0]["type"] = "html"
    r = _importer(env, "client", d)
    assert r.status_code == 422 and "type" in r.json()["detail"].lower()
    assert _formulaires(env) == []
    assert _importer(env, "client", ["pas", "un", "objet"]).status_code == 422


def test_sans_compte_refuse(env):
    assert env.client.post("/api/me/form-imports-fichier", headers={"X-User": "inconnu"}, json=_definition()).status_code == 401
