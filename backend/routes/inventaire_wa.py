"""routes/inventaire_wa.py — lot 722 : les compteurs d'un inventaire envoient à Liluvine (WhatsApp) les photos de leurs pages annotées.

L'administrateur ouvre une campagne (JSON exporté par Aizenta, numéros autorisés avec prénom). Chaque photo reçue d'un numéro autorisé est
gardée, lue par l'IA en arrière-plan, et l'expéditeur reçoit un accusé (lignes lues, N° à vérifier) : JAMAIS les stocks ni les valeurs.
Le mot « état » donne l'avancement. L'écran fournit le JSON complété, le rapport CSV et le compte rendu, recalculés à la demande.
Collections : `inventaire_wa` (campagnes), `inventaire_wa_photos` (photos et lectures).
"""
from __future__ import annotations

import asyncio
import base64
import io
import logging
import re
import time
import uuid
from pathlib import Path
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from fastapi import Depends, File, Form, HTTPException, Response, UploadFile
from pydantic import BaseModel, Field

import centre_formation as cf
import inventaire_corrections as IC
import inventaire_wa as I
import ocr_pointage as O
from routes.liluvine_partage import est_admin

logger = logging.getLogger("uvicorn.error")
LECTURES_EN_PARALLELE = 10
PHOTOS_MAX = 600                  # un gros inventaire dépasse 100 pages, comptées en salle puis au magasin
TAG = "Inventaire par WhatsApp"
INTERNE: Dict[str, Any] = {}          # `media` et `texte` : appelées par le webhook WhatsApp (server_parts/p12)


class CorpsCampagne(BaseModel):
    correspondants: Optional[str] = Field(default=None, max_length=4000)
    nom: Optional[str] = None
    client_id: Optional[str] = None                 # lot 737 : « » = aucun client
    ouverte: Optional[bool] = None
    corrections: Optional[bool] = None             # lot 749 : les prochaines photos sont des pages d'écarts
    responsable: Optional[str] = Field(default=None, max_length=120)


class Decision(BaseModel):
    statut: str = Field(pattern="^(validee|refusee|a_valider)$")
    chrono: Optional[int] = None
    inv_mag: Optional[int] = Field(default=None, ge=0, le=1000000)
    inv_sv: Optional[int] = Field(default=None, ge=0, le=1000000)
    peremption: str = Field(default="", max_length=10)


def _normaliser(numero: str) -> str:
    return cf.normaliser_whatsapp(numero, "226") or ""


async def noter_arrivees(corps: Any) -> None:
    """Lot 736 — appelé par le webhook AVANT tout traitement : les photos d'un compteur sont notées, rien n'est perdu
    si le serveur est coupé ensuite. Ne lève jamais."""
    noter = INTERNE.get("noter")
    try:
        if noter:
            await noter(corps)
    except Exception as exc:  # noqa: BLE001
        logger.warning("[inventaire-wa] arrivée non notée : %s", type(exc).__name__)


async def media_recu(*, numero: str, chemin: str, mime: str, message_id: str = "") -> bool:
    """True si ce numéro compte dans une campagne ouverte : la photo est alors prise en charge ici."""
    traiter = INTERNE.get("media")
    try:
        return bool(traiter and await traiter(numero, chemin, mime, message_id))
    except Exception as exc:  # noqa: BLE001 — la réception WhatsApp ne doit jamais casser
        logger.warning("[inventaire-wa] photo non prise en charge : %s", type(exc).__name__, exc_info=True)
        return False


async def texte_recu(*, numero: str, texte: str) -> bool:
    """True si le message est la demande « état » d'un compteur."""
    traiter = INTERNE.get("texte")
    try:
        return bool(traiter and await traiter(numero, texte))
    except Exception as exc:  # noqa: BLE001
        logger.warning("[inventaire-wa] message non pris en charge : %s", type(exc).__name__)
        return False


async def message_d_inventaire(*, numero: str, mtype: str, texte: str = "", mime: str = "") -> bool:
    """Lot 725 — ce message appartient-il à un inventaire ouvert (page photographiée ou « état » d'un compteur) ?
    Le webhook s'en sert pour ne RIEN relayer. En cas de doute (erreur), comportement habituel."""
    try:
        concerne = INTERNE.get("concerne")
        return bool(concerne and await concerne(numero, mtype, texte, mime))
    except Exception as exc:  # noqa: BLE001
        logger.warning("[inventaire-wa] contrôle impossible : %s", type(exc).__name__)
        return False


def images_legeres(contenu: bytes, mime: str) -> List[bytes]:
    """Lot 739 — une photo est déjà un JPEG rangé dans son PDF : on le reprend tel quel au lieu de redessiner la page
    à 200 points par pouce (le serveur, 512 Mo, était coupé). Autre PDF : préparation habituelle."""
    if mime == "application/pdf":
        import fitz  # PyMuPDF
        from ocr_core.prepare import shrink_image
        with fitz.open(stream=contenu, filetype="pdf") as pdf:
            if 0 < pdf.page_count <= 5:
                incluses = [p.get_images(full=True) for p in pdf]
                if all(len(i) == 1 and not p.rotation and not p.get_text().strip() for i, p in zip(incluses, pdf)):
                    brutes = [pdf.extract_image(i[0][0]) for i in incluses]
                    if all(b.get("ext") in ("jpeg", "jpg") for b in brutes):
                        return [shrink_image(b["image"]) for b in brutes]
    return O.pages_en_images(contenu, mime)


def liberer_memoire() -> None:
    """Lot 739 — rend au système la mémoire laissée par le traitement des images (Linux)."""
    try:
        import ctypes
        import gc
        gc.collect()
        ctypes.CDLL("libc.so.6").malloc_trim(0)
    except Exception:  # noqa: BLE001 — autre système : rien à faire
        pass


def vignette_jpeg(contenu: bytes, mime: str) -> str:
    """Lot 726 — petite image (360 px au plus) de la première page, en « data URL »."""
    from PIL import Image
    image = Image.open(io.BytesIO(images_legeres(contenu, mime)[0])).convert("RGB")
    image.thumbnail((360, 360))
    sortie = io.BytesIO()
    image.save(sortie, "JPEG", quality=70)
    return "data:image/jpeg;base64," + base64.b64encode(sortie.getvalue()).decode()


def setup_inventaire_wa_routes(*, db, api, get_current_user, wa_send_text, lire_pages=None, modele: str = "", upload_dir=None, telecharger_media=None,
                               lire_corrections=None) -> None:
    campagnes, photos = db.inventaire_wa, db.inventaire_wa_photos
    corrections = db.inventaire_wa_corrections     # lot 749 : propositions lues sur les pages d'écarts, validées à la main
    verrou = asyncio.Semaphore(LECTURES_EN_PARALLELE)   # lot 741 : l'attente de l'IA coûte peu de mémoire
    une_image = asyncio.Lock()                    # lot 739 : UNE image préparée à la fois (lectures et vignettes)
    en_cours: set = set()                         # lot 735 : photos en cours de lecture sur ce serveur
    limite = {"jusqua": 0.0}                      # lot 742 : pause quand le compte IA refuse pour limite atteinte
    taches: set = set()
    bilans: Dict[str, tuple] = {}                 # lot 723 : dernier bilan calculé par inventaire (règle 7 : jamais refait à chaque clic)
    calculs: Dict[str, asyncio.Lock] = {}

    def _maintenant() -> str:
        return datetime.now(timezone.utc).isoformat()

    async def _lire(images: List[bytes], nom: str):
        if lire_pages:
            return await lire_pages(images, nom)
        from ocr_core import default_model_id
        return await O.lire_pages(images, nom, modele or default_model_id())

    async def _campagne_du(numero: str) -> Optional[tuple]:
        """La campagne ouverte la plus récente dont ce numéro fait partie (comparaison sur les 8 derniers chiffres)."""
        fin = re.sub(r"\D", "", numero or "")[-8:]
        if len(fin) < 8:
            return None
        async for c in campagnes.find({"ouverte": True}, {"_id": 0, "json": 0}).sort("cree_le", -1):
            for m in c.get("correspondants") or []:
                if m["numero"][-8:] == fin:
                    return c, m
        return None

    async def _dire(numero: str, texte: str) -> None:
        try:
            await wa_send_text(f"+{numero}", texte)
        except Exception:  # noqa: BLE001
            logger.warning("[inventaire-wa] réponse non envoyée", exc_info=True)

    async def _traiter(ident: str, silencieux: bool = False) -> None:
        doc = await photos.find_one({"id": ident}, {"_id": 0, "contenu": 0, "vignette": 0, "pages": 0})
        if not doc:
            return
        async with verrou:
            if time.monotonic() < limite["jusqua"]:   # lot 742 : inutile d'insister pendant la pause
                if not silencieux:
                    await _dire(doc["numero"], f"Photo {doc['rang']} reçue. " + I.MESSAGE_LIMITE)
                return
            try:
                # Le fichier n'est chargé qu'à son tour ; chaque essai est compté (3 au plus en reprise automatique)
                await photos.update_one({"id": ident}, {"$inc": {"essais3": 1}})
                doc["contenu"] = (await photos.find_one({"id": ident}, {"_id": 0, "contenu": 1}))["contenu"]
                async with une_image:             # lot 741 : préparation une par une, lectures en parallèle
                    images = await asyncio.to_thread(images_legeres, bytes(doc.pop("contenu")), doc["mime"])
                if doc.get("correction"):
                    await _lire_ecarts(doc, images, silencieux)
                    return
                debut = time.monotonic()
                pages, mesures = await _lire(images, f"photo {doc['rang']}")
                logger.info("[inventaire-wa] photo %s : lecture en %.0f s (%s page(s) lue(s))", doc["rang"], time.monotonic() - debut, len(pages or []))
                if not pages:
                    raise ValueError("; ".join(mesures.get("erreurs_pages") or []) or "aucune page lue")
                bilan = I.bilan_photo(pages)
                await photos.update_one({"id": ident}, {"$set": {"etat": "lue", "pages": pages, "bilan": bilan, "erreur": "", "lue_le": _maintenant()}})
                if not silencieux:
                    await _dire(doc["numero"], I.message_photo(doc["rang"], bilan))
                if len(en_cours) <= 1:            # lot 739 : une fois la file lue, pas après chaque photo
                    t = asyncio.create_task(_preparer_bilan(doc["campagne"]))
                    taches.add(t)
                    t.add_done_callback(taches.discard)
            except Exception as exc:  # noqa: BLE001 — IA indisponible, image illisible : la photo reste, « Relire » la reprend
                logger.warning("[inventaire-wa] lecture impossible : %s", type(exc).__name__, exc_info=True)
                await photos.update_one({"id": ident}, {"$set": {"etat": "echec", "erreur": str(exc)[:200]}})
                if I.limite_du_compte_ia(str(exc)):       # lot 742 : l'essai ne compte pas, reprise plus tard
                    limite["jusqua"] = time.monotonic() + 300
                    await photos.update_one({"id": ident}, {"$inc": {"essais3": -1}})
                    if not silencieux:
                        await _dire(doc["numero"], f"Photo {doc['rang']} reçue. " + I.MESSAGE_LIMITE)
                elif not silencieux:
                    await _dire(doc["numero"], f"Photo {doc['rang']} : la lecture n'a pas abouti. Elle est gardée ; renvoyez-la si on vous le demande.")
            finally:
                liberer_memoire()

    async def _lire_ecarts(doc: dict, images: List[bytes], silencieux: bool) -> None:
        """Lot 749 — page d'écarts : seules les écritures manuscrites, en propositions à valider."""
        if lire_corrections:
            lues = await lire_corrections(images, f"photo {doc['rang']}")
        else:
            from ocr_core import default_model_id
            lues = await IC.lire(images, f"photo {doc['rang']}", modele or default_model_id())
        c = await campagnes.find_one({"id": doc["campagne"]}, {"_id": 0, "json": 1})
        propositions = IC.proposer(lues, O.charger_json_inventaire(bytes(c["json"])))
        await corrections.delete_many({"photo": doc["id"], "statut": "a_valider"})   # relecture : pas de doublon
        deja = {d.get("chrono") for d in await corrections.find({"photo": doc["id"]}, {"_id": 0, "chrono": 1}).to_list(1000)}
        nouvelles = [{"_id": uuid.uuid4().hex, "campagne": doc["campagne"], "photo": doc["id"], "rang": doc["rang"], "expediteur": doc["nom"],
                      "statut": "a_valider", "lue_le": _maintenant(), **p} for p in propositions if p["chrono"] is None or p["chrono"] not in deja]
        if nouvelles:
            await corrections.insert_many(nouvelles)
        await photos.update_one({"id": doc["id"]}, {"$set": {"etat": "lue", "pages": [], "erreur": "", "lue_le": _maintenant()}})
        if not silencieux:
            await _dire(doc["numero"], f"Page d'écarts (photo {doc['rang']}) lue : {len(nouvelles)} correction(s) à valider dans SAWALI.")

    async def _relire_pied(ident: str, cid: str) -> None:
        """Lot 734 — photo lue avant la lecture du bas de page : relue sans aucun message à l'expéditeur."""
        async with verrou:
            try:
                doc = await photos.find_one({"id": ident})
                images = await asyncio.to_thread(images_legeres, bytes(doc["contenu"]), doc["mime"])
                pages, _ = await _lire(images, f"photo {doc['rang']}")
                if not pages:
                    return
                for page in pages:
                    page.setdefault("pied", None)
                await photos.update_one({"id": ident}, {"$set": {"pages": pages, "bilan": I.bilan_photo(pages), "lue_le": _maintenant()}})
                await _preparer_bilan(cid)
            except Exception:  # noqa: BLE001 — l'ancienne lecture reste
                logger.warning("[inventaire-wa] numéro de page non relu", exc_info=True)

    en_relecture: set = set()

    async def _completer_pieds(cid: str) -> None:
        lues = await photos.find({"campagne": cid, "etat": "lue", "ecartee": {"$ne": True}}, {"_id": 0, "id": 1, "pages": 1}).to_list(PHOTOS_MAX)
        for d in lues:
            if d["id"] not in en_relecture and any("pied" not in p for p in d.get("pages") or []):
                en_relecture.add(d["id"])
                t = asyncio.create_task(_relire_pied(d["id"], cid))
                taches.add(t)
                t.add_done_callback(taches.discard)
                t.add_done_callback(lambda _, i=d["id"]: en_relecture.discard(i))

    def _lancer(ident: str, silencieux: bool = False) -> None:
        if ident in en_cours:
            return
        en_cours.add(ident)
        t = asyncio.create_task(_traiter(ident, silencieux))
        taches.add(t)
        t.add_done_callback(taches.discard)
        t.add_done_callback(lambda _: en_cours.discard(ident))

    arrivees = db.inventaire_wa_arrivees
    rattrapages: set = set()

    async def _archiver(chemin_r2: str, octets: bytes, mime: str) -> str:
        """Lot 736 — la page est mise à l'abri sur R2 avant toute lecture ; « » si R2 n'a pas répondu."""
        try:
            import storage
            if not storage.config_r2():
                return ""
            ecrit = await asyncio.wait_for(storage.aupload_bytes(chemin_r2, octets, mime), 30)
            logger.info("[inventaire-wa] page rangée sur R2 : %s", ecrit)
            return ecrit
        except Exception as exc:  # noqa: BLE001 — la copie en base reste, le rangement sera retenté
            logger.warning("[inventaire-wa] rangement R2 impossible : %s", type(exc).__name__)
            return ""

    async def _noter(corps: Any) -> None:
        nouvelles = set()
        for entree in (corps or {}).get("entry") or []:
            for changement in entree.get("changes") or []:
                for msg in (changement.get("value") or {}).get("messages") or []:
                    media = msg.get(msg.get("type") or "") if msg.get("type") in ("image", "document") else None
                    if not media or not media.get("id") or not msg.get("id"):
                        continue
                    numero = re.sub(r"\D", "", str(msg.get("from") or ""))
                    trouve = await _campagne_du(numero)
                    if not trouve:
                        continue
                    await arrivees.update_one({"_id": msg["id"]}, {"$setOnInsert": {
                        "campagne": trouve[0]["id"], "numero": numero, "media_id": media["id"], "recu_le": _maintenant(), "essais": 0}}, upsert=True)
                    nouvelles.add(trouve[0]["id"])
        for cid in nouvelles:
            await _reprendre(cid)

    INTERNE["noter"] = _noter

    async def _rattraper(cid: str) -> None:
        """Arrivées restées sans photo (traitement coupé) : retéléchargées chez WhatsApp ; photos sans copie R2 : rangées."""
        try:
            limite = (datetime.now(timezone.utc) - timedelta(minutes=3)).isoformat()
            for a in await arrivees.find({"campagne": cid, "fait": {"$ne": True}, "essais": {"$lt": 3}, "recu_le": {"$lt": limite}}).to_list(PHOTOS_MAX):
                if await photos.find_one({"campagne": cid, "wa_msg_id": a["_id"]}, {"_id": 0, "id": 1}):
                    await arrivees.update_one({"_id": a["_id"]}, {"$set": {"fait": True}})
                    continue
                if not telecharger_media or not upload_dir:
                    continue
                await arrivees.update_one({"_id": a["_id"]}, {"$inc": {"essais": 1}})
                recu = await telecharger_media(a["media_id"])
                if recu.get("ok"):
                    await _media(a["numero"], str(Path(upload_dir) / recu["stored_name"]), recu.get("mime_type") or "", message_id=a["_id"])
            campagne = await campagnes.find_one({"id": cid}, {"_id": 0, "id": 1, "nom": 1, "client": 1})
            for d in await photos.find({"campagne": cid, "archive": {"$in": [None, ""]}}, {"_id": 0, "id": 1, "rang": 1, "nom": 1}).to_list(PHOTOS_MAX):
                plein = await photos.find_one({"id": d["id"]}, {"_id": 0, "contenu": 1, "mime": 1})
                chemin = await _archiver(I.chemin_page(campagne, d["rang"], d["nom"], d["id"], "pdf"), bytes(plein["contenu"]), plein["mime"])
                if not chemin:
                    break
                await photos.update_one({"id": d["id"]}, {"$set": {"archive": chemin}})
        except Exception:  # noqa: BLE001 — retenté à la prochaine demande
            logger.warning("[inventaire-wa] rattrapage interrompu", exc_info=True)

    async def _ecarter_doublons(cid: str) -> None:
        """Lot 739 — une même photo enregistrée deux fois : la seconde est écartée (elle reste visible et rétablissable)."""
        vus: Dict[str, str] = {}
        docs = await photos.find({"campagne": cid, "ecartee": {"$ne": True}}, {"_id": 0, "id": 1, "wa_msg_id": 1, "etat": 1, "rang": 1}).to_list(PHOTOS_MAX)
        for d in sorted(docs, key=lambda x: (x.get("etat") != "lue", x.get("rang", 0))):
            message = d.get("wa_msg_id")
            if not message:
                continue
            if message in vus:
                await photos.update_one({"id": d["id"]}, {"$set": {"ecartee": True, "doublon": True}})
            else:
                vus[message] = d["id"]

    async def _reprendre(cid: str) -> None:
        """Lot 735 — un redémarrage du serveur coupe les lectures : les photos restées non lues sont relancées."""
        await _ecarter_doublons(cid)
        restees = await photos.find({"campagne": cid, "etat": {"$in": ["recue", "echec"]}, "ecartee": {"$ne": True},
                                     "essais3": {"$not": {"$gte": 3}}}, {"_id": 0, "id": 1}).sort("rang", 1).to_list(PHOTOS_MAX)
        for d in restees:
            _lancer(d["id"], silencieux=True)
        if cid not in rattrapages:                    # en arrière-plan : jamais d'attente pour l'écran
            rattrapages.add(cid)
            t = asyncio.create_task(_rattraper(cid))
            taches.add(t)
            t.add_done_callback(taches.discard)
            t.add_done_callback(lambda _: rattrapages.discard(cid))

    async def _media(numero: str, chemin: str, mime: str, message_id: str = "") -> bool:
        trouve = await _campagne_du(numero)
        if not trouve:
            return False
        c, m = trouve
        mime = (mime or "").split(";")[0]
        if mime != "application/pdf" and not mime.startswith("image/"):
            return False
        numero = re.sub(r"\D", "", numero)
        if message_id and await photos.find_one({"campagne": c["id"], "wa_msg_id": message_id}, {"_id": 0, "id": 1}):
            return True                               # déjà prise (rattrapage et webhook en même temps)
        if message_id:
            libre = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
            await arrivees.update_one({"_id": message_id}, {"$setOnInsert": {"campagne": c["id"], "numero": numero, "recu_le": _maintenant(), "essais": 3}}, upsert=True)
            pris = await arrivees.update_one({"_id": message_id, "$or": [{"pris_le": None}, {"pris_le": {"$lt": libre}}]}, {"$set": {"pris_le": _maintenant()}})
            if not pris.modified_count:
                return True                           # un autre traitement s'en occupe
        deja = await photos.count_documents({"campagne": c["id"]})
        if deja >= PHOTOS_MAX:
            await _dire(numero, "La limite de photos de cet inventaire est atteinte. Prévenez le responsable.")
            return True
        try:
            with open(chemin, "rb") as f:
                octets = f.read()
            # Lot 736 — l'original est rangé sur R2 AVANT toute préparation ou lecture
            extension = {"application/pdf": "pdf", "image/png": "png", "image/webp": "webp"}.get(mime, "jpg")
            dernier = await photos.find({"campagne": c["id"]}, {"rang": 1}).sort("rang", -1).to_list(1)
            prevu = (dernier[0]["rang"] if dernier else 0) + 1
            archive = await _archiver(I.chemin_page(c, prevu, m["nom"], uuid.uuid4().hex, extension), octets, mime)
            if mime != "application/pdf":      # redressée et réduite : même préparation que sur le portail
                octets, mime = await asyncio.to_thread(O.photos_en_pdf, [octets]), "application/pdf"
        except (OSError, ValueError):
            await _dire(numero, "Cette photo n'a pas pu être lue. Renvoyez-la, s'il vous plaît.")
            return True
        dernier = await photos.find({"campagne": c["id"]}, {"rang": 1}).sort("rang", -1).to_list(1)
        ident = uuid.uuid4().hex
        rang = (dernier[0]["rang"] if dernier else 0) + 1
        await photos.insert_one({"id": ident, "campagne": c["id"], "rang": rang, "numero": numero, "nom": m["nom"], "mime": mime,
                                 "contenu": octets, "etat": "recue", "recue_le": _maintenant(), "correction": bool(c.get("corrections")), "wa_msg_id": message_id, "archive": archive})
        await _dire(numero, f"{m['nom']}, photo {rang} reçue ({c['nom']}). Je la lis…")
        _lancer(ident)
        return True

    async def _lues(cid: str) -> List[dict]:
        docs = await photos.find({"campagne": cid, "etat": "lue", "ecartee": {"$ne": True}, "correction": {"$ne": True}}, {"_id": 0, "contenu": 0, "vignette": 0}).sort("rang", 1).to_list(PHOTOS_MAX)
        return [{"nom": f"photo {d['rang']} ({d['nom']})", "expediteur": d["nom"], "qui": d.get("numero"), "pages": d.get("pages")} for d in docs]

    async def _assembler(c: dict) -> Dict[str, Any]:
        # Plus de 10 s pour un inventaire de 3 000 lignes : on garde le résultat tant que les photos lues ne changent pas
        async with calculs.setdefault(c["id"], asyncio.Lock()):
            marques = await photos.find({"campagne": c["id"], "etat": "lue", "ecartee": {"$ne": True}}, {"_id": 0, "id": 1, "lue_le": 1}).sort("rang", 1).to_list(PHOTOS_MAX)
            validees = await corrections.find({"campagne": c["id"], "statut": "validee"}).sort("validee_le", 1).to_list(5000)
            signature = tuple((m["id"], m.get("lue_le")) for m in marques) + tuple((v["_id"], v.get("validee_le")) for v in validees)
            if bilans.get(c["id"], (None,))[0] != signature:
                resultat = await asyncio.to_thread(I.assembler, bytes(c["json"]), await _lues(c["id"]), c["fichier"])
                if validees:                          # lot 749 : les corrections validées remplacent le comptage
                    complet = O.charger_json_inventaire(resultat["json"])
                    resultat["corrections"] = IC.appliquer(complet, validees)
                    resultat["json"] = O.json_windev(complet)
                    resultat["restants"] = [n for n in resultat["restants"] if n not in resultat["corrections"]]
                    resultat["comptees"] = resultat["total"] - len(resultat["restants"])
                bilans[c["id"]] = (signature, resultat)
            return bilans[c["id"]][1]

    async def _preparer_bilan(cid: str) -> None:
        """Après chaque photo lue : le bilan est calculé d'avance, l'écran et « état » répondent tout de suite."""
        try:
            c = await campagnes.find_one({"id": cid})
            if c:
                await _assembler(c)
        except Exception:  # noqa: BLE001 — il sera recalculé à la demande
            logger.warning("[inventaire-wa] bilan non préparé", exc_info=True)

    async def _texte(numero: str, texte: str) -> bool:
        if INTERNE.get("commande") and await INTERNE["commande"](numero, texte):   # lot 743 : « envoyer inventaire », OUI, OUI
            return True
        if (texte or "").strip().lower().rstrip(" ?!.") not in ("état", "etat"):
            return False
        trouve = await _campagne_du(numero)
        if not trouve:
            return False
        c = await campagnes.find_one({"id": trouve[0]["id"]})
        r = await _assembler(c)
        # Lot 733 — seulement les pages reçues, au total puis par expéditeur (demande du propriétaire)
        envois = await photos.find({"campagne": c["id"], "ecartee": {"$ne": True}}, {"_id": 0, "nom": 1, "etat": 1}).sort("rang", 1).to_list(PHOTOS_MAX)
        message = f"{c['nom']} : {r['comptees']} lignes comptées sur {r['total']}."
        message += I.texte_des_pages(I.etat_des_pages(r["feuilles"]))
        detail_envois = I.par_expediteur(envois, r["feuilles"], avec_photos=False)
        if detail_envois:
            message += "\n\nPar expéditeur :\n" + "\n".join("• " + ligne for ligne in detail_envois)
        en_attente = sum(1 for e in envois if e.get("etat") != "lue")
        if en_attente and time.monotonic() < limite["jusqua"]:
            message += f"\n\n{en_attente} photo(s) non lue(s). " + I.MESSAGE_LIMITE
        elif en_attente:
            message += f"\n\n{en_attente} photo(s) en cours de lecture : renvoyez « état » dans quelques minutes."
        await _reprendre(c["id"])
        await _completer_pieds(c["id"])
        # WhatsApp refuse un texte de plus de 4096 caractères
        await _dire(re.sub(r"\D", "", numero), message if len(message) <= 4000 else message[:3999] + "…")
        return True

    async def _concerne(numero: str, mtype: str, texte: str, mime: str) -> bool:
        if mtype == "text" and INTERNE.get("concerne_commande") and await INTERNE["concerne_commande"](numero, texte):
            return True
        mime = (mime or "").split(";")[0]
        page = mtype in ("image", "document") and (mime == "application/pdf" or mime.startswith("image/"))
        etat = mtype == "text" and (texte or "").strip().lower().rstrip(" ?!.") in ("état", "etat")
        return (page or etat) and await _campagne_du(numero) is not None

    INTERNE["media"], INTERNE["texte"], INTERNE["concerne"] = _media, _texte, _concerne
    INTERNE["assembler"], INTERNE["dire"] = _assembler, _dire                      # lot 743 : envoi vers Aizenta

    # ------------------------------------------------------------------------------------------------ écran de l'administrateur
    def _admin(user: dict) -> None:
        if not est_admin(user):
            raise HTTPException(status_code=403, detail="Réservé à l'administrateur")

    async def _campagne(cid: str, avec_json: bool = False) -> dict:
        c = await campagnes.find_one({"id": cid}, {"_id": 0, "pdf_cloture": 0} if avec_json else {"_id": 0, "json": 0, "pdf_cloture": 0})
        if not c:
            raise HTTPException(status_code=404, detail="Inventaire introuvable")
        return c

    def _correspondants(texte: str) -> List[dict]:
        liste, refus = I.lire_correspondants(texte, _normaliser)
        if refus or not liste:
            raise HTTPException(status_code=400, detail="Numéro non reconnu : " + " | ".join(refus[:5]) if refus else "Saisissez au moins un numéro.")
        return liste[:40]

    async def _client(client_id: str) -> Optional[dict]:
        """Lot 737 — le client (tenant) de l'inventaire, relu dans les comptes : on ne croit pas le texte de l'écran."""
        if not client_id.strip():
            return None
        u = await db.users.find_one({"id": client_id.strip()}, {"_id": 0, "id": 1, "client_code": 1, "full_name": 1, "company": 1})
        if not u:
            raise HTTPException(status_code=400, detail="Client introuvable")
        return {"id": u["id"], "code": u.get("client_code") or "", "nom": u.get("company") or u.get("full_name") or ""}

    @api.get("/admin/inventaire-wa", tags=[TAG])
    async def lister(user: dict = Depends(get_current_user)):
        _admin(user)
        return {"campagnes": await campagnes.find({}, {"_id": 0, "json": 0, "pdf_cloture": 0, "plan_pages": 0}).sort("cree_le", -1).to_list(100)}

    @api.post("/admin/inventaire-wa", tags=[TAG], status_code=201)
    async def creer(fichier: UploadFile = File(...), nom: str = Form(...), correspondants: str = Form(...), responsable: str = Form(""), client_id: str = Form(""), user: dict = Depends(get_current_user)):
        _admin(user)
        octets = await fichier.read()
        if len(octets) > 5_000_000:
            raise HTTPException(status_code=413, detail="Fichier trop volumineux")
        try:
            doc = O.charger_json_inventaire(octets)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        c = {"id": uuid.uuid4().hex, "nom": nom.strip()[:80] or "Inventaire", "fichier": (fichier.filename or "inventaire.json")[:120],
             "lignes": len(doc[O.CLE_TABLE]), "correspondants": _correspondants(correspondants), "ouverte": True,
             "cree_le": _maintenant(), "cree_par": user.get("email"),
             "responsable": _correspondants(responsable)[0] if responsable.strip() else None, "client": await _client(client_id)}
        await campagnes.insert_one({**c, "json": octets})
        return c

    @api.put("/admin/inventaire-wa/{cid}", tags=[TAG])
    async def modifier(cid: str, d: CorpsCampagne, user: dict = Depends(get_current_user)):
        _admin(user)
        avant = await _campagne(cid)
        maj: Dict[str, Any] = {}
        if d.responsable is not None:
            maj["responsable"] = _correspondants(d.responsable)[0] if d.responsable.strip() else None
        if d.correspondants is not None:
            maj["correspondants"] = _correspondants(d.correspondants)
        if d.ouverte is not None:
            maj["ouverte"] = d.ouverte
        if d.corrections is not None:
            maj["corrections"] = d.corrections
        if d.nom is not None and d.nom.strip():
            maj["nom"] = d.nom.strip()[:80]
        if d.client_id is not None:
            maj["client"] = await _client(d.client_id)
        if maj:
            await campagnes.update_one({"id": cid}, {"$set": maj})
        if maj.get("client", avant.get("client")) != avant.get("client") or maj.get("nom", avant.get("nom")) != avant.get("nom"):
            await photos.update_many({"campagne": cid}, {"$set": {"archive": ""}})   # rangées à nouveau sous le bon dossier
            await _reprendre(cid)
        if d.ouverte is False and avant.get("ouverte") and INTERNE.get("cloture"):
            await INTERNE["cloture"](cid)          # lot 729 : PDF puis liens, en arrière-plan
        return await _campagne(cid)

    @api.get("/admin/inventaire-wa/{cid}", tags=[TAG])
    async def detail(cid: str, user: dict = Depends(get_current_user)):
        _admin(user)
        c = await _campagne(cid, avec_json=True)
        await _reprendre(cid)
        recues, resultat = await asyncio.gather(
            photos.find({"campagne": cid}, {"_id": 0, "contenu": 0, "pages": 0, "vignette": 0}).sort("rang", 1).to_list(PHOTOS_MAX), _assembler(c))
        c.pop("json", None)
        c.pop("plan_pages", None)
        return {**c, "par_expediteur": I.par_expediteur([p for p in recues if not p.get("ecartee")], resultat["feuilles"]), "pages_liste": I.etat_des_pages(resultat["feuilles"]), "photos": recues, "comptees": resultat["comptees"], "total": resultat["total"],
                "restants": I.plages(resultat["restants"], 60), "compte_rendu": resultat["compte_rendu"]}

    @api.post("/admin/inventaire-wa/{cid}/recuperer", tags=[TAG])
    async def recuperer(cid: str, user: dict = Depends(get_current_user)):
        """Lot 732 — compare les photos reçues par SAWALI (messagerie) avec celles de l'inventaire et reprend les manquantes."""
        _admin(user)
        c = await _campagne(cid)
        if not c.get("ouverte"):
            raise HTTPException(status_code=409, detail="Inventaire clos : rouvrez-le d'abord.")
        noms = {m["numero"][-8:]: m["nom"] for m in c.get("correspondants") or []}
        messages = await db.whatsapp_messages.find(
            {"direction": "inbound", "received_at": {"$gte": c["cree_le"]}, "message_type": {"$in": ["image", "document"]}},
            {"_id": 0}).sort("received_at", 1).to_list(3000)
        libres = await photos.find({"campagne": cid}, {"_id": 0, "numero": 1, "recue_le": 1, "wa_msg_id": 1}).to_list(PHOTOS_MAX)

        def _instant(texte: str) -> float:
            try:
                return datetime.fromisoformat(str(texte).replace("Z", "+00:00")).timestamp()
            except ValueError:
                return 0.0

        bilan: Dict[str, Dict[str, Any]] = {k: {"nom": v, "recus": 0, "deja": 0, "recuperees": 0, "illisibles": 0} for k, v in noms.items()}
        a_reprendre = []
        connus = {p.get("wa_msg_id") for p in libres if p.get("wa_msg_id")}
        libres = [p for p in libres if not p.get("wa_msg_id")]
        for m in messages:
            cle = re.sub(r"\D", "", str(m.get("phone_digits") or m.get("from") or ""))[-8:]
            if cle not in bilan:
                continue
            bilan[cle]["recus"] += 1
            if m.get("wa_message_id") in connus:
                bilan[cle]["deja"] += 1
                continue
            # Photo prise en charge à l'arrivée : même expéditeur, à moins de 3 minutes
            quand = _instant(m.get("received_at"))
            proches = [p for p in libres if p["numero"][-8:] == cle and abs(_instant(p["recue_le"]) - quand) < 180]
            if proches:
                libres.remove(min(proches, key=lambda p: abs(_instant(p["recue_le"]) - quand)))
                bilan[cle]["deja"] += 1
            else:
                a_reprendre.append((cle, m))

        for cle, m in a_reprendre:
            fiche = await db.files.find_one({"id": m.get("media_id")}, {"_id": 0}) if m.get("media_id") else None
            pris = False
            if fiche and fiche.get("stored_name") and upload_dir:
                chemin = Path(upload_dir) / fiche["stored_name"]
                if not chemin.exists():
                    from fichiers_absents import rapatrier_fichier
                    await rapatrier_fichier(db, fiche, chemin)
                if chemin.exists():
                    pris = await _media(str(m.get("phone_digits") or ""), str(chemin), m.get("media_mime_type") or "",
                                        message_id=str(m.get("wa_message_id") or ""))
            bilan[cle]["recuperees" if pris else "illisibles"] += 1
        await _completer_pieds(cid)
        return {"expediteurs": list(bilan.values()), "recuperees": sum(b["recuperees"] for b in bilan.values())}

    @api.get("/admin/inventaire-wa/{cid}/corrections", tags=[TAG])
    async def lister_corrections(cid: str, user: dict = Depends(get_current_user)):
        _admin(user)
        c = await _campagne(cid, avec_json=True)
        resultat, propositions = await asyncio.gather(
            _assembler(c), corrections.find({"campagne": cid}).sort([("rang", 1), ("n_lu", 1)]).to_list(5000))
        valeurs = {l["Chrono"]: l for l in O.charger_json_inventaire(resultat["json"])[O.CLE_TABLE]}
        for p in propositions:
            p["id"] = p.pop("_id")
            ligne = valeurs.get(p.get("chrono")) or {}
            p["actuel"] = {"magasin": ligne.get("IMagasin"), "salle": ligne.get("ISalle"), "peremption": str(ligne.get("Peremption1") or "").strip()}
        return {"corrections": propositions, "active": bool(c.get("corrections"))}

    @api.put("/admin/inventaire-wa/{cid}/corrections/{pid}", tags=[TAG])
    async def decider_correction(cid: str, pid: str, d: Decision, user: dict = Depends(get_current_user)):
        _admin(user)
        maj: Dict[str, Any] = {"statut": d.statut, "validee_le": _maintenant(), "validee_par": user.get("email")}
        if d.statut == "validee":
            if d.chrono is None or (d.inv_mag is None and d.inv_sv is None and not d.peremption):
                raise HTTPException(status_code=400, detail="Indiquez le N° de la ligne et au moins une valeur.")
            if d.peremption and not O.peremption_vers_hfsql(d.peremption):
                raise HTTPException(status_code=400, detail="Péremption illisible : écrivez MM/AAAA.")
            c = await _campagne(cid, avec_json=True)
            ligne = next((l for l in O.charger_json_inventaire(bytes(c["json"]))[O.CLE_TABLE] if l["Chrono"] == d.chrono), None)
            if not ligne:
                raise HTTPException(status_code=400, detail="N° de ligne absent de l'inventaire.")
            maj.update(chrono=d.chrono, libelle=ligne.get("Libellé"), inv_mag=d.inv_mag, inv_sv=d.inv_sv, peremption=d.peremption)
        r = await corrections.update_one({"_id": pid, "campagne": cid}, {"$set": maj})
        if not r.matched_count:
            raise HTTPException(status_code=404, detail="Correction introuvable")
        return {"ok": True}

    @api.get("/admin/inventaire-wa/{cid}/fichier/{nature}", tags=[TAG])
    async def telecharger(cid: str, nature: str, user: dict = Depends(get_current_user)):
        _admin(user)
        c = await _campagne(cid, avec_json=True)
        r = await _assembler(c)
        base = re.sub(r"[^A-Za-z0-9_.-]", "_", c["fichier"].rsplit(".", 1)[0])
        if nature == "json":
            return Response(r["json"], media_type="application/json", headers={"Content-Disposition": f'attachment; filename="{base}.complete.json"'})
        if nature == "csv":
            return Response(O.rapport_csv(r["rapport"]), media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="{base}.rapport.csv"'})
        raise HTTPException(status_code=404, detail="Fichier inconnu")

    @api.get("/admin/inventaire-wa/{cid}/photos/{pid}", tags=[TAG])
    async def voir_photo(cid: str, pid: str, user: dict = Depends(get_current_user)):
        _admin(user)
        d = await photos.find_one({"id": pid, "campagne": cid})
        if not d:
            raise HTTPException(status_code=404, detail="Photo introuvable")
        return Response(bytes(d["contenu"]), media_type=d["mime"], headers={"Cache-Control": "no-store"})

    async def _vignettes(cid: str) -> Dict[str, str]:
        """Chaque vignette est fabriquée une seule fois puis gardée avec sa photo."""
        docs = await photos.find({"campagne": cid}, {"_id": 0, "id": 1, "vignette": 1}).to_list(PHOTOS_MAX)
        async def _fabriquer(pid: str) -> None:
            async with une_image:
                d = await photos.find_one({"id": pid}, {"_id": 0, "contenu": 1, "mime": 1, "vignette": 1})
                if d.get("vignette"):               # faite entre-temps par une autre demande
                    next(x for x in docs if x["id"] == pid)["vignette"] = d["vignette"]
                    return
                try:
                    v = await asyncio.to_thread(vignette_jpeg, bytes(d["contenu"]), d["mime"])
                except Exception:  # noqa: BLE001 — image illisible : pas de vignette, les autres s'affichent
                    logger.warning("[inventaire-wa] vignette impossible", exc_info=True)
                    return
                await photos.update_one({"id": pid}, {"$set": {"vignette": v}})
                next(x for x in docs if x["id"] == pid)["vignette"] = v

        for x in [d for d in docs if not d.get("vignette")]:
            await _fabriquer(x["id"])
        liberer_memoire()
        return {x["id"]: x["vignette"] for x in docs if x.get("vignette")}

    async def _images(contenu: bytes, mime: str) -> List[str]:
        images = await asyncio.to_thread(images_legeres, contenu, mime)
        return ["data:image/jpeg;base64," + base64.b64encode(i).decode() for i in images]

    INTERNE["assembler"], INTERNE["vignettes"], INTERNE["images"] = _assembler, _vignettes, _images

    @api.get("/admin/inventaire-wa/{cid}/vignettes", tags=[TAG])
    async def vignettes(cid: str, user: dict = Depends(get_current_user)):
        """Lot 726 — toutes les vignettes en un appel ; chacune est fabriquée une seule fois puis gardée avec sa photo."""
        _admin(user)
        return {"vignettes": await _vignettes(cid)}

    @api.get("/admin/inventaire-wa/{cid}/photos/{pid}/images", tags=[TAG])
    async def images_photo(cid: str, pid: str, user: dict = Depends(get_current_user)):
        """Lot 725 — les pages en images, affichables dans l'écran (un téléphone n'affiche pas un PDF dans la page)."""
        _admin(user)
        d = await photos.find_one({"id": pid, "campagne": cid})
        if not d:
            raise HTTPException(status_code=404, detail="Photo introuvable")
        return {"pages": await _images(bytes(d["contenu"]), d["mime"])}

    @api.post("/admin/inventaire-wa/{cid}/photos/{pid}/{action}", tags=[TAG])
    async def agir(cid: str, pid: str, action: str, user: dict = Depends(get_current_user)):
        _admin(user)
        d = await photos.find_one({"id": pid, "campagne": cid}, {"contenu": 0})
        if not d:
            raise HTTPException(status_code=404, detail="Photo introuvable")
        if action == "relire":
            await photos.update_one({"id": pid}, {"$set": {"etat": "recue", "erreur": ""}})
            _lancer(pid)
        elif action in ("ecarter", "reprendre"):        # rien n'est supprimé : une photo écartée ne compte plus
            await photos.update_one({"id": pid}, {"$set": {"ecartee": action == "ecarter"}})
        else:
            raise HTTPException(status_code=404, detail="Action inconnue")
        return {"ok": True}
