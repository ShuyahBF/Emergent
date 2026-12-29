# Lot 663 — pastille de Liluvine : logo seul sans avatar valable, avatar posé par-dessus sinon ; la copie de l'avatar survit à la perte du fichier.
import asyncio
import io

from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient
from mongomock_motor import AsyncMongoMockClient
from PIL import Image

import pastille_liluvine as pl
from routes.pastille_liluvine import LOGO, setup_pastille_liluvine_routes


def _image(couleur, format_="PNG", cote=300):
    s = io.BytesIO(); Image.new("RGB", (cote, cote // 2), couleur).save(s, format_); return s.getvalue()


def test_adresse_d_un_fichier_de_sawali_seulement():
    assert pl.identifiant_fichier("https://sawalismartsystems.com/api/files/7c1c6ab0-4f2a-43b2-8149-76ce6ae42d32.bmp") == "7c1c6ab0-4f2a-43b2-8149-76ce6ae42d32"
    assert pl.identifiant_fichier("/api/files/abcdef12") == "abcdef12"
    assert pl.identifiant_fichier("https://exemple.org/avatar.png") is None and pl.identifiant_fichier("") is None
    assert pl.identifiant_fichier("https://exemple.org/api/files/../../etc/passwd") is None


def test_avatar_verifie_et_normalise():
    assert pl.lire_avatar(None) is None and pl.lire_avatar(b"pas une image") is None
    assert pl.lire_avatar(b"<svg xmlns='http://www.w3.org/2000/svg'/>") is None            # une image vectorielle n'est pas acceptée
    for format_ in ("PNG", "JPEG", "BMP"):
        image = Image.open(io.BytesIO(pl.lire_avatar(_image("red", format_))))
        assert image.format == "PNG" and image.size == (pl.AVATAR_COTE, pl.AVATAR_COTE)   # carré, réduit, en PNG


def test_fusion_logo_seul_ou_avatar_decale():
    logo = LOGO.read_bytes()
    seul = Image.open(io.BytesIO(pl.fusionner(logo, None, 192)))
    deux = Image.open(io.BytesIO(pl.fusionner(logo, pl.lire_avatar(_image((255, 0, 0))), 192))).convert("RGBA")
    assert seul.size == deux.size == (192, 192) and pl.taille_permise(1234) == pl.TAILLE_DEFAUT and pl.taille_permise("96") == 96
    # l'avatar (rouge) est en bas à droite ; le coin en haut à gauche reste celui du logo, donc visible
    assert deux.getpixel((154, 154))[:3] == (255, 0, 0)
    haut_gauche = deux.crop((0, 0, 80, 80))
    assert all(p[:3] != (255, 0, 0) for p in haut_gauche.getdata())
    assert any(p[3] > 0 for p in haut_gauche.getdata())                                    # le logo y est dessiné
    assert pl.fusionner(logo, b"abime", 96) == pl.fusionner(logo, None, 96)                # avatar illisible : le logo seul


def test_routes_repli_copie_gardee_et_droits():
    db = AsyncMongoMockClient()["essai"]
    fichiers = {"aaaaaaaa1": _image("blue")}
    app, api = FastAPI(), APIRouter(prefix="/api")
    utilisateur = {"role": "admin"}

    async def lire(identifiant):
        return fichiers.get(identifiant)
    setup_pastille_liluvine_routes(db=db, api=api, get_current_user=lambda: utilisateur, lire_fichier=lire)
    app.include_router(api)
    regler = lambda adresse: asyncio.new_event_loop().run_until_complete(db.settings.update_one({"_id": "global"}, {"$set": {"liluvine_pro_avatar_url": adresse}}, upsert=True))  # noqa: E731
    with TestClient(app) as c:
        logo_seul = c.get("/api/liluvine/pastille.png?taille=96")
        assert logo_seul.status_code == 200 and logo_seul.headers["content-type"] == "image/png" and "max-age" in logo_seul.headers["cache-control"]
        assert c.post("/api/admin/liluvine-pastille/actualiser").json()["etat"] == "aucun"
        regler("https://sawalismartsystems.com/api/files/aaaaaaaa1.png")
        r = c.post("/api/admin/liluvine-pastille/actualiser").json()
        assert r["etat"] == "valide" and r["avatar_utilise"] is True
        avec = c.get("/api/liluvine/pastille.png?taille=96")
        assert avec.content != logo_seul.content and avec.headers["etag"] != logo_seul.headers["etag"]
        # le fichier d'origine disparaît : la copie gardée en base sert toujours
        fichiers.clear()
        assert c.post("/api/admin/liluvine-pastille/actualiser").json()["etat"] == "valide"
        assert c.get("/api/liluvine/pastille.png?taille=96").content == avec.content
        # autre adresse introuvable, adresse extérieure, fichier qui n'est pas une image : logo seul, avec la raison
        regler("https://sawalismartsystems.com/api/files/bbbbbbbb2.png")
        assert c.post("/api/admin/liluvine-pastille/actualiser").json()["etat"] == "absent"
        assert c.get("/api/liluvine/pastille.png?taille=96").content == logo_seul.content
        regler("https://exemple.org/a.png")
        assert c.post("/api/admin/liluvine-pastille/actualiser").json()["etat"] == "externe"
        fichiers["cccccccc3"] = b"pas une image"; regler("/api/files/cccccccc3")
        assert c.post("/api/admin/liluvine-pastille/actualiser").json()["etat"] == "invalide"
        utilisateur["role"] = "client"
        assert c.get("/api/admin/liluvine-pastille").status_code == 403 and c.post("/api/admin/liluvine-pastille/actualiser").status_code == 403
        assert c.get("/api/liluvine/pastille.png").status_code == 200                       # l'image, elle, est publique
