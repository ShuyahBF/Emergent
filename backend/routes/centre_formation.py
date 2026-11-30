# routes/centre_formation.py — Lot 504 : routes du CENTRE DE FORMATIONS, DÉMONSTRATIONS ET PRÉSENTATIONS (logique : backend/centre_formation.py).
#
# Portail d'accès direct /centre (comme le portail des officines : aucun menu ajouté à SAWALI).
#   PUBLIC      /api/centre/public/…   : listes des formulaires, code WhatsApp, inscription, connexion par code WhatsApp.
#   APPRENANT   /api/centre/…          : mon profil, accueil (ce que j'ai consulté, où je me suis arrêté), tiroir, lecture d'un contenu,
#                                        progression, évaluation, corrigé (réponses), questions à Liluvine.
#   SUPER-ADMIN /api/centre/admin/…    : salles, tiroirs, contenus (dépôt des fichiers), analyse par l'IA, questions, apprenants, difficultés.
#
# Sécurité (règle 21) :
#   - le numéro WhatsApp est PROUVÉ à l'inscription (code reçu) ; le code n'est jamais gardé en clair ; limites par numéro et par adresse IP ;
#   - le rôle « apprenant » n'accède qu'au centre (roles_restreints.py) ;
#   - un fichier n'a AUCUNE adresse publique : il est servi par morceaux à un jeton court, signé, lié à l'apprenant et au contenu ; un PDF
#     n'est jamais remis comme fichier, seulement page par page en image. Limite à connaître : aucun site web ne peut empêcher une photo
#     de l'écran ou un enregistrement fait par le système ; le site décourage (filigrane au nom de l'apprenant, flou hors de la page).
#   - l'IA PROPOSE (explications, points d'attention, questions) ; rien n'est montré aux apprenants avant la publication par le super-administrateur.
from __future__ import annotations

import asyncio
import base64
import io
import logging
import os
import secrets
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Awaitable, Callable, Dict, List, Optional

from fastapi import Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, EmailStr, Field

import centre_formation as cf

logger = logging.getLogger("sawali.centre_formation")

MORCEAU = 2 * 1024 * 1024            # taille d'un morceau de vidéo servi par requête (mémoire constante, reprise possible)
MODELE_IA = os.environ.get("CENTRE_IA_MODELE") or "claude-sonnet-5"


# ---------------------------------------------------------------------------------------------------------------------------
# Modèles au NIVEAU DU MODULE (FastAPI ne retrouve pas ceux déclarés dans une fonction : 422)
# ---------------------------------------------------------------------------------------------------------------------------
class DemandeCode(BaseModel):
    whatsapp: str = Field(min_length=6, max_length=24)
    indicatif: str = Field(default="226", max_length=5)
    usage: str = Field(pattern="^(inscription|connexion)$")


class Inscription(BaseModel):
    full_name: str = Field(min_length=3, max_length=80)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    whatsapp: str = Field(min_length=6, max_length=24)
    indicatif: str = Field(default="226", max_length=5)
    code: str = Field(min_length=4, max_length=8)
    secteur: str = Field(min_length=2, max_length=80)
    a_apprendre: List[str] = Field(default_factory=list, max_length=30)
    utilises: List[str] = Field(default_factory=list, max_length=30)
    avatar: str = Field(default=cf.AVATAR_DEFAUT, max_length=20)


class ConnexionCode(BaseModel):
    whatsapp: str = Field(min_length=6, max_length=24)
    indicatif: str = Field(default="226", max_length=5)
    code: str = Field(min_length=4, max_length=8)


class Profil(BaseModel):
    secteur: str = Field(min_length=2, max_length=80)
    a_apprendre: List[str] = Field(default_factory=list, max_length=30)
    utilises: List[str] = Field(default_factory=list, max_length=30)
    avatar: str = Field(default=cf.AVATAR_DEFAUT, max_length=20)


class Salle(BaseModel):
    type: str = Field(pattern="^(formation|demonstration|presentation)$")
    nom: str = Field(min_length=2, max_length=80)
    description: str = Field(default="", max_length=600)
    ordre: int = Field(default=0, ge=0, le=999)
    publie: bool = False
    payant: bool = False                                          # lot 505 : salle gratuite ou payante
    cout: int = Field(default=0, ge=0, le=100_000_000)            # coût de la salle (devise : FCFA)


class FicheApprenant(BaseModel):
    """Lot 505 — ce que le super-administrateur fixe pour un apprenant : son client (tenant) et la durée de son accès."""
    client_id: Optional[str] = Field(default=None, max_length=80)        # None = aucun client
    acces_jours: Optional[int] = Field(default=None, ge=0, le=cf.ACCES_JOURS_MAX)   # None ou 0 = accès illimité
    renouveler: bool = False                                              # repartir d'aujourd'hui pour la même durée


class Paiement(BaseModel):
    """Lot 505 — paiement d'une salle payante, saisi par le super-administrateur."""
    user_id: str = Field(min_length=1, max_length=80)
    salle_id: str = Field(min_length=1, max_length=80)
    date: str = Field(min_length=10, max_length=10)
    montant: int = Field(gt=0, le=100_000_000)
    moyen: str = Field(min_length=2, max_length=20)
    reference: str = Field(default="", max_length=60)
    note: str = Field(default="", max_length=300)


class Tiroir(BaseModel):
    salle_id: str = Field(min_length=1, max_length=80)
    nom: str = Field(min_length=2, max_length=80)
    description: str = Field(default="", max_length=600)
    ordre: int = Field(default=0, ge=0, le=999)
    publie: bool = False


class ContenuMaj(BaseModel):
    titre: str = Field(min_length=2, max_length=120)
    description: str = Field(default="", max_length=1000)
    texte: str = Field(default="", max_length=60000)            # corps d'un contenu « texte »
    transcription: str = Field(default="", max_length=60000)    # ce qui est dit dans une vidéo ou un son (aide l'IA)
    ordre: int = Field(default=0, ge=0, le=999)
    publie: bool = False


class Explications(BaseModel):
    resume: str = Field(default="", max_length=3000)
    points: List[str] = Field(default_factory=list, max_length=12)
    publie: bool = False


class Question(BaseModel):
    enonce: str = Field(min_length=5, max_length=500)
    choix: List[str] = Field(min_length=2, max_length=6)
    bonne: int = Field(ge=0, le=5)
    explication: str = Field(default="", max_length=1000)
    contenu_id: Optional[str] = Field(default=None, max_length=80)
    publiee: bool = False


class Progression(BaseModel):
    position: float = Field(default=0, ge=0)
    duree: float = Field(default=0, ge=0)
    termine: bool = False


class Reponses(BaseModel):
    reponses: Dict[str, Optional[int]] = Field(default_factory=dict)


class QuestionLiluvine(BaseModel):
    question: str = Field(min_length=3, max_length=600)


# ---------------------------------------------------------------------------------------------------------------------------
# Stockage des fichiers (Cloudflare R2 de SAWALI) — remplacé par un stockage en mémoire dans les tests
# ---------------------------------------------------------------------------------------------------------------------------
class StockageR2:
    """Fichiers du centre dans le bucket R2 de SAWALI, sous « sawali/centre-formations/… ». Aucune adresse publique."""

    def disponible(self) -> bool:
        import storage
        return storage.storage_available()

    async def deposer(self, chemin: str, fileobj, mime: str, taille: int) -> None:
        import object_storage
        await object_storage.put_fileobj(chemin, fileobj, mime, taille)       # envoi par morceaux (mémoire constante)

    async def deposer_octets(self, chemin: str, octets: bytes, mime: str) -> None:
        import object_storage
        await object_storage.put_object(chemin, octets, mime)

    async def lire(self, chemin: str) -> bytes:
        import object_storage
        return (await object_storage.get_object(chemin))[0]

    def _lire_plage_sync(self, chemin: str, debut: int, fin: int) -> bytes:
        import storage
        cfg = storage.config_r2()
        if not cfg:
            raise FileNotFoundError(chemin)
        client = storage._client(cfg)
        for cle in storage.cles_r2_lecture(chemin, cfg):
            try:
                return client.get_object(Bucket=cfg["bucket"], Key=cle, Range=f"bytes={debut}-{fin}")["Body"].read()
            except Exception as exc:  # noqa: BLE001 — clé absente : on essaie la suivante
                if storage._code_erreur(exc) not in ("NoSuchKey", "404", "NotFound"):
                    raise
        raise FileNotFoundError(chemin)

    async def lire_plage(self, chemin: str, debut: int, fin: int) -> bytes:
        return await asyncio.to_thread(self._lire_plage_sync, chemin, debut, fin)

    async def supprimer(self, chemin: str) -> None:
        import storage
        try:
            await asyncio.to_thread(storage.delete_bytes, chemin, False)
        except Exception as exc:  # noqa: BLE001 — un fichier resté dans R2 ne bloque pas la suppression de la fiche
            logger.warning("[centre] suppression R2 impossible pour %s : %s", chemin, exc)


def _iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _pages_pdf(octets: bytes) -> Dict[str, Any]:
    """PDF → une image JPEG par page (le PDF n'est jamais remis tel quel à l'apprenant) + le texte des pages (pour l'IA)."""
    import fitz  # PyMuPDF
    pages, textes = [], []
    with fitz.open(stream=octets, filetype="pdf") as doc:
        if doc.page_count > cf.PAGES_PDF_MAX:
            raise ValueError(f"PDF trop long : {cf.PAGES_PDF_MAX} pages au plus (celui-ci en a {doc.page_count}).")
        for page in doc:
            pages.append(page.get_pixmap(matrix=fitz.Matrix(1.6, 1.6), alpha=False).tobytes("jpeg", jpg_quality=80))
            textes.append(page.get_text() or "")
    return {"pages": pages, "texte": "\n".join(textes).strip()[:60000]}


async def _envoyer_code_whatsapp(db, numero: str, code: str) -> bool:
    """Code envoyé par la ligne WhatsApp de SAWALI (celle de Liluvine) : modèle « authentification » des Paramètres, sinon texte libre.
    Un numéro en liste noire ne reçoit rien (lot 453). Appelée en ARRIÈRE-PLAN (règle 7)."""
    import httpx
    import liste_noire_wa
    if await liste_noire_wa.est_bloque(db, numero):
        return False
    s = await db.settings.find_one({"_id": "global"}) or {}
    jeton, ligne = s.get("wa_access_token") or "", s.get("wa_phone_number_id") or ""
    if not jeton or not ligne:
        return False
    url, entetes = f"https://graph.facebook.com/v21.0/{ligne}/messages", {"Authorization": f"Bearer {jeton}"}
    modele, langue = (s.get("wa_otp_template") or "").strip(), (s.get("wa_otp_template_lang") or "fr").strip() or "fr"
    corps_param = [{"type": "body", "parameters": [{"type": "text", "text": code}]}]
    bouton = {"type": "button", "sub_type": "url", "index": "0", "parameters": [{"type": "text", "text": code}]}
    essais: List[dict] = []
    if modele:
        base = {"messaging_product": "whatsapp", "to": numero, "type": "template"}
        essais.append({**base, "template": {"name": modele, "language": {"code": langue}, "components": corps_param + [bouton]}})
        essais.append({**base, "template": {"name": modele, "language": {"code": langue}, "components": corps_param}})
    essais.append({"messaging_product": "whatsapp", "to": numero, "type": "text",
                   "text": {"body": f"SAWALI — Centre de formations : votre code est {code}. Valable 5 minutes. Ne le communiquez à personne."}})
    async with httpx.AsyncClient(timeout=10.0) as client:
        for corps in essais:
            try:
                if (await client.post(url, json=corps, headers=entetes)).status_code == 200:
                    return True
            except Exception as exc:  # noqa: BLE001
                logger.warning("[centre] envoi du code WhatsApp : %s", type(exc).__name__)
    return False


async def _whatsapp_configure(db) -> bool:
    s = await db.settings.find_one({"_id": "global"}, {"wa_access_token": 1, "wa_phone_number_id": 1}) or {}
    return bool(s.get("wa_access_token") and s.get("wa_phone_number_id"))


async def _ia_par_defaut(systeme: str, texte: str, fichiers: List[dict], max_tokens: int = 8000) -> str:
    """Appel de l'IA (Claude) : `fichiers` = [{"mime", "b64"}] (images des contenus)."""
    from ia_client import FileContent, ImageContent, LlmChat, UserMessage, cle_ia
    if not cle_ia("anthropic"):
        raise RuntimeError("IA indisponible : clé ANTHROPIC_API_KEY absente sur le serveur.")
    pieces = [ImageContent(f["b64"]) if f["mime"].startswith("image/") else FileContent(f["mime"], f["b64"]) for f in fichiers]
    chat = LlmChat(api_key="", session_id=f"centre-formations-{uuid.uuid4().hex[:8]}", system_message=systeme)
    chat = chat.with_model("anthropic", MODELE_IA).with_params(max_tokens=max_tokens)
    return str(await chat.send_message(UserMessage(text=texte, file_contents=pieces)))


async def _transcrire_par_defaut(octets: bytes, nom: str) -> str:
    """Transcription d'un son ou d'une vidéo courte (Whisper, 25 Mo au plus) ; "" si le service n'est pas configuré."""
    from ia_client import OpenAISpeechToText, cle_ia
    if not cle_ia("openai") or len(octets) > OpenAISpeechToText.MAX_FILE_SIZE:
        return ""
    fichier = io.BytesIO(octets)
    fichier.name = nom
    return str(getattr(await OpenAISpeechToText().transcribe(fichier, language="fr"), "text", "") or "")[:60000]


def setup_centre_formation_routes(*, db, api, get_current_user, hash_password: Optional[Callable[[str], str]] = None,
                                  creer_jeton: Optional[Callable[..., Awaitable[str]]] = None, stockage: Any = None,
                                  envoyer_code: Optional[Callable[..., Awaitable[bool]]] = None,
                                  appeler_ia: Optional[Callable[..., Awaitable[str]]] = None,
                                  transcrire: Optional[Callable[..., Awaitable[str]]] = None,
                                  est_super_admin: Optional[Callable[[dict], bool]] = None,
                                  avant_connexion: Optional[Callable[..., Awaitable[None]]] = None,
                                  etat_contrat: Optional[Callable[[dict], Optional[dict]]] = None) -> None:
    """Branche les routes du centre. Les paramètres facultatifs servent aux tests (stockage en mémoire, faux envoi WhatsApp, fausse IA)."""
    salles, tiroirs, contenus, questions = db[cf.COL_SALLES], db[cf.COL_TIROIRS], db[cf.COL_CONTENUS], db[cf.COL_QUESTIONS]
    profils, progressions, tentatives = db[cf.COL_PROFILS], db[cf.COL_PROGRESSIONS], db[cf.COL_TENTATIVES]
    codes, echanges, paiements = db[cf.COL_CODES], db[cf.COL_ECHANGES], db[cf.COL_PAIEMENTS]
    magasin = stockage or StockageR2()
    envoyer_code = envoyer_code or (lambda numero, code: _envoyer_code_whatsapp(db, numero, code))
    appeler_ia = appeler_ia or _ia_par_defaut
    transcrire = transcrire or _transcrire_par_defaut
    etat_init = {"fait": False}
    demandes_ip: Dict[str, List[float]] = {}        # adresse IP → instants des demandes de code (dernière heure)
    taches: set = set()                             # tâches d'arrière-plan gardées en vie jusqu'à leur fin

    # -------------------------------------------------------------------------------------------------------------------
    # Outils internes
    # -------------------------------------------------------------------------------------------------------------------
    def _secret() -> str:
        s = os.environ.get("JWT_SECRET") or ""
        if not s:
            raise HTTPException(status_code=503, detail="Centre indisponible : secret des sessions absent sur le serveur")
        return s

    def _en_fond(coroutine) -> None:
        """Lance un travail en arrière-plan sans faire attendre la page (règle 7)."""
        tache = asyncio.create_task(coroutine)
        taches.add(tache)
        tache.add_done_callback(taches.discard)

    async def _preparer() -> None:
        """Une fois par démarrage : index des collections du centre (règle 7 : jamais de parcours complet dans une page)."""
        if etat_init["fait"]:
            return
        etat_init["fait"] = True
        try:
            await tiroirs.create_index([("salle_id", 1), ("ordre", 1)], name="ix_cf_tiroir_salle")
            await contenus.create_index([("tiroir_id", 1), ("ordre", 1)], name="ix_cf_contenu_tiroir")
            await questions.create_index([("tiroir_id", 1), ("statut", 1)], name="ix_cf_question_tiroir")
            await profils.create_index("user_id", unique=True, name="ux_cf_profil_compte")
            await progressions.create_index([("user_id", 1), ("contenu_id", 1)], unique=True, name="ux_cf_progression")
            await progressions.create_index([("user_id", 1), ("vu_le", -1)], name="ix_cf_progression_recent")
            await tentatives.create_index([("user_id", 1), ("tiroir_id", 1), ("cree_le", -1)], name="ix_cf_tentative_compte")
            await tentatives.create_index([("tiroir_id", 1), ("cree_le", -1)], name="ix_cf_tentative_tiroir")
            await echanges.create_index([("user_id", 1), ("cree_le", -1)], name="ix_cf_echange_compte")
            await paiements.create_index([("user_id", 1), ("salle_id", 1)], name="ix_cf_paiement_compte")
            await paiements.create_index("sms_k", unique=True, sparse=True, name="ux_cf_paiement_sms")      # un SMS de paiement ne sert qu'une fois
        except Exception as exc:  # noqa: BLE001 — un index déjà là ou une base de test ne bloque pas le centre
            logger.warning("[centre] index : %s", exc)

    def _est_super(user: dict) -> bool:
        if est_super_admin is not None:
            return bool(est_super_admin(user))
        import auth
        return user.get("role") == "admin" and auth.est_super_admin(user)

    async def apprenant(user: dict = Depends(get_current_user)) -> dict:
        await _preparer()
        return user

    async def apprenant_actif(user: dict = Depends(get_current_user)) -> dict:
        """Lot 505 — apprenant dont la durée d'accès accordée par le super-administrateur n'est pas dépassée.
        Le super-administrateur n'est jamais limité ; « Mon compte » (/centre/moi) reste ouvert pour lire le motif."""
        await _preparer()
        if not _est_super(user):
            profil = await profils.find_one({"user_id": user["id"]}, {"_id": 0, "acces_jours": 1, "acces_debut_s": 1})
            if cf.acces_apprenant(profil, time.time())["expire"]:
                raise HTTPException(status_code=403, detail="Accès expiré : la durée accordée par SAWALI est terminée. Contactez SAWALI pour la prolonger.")
        return user

    def _contrat(client: Optional[dict]) -> Dict[str, Any]:
        """État du contrat d'un client SAWALI, en clair (actif, en grâce, expiré, suspendu, sans contrat)."""
        etat = None
        if client:
            try:
                if etat_contrat is not None:
                    etat = etat_contrat(client)
                else:
                    import abonnement_acces
                    etat = abonnement_acces.etat_client(client)
            except Exception as exc:  # noqa: BLE001 — un calcul impossible ne cache pas le client : l'état reste « sans contrat »
                logger.warning("[centre] état du contrat : %s", exc)
        return cf.contrat_lisible(client, etat)

    CHAMPS_CLIENT = {"_id": 0, "id": 1, "full_name": 1, "company": 1, "email": 1, "account_status": 1, "contract_number": 1, "contract_signed_at": 1,
                     "contract_billing_period": 1, "last_payment_at": 1, "couvert_jusqu_au": 1, "abonnement_grace_jours": 1,
                     "abonnement_grace_renouvellements": 1, "contract_amount": 1, "contract_currency": 1}

    def _client_vu(client: Optional[dict]) -> Optional[Dict[str, Any]]:
        if not client:
            return None
        return {"id": client["id"], "nom": client.get("company") or client.get("full_name") or client.get("email"), "contrat": _contrat(client)}

    def _acces_vu(profil: Optional[dict]) -> Dict[str, Any]:
        a = cf.acces_apprenant(profil, time.time())
        return {**a, "fin": datetime.fromtimestamp(a["fin"], timezone.utc).isoformat() if a["fin"] else None,
                "debut": datetime.fromtimestamp(a["debut"], timezone.utc).isoformat() if a["debut"] else None}

    async def super_admin(user: dict = Depends(get_current_user)) -> dict:
        """Création des salles, des tiroirs et des contenus : super-administrateur SAWALI seul (« pour le moment »)."""
        await _preparer()
        if not _est_super(user):
            raise HTTPException(status_code=403, detail="Réservé au super-administrateur SAWALI")
        return user

    def _compte_public(u: dict) -> Dict[str, Any]:
        return {"id": u["id"], "email": u.get("email"), "full_name": u.get("full_name"), "role": u.get("role"), "phone": u.get("phone"),
                "account_status": u.get("account_status", "active"), "created_at": u.get("created_at") or _iso()}

    async def _ouvrir_session(user: dict, request: Request) -> str:
        """Session SAWALI du compte (limite d'appareils, journal des connexions) : les mêmes sessions que tout SAWALI."""
        if creer_jeton is not None:
            return await creer_jeton(user, request, "code_whatsapp")
        import auth
        return await auth.create_session_token(user, request, methode="code_whatsapp")

    async def _controles_connexion(user: dict, request: Request) -> None:
        """Compte actif, plateforme hors maintenance, adresse IP non bloquée (mêmes contrôles que la connexion SAWALI)."""
        if avant_connexion is not None:
            await avant_connexion(user, request)
            return
        import connexions_ip
        import maintenance_plateforme
        from routes.auth import refuser_si_compte_inactif
        refuser_si_compte_inactif(user)
        await maintenance_plateforme.refuser_si_maintenance(user)
        await connexions_ip.refuser_si_bloquee(user, request, connexions_ip.CODE_WHATSAPP)

    def _ip(request: Request) -> str:
        try:
            import ip_client
            return ip_client.ip_reelle(request) or "?"
        except Exception:  # noqa: BLE001
            return "?"

    def _limite_ip(request: Request) -> None:
        """20 demandes de code par heure et par adresse IP (un robot ne fait pas envoyer des codes à tout le pays)."""
        instant, ip = time.time(), _ip(request)
        recents = [t for t in demandes_ip.get(ip, []) if instant - t < 3600]
        if len(recents) >= cf.CODES_PAR_IP:
            raise HTTPException(status_code=429, detail="Trop de demandes depuis cette connexion : réessayez dans une heure.")
        demandes_ip[ip] = recents + [instant]
        if len(demandes_ip) > 5000:                                  # mémoire bornée
            for cle in [k for k, v in demandes_ip.items() if not v or instant - v[-1] > 3600]:
                demandes_ip.pop(cle, None)

    async def _compte_du_numero(numero: str) -> Optional[dict]:
        return await db.users.find_one({"$or": [{"whatsapp": f"+{numero}"}, {"phone_digits": numero}]}, {"_id": 0, "password_hash": 0})

    async def _logiciels() -> List[str]:
        """Noms des tiroirs publiés (les logiciels et produits que l'on peut apprendre), sans doublon, triés."""
        noms = {t["nom"] for t in await tiroirs.find({"publie": True}, {"_id": 0, "nom": 1}).to_list(500)}
        return sorted(noms, key=cf.sans_accents)

    def _profil_propre(p: Any, connus: List[str]) -> Dict[str, Any]:
        """Fiche d'apprenant bornée : secteur de la liste (ou « Autre »), logiciels connus du centre, avatar proposé."""
        def liste(valeurs):
            return [v for v in dict.fromkeys(cf.texte_propre(x, 80) for x in (valeurs or [])) if v and (v in connus or not connus)][:30]
        return {"secteur": cf.texte_propre(p.secteur, 80), "a_apprendre": liste(p.a_apprendre), "utilises": liste(p.utilises),
                "avatar": p.avatar if p.avatar in cf.AVATARS else cf.AVATAR_DEFAUT}

    # ===================================================================================================================
    # PUBLIC — inscription et connexion par code WhatsApp
    # ===================================================================================================================
    @api.get("/centre/public/config", tags=["Centre de formations"])
    async def config_publique():
        """Listes des formulaires d'inscription (secteurs, avatars, logiciels) et moyens de connexion disponibles."""
        await _preparer()
        logiciels, wa = await asyncio.gather(_logiciels(), _whatsapp_configure(db))
        return {"secteurs": cf.SECTEURS, "avatars": cf.AVATARS, "logiciels": logiciels, "whatsapp": wa,
                "types_salle": cf.TYPES_SALLE, "types_contenu": cf.TYPES_CONTENU}

    @api.get("/centre/public/salles/{salle_id}/image", tags=["Centre de formations"])
    async def image_salle(salle_id: str):
        """Lot 505 — image de présentation d'une salle (vignette de l'accueil). C'est une image d'accueil, pas un contenu protégé."""
        s = await salles.find_one({"id": salle_id}, {"_id": 0, "image": 1})
        if not s or not (s.get("image") or {}).get("chemin"):
            raise HTTPException(status_code=404, detail="Cette salle n'a pas d'image")
        try:
            octets = await magasin.lire(s["image"]["chemin"])
        except FileNotFoundError:
            raise HTTPException(status_code=404, detail="Image absente du stockage")
        return Response(content=octets, media_type=s["image"].get("mime") or "image/jpeg", headers={"Cache-Control": "public, max-age=86400"})

    @api.post("/centre/public/code", tags=["Centre de formations"])
    async def demander_code(corps: DemandeCode, request: Request):
        """Envoie un code à 6 chiffres sur WhatsApp. Connexion : le numéro doit déjà avoir un compte (sinon 404 « compte_absent »)."""
        await _preparer()
        numero = cf.normaliser_whatsapp(corps.whatsapp, corps.indicatif)
        if not numero:
            raise HTTPException(status_code=400, detail="Numéro WhatsApp invalide : saisissez-le avec l'indicatif du pays.")
        _limite_ip(request)
        if not await _whatsapp_configure(db):
            raise HTTPException(status_code=503, detail="L'envoi de codes par WhatsApp n'est pas configuré sur SAWALI.")
        instant, cle = time.time(), f"{corps.usage}:{numero}"
        fiche = await codes.find_one({"_id": cle})
        possible, message = cf.code_demandable(fiche, instant)
        if not possible:
            raise HTTPException(status_code=429, detail=message)
        reponse = {"ok": True, "numero": cf.masquer_numero(numero), "validite_minutes": cf.CODE_DUREE // 60,
                   "message": "Le code arrive sur WhatsApp dans quelques instants."}
        envois = [t for t in ((fiche or {}).get("envois") or []) if instant - t < 3600] + [instant]
        if corps.usage == "connexion":
            # Lot 504.1 (propriétaire, 29/11/2026 : « vérifier d'abord si mon numéro existe et si non […] un message d'erreur en modale
            # m'invitant à créer mon compte d'abord ») : un numéro SANS compte reçoit une réponse claire (404, code « compte_absent »),
            # plus aucun code « fantôme » attendu pour rien. La limite par adresse IP (20 demandes par heure) freine le sondage de numéros.
            compte = await _compte_du_numero(numero)
            if not compte:
                await codes.update_one({"_id": cle}, {"$set": {"envois": envois}}, upsert=True)     # la limite s'applique quand même
                return JSONResponse(status_code=404, content={"code": "compte_absent", "numero": cf.masquer_numero(numero),
                                                              "detail": "Aucun compte n'existe avec ce numéro WhatsApp : créez d'abord votre compte."})
            if compte.get("account_status") != "active":
                raise HTTPException(status_code=403, detail="Ce compte est désactivé : contactez SAWALI.")
        code = f"{secrets.randbelow(1_000_000):06d}"
        await codes.update_one({"_id": cle}, {"$set": {"usage": corps.usage, "empreinte": cf.empreinte_code(_secret(), numero, corps.usage, code),
                                                       "expire": instant + cf.CODE_DUREE, "essais": 0, "envois": envois}}, upsert=True)
        _en_fond(envoyer_code(numero, code))                              # l'envoi ne fait pas attendre la page (règle 7)
        return reponse

    async def _controler_code(numero: str, usage: str, code: str) -> None:
        """Vérifie le code reçu ; un code faux compte un essai (5 au plus), un code juste est détruit (usage unique)."""
        cle = f"{usage}:{numero}"
        fiche = await codes.find_one({"_id": cle})
        juste, message = cf.verifier_code(fiche, _secret(), numero, usage, code, time.time())
        if not juste:
            if fiche and fiche.get("empreinte"):
                await codes.update_one({"_id": cle}, {"$inc": {"essais": 1}})
            raise HTTPException(status_code=400, detail=message)
        await codes.update_one({"_id": cle}, {"$unset": {"empreinte": "", "expire": ""}, "$set": {"essais": 0}})

    @api.post("/centre/public/inscription", tags=["Centre de formations"])
    async def inscription(corps: Inscription, request: Request):
        """Création du compte d'apprenant : le numéro WhatsApp est PROUVÉ par le code reçu ; e-mail et numéro uniques."""
        await _preparer()
        numero = cf.normaliser_whatsapp(corps.whatsapp, corps.indicatif)
        if not numero:
            raise HTTPException(status_code=400, detail="Numéro WhatsApp invalide.")
        email = str(corps.email).strip().lower()
        await _controler_code(numero, "inscription", corps.code)
        deja_email, deja_numero = await asyncio.gather(db.users.find_one({"email": email}, {"_id": 0, "id": 1}), _compte_du_numero(numero))
        if deja_email:
            raise HTTPException(status_code=409, detail="Un compte existe déjà avec cet e-mail : connectez-vous.")
        if deja_numero:
            raise HTTPException(status_code=409, detail="Ce numéro WhatsApp a déjà un compte : connectez-vous par code WhatsApp.")
        hacher = hash_password
        if hacher is None:
            import auth
            hacher = auth.hash_password
        maintenant = _iso()
        compte = {"id": str(uuid.uuid4()), "email": email, "full_name": cf.texte_propre(corps.full_name, 80), "role": cf.ROLE_APPRENANT,
                  "phone": f"+{numero}", "phone_digits": numero, "whatsapp": f"+{numero}", "whatsapp_verifie_le": maintenant,
                  "account_status": "active", "source": "centre_formations", "created_at": maintenant, "last_login_at": maintenant,
                  "password_hash": await asyncio.to_thread(hacher, corps.password)}       # bcrypt hors de la boucle (≈ 0,25 s)
        await db.users.insert_one(compte.copy())
        await profils.insert_one({"user_id": compte["id"], **_profil_propre(corps, await _logiciels()), "cree_le": maintenant, "maj_le": maintenant})
        return {"access_token": await _ouvrir_session(compte, request), "user": _compte_public(compte)}

    @api.post("/centre/public/connexion", tags=["Centre de formations"])
    async def connexion_par_code(corps: ConnexionCode, request: Request):
        """Connexion par le code reçu sur WhatsApp : apprenant ou tout compte SAWALI actif portant ce numéro (comme /auth/wa-otp)."""
        await _preparer()
        numero = cf.normaliser_whatsapp(corps.whatsapp, corps.indicatif)
        if not numero:
            raise HTTPException(status_code=400, detail="Numéro WhatsApp invalide.")
        await _controler_code(numero, "connexion", corps.code)
        compte = await _compte_du_numero(numero)
        if not compte:
            raise HTTPException(status_code=400, detail="Aucun code en attente pour ce numéro : demandez un code.")
        await _controles_connexion(compte, request)
        await db.users.update_one({"id": compte["id"]}, {"$set": {"last_login_at": _iso(), "last_wa_login_at": _iso()}})
        return {"access_token": await _ouvrir_session(compte, request), "user": _compte_public(compte)}

    # ===================================================================================================================
    # APPRENANT — profil, accueil, tiroir, lecture, progression, évaluation, Liluvine
    # ===================================================================================================================
    @api.get("/centre/moi", tags=["Centre de formations"])
    async def moi(user: dict = Depends(apprenant)):
        """Mon compte et ma fiche d'apprenant. Un compte SAWALI existant (client, administrateur) entre aussi : sa fiche est à compléter."""
        profil, logiciels = await asyncio.gather(profils.find_one({"user_id": user["id"]}, {"_id": 0}), _logiciels())
        client = await db.users.find_one({"id": profil["client_id"]}, CHAMPS_CLIENT) if (profil or {}).get("client_id") else None
        return {"acces": _acces_vu(profil), "client": _client_vu(client), "compte": {"id": user["id"], "full_name": user.get("full_name"), "email": user.get("email"), "role": user.get("role"),
                           "whatsapp": cf.masquer_numero(user.get("whatsapp") or user.get("phone") or "")},
                "profil": profil, "a_completer": profil is None, "admin": _est_super(user),
                "listes": {"secteurs": cf.SECTEURS, "avatars": cf.AVATARS, "logiciels": logiciels}}

    @api.put("/centre/moi", tags=["Centre de formations"])
    async def enregistrer_profil(corps: Profil, user: dict = Depends(apprenant)):
        propre = _profil_propre(corps, await _logiciels())
        await profils.update_one({"user_id": user["id"]}, {"$set": {**propre, "maj_le": _iso()}, "$setOnInsert": {"cree_le": _iso()}}, upsert=True)
        return {"ok": True, "profil": propre}

    def _contenu_public(c: dict, prog: Optional[dict]) -> Dict[str, Any]:
        """Contenu montré à l'apprenant : JAMAIS le chemin du fichier."""
        return {"id": c["id"], "titre": c["titre"], "type": c["type"], "description": c.get("description") or "", "ordre": c.get("ordre") or 0,
                "pages": len(c.get("pages") or []), "avancement": cf.avancement_contenu(c["type"], prog),
                "position": (prog or {}).get("position") or 0, "termine": bool((prog or {}).get("termine")), "vu_le": (prog or {}).get("vu_le")}

    @api.get("/centre/accueil", tags=["Centre de formations"])
    async def accueil(user: dict = Depends(apprenant_actif)):
        """Page d'accueil : les salles et leurs tiroirs, ce que j'ai déjà consulté, où je me suis arrêté, mes évaluations.
        Cinq lectures en parallèle, regroupées en mémoire (règle 7 : pas de lecture par tiroir)."""
        admin = _est_super(user)
        filtre = {} if admin else {"publie": True}
        l_salles, l_tiroirs, l_contenus, l_prog, l_tent, l_quest, l_paie = await asyncio.gather(
            salles.find(filtre, {"_id": 0}).sort("ordre", 1).to_list(200),
            tiroirs.find(filtre, {"_id": 0, "ia": 0}).sort("ordre", 1).to_list(1000),
            contenus.find(filtre, {"_id": 0, "id": 1, "tiroir_id": 1, "titre": 1, "type": 1, "ordre": 1}).sort("ordre", 1).to_list(5000),
            progressions.find({"user_id": user["id"]}, {"_id": 0}).to_list(5000),
            tentatives.find({"user_id": user["id"]}, {"_id": 0, "details": 0}).sort("cree_le", -1).to_list(500),
            questions.aggregate([{"$match": {"statut": "publiee"}}, {"$group": {"_id": "$tiroir_id", "n": {"$sum": 1}}}]).to_list(1000),
            paiements.find({"user_id": user["id"]}, {"_id": 0, "salle_id": 1, "montant": 1}).to_list(2000))
        # Lot 505 — situation de l'apprenant devant chaque salle (gratuite, payée, reste à payer) ; le super-administrateur entre partout
        paie_par_salle: Dict[str, List[dict]] = {}
        for x in l_paie:
            paie_par_salle.setdefault(x["salle_id"], []).append(x)
        situations = {s["id"]: ({**cf.situation_salle(s, paie_par_salle.get(s["id"], [])), **({"ouvert": True} if admin else {})}) for s in l_salles}
        prog_par_contenu = {p["contenu_id"]: p for p in l_prog}
        contenus_par_tiroir: Dict[str, List[dict]] = {}
        for c in l_contenus:
            contenus_par_tiroir.setdefault(c["tiroir_id"], []).append(c)
        derniere_tentative: Dict[str, dict] = {}
        for t in l_tent:                                                 # déjà triées de la plus récente à la plus ancienne
            derniere_tentative.setdefault(t["tiroir_id"], t)
        nb_questions = {q["_id"]: q["n"] for q in l_quest}
        titres = {c["id"]: c["titre"] for c in l_contenus}
        cartes, reprendre = {}, []
        for t in l_tiroirs:
            liste = contenus_par_tiroir.get(t["id"], [])
            bilan = cf.avancement_tiroir(liste, prog_par_contenu)
            tent = derniere_tentative.get(t["id"])
            carte = {"id": t["id"], "salle_id": t["salle_id"], "nom": t["nom"], "description": t.get("description") or "", "publie": bool(t.get("publie")),
                     **bilan, "reprendre_titre": titres.get(bilan["reprendre"]), "questions": nb_questions.get(t["id"], 0),
                     "verrou": not situations.get(t["salle_id"], {}).get("ouvert", True),
                     "evaluation": {"pourcentage": tent["pourcentage"], "reussie": tent.get("reussie"), "cree_le": tent["cree_le"]} if tent else None}
            cartes.setdefault(t["salle_id"], []).append(carte)
            if bilan["etat"] == "en cours":
                reprendre.append(carte)
        reprendre.sort(key=lambda c: c["vu_le"] or "", reverse=True)
        termines = sum(1 for p in l_prog if p.get("termine"))
        return {"salles": [{"id": s["id"], "type": s["type"], "nom": s["nom"], "description": s.get("description") or "", "publie": bool(s.get("publie")),
                            "image": (s.get("image") or {}).get("version"), "paiement": situations[s["id"]],
                            "tiroirs": cartes.get(s["id"], [])} for s in l_salles],
                "reprendre": reprendre[:6],
                "bilan": {"contenus_ouverts": len(l_prog), "contenus_termines": termines, "evaluations": len(l_tent),
                          "moyenne": int(round(sum(t["pourcentage"] for t in l_tent) / len(l_tent))) if l_tent else None}}

    async def _tiroir_visible(tiroir_id: str, user: dict) -> dict:
        t = await tiroirs.find_one({"id": tiroir_id}, {"_id": 0})
        if not t or (not t.get("publie") and not _est_super(user)):
            raise HTTPException(status_code=404, detail="Tiroir introuvable")
        if not _est_super(user):
            # Lot 505 — salle payante : le tiroir ne s'ouvre qu'une fois le coût de la salle entièrement payé
            salle = await salles.find_one({"id": t["salle_id"]}, {"_id": 0, "id": 1, "nom": 1, "payant": 1, "cout": 1, "devise": 1})
            if salle and salle.get("payant"):
                situation = cf.situation_salle(salle, await paiements.find({"user_id": user["id"], "salle_id": salle["id"]}, {"_id": 0, "montant": 1}).to_list(500))
                if not situation["ouvert"]:
                    raise HTTPException(status_code=402, detail=f"La salle « {salle['nom']} » est payante : il reste {situation['reste']} {situation['devise']} à régler. Contactez SAWALI.")
        return t

    @api.get("/centre/tiroirs/{tiroir_id}", tags=["Centre de formations"])
    async def tiroir(tiroir_id: str, user: dict = Depends(apprenant_actif)):
        """Un tiroir : ses contenus avec mon avancement, les explications et points d'attention PUBLIÉS, mes évaluations."""
        t = await _tiroir_visible(tiroir_id, user)
        filtre = {"tiroir_id": tiroir_id} if _est_super(user) else {"tiroir_id": tiroir_id, "publie": True}
        liste, l_prog, l_tent, nb, salle = await asyncio.gather(
            contenus.find(filtre, {"_id": 0, "chemin": 0, "texte": 0, "transcription": 0, "texte_extrait": 0}).sort("ordre", 1).to_list(500),
            progressions.find({"user_id": user["id"], "tiroir_id": tiroir_id}, {"_id": 0}).to_list(500),
            tentatives.find({"user_id": user["id"], "tiroir_id": tiroir_id}, {"_id": 0, "details": 0}).sort("cree_le", -1).to_list(20),
            questions.count_documents({"tiroir_id": tiroir_id, "statut": "publiee"}),
            salles.find_one({"id": t["salle_id"]}, {"_id": 0, "nom": 1, "type": 1}))
        prog = {p["contenu_id"]: p for p in l_prog}
        ia = t.get("ia") or {}
        publie = bool(ia.get("publie"))
        return {"tiroir": {"id": t["id"], "nom": t["nom"], "description": t.get("description") or "", "salle": salle or {}},
                "contenus": [{**_contenu_public(c, prog.get(c["id"])),
                              "explication": ((c.get("ia") or {}).get("resume") or "") if publie else "",
                              "points": ((c.get("ia") or {}).get("points") or []) if publie else []} for c in liste],
                "bilan": cf.avancement_tiroir(liste, prog),
                "explications": {"resume": ia.get("resume") or "", "points": ia.get("points") or []} if publie else None,
                "questions": nb, "tentatives": l_tent, "seuil_reussite": cf.SEUIL_REUSSITE}

    async def _contenu_visible(contenu_id: str, user: dict) -> dict:
        c = await contenus.find_one({"id": contenu_id}, {"_id": 0})
        if not c or (not c.get("publie") and not _est_super(user)):
            raise HTTPException(status_code=404, detail="Contenu introuvable")
        await _tiroir_visible(c["tiroir_id"], user)
        return c

    @api.get("/centre/contenus/{contenu_id}/acces", tags=["Centre de formations"])
    async def acces_contenu(contenu_id: str, user: dict = Depends(apprenant_actif)):
        """Ouvre un contenu : rend un jeton de lecture court (lié à moi et à ce contenu) et l'endroit où je m'étais arrêté."""
        c = await _contenu_visible(contenu_id, user)
        prog = await progressions.find_one({"user_id": user["id"], "contenu_id": contenu_id}, {"_id": 0})
        return {"id": c["id"], "titre": c["titre"], "type": c["type"], "pages": len(c.get("pages") or []),
                "texte": c.get("texte") or "" if c["type"] == "texte" else "",
                "jeton": cf.creer_jeton_media(_secret(), user["id"], contenu_id, time.time()),
                "position": (prog or {}).get("position") or 0, "termine": bool((prog or {}).get("termine")),
                "filigrane": f"{user.get('full_name') or ''} · {cf.masquer_numero(user.get('whatsapp') or user.get('phone') or '')}"}

    @api.get("/centre/media/{contenu_id}", tags=["Centre de formations"])
    async def media(contenu_id: str, request: Request, j: str = "", page: int = 0):
        """Sert le fichier d'un contenu à un jeton de lecture valable : vidéo et son PAR MORCEAUX (on peut avancer et reprendre),
        image, ou UNE page de PDF en image. Jamais mis en cache, jamais proposé au téléchargement."""
        if not cf.lire_jeton_media(_secret(), j, contenu_id, time.time()):
            raise HTTPException(status_code=403, detail="Lien de lecture expiré : rouvrez le contenu.")
        c = await contenus.find_one({"id": contenu_id}, {"_id": 0, "chemin": 1, "mime": 1, "taille": 1, "pages": 1, "type": 1})
        if not c:
            raise HTTPException(status_code=404, detail="Contenu introuvable")
        entetes = {"Cache-Control": "private, no-store", "Content-Disposition": "inline", "X-Content-Type-Options": "nosniff",
                   "Accept-Ranges": "bytes"}
        try:
            if c["type"] == "pdf":
                pages = c.get("pages") or []
                if not 1 <= page <= len(pages):
                    raise HTTPException(status_code=404, detail="Page introuvable")
                return Response(content=await magasin.lire(pages[page - 1]), media_type="image/jpeg", headers=entetes)
            if not c.get("chemin"):
                raise HTTPException(status_code=404, detail="Ce contenu n'a pas de fichier")
            taille, mime = int(c.get("taille") or 0), c.get("mime") or "application/octet-stream"
            if c["type"] == "image":
                return Response(content=await magasin.lire(c["chemin"]), media_type=mime, headers=entetes)
            plage = cf.plage_demandee(request.headers.get("range"), taille)
            if plage:                                                    # le lecteur demande un morceau : 2 Mo au plus par réponse
                debut, fin = plage[0], min(plage[1], plage[0] + MORCEAU - 1)
                octets = await magasin.lire_plage(c["chemin"], debut, fin)
                return Response(content=octets, status_code=206, media_type=mime,
                                headers={**entetes, "Content-Range": f"bytes {debut}-{debut + len(octets) - 1}/{taille}"})

            async def flux():                                            # lecture complète demandée : envoyée morceau par morceau
                position = 0
                while position < taille:
                    morceau = await magasin.lire_plage(c["chemin"], position, min(position + MORCEAU, taille) - 1)
                    if not morceau:
                        break
                    position += len(morceau)
                    yield morceau
            return StreamingResponse(flux(), media_type=mime, headers={**entetes, "Content-Length": str(taille)})
        except FileNotFoundError:
            raise HTTPException(status_code=404, detail="Fichier absent du stockage")

    @api.post("/centre/contenus/{contenu_id}/progression", tags=["Centre de formations"])
    async def noter_progression(contenu_id: str, corps: Progression, user: dict = Depends(apprenant_actif)):
        """Enregistre où j'en suis (appelée par le lecteur toutes les 10 secondes, à la pause et à la fermeture) :
        on peut interrompre à tout moment et reprendre au même endroit. Un contenu terminé le reste."""
        c = await _contenu_visible(contenu_id, user)
        v = cf.progression_validee(c["type"], corps.position, corps.duree, corps.termine, len(c.get("pages") or []))
        maintenant = _iso()
        avant = await progressions.find_one({"user_id": user["id"], "contenu_id": contenu_id}, {"_id": 0, "termine": 1})
        v["termine"] = v["termine"] or bool((avant or {}).get("termine"))
        await progressions.update_one({"user_id": user["id"], "contenu_id": contenu_id},
                                      {"$set": {**v, "tiroir_id": c["tiroir_id"], "vu_le": maintenant}, "$setOnInsert": {"premier_le": maintenant}},
                                      upsert=True)
        return {"ok": True, **v, "avancement": cf.avancement_contenu(c["type"], v)}

    async def _questions_publiees(tiroir_id: str) -> List[dict]:
        return await questions.find({"tiroir_id": tiroir_id, "statut": "publiee"}, {"_id": 0}).sort("ordre", 1).to_list(100)

    @api.get("/centre/tiroirs/{tiroir_id}/evaluation", tags=["Centre de formations"])
    async def evaluation(tiroir_id: str, user: dict = Depends(apprenant_actif)):
        """Les questions de l'évaluation, SANS les réponses. On peut la passer avant, pendant ou après les contenus."""
        await _tiroir_visible(tiroir_id, user)
        return {"questions": [cf.question_pour_apprenant(q, False) for q in await _questions_publiees(tiroir_id)], "seuil_reussite": cf.SEUIL_REUSSITE}

    @api.get("/centre/tiroirs/{tiroir_id}/reponses", tags=["Centre de formations"])
    async def reponses(tiroir_id: str, user: dict = Depends(apprenant_actif)):
        """Le corrigé (bonnes réponses et explications), consultable à tout moment : « commencer par les réponses » est permis.
        La consultation est notée : une évaluation passée APRÈS avoir lu le corrigé le dit au super-administrateur (règle 21)."""
        await _tiroir_visible(tiroir_id, user)
        await echanges.update_one({"_id": f"corrige:{user['id']}:{tiroir_id}"},
                                  {"$set": {"genre": "corrige", "user_id": user["id"], "tiroir_id": tiroir_id, "cree_le": _iso()}}, upsert=True)
        return {"questions": [cf.question_pour_apprenant(q, True) for q in await _questions_publiees(tiroir_id)]}

    @api.post("/centre/tiroirs/{tiroir_id}/evaluation", tags=["Centre de formations"])
    async def passer_evaluation(tiroir_id: str, corps: Reponses, user: dict = Depends(apprenant_actif)):
        """Corrige mon évaluation : note, corrigé question par question, contenus à revoir."""
        await _tiroir_visible(tiroir_id, user)
        liste, corrige_vu = await asyncio.gather(_questions_publiees(tiroir_id), echanges.find_one({"_id": f"corrige:{user['id']}:{tiroir_id}"}))
        if not liste:
            raise HTTPException(status_code=400, detail="Ce tiroir n'a pas encore d'évaluation.")
        resultat = cf.corriger(liste, corps.reponses)
        titres = {c["id"]: c["titre"] for c in await contenus.find({"id": {"$in": resultat["a_revoir"]}}, {"_id": 0, "id": 1, "titre": 1}).to_list(100)}
        fiche = {"id": str(uuid.uuid4()), "user_id": user["id"], "tiroir_id": tiroir_id, "cree_le": _iso(), "corrige_vu_avant": bool(corrige_vu),
                 **{k: resultat[k] for k in ("score", "total", "pourcentage", "reussie", "details")}}
        await tentatives.insert_one(fiche.copy())
        return {**resultat, "a_revoir": [{"id": i, "titre": titres.get(i, "")} for i in resultat["a_revoir"] if i in titres],
                "questions": [cf.question_pour_apprenant(q, True) for q in liste], "seuil_reussite": cf.SEUIL_REUSSITE}

    @api.post("/centre/tiroirs/{tiroir_id}/liluvine", tags=["Centre de formations"])
    async def demander_a_liluvine(tiroir_id: str, corps: QuestionLiluvine, user: dict = Depends(apprenant_actif)):
        """Liluvine répond à ma question à partir des notes du tiroir (20 questions par heure). La question est gardée :
        les questions des apprenants montrent au super-administrateur ce qui n'est pas clair."""
        t = await _tiroir_visible(tiroir_id, user)
        depuis = datetime.fromtimestamp(time.time() - 3600, timezone.utc).isoformat()
        if await echanges.count_documents({"genre": "question", "user_id": user["id"], "cree_le": {"$gte": depuis}}) >= cf.LILUVINE_PAR_HEURE:
            raise HTTPException(status_code=429, detail="Vous avez posé beaucoup de questions : reprenez dans une heure.")
        liste = await contenus.find({"tiroir_id": tiroir_id, "publie": True}, {"_id": 0, "chemin": 0, "pages": 0}).sort("ordre", 1).to_list(200)
        question = cf.texte_propre(corps.question, 600)
        try:
            reponse = await appeler_ia(cf.LILUVINE_SYSTEME, f"NOTES DU TIROIR\n{cf.notes_du_tiroir(t, liste)}\n\nQUESTION DE L'APPRENANT\n{question}", [], 700)
        except Exception as exc:  # noqa: BLE001
            logger.warning("[centre] Liluvine : %s", exc)
            raise HTTPException(status_code=503, detail="Liluvine n'est pas disponible pour le moment : réessayez dans un instant.")
        reponse = cf.texte_propre(reponse, 3000)
        await echanges.insert_one({"_id": str(uuid.uuid4()), "genre": "question", "user_id": user["id"], "tiroir_id": tiroir_id,
                                   "question": question, "reponse": reponse, "cree_le": _iso()})
        return {"reponse": reponse}

    # ===================================================================================================================
    # SUPER-ADMINISTRATEUR — salles, tiroirs, contenus, IA, questions, apprenants
    # ===================================================================================================================
    @api.get("/centre/admin/arbre", tags=["Centre de formations"])
    async def arbre(_: dict = Depends(super_admin)):
        """Toutes les salles, tous les tiroirs et tous les contenus (publiés ou non), avec le nombre de questions."""
        l_salles, l_tiroirs, l_contenus, l_quest = await asyncio.gather(
            salles.find({}, {"_id": 0}).sort("ordre", 1).to_list(200),
            tiroirs.find({}, {"_id": 0}).sort("ordre", 1).to_list(1000),
            contenus.find({}, {"_id": 0, "chemin": 0, "pages": 0, "texte_extrait": 0}).sort("ordre", 1).to_list(5000),
            questions.aggregate([{"$group": {"_id": {"t": "$tiroir_id", "s": "$statut"}, "n": {"$sum": 1}}}]).to_list(2000))
        compte = {}
        for q in l_quest:
            compte.setdefault(q["_id"]["t"], {})[q["_id"]["s"]] = q["n"]
        for s_ in l_salles:
            s_["image"] = (s_.get("image") or {}).get("version")
        for t in l_tiroirs:
            t["questions_publiees"], t["questions_brouillon"] = compte.get(t["id"], {}).get("publiee", 0), compte.get(t["id"], {}).get("brouillon", 0)
        return {"salles": l_salles, "tiroirs": l_tiroirs, "contenus": l_contenus, "stockage": magasin.disponible(),
                "types_salle": cf.TYPES_SALLE, "types_contenu": cf.TYPES_CONTENU, "devise": cf.DEVISE_DEFAUT,
                "tailles_max_mo": {k: v // (1024 * 1024) for k, v in cf.TAILLE_MAX.items()},
                "extensions": {k: sorted(v) for k, v in cf.EXTENSIONS.items()}}

    @api.post("/centre/admin/salles", tags=["Centre de formations"])
    async def creer_salle(corps: Salle, _: dict = Depends(super_admin)):
        fiche = {"id": str(uuid.uuid4()), **corps.model_dump(), "nom": cf.texte_propre(corps.nom, 80), "cree_le": _iso(), "maj_le": _iso()}
        await salles.insert_one(fiche.copy())
        return fiche

    @api.put("/centre/admin/salles/{salle_id}", tags=["Centre de formations"])
    async def modifier_salle(salle_id: str, corps: Salle, _: dict = Depends(super_admin)):
        r = await salles.update_one({"id": salle_id}, {"$set": {**corps.model_dump(), "maj_le": _iso()}})
        if not r.matched_count:
            raise HTTPException(status_code=404, detail="Salle introuvable")
        return {"ok": True}

    @api.delete("/centre/admin/salles/{salle_id}", tags=["Centre de formations"])
    async def supprimer_salle(salle_id: str, _: dict = Depends(super_admin)):
        """Une salle ne se supprime que VIDE (on ne perd pas des tiroirs par un clic)."""
        if await tiroirs.count_documents({"salle_id": salle_id}):
            raise HTTPException(status_code=409, detail="Cette salle contient des tiroirs : supprimez-les ou déplacez-les d'abord.")
        await salles.delete_one({"id": salle_id})
        return {"ok": True}

    @api.post("/centre/admin/salles/{salle_id}/image", tags=["Centre de formations"])
    async def deposer_image_salle(salle_id: str, fichier: UploadFile = File(...), _: dict = Depends(super_admin)):
        """Lot 505 — image de présentation d'une salle (jpg, png ou webp, 4 Mo au plus) : elle remplace la précédente."""
        s = await salles.find_one({"id": salle_id}, {"_id": 0, "id": 1, "image": 1})
        if not s:
            raise HTTPException(status_code=404, detail="Salle introuvable")
        if not magasin.disponible():
            raise HTTPException(status_code=503, detail="Stockage des fichiers (Cloudflare R2) non configuré sur le serveur.")
        octets = await fichier.read()
        try:
            ext, mime = cf.controle_fichier("image", fichier.filename or "", len(octets))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        if len(octets) > cf.IMAGE_SALLE_MAX:
            raise HTTPException(status_code=400, detail="Image trop lourde : 4 Mo au plus pour l'image d'une salle.")
        version = uuid.uuid4().hex[:10]                              # nouvelle adresse à chaque image : les navigateurs ne gardent pas l'ancienne
        chemin = f"sawali/centre-formations/salles/{salle_id}-{version}.{ext}"
        await magasin.deposer_octets(chemin, octets, mime)
        await salles.update_one({"id": salle_id}, {"$set": {"image": {"chemin": chemin, "mime": mime, "version": version}, "maj_le": _iso()}})
        if (s.get("image") or {}).get("chemin"):
            _en_fond(magasin.supprimer(s["image"]["chemin"]))
        return {"ok": True, "image": version}

    @api.delete("/centre/admin/salles/{salle_id}/image", tags=["Centre de formations"])
    async def retirer_image_salle(salle_id: str, _: dict = Depends(super_admin)):
        s = await salles.find_one({"id": salle_id}, {"_id": 0, "image": 1})
        await salles.update_one({"id": salle_id}, {"$unset": {"image": ""}})
        if s and (s.get("image") or {}).get("chemin"):
            _en_fond(magasin.supprimer(s["image"]["chemin"]))
        return {"ok": True}

    @api.get("/centre/admin/clients", tags=["Centre de formations"])
    async def clients_sawali(_: dict = Depends(super_admin)):
        """Lot 505 — clients (tenants) de SAWALI à qui rattacher un apprenant : comptes « client » principaux, avec l'état de leur contrat."""
        liste = await db.users.find({"role": "client", "parent_client_id": {"$in": [None, ""]}, "tracked_user_id": {"$in": [None, ""]}}, CHAMPS_CLIENT).to_list(3000)
        vus = [_client_vu(c) for c in liste]
        vus.sort(key=lambda c: cf.sans_accents(c["nom"] or ""))
        return {"clients": vus}

    @api.put("/centre/admin/apprenants/{user_id}", tags=["Centre de formations"])
    async def fixer_fiche_apprenant(user_id: str, corps: FicheApprenant, adm: dict = Depends(super_admin)):
        """Lot 505 — le super-administrateur renseigne le client de l'apprenant et la durée de son accès (illimité ou N jours
        comptés depuis aujourd'hui ; la même durée enregistrée de nouveau ne repart d'aujourd'hui que si « renouveler » est coché)."""
        profil = await profils.find_one({"user_id": user_id}, {"_id": 0})
        if not profil:
            raise HTTPException(status_code=404, detail="Apprenant introuvable")
        client = None
        if corps.client_id:
            client = await db.users.find_one({"id": corps.client_id}, CHAMPS_CLIENT)
            if not client:
                raise HTTPException(status_code=404, detail="Client introuvable")
        jours = corps.acces_jours or None
        maj = {"client_id": corps.client_id or None, "client_renseigne": True, "client_renseigne_le": _iso(), "client_renseigne_par": adm.get("email"),
               "acces_jours": jours, "maj_le": _iso()}
        if not jours:
            maj["acces_debut_s"] = None
        elif jours != profil.get("acces_jours") or corps.renouveler or profil.get("acces_debut_s") is None:
            maj["acces_debut_s"] = time.time()
        await profils.update_one({"user_id": user_id}, {"$set": maj})
        return {"ok": True, "client": _client_vu(client), "acces": _acces_vu({**profil, **maj})}

    async def _transactions_sms() -> List[dict]:
        """Paiements reçus par SMS (module Transactions SMS de SAWALI) du mois en cours et du mois précédent."""
        t = datetime.now(timezone.utc)
        precedent = (t.replace(day=1) - timedelta(days=1)).strftime("%Y-%m")
        sortie: List[dict] = []
        async for d in db.settings.find({"_id": {"$in": [f"transactions-sms:{t.strftime('%Y-%m')}", f"transactions-sms:{precedent}"]}}, {"items": 1}):
            sortie += d.get("items") or []
        return sortie

    async def _situation_paiements(user_id: str) -> Dict[str, Any]:
        l_salles, l_paie = await asyncio.gather(
            salles.find({"payant": True}, {"_id": 0, "id": 1, "nom": 1, "payant": 1, "cout": 1, "devise": 1}).sort("ordre", 1).to_list(200),
            paiements.find({"user_id": user_id}, {"_id": 0}).sort("date", -1).to_list(1000))
        par_salle: Dict[str, List[dict]] = {}
        for x in l_paie:
            par_salle.setdefault(x["salle_id"], []).append(x)
        return {"salles": [{"id": s["id"], "nom": s["nom"], **cf.situation_salle(s, par_salle.get(s["id"], []))} for s in l_salles],
                "paiements": l_paie, "moyens": cf.MOYENS_PAIEMENT}

    @api.get("/centre/admin/apprenants/{user_id}/paiements", tags=["Centre de formations"])
    async def paiements_apprenant(user_id: str, _: dict = Depends(super_admin)):
        """Lot 505 — salles payantes et paiements d'un apprenant : coût, total payé, reste, accès ouvert ou non."""
        return await _situation_paiements(user_id)

    @api.post("/centre/admin/paiements", tags=["Centre de formations"])
    async def enregistrer_paiement(corps: Paiement, adm: dict = Depends(super_admin)):
        """Lot 505 — enregistre un paiement (date, montant, moyen, référence). Si la référence correspond à un SMS de paiement reçu par
        SAWALI (Transactions SMS : même référence, montant suffisant, 14 jours, jamais utilisé), le paiement est marqué « vérifié par SMS » ;
        sinon il reste « déclaré par le super-administrateur » (règle 21 : on affiche ce qui est prouvé)."""
        v = cf.paiement_valide(corps.model_dump())
        if not v:
            raise HTTPException(status_code=400, detail="Paiement incomplet : date, montant et moyen de paiement.")
        profil, salle = await asyncio.gather(profils.find_one({"user_id": corps.user_id}, {"_id": 0, "user_id": 1}),
                                             salles.find_one({"id": corps.salle_id}, {"_id": 0, "id": 1, "payant": 1}))
        if not profil or not salle:
            raise HTTPException(status_code=404, detail="Apprenant ou salle introuvable")
        if not salle.get("payant"):
            raise HTTPException(status_code=400, detail="Cette salle est gratuite : aucun paiement à enregistrer.")
        fiche = {"id": str(uuid.uuid4()), "user_id": corps.user_id, "salle_id": corps.salle_id, **v, "preuve": "declare", "cree_par": adm.get("email"), "cree_le": _iso()}
        if v["reference"]:
            try:
                import pointage_telephone as pt
                deja = {x["sms_k"] async for x in paiements.find({"sms_k": {"$ne": None}}, {"_id": 0, "sms_k": 1})}
                deja |= {x["sms_k"] async for x in db[pt.COL_SOUSCRIPTIONS].find({"sms_k": {"$ne": None}}, {"_id": 0, "sms_k": 1})}
                sms = pt.rapprocher(v["reference"], v["montant"], await _transactions_sms(), deja)
                if sms and sms.get("k"):
                    fiche.update({"preuve": "sms", "sms_k": sms["k"]})
            except Exception as exc:  # noqa: BLE001 — sans rapprochement possible, le paiement reste « déclaré »
                logger.warning("[centre] rapprochement SMS : %s", exc)
        try:
            await paiements.insert_one(fiche.copy())
        except Exception:  # noqa: BLE001 — même SMS pris entre-temps par un autre paiement : gardé comme « déclaré »
            fiche.pop("sms_k", None)
            fiche["preuve"] = "declare"
            await paiements.insert_one(fiche.copy())
        return {"ok": True, "paiement": fiche, **(await _situation_paiements(corps.user_id))}

    @api.delete("/centre/admin/paiements/{paiement_id}", tags=["Centre de formations"])
    async def supprimer_paiement(paiement_id: str, _: dict = Depends(super_admin)):
        """Retire un paiement saisi par erreur (l'accès à la salle se referme si le coût n'est plus couvert)."""
        await paiements.delete_one({"id": paiement_id})
        return {"ok": True}

    @api.post("/centre/admin/tiroirs", tags=["Centre de formations"])
    async def creer_tiroir(corps: Tiroir, _: dict = Depends(super_admin)):
        if not await salles.find_one({"id": corps.salle_id}, {"_id": 0, "id": 1}):
            raise HTTPException(status_code=404, detail="Salle introuvable")
        fiche = {"id": str(uuid.uuid4()), **corps.model_dump(), "nom": cf.texte_propre(corps.nom, 80), "cree_le": _iso(), "maj_le": _iso()}
        await tiroirs.insert_one(fiche.copy())
        return fiche

    @api.put("/centre/admin/tiroirs/{tiroir_id}", tags=["Centre de formations"])
    async def modifier_tiroir(tiroir_id: str, corps: Tiroir, _: dict = Depends(super_admin)):
        if not await salles.find_one({"id": corps.salle_id}, {"_id": 0, "id": 1}):
            raise HTTPException(status_code=404, detail="Salle introuvable")
        r = await tiroirs.update_one({"id": tiroir_id}, {"$set": {**corps.model_dump(), "maj_le": _iso()}})
        if not r.matched_count:
            raise HTTPException(status_code=404, detail="Tiroir introuvable")
        return {"ok": True}

    @api.delete("/centre/admin/tiroirs/{tiroir_id}", tags=["Centre de formations"])
    async def supprimer_tiroir(tiroir_id: str, _: dict = Depends(super_admin)):
        """Un tiroir ne se supprime que VIDE de contenus ; ses questions partent avec lui."""
        if await contenus.count_documents({"tiroir_id": tiroir_id}):
            raise HTTPException(status_code=409, detail="Ce tiroir contient des contenus : supprimez-les d'abord.")
        await asyncio.gather(tiroirs.delete_one({"id": tiroir_id}), questions.delete_many({"tiroir_id": tiroir_id}))
        return {"ok": True}

    @api.post("/centre/admin/contenus", tags=["Centre de formations"])
    async def deposer_contenu(tiroir_id: str = Form(...), titre: str = Form(...), type: str = Form(...), description: str = Form(""),
                              texte: str = Form(""), transcription: str = Form(""), ordre: int = Form(0), publie: bool = Form(False),
                              fichier: Optional[UploadFile] = File(None), _: dict = Depends(super_admin)):
        """Dépose un contenu dans un tiroir. Vidéo, son, image, PDF : un fichier ; texte : le texte saisi.
        Un PDF est découpé en images (une par page) et son texte est gardé pour l'analyse."""
        if type not in cf.TYPES_CONTENU:
            raise HTTPException(status_code=400, detail="Type de contenu inconnu")
        if not await tiroirs.find_one({"id": tiroir_id}, {"_id": 0, "id": 1}):
            raise HTTPException(status_code=404, detail="Tiroir introuvable")
        titre = cf.texte_propre(titre, 120)
        if len(titre) < 2:
            raise HTTPException(status_code=400, detail="Titre trop court")
        fiche = {"id": str(uuid.uuid4()), "tiroir_id": tiroir_id, "titre": titre, "type": type, "description": cf.texte_propre(description, 1000),
                 "texte": cf.texte_propre(texte, 60000) if type == "texte" else "", "transcription": cf.texte_propre(transcription, 60000),
                 "ordre": max(0, min(999, int(ordre))), "publie": bool(publie), "cree_le": _iso(), "maj_le": _iso()}
        if type == "texte":
            if len(fiche["texte"]) < 10:
                raise HTTPException(status_code=400, detail="Saisissez le texte du contenu (10 caractères au moins).")
        else:
            if fichier is None or not fichier.filename:
                raise HTTPException(status_code=400, detail="Choisissez le fichier à déposer.")
            if not magasin.disponible():
                raise HTTPException(status_code=503, detail="Stockage des fichiers (Cloudflare R2) non configuré sur le serveur.")
            taille = fichier.size
            if taille is None:                                           # anciennes versions : taille lue sur le fichier temporaire
                fichier.file.seek(0, 2)
                taille = fichier.file.tell()
                fichier.file.seek(0)
            try:
                ext, mime = cf.controle_fichier(type, fichier.filename, int(taille))
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc))
            base = f"sawali/centre-formations/{tiroir_id}/{fiche['id']}"
            fiche.update({"chemin": f"{base}.{ext}", "mime": mime, "taille": int(taille), "nom_fichier": cf.texte_propre(fichier.filename, 160)})
            if type == "pdf":
                octets = await fichier.read()
                try:
                    decoupe = await asyncio.to_thread(_pages_pdf, octets)        # rendu des pages hors de la boucle
                except ValueError as exc:
                    raise HTTPException(status_code=400, detail=str(exc))
                except Exception:  # noqa: BLE001
                    raise HTTPException(status_code=400, detail="PDF illisible : vérifiez le fichier.")
                chemins = [f"{base}/page-{n:03d}.jpg" for n in range(1, len(decoupe["pages"]) + 1)]
                await magasin.deposer_octets(fiche["chemin"], octets, mime)
                await asyncio.gather(*[magasin.deposer_octets(ch, img, "image/jpeg") for ch, img in zip(chemins, decoupe["pages"])])
                fiche.update({"pages": chemins, "texte_extrait": decoupe["texte"]})
            else:
                await magasin.deposer(fiche["chemin"], fichier.file, mime, int(taille))
        await contenus.insert_one(fiche.copy())
        return {k: v for k, v in fiche.items() if k not in ("chemin", "pages", "texte_extrait")}

    @api.put("/centre/admin/contenus/{contenu_id}", tags=["Centre de formations"])
    async def modifier_contenu(contenu_id: str, corps: ContenuMaj, _: dict = Depends(super_admin)):
        r = await contenus.update_one({"id": contenu_id}, {"$set": {**corps.model_dump(), "maj_le": _iso()}})
        if not r.matched_count:
            raise HTTPException(status_code=404, detail="Contenu introuvable")
        return {"ok": True}

    @api.delete("/centre/admin/contenus/{contenu_id}", tags=["Centre de formations"])
    async def supprimer_contenu(contenu_id: str, _: dict = Depends(super_admin)):
        """Supprime le contenu, ses fichiers et les avancements qui s'y rapportent."""
        c = await contenus.find_one({"id": contenu_id}, {"_id": 0, "chemin": 1, "pages": 1})
        if not c:
            raise HTTPException(status_code=404, detail="Contenu introuvable")
        await asyncio.gather(contenus.delete_one({"id": contenu_id}), progressions.delete_many({"contenu_id": contenu_id}),
                             questions.update_many({"contenu_id": contenu_id}, {"$set": {"contenu_id": None}}))
        for chemin in [c.get("chemin")] + list(c.get("pages") or []):
            if chemin:
                _en_fond(magasin.supprimer(chemin))
        return {"ok": True}

    # ----- Analyse par l'IA ------------------------------------------------------------------------------------------
    async def _analyser(tiroir_id: str) -> None:
        """Lit les contenus du tiroir, les fait comprendre à l'IA, range SES PROPOSITIONS (non publiées) : explication d'ensemble,
        points d'attention, explication par contenu, questions en brouillon. Travail d'arrière-plan : l'écran suit l'état."""
        try:
            t = await tiroirs.find_one({"id": tiroir_id}, {"_id": 0})
            liste = await contenus.find({"tiroir_id": tiroir_id}, {"_id": 0}).sort("ordre", 1).to_list(200)
            blocs, fichiers, sans_matiere = [f"TIROIR : {t['nom']}\n{t.get('description') or ''}"], [], []
            for c in liste:
                matiere = "\n".join(x for x in (c.get("texte"), c.get("transcription"), c.get("texte_extrait")) if x)
                if c["type"] in ("audio", "video") and not c.get("transcription") and c.get("chemin") and int(c.get("taille") or 0) <= 25 * 1024 * 1024:
                    try:                                                 # transcription automatique d'un son ou d'une vidéo courte
                        dit = await transcrire(await magasin.lire(c["chemin"]), c.get("nom_fichier") or f"contenu.{c['chemin'].rsplit('.', 1)[-1]}")
                    except Exception as exc:  # noqa: BLE001
                        logger.warning("[centre] transcription : %s", exc)
                        dit = ""
                    if dit:
                        await contenus.update_one({"id": c["id"]}, {"$set": {"transcription": dit, "transcription_auto": True}})
                        matiere = f"{matiere}\n{dit}".strip()
                images = []
                if c["type"] == "image" and c.get("chemin") and int(c.get("taille") or 0) <= 4 * 1024 * 1024:
                    images = [(c["chemin"], c.get("mime") or "image/jpeg")]
                elif c["type"] == "pdf" and not c.get("texte_extrait"):       # PDF scanné : ses premières pages sont montrées à l'IA
                    images = [(p, "image/jpeg") for p in (c.get("pages") or [])[:4]]
                for chemin, mime in images:
                    if len(fichiers) < 12:
                        fichiers.append({"mime": mime, "b64": base64.b64encode(await magasin.lire(chemin)).decode("ascii")})
                if not matiere and not images and not c.get("description"):
                    sans_matiere.append(c["titre"])
                blocs.append(f"--- CONTENU id={c['id']} · {cf.TYPES_CONTENU[c['type']]} · « {c['titre']} »\n{c.get('description') or ''}\n{matiere[:9000]}"
                             + (f"\n({len(images)} image(s) jointe(s), dans l'ordre des contenus)" if images else ""))
            if len(sans_matiere) == len(liste):
                raise RuntimeError("Aucun contenu lisible par l'IA : ajoutez une description ou une transcription aux vidéos et aux sons.")
            brut = cf.extraire_json(await appeler_ia(cf.ANALYSE_SYSTEME, "\n\n".join(blocs), fichiers, 8000))
            if brut is None:
                raise RuntimeError("Réponse de l'IA illisible : relancez l'analyse.")
            v = cf.analyse_validee(brut, [c["id"] for c in liste])
            maintenant = _iso()
            await tiroirs.update_one({"id": tiroir_id}, {"$set": {"ia": {"etat": "pret", "resume": v["resume"], "points": v["points"], "publie": False,
                                                                        "fini_le": maintenant, "sans_matiere": sans_matiere, "questions": len(v["questions"])}}})
            for cid, e in v["contenus"].items():
                await contenus.update_one({"id": cid}, {"$set": {"ia": e}})
            # Les brouillons d'une analyse précédente sont remplacés ; les questions PUBLIÉES ne sont jamais touchées
            await questions.delete_many({"tiroir_id": tiroir_id, "statut": "brouillon", "origine": "ia"})
            if v["questions"]:
                await questions.insert_many([{"id": str(uuid.uuid4()), "tiroir_id": tiroir_id, **q, "origine": "ia", "statut": "brouillon",
                                              "ordre": n, "cree_le": maintenant} for n, q in enumerate(v["questions"])])
        except Exception as exc:  # noqa: BLE001 — l'erreur est montrée au super-administrateur, jamais avalée
            logger.warning("[centre] analyse du tiroir %s : %s", tiroir_id, exc)
            await tiroirs.update_one({"id": tiroir_id}, {"$set": {"ia.etat": "erreur", "ia.erreur": str(exc)[:300], "ia.fini_le": _iso()}})

    @api.post("/centre/admin/tiroirs/{tiroir_id}/analyser", tags=["Centre de formations"])
    async def analyser(tiroir_id: str, _: dict = Depends(super_admin)):
        """Lance l'analyse du tiroir par l'IA, en arrière-plan (une à la fois par tiroir)."""
        t = await tiroirs.find_one({"id": tiroir_id}, {"_id": 0, "id": 1, "ia": 1})
        if not t:
            raise HTTPException(status_code=404, detail="Tiroir introuvable")
        ia = t.get("ia") or {}
        if ia.get("etat") == "en_cours" and time.time() - float(ia.get("lance_a") or 0) < 900:
            raise HTTPException(status_code=409, detail="Une analyse de ce tiroir est déjà en cours.")
        if not await contenus.count_documents({"tiroir_id": tiroir_id}):
            raise HTTPException(status_code=400, detail="Ce tiroir est vide : déposez d'abord des contenus.")
        await tiroirs.update_one({"id": tiroir_id}, {"$set": {"ia.etat": "en_cours", "ia.lance_a": time.time(), "ia.erreur": None}})
        _en_fond(_analyser(tiroir_id))
        return {"ok": True, "etat": "en_cours"}

    @api.get("/centre/admin/tiroirs/{tiroir_id}/detail", tags=["Centre de formations"])
    async def detail_tiroir(tiroir_id: str, _: dict = Depends(super_admin)):
        """État de l'analyse, explications proposées, questions (brouillons et publiées), difficultés repérées, questions des apprenants."""
        t = await tiroirs.find_one({"id": tiroir_id}, {"_id": 0})
        if not t:
            raise HTTPException(status_code=404, detail="Tiroir introuvable")
        l_quest, l_tent, l_ech, l_cont = await asyncio.gather(
            questions.find({"tiroir_id": tiroir_id}, {"_id": 0}).sort([("statut", -1), ("ordre", 1)]).to_list(300),
            tentatives.find({"tiroir_id": tiroir_id}, {"_id": 0, "details": 1, "pourcentage": 1}).sort("cree_le", -1).to_list(2000),
            echanges.find({"genre": "question", "tiroir_id": tiroir_id}, {"_id": 0, "question": 1, "cree_le": 1}).sort("cree_le", -1).to_list(50),
            contenus.find({"tiroir_id": tiroir_id}, {"_id": 0, "id": 1, "titre": 1, "ia": 1}).sort("ordre", 1).to_list(200))
        return {"tiroir": {"id": t["id"], "nom": t["nom"]}, "ia": t.get("ia") or {"etat": "jamais"}, "questions": l_quest,
                "contenus": l_cont, "difficultes": cf.difficultes([q for q in l_quest if q["statut"] == "publiee"], l_tent),
                "tentatives": len(l_tent), "moyenne": int(round(sum(x["pourcentage"] for x in l_tent) / len(l_tent))) if l_tent else None,
                "questions_apprenants": l_ech}

    @api.put("/centre/admin/tiroirs/{tiroir_id}/explications", tags=["Centre de formations"])
    async def enregistrer_explications(tiroir_id: str, corps: Explications, _: dict = Depends(super_admin)):
        """Le super-administrateur relit, corrige puis PUBLIE (ou retire) les explications et points d'attention du tiroir."""
        points = [cf.texte_propre(p, 400) for p in corps.points if cf.texte_propre(p, 400)]
        r = await tiroirs.update_one({"id": tiroir_id}, {"$set": {"ia.resume": cf.texte_propre(corps.resume, 3000), "ia.points": points,
                                                                 "ia.publie": bool(corps.publie), "ia.relu_le": _iso()}})
        if not r.matched_count:
            raise HTTPException(status_code=404, detail="Tiroir introuvable")
        return {"ok": True}

    def _question_propre(corps: Question) -> Dict[str, Any]:
        v = cf.question_validee(corps.model_dump())
        if not v:
            raise HTTPException(status_code=400, detail="Question incomplète : un énoncé, 2 à 6 choix différents, une bonne réponse.")
        return {**v, "statut": "publiee" if corps.publiee else "brouillon"}

    @api.post("/centre/admin/tiroirs/{tiroir_id}/questions", tags=["Centre de formations"])
    async def creer_question(tiroir_id: str, corps: Question, _: dict = Depends(super_admin)):
        if not await tiroirs.find_one({"id": tiroir_id}, {"_id": 0, "id": 1}):
            raise HTTPException(status_code=404, detail="Tiroir introuvable")
        fiche = {"id": str(uuid.uuid4()), "tiroir_id": tiroir_id, **_question_propre(corps), "origine": "manuel",
                 "ordre": await questions.count_documents({"tiroir_id": tiroir_id}), "cree_le": _iso()}
        await questions.insert_one(fiche.copy())
        return fiche

    @api.put("/centre/admin/questions/{question_id}", tags=["Centre de formations"])
    async def modifier_question(question_id: str, corps: Question, _: dict = Depends(super_admin)):
        r = await questions.update_one({"id": question_id}, {"$set": {**_question_propre(corps), "maj_le": _iso()}})
        if not r.matched_count:
            raise HTTPException(status_code=404, detail="Question introuvable")
        return {"ok": True}

    @api.post("/centre/admin/tiroirs/{tiroir_id}/questions/publier", tags=["Centre de formations"])
    async def publier_brouillons(tiroir_id: str, _: dict = Depends(super_admin)):
        """Publie d'un coup tous les brouillons du tiroir (après relecture)."""
        r = await questions.update_many({"tiroir_id": tiroir_id, "statut": "brouillon"}, {"$set": {"statut": "publiee", "maj_le": _iso()}})
        return {"ok": True, "publiees": r.modified_count}

    @api.delete("/centre/admin/questions/{question_id}", tags=["Centre de formations"])
    async def supprimer_question(question_id: str, _: dict = Depends(super_admin)):
        await questions.delete_one({"id": question_id})
        return {"ok": True}

    @api.get("/centre/admin/apprenants", tags=["Centre de formations"])
    async def apprenants(_: dict = Depends(super_admin)):
        """Les inscrits et leur parcours : contenus ouverts et terminés, évaluations, moyenne, dernière visite.
        Quatre lectures en bloc (aucune lecture par apprenant : règle 7)."""
        l_profils, l_prog, l_tent, l_paie = await asyncio.gather(
            profils.find({}, {"_id": 0}).to_list(5000),
            progressions.aggregate([{"$group": {"_id": "$user_id", "ouverts": {"$sum": 1}, "termines": {"$sum": {"$cond": ["$termine", 1, 0]}},
                                                "vu_le": {"$max": "$vu_le"}}}]).to_list(5000),
            tentatives.aggregate([{"$group": {"_id": "$user_id", "n": {"$sum": 1}, "moyenne": {"$avg": "$pourcentage"},
                                              "corrige_vu": {"$sum": {"$cond": ["$corrige_vu_avant", 1, 0]}}}}]).to_list(5000),
            paiements.aggregate([{"$group": {"_id": "$user_id", "total": {"$sum": "$montant"}}}]).to_list(5000))
        paye = {x["_id"]: x["total"] for x in l_paie}
        ids_clients = list({p["client_id"] for p in l_profils if p.get("client_id")})
        clients = {c["id"]: c for c in await db.users.find({"id": {"$in": ids_clients}}, CHAMPS_CLIENT).to_list(3000)} if ids_clients else {}
        ids = [p["user_id"] for p in l_profils]
        comptes = {u["id"]: u for u in await db.users.find({"id": {"$in": ids}}, {"_id": 0, "id": 1, "full_name": 1, "email": 1, "whatsapp": 1, "role": 1,
                                                                                  "created_at": 1, "whatsapp_verifie_le": 1, "account_status": 1}).to_list(5000)}
        prog, tent = {p["_id"]: p for p in l_prog}, {t["_id"]: t for t in l_tent}
        lignes = []
        for p in l_profils:
            u = comptes.get(p["user_id"])
            if not u:
                continue
            g, e = prog.get(u["id"], {}), tent.get(u["id"], {})
            lignes.append({"id": u["id"], "nom": u.get("full_name"), "email": u.get("email"), "whatsapp": u.get("whatsapp") or "",
                           "whatsapp_verifie": bool(u.get("whatsapp_verifie_le")), "role": u.get("role"), "statut": u.get("account_status"),
                           "secteur": p.get("secteur"), "a_apprendre": p.get("a_apprendre") or [], "utilises": p.get("utilises") or [],
                           "avatar": p.get("avatar"), "inscrit_le": u.get("created_at"), "ouverts": g.get("ouverts", 0), "termines": g.get("termines", 0),
                           "vu_le": g.get("vu_le"), "evaluations": e.get("n", 0), "corrige_vu_avant": e.get("corrige_vu", 0),
                           "moyenne": int(round(e["moyenne"])) if e.get("moyenne") is not None else None,
                           "client": _client_vu(clients.get(p.get("client_id"))), "client_renseigne": bool(p.get("client_renseigne")),
                           "acces": _acces_vu(p), "paye": int(paye.get(u["id"], 0))})
        return {"apprenants": lignes}
