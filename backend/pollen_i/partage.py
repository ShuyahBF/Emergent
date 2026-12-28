"""Partage de l'apprenant : BULLETIN pour ses parents, et CLASSES (groupes d'apprenants).

Bulletin : chiffré par le téléphone, la clé n'est que dans le lien donné au parent (après le « # ») : le serveur ne peut pas le lire.
Classes : réservées aux comptes en ligne ; on y entre avec le code de la classe ; seuls les membres lisent. Les autres membres ne
voient que le nom choisi par chacun : ni numéro, ni e-mail, ni identifiant de compte."""
import hashlib
import hmac
import json
import secrets
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Literal, Optional

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi import Path as PathParam
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

CONSERVATION_BULLETIN = timedelta(days=30)
PHOTOS_MAX, ESPACE_PHOTOS = 200, 40_000_000
NOM_PHOTO = r"^[A-Za-z0-9._-]{1,80}$"
MEMBRES_MAX, CLASSES_MAX, ELEMENTS_GARDES, CONTENU_MAX = 100, 20, 300, 60_000
ESPACE_CLASSE_MAX = 1_500_000
ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"


class Qui(BaseModel):
    appareil: str = Field(pattern=r"^[a-f0-9]{32}$")
    empreinte: str = Field("", pattern=r"^([a-f0-9]{32})?$")
    compte: str = Field("", max_length=200)                           # session du compte en ligne, si l'apprenant en a un


class Bulletin(BaseModel):
    donnees: str = Field(min_length=20, max_length=3_000_000)
    retour: str = Field("", pattern=r"^([a-f0-9]{64})?$")     # empreinte du droit d'écriture donné au parent
    qui: Optional[Qui] = None                               # l'apprenant, pour que son abonnement couvre le suivi


class Retour(BaseModel):
    donnees: str = Field(min_length=20, max_length=1_000_000)          # apports du parent, chiffrés


class PhotoSuivi(BaseModel):
    contenu: str = Field(min_length=20, max_length=8_000_000)         # image chiffrée par le téléphone (lot 646 : ~6 Mo)
    compte: str = Field(min_length=10, max_length=200)                # session du compte en ligne de l'enfant


class Creation(BaseModel):
    nom: str = Field(min_length=2, max_length=60)
    pseudo: str = Field(min_length=2, max_length=60)


class Entree(BaseModel):
    code: str = Field(min_length=4, max_length=12)
    pseudo: str = Field(min_length=2, max_length=60)


class Nom(BaseModel):
    nom: str = Field(min_length=2, max_length=60)


class Membre(BaseModel):
    membre: str = Field(min_length=4, max_length=24)


class Element(BaseModel):
    type: Literal["message", "matieres", "planning", "evaluation"]
    titre: str = Field("", max_length=120)
    contenu: str = Field(min_length=1, max_length=CONTENU_MAX)        # texte du message, ou JSON de ce qui est partagé


class Contenu(BaseModel):
    contenu: str = Field(min_length=10, max_length=ESPACE_CLASSE_MAX)  # l'espace de la classe publié par son créateur


class Progres(BaseModel):
    progression: list = Field(default_factory=list, max_length=60)     # par matière : première et dernière note
    evaluations: list = Field(default_factory=list, max_length=200)    # par évaluation : répondues et note


class Score(BaseModel):
    note: float = Field(ge=0, le=10)


def empreinte(t: str) -> str:
    return hashlib.sha256(t.encode()).hexdigest()


def monter_partage(app: FastAPI, base) -> None:
    creations, essais = {}, {}

    def limiter(memo: dict, cle: str, maxi: int, message: str) -> None:
        recents = [t for t in memo.get(cle, []) if time.time() - t < 3600]
        if len(recents) >= maxi:
            raise HTTPException(429, message)
        memo[cle] = recents + [time.time()]

    # ------------------------------------------------------------------ bulletin des parents
    async def bulletin_a_moi(id_: str, x_jeton: Optional[str]) -> dict:
        f = await (await base()).lire(id_)
        if not f or f.get("type") != "bulletin" or not hmac.compare_digest(f["jeton"], empreinte(x_jeton or "")):
            raise HTTPException(404, "Partage introuvable ou arrêté.")
        return f

    async def exiger_parent(f: dict, x_compte: Optional[str]) -> None:
        """Celui qui suit un enfant est un adulte vérifié (et abonné, ou couvert par l'enfant si le réglage le permet)."""
        enfant = ((f.get("qui") or {}).get("compte") or {}).get("_id")
        await app.state.exiger(await app.state.compte_de_session(x_compte), "adulte", enfant)

    @app.post("/api/bulletins", status_code=201)
    async def creer_bulletin(requete: Request):
        ip = (requete.headers.get("x-forwarded-for") or (requete.client.host if requete.client else "?")).split(",")[-1].strip()
        limiter(creations, ip, 20, "Trop de demandes, réessayez plus tard.")
        id_, jeton = "b-" + secrets.token_urlsafe(16), secrets.token_urlsafe(24)
        await (await base()).creer({"_id": id_, "type": "bulletin", "jeton": empreinte(jeton), "donnees": "", "invitation_empreinte": "",
                                    "expire": datetime.now(timezone.utc) + CONSERVATION_BULLETIN})
        return {"id": id_, "jeton": jeton}

    @app.put("/api/bulletins/{id_}")
    async def deposer(id_: str, b: Bulletin, x_jeton: Optional[str] = Header(None), x_compte: Optional[str] = Header(None)):
        await bulletin_a_moi(id_, x_jeton)
        # La session de l'apprenant : dans « qui », sinon dans l'en-tête X-Compte (ce que l'application envoie ici)
        session = (b.qui.compte if b.qui else "") or x_compte or ""
        await app.state.exiger(await app.state.compte_de_session(session), "apprenant")
        qui = {}
        if b.qui:
            compte = None
            if b.qui.compte:
                try:
                    c = await app.state.compte_de(b.qui.compte)
                    compte = {"_id": c["_id"], "identifiant": c.get("identifiant", "")}
                except HTTPException:
                    pass
            qui = {"qui": {"appareil": b.qui.appareil, "empreinte": b.qui.empreinte, "compte": compte}}
        await (await base()).noter(id_, {**qui, "donnees": b.donnees, "maj": datetime.now(timezone.utc).isoformat(), **({"retour": b.retour} if b.retour else {}),
                                         "expire": datetime.now(timezone.utc) + CONSERVATION_BULLETIN})
        await (await base()).prolonger_photos(id_, datetime.now(timezone.utc) + CONSERVATION_BULLETIN)
        return {"ok": True}

    # Apports du parent : déposés avec le droit d'écriture du lien, repris puis effacés par l'apprenant
    @app.post("/api/bulletins/{id_}/retour", status_code=201)
    async def deposer_retour(id_: str, r: Retour, x_jeton: Optional[str] = Header(None), x_compte: Optional[str] = Header(None)):
        f = await (await base()).lire(id_)
        if not f or f.get("type") != "bulletin" or not f.get("retour") or not hmac.compare_digest(f["retour"], empreinte(x_jeton or "")):
            raise HTTPException(404, "Partage introuvable ou arrêté.")
        await exiger_parent(f, x_compte)
        limiter(essais, "retour:" + id_, 120, "Trop d'envois : patientez un peu.")
        attente = f.get("retours", [])
        if len(attente) >= 50 or sum(len(x["donnees"]) for x in attente) + len(r.donnees) > 4_000_000:
            raise HTTPException(413, "Votre enfant doit d'abord ouvrir Pollen-i pour recevoir vos envois précédents.")
        n = f.get("dernier_retour", 0) + 1
        await (await base()).noter(id_, {"retours": attente + [{"n": n, "donnees": r.donnees}], "dernier_retour": n})
        return {"n": n}

    @app.get("/api/bulletins/{id_}/retour")
    async def lire_retours(id_: str, x_jeton: Optional[str] = Header(None)):
        return {"retours": (await bulletin_a_moi(id_, x_jeton)).get("retours", [])}

    @app.delete("/api/bulletins/{id_}/retour")
    async def effacer_retours(id_: str, jusqua: int, x_jeton: Optional[str] = Header(None)):
        f = await bulletin_a_moi(id_, x_jeton)
        await (await base()).noter(id_, {"retours": [x for x in f.get("retours", []) if x["n"] > jusqua]})
        return {"ok": True}

    # Photos des pages de cours du suivi dans l'application (chiffrées, même durée de vie que le partage)
    @app.put("/api/bulletins/{id_}/photos/{nom}")
    async def deposer_photo(id_: str, p: PhotoSuivi, nom: str = PathParam(pattern=NOM_PHOTO), x_jeton: Optional[str] = Header(None)):
        await bulletin_a_moi(id_, x_jeton)
        await app.state.compte_de(p.compte)
        depot = await base()
        tailles = await depot.tailles(id_)
        if nom not in tailles and (len(tailles) >= PHOTOS_MAX or sum(tailles.values()) + len(p.contenu) > ESPACE_PHOTOS):
            raise HTTPException(413, "Trop de photos pour ce suivi.")
        await depot.ecrire_photo_partage(id_, nom, p.contenu, datetime.now(timezone.utc) + CONSERVATION_BULLETIN)
        return {"ok": True}

    async def bulletin_ouvert(id_: str) -> None:
        f = await (await base()).lire(id_)
        if not f or f.get("type") != "bulletin":
            raise HTTPException(404, "Partage introuvable ou arrêté.")

    @app.get("/api/bulletins/{id_}/photos")
    async def liste_photos(id_: str):
        await bulletin_ouvert(id_)
        return {"photos": list(await (await base()).tailles(id_))}

    @app.get("/api/bulletins/{id_}/photos/{nom}")
    async def lire_photo(id_: str, nom: str = PathParam(pattern=NOM_PHOTO)):
        await bulletin_ouvert(id_)
        b = await (await base()).lire_bloc(id_, nom)
        if not b:
            raise HTTPException(404, "Photo introuvable.")
        return {"contenu": b["contenu"]}

    @app.get("/suivre-app", response_class=HTMLResponse)
    async def page_suivre_app():
        return HTMLResponse((Path(__file__).parent / "suivre_app.html").read_text(encoding="utf-8"),
                            headers={"Referrer-Policy": "no-referrer", "Cache-Control": "no-store"})

    @app.delete("/api/bulletins/{id_}")
    async def effacer(id_: str, x_jeton: Optional[str] = Header(None)):
        await bulletin_a_moi(id_, x_jeton)
        await (await base()).garder_blocs(id_, set())
        await (await base()).supprimer(id_)
        return {"ok": True}

    @app.get("/api/bulletins/{id_}")
    async def lire_bulletin(id_: str, x_compte: Optional[str] = Header(None)):
        f = await (await base()).lire(id_)
        if not f or f.get("type") != "bulletin" or not f.get("donnees"):
            raise HTTPException(404, "Partage introuvable ou arrêté.")
        await exiger_parent(f, x_compte)
        return {"donnees": f["donnees"], "maj": f.get("maj", "")}

    @app.get("/bulletin", response_class=HTMLResponse)
    async def page_bulletin():
        return HTMLResponse((Path(__file__).parent / "bulletin.html").read_text(encoding="utf-8"),
                            headers={"Referrer-Policy": "no-referrer", "Cache-Control": "no-store"})

    # ------------------------------------------------------------------ classes
    async def moi(x_jeton: Optional[str]) -> str:
        return (await app.state.compte_de(x_jeton))["_id"]

    async def classe_de(id_: str, compte: str, admin: bool = False, controle: bool = True):
        if controle:
            await app.state.exiger(compte, "adulte" if admin else "apprenant")
        c = await (await base()).lire_classe(id_)
        m = next((m for m in (c or {}).get("membres", []) if m["compte"] == compte), None)
        if not m:
            raise HTTPException(404, "Classe introuvable.")
        if admin and not m["admin"]:
            raise HTTPException(403, "Réservé à l'administrateur de la classe.")
        return c, m

    def membre(compte: str, pseudo: str, admin: bool) -> dict:
        return {"ref": secrets.token_hex(6), "compte": compte, "nom": pseudo.strip(), "admin": admin}

    async def nouveau_code() -> str:
        depot = await base()
        while True:
            code = "".join(secrets.choice(ALPHABET) for _ in range(8))
            if not await depot.classe_par_code(code):
                return code

    async def limite_classes(compte: str) -> None:
        if len(await (await base()).classes_de(compte)) >= CLASSES_MAX:
            raise HTTPException(409, f"{CLASSES_MAX} classes au plus : quittez-en une d'abord.")

    @app.get("/api/classes")
    async def mes_classes(x_jeton: Optional[str] = Header(None)):
        compte = await moi(x_jeton)
        return {"classes": [{"id": c["_id"], "nom": c["nom"], "membres": len(c["membres"]),
                             "admin": any(m["admin"] and m["compte"] == compte for m in c["membres"])}
                            for c in await (await base()).classes_de(compte)]}

    @app.post("/api/classes", status_code=201)
    async def creer_classe(d: Creation, x_jeton: Optional[str] = Header(None)):
        compte = await moi(x_jeton)
        await app.state.exiger(compte, "adulte")
        await limite_classes(compte)
        c = {"_id": secrets.token_hex(12), "nom": d.nom.strip(), "code": await nouveau_code(), "membres": [membre(compte, d.pseudo, True)]}
        await (await base()).ecrire_classe(c)
        return {"id": c["_id"], "code": c["code"]}

    @app.post("/api/classes/rejoindre")
    async def rejoindre(d: Entree, x_jeton: Optional[str] = Header(None)):
        compte = await moi(x_jeton)
        await app.state.exiger(compte, "apprenant")
        limiter(essais, compte, 10, "Trop d'essais de code : réessayez dans une heure.")
        c = await (await base()).classe_par_code(d.code.strip().upper())
        if not c:
            raise HTTPException(404, "Code de classe inconnu.")
        if not any(m["compte"] == compte for m in c["membres"]):
            await limite_classes(compte)
            if len(c["membres"]) >= MEMBRES_MAX:
                raise HTTPException(409, "Cette classe est complète.")
            await (await base()).ajouter_membre(c["_id"], membre(compte, d.pseudo, False))
        return {"id": c["_id"]}

    @app.get("/api/classes/{id_}")
    async def voir(id_: str, x_jeton: Optional[str] = Header(None)):
        compte = await moi(x_jeton)
        c, m = await classe_de(id_, compte)
        elements = await (await base()).elements(id_, ELEMENTS_GARDES)
        # La progression d'un inscrit n'est montrée qu'au créateur de la classe et à lui-même
        suivis = c.get("progressions", {})
        return {"id": id_, "nom": c["nom"], "code": c["code"], "admin": m["admin"], "maj": c.get("maj", ""),
                "membres": [{"ref": x["ref"], "nom": x["nom"], "admin": x["admin"], "moi": x["compte"] == compte,
                             **({"progres": suivis[x["ref"]]} if x["ref"] in suivis and (m["admin"] or x["compte"] == compte) else {})}
                            for x in c["membres"]],
                "elements": [{"id": e["_id"], "type": e["type"], "titre": e["titre"], "contenu": e["contenu"], "auteur": e["nom"], "le": e["le"],
                              "a_moi": e["auteur"] == compte, "scores": sorted(e.get("scores", {}).values(), key=lambda s: -s["note"])}
                             for e in elements]}

    # L'espace de la classe : publié par le créateur, lu par les inscrits
    @app.put("/api/classes/{id_}/contenu")
    async def publier_contenu(id_: str, d: Contenu, x_jeton: Optional[str] = Header(None)):
        compte = await moi(x_jeton)
        await classe_de(id_, compte, admin=True)
        try:
            if not isinstance(json.loads(d.contenu).get("tables"), dict):
                raise ValueError
        except (ValueError, AttributeError):
            raise HTTPException(422, "Contenu illisible.")
        limiter(essais, "contenu:" + compte, 120, "Trop d'envois : patientez un peu.")
        maj = datetime.now(timezone.utc).isoformat()
        await (await base()).noter_classe(id_, {"contenu": d.contenu, "maj": maj})
        return {"maj": maj}

    @app.get("/api/classes/{id_}/contenu")
    async def lire_contenu(id_: str, depuis: str = "", x_jeton: Optional[str] = Header(None)):
        c, _ = await classe_de(id_, await moi(x_jeton))
        maj = c.get("maj", "")
        # Rien de neuf depuis la version que le téléphone a déjà : le contenu n'est pas renvoyé (données mobiles)
        return {"nom": c["nom"], "contenu": "" if depuis and depuis == maj else c.get("contenu", ""), "maj": maj}

    @app.put("/api/classes/{id_}/progression")
    async def noter_progression(id_: str, p: Progres, x_jeton: Optional[str] = Header(None)):
        compte = await moi(x_jeton)
        _, m = await classe_de(id_, compte)
        fiche = {"progression": p.progression, "evaluations": p.evaluations, "le": datetime.now(timezone.utc).isoformat()}
        if len(json.dumps(fiche)) > 40_000:
            raise HTTPException(413, "Progression trop longue.")
        limiter(essais, "progres:" + compte, 240, "Trop d'envois : patientez un peu.")
        await (await base()).noter_classe(id_, {"progressions." + m["ref"]: fiche})
        return {"ok": True}

    @app.get("/classe", response_class=HTMLResponse)
    async def page_classe():
        return HTMLResponse((Path(__file__).parent / "classe.html").read_text(encoding="utf-8"),
                            headers={"Referrer-Policy": "no-referrer", "Cache-Control": "no-store"})

    @app.post("/api/classes/{id_}/renommer")
    async def renommer(id_: str, d: Nom, x_jeton: Optional[str] = Header(None)):
        c, _ = await classe_de(id_, await moi(x_jeton), admin=True)
        await (await base()).ecrire_classe({**c, "nom": d.nom.strip()})
        return {"ok": True}

    @app.post("/api/classes/{id_}/code")
    async def renouveler_code(id_: str, x_jeton: Optional[str] = Header(None)):
        c, _ = await classe_de(id_, await moi(x_jeton), admin=True)
        code = await nouveau_code()
        await (await base()).ecrire_classe({**c, "code": code})
        return {"code": code}

    async def sortir(c: dict, compte: str) -> None:
        """Retire un membre ; le plus ancien devient administrateur s'il n'en reste plus ; classe vide = effacée."""
        reste = [m for m in c["membres"] if m["compte"] != compte]
        if not reste:
            await (await base()).supprimer_classe(c["_id"])
            return
        if not any(m["admin"] for m in reste):
            reste[0] = {**reste[0], "admin": True}
        await (await base()).ecrire_classe({**c, "membres": reste})

    @app.post("/api/classes/{id_}/quitter")
    async def quitter(id_: str, x_jeton: Optional[str] = Header(None)):
        compte = await moi(x_jeton)
        c, _ = await classe_de(id_, compte, controle=False)              # on peut toujours quitter
        await sortir(c, compte)
        return {"ok": True}

    @app.post("/api/classes/{id_}/retirer")
    async def retirer(id_: str, d: Membre, x_jeton: Optional[str] = Header(None)):
        compte = await moi(x_jeton)
        c, _ = await classe_de(id_, compte, admin=True)
        cible = next((m for m in c["membres"] if m["ref"] == d.membre), None)
        if not cible or cible["compte"] == compte:
            raise HTTPException(404, "Membre introuvable.")
        await sortir(c, cible["compte"])
        return {"ok": True}

    @app.post("/api/classes/{id_}/elements", status_code=201)
    async def partager(id_: str, e: Element, x_jeton: Optional[str] = Header(None)):
        compte = await moi(x_jeton)
        _, m = await classe_de(id_, compte)
        if e.type == "message" and len(e.contenu) > 2000:
            raise HTTPException(422, "Message trop long (2 000 caractères au plus).")
        if e.type != "message":
            try:
                json.loads(e.contenu)
            except ValueError:
                raise HTTPException(422, "Contenu illisible.")
        limiter(essais, "envoi:" + compte, 120, "Trop d'envois : patientez un peu.")
        eid = secrets.token_hex(12)
        await (await base()).ecrire_element({"_id": eid, "classe": id_, "type": e.type, "titre": e.titre.strip(), "contenu": e.contenu,
                                             "auteur": compte, "nom": m["nom"], "le": datetime.now(timezone.utc).isoformat(), "scores": {}})
        await (await base()).elaguer(id_, ELEMENTS_GARDES)
        return {"id": eid}

    async def element_de(id_: str, eid: str) -> dict:
        e = await (await base()).element(eid)
        if not e or e["classe"] != id_:
            raise HTTPException(404, "Élément introuvable.")
        return e

    @app.delete("/api/classes/{id_}/elements/{eid}")
    async def retirer_element(id_: str, eid: str, x_jeton: Optional[str] = Header(None)):
        compte = await moi(x_jeton)
        _, m = await classe_de(id_, compte)
        e = await element_de(id_, eid)
        if e["auteur"] != compte and not m["admin"]:
            raise HTTPException(403, "Seuls l'auteur et l'administrateur peuvent supprimer.")
        await (await base()).supprimer_element(eid)
        return {"ok": True}

    @app.post("/api/classes/{id_}/elements/{eid}/score")
    async def noter_score(id_: str, eid: str, s: Score, x_jeton: Optional[str] = Header(None)):
        compte = await moi(x_jeton)
        _, m = await classe_de(id_, compte)
        if (await element_de(id_, eid))["type"] != "evaluation":
            raise HTTPException(422, "Seule une évaluation reçoit un score.")
        await (await base()).noter_score(eid, compte, {"nom": m["nom"], "note": s.note})
        return {"ok": True}
