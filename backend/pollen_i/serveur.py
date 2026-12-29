"""Serveur Pollen-i : suivi des trajets d'un apprenant par son parent, avec l'accord des deux.

Principes (l'apprenant est souvent mineur) :
  - les positions arrivent CHIFFRÉES par le téléphone ; la clé n'est que dans le lien donné au parent (après le « # »,
    jamais envoyé au serveur) : le serveur ne peut pas lire les trajets ;
  - rien n'est accepté tant que le parent n'a pas donné son accord ;
  - l'apprenant comme le parent peuvent tout arrêter et effacer ;
  - tout s'efface après 7 jours sans nouvelle position.
Variables d'environnement :
  MONGO_URL          chaîne de connexion MongoDB Atlas ;
  LILUVINE_WA_HMAC   clé de l'émetteur « polleni » créée dans SAWALI (invitation du parent par WhatsApp) ;
  SAWALI_URL, ADRESSE_PUBLIQUE   facultatives (valeurs de production par défaut).
"""
import hashlib
import hmac
import json
import os
import re
import secrets
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import List, Optional

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel, Field

from .abonnement import monter_abonnement
from .droits import monter_droits
from .identite import monter_identite
from .partage import monter_partage
from .platinium import monter_platinium
from .comptes import monter_comptes
from .depot import DepotMongo
from .evaluation import monter_evaluation
from .ocr import monter_ocr
from .support import monter_support
from .tele import monter_tele
from .presse import monter_presse
from .publicites import monter_publicites
from .whatsapp import envoyer_invitation, normaliser_numero, retour_authentique

POINTS_MAX = 500
CONSERVATION = timedelta(days=7)
CREATIONS_PAR_HEURE = 20
INVITATIONS_PAR_SUIVI = 3
INVITATIONS_PAR_NUMERO_ET_PAR_JOUR = 3
DEMARRE_LE = datetime.now(timezone.utc).isoformat()           # mise en service de cette version
LIBELLES_STATS = {"comptes": "Comptes apprenants", "nouveaux": "Nouveaux comptes sur la période",
                  "suivis": "Suivis de trajets acceptés", "classes": "Classes", "teles": "Télés reliées"}


def version_deployee() -> str:
    """Pollen-i est logé dans SAWALI : sa version est le lot de SAWALI (absent hors de SAWALI)."""
    try:
        from lot import LOT
    except ImportError:
        return ""
    return f"lot {LOT}"


def instant(valeur) -> str:
    """Date reçue de SAWALI, réécrite au format des fiches (UTC) pour pouvoir la comparer."""
    moment = datetime.fromisoformat(str(valeur).replace("Z", "+00:00"))
    return (moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)).astimezone(timezone.utc).isoformat()


class Accord(BaseModel):
    invitation: str = Field(min_length=10, max_length=80)
    nom: str = Field(min_length=2, max_length=60)
    accord: bool


class Ouverture(BaseModel):
    invitation: str = Field(min_length=10, max_length=80)


class Invitation(BaseModel):
    telephone: str = Field(min_length=8, max_length=20)
    nom: str = Field(min_length=2, max_length=40)
    invitation: str = Field(pattern=r"^[A-Za-z0-9_-]{10,80}$")
    cle: str = Field(pattern=r"^[A-Za-z0-9_-]{40,60}$")          # sert seulement à fabriquer le lien ; jamais gardée


class Point(BaseModel):
    quand: int = Field(ge=0)
    donnees: str = Field(min_length=20, max_length=400)     # position chiffrée (base64)


class Envoi(BaseModel):
    points: List[Point] = Field(min_length=1, max_length=50)


def empreinte(jeton: str) -> str:
    """On ne garde jamais un jeton tel quel, seulement son empreinte."""
    return hashlib.sha256(jeton.encode()).hexdigest()


def creer_application(depot=None, transport=None) -> FastAPI:
    app = FastAPI(title="Pollen-i", docs_url=None, redoc_url=None)
    creations = {}                                          # adresse -> heures des dernières créations
    par_numero = {}                                         # numéro -> heures des dernières invitations
    monter_publicites(app, transport)

    async def base():
        nonlocal depot
        if depot is None:
            adresse = (os.environ.get("POLLENI_MONGO_URL") or os.environ.get("MONGO_URL", ""))
            if not adresse:
                raise HTTPException(503, "Le suivi n'est pas encore activé sur le serveur.")
            nouveau = DepotMongo(adresse)
            await nouveau.preparer()
            depot = nouveau
        return depot

    monter_presse(app, base)
    monter_ocr(app, base, transport)
    monter_support(app, transport)
    monter_evaluation(app, base, transport)
    monter_comptes(app, base, transport)
    monter_abonnement(app, transport)
    monter_droits(app, base, transport)
    monter_identite(app, base, transport)
    monter_partage(app, base)
    monter_platinium(app, base, transport)
    monter_tele(app, base)

    async def fiche_de(id_: str, jeton: str, roles):
        """Rend la fiche et le rôle (« apprenant » ou « parent ») si le jeton est bon."""
        fiche = await (await base()).lire(id_)
        for role in roles:
            attendu = (fiche or {}).get(role + "_empreinte")
            if attendu and hmac.compare_digest(attendu, empreinte(jeton or "")):
                return fiche, role
        raise HTTPException(404, "Suivi introuvable ou arrêté.")

    @app.get("/api/sante")
    async def sante(requete: Request):
        # « ip » : adresse vue par le serveur, affichée sur la page d'ouverture (comme sur auRor) ; elle n'est pas gardée
        ip = (requete.headers.get("x-forwarded-for") or (requete.client.host if requete.client else "")).split(",")[0].strip()
        return {"ok": True, "base": bool(depot or (os.environ.get("POLLENI_MONGO_URL") or os.environ.get("MONGO_URL", ""))), "ip": ip}

    @app.post("/api/suivis", status_code=201)
    async def creer(requete: Request):
        ip = (requete.headers.get("x-forwarded-for") or (requete.client.host if requete.client else "?")).split(",")[-1].strip()
        recentes = [t for t in creations.get(ip, []) if time.time() - t < 3600]
        if len(recentes) >= CREATIONS_PAR_HEURE:
            raise HTTPException(429, "Trop de demandes, réessayez plus tard.")
        creations[ip] = recentes + [time.time()]
        id_, jeton, invitation = secrets.token_urlsafe(12), secrets.token_urlsafe(24), secrets.token_urlsafe(16)
        await (await base()).creer({
            "_id": id_, "apprenant_empreinte": empreinte(jeton), "invitation_empreinte": empreinte(invitation),
            "parent": None, "points": [], "expire": datetime.now(timezone.utc) + CONSERVATION,
        })
        return {"id": id_, "jeton": jeton, "invitation": invitation}

    @app.post("/api/suivis/{id_}/accepter")
    async def accepter(id_: str, demande: Accord):
        fiche = await (await base()).lire(id_)
        if not fiche or not hmac.compare_digest(fiche["invitation_empreinte"], empreinte(demande.invitation)):
            raise HTTPException(404, "Suivi introuvable ou arrêté.")
        if not demande.accord:
            raise HTTPException(422, "Votre accord est nécessaire.")
        jeton = secrets.token_urlsafe(24)
        premiere = await (await base()).accepter(id_, {
            "parent": {"nom": demande.nom.strip(), "le": datetime.now(timezone.utc).isoformat()}, "parent_empreinte": empreinte(jeton)})
        if not premiere:
            raise HTTPException(409, "Ce lien a déjà été utilisé. Demandez un nouveau lien à l'apprenant.")
        return {"jeton": jeton}

    @app.post("/api/suivis/{id_}/ouvrir")
    async def ouvrir(id_: str, demande: Ouverture):
        """Parent ayant accepté par le bouton WhatsApp : le premier navigateur qui ouvre son lien reçoit le jeton."""
        fiche = await (await base()).lire(id_)
        if not fiche or not hmac.compare_digest(fiche["invitation_empreinte"], empreinte(demande.invitation)):
            raise HTTPException(404, "Suivi introuvable ou arrêté.")
        jeton = secrets.token_urlsafe(24)
        if not await (await base()).ouvrir(id_, empreinte(jeton)):
            raise HTTPException(409, "Lien pas encore accepté, ou déjà ouvert ailleurs.")
        return {"jeton": jeton}

    @app.post("/api/webhooks/liluvine-retour")
    async def retour_liluvine(requete: Request, x_signature: Optional[str] = Header(None), x_timestamp: Optional[str] = Header(None)):
        """Réponse du parent aux boutons « Accepter » / « Plus tard », transmise et signée par SAWALI."""
        brut = await requete.body()
        if not retour_authentique(brut, x_timestamp, x_signature):
            raise HTTPException(401, "Signature refusée.")
        try:
            corps = json.loads(brut)
            trouve = re.fullmatch(r"polleni-(.+)-(\d)", str(corps.get("id") or ""))
        except (ValueError, AttributeError):
            raise HTTPException(422, "Message illisible.")
        # Statistiques du jour demandées par SAWALI : des nombres seulement, aucune donnée personnelle
        if corps.get("type") == "stats_du_jour":
            try:
                debut, fin = instant(corps.get("debut")), instant(corps.get("fin"))
            except ValueError:
                raise HTTPException(422, "Période illisible.")
            nombres = await (await base()).statistiques(debut, fin)
            return {"indicateurs": [{"cle": k, "libelle": v, "valeur": nombres[k]} for k, v in LIBELLES_STATS.items()],
                    "version": version_deployee(), "deploye_le": DEMARRE_LE}
        # Accusé de remise d'une invitation : WhatsApp peut accepter l'envoi puis refuser la remise quelques secondes après
        if corps.get("type") == "statut" and trouve:
            remise = {"failed": "non_remise", "delivered": "remise", "read": "remise"}.get(str(corps.get("statut")))
            fiche = remise and await (await base()).lire(trouve.group(1))
            # Seule la DERNIÈRE invitation compte : un accusé en retard d'un envoi précédent est ignoré
            if fiche and int(trouve.group(2)) >= fiche.get("invitations", 0):
                await (await base()).noter(trouve.group(1), {"remise": remise})
            return {"ok": True}
        if corps.get("type") != "invitation" or not trouve:
            return {"ok": True}                                 # autres retours : rien à faire
        id_ = trouve.group(1)
        fiche = await (await base()).lire(id_)
        if not fiche:
            raise HTTPException(404, "Suivi introuvable ou arrêté.")
        if corps.get("choix") == "accepter" and not fiche["parent"]:
            fin = re.sub(r"\D", "", str(corps.get("de") or ""))[-4:]
            await (await base()).accepter(id_, {"parent": {"nom": f"votre parent (WhatsApp …{fin})",
                                                            "le": datetime.now(timezone.utc).isoformat()}})
        elif corps.get("choix") == "plus_tard":
            await (await base()).noter(id_, {"reponse": "plus_tard"})
        return {"ok": True}

    @app.post("/api/suivis/{id_}/inviter")
    async def inviter(id_: str, demande: Invitation, x_jeton: Optional[str] = Header(None)):
        """Liluvine envoie le lien d'accord sur le WhatsApp du parent. Le texte est fixe : seul le nom change."""
        fiche, _ = await fiche_de(id_, x_jeton, ("apprenant",))
        if fiche["parent"]:
            raise HTTPException(409, "Un parent a déjà accepté ce suivi.")
        if not hmac.compare_digest(fiche["invitation_empreinte"], empreinte(demande.invitation)):
            raise HTTPException(404, "Suivi introuvable ou arrêté.")
        # Le nom apparaît dans le message : lettres, espaces, apostrophes et traits d'union (ni lien ni numéro possible)
        nom = " ".join(demande.nom.split())
        if not re.fullmatch(r"[^\W\d_]+(?:[ '’-]+[^\W\d_]+)*", nom):
            raise HTTPException(422, "Le nom ne doit contenir que des lettres.")
        numero = normaliser_numero(demande.telephone)
        if not numero:
            raise HTTPException(422, "Numéro WhatsApp invalide (8 chiffres au Burkina, sinon avec l'indicatif +…).")
        recentes = [t for t in par_numero.get(numero, []) if time.time() - t < 86400]
        if len(recentes) >= INVITATIONS_PAR_NUMERO_ET_PAR_JOUR:
            raise HTTPException(429, "Trop d'invitations vers ce numéro aujourd'hui.")
        rang = await (await base()).compter_invitation(id_, INVITATIONS_PAR_SUIVI)
        if not rang:
            raise HTTPException(429, "Trop d'invitations pour ce suivi : arrêtez-le et recommencez.")
        par_numero[numero] = recentes + [time.time()]
        adresse = os.environ.get("POLLENI_ADRESSE_PUBLIQUE", "https://api.sawalismartsystems.com/pollen-i").rstrip("/")
        lien = f"{adresse}/suivre#{id_}.{demande.invitation}.{demande.cle}"
        await (await base()).noter(id_, {"remise": ""})     # nouvel envoi : l'ancien résultat ne vaut plus
        await envoyer_invitation(f"polleni-{id_}-{rang}", numero, nom, lien, transport)
        return {"envoye": True}

    @app.get("/api/suivis/{id_}")
    async def etat(id_: str, x_jeton: Optional[str] = Header(None)):
        fiche, role = await fiche_de(id_, x_jeton, ("apprenant", "parent"))
        reponse = {"accepte_par": (fiche["parent"] or {}).get("nom"), "reponse": fiche.get("reponse"), "remise": fiche.get("remise") or ""}
        if role == "parent":                                # seul le parent relit les positions
            reponse["points"] = fiche["points"]
        return reponse

    @app.post("/api/suivis/{id_}/positions")
    async def positions(id_: str, envoi: Envoi, x_jeton: Optional[str] = Header(None)):
        fiche, _ = await fiche_de(id_, x_jeton, ("apprenant",))
        if not fiche["parent"]:
            raise HTTPException(403, "Le parent n'a pas encore donné son accord.")
        await (await base()).ajouter(id_, [p.model_dump() for p in envoi.points], POINTS_MAX, datetime.now(timezone.utc) + CONSERVATION)
        return {"recus": len(envoi.points)}

    @app.delete("/api/suivis/{id_}")
    async def arreter(id_: str, x_jeton: Optional[str] = Header(None)):
        await fiche_de(id_, x_jeton, ("apprenant", "parent"))
        await (await base()).supprimer(id_)
        return {"arrete": True}

    # Bibliothèque de carte (Leaflet, licence dans carte/LICENSE) servie par nous : aucun script extérieur sur la page du parent
    @app.get("/carte/{nom}")
    async def carte(nom: str):
        genre = {"leaflet.js": "text/javascript", "leaflet.css": "text/css"}.get(nom)     # liste fermée : aucun autre fichier
        if not genre:
            raise HTTPException(404, "Fichier introuvable")
        return FileResponse(Path(__file__).parent / "carte" / nom, media_type=genre, headers={"Cache-Control": "public, max-age=86400"})

    @app.get("/aide", response_class=HTMLResponse)
    async def page_aide():
        """Guide d'utilisation de Pollen-i, module par module (page publique, sans compte)."""
        return HTMLResponse((Path(__file__).parent / "aide.html").read_text(encoding="utf-8"), headers={"Cache-Control": "public, max-age=300"})

    @app.get("/suivre", response_class=HTMLResponse)
    async def page():
        return HTMLResponse((Path(__file__).parent / "suivre.html").read_text(encoding="utf-8"),
                            headers={"Referrer-Policy": "no-referrer", "Cache-Control": "no-store"})

    return app


app = creer_application()
