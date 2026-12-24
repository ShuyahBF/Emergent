# Lot 602 — correspondants autorisés : numéro mal lu retrouvé par le nom, motifs, PDF, photos reçues sur WhatsApp et par le lien (aucun réseau).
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
from routes import pointage_correspondants as C  # noqa: E402
from routes.pointage_consultations import setup_pointage_consultations_routes  # noqa: E402


def test_variantes_identite_et_motifs():
    v = P.variantes("117912")
    assert "117942" in v and "117192" in v and "117912" not in v and not any(x.startswith("0") for x in v)
    assert P.meme_identite("Coulibali Ahmed", "COULIBALY AHMED")
    assert not P.meme_identite("Coulibaly Ahmed", "COULIBALY AWA") and not P.meme_identite("Ahmed", "COULIBALY AHMED")
    assert P.motif({"verdict": "dossier_inconnu"}) == "N° de patient introuvable dans Biolog"
    assert P.motif({"verdict": "trouve"}) == "" and "R-9" in P.motif({"verdict": "sans_recu", "reference_lue": "R-9"})


def test_parcours_whatsapp_puis_lien(tmp_path):
    # La page porte un numéro mal lu (117942 au lieu de 117912) : le nom permet de le retrouver.
    ia = json.dumps({"medecin": "Dr Test", "date": "15/12/2026", "lignes": [
        {"patient": "Coulibaly Ahmed", "numero": "117942", "montant": 5000}, {"patient": "Inconnu Total", "numero": "999999"}]})
    textes, documents, codes = [], [], []

    async def lire_image(_b64):
        return ia

    async def interroger(_client, sql, _auteur):
        if "[DOSSIER EXAMEN]" in sql:
            return [["117912", "42"]] if "117912" in sql else []
        if "[Patient]" in sql:
            return [["42", "COULIBALY", "Ahmed"]]
        return [["R-202600043", "20261215101500000", "117912", "5000", "5000", "0", "42"]] if "[Matricule] IN" in sql and "'42'" in sql else []

    async def texte(to, t):
        textes.append((to, t))

    async def media(to, kind, **kw):
        documents.append((to, kind, kw))
        return {"ok": True}

    async def envoyer_code(numero, code):
        codes.append((numero, code))
        return True

    db = AsyncMongoMockClient()["essai"]
    app, api = FastAPI(), APIRouter(prefix="/api")
    admin = lambda: {"role": "admin", "email": "a@b.c"}
    setup_pointage_consultations_routes(db=db, api=api, get_current_user=admin, lire_image=lire_image, interroger=interroger)
    C.setup_pointage_correspondants_routes(db=db, api=api, get_current_user=admin, wa_send_text=texte, wa_send_media=media, envoyer_code=envoyer_code, attente_s=0.2)
    app.include_router(api)

    chemin = tmp_path / "p.jpg"
    Image.new("RGB", (60, 40), "white").save(chemin, "JPEG")

    def attendre(condition):
        for _ in range(200):
            if condition():
                return
            time.sleep(0.05)
        raise AssertionError("travail jamais fini")

    with TestClient(app) as c:
        a = c.post("/api/admin/correspondants-pointages", json={"client": "cmc", "numeros": ["+226 70 11 22 33"], "duree_jours": 30}).json()
        assert a["client"] == "CMC" and a["numeros"] == ["22670112233"] and a["lien"].startswith("/pointage-recus/")

        def recevoir(numero):
            return c.portal.call(lambda: C.photo_recue(numero=numero, chemin=str(chemin), mime="image/jpeg"))

        assert recevoir("22699999999") is False and not textes                       # non autorisé : traitement habituel
        assert recevoir("22670112233") is True and recevoir("22670112233") is True   # deux pages : un seul envoi
        attendre(lambda: documents)
        to, kind, kw = documents[0]
        assert (to, kind) == ("+22670112233", "document") and len(textes) == 1 and "1 reçu(s)" not in textes[0][1]
        pdf = c.get(kw["public_url"].split("sawalismartsystems.com")[1])
        assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
        liste = c.get("/api/admin/pointage-consultations").json()["lectures"]
        assert len(liste) == 1 and liste[0]["lignes"] == 4
        lignes = c.get(f"/api/admin/pointage-consultations/{liste[0]['id']}").json()["lignes"]
        assert lignes[0]["dossier"] == "117912" and lignes[0]["reference"] == "R-202600043" and lignes[0]["date_recu"] == "2026-12-15"
        assert lignes[0]["verdict"] == "a_verifier" and "117942" in lignes[0]["remarques"][0]
        assert lignes[1]["verdict"] == "dossier_inconnu"

        # Lien : un numéro non autorisé reçoit la même réponse mais aucun code.
        base = "/api/public/pointage-recus/" + a["lien"].rsplit("/", 1)[-1]
        assert c.get(base).json()["client"] == "CMC"
        assert c.post(f"{base}/code", json={"telephone": "22699999999"}).status_code == 200 and not codes
        assert c.post(f"{base}/code", json={"telephone": "70112233"}).status_code == 200
        attendre(lambda: codes)
        assert c.post(f"{base}/verification", json={"telephone": "70112233", "code": "000000x"}).status_code == 401
        s = c.post(f"{base}/verification", json={"telephone": "70112233", "code": codes[0][1]}).json()["session"]
        h = {"X-Pointage-Session": s}
        assert c.get(f"{base}/envois").status_code == 401
        ident = c.post(f"{base}/envois", headers=h, files=[("photos", ("p.jpg", chemin.read_bytes(), "image/jpeg"))]).json()["id"]
        attendre(lambda: len(documents) == 2)
        assert c.get(f"{base}/envois/{ident}/pdf", headers=h).content.startswith(b"%PDF")
        assert c.get(f"{base}/envois", headers=h).json()["envois"][0]["id"] in (ident, liste[0]["id"])
        # Lot 603 — le lien envoyé par Liluvine (seulement aux numéros autorisés), puis suivi et renvoi.
        url = f"/api/admin/correspondants-pointages/{a['id']}/messages"
        assert c.post(url, json={"numeros": ["22699999999"]}).status_code == 422
        assert c.post(url, json={"numeros": ["22670112233"], "texte": "sans lien"}).status_code == 422
        avant = len(textes)
        assert c.post(url, json={"numeros": ["22670112233"]}).json() == {"nb": 1, "bloques": 0}
        attendre(lambda: len(textes) > avant)
        assert "/pointage-recus/" in textes[-1][1] and "CMC" in textes[-1][1]
        suivi = lambda: c.get("/api/admin/correspondants-pointages-messages").json()["messages"]
        attendre(lambda: suivi()[0]["etat"] != "en_cours")
        # Lot 605.1 : le code déjà utilisé reste montré jusqu'à son expiration, avec la mention « utilisé ».
        envoyes = [l for l in c.get("/api/admin/correspondants-pointages-journal").json()["lignes"] if l["evenement"] == "code_envoye"]
        assert envoyes and all(l["code"] and l["code_etat"] == "utilisé" and "code_id" not in l for l in envoyes)
        j = c.get("/api/admin/correspondants-pointages-journal").json()
        vus = {l["evenement"] for l in j["lignes"]}
        assert {"lien_envoye", "lien_ouvert", "code_refuse_numero_non_autorise", "code_envoye", "code_refuse", "connexion", "photos_lien",
                "photos_whatsapp", "pdf_envoye", "pdf_telecharge"} <= vus, vus
        # Lot 613 — refaire : relecture chez le client puis renvoi du PDF au même numéro, sans photo.
        avant = len(documents)
        refaire = f"/api/admin/pointage-consultations/{liste[0]['id']}/refaire"
        assert c.post(refaire).json() == {"etat": "recherche", "renvoi": True}
        attendre(lambda: len(documents) > avant)
        assert documents[-1][0] == "+22670112233"
        # Blocage du numéro : session fermée, photos WhatsApp ignorées, message non envoyé ; puis déblocage.
        assert c.post("/api/admin/correspondants-pointages-blocages", json={"nature": "numero", "valeur": "22670112233"}).status_code == 200
        assert c.get(f"{base}/envois", headers=h).status_code == 401 and recevoir("22670112233") is False
        assert c.post(url, json={"numeros": ["22670112233"]}).json()["bloques"] == 1 and suivi()[0]["etat"] == "bloque"
        bid = c.get("/api/admin/correspondants-pointages-journal").json()["blocages"][0]["id"]
        assert c.delete(f"/api/admin/correspondants-pointages-blocages/{bid}").status_code == 200
        # Révocation : le lien ne marche plus, les photos WhatsApp ne sont plus prises.
        assert c.post(f"/api/admin/correspondants-pointages/{a['id']}/revoquer").status_code == 200
        # Lot 613 — accès révoqué : la relecture se fait mais rien n'est renvoyé.
        avant = len(documents)
        assert c.post(refaire).status_code == 200
        attendre(lambda: "plus autorisé" in c.get(f"/api/admin/pointage-consultations/{liste[0]['id']}").json().get("erreur", ""))
        assert len(documents) == avant
        assert c.get(base).status_code == 410 and recevoir("22670112233") is False


def test_code_visible_par_l_administrateur_tant_qu_il_est_valable():
    """Lot 605 — le journal montre le code jusqu'à son expiration, même utilisé (usage unique) ; la base ne le garde pas en clair."""
    codes = []

    async def envoyer_code(numero, code):
        codes.append(code)
        return True

    async def rien(*_a, **_k):
        return {"ok": True}

    db = AsyncMongoMockClient()["essai"]
    app, api = FastAPI(), APIRouter(prefix="/api")
    utilisateur = {"role": "admin", "email": "a@b.c"}
    setup_pointage_consultations_routes(db=db, api=api, get_current_user=lambda: utilisateur)
    C.setup_pointage_correspondants_routes(db=db, api=api, get_current_user=lambda: utilisateur, wa_send_text=rien, wa_send_media=rien, envoyer_code=envoyer_code)
    app.include_router(api)
    url = "/api/admin/correspondants-pointages"
    with TestClient(app) as c:
        a = c.post(url, json={"client": "cmc", "numeros": ["+226 70 00 00 01"], "duree_jours": 30}).json()
        base = f"/api/public/pointage-recus/{a['lien'].rsplit('/', 1)[-1]}"
        assert c.post(f"{base}/code", json={"telephone": "22670000001"}).status_code == 200

        def ligne():
            for _ in range(100):
                trouve = [l for l in c.get(f"{url}-journal").json()["lignes"] if l["evenement"] == "code_envoye"]
                if trouve:
                    return trouve[0]
                time.sleep(0.05)
            raise AssertionError("code jamais journalisé")

        assert ligne()["code"] == codes[0] and "code_id" not in ligne()

        async def en_base():
            return [await db.pointage_recus_codes.find_one({}, {"_id": 0}), await db.pointage_recus_journal.find({}, {"_id": 0}).to_list(50)]

        assert codes[0] not in [str(v) for v in c.portal.call(en_base)[0].values()]
        assert all(codes[0] not in [str(v) for v in l.values()] for l in c.portal.call(en_base)[1])
        utilisateur["role"] = "client"
        assert c.get(f"{url}-journal").status_code == 403
        utilisateur["role"] = "admin"
        assert c.post(f"{base}/verification", json={"telephone": "22670000001", "code": codes[0]}).status_code == 200
        assert ligne()["code"] == codes[0] and ligne()["code_etat"] == "utilisé"
        assert c.post(f"{base}/verification", json={"telephone": "22670000001", "code": codes[0]}).status_code == 401      # pas deux fois

        async def vieillir():
            await db.pointage_recus_codes.update_many({}, {"$set": {"expire_le": "2000-01-01T00:00:00+00:00"}})

        c.portal.call(vieillir)
        assert "code" not in ligne() and ligne()["code_etat"] == "expiré"


def test_pdf_nomme_suivi_et_purge_du_journal():
    """Lot 606 — téléchargement sur téléphone avec nom daté, suivi dans le journal, montant lu reporté, purge."""
    codes = []

    async def envoyer_code(numero, code):
        codes.append(code)
        return True

    async def rien(*_a, **_k):
        return {"ok": True}

    async def lire_image(_b64):
        return json.dumps({"date": "15/12/2026", "lignes": [{"patient": "Essai Fictif", "numero": "454000", "montant": 5000}]})

    async def interroger(*_a):
        return []

    db = AsyncMongoMockClient()["essai"]
    app, api = FastAPI(), APIRouter(prefix="/api")
    admin = lambda: {"role": "admin", "email": "a@b.c"}
    setup_pointage_consultations_routes(db=db, api=api, get_current_user=admin, lire_image=lire_image, interroger=interroger)
    C.setup_pointage_correspondants_routes(db=db, api=api, get_current_user=admin, wa_send_text=rien, wa_send_media=rien, envoyer_code=envoyer_code)
    app.include_router(api)
    url = "/api/admin/correspondants-pointages"
    photo = io.BytesIO()
    Image.new("RGB", (60, 40), "white").save(photo, "JPEG")
    with TestClient(app) as c:
        def attendre(condition):
            for _ in range(200):
                if condition():
                    return
                time.sleep(0.05)
            raise AssertionError("travail jamais fini")

        a = c.post(url, json={"client": "cmc", "numeros": ["+226 70 00 00 02"], "duree_jours": 30}).json()
        base = f"/api/public/pointage-recus/{a['lien'].rsplit('/', 1)[-1]}"
        c.post(f"{base}/code", json={"telephone": "22670000002"})
        attendre(lambda: codes)
        h = {"X-Pointage-Session": c.post(f"{base}/verification", json={"telephone": "22670000002", "code": codes[0]}).json()["session"]}
        ident = c.post(f"{base}/envois", headers=h, files=[("photos", ("p.jpg", photo.getvalue(), "image/jpeg"))]).json()["id"]
        attendre(lambda: c.get(f"{base}/envois", headers=h).json()["envois"][0]["etat"] == "pret")
        journal = lambda: c.get(f"{url}-journal").json()["lignes"]
        ligne = next(l for l in journal() if l["evenement"] == "photos_lien")
        assert ligne["envoi"] == ident and ligne["pdf"]["pret"] and not ligne["pdf"]["telecharge_le"]
        r = c.post(f"{base}/envois/{ident}/pdf", headers=h).json()
        assert r["nom"].startswith("pointage-CMC-") and r["nom"].endswith(".pdf") and len(r["nom"].split("-")) == 5
        f = c.get(f"/api{r['chemin']}")
        assert f.status_code == 200 and f.content[:4] == b"%PDF" and f.headers["content-disposition"] == f'attachment; filename="{r["nom"]}"'
        assert c.get("/api/public/pointage-recus-fichier/faux/x.pdf").status_code == 404
        assert next(l for l in journal() if l["evenement"] == "photos_lien")["pdf"]["telecharge_le"]
        n = len(journal())
        assert c.delete(f"{url}-journal?jours=7").json()["effacees"] == 0
        assert c.delete(f"{url}-journal").json()["effacees"] >= n
        assert [l["evenement"] for l in journal()] == ["journal_purge"]
