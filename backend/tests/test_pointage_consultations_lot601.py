# Lot 601 — pointages des consultations : logique pure et parcours complet (base simulée, fausse IA, fausse base du client, aucun réseau).
import io
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("JWT_SECRET", "secret-de-test")

from fastapi import APIRouter, FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from mongomock_motor import AsyncMongoMockClient  # noqa: E402
from PIL import Image  # noqa: E402

import pointage_consultations as P  # noqa: E402
from routes.loois_sql_distant import verifier  # noqa: E402
from routes.pointage_consultations import setup_pointage_consultations_routes  # noqa: E402


def recu(ref, date="2026-12-15", dossier="117912", montant=5000, assure=5000):
    return {"reference": ref, "date": date, "dossier": dossier, "montant": montant, "part_assure": assure, "part_assureur": 0}


def test_lecture_de_l_ia_et_numeros():
    lu = P.lire_reponse_ia('```json\n{"medecin":"x","date":"15/12/26","total_ecrit":"35","lignes":[{"patient":"a b","numero":"117 912","montant":"5 000"}]}\n```')
    assert lu["date"] == "2026-12-15" and lu["total_ecrit"] == 35
    l = P.nouvelle_ligne(1, 1, lu["lignes"][0])
    assert (l["dossier"], l["montant"], l["patient"]) == ("117912", 5000, "A B")
    assert P.separer_numero("R-2026 30889") == {"dossier": "", "reference_lue": "R-202630889"}
    assert P.nombre("") is None and P.date_iso("illisible") == ""


def test_requetes_en_lecture_seule_et_acceptees_par_les_controles():
    for sql in (P.sql_dossiers(["117912", "x'; DROP"]), P.sql_patients(["4"]), P.sql_recus_des_dossiers(["117912"]), P.sql_recus_par_reference(["R-202600043", "R-'x"])):
        ok, nature, raison = verifier(sql)
        assert ok and nature == "SELECT", raison
        assert "DROP" not in sql and "R-'x" not in sql
    assert [len(p) for p in P.paquets([str(i) for i in range(70)] + ["1"])] == [30, 30, 10]


def test_rapprochement():
    ligne = P.nouvelle_ligne(1, 1, {"patient": "Coulibaly Ahmed", "numero": "117912", "montant": 5000})
    assert P.rapprocher(dict(ligne), [recu("R-1")], True, "COULIBALI AHMED", "2026-12-15")["verdict"] == "trouve"
    # Nom sans rapport : le numéro a sans doute été mal lu.
    r = P.rapprocher(dict(ligne), [recu("R-1")], True, "OUEDRAOGO RAMATA", "2026-12-15")
    assert r["verdict"] == "a_verifier" and r["remarques"]
    deux = P.rapprocher(dict(ligne), [recu("R-1"), recu("R-2")], True, "COULIBALY AHMED", "2026-12-15")
    assert deux["verdict"] == "plusieurs" and deux["reference"] == ""
    # La date de la page départage.
    assert P.rapprocher(dict(ligne), [recu("R-1", date="2026-11-01"), recu("R-2")], True, "", "2026-12-15")["reference"] == "R-2"
    assert P.rapprocher(dict(ligne), [recu("R-1", montant=8000, assure=8000)], True, "", "")["remarques"] == ["montant différent"]
    assert P.rapprocher(dict(ligne), [], True, "", "")["verdict"] == "sans_recu"
    assert P.rapprocher(dict(ligne), [], False, "", "")["verdict"] == "dossier_inconnu"


def test_parcours_complet():
    ia = json.dumps({"medecin": "Dr Test", "date": "15/12/2026", "lignes": [
        {"patient": "Coulibaly Ahmed", "numero": "117912", "montant": 5000}, {"patient": "Inconnu X", "numero": "999999"}]})
    requetes = []

    async def lire_image(_b64):
        return ia

    async def interroger(client, sql, _auteur):
        requetes.append((client, sql))
        if "[DOSSIER EXAMEN]" in sql:
            return [["117912", "42"]]
        if "[Patient]" in sql:
            return [["42", "COULIBALY", "Ahmed"]]
        return [["R-202600043", "20261215101500000", "117912", "5000", "5000", "0"]]

    db = AsyncMongoMockClient()["essai"]
    app, api = FastAPI(), APIRouter(prefix="/api")
    utilisateur = {"role": "admin", "email": "a@b.c"}
    setup_pointage_consultations_routes(db=db, api=api, get_current_user=lambda: utilisateur, lire_image=lire_image, interroger=interroger)
    app.include_router(api)

    photo = io.BytesIO()
    Image.new("RGB", (60, 40), "white").save(photo, "JPEG")
    base = "/api/admin/pointage-consultations"
    with TestClient(app) as c:
        def attendre(ident):
            for _ in range(100):
                d = c.get(f"{base}/{ident}").json()
                if d["etat"] not in ("lecture", "recherche"):
                    return d
                time.sleep(0.05)
            raise AssertionError("travail jamais fini")

        assert c.post(base, files=[("photos", ("n.txt", b"pas une image", "text/plain"))]).status_code == 422
        ident = c.post(base, files=[("photos", ("p.jpg", photo.getvalue(), "image/jpeg"))]).json()["id"]
        d = attendre(ident)
        assert d["etat"] == "pret" and [l["dossier"] for l in d["lignes"]] == ["117912", "999999"]
        assert c.post(f"{base}/{ident}/rechercher", json={"client": "cmc"}).status_code == 200
        d = attendre(ident)
        a, b = d["lignes"]
        assert (a["verdict"], a["reference"], a["montant_recu"], a["patient_biolog"]) == ("trouve", "R-202600043", 5000, "COULIBALY AHMED")
        assert b["verdict"] == "dossier_inconnu" and all(cl == "CMC" for cl, _ in requetes)
        # Une ligne non modifiée garde son reçu ; une ligne corrigée repart à vide.
        b["dossier"] = "117913"
        d = c.put(f"{base}/{ident}/lignes", json={"lignes": [a, b]}).json()
        assert d["lignes"][0]["reference"] == "R-202600043" and d["lignes"][1]["verdict"] == ""
        assert c.put(f"{base}/{ident}/lignes/{a['id']}/recu", json={"reference": "R-999"}).status_code == 404
        assert c.get(base).json()["lectures"][0]["trouves"] == 1
        utilisateur["role"] = "client"
        assert c.get(base).status_code == 403
        utilisateur["role"] = "admin"
        assert c.delete(f"{base}/{ident}").status_code == 200 and c.get(f"{base}/{ident}").status_code == 404
