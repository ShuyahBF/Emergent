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

import centre_attestations as ca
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


class TarifClient(BaseModel):
    """Lot 634 — prix d'une salle pour les apprenants d'un client (0 = gratuit pour ce client)."""
    client_id: str = Field(min_length=1, max_length=80)
    cout: int = Field(ge=0, le=100_000_000)


class Echeance(BaseModel):
    """Lot 634 — une tranche de l'échéancier : à payer avant la fin de cette date."""
    date: str = Field(min_length=10, max_length=10)
    montant: int = Field(gt=0, le=100_000_000)


class PaiementDeclare(BaseModel):
    """Lot 634 — paiement déclaré par l'apprenant lui-même : la référence de la transaction est obligatoire."""
    date: str = Field(min_length=10, max_length=10)
    montant: int = Field(gt=0, le=100_000_000)
    moyen: str = Field(min_length=2, max_length=20)
    reference: str = Field(min_length=1, max_length=60)


class DecisionPaiement(BaseModel):
    accepte: bool
    motif: str = Field(default="", max_length=200)


class Salle(BaseModel):
    type: str = Field(pattern="^(formation|demonstration|presentation)$")
    nom: str = Field(min_length=2, max_length=80)
    description: str = Field(default="", max_length=600)
    ordre: int = Field(default=0, ge=0, le=999)
    publie: bool = False
    payant: bool = False                                          # lot 505 : salle gratuite ou payante
    cout: int = Field(default=0, ge=0, le=100_000_000)            # coût de la salle (devise : FCFA)
    tarifs_clients: List[TarifClient] = Field(default_factory=list, max_length=100)       # lot 634 : prix propre à un client
    echeances: List[Echeance] = Field(default_factory=list, max_length=12)                # lot 634 : paiement en plusieurs tranches


class FicheApprenant(BaseModel):
    """Lot 505 — ce que le super-administrateur fixe pour un apprenant : son client (tenant) et la durée de son accès."""
    client_id: Optional[str] = Field(default=None, max_length=80)        # None = aucun client
    acces_jours: Optional[int] = Field(default=None, ge=0, le=cf.ACCES_JOURS_MAX)   # None ou 0 = accès illimité
    renouveler: bool = False                                              # repartir d'aujourd'hui pour la même durée
    acces_decision: str = Field(default="auto", pattern="^(auto|autorise|bloque)$")   # lot 506 : contrat expiré = bloqué par défaut


class DecisionAcces(BaseModel):
    """Lot 506 — prolonger, fixer une date limite, rendre illimité, révoquer ou rétablir l'accès d'un apprenant, avec son motif."""
    action: str = Field(pattern="^(prolonger|date_limite|illimite|revoquer|retablir)$")
    jours: Optional[int] = Field(default=None, ge=1, le=cf.ACCES_JOURS_MAX)
    date: Optional[str] = Field(default=None, max_length=10)
    motif: str = Field(default="", max_length=300)                       # ex. « promesse de paiement au 15/12 »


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


class Examen(BaseModel):
    """Lot 506 — évaluation programmée : début (heure du Burkina Faso), durée (1 h par défaut), tolérance de retard (15 min par défaut)."""
    titre: str = Field(default="Évaluation", max_length=120)
    debut: str = Field(min_length=16, max_length=19)                     # AAAA-MM-JJTHH:MM
    duree_min: int = Field(default=60, ge=15, le=480)
    tolerance_min: int = Field(default=15, ge=0, le=60)


class Annotations(BaseModel):
    """Lot 506 — formes posées sur une vidéo ou une image (nettoyées par cf.annotations_valides)."""
    annotations: List[Dict[str, Any]] = Field(default_factory=list)
    duree: Optional[float] = Field(default=None, ge=0, le=86400)         # durée de la vidéo lue par le navigateur (bornage des moments)


class ConsigneExamen(BaseModel):
    consigne: str = Field(default="", max_length=400)                    # ex. « la semaine prochaine, le matin, 2 heures »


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


class VoixElevenLabs:
    """Lot 506 — voix clonée du super-administrateur chez ElevenLabs (clé ELEVENLABS_API_KEY du serveur, jamais envoyée au navigateur) :
    clonage à partir d'un échantillon, lecture d'un texte par cette voix (MP3), suppression."""
    BASE = "https://api.elevenlabs.io/v1"

    def _cle(self) -> str:
        return os.environ.get("ELEVENLABS_API_KEY", "").strip()

    def disponible(self) -> bool:
        return bool(self._cle())

    async def cloner(self, nom: str, octets: bytes, nom_fichier: str, mime: str) -> str:
        import httpx
        async with httpx.AsyncClient(timeout=120) as http:
            rep = await http.post(f"{self.BASE}/voices/add", headers={"xi-api-key": self._cle()},
                                  data={"name": nom, "description": "Voix du centre de formations SAWALI"}, files={"files": (nom_fichier, octets, mime)})
        if rep.status_code != 200 or not (rep.json() or {}).get("voice_id"):
            raise RuntimeError(f"ElevenLabs a refusé le clonage (HTTP {rep.status_code}) : vérifiez l'offre du compte et l'échantillon.")
        return rep.json()["voice_id"]

    async def lire(self, voice_id: str, texte: str) -> bytes:
        import httpx
        async with httpx.AsyncClient(timeout=180) as http:
            rep = await http.post(f"{self.BASE}/text-to-speech/{voice_id}", params={"output_format": "mp3_44100_128"},
                                  headers={"xi-api-key": self._cle()}, json={"text": texte, "model_id": "eleven_multilingual_v2"})
        if rep.status_code != 200:
            raise RuntimeError(f"ElevenLabs a refusé la lecture (HTTP {rep.status_code}) : crédits épuisés ou voix supprimée.")
        return rep.content

    async def supprimer(self, voice_id: str) -> None:
        import httpx
        async with httpx.AsyncClient(timeout=30) as http:
            await http.delete(f"{self.BASE}/voices/{voice_id}", headers={"xi-api-key": self._cle()})


async def _lire_media_story(db, asset: dict):
    """Octets et type d'un média de la bibliothèque du Story Studio (fichier local du serveur d'abord, sinon stockage R2)."""
    from pathlib import Path
    import mimetypes
    import object_storage
    chemin = asset.get("file_path")
    nom = str(chemin or asset.get("storage_path") or "")
    mime = mimetypes.guess_type(nom)[0] or ("video/mp4" if asset.get("kind") == "video" else "image/png")
    if chemin and Path(chemin).exists():
        return await asyncio.to_thread(Path(chemin).read_bytes), mime
    if asset.get("storage_path"):
        octets, _type = await object_storage.get_object(asset["storage_path"])
        return octets, mime
    raise FileNotFoundError("Média expiré dans le Story Studio : régénérez-le.")


def setup_centre_formation_routes(*, db, api, get_current_user, hash_password: Optional[Callable[[str], str]] = None,
                                  creer_jeton: Optional[Callable[..., Awaitable[str]]] = None, stockage: Any = None,
                                  envoyer_code: Optional[Callable[..., Awaitable[bool]]] = None,
                                  appeler_ia: Optional[Callable[..., Awaitable[str]]] = None,
                                  transcrire: Optional[Callable[..., Awaitable[str]]] = None,
                                  est_super_admin: Optional[Callable[[dict], bool]] = None,
                                  avant_connexion: Optional[Callable[..., Awaitable[None]]] = None,
                                  etat_contrat: Optional[Callable[[dict], Optional[dict]]] = None,
                                  voix_ia: Any = None, lire_story: Optional[Callable[..., Awaitable[Any]]] = None,
                                  envoyeurs: Optional[tuple] = None) -> None:
    """Branche les routes du centre. Les paramètres facultatifs servent aux tests (stockage en mémoire, faux envoi WhatsApp, fausse IA)."""
    salles, tiroirs, contenus, questions = db[cf.COL_SALLES], db[cf.COL_TIROIRS], db[cf.COL_CONTENUS], db[cf.COL_QUESTIONS]
    profils, progressions, tentatives = db[cf.COL_PROFILS], db[cf.COL_PROGRESSIONS], db[cf.COL_TENTATIVES]
    codes, echanges, paiements = db[cf.COL_CODES], db[cf.COL_ECHANGES], db[cf.COL_PAIEMENTS]
    visites = db[cf.COL_VISITES]
    sessions, journal_acces = db[cf.COL_SESSIONS], db[cf.COL_JOURNAL_ACCES]
    examens, passages = db[cf.COL_EXAMENS], db[cf.COL_PASSAGES]
    attestations = db[ca.COL_ATTESTATIONS]          # lot 633
    voix = voix_ia or VoixElevenLabs()
    lire_story = lire_story or (lambda asset: _lire_media_story(db, asset))
    ids_super: set = set()                          # super-administrateurs déjà vus : jamais comptés dans les statistiques
    cache_clients: Dict[str, Any] = {}              # client → (instant, fiche) : gardé 60 s (lu à chaque appel d'un apprenant rattaché)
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
            await visites.create_index([("jour", 1), ("user_id", 1)], name="ix_cf_visite_jour")
            await sessions.create_index([("user_id", 1), ("fin_s", -1)], name="ix_cf_session_apprenant")
            await sessions.create_index("fin_s", name="ix_cf_session_fin")
            await journal_acces.create_index([("user_id", 1), ("le", -1)], name="ix_cf_journal_apprenant")
            await examens.create_index([("tiroir_id", 1), ("debut_s", 1)], name="ix_cf_examen_tiroir")
            await tentatives.create_index([("user_id", 1), ("examen_id", 1)], name="ix_cf_tentative_examen")
            await progressions.create_index("vu_le", name="ix_cf_progression_date")
            await tentatives.create_index("cree_le", name="ix_cf_tentative_date")
            await attestations.create_index("code", unique=True, name="ux_cf_attestation_code")
            await attestations.create_index([("user_id", 1), ("tiroir_id", 1)], unique=True, name="ux_cf_attestation_apprenant")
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

    async def _client_cache(client_id: Optional[str]) -> Optional[dict]:
        """Fiche du client d'un apprenant, gardée 60 secondes (règle 7 : pas une lecture de plus à chaque clic)."""
        if not client_id:
            return None
        c = cache_clients.get(client_id)
        if c and time.monotonic() - c[0] < 60:
            return c[1]
        fiche = await db.users.find_one({"id": client_id}, CHAMPS_CLIENT)
        if len(cache_clients) > 2000:
            cache_clients.clear()
        cache_clients[client_id] = (time.monotonic(), fiche)
        return fiche

    async def _blocage(user: dict, profil: Optional[dict]) -> Dict[str, Any]:
        """Lot 506 — l'apprenant est-il bloqué ? (décision du super-administrateur, durée dépassée, contrat du client expiré)."""
        if _est_super(user):
            return {"bloque": False, "motif": None, "message": ""}
        client = await _client_cache((profil or {}).get("client_id"))
        return cf.blocage_apprenant(profil, _contrat(client) if client else None, time.time())

    async def apprenant_actif(user: dict = Depends(get_current_user)) -> dict:
        """Apprenant autorisé à entrer dans les salles : ni bloqué par le super-administrateur, ni hors de sa durée d'accès, ni
        rattaché à un client dont le contrat est expiré (bloqué PAR DÉFAUT, sauf décision « autorisé » du super-administrateur).
        Le super-administrateur n'est jamais limité ; « Mon compte » (/centre/moi) reste ouvert pour lire le motif."""
        await _preparer()
        if not _est_super(user):
            profil = await profils.find_one({"user_id": user["id"]}, {"_id": 0, "acces_jours": 1, "acces_debut_s": 1, "acces_decision": 1, "client_id": 1})
            etat = await _blocage(user, profil)
            if etat["bloque"]:
                raise HTTPException(status_code=403, detail=etat["message"])
        return user

    def _noter_visite(user_id: str, champ: str) -> None:
        """Lot 506 — statistiques : une fiche par apprenant et par jour (nombre de visites de l'accueil, de contenus ouverts). En arrière-plan."""
        if user_id in ids_super:                                         # le super-administrateur n'est pas compté
            return
        jour = time.strftime("%Y-%m-%d", time.gmtime())
        _en_fond(visites.update_one({"_id": f"{jour}:{user_id}"}, {"$inc": {champ: 1}, "$set": {"jour": jour, "user_id": user_id, "derniere": _iso()}}, upsert=True))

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
        return {"acces": _acces_vu(profil), "client": _client_vu(client), "blocage": await _blocage(user, profil), "compte": {"id": user["id"], "full_name": user.get("full_name"), "email": user.get("email"), "role": user.get("role"),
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
                "pages": int(c.get("nb_pages") or len(c.get("pages") or [])), "avancement": cf.avancement_contenu(c["type"], prog),
                "audio": bool((c.get("narration") or {}).get("chemin") or (c.get("vocal") or {}).get("chemin")), "illustration": (c.get("illustration") or {}).get("genre"),
                "position": (prog or {}).get("position") or 0, "termine": bool((prog or {}).get("termine")), "vu_le": (prog or {}).get("vu_le")}

    @api.get("/centre/accueil", tags=["Centre de formations"])
    async def accueil(user: dict = Depends(apprenant_actif)):
        """Page d'accueil : les salles et leurs tiroirs, ce que j'ai déjà consulté, où je me suis arrêté, mes évaluations.
        Cinq lectures en parallèle, regroupées en mémoire (règle 7 : pas de lecture par tiroir)."""
        admin = _est_super(user)
        if admin:
            ids_super.add(user["id"])
        _noter_visite(user["id"], "visites")
        filtre = {} if admin else {"publie": True}
        l_salles, l_tiroirs, l_contenus, l_prog, l_tent, l_quest, l_paie = await asyncio.gather(
            salles.find(filtre, {"_id": 0}).sort("ordre", 1).to_list(200),
            tiroirs.find(filtre, {"_id": 0, "ia": 0}).sort("ordre", 1).to_list(1000),
            contenus.find(filtre, {"_id": 0, "id": 1, "tiroir_id": 1, "titre": 1, "type": 1, "ordre": 1}).sort("ordre", 1).to_list(5000),
            progressions.find({"user_id": user["id"]}, {"_id": 0}).to_list(5000),
            tentatives.find({"user_id": user["id"]}, {"_id": 0, "details": 0}).sort("cree_le", -1).to_list(500),
            questions.aggregate([{"$match": {"statut": "publiee"}}, {"$group": {"_id": "$tiroir_id", "n": {"$sum": 1}}}]).to_list(1000),
            paiements.find({"user_id": user["id"]}, {"_id": 0, "salle_id": 1, "montant": 1, "statut": 1}).to_list(2000))
        # Lot 505 — situation de l'apprenant devant chaque salle (gratuite, payée, reste à payer) ; le super-administrateur entre partout
        paie_par_salle: Dict[str, List[dict]] = {}
        for x in l_paie:
            paie_par_salle.setdefault(x["salle_id"], []).append(x)
        client_id = await _client_de(user["id"])
        situations = {s["id"]: ({**cf.situation_salle(s, paie_par_salle.get(s["id"], []), client_id), **({"ouvert": True} if admin else {})}) for s in l_salles}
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
                l_paie, client_id = await asyncio.gather(paiements.find({"user_id": user["id"], "salle_id": salle["id"]}, {"_id": 0, "montant": 1, "statut": 1}).to_list(500),
                                                         _client_de(user["id"]))
                situation = cf.situation_salle(salle, l_paie, client_id)
                if not situation["ouvert"]:
                    raise HTTPException(status_code=402, detail=f"Abonnement Requis ou Payant pour accéder à cette ressource : la salle « {salle['nom']} » (reste {situation['reste']} {situation['devise']}). Contactez SAWALI.")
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
                "questions": nb, "tentatives": l_tent, "seuil_reussite": cf.SEUIL_REUSSITE, "attestation": ca.tentative_retenue(l_tent) is not None}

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
        if _est_super(user):
            ids_super.add(user["id"])
        _noter_visite(user["id"], "contenus")
        narration, vocal = (c.get("narration") or {}).get("chemin"), (c.get("vocal") or {}).get("chemin")
        return {"id": c["id"], "titre": c["titre"], "type": c["type"], "pages": len(c.get("pages") or []),
                # Lot 506 — explication audio (voix clonée lisant la transcription, sinon le vocal d'origine), illustration, transcription
                "audio": "narration" if narration else "vocal" if vocal else None, "illustration": (c.get("illustration") or {}).get("genre"),
                "transcription": c.get("transcription") or "",
                "annotations": c.get("annotations") or [],                 # lot 506 : flèches, cadres, numéros… (avec leurs moments sur une vidéo)
                "texte": c.get("texte") or "" if c["type"] == "texte" else "",
                "jeton": cf.creer_jeton_media(_secret(), user["id"], contenu_id, time.time()),
                "position": (prog or {}).get("position") or 0, "termine": bool((prog or {}).get("termine")),
                "filigrane": f"{user.get('full_name') or ''} · {cf.masquer_numero(user.get('whatsapp') or user.get('phone') or '')}"}

    @api.get("/centre/media/{contenu_id}", tags=["Centre de formations"])
    async def media(contenu_id: str, request: Request, j: str = "", page: int = 0, piece: str = ""):
        """Sert le fichier d'un contenu à un jeton de lecture valable : vidéo et son PAR MORCEAUX (on peut avancer et reprendre),
        image, ou UNE page de PDF en image. Jamais mis en cache, jamais proposé au téléchargement."""
        if not cf.lire_jeton_media(_secret(), j, contenu_id, time.time()):
            raise HTTPException(status_code=403, detail="Lien de lecture expiré : rouvrez le contenu.")
        c = await contenus.find_one({"id": contenu_id}, {"_id": 0, "chemin": 1, "mime": 1, "taille": 1, "pages": 1, "type": 1,
                                                         "narration": 1, "vocal": 1, "illustration": 1})
        if not c:
            raise HTTPException(status_code=404, detail="Contenu introuvable")
        if piece:
            # Lot 506 — pièce annexe du contenu, servie comme le fichier principal (même jeton, mêmes en-têtes, par morceaux)
            annexe = c.get(piece) if piece in ("narration", "vocal", "illustration") else None
            if not annexe or not annexe.get("chemin"):
                raise HTTPException(status_code=404, detail="Pièce introuvable")
            c = {"type": "image" if annexe.get("genre") == "image" else "audio", "chemin": annexe["chemin"], "mime": annexe.get("mime"), "taille": annexe.get("taille")}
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
        """Les questions de l'évaluation, SANS les réponses. Sans examen programmé : à tout moment (avant, pendant ou après les contenus).
        Lot 506 — examen programmé : les questions ne sont remises qu'entre le début et la fin de la tolérance de retard ; l'heure
        d'entrée est notée (on peut rouvrir la page pendant l'examen) ; hors de la plage, l'état de l'examen est rendu sans question."""
        await _tiroir_visible(tiroir_id, user)
        sit = await _situation_examen(tiroir_id, user)
        if sit["etat"] == "ouvert" and not _est_super(user):
            await passages.update_one({"_id": f"{sit['examen']['id']}:{user['id']}"},
                                      {"$setOnInsert": {"examen_id": sit["examen"]["id"], "user_id": user["id"], "entre_s": time.time(), "entre_le": _iso()}}, upsert=True)
        donner = sit["mode"] == "libre" or sit["etat"] == "ouvert" or _est_super(user)
        return {"questions": [cf.question_pour_apprenant(q, False) for q in await _questions_publiees(tiroir_id)] if donner else [],
                "seuil_reussite": cf.SEUIL_REUSSITE, "examen": sit, "maintenant_s": time.time()}

    async def _situation_examen(tiroir_id: str, user: dict) -> Dict[str, Any]:
        """Situation de l'apprenant devant les examens programmés du tiroir (trois petites lectures en parallèle)."""
        l_ex, l_pas, l_cop = await asyncio.gather(
            examens.find({"tiroir_id": tiroir_id, "etat": "approuve"}, {"_id": 0}).to_list(200),
            passages.find({"user_id": user["id"]}, {"_id": 0, "examen_id": 1}).to_list(500),
            tentatives.find({"user_id": user["id"], "tiroir_id": tiroir_id, "examen_id": {"$ne": None}}, {"_id": 0, "examen_id": 1}).to_list(500))
        return cf.situation_examen(l_ex, time.time(), {x["examen_id"]: x for x in l_pas}, {x["examen_id"] for x in l_cop})

    @api.get("/centre/tiroirs/{tiroir_id}/reponses", tags=["Centre de formations"])
    async def reponses(tiroir_id: str, user: dict = Depends(apprenant_actif)):
        """Le corrigé (bonnes réponses et explications), consultable à tout moment : « commencer par les réponses » est permis.
        La consultation est notée : une évaluation passée APRÈS avoir lu le corrigé le dit au super-administrateur (règle 21)."""
        await _tiroir_visible(tiroir_id, user)
        sit = await _situation_examen(tiroir_id, user)
        if sit["mode"] == "examen" and sit["etat"] != "termine" and not _est_super(user):
            # Examen programmé : le corrigé reste fermé avant et pendant l'examen (sinon les réponses circuleraient)
            raise HTTPException(status_code=403, detail="Le corrigé sera visible à la fin de l'examen programmé.")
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
        sit = await _situation_examen(tiroir_id, user)
        examen_id = None
        if sit["mode"] == "examen" and not _est_super(user):
            # Examen programmé : une copie, rendue après être entré à temps et avant la fin (2 minutes de grâce pour le réseau)
            if sit["etat"] != "ouvert":
                raise HTTPException(status_code=403, detail=sit["message"] or "Aucun examen n'est ouvert pour ce tiroir.")
            if not await passages.find_one({"_id": f"{sit['examen']['id']}:{user['id']}"}):
                raise HTTPException(status_code=403, detail="Ouvrez d'abord l'examen pendant la tolérance de retard.")
            examen_id = sit["examen"]["id"]
        resultat = cf.corriger(liste, corps.reponses)
        titres = {c["id"]: c["titre"] for c in await contenus.find({"id": {"$in": resultat["a_revoir"]}}, {"_id": 0, "id": 1, "titre": 1}).to_list(100)}
        fiche = {"id": str(uuid.uuid4()), "user_id": user["id"], "tiroir_id": tiroir_id, "cree_le": _iso(), "corrige_vu_avant": bool(corrige_vu), "examen_id": examen_id,
                 **{k: resultat[k] for k in ("score", "total", "pourcentage", "reussie", "details")}}
        await tentatives.insert_one(fiche.copy())
        if examen_id:          # examen : la note est donnée, le corrigé détaillé attend la fin de l'examen
            return {"score": resultat["score"], "total": resultat["total"], "pourcentage": resultat["pourcentage"], "reussie": resultat["reussie"],
                    "examen": True, "message": "Copie rendue. Le corrigé sera visible à la fin de l'examen.", "a_revoir": [], "questions": [], "details": {},
                    "seuil_reussite": cf.SEUIL_REUSSITE}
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
        for c_ in l_contenus:                                            # jamais de chemin de fichier vers le navigateur
            c_["vocal"] = {"etat": (c_.get("vocal") or {}).get("etat"), "erreur": (c_.get("vocal") or {}).get("erreur")} if c_.get("vocal") else None
            c_["narration"] = {"etat": (c_.get("narration") or {}).get("etat"), "erreur": (c_.get("narration") or {}).get("erreur")} if c_.get("narration") else None
            c_["illustration"] = {"genre": c_["illustration"].get("genre"), "origine": c_["illustration"].get("origine")} if c_.get("illustration") else None
        for t in l_tiroirs:
            t["questions_publiees"], t["questions_brouillon"] = compte.get(t["id"], {}).get("publiee", 0), compte.get(t["id"], {}).get("brouillon", 0)
        fiche_voix = await db.settings.find_one({"_id": cf.ID_VOIX}, {"_id": 0}) or {}
        return {"salles": l_salles, "tiroirs": l_tiroirs, "contenus": l_contenus, "stockage": magasin.disponible(),
                "voix": {"service": voix.disponible(), "nom": fiche_voix.get("nom"), "prete": bool(fiche_voix.get("voice_id")), "cree_le": fiche_voix.get("cree_le")},
                "decisions_acces": cf.DECISIONS_ACCES,
                "types_salle": cf.TYPES_SALLE, "types_contenu": cf.TYPES_CONTENU, "devise": cf.DEVISE_DEFAUT,
                "tailles_max_mo": {k: v // (1024 * 1024) for k, v in cf.TAILLE_MAX.items()},
                "extensions": {k: sorted(v) for k, v in cf.EXTENSIONS.items()}}

    def _controler_echeancier(corps: Salle) -> None:
        if corps.echeances and cf.echeances_valides([e.model_dump() for e in corps.echeances], corps.cout) is None:
            raise HTTPException(status_code=400, detail="Échéancier : 2 à 12 tranches datées dont le total fait exactement le coût de la salle.")
        corps.echeances.sort(key=lambda e: e.date)

    @api.post("/centre/admin/salles", tags=["Centre de formations"])
    async def creer_salle(corps: Salle, _: dict = Depends(super_admin)):
        _controler_echeancier(corps)
        fiche = {"id": str(uuid.uuid4()), **corps.model_dump(), "nom": cf.texte_propre(corps.nom, 80), "cree_le": _iso(), "maj_le": _iso()}
        await salles.insert_one(fiche.copy())
        return fiche

    @api.put("/centre/admin/salles/{salle_id}", tags=["Centre de formations"])
    async def modifier_salle(salle_id: str, corps: Salle, _: dict = Depends(super_admin)):
        _controler_echeancier(corps)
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

    # ----- Lot 506 : présence (qui est connecté), décisions d'accès, parcours détaillé -------------------------------------
    @api.post("/centre/presence", tags=["Centre de formations"])
    async def signaler_presence(user: dict = Depends(apprenant)):
        """Signal de présence envoyé par le navigateur de l'apprenant toutes les 60 secondes (et à l'ouverture du centre) :
        prolonge la session en cours, ou en ouvre une nouvelle après 5 minutes de silence. Le super-administrateur n'est pas compté."""
        if _est_super(user):
            return {"ok": True}
        maintenant = time.time()
        en_cours = await sessions.find_one({"user_id": user["id"], "fin_s": {"$gte": maintenant - cf.SESSION_PAUSE_S}}, {"_id": 0, "id": 1}, sort=[("fin_s", -1)])
        if en_cours:
            await sessions.update_one({"id": en_cours["id"]}, {"$set": {"fin_s": maintenant}, "$inc": {"signaux": 1}})
        else:
            await sessions.insert_one({"id": str(uuid.uuid4()), "user_id": user["id"], "debut_s": maintenant, "fin_s": maintenant, "signaux": 1})
        return {"ok": True, "intervalle": cf.PRESENCE_INTERVALLE}

    def _date_s(s_: Any) -> Optional[str]:
        return datetime.fromtimestamp(float(s_), timezone.utc).isoformat() if s_ else None

    @api.post("/centre/admin/apprenants/{user_id}/acces", tags=["Centre de formations"])
    async def decider_acces(user_id: str, corps: DecisionAcces, adm: dict = Depends(super_admin)):
        """Prolonger de N jours (ex. promesse de paiement), fixer une date limite, rendre illimité, révoquer ou rétablir l'accès.
        Chaque décision est gardée au journal de l'apprenant (qui, quand, avant / après, motif)."""
        profil = await profils.find_one({"user_id": user_id}, {"_id": 0})
        if not profil:
            raise HTTPException(status_code=404, detail="Apprenant introuvable")
        maintenant = time.time()
        try:
            maj = cf.modifier_acces(profil, corps.action, maintenant, corps.jours, corps.date)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        avant = cf.acces_apprenant(profil, maintenant)
        nouveau = {**profil, **maj}
        apres = cf.acces_apprenant(nouveau, maintenant)
        await profils.update_one({"user_id": user_id}, {"$set": {**maj, "maj_le": _iso()}})
        await journal_acces.insert_one({"id": str(uuid.uuid4()), "user_id": user_id, "le": _iso(), "par": adm.get("email"), "action": corps.action,
                                        "jours": corps.jours if corps.action == "prolonger" else None, "motif": cf.texte_propre(corps.motif, 300),
                                        "fin_avant": _date_s(avant["fin"]), "fin_apres": _date_s(apres["fin"])})
        client = await _client_cache(nouveau.get("client_id"))
        return {"ok": True, "acces": _acces_vu(nouveau), "acces_decision": nouveau.get("acces_decision") or "auto",
                "blocage": cf.blocage_apprenant(nouveau, _contrat(client) if client else None, maintenant)}

    @api.get("/centre/admin/apprenants/{user_id}/parcours", tags=["Centre de formations"])
    async def parcours_apprenant(user_id: str, _: dict = Depends(super_admin)):
        """Parcours détaillé d'un apprenant : sessions (début, fin, durée), contenus consultés salle par salle, évaluations,
        décisions d'accès. Lectures en parallèle, noms des tiroirs et des salles lus en bloc (règle 7)."""
        profil = await profils.find_one({"user_id": user_id}, {"_id": 0})
        if not profil:
            raise HTTPException(status_code=404, detail="Apprenant introuvable")
        l_sess, l_prog, l_tent, l_jour = await asyncio.gather(
            sessions.find({"user_id": user_id}, {"_id": 0}).sort("fin_s", -1).to_list(100),
            progressions.find({"user_id": user_id}, {"_id": 0}).sort("vu_le", -1).to_list(2000),
            tentatives.find({"user_id": user_id}, {"_id": 0, "details": 0}).sort("cree_le", -1).to_list(500),
            journal_acces.find({"user_id": user_id}, {"_id": 0}).sort("le", -1).to_list(100))
        ids_c = list({p["contenu_id"] for p in l_prog})
        l_cont = await contenus.find({"id": {"$in": ids_c}}, {"_id": 0, "id": 1, "titre": 1, "type": 1, "tiroir_id": 1}).to_list(2000) if ids_c else []
        ids_t = list({c["tiroir_id"] for c in l_cont} | {t["tiroir_id"] for t in l_tent})
        l_tir = await tiroirs.find({"id": {"$in": ids_t}}, {"_id": 0, "id": 1, "nom": 1, "salle_id": 1}).to_list(1000) if ids_t else []
        l_sal = await salles.find({"id": {"$in": list({t["salle_id"] for t in l_tir})}}, {"_id": 0, "id": 1, "nom": 1}).to_list(500) if l_tir else []
        cont, tir, sal = {c["id"]: c for c in l_cont}, {t["id"]: t for t in l_tir}, {s_["id"]: s_["nom"] for s_ in l_sal}
        maintenant = time.time()
        vus = []
        for p in l_prog:
            c = cont.get(p["contenu_id"], {})
            t = tir.get(c.get("tiroir_id") or p.get("tiroir_id"), {})
            vus.append({"contenu": c.get("titre") or "(contenu supprimé)", "type": c.get("type"), "tiroir": t.get("nom") or "—", "salle": sal.get(t.get("salle_id"), "—"),
                        "avancement": cf.avancement_contenu(c.get("type") or "texte", p) if c else None, "termine": bool(p.get("termine")),
                        "premier_le": p.get("premier_le"), "vu_le": p.get("vu_le")})
        return {"sessions": [{"debut": _date_s(x["debut_s"]), "fin": _date_s(x["fin_s"]), "duree_s": int(x["fin_s"] - x["debut_s"]),
                              "en_cours": cf.en_ligne(x["fin_s"], maintenant)} for x in l_sess],
                "temps_total_s": int(sum(x["fin_s"] - x["debut_s"] for x in l_sess)),
                "contenus": vus,
                "evaluations": [{"tiroir": tir.get(t["tiroir_id"], {}).get("nom") or "—", "le": t.get("cree_le"), "score": t.get("score"), "total": t.get("total"),
                                 "pourcentage": t.get("pourcentage"), "reussie": bool(t.get("reussie")), "corrige_vu_avant": bool(t.get("corrige_vu_avant"))} for t in l_tent],
                "journal": [{**{k: j.get(k) for k in ("le", "par", "action", "jours", "motif", "fin_avant", "fin_apres")},
                             "libelle": cf.ACTIONS_ACCES.get(j.get("action")) or {"autoriser": "Accès autorisé malgré le contrat"}.get(j.get("action"), j.get("action"))} for j in l_jour]}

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
               "acces_jours": jours, "acces_decision": corps.acces_decision, "maj_le": _iso()}
        if not jours:
            maj.update({"acces_debut_s": None, "acces_fin_s": None})
        elif jours != profil.get("acces_jours") or corps.renouveler or profil.get("acces_debut_s") is None:
            maj.update({"acces_debut_s": time.time(), "acces_fin_s": None})     # nouvelle durée : la date limite fixée avant tombe
        await profils.update_one({"user_id": user_id}, {"$set": maj})
        if (profil.get("acces_decision") or "auto") != corps.acces_decision:
            await journal_acces.insert_one({"id": str(uuid.uuid4()), "user_id": user_id, "le": _iso(), "par": adm.get("email"),
                                            "action": {"bloque": "revoquer", "autorise": "autoriser", "auto": "retablir"}[corps.acces_decision],
                                            "motif": "Décision d'accès changée dans la fiche", "fin_avant": None, "fin_apres": None})
        cache_clients.pop(corps.client_id or "", None)
        nouveau = {**profil, **maj}
        return {"ok": True, "client": _client_vu(client), "acces": _acces_vu(nouveau), "acces_decision": corps.acces_decision,
                "blocage": cf.blocage_apprenant(nouveau, _contrat(client) if client else None, time.time())}

    async def _transactions_sms() -> List[dict]:
        """Paiements reçus par SMS (module Transactions SMS de SAWALI) du mois en cours et du mois précédent."""
        t = datetime.now(timezone.utc)
        precedent = (t.replace(day=1) - timedelta(days=1)).strftime("%Y-%m")
        sortie: List[dict] = []
        async for d in db.settings.find({"_id": {"$in": [f"transactions-sms:{t.strftime('%Y-%m')}", f"transactions-sms:{precedent}"]}}, {"items": 1}):
            sortie += d.get("items") or []
        return sortie

    async def _client_de(user_id: str) -> Optional[str]:
        return (await profils.find_one({"user_id": user_id}, {"_id": 0, "client_id": 1}) or {}).get("client_id")

    async def _sms_du_paiement(reference: str, montant: int) -> Optional[str]:
        """Clé du SMS de paiement reçu par SAWALI qui porte cette référence (montant suffisant, 14 jours, jamais utilisé) ; None sinon."""
        if not reference:
            return None
        try:
            import pointage_telephone as pt
            deja = {x["sms_k"] async for x in paiements.find({"sms_k": {"$ne": None}}, {"_id": 0, "sms_k": 1})}
            deja |= {x["sms_k"] async for x in db[pt.COL_SOUSCRIPTIONS].find({"sms_k": {"$ne": None}}, {"_id": 0, "sms_k": 1})}
            sms = pt.rapprocher(reference, montant, await _transactions_sms(), deja)
            return (sms or {}).get("k")
        except Exception as exc:  # noqa: BLE001 — sans rapprochement possible, le paiement reste « déclaré »
            logger.warning("[centre] rapprochement SMS : %s", exc)
            return None

    # ----- Lot 634 : paiement déclaré par l'apprenant, puis décision du super-administrateur ------------------------------
    @api.post("/centre/salles/{salle_id}/paiements", tags=["Centre de formations"])
    async def declarer_paiement(salle_id: str, corps: PaiementDeclare, user: dict = Depends(apprenant_actif)):
        """J'ai payé : si un SMS de paiement reçu par SAWALI porte ma référence, c'est validé aussitôt ; sinon SAWALI vérifie."""
        v = cf.paiement_valide(corps.model_dump())
        ref = "".join(ch for ch in corps.reference.upper() if ch.isalnum())
        if not v or len(ref) < 6 or v["date"] > _iso()[:10]:
            raise HTTPException(status_code=400, detail="Paiement incomplet : date (pas future), montant, moyen et référence de la transaction.")
        salle = await salles.find_one({"id": salle_id, "publie": True}, {"_id": 0, "payant": 1})
        if not salle or not salle.get("payant"):
            raise HTTPException(status_code=404, detail="Salle payante introuvable.")
        miens = await paiements.find({"user_id": user["id"]}, {"_id": 0, "statut": 1, "cree_le": 1, "preuve": 1}).to_list(2000)
        if sum(1 for x in miens if x.get("statut") == "attente") >= 3 or sum(1 for x in miens if x.get("preuve") == "apprenant" and str(x.get("cree_le"))[:10] == _iso()[:10]) >= 6:
            raise HTTPException(status_code=429, detail="Trop de paiements déclarés : attendez la vérification de SAWALI.")
        if await paiements.find_one({"ref_k": ref, "statut": {"$ne": "refuse"}}, {"_id": 1}):
            raise HTTPException(status_code=409, detail="Cette référence a déjà été déclarée.")
        fiche = {"id": str(uuid.uuid4()), "user_id": user["id"], "salle_id": salle_id, **v, "ref_k": ref, "preuve": "apprenant", "statut": "attente", "cree_le": _iso()}
        sms_k = await _sms_du_paiement(v["reference"], v["montant"])
        if sms_k:
            fiche.update({"preuve": "sms", "statut": "valide", "sms_k": sms_k})
        try:
            await paiements.insert_one(fiche.copy())
        except Exception:  # noqa: BLE001 — même SMS pris entre-temps : à vérifier à la main
            fiche.pop("sms_k", None)
            fiche.update({"preuve": "apprenant", "statut": "attente"})
            await paiements.insert_one(fiche.copy())
        return {"ok": True, "statut": fiche["statut"]}

    @api.get("/centre/admin/paiements/attente", tags=["Centre de formations"])
    async def paiements_en_attente(_: dict = Depends(super_admin)):
        liste = await paiements.find({"statut": "attente"}, {"_id": 0}).sort("cree_le", 1).to_list(500)
        comptes, l_salles = await asyncio.gather(
            db.users.find({"id": {"$in": [x["user_id"] for x in liste]}}, {"_id": 0, "id": 1, "full_name": 1}).to_list(500),
            salles.find({"id": {"$in": [x["salle_id"] for x in liste]}}, {"_id": 0, "id": 1, "nom": 1}).to_list(500))
        noms, salle_de = {c["id"]: c.get("full_name") for c in comptes}, {s_["id"]: s_["nom"] for s_ in l_salles}
        return {"paiements": [{**x, "apprenant": noms.get(x["user_id"]) or "—", "salle": salle_de.get(x["salle_id"]) or "—",
                               "moyen_libelle": cf.MOYENS_PAIEMENT.get(x["moyen"], x["moyen"])} for x in liste]}

    @api.post("/centre/admin/paiements/{paiement_id}/decision", tags=["Centre de formations"])
    async def decider_paiement(paiement_id: str, corps: DecisionPaiement, adm: dict = Depends(super_admin)):
        r_ = await paiements.update_one({"id": paiement_id, "statut": "attente"},
                                        {"$set": {"statut": "valide" if corps.accepte else "refuse", "preuve": "declare", "decide_par": adm.get("email"),
                                                  "decide_le": _iso(), "note": cf.texte_propre(corps.motif, 200)}})
        if not r_.modified_count:
            raise HTTPException(status_code=404, detail="Paiement introuvable ou déjà décidé.")
        return {"ok": True}

    async def _situation_paiements(user_id: str) -> Dict[str, Any]:
        l_salles, l_paie, client_id = await asyncio.gather(
            salles.find({"payant": True}, {"_id": 0, "id": 1, "nom": 1, "payant": 1, "cout": 1, "devise": 1, "tarifs_clients": 1, "echeances": 1}).sort("ordre", 1).to_list(200),
            paiements.find({"user_id": user_id}, {"_id": 0}).sort("date", -1).to_list(1000), _client_de(user_id))
        par_salle: Dict[str, List[dict]] = {}
        for x in l_paie:
            par_salle.setdefault(x["salle_id"], []).append(x)
        return {"salles": [{"id": s["id"], "nom": s["nom"], **cf.situation_salle(s, par_salle.get(s["id"], []), client_id)} for s in l_salles],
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
        sms_k = await _sms_du_paiement(v["reference"], v["montant"])
        if sms_k:
            fiche.update({"preuve": "sms", "sms_k": sms_k})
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

    async def _creer_contenu(tiroir_id: str, titre: str, type: str, description: str, texte: str, transcription: str, ordre: int, publie: bool,
                             fichier: Optional[UploadFile]) -> dict:
        """Dépose un contenu dans un tiroir (logique commune : écran super-administrateur ET dépôt depuis Loois, lot 512).
        Vidéo, son, image, PDF : un fichier ; texte : le texte saisi. Un PDF est découpé en images (une par page) et son texte est gardé pour l'analyse."""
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
                fiche.update({"pages": chemins, "nb_pages": len(chemins), "texte_extrait": decoupe["texte"]})
            else:
                await magasin.deposer(fiche["chemin"], fichier.file, mime, int(taille))
        await contenus.insert_one(fiche.copy())
        return {k: v for k, v in fiche.items() if k not in ("chemin", "pages", "texte_extrait")}


    @api.post("/centre/admin/contenus", tags=["Centre de formations"])
    async def deposer_contenu(tiroir_id: str = Form(...), titre: str = Form(...), type: str = Form(...), description: str = Form(""),
                              texte: str = Form(""), transcription: str = Form(""), ordre: int = Form(0), publie: bool = Form(False),
                              fichier: Optional[UploadFile] = File(None), _: dict = Depends(super_admin)):
        """Dépose un contenu dans un tiroir (super-administrateur)."""
        return await _creer_contenu(tiroir_id, titre, type, description, texte, transcription, ordre, publie, fichier)

    # ----- Lot 512 : dépôt depuis Loois (captures et vidéos de l'enregistreur d'écran) ---------------------------------------
    # Le super-administrateur ne se connecte pas depuis Loois : une CLÉ DÉDIÉE (variable Render CENTRE_DEPOT_CLE, 16 caractères au moins, saisie par le propriétaire) ne sert qu'à DÉPOSER.
    # Sécurité (règle 21) : jamais de publication automatique (tout arrive en BROUILLON, à publier dans /centre/admin après relecture), types limités (image / vidéo / PDF / son),
    # tailles bornées, essais de clé limités par adresse IP, comparaison à temps constant, aucun contenu lisible par cette clé.
    essais_depot: Dict[str, List[float]] = {}
    depots_ip: Dict[str, List[float]] = {}

    def _cle_depot(request: Request) -> None:
        attendue = os.environ.get("CENTRE_DEPOT_CLE", "")
        if len(attendue) < 16:
            raise HTTPException(status_code=503, detail="Dépôt depuis Loois non activé : saisissez CENTRE_DEPOT_CLE (16 caractères au moins) dans Render.")
        ip = request.client.host if request.client else "inconnue"
        maintenant = time.monotonic()
        file = [t for t in essais_depot.get(ip, []) if maintenant - t < 900]
        essais_depot[ip] = file
        if len(file) >= 8:
            raise HTTPException(status_code=429, detail="Trop d'essais de clé : réessayez dans 15 minutes.")
        recue = request.headers.get("X-Cle-Centre", "")
        if not recue or not secrets.compare_digest(recue.encode(), attendue.encode()):
            file.append(maintenant)
            raise HTTPException(status_code=401, detail="Clé d'envoi du Centre refusée.")

    @api.get("/centre/depot/arbre", tags=["Centre de formations"])
    async def depot_arbre(request: Request):
        """Salles et tiroirs où l'on peut déposer (noms seulement), pour choisir la destination dans Loois."""
        _cle_depot(request)
        await _preparer()
        liste_tiroirs = [t async for t in tiroirs.find({}, {"_id": 0, "id": 1, "nom": 1, "salle_id": 1, "ordre": 1}).sort("ordre", 1)]
        arbre = []
        async for sa in salles.find({}, {"_id": 0, "id": 1, "nom": 1, "type": 1, "ordre": 1}).sort("ordre", 1):
            arbre.append({"id": sa["id"], "nom": sa.get("nom"), "type": sa.get("type"), "tiroirs": [{"id": t["id"], "nom": t.get("nom")} for t in liste_tiroirs if t.get("salle_id") == sa["id"]]})
        return {"salles": arbre}

    @api.post("/centre/depot/tiroir", tags=["Centre de formations"], status_code=201)
    async def depot_tiroir(request: Request, corps: Dict[str, Any]):
        """Crée un tiroir (un logiciel, un site, un produit) dans une salle, en BROUILLON."""
        _cle_depot(request)
        await _preparer()
        salle_id, nom = str((corps or {}).get("salle_id") or ""), cf.texte_propre(str((corps or {}).get("nom") or ""), 80)
        if len(nom) < 2:
            raise HTTPException(status_code=400, detail="Nom du tiroir trop court.")
        if not await salles.find_one({"id": salle_id}, {"_id": 0, "id": 1}):
            raise HTTPException(status_code=404, detail="Salle introuvable")
        if await tiroirs.find_one({"salle_id": salle_id, "nom": nom}, {"_id": 0, "id": 1}):
            raise HTTPException(status_code=409, detail="Un tiroir de ce nom existe déjà dans cette salle.")
        fiche = {"id": str(uuid.uuid4()), "salle_id": salle_id, "nom": nom, "description": "", "ordre": 0, "publie": False, "cree_le": _iso(), "maj_le": _iso()}
        await tiroirs.insert_one(fiche.copy())
        return {"id": fiche["id"], "nom": nom}

    @api.post("/centre/depot/contenu", tags=["Centre de formations"], status_code=201)
    async def depot_contenu(request: Request, tiroir_id: str = Form(...), titre: str = Form(...), description: str = Form(""), fichier: UploadFile = File(...)):
        """Dépose un fichier (image, vidéo, PDF, son) dans un tiroir : le TYPE est lu dans l'extension ; le contenu arrive en BROUILLON (non publié)."""
        _cle_depot(request)
        await _preparer()
        ip = request.client.host if request.client else "inconnue"
        maintenant = time.monotonic()
        recents = [t for t in depots_ip.get(ip, []) if maintenant - t < 3600]
        if len(recents) >= 60:
            raise HTTPException(status_code=429, detail="Trop de dépôts : réessayez dans une heure.")
        ext = (fichier.filename or "").rsplit(".", 1)[-1].lower() if "." in (fichier.filename or "") else ""
        type_ = next((t for t, exts in cf.EXTENSIONS.items() if ext in exts), "")
        if not type_:
            raise HTTPException(status_code=400, detail="Fichier refusé : .png, .jpg, .mp4, .pdf, .mp3… seulement.")
        fiche = await _creer_contenu(tiroir_id, titre, type_, description, "", "", 0, False, fichier)
        depots_ip[ip] = recents + [maintenant]
        await contenus.update_one({"id": fiche["id"]}, {"$set": {"depose_par": "loois", "depose_ip": ip}})
        logger.info("[centre] dépôt depuis Loois : %s (%s)", fiche["id"], type_)
        return {"id": fiche["id"], "titre": fiche["titre"], "type": type_, "publie": False}

    @api.put("/centre/admin/contenus/{contenu_id}", tags=["Centre de formations"])
    async def modifier_contenu(contenu_id: str, corps: ContenuMaj, _: dict = Depends(super_admin)):
        r = await contenus.update_one({"id": contenu_id}, {"$set": {**corps.model_dump(), "maj_le": _iso()}})
        if not r.matched_count:
            raise HTTPException(status_code=404, detail="Contenu introuvable")
        return {"ok": True}

    @api.delete("/centre/admin/contenus/{contenu_id}", tags=["Centre de formations"])
    async def supprimer_contenu(contenu_id: str, _: dict = Depends(super_admin)):
        """Supprime le contenu, ses fichiers et les avancements qui s'y rapportent."""
        c = await contenus.find_one({"id": contenu_id}, {"_id": 0, "chemin": 1, "pages": 1, "narration": 1, "vocal": 1, "illustration": 1})
        if not c:
            raise HTTPException(status_code=404, detail="Contenu introuvable")
        c["pages"] = list(c.get("pages") or []) + [(c.get(x) or {}).get("chemin") for x in ("narration", "vocal", "illustration")]
        await asyncio.gather(contenus.delete_one({"id": contenu_id}), progressions.delete_many({"contenu_id": contenu_id}),
                             questions.update_many({"contenu_id": contenu_id}, {"$set": {"contenu_id": None}}))
        for chemin in [c.get("chemin")] + list(c.get("pages") or []):
            if chemin:
                _en_fond(magasin.supprimer(chemin))
        return {"ok": True}

    # ----- Lot 506 : vocal d'accompagnement, voix clonée, illustration du Story Studio ---------------------------------------
    async def _transcrire_vocal(contenu_id: str, chemin: str, nom: str) -> None:
        """Arrière-plan : transcrit le vocal et range le texte comme TRANSCRIPTION du contenu (l'IA et Liluvine le lisent ensuite)."""
        try:
            texte = await transcrire(await magasin.lire(chemin), nom)
            if not texte:
                raise RuntimeError("Transcription automatique indisponible (clé OpenAI absente) : saisissez la transcription à la main.")
            await contenus.update_one({"id": contenu_id}, {"$set": {"transcription": texte, "transcription_auto": True, "vocal.etat": "pret", "vocal.erreur": None, "maj_le": _iso()}})
        except Exception as exc:  # noqa: BLE001 — l'erreur est montrée au super-administrateur
            logger.warning("[centre] transcription du vocal : %s", exc)
            await contenus.update_one({"id": contenu_id}, {"$set": {"vocal.etat": "erreur", "vocal.erreur": str(exc)[:300]}})

    @api.post("/centre/admin/contenus/{contenu_id}/vocal", tags=["Centre de formations"])
    async def deposer_vocal(contenu_id: str, fichier: UploadFile = File(...), _: dict = Depends(super_admin)):
        """Vocal d'accompagnement d'un contenu (mp3, m4a, ogg, wav · 25 Mo) : gardé avec le contenu puis TRANSCRIT en arrière-plan ;
        la transcription est associée au contenu (elle remplace la précédente)."""
        c = await contenus.find_one({"id": contenu_id}, {"_id": 0, "id": 1, "tiroir_id": 1, "vocal": 1})
        if not c:
            raise HTTPException(status_code=404, detail="Contenu introuvable")
        if not magasin.disponible():
            raise HTTPException(status_code=503, detail="Stockage des fichiers (Cloudflare R2) non configuré sur le serveur.")
        octets = await fichier.read()
        try:
            ext, mime = cf.controle_fichier("audio", fichier.filename or "", len(octets))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        if len(octets) > cf.VOCAL_MAX:
            raise HTTPException(status_code=400, detail="Vocal trop lourd : 25 Mo au plus.")
        chemin = f"sawali/centre-formations/{c['tiroir_id']}/{contenu_id}/vocal-{uuid.uuid4().hex[:8]}.{ext}"
        await magasin.deposer_octets(chemin, octets, mime)
        await contenus.update_one({"id": contenu_id}, {"$set": {"vocal": {"chemin": chemin, "mime": mime, "taille": len(octets), "etat": "en_cours", "depose_le": _iso()}}})
        if (c.get("vocal") or {}).get("chemin"):
            _en_fond(magasin.supprimer(c["vocal"]["chemin"]))
        _en_fond(_transcrire_vocal(contenu_id, chemin, f"vocal.{ext}"))
        return {"ok": True, "etat": "en_cours"}

    async def _lire_narration(contenu_id: str, tiroir_id: str, voice_id: str, texte: str) -> None:
        """Arrière-plan : la voix clonée lit la transcription, morceau par morceau ; le MP3 obtenu devient l'explication audio du contenu."""
        try:
            morceaux = [await voix.lire(voice_id, m) for m in cf.decouper_texte(texte)]
            audio = b"".join(morceaux)
            if not audio:
                raise RuntimeError("Aucun son produit.")
            ancien = await contenus.find_one({"id": contenu_id}, {"_id": 0, "narration": 1})
            chemin = f"sawali/centre-formations/{tiroir_id}/{contenu_id}/narration-{uuid.uuid4().hex[:8]}.mp3"
            await magasin.deposer_octets(chemin, audio, "audio/mpeg")
            await contenus.update_one({"id": contenu_id}, {"$set": {"narration": {"chemin": chemin, "mime": "audio/mpeg", "taille": len(audio), "etat": "pret", "fait_le": _iso(),
                                                                                  "caracteres": len(texte)}}})
            if ((ancien or {}).get("narration") or {}).get("chemin"):
                await magasin.supprimer(ancien["narration"]["chemin"])
        except Exception as exc:  # noqa: BLE001
            logger.warning("[centre] lecture par la voix clonée : %s", exc)
            await contenus.update_one({"id": contenu_id}, {"$set": {"narration.etat": "erreur", "narration.erreur": str(exc)[:300]}})

    @api.post("/centre/admin/contenus/{contenu_id}/narration", tags=["Centre de formations"])
    async def lancer_narration(contenu_id: str, _: dict = Depends(super_admin)):
        """La voix clonée du super-administrateur lit la transcription du contenu (arrière-plan). L'apprenant l'écoute dans le lecteur."""
        c = await contenus.find_one({"id": contenu_id}, {"_id": 0, "id": 1, "tiroir_id": 1, "transcription": 1, "texte": 1, "narration": 1})
        if not c:
            raise HTTPException(status_code=404, detail="Contenu introuvable")
        texte = cf.texte_propre(c.get("transcription") or c.get("texte"), cf.NARRATION_MAX)
        if len(texte) < 10:
            raise HTTPException(status_code=400, detail="Ce contenu n'a pas de transcription à lire : déposez un vocal ou saisissez la transcription.")
        fiche_voix = await db.settings.find_one({"_id": cf.ID_VOIX}) or {}
        if not voix.disponible() or not fiche_voix.get("voice_id"):
            raise HTTPException(status_code=400, detail="Aucune voix clonée : enregistrez d'abord votre voix dans l'onglet « Voix Et Médias IA ».")
        if (c.get("narration") or {}).get("etat") == "en_cours" and time.time() - float((c.get("narration") or {}).get("lance_a") or 0) < 900:
            raise HTTPException(status_code=409, detail="Une lecture est déjà en cours pour ce contenu.")
        await contenus.update_one({"id": contenu_id}, {"$set": {"narration.etat": "en_cours", "narration.lance_a": time.time(), "narration.erreur": None}})
        _en_fond(_lire_narration(contenu_id, c["tiroir_id"], fiche_voix["voice_id"], texte))
        return {"ok": True, "etat": "en_cours", "caracteres": len(texte)}

    @api.post("/centre/admin/voix", tags=["Centre de formations"])
    async def cloner_voix(nom: str = Form(...), accord: bool = Form(False), fichier: UploadFile = File(...), adm: dict = Depends(super_admin)):
        """Clone la voix du super-administrateur à partir d'un échantillon (une à trois minutes de parole nette). L'accord de la personne
        dont c'est la voix est EXIGÉ (règle 21 : on ne clone pas la voix d'un tiers). Une seule voix : la nouvelle remplace l'ancienne."""
        if not accord:
            raise HTTPException(status_code=400, detail="Cochez l'accord : cette voix doit être la vôtre, ou celle d'une personne qui a donné son accord.")
        if not voix.disponible():
            raise HTTPException(status_code=503, detail="Clonage de voix indisponible : la clé ELEVENLABS_API_KEY n'est pas définie sur le serveur.")
        octets = await fichier.read()
        try:
            ext, mime = cf.controle_fichier("audio", fichier.filename or "", len(octets))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        if len(octets) > cf.ECHANTILLON_VOIX_MAX:
            raise HTTPException(status_code=400, detail="Échantillon trop lourd : 10 Mo au plus.")
        nom = cf.texte_propre(nom, 60) or "Voix du centre"
        try:
            voice_id = await voix.cloner(nom, octets, f"echantillon.{ext}", mime)
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(status_code=502, detail=str(exc)[:300])
        ancienne = await db.settings.find_one({"_id": cf.ID_VOIX}) or {}
        await db.settings.update_one({"_id": cf.ID_VOIX}, {"$set": {"voice_id": voice_id, "nom": nom, "cree_le": _iso(), "cree_par": adm.get("email"), "accord": True}}, upsert=True)
        if ancienne.get("voice_id") and ancienne["voice_id"] != voice_id:
            _en_fond(voix.supprimer(ancienne["voice_id"]))
        return {"ok": True, "nom": nom}

    @api.delete("/centre/admin/voix", tags=["Centre de formations"])
    async def supprimer_voix_clonee(_: dict = Depends(super_admin)):
        """Supprime la voix clonée (chez ElevenLabs aussi). Les lectures déjà produites restent sur leurs contenus."""
        fiche_voix = await db.settings.find_one({"_id": cf.ID_VOIX}) or {}
        await db.settings.delete_one({"_id": cf.ID_VOIX})
        if fiche_voix.get("voice_id"):
            _en_fond(voix.supprimer(fiche_voix["voice_id"]))
        return {"ok": True}

    @api.get("/centre/admin/story-studio", tags=["Centre de formations"])
    async def medias_story_studio(_: dict = Depends(super_admin)):
        """Images et vidéos PRÊTES de la bibliothèque du Story Studio de SAWALI (générées par IA ou importées), les plus récentes d'abord."""
        liste = await db.story_assets.find({"status": "ready"}, {"_id": 0, "id": 1, "kind": 1, "title": 1, "prompt": 1, "engine": 1, "created_at": 1}).sort("created_at", -1).to_list(200)
        return {"medias": [{"id": x["id"], "genre": "video" if x.get("kind") == "video" else "image", "titre": cf.texte_propre(x.get("title") or x.get("prompt"), 80) or "Sans titre",
                            "moteur": x.get("engine"), "cree_le": x.get("created_at")} for x in liste]}

    @api.post("/centre/admin/contenus/{contenu_id}/illustration", tags=["Centre de formations"])
    async def affecter_illustration(contenu_id: str, asset_id: str = Form(""), fichier: Optional[UploadFile] = File(None), _: dict = Depends(super_admin)):
        """Affecte à un contenu une image ou une vidéo générée par IA : choisie dans le Story Studio (`asset_id`) ou chargée (fichier).
        Le média est RECOPIÉ dans le centre : il reste lisible même s'il est supprimé du Story Studio."""
        c = await contenus.find_one({"id": contenu_id}, {"_id": 0, "id": 1, "tiroir_id": 1, "illustration": 1})
        if not c:
            raise HTTPException(status_code=404, detail="Contenu introuvable")
        if not magasin.disponible():
            raise HTTPException(status_code=503, detail="Stockage des fichiers (Cloudflare R2) non configuré sur le serveur.")
        if asset_id:
            asset = await db.story_assets.find_one({"id": asset_id, "status": "ready"}, {"_id": 0})
            if not asset:
                raise HTTPException(status_code=404, detail="Média introuvable dans le Story Studio")
            try:
                octets, mime = await lire_story(asset)
            except Exception as exc:  # noqa: BLE001
                raise HTTPException(status_code=410, detail=str(exc)[:200] or "Média expiré dans le Story Studio")
            genre, origine = ("video" if asset.get("kind") == "video" else "image"), "story_studio"
            ext = next((e for e, m in cf.EXTENSIONS_ILLUSTRATION.items() if m == mime), "mp4" if genre == "video" else "png")
        elif fichier is not None and fichier.filename:
            octets = await fichier.read()
            ext = fichier.filename.rsplit(".", 1)[-1].lower() if "." in fichier.filename else ""
            if ext not in cf.EXTENSIONS_ILLUSTRATION or not octets:
                raise HTTPException(status_code=400, detail="Illustration refusée : déposez une image (jpg, png, webp) ou une vidéo (mp4, webm, mov).")
            mime, origine = cf.EXTENSIONS_ILLUSTRATION[ext], "depot"
            genre = "image" if ext in cf.EXTENSIONS["image"] else "video"
        else:
            raise HTTPException(status_code=400, detail="Choisissez un média du Story Studio ou un fichier.")
        if len(octets) > cf.ILLUSTRATION_MAX:
            raise HTTPException(status_code=400, detail="Illustration trop lourde : 120 Mo au plus.")
        chemin = f"sawali/centre-formations/{c['tiroir_id']}/{contenu_id}/illustration-{uuid.uuid4().hex[:8]}.{ext}"
        await magasin.deposer_octets(chemin, octets, mime)
        await contenus.update_one({"id": contenu_id}, {"$set": {"illustration": {"chemin": chemin, "mime": mime, "taille": len(octets), "genre": genre, "origine": origine,
                                                                                  "affecte_le": _iso()}}})
        if (c.get("illustration") or {}).get("chemin"):
            _en_fond(magasin.supprimer(c["illustration"]["chemin"]))
        return {"ok": True, "genre": genre, "origine": origine}

    @api.put("/centre/admin/contenus/{contenu_id}/annotations", tags=["Centre de formations"])
    async def enregistrer_annotations(contenu_id: str, corps: Annotations, adm: dict = Depends(super_admin)):
        """Enregistre les annotations d'une vidéo ou d'une image (remplacent les précédentes). Le fichier n'est jamais modifié :
        l'apprenant voit les formes posées par-dessus, au moment prévu pour une vidéo."""
        c = await contenus.find_one({"id": contenu_id}, {"_id": 0, "type": 1})
        if not c:
            raise HTTPException(status_code=404, detail="Contenu introuvable")
        try:
            propres = cf.annotations_valides(corps.annotations, c["type"], corps.duree)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        await contenus.update_one({"id": contenu_id}, {"$set": {"annotations": propres, "annotations_maj_le": _iso(), "annotations_par": adm.get("email")}})
        return {"ok": True, "annotations": propres, "nombre": len(propres)}

    @api.delete("/centre/admin/contenus/{contenu_id}/{piece}", tags=["Centre de formations"])
    async def retirer_piece(contenu_id: str, piece: str, _: dict = Depends(super_admin)):
        """Retire le vocal, la lecture par la voix clonée ou l'illustration d'un contenu (la transcription déjà écrite est gardée)."""
        if piece not in ("vocal", "narration", "illustration"):
            raise HTTPException(status_code=404, detail="Pièce inconnue")
        c = await contenus.find_one({"id": contenu_id}, {"_id": 0, piece: 1})
        await contenus.update_one({"id": contenu_id}, {"$unset": {piece: ""}})
        if c and (c.get(piece) or {}).get("chemin"):
            _en_fond(magasin.supprimer(c[piece]["chemin"]))
        return {"ok": True}

    # ----- Lot 506 : évaluations programmées (Liluvine propose, le super-administrateur approuve) -----------------------
    def _examen_vu(e: dict, compte: Dict[str, Dict[str, int]]) -> Dict[str, Any]:
        n = compte.get(e["id"], {})
        return {**{k: e.get(k) for k in ("id", "tiroir_id", "titre", "duree_min", "tolerance_min", "etat", "raison", "propose_par", "approuve_par", "approuve_le", "cree_le")},
                "debut": _date_s(e["debut_s"]), "fin": _date_s(e["debut_s"] + e["duree_min"] * 60), "entree_jusqu": _date_s(e["debut_s"] + e["tolerance_min"] * 60),
                "libelle_etat": cf.ETATS_EXAMEN.get(e.get("etat"), e.get("etat")), "entres": n.get("entres", 0), "copies": n.get("copies", 0),
                "passe": e["debut_s"] + e["duree_min"] * 60 < time.time(), "rappel": e.get("rappel")}

    @api.get("/centre/admin/examens", tags=["Centre de formations"])
    async def liste_examens(tiroir_id: str = "", _: dict = Depends(super_admin)):
        """Examens programmés (proposés, approuvés, annulés), avec le nombre d'apprenants entrés et de copies rendues."""
        filtre = {"tiroir_id": tiroir_id} if tiroir_id else {}
        liste = await examens.find(filtre, {"_id": 0}).sort("debut_s", -1).to_list(500)
        ids = [e["id"] for e in liste]
        l_pas, l_cop = await asyncio.gather(
            passages.aggregate([{"$match": {"examen_id": {"$in": ids}}}, {"$group": {"_id": "$examen_id", "n": {"$sum": 1}}}]).to_list(500),
            tentatives.aggregate([{"$match": {"examen_id": {"$in": ids}}}, {"$group": {"_id": "$examen_id", "n": {"$sum": 1}}}]).to_list(500))
        compte: Dict[str, Dict[str, int]] = {}
        for x in l_pas:
            compte.setdefault(x["_id"], {})["entres"] = x["n"]
        for x in l_cop:
            compte.setdefault(x["_id"], {})["copies"] = x["n"]
        return {"examens": [_examen_vu(e, compte) for e in liste], "etats": cf.ETATS_EXAMEN,
                "defauts": {"duree_min": cf.EXAMEN_DUREE_DEFAUT, "tolerance_min": cf.EXAMEN_TOLERANCE_DEFAUT}}

    async def _controler_examen(tiroir_id: str, ex: Dict[str, Any]) -> None:
        """Avant d'APPROUVER : questions publiées présentes, aucun autre examen approuvé du tiroir sur la même plage."""
        if not await questions.count_documents({"tiroir_id": tiroir_id, "statut": "publiee"}):
            raise HTTPException(status_code=400, detail="Ce tiroir n'a aucune question publiée : publiez l'évaluation avant de la programmer.")
        autre = cf.chevauche(ex, await examens.find({"tiroir_id": tiroir_id, "etat": "approuve"}, {"_id": 0}).to_list(200))
        if autre:
            raise HTTPException(status_code=409, detail=f"Un examen approuvé occupe déjà cette plage horaire (début {_date_s(autre['debut_s'])[:16].replace('T', ' ')}).")

    @api.post("/centre/admin/tiroirs/{tiroir_id}/examens", tags=["Centre de formations"])
    async def programmer_examen(tiroir_id: str, corps: Examen, adm: dict = Depends(super_admin)):
        """Le super-administrateur programme lui-même un examen : il est approuvé d'emblée."""
        if not await tiroirs.find_one({"id": tiroir_id}, {"_id": 0, "id": 1}):
            raise HTTPException(status_code=404, detail="Tiroir introuvable")
        try:
            ex = cf.examen_valide(corps.model_dump(), time.time())
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        await _controler_examen(tiroir_id, ex)
        fiche = {"id": str(uuid.uuid4()), "tiroir_id": tiroir_id, **ex, "etat": "approuve", "propose_par": adm.get("email"),
                 "approuve_par": adm.get("email"), "approuve_le": _iso(), "cree_le": _iso()}
        await examens.insert_one(fiche.copy())
        return {"ok": True, "examen": _examen_vu(fiche, {})}

    @api.post("/centre/admin/tiroirs/{tiroir_id}/examens/proposer", tags=["Centre de formations"])
    async def liluvine_propose_examen(tiroir_id: str, corps: ConsigneExamen, adm: dict = Depends(super_admin)):
        """Liluvine PROPOSE la date, la durée et la tolérance d'un examen (consigne libre facultative). La proposition est gardée
        « à approuver » : rien n'est ouvert aux apprenants avant l'approbation du super-administrateur."""
        t = await tiroirs.find_one({"id": tiroir_id}, {"_id": 0, "id": 1, "nom": 1})
        if not t:
            raise HTTPException(status_code=404, detail="Tiroir introuvable")
        maintenant = time.time()
        prevus = await examens.find({"tiroir_id": tiroir_id, "etat": {"$ne": "annule"}, "debut_s": {"$gte": maintenant}}, {"_id": 0}).to_list(50)
        nb_q = await questions.count_documents({"tiroir_id": tiroir_id, "statut": "publiee"})
        deja = ", ".join(f"{_date_s(e['debut_s'])[:16]} ({e['duree_min']} min)" for e in prevus)
        demande = (f"AUJOURD'HUI : {_date_s(maintenant)[:16]} (heure du Burkina Faso)\nTIROIR : {t['nom']} ({nb_q} question(s) publiée(s))\n"
                   f"EXAMENS DÉJÀ PRÉVUS : {deja or 'aucun'}\n"
                   f"CONSIGNE DU SUPER-ADMINISTRATEUR : {cf.texte_propre(corps.consigne, 400) or 'aucune'}")
        try:
            brut = cf.extraire_json(await appeler_ia(cf.LILUVINE_EXAMEN_SYSTEME, demande, [], 600))
            ex = cf.examen_valide(brut, maintenant)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=f"Proposition de Liluvine inutilisable ({exc}) : reformulez la consigne ou programmez l'examen vous-même.")
        except Exception as exc:  # noqa: BLE001
            logger.warning("[centre] Liluvine (examen) : %s", exc)
            raise HTTPException(status_code=503, detail="Liluvine n'est pas disponible pour le moment : programmez l'examen vous-même ou réessayez.")
        fiche = {"id": str(uuid.uuid4()), "tiroir_id": tiroir_id, **ex, "titre": ex["titre"] if ex["titre"] != "Évaluation" else f"Évaluation {t['nom']}",
                 "etat": "propose", "propose_par": "liluvine", "consigne": cf.texte_propre(corps.consigne, 400), "cree_le": _iso()}
        await examens.insert_one(fiche.copy())
        return {"ok": True, "examen": _examen_vu(fiche, {})}

    @api.post("/centre/admin/examens/{examen_id}/approuver", tags=["Centre de formations"])
    async def approuver_examen(examen_id: str, corps: Examen, adm: dict = Depends(super_admin)):
        """Le super-administrateur APPROUVE l'examen, tel quel ou corrigé (début, durée, tolérance) : il s'ouvre alors aux apprenants à l'heure dite.
        Sert aussi à modifier un examen approuvé qui n'a pas encore commencé."""
        e = await examens.find_one({"id": examen_id}, {"_id": 0})
        if not e or e.get("etat") == "annule":
            raise HTTPException(status_code=404, detail="Examen introuvable ou annulé")
        if e.get("etat") == "approuve" and e["debut_s"] <= time.time():
            raise HTTPException(status_code=409, detail="Cet examen a déjà commencé : il ne se modifie plus.")
        try:
            ex = {**cf.examen_valide(corps.model_dump(), time.time()), "id": examen_id}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        await _controler_examen(e["tiroir_id"], ex)
        maj = {k: ex[k] for k in ("titre", "debut_s", "duree_min", "tolerance_min")}
        await examens.update_one({"id": examen_id}, {"$set": {**maj, "etat": "approuve", "approuve_par": adm.get("email"), "approuve_le": _iso()}})
        return {"ok": True, "examen": _examen_vu({**e, **maj, "etat": "approuve", "approuve_par": adm.get("email"), "approuve_le": _iso()}, {})}

    @api.delete("/centre/admin/examens/{examen_id}", tags=["Centre de formations"])
    async def annuler_examen(examen_id: str, adm: dict = Depends(super_admin)):
        """Refuser une proposition de Liluvine ou annuler un examen (les copies déjà rendues restent dans les évaluations)."""
        r_ = await examens.update_one({"id": examen_id}, {"$set": {"etat": "annule", "annule_par": adm.get("email"), "annule_le": _iso()}})
        if not r_.matched_count:
            raise HTTPException(status_code=404, detail="Examen introuvable")
        return {"ok": True}

    @api.get("/centre/admin/statistiques", tags=["Centre de formations"])
    async def statistiques_centre(jours: int = 30, _: dict = Depends(super_admin)):
        """Lot 506 — statistiques d'accès et d'utilisation du centre sur les N derniers jours (7 à 365) : chiffres clés, série par jour,
        tableau par tiroir, contenus les plus consultés. Six lectures en parallèle, bornées à la période (règle 7)."""
        jours = max(7, min(365, int(jours)))
        liste_jours = cf.jours_periode(time.time(), jours)
        debut = f"{liste_jours[0]}T00:00:00"
        l_vis, l_prog, l_tent, l_ins, l_tir, l_cont, total = await asyncio.gather(
            visites.find({"jour": {"$gte": liste_jours[0]}}, {"_id": 0}).to_list(50000),
            progressions.find({"vu_le": {"$gte": debut}}, {"_id": 0, "user_id": 1, "contenu_id": 1, "tiroir_id": 1, "termine": 1}).to_list(50000),
            tentatives.find({"cree_le": {"$gte": debut}}, {"_id": 0, "tiroir_id": 1, "pourcentage": 1, "reussie": 1}).to_list(50000),
            profils.find({"cree_le": {"$gte": debut}}, {"_id": 0, "cree_le": 1}).to_list(50000),
            tiroirs.find({}, {"_id": 0, "id": 1, "nom": 1}).to_list(1000),
            contenus.find({}, {"_id": 0, "id": 1, "titre": 1, "tiroir_id": 1}).to_list(5000),
            profils.count_documents({}))
        resultat = cf.statistiques(liste_jours, l_vis, l_prog, l_tent, [x.get("cree_le") for x in l_ins], l_tir, l_cont)
        resultat["cles"]["inscrits"] = total
        return {"jours": jours, "du": liste_jours[0], "au": liste_jours[-1], **resultat}

    # ----- Lot 633 : attestation de réussite ----------------------------------------------------------------------------
    async def _site_public() -> str:
        """Adresse du site mise sur l'attestation et dans le rappel : jamais tirée de la requête (elle pourrait être falsifiée)."""
        s_ = await db.settings.find_one({"_id": "global"}, {"public_base_url": 1}) or {}
        return (s_.get("public_base_url") or os.environ.get("PUBLIC_BASE_URL") or "https://sawalismartsystems.com").rstrip("/")

    @api.get("/centre/tiroirs/{tiroir_id}/attestation", tags=["Centre de formations"])
    async def attestation(tiroir_id: str, user: dict = Depends(apprenant_actif)):
        """Mon attestation en PDF. Créée à la première demande, puis toujours la même (même code de vérification)."""
        t = await _tiroir_visible(tiroir_id, user)
        fiche = await attestations.find_one({"user_id": user["id"], "tiroir_id": tiroir_id}, {"_id": 0})
        if not fiche:
            l_tent, salle, compte = await asyncio.gather(
                tentatives.find({"user_id": user["id"], "tiroir_id": tiroir_id}, {"_id": 0, "details": 0}).sort("cree_le", 1).to_list(500),
                salles.find_one({"id": t["salle_id"]}, {"_id": 0, "nom": 1}),
                db.users.find_one({"id": user["id"]}, {"_id": 0, "full_name": 1, "whatsapp_verifie_le": 1}))
            retenue = ca.tentative_retenue(l_tent)
            if not retenue:
                raise HTTPException(status_code=404, detail="Pas encore d'attestation : réussissez l'évaluation sans avoir ouvert le corrigé avant, ou à un examen programmé.")
            a, m, j = str(retenue["cree_le"])[:10].split("-")
            fiche = {"code": ca.nouveau_code(), "user_id": user["id"], "tiroir_id": tiroir_id, "tentative_id": retenue["id"],
                     "nom": (compte or {}).get("full_name") or user.get("full_name") or "", "numero_verifie": bool((compte or {}).get("whatsapp_verifie_le")),
                     "tiroir": t["nom"], "salle": (salle or {}).get("nom") or "", "pourcentage": retenue["pourcentage"], "date": f"{j}/{m}/{a}",
                     "examen": bool(retenue.get("examen_id")), "essai": l_tent.index(retenue) + 1, "cree_le": _iso()}
            await attestations.insert_one(fiche.copy())
        lien = f"{await _site_public()}/centre/attestation/{fiche['code']}"
        pdf = await asyncio.to_thread(ca.pdf_attestation, fiche, lien)
        return Response(content=pdf, media_type="application/pdf", headers={"Content-Disposition": f'inline; filename="attestation-{fiche["code"]}.pdf"'})

    @api.get("/centre/public/attestations/{code}", tags=["Centre de formations"])
    async def verifier_attestation(code: str):
        """Vérification publique : ce que l'attestation affirme, sans compte ni numéro."""
        await _preparer()
        fiche = await attestations.find_one({"code": code.strip().upper()}, {"_id": 0})
        if not fiche:
            raise HTTPException(status_code=404, detail="Aucune attestation ne porte ce code.")
        return {**{k: fiche.get(k) for k in ("code", "nom", "tiroir", "salle", "pourcentage", "date", "numero_verifie")}, "condition": ca.condition_lisible(fiche)}

    # ----- Lot 633 : rappel WhatsApp avant un examen ------------------------------------------------------------------------
    async def _destinataires_examen(e: dict) -> List[str]:
        """Numéros des apprenants qui suivent le tiroir (ou ont payé la salle), pas encore de copie, ni bloqués, ni impayés. Lectures en bloc."""
        t = await tiroirs.find_one({"id": e["tiroir_id"]}, {"_id": 0, "salle_id": 1}) or {}
        salle = await salles.find_one({"id": t.get("salle_id")}, {"_id": 0}) or {}
        l_prog, l_tent, l_paie = await asyncio.gather(
            progressions.find({"tiroir_id": e["tiroir_id"]}, {"_id": 0, "user_id": 1}).to_list(20000),
            tentatives.find({"tiroir_id": e["tiroir_id"]}, {"_id": 0, "user_id": 1, "examen_id": 1}).to_list(20000),
            paiements.find({"salle_id": t.get("salle_id")}, {"_id": 0, "user_id": 1, "montant": 1, "statut": 1}).to_list(20000))
        rendus = {x["user_id"] for x in l_tent if x.get("examen_id") == e["id"]}
        ids = ({x["user_id"] for x in l_prog + l_tent + l_paie}) - rendus
        l_comptes, l_profils = await asyncio.gather(
            db.users.find({"id": {"$in": list(ids)}}, {"_id": 0, "id": 1, "role": 1, "email": 1, "phone_digits": 1, "whatsapp": 1, "account_status": 1}).to_list(5000),
            profils.find({"user_id": {"$in": list(ids)}}, {"_id": 0}).to_list(5000))
        profil_de = {p["user_id"]: p for p in l_profils}
        paie_de: Dict[str, List[dict]] = {}
        for p in l_paie:
            paie_de.setdefault(p["user_id"], []).append(p)
        numeros: List[str] = []
        for u in l_comptes:
            numero = "".join(ch for ch in str(u.get("phone_digits") or u.get("whatsapp") or "") if ch.isdigit())
            if (not numero or numero in numeros or _est_super(u) or u.get("account_status", "active") != "active"
                    or not cf.situation_salle(salle, paie_de.get(u["id"], []), (profil_de.get(u["id"]) or {}).get("client_id"))["ouvert"]
                    or (await _blocage(u, profil_de.get(u["id"])))["bloque"]):
                continue
            numeros.append(numero)
        return numeros[:ca.RAPPEL_MAX]

    async def _examen_a_rappeler(examen_id: str) -> dict:
        e = await examens.find_one({"id": examen_id}, {"_id": 0})
        if not e or e.get("etat") != "approuve":
            raise HTTPException(status_code=404, detail="Examen introuvable ou pas encore approuvé.")
        if e["debut_s"] <= time.time():
            raise HTTPException(status_code=409, detail="Cet examen a déjà commencé : plus de rappel.")
        return e

    async def _envoyer_rappels(examen_id: str, numeros: List[str], message: str) -> None:
        """Envoi un à un, en arrière-plan : texte libre dans la fenêtre de 24 h, sinon le modèle Meta s'il est réglé, sinon non envoyé."""
        import consignes_masse as cm
        envoyeur, fenetre, modeleur = envoyeurs or cm.envoyeurs_serveur()
        modele = await cm.lire_modele(db)
        compte = {"envoyes": 0, "hors_fenetre": 0, "echecs": 0}
        for numero in numeros:
            try:
                if await fenetre(numero):
                    r_ = await envoyeur(numero, message)
                elif modele.get("nom"):
                    r_ = await modeleur(numero, modele["nom"], modele.get("langue") or "fr", cm.variables_modele("cher apprenant", message))
                else:
                    compte["hors_fenetre"] += 1
                    continue
                compte["envoyes" if r_.get("ok") else "echecs"] += 1
            except Exception as exc:  # noqa: BLE001 — une panne sur un numéro n'arrête pas les autres
                logger.warning("[centre] rappel d'examen : %s", exc)
                compte["echecs"] += 1
            await asyncio.sleep(0.3)
        await examens.update_one({"id": examen_id}, {"$set": {**{f"rappel.{k}": v for k, v in compte.items()}, "rappel.termine": True}})

    @api.get("/centre/admin/examens/{examen_id}/rappel", tags=["Centre de formations"])
    async def apercu_rappel(examen_id: str, _: dict = Depends(super_admin)):
        """Avant d'envoyer : le message, le nombre de destinataires et le dernier rappel."""
        e = await _examen_a_rappeler(examen_id)
        return {"destinataires": len(await _destinataires_examen(e)), "message": ca.message_rappel(e, await _site_public()), "dernier": e.get("rappel")}

    @api.post("/centre/admin/examens/{examen_id}/rappel", tags=["Centre de formations"])
    async def envoyer_rappel(examen_id: str, adm: dict = Depends(super_admin)):
        """Envoie le rappel (confirmé à l'écran). Un seul toutes les 12 heures pour un même examen."""
        e = await _examen_a_rappeler(examen_id)
        numeros = await _destinataires_examen(e)
        if not numeros:
            raise HTTPException(status_code=400, detail="Aucun apprenant à rappeler pour cet examen.")
        maintenant = time.time()
        rappel = {"le": _iso(), "le_s": maintenant, "par": adm.get("email"), "total": len(numeros), "termine": False}
        pris = await examens.update_one({"id": examen_id, "$or": [{"rappel": None}, {"rappel.le_s": {"$lt": maintenant - ca.RAPPEL_ECART_S}}]},
                                        {"$set": {"rappel": rappel}})
        if not pris.modified_count:
            raise HTTPException(status_code=409, detail="Un rappel a déjà été envoyé il y a moins de 12 heures.")
        _en_fond(_envoyer_rappels(examen_id, numeros, ca.message_rappel(e, await _site_public())))
        return {"ok": True, "destinataires": len(numeros)}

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
        # Lot 506 — dernière session de chaque apprenant (début, fin) : une agrégation pour tous
        l_sess = await sessions.aggregate([{"$sort": {"fin_s": -1}}, {"$group": {"_id": "$user_id", "debut_s": {"$first": "$debut_s"}, "fin_s": {"$first": "$fin_s"},
                                                                              "n": {"$sum": 1}}}]).to_list(5000)
        sess = {x["_id"]: x for x in l_sess}
        maintenant = time.time()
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
                           "acces": _acces_vu(p), "paye": int(paye.get(u["id"], 0)), "acces_decision": p.get("acces_decision") or "auto",
                           "blocage": cf.blocage_apprenant(p, _contrat(clients[p["client_id"]]) if p.get("client_id") in clients else None, maintenant),
                           "en_ligne": cf.en_ligne(sess.get(u["id"], {}).get("fin_s"), maintenant), "sessions": sess.get(u["id"], {}).get("n", 0),
                           "session": {"debut": _date_s(sess[u["id"]]["debut_s"]), "fin": _date_s(sess[u["id"]]["fin_s"])} if u["id"] in sess else None})
        lignes.sort(key=lambda l: (not l["en_ligne"], cf.sans_accents(l["nom"] or "")))
        return {"apprenants": lignes, "en_ligne": sum(1 for l in lignes if l["en_ligne"]), "actions_acces": cf.ACTIONS_ACCES}
