"""routes/pointage_correspondants.py — lot 602 : les pages de pointage envoyées à Liluvine par des correspondants AUTORISÉS.

Par client, l'administrateur choisit les numéros WhatsApp autorisés et obtient un lien sécurisé à partager. Deux façons d'envoyer les photos :
  - directement sur WhatsApp à Liluvine (les photos d'un même envoi sont regroupées) ;
  - par le lien : numéro, code reçu par WhatsApp, puis dépôt des photos.
Dans les deux cas SAWALI lit les pages, cherche les reçus chez le client (lecture seule) et RENVOIE au numéro d'origine un PDF du tableau complété.
Collections : `pointage_acces_recus` (clients et numéros), `pointage_recus_codes`, `pointage_recus_sessions` ; les envois sont des `pointage_consultations`.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import logging
import os
import re
import secrets
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Awaitable, Callable, Dict, List, Optional

from fastapi import Depends, File, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

import pointage_consultations as P
import remise_donnees as R
from routes.liluvine_partage import est_admin
from routes.pointage_consultations import INTERNE_POINTAGES, preparer_photo

logger = logging.getLogger("uvicorn.error")

ATTENTE_AUTRES_PHOTOS_S = 45          # WhatsApp envoie les photos une à une : on attend la suite avant de traiter
PHOTOS_PAR_JOUR = 40                  # par client (chaque photo coûte une lecture par l'IA)
DUREE_CODE_MIN, DELAI_RENVOI_S, MAX_ESSAIS, DUREE_SESSION_MIN = 5, 60, 5, 120

INTERNE_WA: Dict[str, Any] = {}       # `photo_recue` : appelée par le webhook WhatsApp (server_parts/p12)


class CorpsAcces(BaseModel):
    client: str = Field(min_length=1, max_length=20)
    numeros: List[str] = Field(min_length=1, max_length=30)
    duree_jours: int = Field(default=30, ge=1, le=90)
    libelle: str = Field(default="", max_length=120)


class CorpsNumero(BaseModel):
    telephone: str = Field(min_length=6, max_length=30)


class CorpsVerification(CorpsNumero):
    code: str = Field(min_length=4, max_length=10)


def _maintenant() -> datetime:
    return datetime.now(timezone.utc)


def _sha(texte: str) -> str:
    return hashlib.sha256(texte.encode("utf-8")).hexdigest()


def _normaliser(numero: str) -> Optional[str]:
    import centre_formation as cf
    return cf.normaliser_whatsapp(numero, "226")


async def photo_recue(*, numero: str, chemin: str, mime: str, legende: str = "") -> bool:
    """Point d'entrée du webhook : True si ce numéro est autorisé (la photo est alors prise en charge ici)."""
    traiter = INTERNE_WA.get("photo_recue")
    if not traiter:
        return False
    try:
        return bool(await traiter(numero=numero, chemin=chemin, mime=mime, legende=legende))
    except Exception as exc:  # noqa: BLE001 — la réception WhatsApp ne doit jamais casser
        logger.warning("[pointage-recus] photo non prise en charge : %s", type(exc).__name__)
        return False


def setup_pointage_correspondants_routes(*, db, api, get_current_user, wa_send_text, wa_send_media,
                                         envoyer_code: Optional[Callable[..., Awaitable[bool]]] = None,
                                         attente_s: float = ATTENTE_AUTRES_PHOTOS_S) -> None:
    acces_col, envois = db.pointage_acces_recus, db.pointage_consultations
    codes, sessions = db.pointage_recus_codes, db.pointage_recus_sessions
    lots: Dict[str, Dict[str, Any]] = {}          # numéro → photos WhatsApp en attente de la suite
    demandes: Dict[str, List[float]] = {}         # limites anti-abus (mémoire du serveur)

    if envoyer_code is None:
        from routes.ressaisie_recus import _envoyer_code_whatsapp

        async def envoyer_code(numero: str, code: str) -> bool:  # noqa: F811
            return await _envoyer_code_whatsapp(db, numero, code, objet="Pointages des consultations")

    def _secret() -> str:
        s = os.environ.get("JWT_SECRET") or ""
        if not s:
            raise HTTPException(status_code=503, detail="Secret des sessions absent sur le serveur")
        return s + ":pointages-consultations"     # signature propre : un lien de la « Remise des données » ne vaut pas ici

    def _lien(a: dict) -> str:
        return f"/pointage-recus/{R.fabriquer_jeton(_secret(), a['id'], datetime.fromisoformat(a['expire_le']))}"

    def _actif(a: dict) -> bool:
        return not a.get("revoque") and datetime.fromisoformat(a["expire_le"]) > _maintenant()

    def _public(a: dict) -> dict:
        return {**{k: a.get(k) for k in ("id", "client", "numeros", "libelle", "expire_le", "cree_le", "revoque")}, "actif": _actif(a), "lien": _lien(a)}

    async def _acces_du_numero(numero: str) -> List[dict]:
        return [a async for a in acces_col.find({"revoque": {"$ne": True}}, {"_id": 0}) if _actif(a) and R.numero_autorise(numero, a["numeros"])]

    async def _photos_du_jour(client: str) -> int:
        depuis = (_maintenant() - timedelta(days=1)).isoformat()
        docs = [d async for d in envois.find({"client": client, "origine": {"$in": ["whatsapp", "lien"]}, "cree_le": {"$gte": depuis}}, {"_id": 0, "nb_photos": 1})]
        return sum(d.get("nb_photos", 0) for d in docs)

    async def _texte(numero: str, texte: str) -> None:
        try:
            await wa_send_text(f"+{numero}", texte)
        except Exception as exc:  # noqa: BLE001
            logger.warning("[pointage-recus] message non envoyé : %s", type(exc).__name__)

    # ------------------------------------------------------------------------------------------------ traitement et retour du PDF
    def _jeton_pdf(ident: str) -> str:
        return R.fabriquer_jeton(_secret() + ":pdf", ident, _maintenant() + timedelta(hours=24))

    async def _envoyer_pdf(doc: dict) -> bool:
        """WhatsApp vient chercher le PDF à une adresse signée, valable 24 heures (rien n'est stocké : il est refabriqué)."""
        base = (os.environ.get("SAWALI_API_PUBLIQUE") or "https://api.sawalismartsystems.com").rstrip("/")
        trouves = sum(1 for l in doc.get("lignes") or [] if l.get("reference"))
        try:
            res = await wa_send_media(f"+{doc['numero']}", "document", public_url=f"{base}/api/public/pointage-recus-pdf/{_jeton_pdf(doc['id'])}",
                                      filename=f"pointage-{doc['client']}-{doc['id'][:6]}.pdf",
                                      caption=f"Pointage {doc['client']} : {trouves} reçu(s) retrouvé(s) sur {len(doc['lignes'])} ligne(s). Les motifs sont dans la colonne « Observation ».")
            ok = bool((res or {}).get("ok"))
        except Exception:  # noqa: BLE001
            ok = False
        await envois.update_one({"id": doc["id"]}, {"$set": {"pdf_envoye": ok, "pdf_envoye_le": _maintenant().isoformat()}})
        return ok

    async def _nouvel_envoi(acces: dict, numero: str, origine: str, nb: int) -> str:
        maintenant = _maintenant().isoformat()
        ident = uuid.uuid4().hex[:16]
        await envois.insert_one({"id": ident, "cree_le": maintenant, "travail_le": maintenant, "cree_par": f"+{numero}", "numero": numero, "origine": origine,
                                 "acces": acces["id"], "nb_photos": nb, "etat": "lecture", "client": acces["client"], "pages": [], "lignes": [], "erreur": ""})
        return ident

    async def _traiter(ident: str, photos: List[str]) -> None:
        """Lecture → recherche des reçus → PDF renvoyé au numéro d'origine."""
        await INTERNE_POINTAGES["lecture"](ident, photos)
        doc = await envois.find_one({"id": ident}, {"_id": 0})
        if not doc.get("lignes"):
            await _texte(doc["numero"], "Je n'ai reconnu aucune ligne de pointage sur vos photos. Reprenez-les bien à plat, nettes et entières, puis renvoyez-les.")
            return
        await envois.update_one({"id": ident}, {"$set": {"etat": "recherche", "travail_le": _maintenant().isoformat()}})
        await INTERNE_POINTAGES["recherche"](ident, doc["client"], f"Pointages +{doc['numero']}"[:120])
        doc = await envois.find_one({"id": ident}, {"_id": 0})
        if doc.get("erreur", "").startswith("Recherche interrompue"):
            await _texte(doc["numero"], f"{len(doc['lignes'])} ligne(s) lue(s), mais la recherche dans la base {doc['client']} n'a pas abouti. "
                                        "Vérifiez que le poste de la clinique est allumé, puis renvoyez les photos un peu plus tard.")
            return
        if not await _envoyer_pdf(doc):
            await _texte(doc["numero"], "Votre tableau est prêt mais le PDF n'a pas pu être envoyé. Ouvrez votre lien d'accès pour le télécharger.")

    # ------------------------------------------------------------------------------------------------ photos reçues sur WhatsApp
    async def _vider(numero: str, delai: float) -> None:
        await asyncio.sleep(delai)
        lot = lots.pop(numero, None)
        if not lot:
            return
        ident = await _nouvel_envoi(lot["acces"], numero, "whatsapp", len(lot["photos"]))
        await _traiter(ident, lot["photos"])

    async def _photo_recue(*, numero: str, chemin: str, mime: str, legende: str = "") -> bool:
        numero = re.sub(r"\D", "", numero or "")
        permis = await _acces_du_numero(numero)
        if not permis:
            return False                                              # numéro non autorisé : traitement habituel de Liluvine
        if not (mime or "").startswith("image/"):
            return False
        if len({a["client"] for a in permis}) > 1:                    # autorisé chez plusieurs clients : la légende dit lequel
            mots = set(re.findall(r"[A-Z0-9_-]+", (legende or "").upper()))
            permis = [a for a in permis if a["client"] in mots] or ([lots[numero]["acces"]] if numero in lots else [])
            if not permis:
                await _texte(numero, "Vous êtes autorisé pour plusieurs clients : renvoyez la photo en écrivant le code du client en légende.")
                return True
        acces = permis[0]
        try:
            with open(chemin, "rb") as f:
                octets = f.read()
            photo = await asyncio.to_thread(preparer_photo, octets)
        except (OSError, ValueError):
            await _texte(numero, "Cette photo n'a pas pu être lue. Renvoyez-la, s'il vous plaît.")
            return True
        lot = lots.get(numero)
        if await _photos_du_jour(acces["client"]) + len(lot["photos"] if lot else []) >= PHOTOS_PAR_JOUR:
            await _texte(numero, f"Limite de {PHOTOS_PAR_JOUR} photos par jour atteinte : réessayez demain.")
            return True
        premiere = lot is None
        if premiere:
            lot = lots[numero] = {"acces": acces, "photos": [], "tache": None}
        elif lot["tache"]:
            lot["tache"].cancel()
        lot["photos"].append(photo)
        delai = 0 if len(lot["photos"]) >= P.MAX_PHOTOS else attente_s
        lot["tache"] = asyncio.create_task(_vider(numero, delai))
        if premiere:
            await _texte(numero, "Photo reçue. Envoyez les autres pages maintenant : je cherche les reçus et je vous renvoie le tableau en PDF dans quelques minutes.")
        return True

    INTERNE_WA["photo_recue"] = _photo_recue

    # ------------------------------------------------------------------------------------------------ administrateur
    async def _admin(user: dict = Depends(get_current_user)) -> dict:
        if not est_admin(user):
            raise HTTPException(status_code=403, detail="Réservé à l'administrateur")
        return user

    def _champs(d: CorpsAcces) -> dict:
        from routes.loois_sql_distant import code_client
        client = code_client(d.client)
        if not client:
            raise HTTPException(status_code=422, detail="Client invalide (lettres, chiffres, « _ » ou « - », 20 au plus).")
        saisis = [n for n in d.numeros if str(n).strip()]
        propres = [_normaliser(n) for n in saisis]
        if not saisis or not all(propres):
            raise HTTPException(status_code=422, detail="Au moins un numéro WhatsApp, tous valides.")
        return {"client": client, "numeros": list(dict.fromkeys(propres)), "libelle": d.libelle.strip(),
                "expire_le": (_maintenant() + timedelta(days=d.duree_jours)).replace(microsecond=0).isoformat()}

    async def _fiche(aid: str) -> dict:
        a = await acces_col.find_one({"id": aid}, {"_id": 0})
        if not a:
            raise HTTPException(status_code=404, detail="Accès introuvable")
        return a

    @api.get("/admin/correspondants-pointages", tags=["Pointages des consultations"])
    async def lister_acces(_: dict = Depends(_admin)):
        return {"acces": [_public(a) async for a in acces_col.find({}, {"_id": 0}).sort("cree_le", -1).limit(200)]}

    @api.post("/admin/correspondants-pointages", tags=["Pointages des consultations"], status_code=201)
    async def creer_acces(d: CorpsAcces, _: dict = Depends(_admin)):
        a = {"id": uuid.uuid4().hex[:16], "cree_le": _maintenant().isoformat(), "revoque": False, **_champs(d)}
        await acces_col.insert_one(dict(a))
        return _public(a)

    @api.put("/admin/correspondants-pointages/{aid}", tags=["Pointages des consultations"])
    async def modifier_acces(aid: str, d: CorpsAcces, _: dict = Depends(_admin)):
        """Modifie numéros et durée ; la nouvelle échéance donne un NOUVEAU lien (l'ancien cesse de fonctionner)."""
        await _fiche(aid)
        await acces_col.update_one({"id": aid}, {"$set": {**_champs(d), "revoque": False}})
        return _public(await _fiche(aid))

    @api.post("/admin/correspondants-pointages/{aid}/revoquer", tags=["Pointages des consultations"])
    async def revoquer(aid: str, _: dict = Depends(_admin)):
        await _fiche(aid)
        await acces_col.update_one({"id": aid}, {"$set": {"revoque": True}})
        await sessions.delete_many({"acces": aid})
        return _public(await _fiche(aid))

    # ------------------------------------------------------------------------------------------------ lien public
    async def _acces_du_lien(jeton: str) -> dict:
        aid, etat = R.lire_jeton(_secret(), jeton, _maintenant())
        a = await acces_col.find_one({"id": aid}, {"_id": 0}) if aid and etat != "invalide" else None
        if not a:
            raise HTTPException(status_code=404, detail="Lien invalide")
        # Une modification change l'échéance : le jeton doit porter l'échéance actuelle.
        if not _actif(a) or jeton != _lien(a).rsplit("/", 1)[-1]:
            raise HTTPException(status_code=410, detail="Ce lien n'est plus actif. Demandez le nouveau lien à l'expéditeur.")
        return a

    def _trop(cle: str, maxi: int, duree_s: int) -> bool:
        t = time.monotonic()
        liste = [x for x in demandes.get(cle, []) if t - x < duree_s]
        demandes[cle] = liste if len(liste) >= maxi else liste + [t]
        if len(demandes) > 5000:
            demandes.clear()
        return len(liste) >= maxi

    def _ip(request: Request) -> str:
        import ip_client
        return ip_client.ip_reelle(request) or "?"

    @api.get("/public/pointage-recus/{jeton}", tags=["Pointages (public)"])
    async def infos(jeton: str):
        a = await _acces_du_lien(jeton)
        return {"client": a["client"], "libelle": a.get("libelle", ""), "expire_le": a["expire_le"], "photos_max": P.MAX_PHOTOS}

    @api.post("/public/pointage-recus/{jeton}/code", tags=["Pointages (public)"])
    async def demander_code(jeton: str, d: CorpsNumero, request: Request):
        """Réponse IDENTIQUE que le numéro soit autorisé ou non."""
        a = await _acces_du_lien(jeton)
        numero = _normaliser(d.telephone)
        if not numero:
            raise HTTPException(status_code=422, detail="Numéro WhatsApp invalide (8 chiffres suffisent au Burkina Faso)")
        if _trop(f"delai:{numero}", 1, DELAI_RENVOI_S):
            raise HTTPException(status_code=429, detail=f"Patientez {DELAI_RENVOI_S} secondes avant de redemander un code")
        if _trop(f"ip:{_ip(request)}", 15, 900) or _trop(f"tel:{numero}", 10, 3600):
            raise HTTPException(status_code=429, detail="Trop de demandes : réessayez plus tard")
        if R.numero_autorise(numero, a["numeros"]):
            code = f"{secrets.randbelow(1_000_000):06d}"
            await codes.delete_many({"acces": a["id"], "numero": numero})
            await codes.insert_one({"acces": a["id"], "numero": numero, "empreinte": _sha(f"{_secret()}:{a['id']}:{numero}:{code}"), "essais": 0,
                                    "expire_le": (_maintenant() + timedelta(minutes=DUREE_CODE_MIN)).isoformat()})
            INTERNE_POINTAGES["lancer"](envoyer_code(numero, code))
        return {"envoye": True, "duree_min": DUREE_CODE_MIN}

    @api.post("/public/pointage-recus/{jeton}/verification", tags=["Pointages (public)"])
    async def verifier(jeton: str, d: CorpsVerification, request: Request):
        a = await _acces_du_lien(jeton)
        numero = _normaliser(d.telephone) or ""
        if _trop(f"essai:{_ip(request)}", 30, 900):
            raise HTTPException(status_code=429, detail="Trop d'essais : réessayez dans 15 minutes")
        c = await codes.find_one({"acces": a["id"], "numero": numero})
        bon = bool(c) and datetime.fromisoformat(c["expire_le"]) > _maintenant() and c["essais"] < MAX_ESSAIS and R.numero_autorise(numero, a["numeros"])
        if not bon or not secrets.compare_digest(c["empreinte"], _sha(f"{_secret()}:{a['id']}:{numero}:{d.code.strip()}")):
            if c:
                await codes.update_one({"_id": c["_id"]}, {"$inc": {"essais": 1}})
            raise HTTPException(status_code=401, detail="Code incorrect ou expiré")
        await codes.delete_many({"acces": a["id"], "numero": numero})
        jeton_session = secrets.token_urlsafe(32)
        await sessions.insert_one({"acces": a["id"], "numero": numero, "empreinte": _sha(jeton_session),
                                   "expire_le": (_maintenant() + timedelta(minutes=DUREE_SESSION_MIN)).isoformat()})
        return {"session": jeton_session}

    async def _session(jeton: str, request: Request):
        a = await _acces_du_lien(jeton)
        s = await sessions.find_one({"acces": a["id"], "empreinte": _sha((request.headers.get("x-pointage-session") or "").strip())})
        if not s or datetime.fromisoformat(s["expire_le"]) <= _maintenant() or not R.numero_autorise(s["numero"], a["numeros"]):
            raise HTTPException(status_code=401, detail="Session expirée : redemandez un code")
        return a, s["numero"]

    async def _mon_envoi(jeton: str, ident: str, request: Request) -> dict:
        a, numero = await _session(jeton, request)
        doc = await envois.find_one({"id": ident, "acces": a["id"], "numero": numero}, {"_id": 0})
        if not doc:
            raise HTTPException(status_code=404, detail="Envoi introuvable")
        return doc

    @api.get("/public/pointage-recus/{jeton}/envois", tags=["Pointages (public)"])
    async def mes_envois(jeton: str, request: Request):
        """Seulement les envois de CE numéro."""
        a, numero = await _session(jeton, request)
        docs = [d async for d in envois.find({"acces": a["id"], "numero": numero}, {"_id": 0}).sort("cree_le", -1).limit(20)]
        return {"envois": [{"id": d["id"], "cree_le": d["cree_le"], "etat": d["etat"], "erreur": d.get("erreur", ""), "lignes": len(d.get("lignes") or []),
                            "trouves": sum(1 for l in d.get("lignes") or [] if l.get("reference")), "pdf_envoye": d.get("pdf_envoye")} for d in docs]}

    @api.post("/public/pointage-recus/{jeton}/envois", tags=["Pointages (public)"], status_code=201)
    async def deposer(jeton: str, request: Request, photos: List[UploadFile] = File(...)):
        a, numero = await _session(jeton, request)
        if not 1 <= len(photos) <= P.MAX_PHOTOS:
            raise HTTPException(status_code=422, detail=f"Choisissez de 1 à {P.MAX_PHOTOS} photos.")
        if await _photos_du_jour(a["client"]) + len(photos) > PHOTOS_PAR_JOUR:
            raise HTTPException(status_code=429, detail=f"Limite de {PHOTOS_PAR_JOUR} photos par jour atteinte.")
        pretes = []
        for f in photos:
            octets = await f.read()
            if len(octets) > P.MAX_OCTETS_PHOTO:
                raise HTTPException(status_code=413, detail="Une photo dépasse 12 Mo.")
            try:
                pretes.append(await asyncio.to_thread(preparer_photo, octets))
            except ValueError as e:
                raise HTTPException(status_code=422, detail=f"Photo refusée : {e}.") from e
        ident = await _nouvel_envoi(a, numero, "lien", len(pretes))
        INTERNE_POINTAGES["lancer"](_traiter(ident, pretes))
        return {"id": ident}

    def _pdf(doc: dict) -> Response:
        octets = P.construire_pdf(doc, _maintenant().strftime("%d/%m/%Y %H:%M"))
        return Response(content=octets, media_type="application/pdf", headers={
            "Content-Disposition": f'inline; filename="pointage-{doc["id"][:6]}.pdf"', "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})

    @api.get("/public/pointage-recus/{jeton}/envois/{ident}/pdf", tags=["Pointages (public)"])
    async def pdf_session(jeton: str, ident: str, request: Request):
        return _pdf(await _mon_envoi(jeton, ident, request))

    @api.post("/public/pointage-recus/{jeton}/envois/{ident}/renvoyer", tags=["Pointages (public)"])
    async def renvoyer(jeton: str, ident: str, request: Request):
        doc = await _mon_envoi(jeton, ident, request)
        if doc["etat"] != "pret" or not doc.get("lignes"):
            raise HTTPException(status_code=409, detail="Le tableau n'est pas encore prêt.")
        if _trop(f"renvoi:{ident}", 3, 600):
            raise HTTPException(status_code=429, detail="Déjà renvoyé : patientez quelques minutes.")
        return {"envoye": await _envoyer_pdf(doc)}

    @api.get("/public/pointage-recus-pdf/{jeton_pdf}", tags=["Pointages (public)"])
    async def pdf_signe(jeton_pdf: str):
        """Adresse signée (24 h) que WhatsApp vient lire pour remettre le document."""
        ident, etat = R.lire_jeton(_secret() + ":pdf", jeton_pdf, _maintenant())
        doc = await envois.find_one({"id": ident}, {"_id": 0}) if etat == "ok" else None
        if not doc:
            raise HTTPException(status_code=404, detail="Document indisponible")
        return _pdf(doc)

    @api.get("/admin/pointage-consultations/{ident}/pdf", tags=["Pointages des consultations"])
    async def pdf_admin(ident: str, _: dict = Depends(_admin)):
        doc = await envois.find_one({"id": ident}, {"_id": 0})
        if not doc:
            raise HTTPException(status_code=404, detail="Lecture introuvable")
        return _pdf(doc)
