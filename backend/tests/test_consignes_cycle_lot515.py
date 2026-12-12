"""Lot 515 — consignes à Liluvine : suspendre, modifier, relancer ; source de la consigne. Aucun accès réseau."""
import asyncio
import os

os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "sawali_test_lot515")
from datetime import timedelta

import mongomock_motor
import pytest
from fastapi import APIRouter, Depends, FastAPI
from fastapi.testclient import TestClient

import consignes_liluvine as cl


def run(coro):
    return asyncio.new_event_loop().run_until_complete(coro)


@pytest.fixture()
def db():
    return mongomock_motor.AsyncMongoMockClient()["test_lot515"]


def _prop(**plus):
    d = cl.maintenant()
    base = {"nature": "reponse", "instruction": "Je ne suis pas disponible", "debut": cl.texte_date(d - timedelta(hours=1)), "fin": cl.texte_date(d + timedelta(hours=5))}
    base.update(plus)
    return base


def test_source_site_ou_whatsapp(db):
    a = run(cl.creer(db, _prop(), "phrase", "Admin"))
    b = run(cl.creer(db, _prop(), "phrase", "WhatsApp Awa", source="whatsapp"))
    assert a["source"] == "site" and b["source"] == "whatsapp"
    assert run(cl.creer(db, _prop(), "phrase", "x", source="n'importe quoi"))["source"] == "site"      # source inconnue : jamais acceptée telle quelle


def test_suspendre_puis_relancer(db):
    c = run(cl.creer(db, _prop(), "phrase", "Admin"))
    assert cl.est_active(c) and "Je ne suis pas disponible" in cl.bloc_prompt(run(cl.charger(db)))
    s = run(cl.suspendre(db, c["id"], "Admin"))
    assert s["statut"] == "suspendue" and not cl.est_active(s)
    assert cl.bloc_prompt(run(cl.charger(db))) == ""                                 # Liluvine ne l'applique plus
    with pytest.raises(ValueError):
        run(cl.suspendre(db, c["id"], "Admin"))                                      # déjà suspendue
    r = run(cl.relancer(db, c["id"], "Admin"))
    assert r["statut"] == "active" and cl.est_active(r) and "suspendue_le" not in r and r["relancee_par"] == "Admin"
    with pytest.raises(LookupError):
        run(cl.suspendre(db, "inconnu", "Admin"))


def test_relancer_une_consigne_arretee_ou_terminee(db):
    c = run(cl.creer(db, _prop(), "phrase", "Admin"))
    assert run(cl.arreter(db, c["id"], "Admin"))
    assert run(cl.relancer(db, c["id"], "Admin"))["statut"] == "active"
    assert run(cl.suspendre(db, c["id"], "A")) and run(cl.arreter(db, c["id"], "A"))                 # une suspendue peut aussi être arrêtée
    # fin dépassée : relance refusée sans nouvelle fin, acceptée avec
    vieille = run(cl.creer(db, _prop(debut="2020-01-01T08:00", fin="2020-01-02T08:00"), "phrase", "Admin"))
    with pytest.raises(ValueError):
        run(cl.relancer(db, vieille["id"], "Admin"))
    nouvelle_fin = cl.texte_date(cl.maintenant() + timedelta(days=2))
    assert cl.est_active(run(cl.relancer(db, vieille["id"], "Admin", fin=nouvelle_fin)))
    with pytest.raises(ValueError):
        run(cl.relancer(db, vieille["id"], "Admin"))                                 # déjà active
    with pytest.raises(ValueError):
        run(cl.relancer(db, c["id"], "A", fin="pas une date"))                       # date illisible : refusée


def test_modifier_garde_nature_etat_et_phrase(db):
    c = run(cl.creer(db, _prop(), "ma phrase d'origine", "Admin"))
    run(cl.suspendre(db, c["id"], "Admin"))
    m = run(cl.modifier(db, c["id"], {"instruction": "  Nouveau   texte ", "fin": cl.texte_date(cl.maintenant() + timedelta(days=3)), "nature": "masse", "statut": "active"}, "Sup"))
    assert m["instruction"] == "Nouveau texte" and m["resume"] == "Nouveau texte" and m["modifiee_par"] == "Sup"
    assert m["statut"] == "suspendue" and m["nature"] == "reponse" and m["texte"] == "ma phrase d'origine"     # état, nature et phrase d'origine ne changent pas
    with pytest.raises(ValueError):
        run(cl.modifier(db, c["id"], {"instruction": "   "}, "Sup"))
    with pytest.raises(ValueError):
        run(cl.modifier(db, c["id"], {"debut": "2026-12-12T10:00", "fin": "2026-12-12T09:00"}, "Sup"))


def test_modifier_un_blocage_exige_le_creneau(db):
    c = run(cl.creer(db, _prop(nature="blocage", creneau_debut="12:00", creneau_fin="13:00"), "p", "Admin"))
    assert run(cl.modifier(db, c["id"], {"creneau_debut": "11:00", "creneau_fin": "14:00"}, "A"))["creneau_debut"] == "11:00"
    with pytest.raises(ValueError):
        run(cl.modifier(db, c["id"], {"creneau_debut": "15:00", "creneau_fin": "14:00"}, "A"))


def _app(db, role="admin"):
    import routes.consignes_liluvine as rc
    app = FastAPI(); api = APIRouter(prefix="/api")

    async def user():
        return {"email": "admin@sawali.test", "role": role, "full_name": "Administrateur SAWALI"}
    rc.setup_consignes_liluvine_routes(db=db, api=api, get_current_user=user)
    app.include_router(api)
    return TestClient(app)


def test_routes_suspendre_modifier_relancer(db):
    c = _app(db)
    cid = run(cl.creer(db, _prop(), "phrase", "Admin"))["id"]
    r = c.post(f"/api/admin/liluvine-consignes/{cid}/suspendre"); assert r.status_code == 200 and r.json()["consigne"]["statut"] == "suspendue"
    assert c.post(f"/api/admin/liluvine-consignes/{cid}/suspendre").status_code == 409
    assert c.put(f"/api/admin/liluvine-consignes/{cid}", json={"instruction": "Autre texte"}).json()["consigne"]["instruction"] == "Autre texte"
    assert c.put(f"/api/admin/liluvine-consignes/{cid}", json={"instruction": ""}).status_code == 422
    r = c.post(f"/api/admin/liluvine-consignes/{cid}/relancer", json={}); assert r.status_code == 200 and r.json()["consigne"]["active_maintenant"] is True
    assert c.post("/api/admin/liluvine-consignes/inconnu/suspendre").status_code == 404
    assert c.post("/api/admin/liluvine-consignes/inconnu/relancer", json={}).status_code == 404
    assert c.put("/api/admin/liluvine-consignes/inconnu", json={"instruction": "x"}).status_code == 404
    assert _app(db, "client").post(f"/api/admin/liluvine-consignes/{cid}/suspendre").status_code == 403


def test_consignes_placees_en_dernier_avec_rappel():
    """Lot 538 — le bloc des consignes est déplacé à la FIN du prompt (une seule fois) et suivi du rappel de priorité ; sans bloc, rien ne change."""
    bloc = cl.bloc_prompt([{"nature": "reponse", "statut": "active", "instruction": "Réponds seulement : bon week-end", "debut": "2000-01-01T00:00", "fin": "2999-01-01T00:00"}])
    assert bloc
    sys_text = "BASE" + bloc + "\n\n[Mode WhatsApp] ...\nCONTEXTE ET BASE DE CONNAISSANCES"
    final = cl.placer_en_dernier(sys_text, bloc)
    assert final.count(bloc) == 1 and final.index(bloc) > final.index("CONTEXTE ET BASE DE CONNAISSANCES")
    assert final.endswith(cl.RAPPEL_FINAL) and "l'emportent sur TOUTES" in final
    assert cl.placer_en_dernier(sys_text, "") == sys_text
    # chemin « client » : un prompt réglé dans les Paramètres avait remplacé la consigne ; elle est de nouveau ajoutée à la fin
    sans = "PROMPT CLIENT À JOUR\n\n[Mode WhatsApp] ..."
    assert cl.placer_en_dernier(sans, bloc).endswith(cl.RAPPEL_FINAL) and bloc in cl.placer_en_dernier(sans, bloc)
