# Lot 722 — inventaire par photos WhatsApp : fusion des lectures, accès réservé aux numéros autorisés, JSON complété (aucun réseau).
import asyncio
import io
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi import APIRouter, FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from mongomock_motor import AsyncMongoMockClient  # noqa: E402
from PIL import Image  # noqa: E402

import inventaire_wa as I  # noqa: E402
from routes import inventaire_wa as R  # noqa: E402

JSON = {"REQ_DétailInventaire": [
    {"Chrono": n, "Libellé": nom, "Mesure": "B/1", "IMagasin": 0, "ISalle": 0, "Peremption1": " ", "StockAvant_SV": 1, "StockAvant_MG": 0, "Diff": 0}
    for n, nom in ((1, "ALPHA 500"), (2, "BETA SIROP"), (3, "GAMMA GEL"))]}


def _l(n, nom, mag=None, sv=None, per=None):
    return {"n_ordre": n, "libelle": nom, "inv_mag": mag, "inv_sv": sv, "peremption": per}


def test_fusion_salle_puis_magasin_et_desaccord():
    photos = [{"nom": "photo 1", "pages": [{"lignes": [_l(1, "ALPHA 500", sv=4, per="12/27"), _l(2, "BETA SIROP", sv=2)]}]},
              {"nom": "photo 2", "pages": [{"lignes": [_l(1, "ALPHA 500", mag=10, per="06/27"), _l(2, "BETA SIROP", sv=3)]}]}]
    r = I.assembler(json.dumps(JSON).encode(), photos, "InventaireSélectionné_WDD_INV001.json")
    lignes = {l["Chrono"]: l for l in json.loads(r["json"])["REQ_DétailInventaire"]}
    assert (lignes[1]["ISalle"], lignes[1]["IMagasin"], lignes[1]["Peremption1"]) == (4, 10, "20270601")
    assert lignes[2]["ISalle"] == 3 and lignes[3]["ISalle"] == 0
    assert r["comptees"] == 2 and r["restants"] == [3] and "deux photos différentes" in r["compte_rendu"]
    assert I.plages([1, 2, 3, 7]) == "1 à 3, 7"


def test_circuit_whatsapp(tmp_path):
    textes = []

    async def dire(to, texte):
        textes.append((to, texte))

    async def lire(images, nom):
        return [{"lignes": [_l(1, "ALPHA 500", sv=5), _l(2, "BETA SIROP")]}], {"erreurs_pages": []}

    db = AsyncMongoMockClient()["essai"]
    app, api = FastAPI(), APIRouter(prefix="/api")
    R.setup_inventaire_wa_routes(db=db, api=api, get_current_user=lambda: {"role": "admin", "email": "a@b.c"}, wa_send_text=dire, lire_pages=lire)

    @api.post("/essai/{numero}")
    async def recevoir(numero: str, texte: str = ""):
        if texte:
            return {"pris": await R.texte_recu(numero=numero, texte=texte)}
        return {"pris": await R.media_recu(numero=numero, chemin=str(tmp_path / "p.jpg"), mime="image/jpeg")}

    app.include_router(api)
    Image.new("RGB", (60, 80), "white").save(tmp_path / "p.jpg")
    with TestClient(app) as client:
        creation = client.post("/api/admin/inventaire-wa", data={"nom": "WDD fin 2026", "correspondants": "70000001 ; Awa"},
                               files={"fichier": ("InventaireSélectionné_WDD_INV001.json", io.BytesIO(json.dumps(JSON).encode()), "application/json")})
        assert creation.status_code == 201, creation.text
        cid = creation.json()["id"]
        assert client.post("/api/essai/22670000009").json() == {"pris": False}          # numéro non autorisé
        assert client.post("/api/essai/22670000001").json() == {"pris": True}
        for _ in range(100):
            d = client.get(f"/api/admin/inventaire-wa/{cid}").json()
            if d["photos"][0]["etat"] == "lue":
                break
            time.sleep(0.05)
        assert d["comptees"] == 1 and d["photos"][0]["nom"] == "Awa"
        assert any("Photo 1 lue" in t for _, t in textes)
        assert client.post("/api/essai/22670000001?texte=Etat").json() == {"pris": True}
        assert "1 lignes comptées sur 3" in textes[-1][1]
        complet = client.get(f"/api/admin/inventaire-wa/{cid}/fichier/json").json()
        assert complet["REQ_DétailInventaire"][0]["ISalle"] == 5
        # Lot 725 : la photo s'affiche en image, et seuls les messages d'inventaire sont retirés des relais
        pid = d["photos"][0]["id"]
        pages = client.get(f"/api/admin/inventaire-wa/{cid}/photos/{pid}/images").json()["pages"]
        assert len(pages) == 1 and pages[0].startswith("data:image/jpeg;base64,")
        for _ in range(2):                                   # lot 726 : vignette fabriquée puis relue
            v = client.get(f"/api/admin/inventaire-wa/{cid}/vignettes").json()["vignettes"]
            assert v[pid].startswith("data:image/jpeg;base64,")
        assert "vignette" not in client.get(f"/api/admin/inventaire-wa/{cid}").json()["photos"][0]
        from routes.inventaire_wa import message_d_inventaire as concerne
        essai = lambda **k: asyncio.run(concerne(**k))   # noqa: E731
        assert essai(numero="22670000001", mtype="image", mime="image/jpeg") and essai(numero="22670000001", mtype="text", texte="État ?")
        assert not essai(numero="22670000001", mtype="text", texte="Bonjour") and not essai(numero="22670000009", mtype="image", mime="image/jpeg")
        client.put(f"/api/admin/inventaire-wa/{cid}", json={"ouverte": False})
        assert client.post("/api/essai/22670000001").json() == {"pris": False}          # campagne close


def test_liste_magasin_sans_numero_completee_avec_la_salle():
    """Lot 727 : salle lue avec N° d'ordre, magasin lu sur une liste sans N° : les deux quantités sont reportées."""
    import inventaire_wa as I
    ligne = JSON["REQ_DétailInventaire"][0]
    salle = {"nom": "photo 1", "pages": [{"lignes": [{"n_ordre": ligne["Chrono"], "libelle": ligne["Libellé"], "inv_sv": 5}]}]}
    magasin = {"nom": "photo 2", "pages": [{"lignes": [{"n_ordre": None, "libelle": ligne["Libellé"] + " [B/1]", "inv_mag": 7}]}]}
    r = I.assembler(json.dumps(JSON).encode(), [salle, magasin], "InventaireSélectionné_WDD_INV001.json")
    fiche = json.loads(r["json"].decode("utf-8-sig"))["REQ_DétailInventaire"][0]
    assert fiche["ISalle"] == 5 and fiche["IMagasin"] == 7 and r["comptees"] == 1


def test_pages_lues_en_bas_de_feuille():
    """Lot 734 : le numéro imprimé en bas dit la page ; la liste magasin a sa propre pagination."""
    import inventaire_wa as I
    photos = [{"nom": "Awa", "etat": "lue"}, {"nom": "Awa", "etat": "echec"}, {"nom": "Ali", "etat": "lue"}]
    feuilles = [{"expediteur": "Awa", "pied": "MAGASIN (ALV 02)  2/117", "chronos": [2, 3], "sans_numero": False},
                {"expediteur": "Ali", "pied": "1/12", "chronos": [], "sans_numero": True},
                {"expediteur": "Ali", "pied": None, "chronos": [9], "sans_numero": False}]
    e = I.etat_des_pages(feuilles)
    assert (e["recues"], e["total"], e["liste"], e["magasin"], e["sans_numero_de_page"]) == (1, 117, "2", "1/12", 1)
    assert "Pages reçues (1 sur 117) : 2" in I.texte_des_pages(e)
    assert I.par_expediteur(photos, feuilles, avec_photos=False) == ["Awa : pages 2 ; 1 non lue(s)", "Ali : magasin 1/12 ; 1 sans numéro de page"]


def test_zone_comptee_donnee_par_le_titre():
    """Lot 728 : le titre dit la zone ; la page 2 sans titre reprend celle du même compteur ; sans zone précisée : magasin (lot 730)."""
    import inventaire_wa as I
    ligne = JSON["REQ_DétailInventaire"][0]
    lue = {"n_ordre": None, "libelle": ligne["Libellé"], "quantite": 7}
    titree = {"nom": "photo 1", "qui": "a", "pages": [{"titre": "Listing des produits Magasin / 2 JANVIER 2027", "lignes": []},
                                                       {"titre": None, "lignes": [dict(lue)]}]}
    fiche = lambda r: json.loads(r["json"].decode("utf-8-sig"))["REQ_DétailInventaire"][0]   # noqa: E731
    seule = {"nom": "photo 2", "qui": "b", "pages": [{"titre": None, "lignes": [dict(lue)]}]}
    r = I.assembler(json.dumps(JSON).encode(), [seule], "InventaireSélectionné_WDD_INV001.json")
    assert r["comptees"] == 1 and fiche(r)["IMagasin"] == 7 and fiche(r)["ISalle"] == 0
    page1 = {"nom": "photo 1", "qui": "a", "pages": [{"titre": "Listing des produits Salle de vente", "lignes": [dict(lue, quantite=3)]}]}
    r = I.assembler(json.dumps(JSON).encode(), [page1], "InventaireSélectionné_WDD_INV001.json")
    assert fiche(r)["ISalle"] == 3 and r["comptees"] == 1
    suite = {"nom": "photo 3", "qui": "a", "pages": [{"titre": None, "lignes": [dict(lue, quantite=4)]}]}
    r = I.assembler(json.dumps(JSON).encode(), [page1, suite], "InventaireSélectionné_WDD_INV001.json")
    assert fiche(r)["ISalle"] == 4 and titree


def test_recuperation_des_photos_manquantes(tmp_path):
    """Lot 732 : une photo reçue par SAWALI mais absente de l'inventaire est reprise une seule fois ; sans fichier, « à renvoyer »."""
    async def dire(to, texte):
        pass

    async def lire(images, nom):
        return [{"lignes": [_l(1, "ALPHA 500", sv=5)]}], {"erreurs_pages": []}

    db = AsyncMongoMockClient()["essai"]
    app, api = FastAPI(), APIRouter(prefix="/api")
    R.setup_inventaire_wa_routes(db=db, api=api, get_current_user=lambda: {"role": "admin", "email": "a@b.c"}, wa_send_text=dire,
                                 lire_pages=lire, upload_dir=tmp_path)
    app.include_router(api)
    Image.new("RGB", (60, 80), "white").save(tmp_path / "f1.jpg")
    with TestClient(app) as client:
        cid = client.post("/api/admin/inventaire-wa", data={"nom": "Essai", "correspondants": "70000001 ; Awa"},
                          files={"fichier": ("inv.json", json.dumps(JSON).encode(), "application/json")}).json()["id"]
        client.portal.call(db.files.insert_one, {"id": "f1", "stored_name": "f1.jpg"})
        base = {"direction": "inbound", "phone_digits": "22670000001", "message_type": "image", "media_mime_type": "image/jpeg"}
        client.portal.call(db.whatsapp_messages.insert_one, {**base, "media_id": "f1", "wa_message_id": "m1", "received_at": "2999-01-01T10:00:00+00:00"})
        client.portal.call(db.whatsapp_messages.insert_one, {**base, "wa_message_id": "m2", "received_at": "2999-01-01T11:00:00+00:00"})
        r = client.post(f"/api/admin/inventaire-wa/{cid}/recuperer").json()
        assert r["expediteurs"] == [{"nom": "Awa", "recus": 2, "deja": 0, "recuperees": 1, "illisibles": 1}]
        r = client.post(f"/api/admin/inventaire-wa/{cid}/recuperer").json()
        assert r["expediteurs"][0]["deja"] == 1 and r["recuperees"] == 0


def test_lecture_coupee_reprise_sans_message():
    """Lot 735 : une photo restée « recue » (redémarrage) est relue à la demande d'« état », sans accusé à l'expéditeur."""
    textes = []

    async def dire(to, texte):
        textes.append(texte)

    async def lire(images, nom):
        return [{"pied": "1/117", "lignes": [_l(1, "ALPHA 500", sv=5)]}], {"erreurs_pages": []}

    db = AsyncMongoMockClient()["essai"]
    app, api = FastAPI(), APIRouter(prefix="/api")
    R.setup_inventaire_wa_routes(db=db, api=api, get_current_user=lambda: {"role": "admin", "email": "a@b.c"}, wa_send_text=dire, lire_pages=lire)

    @api.post("/essai/etat")
    async def etat():
        return {"pris": await R.texte_recu(numero="22670000001", texte="état")}

    app.include_router(api)
    image = io.BytesIO()
    Image.new("RGB", (60, 80), "white").save(image, "JPEG")
    with TestClient(app) as client:
        cid = client.post("/api/admin/inventaire-wa", data={"nom": "Essai", "correspondants": "70000001 ; Awa"},
                          files={"fichier": ("inv.json", json.dumps(JSON).encode(), "application/json")}).json()["id"]
        client.portal.call(db.inventaire_wa_photos.insert_one, {"id": "p1", "campagne": cid, "rang": 1, "numero": "22670000001", "nom": "Awa",
                                                                "mime": "image/jpeg", "contenu": image.getvalue(), "etat": "recue"})
        client.post("/api/essai/etat")
        for _ in range(100):
            if client.portal.call(db.inventaire_wa_photos.find_one, {"id": "p1"})["etat"] == "lue":
                break
            time.sleep(0.05)
        assert client.portal.call(db.inventaire_wa_photos.find_one, {"id": "p1"})["etat"] == "lue"
        assert len(textes) == 1 and "1 photo(s) en cours de lecture" in textes[0]


def test_arrivee_notee_puis_rattrapee_et_rangee(tmp_path, monkeypatch):
    """Lot 736 : le serveur coupé après l'arrivée → la photo est retéléchargée une seule fois, rangée sur R2 avant lecture."""
    import storage
    ranges = []

    async def ranger(chemin, octets, mime):
        ranges.append(chemin)
        return chemin

    monkeypatch.setattr(storage, "config_r2", lambda: {"bucket": "x"})
    monkeypatch.setattr(storage, "aupload_bytes", ranger)
    Image.new("RGB", (60, 80), "white").save(tmp_path / "f.jpg")

    async def telecharger(media_id):
        return {"ok": True, "stored_name": "f.jpg", "mime_type": "image/jpeg"}

    async def dire(to, texte):
        pass

    async def lire(images, nom):
        assert ranges, "la page doit être rangée avant la lecture"
        return [{"pied": "1/117", "lignes": [_l(1, "ALPHA 500", sv=5)]}], {"erreurs_pages": []}

    db = AsyncMongoMockClient()["essai"]
    app, api = FastAPI(), APIRouter(prefix="/api")
    R.setup_inventaire_wa_routes(db=db, api=api, get_current_user=lambda: {"role": "admin", "email": "a@b.c"}, wa_send_text=dire,
                                 lire_pages=lire, upload_dir=tmp_path, telecharger_media=telecharger)
    corps = {"entry": [{"changes": [{"value": {"messages": [{"id": "m1", "from": "22670000001", "type": "image", "image": {"id": "med"}}]}}]}]}

    @api.post("/essai/arrivee")
    async def arrivee():
        await R.noter_arrivees(corps)

    app.include_router(api)
    with TestClient(app) as client:
        cid = client.post("/api/admin/inventaire-wa", data={"nom": "Essai", "correspondants": "70000001 ; Awa"},
                          files={"fichier": ("inv.json", json.dumps(JSON).encode(), "application/json")}).json()["id"]
        client.post("/api/essai/arrivee")
        client.portal.call(db.inventaire_wa_arrivees.update_one, {"_id": "m1"}, {"$set": {"recu_le": "2000-01-01T00:00:00+00:00"}})
        for _ in range(3):
            client.get(f"/api/admin/inventaire-wa/{cid}")
            time.sleep(0.2)
        assert client.portal.call(db.inventaire_wa_photos.count_documents, {"campagne": cid}) == 1
        assert ranges and ranges[0].startswith(f"inventaire-pages/sans-client/Essai-{cid[:6]}/001-Awa-")


def test_client_de_l_inventaire_et_dossier_des_pages():
    """Lot 737 : Client / Inventaire / Numéro, sans numéro de téléphone ni accents ; un client inconnu est refusé."""
    import inventaire_wa as I
    camp = {"id": "abcdef123456", "nom": "Fin d'exercice 2026 — Dépôt", "client": {"code": "WDD", "nom": "Pharmacie"}}
    assert I.chemin_page(camp, 7, "Jonathan", "0123456789", "jpg") == "inventaire-pages/WDD/Fin-d-exercice-2026-Depot-abcdef/007-Jonathan-012345.jpg"
    assert I.chemin_page({"id": "x", "nom": "A"}, 1, "", "1", "pdf").startswith("inventaire-pages/sans-client/")

    async def dire(to, texte):
        pass

    db = AsyncMongoMockClient()["essai"]
    app, api = FastAPI(), APIRouter(prefix="/api")
    R.setup_inventaire_wa_routes(db=db, api=api, get_current_user=lambda: {"role": "admin", "email": "a@b.c"}, wa_send_text=dire)
    app.include_router(api)
    with TestClient(app) as client:
        client.portal.call(db.users.insert_one, {"id": "u1", "client_code": "WDD", "company": "Pharmacie"})
        fichiers = {"fichier": ("inv.json", json.dumps(JSON).encode(), "application/json")}
        donnees = {"nom": "Essai", "correspondants": "70000001 ; Awa"}
        assert client.post("/api/admin/inventaire-wa", data={**donnees, "client_id": "nul"}, files=fichiers).status_code == 400
        cree = client.post("/api/admin/inventaire-wa", data=donnees, files=fichiers).json()
        assert cree["client"] is None
        r = client.put(f"/api/admin/inventaire-wa/{cree['id']}", json={"client_id": "u1"})
        assert r.status_code == 200 and r.json()["client"]["code"] == "WDD"


def test_image_reprise_sans_redessin_et_doublon_ecarte():
    """Lot 739 : la photo sort du PDF sans rendu à 200 points ; une arrivée traitée deux fois ne donne qu'une photo."""
    import ocr_pointage as O
    sortie = io.BytesIO()
    Image.new("RGB", (1200, 1600), "white").save(sortie, "JPEG")
    pdf, mime = O.photos_en_pdf([sortie.getvalue()]), "application/pdf"
    images = R.images_legeres(pdf, mime)
    assert len(images) == 1 and max(Image.open(io.BytesIO(images[0])).size) <= 1600

    async def dire(to, texte):
        pass

    async def lire(images, nom):
        return [{"pied": "1/117", "lignes": [_l(1, "ALPHA 500", sv=5)]}], {"erreurs_pages": []}

    db = AsyncMongoMockClient()["essai"]
    app, api = FastAPI(), APIRouter(prefix="/api")
    R.setup_inventaire_wa_routes(db=db, api=api, get_current_user=lambda: {"role": "admin", "email": "a@b.c"}, wa_send_text=dire, lire_pages=lire)
    app.include_router(api)
    with TestClient(app) as client:
        cid = client.post("/api/admin/inventaire-wa", data={"nom": "Essai", "correspondants": "70000001 ; Awa"},
                          files={"fichier": ("inv.json", json.dumps(JSON).encode(), "application/json")}).json()["id"]
        for i in (1, 2):
            client.portal.call(db.inventaire_wa_photos.insert_one, {"id": f"p{i}", "campagne": cid, "rang": i, "numero": "22670000001", "nom": "Awa",
                                                                    "mime": mime, "contenu": pdf, "etat": "lue", "pages": [], "wa_msg_id": "m1"})
        client.get(f"/api/admin/inventaire-wa/{cid}")
        assert client.portal.call(db.inventaire_wa_photos.count_documents, {"campagne": cid, "ecartee": True}) == 1
        assert len(client.get(f"/api/admin/inventaire-wa/{cid}/vignettes").json()["vignettes"]) == 2


def test_limite_du_compte_ia_reconnue():
    """Lot 742 : le refus pour limite de dépense est distingué d'une photo illisible."""
    import inventaire_wa as I
    assert I.limite_du_compte_ia("API Anthropic 400 : You have reached your specified workspace API usage limits.")
    assert not I.limite_du_compte_ia("réponse de l'IA inexploitable")


def test_etat_nomme_les_pages_manquantes():
    """Lot 745 : « état » nomme les pages non reçues, liste principale et magasin."""
    import inventaire_wa as I
    feuilles = [{"pied": "1/4", "chronos": [1], "sans_numero": False}, {"pied": "3/4", "chronos": [9], "sans_numero": False},
                {"pied": "2/3", "chronos": [], "sans_numero": True}]
    texte = I.texte_des_pages(I.etat_des_pages(feuilles))
    assert "Pages manquantes : 2, 4" in texte and "Magasin, pages manquantes : 1, 3" in texte
