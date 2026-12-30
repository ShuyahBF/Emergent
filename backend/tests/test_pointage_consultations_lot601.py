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
    for sql in (P.sql_dossiers(["117912", "x'; DROP"]), P.sql_patients(["4"]), P.sql_recus_des_patients(["117912"]), P.sql_recus_par_reference(["R-202600043", "R-'x"])):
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
        return [["R-202600043", "20261215101500000", "117912", "5000", "5000", "0", "42"]]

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


def test_numero_de_depart_et_numero_de_patient():
    """Lot 604 — « 55221 » avec le départ 455000 = 455221 ; les reçus se cherchent par « Matricule » (n° du patient)."""
    assert P.completer_numero("55221", "455000") == "455221" and P.completer_numero("454912", "455000") == "454912"
    assert P.completer_numero("998", "455000") == "454998" and P.numero_depart("départ 455 000") == "455000" and P.numero_depart("cmc") == ""
    ia = json.dumps({"date": "15/12/2026", "lignes": [{"patient": "Essai Fictif", "numero": "55221"}, {"patient": "Total Absent", "numero": "454000"}]})
    avis = []

    async def lire_image(_b64):
        return ia

    async def interroger(_client, sql, _auteur):
        if "[Patient]" in sql:
            return [["455221", "ESSAI", "Fictif"]] if "455221" in sql else []
        if "[DOSSIER EXAMEN]" in sql:
            return []
        if "TOP 5" in sql:
            return []
        return [["R-202600050", "20261215090000000", "5001", "3000", "3000", "0", "455221"]] if "[Matricule] IN" in sql and "'455221'" in sql else []

    async def texte(to, t):
        avis.append((to, t))

    db = AsyncMongoMockClient()["essai"]
    app, api = FastAPI(), APIRouter(prefix="/api")
    setup_pointage_consultations_routes(db=db, api=api, get_current_user=lambda: {"role": "admin", "phone": "+226 70 00 00 00"}, lire_image=lire_image,
                                        interroger=interroger, wa_send_text=texte)
    app.include_router(api)
    photo = io.BytesIO()
    Image.new("RGB", (60, 40), "white").save(photo, "JPEG")
    base = "/api/admin/pointage-consultations"
    with TestClient(app) as c:
        def attendre(ident, n):
            for _ in range(100):
                d = c.get(f"{base}/{ident}").json()
                if d["etat"] not in ("lecture", "recherche") and len(avis) >= n:
                    return d
                time.sleep(0.05)
            raise AssertionError("travail jamais fini")

        ident = c.post(base, files=[("photos", ("p.jpg", photo.getvalue(), "image/jpeg"))], data={"depart": "455000"}).json()["id"]
        attendre(ident, 1)
        assert c.post(f"{base}/{ident}/rechercher", json={"client": "cmc", "depart": "455000"}).status_code == 200
        d = attendre(ident, 2)
        a = d["lignes"][0]
        assert (a["dossier"], a["numero_type"], a["reference"], a["patient_biolog"]) == ("455221", "patient", "R-202600050", "ESSAI FICTIF"), a
        assert "complété" in a["remarques"][0] and d["avancement"] == 100
        h = c.get("/api/admin/pointage-traitements").json()["traitements"][0]
        assert (h["origine"], h["photos"], h["lignes"], h["trouves"], h["etat"]) == ("admin", 1, 2, 1, "termine") and h["duree_s"] >= 0
        assert "1 reçu(s)" in avis[-1][1] and avis[-1][0] == "+22670000000"


def test_numero_ecrit_est_le_matricule():
    """Lot 607 — le numéro écrit est « Matricule » : les reçus sont lus par cette colonne, jamais par « Dossier »."""
    sql = P.sql_recus_des_patients(["118000", "x'; DROP"])
    assert "[Matricule] IN ('118000')" in sql and "[Dossier] IN" not in sql
    assert "[Référence] LIKE 'R-%'" in sql and "[Référence] LIKE '%/%'" in sql and "[Caisse] =" not in sql
    verifier(sql)
    r = P.recu_de(["R-202600001", "20261215090000000", "357000", "5000", "5000", "0", " 118000 "])
    assert r["matricule"] == "118000" and r["dossier"] == "357000"
    # Lot 609 : une facture d'hospitalisation est retrouvée ET annoncée comme telle.
    ligne = P.nouvelle_ligne(1, 1, {"patient": "Essai Fictif", "numero": "118000", "montant": 5000})
    facture = P.recu_de(["0001/2026", "20261215090000000", "", "5000", "5000", "0", "118000", "FCT"])
    r = P.rapprocher(ligne, [facture], True, "ESSAI FICTIF", "")
    assert (r["reference"], r["nature"], r["verdict"]) == ("0001/2026", "facture", "trouve")
    # Lot 681 : facture avec Caisse = « NTC » ; son montant est la somme des deux parts.
    f = P.recu_de(["2697/2026", "20261230000000000", "468043", "420", "420", "126255", "262639", "NTC"])
    assert (f["nature"], f["montant"], f["part_assure"], f["part_assureur"]) == ("facture", 126675, 420, 126255)
    assert P.construire_pdf({"client": "CMC", "lignes": [r], "pages": []}, "").startswith(b"%PDF")


def test_pdf_par_client_et_periode():
    """Lot 611 — plusieurs envois relus dans VenteClinique puis réunis ; photo renvoyée comptée une seule fois ; période respectée."""
    lecture = {"v": json.dumps({"medecin": "Dr Essai", "date": "15/12/2026", "lignes": [{"patient": "Essai Fictif", "numero": "118000", "montant": 5000}]})}
    sqls = []

    async def lire_image(_b64):
        return lecture["v"]

    async def interroger(_client, sql, _auteur):
        sqls.append(sql)
        if "[Patient]" in sql:
            return [["118000", "ESSAI", "Fictif"]]
        if "[DOSSIER EXAMEN]" in sql:
            return []
        return [["R-202600001", "20261215090000000", "", "5000", "5000", "0", "118000", "NTC"]] if "[Matricule] IN" in sql else []

    db = AsyncMongoMockClient()["essai"]
    app, api = FastAPI(), APIRouter(prefix="/api")
    setup_pointage_consultations_routes(db=db, api=api, get_current_user=lambda: {"role": "admin", "email": "a@b.c"}, lire_image=lire_image, interroger=interroger)
    app.include_router(api)
    photo = io.BytesIO()
    Image.new("RGB", (60, 40), "white").save(photo, "JPEG")
    base = "/api/admin/pointage-consultations"
    with TestClient(app) as c:
        def attendre(url):
            for _ in range(200):
                d = c.get(url).json()
                if d["etat"] not in ("lecture", "recherche"):
                    return d
                time.sleep(0.05)
            raise AssertionError("travail jamais fini")

        for _ in range(2):                              # la même page envoyée deux fois
            ident = c.post(base, files=[("photos", ("p.jpg", photo.getvalue(), "image/jpeg"))]).json()["id"]
            attendre(f"{base}/{ident}")
            c.post(f"{base}/{ident}/rechercher", json={"client": "cmc"})
            attendre(f"{base}/{ident}")
        sqls.clear()
        corps = {"client": "cmc", "du": "2026-12-01", "au": "2026-12-31"}
        g = c.post("/api/admin/pointage-globaux", json=corps).json()
        assert g["lectures"] == 2
        g = attendre(f"/api/admin/pointage-globaux/{g['id']}")
        assert g["etat"] == "pret" and g["bilan"] == "1 ligne(s), 1 pièce(s) retrouvée(s), 1 doublon(s) écarté(s)"
        assert any("[Matricule] IN" in s for s in sqls)          # relu chez le client, pas repris de la mémoire
        r = c.get(f"/api/admin/pointage-globaux/{g['id']}/pdf")
        assert r.content.startswith(b"%PDF") and "pointages-CMC-2026-12-01-au-2026-12-31.pdf" in r.headers["content-disposition"]
        assert c.post("/api/admin/pointage-globaux", json={**corps, "du": "2027-01-01", "au": "2027-01-31"}).status_code == 404
        assert c.post("/api/admin/pointage-globaux", json={**corps, "au": "2026-11-01"}).status_code == 422


def test_nom_repris_du_fichier_patient():
    """Lot 614 — le numéro fait foi : le nom mal lu est remplacé ; sans rien pour recouper, la ligne reste à vérifier."""
    base = {"patient": "NOM MAL LU", "patient_lu": "NOM MAL LU", "patient_biolog": "ESSAI FICTIF", "numero_type": "patient", "reference": "R-1",
            "date_recu": "2026-12-15", "verdict": "a_verifier", "remarques": ["le nom ne correspond pas : vérifiez le numéro"]}
    l = {**base, "montant": 5000, "remarques": list(base["remarques"])}
    P.reprendre_identite(l, "2026-12-15")
    assert l["patient"] == "ESSAI FICTIF" and l["patient_lu"] == "NOM MAL LU" and l["verdict"] == "trouve" and not l["remarques"]
    l = {**base, "montant": None, "remarques": list(base["remarques"])}
    P.reprendre_identite(l, "2026-12-01")
    assert l["patient"] == "ESSAI FICTIF" and l["verdict"] == "a_verifier" and "confirmez le numéro" in l["remarques"][0]
    l = {**base, "numero_type": "dossier", "montant": 5000, "remarques": list(base["remarques"])}
    P.reprendre_identite(l, "2026-12-15")
    assert l["patient"] == "NOM MAL LU" and l["verdict"] == "a_verifier"      # pas un n° de patient : le nom lu reste


def test_preuves_date_de_page_et_historique():
    """Lot 615 — photo archivée et numérotée, jointe au PDF ; date corrigée et tracée ; la preuve survit à la suppression de la lecture."""
    async def lire_image(_b64):
        return json.dumps({"medecin": "Dr Essai", "date": "15/12/2026", "lignes": [{"patient": "Essai Fictif", "numero": "118000", "montant": 5000}]})

    db = AsyncMongoMockClient()["essai"]
    app, api = FastAPI(), APIRouter(prefix="/api")
    setup_pointage_consultations_routes(db=db, api=api, get_current_user=lambda: {"role": "admin", "email": "a@b.c"}, lire_image=lire_image)
    app.include_router(api)
    photo = io.BytesIO()
    Image.new("RGB", (60, 40), "white").save(photo, "JPEG")
    base = "/api/admin/pointage-consultations"
    with TestClient(app) as c:
        ident = c.post(base, files=[("photos", ("p.jpg", photo.getvalue(), "image/jpeg"))]).json()["id"]
        for _ in range(200):
            d = c.get(f"{base}/{ident}").json()
            if d["etat"] != "lecture":
                break
            time.sleep(0.05)
        ref = d["pages"][0]["photo"]
        assert ref.startswith("PH-") and ref.endswith("-000001")
        assert [p["ref"] for p in c.get(f"{base}/{ident}/photos").json()["photos"]] == [ref]
        assert c.get(f"/api/admin/pointage-photos/{ref}").content[:2] == b"\xff\xd8"
        d = c.put(f"{base}/{ident}/pages/1", json={"date": "2026-07-20", "medecin": "dr essai"}).json()
        assert d["pages"][0]["date"] == "2026-07-20" and d["pages"][0]["photo"] == ref
        l = d["lignes"][0]
        c.put(f"{base}/{ident}/lignes", json={"lignes": [{"id": l["id"], "page": 1, "patient": l["patient"], "dossier": "118001", "montant": 6000}]})
        changes = [x for m in c.get(f"{base}/{ident}/historique").json()["modifications"] for x in m["details"]]
        vus = {(x["champ"], str(x["avant"]), str(x["apres"])) for x in changes}
        assert {("Date de la page", "2026-12-15", "2026-07-20"), ("ID patient / reçu", "118000", "118001"), ("Montant lu", "5000", "6000")} <= vus
        pdf = P.construire_pdf(d, "24/12/2026 10:00", photos={ref: {"octets": photo.getvalue(), "sha256": "ab" * 32, "le": "2026-12-24"}})
        assert b"/Image" in pdf                                                  # la photo est bien dans le PDF
        assert c.delete(f"{base}/{ident}").status_code == 200
        assert c.get(f"/api/admin/pointage-photos/{ref}").status_code == 200     # preuve conservée
        assert c.get(f"{base}/{ident}/historique").json()["modifications"][0]["action"] == "Suppression"


def test_recherche_du_patient_sur_la_ligne():
    """Lot 616 — par nom (fin mal orthographiée) puis par numéro : ligne rapprochée, enregistrée, historisée ; photo jointe une seule fois."""
    from routes.loois_sql_distant import verifier

    async def lire_image(_b64):
        return json.dumps({"medecin": "Dr Essai", "date": "15/12/2026", "lignes": [{"patient": "Essai Fictif", "numero": "118000", "montant": 5000}]})

    async def interroger(_client, sql, _auteur):
        if "[Nom] LIKE" in sql:
            return [["200", "AUTRE", "Exemple"], ["118001", "FICTIVY", "Essai"]]
        if "[Patient]" in sql:
            return [["118001", "FICTIVY", "Essai"]]
        return [["R-202600009", "20261215090000000", "", "5000", "5000", "0", "118001", "NTC"]]

    assert P.debuts_de_mots("Fictivi Essai") == ["FICT", "ESSA"]
    assert verifier(P.sql_patients_par_nom(["FICT", "ESSA"]))[0]            # accepté par le contrôle « Prudent »
    db = AsyncMongoMockClient()["essai"]
    app, api = FastAPI(), APIRouter(prefix="/api")
    setup_pointage_consultations_routes(db=db, api=api, get_current_user=lambda: {"role": "admin", "email": "a@b.c"}, lire_image=lire_image, interroger=interroger)
    app.include_router(api)
    photo = io.BytesIO()
    Image.new("RGB", (60, 40), "white").save(photo, "JPEG")
    base = "/api/admin/pointage-consultations"
    with TestClient(app) as c:
        ident = c.post(base, files=[("photos", ("p.jpg", photo.getvalue(), "image/jpeg"))]).json()["id"]
        for _ in range(200):
            d = c.get(f"{base}/{ident}").json()
            if d["etat"] != "lecture":
                break
            time.sleep(0.05)
        trouves = c.post(f"{base}/patients", json={"client": "cmc", "nom": "Fictivi Essai"}).json()["patients"]
        assert trouves[0] == {"numero": "118001", "nom": "FICTIVY ESSAI"}
        l = c.post(f"{base}/{ident}/lignes/{d['lignes'][0]['id']}/patient", json={"client": "cmc", "numero": "118001", "montant": 5000}).json()
        assert l["patient"] == "FICTIVY ESSAI" and l["reference"] == "R-202600009" and l["verdict"] == "trouve" and l["patient_lu"] == "ESSAI FICTIF"
        assert c.get(f"{base}/{ident}/historique").json()["modifications"][0]["action"] == "Recherche du patient"
        assert c.post(f"{base}/{ident}/pages/1/photo", files={"photo": ("p.jpg", photo.getvalue(), "image/jpeg")}).status_code == 409
        # Page lue avant l'archivage : on efface sa référence.
        c.portal.call(db.pointage_consultations.update_one, {"id": ident}, {"$set": {"pages.0.photo": ""}})
        assert c.post(f"{base}/{ident}/pages/1/photo", files={"photo": ("p.jpg", photo.getvalue(), "image/jpeg")}).json()["pages"][0]["photo"].startswith("PH-")


def test_verrouillage_et_cloture():
    """Lot 618 — une ligne verrouillée ne change plus (saisie, retrait, relecture) ; page clôturée seulement si tout est verrouillé."""
    async def lire_image(_b64):
        return json.dumps({"date": "15/12/2026", "lignes": [{"patient": "Essai Un", "numero": "118001"}, {"patient": "Essai Deux", "numero": "118002"}]})

    async def interroger(_client, sql, _auteur):
        if "[Patient]" in sql:
            return [["118001", "NOUVEAU", "Un"], ["118002", "NOUVEAU", "Deux"]]
        return []

    app, api = FastAPI(), APIRouter(prefix="/api")
    setup_pointage_consultations_routes(db=AsyncMongoMockClient()["essai"], api=api, get_current_user=lambda: {"role": "admin", "email": "a@b.c"}, lire_image=lire_image, interroger=interroger)
    app.include_router(api)
    photo = io.BytesIO()
    Image.new("RGB", (60, 40), "white").save(photo, "JPEG")
    base = "/api/admin/pointage-consultations"
    with TestClient(app) as c:
        def attendre():
            for _ in range(200):
                d = c.get(f"{base}/{ident}").json()
                if d["etat"] not in ("lecture", "recherche"):
                    return d
                time.sleep(0.05)
        ident = c.post(base, files=[("photos", ("p.jpg", photo.getvalue(), "image/jpeg"))]).json()["id"]
        un, deux = [l["id"] for l in attendre()["lignes"]]
        assert c.put(f"{base}/{ident}/pages/1/cloture", json={"cloturer": True}).status_code == 409
        assert c.put(f"{base}/{ident}/verrous", json={"ids": [un], "verrouiller": True}).json()["lignes"][0]["verrou"]["par"] == "a@b.c"
        d = c.put(f"{base}/{ident}/lignes", json={"lignes": [{"id": deux, "page": 1, "patient": "ESSAI DEUX", "dossier": "118002"}]}).json()
        assert [l["id"] for l in d["lignes"]] == [deux, un] and d["lignes"][1]["patient"] == "ESSAI UN"      # non retirée
        assert c.post(f"{base}/{ident}/lignes/{un}/patient", json={"client": "cmc", "numero": "118002"}).status_code == 409
        c.post(f"{base}/{ident}/rechercher", json={"client": "cmc"})
        noms = {l["id"]: l["patient"] for l in attendre()["lignes"]}
        assert noms == {un: "ESSAI UN", deux: "NOUVEAU DEUX"}                                                # la relecture l'ignore
        c.put(f"{base}/{ident}/verrous", json={"ids": [deux], "verrouiller": True})
        assert c.put(f"{base}/{ident}/pages/1/cloture", json={"cloturer": True}).json()["pages"][0]["close"]
        assert c.put(f"{base}/{ident}/verrous", json={"ids": [un], "verrouiller": False}).status_code == 409
        assert c.put(f"{base}/{ident}/pages/1", json={"date": "2026-12-16"}).status_code == 409
        assert c.delete(f"{base}/{ident}").status_code == 409
        assert "close" not in c.put(f"{base}/{ident}/pages/1/cloture", json={"cloturer": False}).json()["pages"][0]
        actions = {m["action"] for m in c.get(f"{base}/{ident}/historique").json()["modifications"]}
        assert {"Verrouillage", "Clôture de page", "Réouverture de page"} <= actions
