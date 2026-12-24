"""routes/pointage_correspondants.py — lot 602 : les pages de pointage envoyées à Liluvine par des correspondants AUTORISÉS.

Par client, l'administrateur choisit les numéros WhatsApp autorisés et obtient un lien sécurisé à partager. Deux façons d'envoyer les photos :
  - directement sur WhatsApp à Liluvine (les photos d'un même envoi sont regroupées) ;
  - par le lien : numéro, code reçu par WhatsApp, puis dépôt des photos.
Dans les deux cas SAWALI lit les pages, cherche les reçus chez le client (lecture seule) et RENVOIE au numéro d'origine un PDF du tableau complété.
Collections : `pointage_acces_recus` (clients et numéros), `pointage_recus_codes`, `pointage_recus_sessions` ; les envois sont des `pointage_consultations`.
Lot 603 : envoi du lien par Liluvine (`pointage_recus_messages`, suivi de remise et renvoi), journal des accès (`pointage_recus_journal`) et blocages d'adresses IP ou de numéros (`pointage_recus_blocages`).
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

from fastapi import Form, Depends, File, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

import pointage_consultations as P
import remise_donnees as R
from routes.liluvine_partage import est_admin
from routes.pointage_consultations import INTERNE_POINTAGES, preparer_photo

logger = logging.getLogger("uvicorn.error")

ATTENTE_AUTRES_PHOTOS_S = 45          # WhatsApp envoie les photos une à une : on attend la suite avant de traiter
PHOTOS_PAR_JOUR = 40                  # par client (chaque photo coûte une lecture par l'IA)
DUREE_CODE_MIN, DELAI_RENVOI_S, MAX_ESSAIS, DUREE_SESSION_MIN = 5, 60, 5, 120
MESSAGE_DEFAUT = ("Bonjour, voici votre lien pour envoyer les pages de pointage des consultations de %e et recevoir le tableau des reçus :\n%l\n"
                  "Ouvrez-le, saisissez ce numéro WhatsApp puis le code reçu.")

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


class CorpsMessage(BaseModel):
    numeros: List[str] = Field(min_length=1, max_length=30)
    texte: str = Field(default="", max_length=900)


class CorpsBlocage(BaseModel):
    nature: str = Field(pattern="^(ip|numero)$")
    valeur: str = Field(min_length=3, max_length=64)
    motif: str = Field(default="", max_length=200)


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
                                         envoyer_code: Optional[Callable[..., Awaitable[bool]]] = None, wa_send_template=None,
                                         attente_s: float = ATTENTE_AUTRES_PHOTOS_S) -> None:
    acces_col, envois = db.pointage_acces_recus, db.pointage_consultations
    codes, sessions = db.pointage_recus_codes, db.pointage_recus_sessions
    messages, journal, blocages = db.pointage_recus_messages, db.pointage_recus_journal, db.pointage_recus_blocages
    lots: Dict[str, Dict[str, Any]] = {}          # numéro → photos WhatsApp en attente de la suite
    demandes: Dict[str, List[float]] = {}         # limites anti-abus (mémoire du serveur)

    if envoyer_code is None:
        from routes.ressaisie_recus import _envoyer_code_whatsapp

        async def envoyer_code(numero: str, code: str) -> bool:  # noqa: F811
            return await _envoyer_code_whatsapp(db, numero, code, objet="Pointages des consultations")

    async def _noter(evenement: str, ok: bool = True, **champs: Any) -> None:
        """Une ligne du journal des accès ; ne lève jamais (le journal ne casse pas une action)."""
        try:
            await journal.insert_one({"id": uuid.uuid4().hex, "evenement": evenement, "ok": ok, "le": _maintenant().isoformat(), **champs})
        except Exception:  # noqa: BLE001
            logger.warning("[pointage-recus] journal non écrit", exc_info=True)

    async def _liste_blocages() -> List[dict]:
        return await blocages.find({}, {"_id": 0}).sort("cree_le", -1).to_list(2000)

    async def _refuser_si_bloque(ip: str, numero: str, client: str) -> None:
        if R.bloque(ip, numero, await _liste_blocages()):
            await _noter("refus_bloque", ok=False, client=client, numero=numero, ip=ip)
            raise HTTPException(status_code=403, detail="Accès refusé.")

    def _secret() -> str:
        s = os.environ.get("JWT_SECRET") or ""
        if not s:
            raise HTTPException(status_code=503, detail="Secret des sessions absent sur le serveur")
        return s + ":pointages-consultations"     # signature propre : un lien de la « Remise des données » ne vaut pas ici

    # ---- Lot 605 : le code envoyé est montré à l'administrateur tant qu'il est valable (pour guider l'utilisateur) --------
    def _coffre():
        """Chiffrement du code en base : clé dérivée du secret des sessions (jamais le code en clair dans la base)."""
        from cryptography.fernet import Fernet
        return Fernet(base64.urlsafe_b64encode(hashlib.sha256(f"{_secret()}:codes-visibles".encode()).digest()))

    async def _montrer_codes(lignes: List[dict]) -> None:
        """Ajoute `code` aux lignes « code envoyé » jusqu'à son expiration (même utilisé ou remplacé : `code_etat` le dit)."""
        refs = [l["code_id"] for l in lignes if l.get("code_id")]
        connus = {c["id"]: c async for c in codes.find({"id": {"$in": refs}}, {"_id": 0})} if refs else {}
        for l in lignes:
            ref = l.pop("code_id", None)
            if not ref:
                continue
            c = connus.get(ref)
            if not c or datetime.fromisoformat(c["expire_le"]) <= _maintenant():
                l["code_etat"] = "expiré"
                continue
            try:
                l["code"] = _coffre().decrypt(c["chiffre"].encode()).decode()
                l["code_expire_le"] = c["expire_le"]
                l["code_etat"] = c.get("etat") or ("bloqué après 5 essais" if c["essais"] >= MAX_ESSAIS else "")
            except Exception:  # noqa: BLE001 — code illisible (secret changé) : rien n'est montré
                l["code_etat"] = "illisible"

    async def _suivre_pdf(lignes: List[dict]) -> None:
        """Lot 606 — pour les lignes liées à un envoi : le PDF a-t-il été téléchargé, envoyé sur WhatsApp ? (une seule lecture)."""
        ids = list({l["envoi"] for l in lignes if l.get("envoi")})
        if not ids:
            return
        champs = {"_id": 0, "id": 1, "etat": 1, "lignes.page": 1, "pdf_envoye": 1, "pdf_telecharge_le": 1}
        connus = {d["id"]: d async for d in envois.find({"id": {"$in": ids}}, champs)}
        for l in lignes:
            d = connus.get(l.get("envoi"))
            if d:
                l["pdf"] = {"pret": d.get("etat") == "pret" and bool(d.get("lignes")), "telecharge_le": d.get("pdf_telecharge_le"), "whatsapp": d.get("pdf_envoye")}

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

    def _nom_pdf(doc: dict) -> str:
        """pointage-CLIENT-xxxxxx-AAAAMMJJ-HHMM.pdf : date et heure du traitement (heure du Burkina Faso)."""
        quand = doc.get("cherche_le") or doc.get("cree_le") or _maintenant().isoformat()
        client = re.sub(r"[^A-Za-z0-9_-]", "", doc.get("client") or "") or "client"
        return f"pointage-{client}-{doc['id'][:6]}-{datetime.fromisoformat(quand).strftime('%Y%m%d-%H%M')}.pdf"

    async def _envoyer_pdf(doc: dict) -> bool:
        """WhatsApp vient chercher le PDF à une adresse signée, valable 24 heures (rien n'est stocké : il est refabriqué)."""
        base = (os.environ.get("SAWALI_API_PUBLIQUE") or "https://api.sawalismartsystems.com").rstrip("/")
        trouves = sum(1 for l in doc.get("lignes") or [] if l.get("reference"))
        try:
            res = await wa_send_media(f"+{doc['numero']}", "document", public_url=f"{base}/api/public/pointage-recus-pdf/{_jeton_pdf(doc['id'])}",
                                      filename=_nom_pdf(doc),
                                      caption=f"Pointage {doc['client']} : {trouves} reçu(s) retrouvé(s) sur {len(doc['lignes'])} ligne(s). Les motifs sont en rouge sous le nom du patient.")
            ok = bool((res or {}).get("ok"))
        except Exception:  # noqa: BLE001
            ok = False
        await envois.update_one({"id": doc["id"]}, {"$set": {"pdf_envoye": ok, "pdf_envoye_le": _maintenant().isoformat()}})
        await _noter("pdf_envoye" if ok else "pdf_echec", ok=ok, client=doc["client"], numero=doc["numero"], envoi=doc["id"])
        return ok

    async def _nouvel_envoi(acces: dict, numero: str, origine: str, nb: int, depart: str = "") -> str:
        maintenant = _maintenant().isoformat()
        ident = uuid.uuid4().hex[:16]
        await envois.insert_one({"id": ident, "cree_le": maintenant, "travail_le": maintenant, "cree_par": f"+{numero}", "numero": numero, "origine": origine,
                                 "acces": acces["id"], "nb_photos": nb, "etat": "lecture", "client": acces["client"], "pages": [], "lignes": [], "erreur": "",
                                 "depart": P.numero_depart(depart), "avancement": 0, "etape": "Photos reçues"})
        await INTERNE_POINTAGES["tracer"](ident, origine=origine, numero=numero, client=acces["client"], photos=nb, etat="en_cours")
        return ident

    async def _prevenir(doc: dict, texte: str) -> None:
        """Fin du traitement, réussi ou non : toujours un message WhatsApp (la personne a pu quitter la page)."""
        await INTERNE_POINTAGES["notifier"](doc["numero"], texte)

    async def _traiter(ident: str, photos: List[str]) -> None:
        """Lecture → recherche des reçus → PDF renvoyé au numéro d'origine ; toute panne est notée et signalée."""
        try:
            await _derouler(ident, photos)
        except Exception as exc:  # noqa: BLE001
            logger.warning("[pointage-recus] traitement interrompu : %s", type(exc).__name__, exc_info=True)
            motif = f"Traitement interrompu ({type(exc).__name__})"
            await envois.update_one({"id": ident}, {"$set": {"etat": "echec", "erreur": motif, "avancement": 100, "etape": "Interrompu"}})
            await INTERNE_POINTAGES["tracer"](ident, etat="erreur", motif=motif)
            doc = await envois.find_one({"id": ident}, {"_id": 0})
            await _prevenir(doc, "Le traitement de vos photos a échoué. Renvoyez-les un peu plus tard.")

    async def _derouler(ident: str, photos: List[str]) -> None:
        await INTERNE_POINTAGES["lecture"](ident, photos)
        doc = await envois.find_one({"id": ident}, {"_id": 0})
        if not doc.get("lignes"):
            await _prevenir(doc, "Je n'ai reconnu aucune ligne de pointage sur vos photos. Reprenez-les bien à plat, nettes et entières, puis renvoyez-les.")
            return
        await envois.update_one({"id": ident}, {"$set": {"etat": "recherche", "travail_le": _maintenant().isoformat()}})
        await INTERNE_POINTAGES["recherche"](ident, doc["client"], f"Pointages +{doc['numero']}"[:120])
        doc = await envois.find_one({"id": ident}, {"_id": 0})
        if doc.get("erreur", "").startswith("Recherche interrompue"):
            await _prevenir(doc, f"{len(doc['lignes'])} ligne(s) lue(s), mais la recherche dans la base {doc['client']} n'a pas abouti. "
                                 "Vérifiez que le poste de la clinique est allumé, puis renvoyez les photos un peu plus tard.")
            return
        trouves = sum(1 for l in doc.get("lignes") or [] if l.get("reference"))
        bilan = f"Pointage {doc['client']} terminé : {trouves} reçu(s) retrouvé(s) sur {len(doc['lignes'])} ligne(s)."
        from routes.liluvine_send_webhook import fenetre_ouverte
        # Hors de la fenêtre de 24 h, WhatsApp refuse un document libre : on prévient d'abord par le modèle.
        if not await fenetre_ouverte(db, doc["numero"], _maintenant()):
            await _prevenir(doc, f"{bilan} Ouvrez votre lien d'accès pour télécharger le PDF.")
        if not await _envoyer_pdf(doc):
            await _prevenir(doc, f"{bilan} Le PDF n'a pas pu être envoyé : ouvrez votre lien d'accès pour le télécharger.")

    # ---- Lot 613 : refaire le PDF d'un envoi déjà reçu (les lignes transcrites suffisent, la photo n'est plus nécessaire) ----
    async def _refaire(ident: str, auteur: str) -> None:
        """Relit les reçus chez le client, puis renvoie le PDF à l'expéditeur. Relecture en échec : rien n'est envoyé."""
        doc = await envois.find_one({"id": ident}, {"_id": 0})
        await INTERNE_POINTAGES["recherche"](ident, doc["client"], f"Pointages {auteur}"[:120])
        doc = await envois.find_one({"id": ident}, {"_id": 0})
        numero = doc.get("numero") or ""
        if doc.get("erreur") or not numero:
            return
        # L'expéditeur doit être ENCORE autorisé pour ce client, et non bloqué
        if not any(a["client"] == doc["client"] for a in await _acces_du_numero(numero)) or R.bloque("", numero, await _liste_blocages()):
            await envois.update_one({"id": ident}, {"$set": {"erreur": "PDF refait mais non renvoyé : ce numéro n'est plus autorisé."}})
            return
        from routes.liluvine_send_webhook import fenetre_ouverte
        corrige = f"Le tableau de votre pointage {doc['client']} a été corrigé."
        # Comme au premier envoi : hors de la fenêtre de 24 h, WhatsApp peut refuser le document, on prévient donc par le modèle.
        if not await fenetre_ouverte(db, numero, _maintenant()):
            await _prevenir(doc, f"{corrige} Ouvrez votre lien d'accès pour télécharger le nouveau PDF.")
        if not await _envoyer_pdf(doc):
            await _prevenir(doc, f"{corrige} Le PDF n'a pas pu être envoyé : ouvrez votre lien d'accès pour le télécharger.")

    INTERNE_WA["refaire"] = _refaire

    # ------------------------------------------------------------------------------------------------ photos reçues sur WhatsApp
    async def _vider(numero: str, delai: float) -> None:
        await asyncio.sleep(delai)
        lot = lots.pop(numero, None)
        if not lot:
            return
        ident = await _nouvel_envoi(lot["acces"], numero, "whatsapp", len(lot["photos"]), lot.get("depart", ""))
        await _noter("photos_whatsapp", client=lot["acces"]["client"], numero=numero, detail=f"{len(lot['photos'])} photo(s)", envoi=ident)
        await _traiter(ident, lot["photos"])

    async def _photo_recue(*, numero: str, chemin: str, mime: str, legende: str = "") -> bool:
        numero = re.sub(r"\D", "", numero or "")
        permis = await _acces_du_numero(numero)
        if permis and R.bloque("", numero, await _liste_blocages()):
            await _noter("refus_bloque", ok=False, client=permis[0]["client"], numero=numero)
            return False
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
        lot["depart"] = P.numero_depart(legende) or lot.get("depart", "")          # « 455000 » écrit en légende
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
        await _noter("acces_cree", client=a["client"])
        return _public(a)

    @api.put("/admin/correspondants-pointages/{aid}", tags=["Pointages des consultations"])
    async def modifier_acces(aid: str, d: CorpsAcces, _: dict = Depends(_admin)):
        """Modifie numéros et durée ; la nouvelle échéance donne un NOUVEAU lien (l'ancien cesse de fonctionner)."""
        await _fiche(aid)
        await acces_col.update_one({"id": aid}, {"$set": {**_champs(d), "revoque": False}})
        a = await _fiche(aid)
        await _noter("acces_modifie", client=a["client"])
        return _public(a)

    @api.post("/admin/correspondants-pointages/{aid}/revoquer", tags=["Pointages des consultations"])
    async def revoquer(aid: str, _: dict = Depends(_admin)):
        await _fiche(aid)
        await acces_col.update_one({"id": aid}, {"$set": {"revoque": True}})
        await sessions.delete_many({"acces": aid})
        a = await _fiche(aid)
        await _noter("acces_revoque", client=a["client"])
        return _public(a)

    # ---- Lot 603 : le lien envoyé par Liluvine, avec suivi de remise ----------------------------------------------------
    async def _envoyer_messages(ids: List[str]) -> None:
        """EN ARRIÈRE-PLAN : texte libre si le destinataire a écrit depuis moins de 24 h, sinon le modèle de la Transmission universelle."""
        from routes.liluvine_send_webhook import date_heure_affichee, fenetre_ouverte, texte_variable
        reglages = await db.settings.find_one({"_id": "global"}) or {}
        modele = (reglages.get("liluvine_transmission_modele") or "").strip()
        langue = (reglages.get("liluvine_transmission_langue") or "fr").strip() or "fr"
        limite = asyncio.Semaphore(4)

        async def un(mid: str) -> None:
            async with limite:
                m = await messages.find_one({"id": mid}, {"_id": 0})
                canal = "texte"
                try:
                    if modele and wa_send_template and not await fenetre_ouverte(db, m["numero"], _maintenant()):
                        canal = "modele"
                        res = await wa_send_template(f"+{m['numero']}", modele, langue, [{"type": "body", "parameters": [
                            {"type": "text", "text": date_heure_affichee(_maintenant())}, {"type": "text", "text": "Pointages des consultations"},
                            {"type": "text", "text": texte_variable(m["texte_envoye"])}]}])
                    else:
                        res = await wa_send_text(f"+{m['numero']}", m["texte_envoye"])
                    res = res or {}
                except Exception as exc:  # noqa: BLE001 — jamais d'exception perdue dans une tâche de fond
                    res = {"ok": False, "error": type(exc).__name__}
                await messages.update_one({"id": mid}, {"$set": {
                    "statut": "accepte" if res.get("ok") else "refuse", "message_id": res.get("message_id"), "canal": canal,
                    "erreur": "" if res.get("ok") else str(res.get("error") or "Refusé par WhatsApp")[:300]}})

        await asyncio.gather(*(un(i) for i in ids), return_exceptions=True)

    @api.post("/admin/correspondants-pointages/{aid}/messages", tags=["Pointages des consultations"])
    async def envoyer_lien(aid: str, d: CorpsMessage, _: dict = Depends(_admin)):
        """Envoie (ou renvoie) le lien aux numéros choisis PARMI les numéros autorisés de l'accès (jamais à un autre)."""
        a = await _fiche(aid)
        if not _actif(a):
            raise HTTPException(status_code=409, detail="Cet accès est révoqué ou expiré : modifiez-le pour le renouveler.")
        choisis = list(dict.fromkeys(re.sub(r"\D", "", n) for n in d.numeros))
        if any(n not in a["numeros"] for n in choisis):
            raise HTTPException(status_code=422, detail="Un des numéros n'est pas autorisé sur cet accès")
        texte = d.texte.strip() or a.get("modele_message") or MESSAGE_DEFAUT
        if "%l" not in texte.lower():
            raise HTTPException(status_code=422, detail="Le message doit contenir %l (le lien)")
        site = (os.environ.get("FRONTEND_PUBLIC_URL") or "https://sawalismartsystems.com").rstrip("/")
        envoye = R.appliquer_modele(texte, f"{site}{_lien(a)}", a["client"])
        liste, ids = await _liste_blocages(), []
        for n in choisis:
            doc = {"id": uuid.uuid4().hex, "acces": aid, "client": a["client"], "numero": n, "texte": texte, "texte_envoye": envoye,
                   "cree_le": _maintenant().isoformat(), "statut": "en_cours", "message_id": None, "erreur": ""}
            if R.bloque("", n, liste):
                doc.update({"statut": "bloque", "erreur": "Numéro bloqué par l'administrateur"})
            else:
                ids.append(doc["id"])
            await messages.insert_one(doc)
            await _noter("lien_envoye", ok=doc["statut"] != "bloque", client=a["client"], numero=n)
        await acces_col.update_one({"id": aid}, {"$set": {"modele_message": texte}})
        INTERNE_POINTAGES["lancer"](_envoyer_messages(ids))
        return {"nb": len(choisis), "bloques": len(choisis) - len(ids)}

    @api.get("/admin/correspondants-pointages-messages", tags=["Pointages des consultations"])
    async def lister_messages(_: dict = Depends(_admin)):
        docs = await messages.find({}, {"_id": 0, "texte_envoye": 0}).sort("cree_le", -1).to_list(500)
        ids = [m["message_id"] for m in docs if m.get("message_id")]
        statuts: Dict[str, dict] = {}
        if ids:
            suivis, attente = await asyncio.gather(
                db.whatsapp_messages.find({"message_id": {"$in": ids}}, {"_id": 0, "message_id": 1, "wa_status": 1, "wa_error_message": 1}).to_list(1000),
                db.wa_pending_statuses.find({"message_id": {"$in": ids}}, {"_id": 0}).to_list(1000))
            statuts = {s["message_id"]: s for s in attente + suivis if s.get("wa_status")}
        sortie = []
        for m in docs:
            s = statuts.get(m.get("message_id") or "", {})
            etat = R.etat_message(m.get("statut"), s.get("wa_status"))
            sortie.append({"id": m["id"], "acces": m["acces"], "client": m["client"], "numero": m["numero"], "cree_le": m["cree_le"], "etat": etat,
                           "libelle_etat": R.LIBELLES_ETAT[etat], "erreur": (s.get("wa_error_message") if etat == "echec" else m.get("erreur")) or ""})
        return {"messages": sortie, "modele_defaut": MESSAGE_DEFAUT}

    # ---- Lot 603 : journal des accès et blocages -------------------------------------------------------------------------
    @api.delete("/admin/correspondants-pointages-journal", tags=["Pointages des consultations"])
    async def purger_journal(jours: int = 0, user: dict = Depends(_admin)):
        """Lot 606 — efface le journal : tout (0) ou les lignes de plus de N jours. La purge elle-même y reste inscrite."""
        if jours < 0:
            raise HTTPException(status_code=422, detail="Nombre de jours invalide")
        filtre = {"le": {"$lt": (_maintenant() - timedelta(days=jours)).isoformat()}} if jours else {}
        r = await journal.delete_many(filtre)
        qui = user.get("email") or "administrateur"
        await _noter("journal_purge", detail=f"{r.deleted_count} ligne(s) effacée(s) par {qui}" + (f" (plus de {jours} jours)" if jours else ""))
        return {"effacees": r.deleted_count}

    @api.get("/admin/correspondants-pointages-journal", tags=["Pointages des consultations"])
    async def lire_journal(_: dict = Depends(_admin)):
        lignes, liste = await asyncio.gather(journal.find({}, {"_id": 0}).sort("le", -1).to_list(1000), _liste_blocages())
        await _montrer_codes(lignes)
        await _suivre_pdf(lignes)
        return {"lignes": lignes, "blocages": liste}

    @api.post("/admin/correspondants-pointages-blocages", tags=["Pointages des consultations"])
    async def ajouter_blocage(d: CorpsBlocage, _: dict = Depends(_admin)):
        """Bloque une adresse IP ou un numéro : plus de code, plus d'envoi de photos, sessions fermées."""
        valeur = d.valeur.strip()
        if d.nature == "numero" and len(R.cle_numero(valeur)) < 6:
            raise HTTPException(status_code=422, detail="Numéro trop court")
        if not await blocages.find_one({"nature": d.nature, "valeur": valeur}):
            await blocages.insert_one({"id": uuid.uuid4().hex, "nature": d.nature, "valeur": valeur, "motif": d.motif.strip(), "cree_le": _maintenant().isoformat()})
            async for s in sessions.find({}):
                if (d.nature == "ip" and s.get("ip") == valeur) or (d.nature == "numero" and R.cle_numero(s["numero"]) == R.cle_numero(valeur)):
                    await sessions.delete_one({"_id": s["_id"]})
            await _noter("blocage_ajoute", detail=f"{d.nature} : {valeur}")
        return {"ok": True}

    @api.delete("/admin/correspondants-pointages-blocages/{bid}", tags=["Pointages des consultations"])
    async def retirer_blocage(bid: str, _: dict = Depends(_admin)):
        b = await blocages.find_one({"id": bid}, {"_id": 0})
        if not b:
            raise HTTPException(status_code=404, detail="Blocage introuvable")
        await blocages.delete_one({"id": bid})
        await _noter("blocage_retire", detail=f"{b['nature']} : {b['valeur']}")
        return {"ok": True}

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
    async def infos(jeton: str, request: Request):
        a = await _acces_du_lien(jeton)
        await _refuser_si_bloque(_ip(request), "", a["client"])
        await _noter("lien_ouvert", client=a["client"], ip=_ip(request))
        return {"client": a["client"], "libelle": a.get("libelle", ""), "expire_le": a["expire_le"], "photos_max": P.MAX_PHOTOS}

    @api.post("/public/pointage-recus/{jeton}/code", tags=["Pointages (public)"])
    async def demander_code(jeton: str, d: CorpsNumero, request: Request):
        """Réponse IDENTIQUE que le numéro soit autorisé ou non."""
        a = await _acces_du_lien(jeton)
        numero = _normaliser(d.telephone)
        if not numero:
            raise HTTPException(status_code=422, detail="Numéro WhatsApp invalide (8 chiffres suffisent au Burkina Faso)")
        commun = {"client": a["client"], "numero": numero, "ip": _ip(request)}
        await _refuser_si_bloque(commun["ip"], numero, a["client"])
        if _trop(f"delai:{numero}", 1, DELAI_RENVOI_S):
            raise HTTPException(status_code=429, detail=f"Patientez {DELAI_RENVOI_S} secondes avant de redemander un code")
        if _trop(f"ip:{_ip(request)}", 15, 900) or _trop(f"tel:{numero}", 10, 3600):
            raise HTTPException(status_code=429, detail="Trop de demandes : réessayez plus tard")
        if R.numero_autorise(numero, a["numeros"]):
            code = f"{secrets.randbelow(1_000_000):06d}"
            # Lot 605.1 : l'ancien code ne sert plus, mais reste consultable jusqu'à son expiration ; les codes expirés sont effacés.
            await codes.delete_many({"expire_le": {"$lte": _maintenant().isoformat()}})
            await codes.update_many({"acces": a["id"], "numero": numero, "etat": {"$exists": False}}, {"$set": {"etat": "remplacé"}})
            code_id = uuid.uuid4().hex
            await codes.insert_one({"id": code_id, "chiffre": _coffre().encrypt(code.encode()).decode(),
                                    "acces": a["id"], "numero": numero, "empreinte": _sha(f"{_secret()}:{a['id']}:{numero}:{code}"), "essais": 0,
                                    "expire_le": (_maintenant() + timedelta(minutes=DUREE_CODE_MIN)).isoformat()})

            async def envoi() -> None:
                try:
                    ok = bool(await envoyer_code(numero, code))
                except Exception:  # noqa: BLE001
                    ok = False
                await _noter("code_envoye" if ok else "code_echec_envoi", ok=ok, code_id=code_id, **commun)

            INTERNE_POINTAGES["lancer"](envoi())
        else:
            await _noter("code_refuse_numero_non_autorise", ok=False, **commun)
        return {"envoye": True, "duree_min": DUREE_CODE_MIN}

    @api.post("/public/pointage-recus/{jeton}/verification", tags=["Pointages (public)"])
    async def verifier(jeton: str, d: CorpsVerification, request: Request):
        a = await _acces_du_lien(jeton)
        numero = _normaliser(d.telephone) or ""
        if _trop(f"essai:{_ip(request)}", 30, 900):
            raise HTTPException(status_code=429, detail="Trop d'essais : réessayez dans 15 minutes")
        commun = {"client": a["client"], "numero": numero, "ip": _ip(request)}
        await _refuser_si_bloque(commun["ip"], numero, a["client"])
        c = await codes.find_one({"acces": a["id"], "numero": numero, "etat": {"$exists": False}})       # seul le dernier code non utilisé
        bon = bool(c) and datetime.fromisoformat(c["expire_le"]) > _maintenant() and c["essais"] < MAX_ESSAIS and R.numero_autorise(numero, a["numeros"])
        if not bon or not secrets.compare_digest(c["empreinte"], _sha(f"{_secret()}:{a['id']}:{numero}:{d.code.strip()}")):
            if c:
                await codes.update_one({"_id": c["_id"]}, {"$inc": {"essais": 1}})
            await _noter("code_refuse", ok=False, **commun)
            raise HTTPException(status_code=401, detail="Code incorrect ou expiré")
        await codes.update_one({"_id": c["_id"]}, {"$set": {"etat": "utilisé"}})                       # usage unique
        jeton_session = secrets.token_urlsafe(32)
        await _noter("connexion", **commun)
        await sessions.insert_one({"acces": a["id"], "numero": numero, "ip": commun["ip"], "empreinte": _sha(jeton_session),
                                   "expire_le": (_maintenant() + timedelta(minutes=DUREE_SESSION_MIN)).isoformat()})
        return {"session": jeton_session}

    async def _session(jeton: str, request: Request):
        a = await _acces_du_lien(jeton)
        s = await sessions.find_one({"acces": a["id"], "empreinte": _sha((request.headers.get("x-pointage-session") or "").strip())})
        if not s or datetime.fromisoformat(s["expire_le"]) <= _maintenant() or not R.numero_autorise(s["numero"], a["numeros"]):
            raise HTTPException(status_code=401, detail="Session expirée : redemandez un code")
        await _refuser_si_bloque(_ip(request), s["numero"], a["client"])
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
                            "trouves": sum(1 for l in d.get("lignes") or [] if l.get("reference")), "pdf_envoye": d.get("pdf_envoye"),
                            "avancement": d.get("avancement", 0), "etape": d.get("etape", ""), "cherche_le": d.get("cherche_le")} for d in docs]}

    @api.post("/public/pointage-recus/{jeton}/envois", tags=["Pointages (public)"], status_code=201)
    async def deposer(jeton: str, request: Request, photos: List[UploadFile] = File(...), depart: str = Form("")):
        a, numero = await _session(jeton, request)
        if not 1 <= len(photos) <= P.MAX_PHOTOS:
            raise HTTPException(status_code=422, detail=f"Choisissez de 1 à {P.MAX_PHOTOS} photos.")
        if await _photos_du_jour(a["client"]) + len(photos) > PHOTOS_PAR_JOUR:
            raise HTTPException(status_code=429, detail=f"Limite de {PHOTOS_PAR_JOUR} photos par jour atteinte.")
        async def refuser(code_http: int, motif: str):
            """Un envoi refusé figure aussi dans l'historique, avec son motif."""
            await INTERNE_POINTAGES["tracer"](uuid.uuid4().hex[:16], origine="lien", numero=numero, client=a["client"], photos=len(photos), etat="erreur", motif=motif, duree_s=0)
            raise HTTPException(status_code=code_http, detail=motif)

        pretes = []
        for f in photos:
            octets = await f.read()
            if len(octets) > P.MAX_OCTETS_PHOTO:
                await refuser(413, "Une photo dépasse 12 Mo.")
            try:
                pretes.append(await asyncio.to_thread(preparer_photo, octets))
            except ValueError as e:
                await refuser(422, f"Photo refusée : {e}.")
        ident = await _nouvel_envoi(a, numero, "lien", len(pretes), depart)
        await _noter("photos_lien", client=a["client"], numero=numero, ip=_ip(request), detail=f"{len(pretes)} photo(s)", envoi=ident)
        INTERNE_POINTAGES["lancer"](_traiter(ident, pretes))
        return {"id": ident}

    async def _pdf(doc: dict, disposition: str = "inline") -> Response:
        photos = await INTERNE_POINTAGES["photos"]([p.get("photo") for p in doc.get("pages") or []])      # lot 615 : annexe des preuves
        octets = await asyncio.to_thread(P.construire_pdf, doc, _maintenant().strftime("%d/%m/%Y %H:%M"), "", None, photos)
        return Response(content=octets, media_type="application/pdf", headers={
            "Content-Disposition": f'{disposition}; filename="{_nom_pdf(doc)}"', "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})

    async def _note_telechargement(doc: dict, ip: str) -> None:
        await envois.update_one({"id": doc["id"]}, {"$set": {"pdf_telecharge_le": _maintenant().isoformat()}})
        await _noter("pdf_telecharge", client=doc["client"], numero=doc["numero"], ip=ip, envoi=doc["id"])

    @api.get("/public/pointage-recus/{jeton}/envois/{ident}/pdf", tags=["Pointages (public)"])
    async def pdf_session(jeton: str, ident: str, request: Request):
        """PDF avec l'en-tête de session (pages ouvertes avant le lot 606)."""
        doc = await _mon_envoi(jeton, ident, request)
        await _note_telechargement(doc, _ip(request))
        return await _pdf(doc)

    @api.post("/public/pointage-recus/{jeton}/envois/{ident}/pdf", tags=["Pointages (public)"])
    async def lien_pdf(jeton: str, ident: str, request: Request):
        """Adresse de téléchargement de 10 minutes : le téléphone reçoit un vrai fichier, avec son nom (client, date, heure)."""
        doc = await _mon_envoi(jeton, ident, request)
        if doc["etat"] != "pret" or not doc.get("lignes"):
            raise HTTPException(status_code=409, detail="Le tableau n'est pas encore prêt.")
        signe = R.fabriquer_jeton(_secret() + ":telechargement", ident, _maintenant() + timedelta(minutes=10))
        return {"chemin": f"/public/pointage-recus-fichier/{signe}/{_nom_pdf(doc)}", "nom": _nom_pdf(doc)}

    @api.get("/public/pointage-recus-fichier/{jeton_fichier}/{nom}", tags=["Pointages (public)"])
    async def fichier_pdf(jeton_fichier: str, nom: str, request: Request):
        ident, etat = R.lire_jeton(_secret() + ":telechargement", jeton_fichier, _maintenant())
        doc = await envois.find_one({"id": ident}, {"_id": 0}) if etat == "ok" else None
        if not doc:
            raise HTTPException(status_code=404, detail="Lien de téléchargement expiré : revenez à la page et recommencez.")
        await _refuser_si_bloque(_ip(request), doc.get("numero") or "", doc["client"])
        await _note_telechargement(doc, _ip(request))
        return await _pdf(doc, "attachment")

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
        return await _pdf(doc)

    @api.post("/admin/pointage-consultations/{ident}/refaire", tags=["Pointages des consultations"])
    async def refaire_pdf(ident: str, user: dict = Depends(_admin)):
        doc = await envois.find_one({"id": ident}, {"_id": 0})
        if not doc:
            raise HTTPException(status_code=404, detail="Lecture introuvable")
        if not doc.get("client") or not doc.get("lignes"):
            raise HTTPException(status_code=422, detail="Cette lecture n'a jamais été recherchée chez un client : ouvrez-la et choisissez le client.")
        # Mise en « recherche » en une seule opération : deux clics ne lancent pas deux travaux
        pris = await envois.update_one({"id": ident, "etat": {"$nin": ["lecture", "recherche"]}},
                                       {"$set": {"etat": "recherche", "erreur": "", "travail_le": _maintenant().isoformat(), "avancement": 50, "etape": "Relecture des reçus"}})
        if not pris.modified_count:
            raise HTTPException(status_code=409, detail="Un traitement est déjà en cours sur cette lecture.")
        INTERNE_POINTAGES["lancer"](_refaire(ident, user.get("email") or user.get("id") or ""))
        return {"etat": "recherche", "renvoi": bool(doc.get("numero"))}

    @api.get("/admin/pointage-consultations/{ident}/pdf", tags=["Pointages des consultations"])
    async def pdf_admin(ident: str, _: dict = Depends(_admin)):
        doc = await envois.find_one({"id": ident}, {"_id": 0})
        if not doc:
            raise HTTPException(status_code=404, detail="Lecture introuvable")
        return await _pdf(doc)
