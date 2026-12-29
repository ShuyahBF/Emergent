# -*- coding: utf-8 -*-
"""
« Ma Télé » : afficher Pollen-i sur un téléviseur, en grand et au format de la télé.

La télé ouvre /tv une première fois et reçoit un code à 6 chiffres qui lui reste pour toujours :
il est gardé en base et n'est jamais attribué à une autre télé. L'élève le saisit une seule fois.
Le téléphone envoie ensuite à la télé de quoi réviser (planning, cours et leurs pages, évaluations) ;
la télé s'en sert toute seule, même téléphone éteint. Tout est effacé avec « Oublier » ou après 30 jours.
"""
import base64
import binascii
import hashlib
import hmac
import json
import re
import secrets
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import List, Optional

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

ALLUMEE_S = 15               # la télé interroge toutes les 2 secondes
GARDE_JOURS = 30             # sans nouvelles du téléphone, les révisions sont effacées
PAGES_MAX = 150              # photos de pages gardées pour une télé
DOSSIER_MAX = 1_500_000      # caractères
CLE_IMAGE = re.compile(r"^[A-Za-z0-9_-]{1,80}$")


class Code(BaseModel):
    code: str = Field(..., pattern=r"^\d{6}$")


class Dossier(BaseModel):
    dossier: dict
    images: List[str] = Field(default_factory=list, max_length=PAGES_MAX)    # les photos dont il a besoin


class Image(BaseModel):
    image: str = Field(..., max_length=900_000)                              # JPEG en base64


# ----- « Suivre mon téléphone » : la télé va sur la même page que le téléphone, avec son propre affichage -----
class Ou(BaseModel):
    """Des numéros et un filtre seulement : aucun contenu de l'écran du téléphone ne passe par ici."""
    ecran: str = Field(..., pattern=r"^(accueil|matieres|cours|pages|lecture|semaine|jour|evaluations|evaluation|progression|question|echeances|medicaments)$")
    matiere: int = 0
    page: int = 0
    photo: bool = False
    defile: int = Field(0, ge=0, le=1000)          # hauteur de défilement : 0 en haut, 1000 en bas
    jour: int = Field(1, ge=1, le=7)
    serie: int = 0
    question: int = 0
    corrigee: bool = False
    # Miroir du téléphone : colonne triée et sens, taille du texte lu, filtre de chapitre, échéances terminées
    tri: int = Field(0, ge=-1, le=5)
    sens: int = Field(0, ge=-1, le=1)
    taille: int = Field(18, ge=12, le=34)
    chapitre: str = Field("", max_length=80)
    terminees: bool = False


class Suivre(BaseModel):
    suivre: bool


ECRANS_MAX = 500             # télés suivies gardées en mémoire, jamais écrites en base


def empreinte(t: str) -> str:
    return hashlib.sha256(t.encode()).hexdigest()


def monter_tele(app: FastAPI, base) -> None:
    vues: dict = {}          # id -> dernier passage de la télé
    creations: dict = {}
    essais: dict = {}
    places: dict = {}        # id -> {"ou", "version"} : où en est le téléphone, en mémoire seulement

    def limiter(memoire: dict, cle: str, maxi: int, duree: int, message: str) -> None:
        recents = [t for t in memoire.get(cle, []) if time.time() - t < duree]
        if len(recents) >= maxi:
            raise HTTPException(429, message)
        memoire[cle] = recents + [time.time()]

    def allumee(id_: str) -> bool:
        return time.time() - vues.get(id_, 0) < ALLUMEE_S

    def bientot() -> datetime:
        return datetime.now(timezone.utc) + timedelta(days=GARDE_JOURS)

    async def de_la_tele(id_: str, x_jeton: Optional[str]) -> dict:
        t = await (await base()).lire_tele(id_)
        if not t or not hmac.compare_digest(t["jeton"], empreinte(x_jeton or "")):
            raise HTTPException(404, "Cette télé n'est pas connue.")
        return t

    async def du_telephone(id_: str, x_jeton: Optional[str]) -> tuple:
        compte = await app.state.compte_de(x_jeton)
        t = await (await base()).lire_tele(id_)
        if not t or compte["_id"] not in t["comptes"]:
            raise HTTPException(404, "La télé n'est plus reliée : saisissez son code.")
        return t, compte

    @app.get("/tv/confidentialite", response_class=HTMLResponse)
    async def page_confidentialite():
        """Page publique (français et anglais) : ce que la télé garde. Son adresse est donnée aux magasins d'applications."""
        return HTMLResponse((Path(__file__).parent / "tv_confidentialite.html").read_text(encoding="utf-8"))

    # Empreinte de la page télé : écrite dans la page servie ET rendue à chaque interrogation. Une télé restée ouverte
    # sur une ancienne page voit l'empreinte changer après un déploiement et se recharge toute seule.
    texte_page = (Path(__file__).parent / "tv.html").read_text(encoding="utf-8")
    empreinte_page = hashlib.sha256(texte_page.encode("utf-8")).hexdigest()[:12]

    @app.get("/tv", response_class=HTMLResponse)
    async def page():
        return HTMLResponse(texte_page.replace("__EMPREINTE_PAGE__", empreinte_page), headers={"Cache-Control": "no-store"})

    @app.post("/api/tv", status_code=201)
    async def nouvelle(requete: Request):
        """Première visite d'une télé : un code qui n'a jamais été donné."""
        ip = (requete.headers.get("x-forwarded-for") or (requete.client.host if requete.client else "?")).split(",")[-1].strip()
        limiter(creations, ip, 10, 3600, "Trop de demandes, réessayez plus tard.")
        depot = await base()
        for _ in range(20):
            code = "%06d" % secrets.randbelow(1_000_000)
            if await depot.chercher_tele(code):
                continue
            id_, jeton = secrets.token_urlsafe(12), secrets.token_urlsafe(24)
            await depot.ecrire_tele({"_id": id_, "code": code, "jeton": empreinte(jeton), "comptes": [], "cree_le": datetime.now(timezone.utc).isoformat()})
            return {"id": id_, "jeton": jeton, "code": code}
        raise HTTPException(503, "Aucun code libre pour le moment.")

    @app.get("/api/tv/mienne")
    async def mienne(x_jeton: Optional[str] = Header(None)):
        """La télé gardée dans le compte : retrouvée sur un nouveau téléphone, sans ressaisir le code."""
        compte = await app.state.compte_de(x_jeton)
        connue = compte.get("tele") or {}
        t = await (await base()).lire_tele(connue.get("id", "")) if connue else None
        if not t or compte["_id"] not in t["comptes"]:
            return {"id": "", "code": "", "allumee": False}
        return {"id": t["_id"], "code": t["code"], "allumee": allumee(t["_id"]), "suivre": bool(t.get("suivre"))}

    @app.get("/api/tv/{id_}")
    async def etat(id_: str, x_jeton: Optional[str] = Header(None)):
        """La télé demande s'il y a du nouveau (sans retransférer les révisions)."""
        t = await de_la_tele(id_, x_jeton)
        vues[id_] = time.time()
        place = places.get(id_, {}) if t.get("suivre") else {}
        return {"code": t["code"], "appaire": bool(t["comptes"]), "version": t.get("version", 0),
                "suivre": bool(t.get("suivre")), "ou": place.get("ou"), "ou_version": place.get("version", 0), "page": empreinte_page}

    @app.put("/api/tv/{id_}/suivre")
    async def suivre(id_: str, d: Suivre, x_jeton: Optional[str] = Header(None)):
        """La case se coche sur la télé seulement ; un téléphone relié peut seulement la décocher."""
        depot = await base()
        t = await depot.lire_tele(id_)
        if not t or not hmac.compare_digest(t["jeton"], empreinte(x_jeton or "")):
            if d.suivre:
                raise HTTPException(403, "La synchronisation se demande depuis la télé.")
            t, _ = await du_telephone(id_, x_jeton)
        t["suivre"] = d.suivre
        places.pop(id_, None)
        await depot.ecrire_tele(t)
        return {"suivre": d.suivre}

    @app.put("/api/tv/{id_}/ou")
    async def aller(id_: str, ou: Ou, x_jeton: Optional[str] = Header(None)):
        """Le téléphone dit sur quelle page il est : refusé tant que la télé ne l'a pas demandé."""
        t, _ = await du_telephone(id_, x_jeton)
        if not t.get("suivre"):
            return {"suivre": False, "allumee": allumee(id_)}
        if id_ not in places and len(places) >= ECRANS_MAX:
            del places[next(iter(places))]
        # La version part de l'heure : après un redémarrage, elle ne retombe pas sur une valeur déjà vue
        places[id_] = {"ou": ou.model_dump(), "version": int(time.time() * 1000)}
        return {"suivre": True, "allumee": allumee(id_)}

    @app.get("/api/tv/{id_}/dossier")
    async def lire_dossier(id_: str, x_jeton: Optional[str] = Header(None)):
        await de_la_tele(id_, x_jeton)
        d = await (await base()).lire_tele_fiche(id_)
        return {"dossier": json.loads(d["texte"]) if d else None}

    @app.get("/api/tv/{id_}/image/{cle}")
    async def lire_image(id_: str, cle: str, x_jeton: Optional[str] = Header(None)):
        await de_la_tele(id_, x_jeton)
        d = await (await base()).lire_tele_fiche(f"{id_}:{cle}")
        if not d:
            raise HTTPException(404, "Photo pas encore arrivée.")
        return {"image": d["texte"]}

    @app.post("/api/tv/appairer")
    async def appairer(d: Code, x_jeton: Optional[str] = Header(None)):
        compte = await app.state.compte_de(x_jeton)
        await app.state.exiger(compte["_id"], "apprenant")
        limiter(essais, compte["_id"], 10, 900, "Trop d'essais : réessayez dans 15 minutes.")
        depot = await base()
        t = await depot.chercher_tele(d.code)
        if not t:
            raise HTTPException(404, "Code inconnu : lisez celui affiché par la télé.")
        if compte["_id"] not in t["comptes"]:                       # la famille peut partager la même télé
            t["comptes"] = (t["comptes"] + [compte["_id"]])[-10:]
            await depot.ecrire_tele(t)
        compte["tele"] = {"id": t["_id"]}
        await depot.ecrire_compte(compte)
        return {"id": t["_id"], "code": t["code"]}

    @app.put("/api/tv/{id_}/dossier")
    async def deposer(id_: str, d: Dossier, x_jeton: Optional[str] = Header(None)):
        """Le téléphone dépose les révisions ; la réponse liste les photos qu'il reste à envoyer."""
        t, _ = await du_telephone(id_, x_jeton)
        texte = json.dumps(d.dossier, ensure_ascii=False)
        if len(texte) > DOSSIER_MAX or any(not CLE_IMAGE.match(c) for c in d.images):
            raise HTTPException(413, "Révisions trop volumineuses.")
        depot = await base()
        ancien = await depot.lire_tele_fiche(id_)
        if not ancien or ancien["texte"] != texte:
            t["version"] = int(time.time() * 1000)
            await depot.ecrire_tele(t)
        await depot.ecrire_tele_fiche({"_id": id_, "tele": id_, "texte": texte, "expire": bientot()})
        presentes = await depot.garder_tele_fiches(id_, {f"{id_}:{c}" for c in d.images} | {id_}, bientot())
        return {"manquantes": [c for c in d.images if f"{id_}:{c}" not in presentes], "allumee": allumee(id_)}

    @app.put("/api/tv/{id_}/image/{cle}")
    async def deposer_image(id_: str, cle: str, d: Image, x_jeton: Optional[str] = Header(None)):
        await du_telephone(id_, x_jeton)
        try:
            octets = base64.b64decode(d.image, validate=True)
        except (binascii.Error, ValueError):
            raise HTTPException(422, "Image illisible.")
        if not CLE_IMAGE.match(cle) or not octets.startswith(b"\xff\xd8"):
            raise HTTPException(422, "Image illisible.")
        depot = await base()
        if await depot.compter_tele_fiches(id_) > PAGES_MAX:
            raise HTTPException(413, "La télé a déjà le maximum de photos.")
        await depot.ecrire_tele_fiche({"_id": f"{id_}:{cle}", "tele": id_, "texte": d.image, "expire": bientot()})
        return {"ok": True}

    @app.delete("/api/tv/{id_}")
    async def oublier(id_: str, x_jeton: Optional[str] = Header(None)):
        """Retire la télé du compte et efface ce qu'elle affichait. Son code lui reste."""
        t, compte = await du_telephone(id_, x_jeton)
        depot = await base()
        t["comptes"] = [c for c in t["comptes"] if c != compte["_id"]]
        t["version"] = int(time.time() * 1000)
        t["suivre"] = False
        places.pop(id_, None)
        await depot.ecrire_tele(t)
        await depot.effacer_tele_fiches(id_)
        compte.pop("tele", None)
        await depot.ecrire_compte(compte)
        return {"ok": True}
