"""routes/inventaire_rapports.py — lot 729 : responsable d'un inventaire, clôture, lien sécurisé et documents.

À la clôture : le PDF du pointage est fabriqué, puis un lien signé part par WhatsApp au super-administrateur et au responsable.
PUBLIC  /api/public/inventaire/{jeton}/… : numéro WhatsApp AUTORISÉ → code reçu → session de 2 h → galerie et documents.
ADMIN   /api/admin/inventaire-wa/{cid}/documents|lien|revoquer|journal : les fichiers Aizenta sont rendus TELS QUELS."""
from __future__ import annotations

import asyncio
import logging
import os
import re
import secrets
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable, Dict, List, Optional

from fastapi import Depends, File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

import inventaire_cloture as C
from ressaisie_recus import cle_numero, masquer_numero
from routes.liluvine_partage import est_admin

logger = logging.getLogger(__name__)
SITE = (os.environ.get("PUBLIC_SITE_URL") or "https://sawalismartsystems.com").rstrip("/")
TAG = "Inventaire par WhatsApp"


class DemandeCode(BaseModel):
    telephone: str = Field(min_length=8, max_length=20)


class NumeroSuperAdmin(BaseModel):
    numero: str = Field(default="", max_length=20)   # « » = retirer le numéro saisi ici


class DemandeVerification(DemandeCode):
    code: str = Field(min_length=6, max_length=6)


async def _envoyer_lien_whatsapp(db, numero: str, texte: str) -> bool:
    """Modèle de la Transmission universelle (remis même hors des 24 h), sinon texte libre si la fenêtre est ouverte."""
    import httpx
    import liste_noire_wa
    from routes.liluvine_send_webhook import date_heure_affichee, fenetre_ouverte, texte_variable
    if await liste_noire_wa.est_bloque(db, numero):
        return False
    s = await db.settings.find_one({"_id": "global"}) or {}
    jeton, ligne = s.get("wa_access_token") or "", s.get("wa_phone_number_id") or ""
    if not jeton or not ligne:
        return False
    essais: List[dict] = []
    modele = (s.get("liluvine_transmission_modele") or "").strip()
    if modele:
        valeurs = [date_heure_affichee(datetime.now(timezone.utc)), "Inventaire clôturé", texte_variable(texte)]
        essais.append({"messaging_product": "whatsapp", "to": numero, "type": "template",
                       "template": {"name": modele, "language": {"code": (s.get("liluvine_transmission_langue") or "fr").strip() or "fr"},
                                    "components": [{"type": "body", "parameters": [{"type": "text", "text": v} for v in valeurs]}]}})
    if await fenetre_ouverte(db, numero, datetime.now(timezone.utc)):
        essais.append({"messaging_product": "whatsapp", "to": numero, "type": "text", "text": {"body": texte}})
    async with httpx.AsyncClient(timeout=10.0) as client:
        for corps in essais:
            try:
                r = await client.post(f"https://graph.facebook.com/v21.0/{ligne}/messages", json=corps, headers={"Authorization": f"Bearer {jeton}"})
                if r.status_code == 200:
                    return True
            except Exception as exc:  # noqa: BLE001
                logger.warning("[inventaire] envoi du lien : %s", type(exc).__name__)
    return False


def setup_inventaire_rapports_routes(*, db, api, get_current_user, interne: Dict[str, Any],
                                     envoyer_lien: Optional[Callable[[str, str], Awaitable[bool]]] = None,
                                     envoyer_code: Optional[Callable[[str, str], Awaitable[bool]]] = None) -> None:
    campagnes, photos = db.inventaire_wa, db.inventaire_wa_photos
    docs, codes, sessions, journal = db.inventaire_wa_docs, db.inventaire_wa_codes, db.inventaire_wa_sessions, db.inventaire_wa_journal
    taches: set = set()
    demandes_ip: Dict[str, List[float]] = {}

    async def _code_defaut(numero: str, code: str) -> bool:
        from routes.ressaisie_recus import _envoyer_code_whatsapp
        s = await db.settings.find_one({"_id": "global"}) or {}
        if not (s.get("wa_otp_template") or "").strip():
            if await _envoyer_lien_whatsapp(db, numero, f"Votre code est {code}. Valable {C.DUREE_CODE_MIN} minutes. Ne le communiquez à personne."):
                return True
        return await _envoyer_code_whatsapp(db, numero, code, objet="Inventaire")

    envoyer_lien = envoyer_lien or (lambda numero, texte: _envoyer_lien_whatsapp(db, numero, texte))
    envoyer_code = envoyer_code or _code_defaut

    def _secret() -> str:
        s = os.environ.get("JWT_SECRET") or ""
        if not s:
            raise HTTPException(status_code=503, detail="Accès indisponible : secret des sessions absent sur le serveur")
        return s

    def _maintenant() -> str:
        return datetime.now(timezone.utc).isoformat()

    def _en_fond(coroutine) -> None:
        t = asyncio.create_task(coroutine)
        taches.add(t)
        t.add_done_callback(taches.discard)

    def _ip(request: Request) -> str:
        try:
            import ip_client
            return ip_client.ip_reelle(request) or "?"
        except Exception:  # noqa: BLE001
            return (request.client.host if request.client else "?") or "?"

    async def _noter(cid: str, evenement: str, **champs: Any) -> None:
        await journal.insert_one({"id": uuid.uuid4().hex, "campagne": cid, "evenement": evenement, "le": _maintenant(), **champs})

    async def _super_admins() -> List[dict]:
        email = (os.environ.get("SUPER_ADMIN_EMAIL") or "admin@sawalismartsystems.com").strip().lower()
        s, u = await asyncio.gather(
            db.settings.find_one({"_id": "global"}, {"inventaire_super_admin_whatsapp": 1}),
            db.users.find_one({"email": {"$regex": f"^{re.escape(email)}$", "$options": "i"}}, {"_id": 0, "whatsapp": 1, "whatsapp_number": 1, "phone": 1}))
        # Lot 740 — le numéro saisi dans le module d'inventaire passe avant ceux de la fiche du compte
        u = u or {}
        brut = re.sub(r"\D", "", str((s or {}).get("inventaire_super_admin_whatsapp") or u.get("whatsapp") or u.get("whatsapp_number") or u.get("phone") or ""))
        if len(brut) == 8:
            brut = "226" + brut
        return [{"numero": brut, "nom": "Super-administrateur"}] if len(brut) >= 10 else []

    async def _autorises(c: dict) -> List[dict]:
        return await _super_admins() + ([c["responsable"]] if c.get("responsable") else [])

    def _lien(c: dict) -> str:
        return f"{SITE}/inventaire/{C.fabriquer_jeton(_secret(), c['id'], int(c['lien_expire']))}"

    # ------------------------------------------------------------------------------------------------ clôture
    async def _envoyer_liens(cid: str) -> List[dict]:
        c = await campagnes.find_one({"id": cid}, {"_id": 0, "json": 0, "pdf_cloture": 0})
        destinataires = {cle_numero(d["numero"]): d for d in await _autorises(c)}
        texte = (f"Inventaire « {c['nom']} » clôturé. Photos et documents : {_lien(c)} — saisissez votre numéro WhatsApp : "
                 "un code vous sera envoyé. Lien personnel, ne le transférez pas.")

        async def _un(d: dict) -> dict:
            try:
                ok = bool(await envoyer_lien(d["numero"], texte))
            except Exception:  # noqa: BLE001
                ok = False
            return {"nom": d["nom"], "numero": masquer_numero(d["numero"]), "ok": ok, "le": _maintenant()}

        envois = list(await asyncio.gather(*(_un(d) for d in destinataires.values())))
        await campagnes.update_one({"id": cid}, {"$set": {"envois": envois, "cloture_etat": "prete"}})
        return envois

    async def _cloturer(cid: str) -> None:
        try:
            for _ in range(90):                                   # les dernières photos finissent d'être lues (3 min au plus)
                if not await photos.count_documents({"campagne": cid, "etat": "recue"}):
                    break
                await asyncio.sleep(2)
            c = await campagnes.find_one({"id": cid}, {"_id": 0, "pdf_cloture": 0})
            r = await interne["assembler"](c)
            le = datetime.now(timezone.utc)
            pdf = await asyncio.to_thread(C.pdf_du_pointage, c["nom"], r["json"], r["rapport"], le.strftime("%d/%m/%Y à %H:%M"))
            await campagnes.update_one({"id": cid}, {"$set": {"pdf_cloture": pdf, "cloture_le": le.isoformat(), "revoque": False,
                                                              "lien_expire": int(le.timestamp()) + C.DUREE_LIEN_JOURS * 86400}})
            await _envoyer_liens(cid)
        except Exception as exc:  # noqa: BLE001 — l'écran montre l'échec ; « Rouvrir » puis « Clore » relance
            logger.warning("[inventaire] clôture impossible : %s", type(exc).__name__, exc_info=True)
            await campagnes.update_one({"id": cid}, {"$set": {"cloture_etat": "echec"}})

    async def _lancer_cloture(cid: str) -> None:
        await campagnes.update_one({"id": cid}, {"$set": {"cloture_etat": "en_cours", "envois": []}})
        _en_fond(_cloturer(cid))

    interne["cloture"] = _lancer_cloture

    # ------------------------------------------------------------------------------------------------ administrateur
    def _admin(user: dict) -> None:
        if not est_admin(user):
            raise HTTPException(status_code=403, detail="Réservé à l'administrateur")

    async def _campagne(cid: str, avec_pdf: bool = False) -> dict:
        c = await campagnes.find_one({"id": cid}, {"_id": 0, "json": 0} if avec_pdf else {"_id": 0, "json": 0, "pdf_cloture": 0})
        if not c:
            raise HTTPException(status_code=404, detail="Inventaire introuvable")
        return c

    async def _liste_documents(c: dict) -> List[dict]:
        liste = await docs.find({"campagne": c["id"], "retire": {"$ne": True}}, {"_id": 0, "contenu": 0}).sort("le", -1).to_list(50)
        if c.get("cloture_le"):
            liste.insert(0, {"id": "pointage", "type": "pointage", "libelle": "Pointage — PDF généré à la clôture", "fichier": "pointage.pdf", "le": c["cloture_le"]})
        return liste

    def _fichier(octets: bytes, nom: str) -> Response:
        propre = re.sub(r"[^A-Za-z0-9_.-]", "_", nom) or "document"
        return Response(octets, media_type="application/octet-stream",
                        headers={"Content-Disposition": f'attachment; filename="{propre}"', "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})

    async def _telecharger(c: dict, did: str) -> Response:
        if did == "pointage":
            complet = await _campagne(c["id"], avec_pdf=True)
            if not complet.get("pdf_cloture"):
                raise HTTPException(status_code=404, detail="PDF pas encore généré")
            return _fichier(bytes(complet["pdf_cloture"]), f"pointage_{c['nom']}.pdf")
        d = await docs.find_one({"id": did, "campagne": c["id"], "retire": {"$ne": True}})
        if not d:
            raise HTTPException(status_code=404, detail="Document introuvable")
        return _fichier(bytes(d["contenu"]), d["fichier"])

    @api.put("/admin/inventaire-wa-super-admin", tags=[TAG])
    async def numero_super_admin(d: NumeroSuperAdmin, user: dict = Depends(get_current_user)):
        """Lot 740 — numéro WhatsApp du super-administrateur : il reçoit le lien sécurisé à la clôture d'un inventaire."""
        _admin(user)
        brut = re.sub(r"\D", "", d.numero)
        if len(brut) == 8:
            brut = "226" + brut
        if d.numero.strip() and not 10 <= len(brut) <= 15:
            raise HTTPException(status_code=400, detail="Numéro non reconnu : 8 chiffres, ou le numéro avec son indicatif.")
        await db.settings.update_one({"_id": "global"}, {"$set": {
            "inventaire_super_admin_whatsapp": brut if d.numero.strip() else "",
            "inventaire_super_admin_modifie": {"par": user.get("email"), "le": _maintenant()}}}, upsert=True)
        return {"numero": brut if d.numero.strip() else ""}

    @api.get("/admin/inventaire-wa/{cid}/documents", tags=[TAG])
    async def documents(cid: str, user: dict = Depends(get_current_user)):
        _admin(user)
        c = await _campagne(cid)
        liste, evenements, sa = await asyncio.gather(_liste_documents(c), journal.find({"campagne": cid}, {"_id": 0}).sort("le", -1).to_list(30), _super_admins())
        return {"documents": liste, "types": C.TYPES_DOCUMENTS, "journal": evenements, "envois": c.get("envois") or [],
                "cloture_etat": c.get("cloture_etat"), "responsable": c.get("responsable"), "super_admin_joignable": bool(sa), "super_admin_numero": sa[0]["numero"] if sa else "",
                "lien": _lien(c) if c.get("lien_expire") and not c.get("revoque") else None}

    @api.post("/admin/inventaire-wa/{cid}/documents", tags=[TAG], status_code=201)
    async def deposer(cid: str, fichier: UploadFile = File(...), type: str = Form(...), user: dict = Depends(get_current_user)):
        _admin(user)
        await _campagne(cid)
        if type not in C.TYPES_DOCUMENTS:
            raise HTTPException(status_code=400, detail="Type de document inconnu")
        octets = await fichier.read()
        if not octets or len(octets) > C.TAILLE_DOC_MAX:
            raise HTTPException(status_code=413, detail="Fichier vide ou de plus de 14 Mo")
        d = {"id": uuid.uuid4().hex, "campagne": cid, "type": type, "libelle": C.TYPES_DOCUMENTS[type],
             "fichier": (fichier.filename or "document")[:120], "taille": len(octets), "le": _maintenant()}
        await docs.insert_one({**d, "contenu": octets})
        return d

    @api.get("/admin/inventaire-wa/{cid}/documents/{did}", tags=[TAG])
    async def lire_document(cid: str, did: str, user: dict = Depends(get_current_user)):
        _admin(user)
        return await _telecharger(await _campagne(cid), did)

    @api.delete("/admin/inventaire-wa/{cid}/documents/{did}", tags=[TAG])
    async def retirer(cid: str, did: str, user: dict = Depends(get_current_user)):
        _admin(user)
        await docs.update_one({"id": did, "campagne": cid}, {"$set": {"retire": True}})      # rien n'est effacé
        return {"ok": True}

    @api.post("/admin/inventaire-wa/{cid}/lien", tags=[TAG])
    async def renvoyer(cid: str, user: dict = Depends(get_current_user)):
        _admin(user)
        c = await _campagne(cid)
        if not c.get("cloture_le"):
            raise HTTPException(status_code=409, detail="Clôturez d'abord l'inventaire")
        await campagnes.update_one({"id": cid}, {"$set": {"revoque": False, "lien_expire": int(time.time()) + C.DUREE_LIEN_JOURS * 86400}})
        return {"envois": await _envoyer_liens(cid)}

    @api.post("/admin/inventaire-wa/{cid}/revoquer", tags=[TAG])
    async def revoquer(cid: str, user: dict = Depends(get_current_user)):
        _admin(user)
        await _campagne(cid)
        await asyncio.gather(campagnes.update_one({"id": cid}, {"$set": {"revoque": True}}), sessions.delete_many({"campagne": cid}))
        return {"ok": True}

    # ------------------------------------------------------------------------------------------------ public (lien + code)
    async def _depuis_jeton(jeton: str) -> dict:
        cid, echeance, etat = C.lire_jeton(_secret(), jeton)
        c = await campagnes.find_one({"id": cid}, {"_id": 0, "json": 0, "pdf_cloture": 0}) if cid else None
        if not c:
            raise HTTPException(status_code=404, detail="Lien invalide")
        if etat == "expire" or echeance != int(c.get("lien_expire") or 0) or c.get("revoque"):
            raise HTTPException(status_code=410, detail="Ce lien n'est plus actif. Demandez un nouveau lien à l'expéditeur.")
        return c

    async def _autorise(c: dict, telephone: str) -> Optional[dict]:
        cle = cle_numero(telephone)
        return next((d for d in await _autorises(c) if len(cle) == 8 and cle_numero(d["numero"]) == cle), None)

    @api.get("/public/inventaire/{jeton}", tags=[TAG])
    async def infos(jeton: str):
        c = await _depuis_jeton(jeton)
        return {"nom": c["nom"], "duree_code_min": C.DUREE_CODE_MIN}

    @api.post("/public/inventaire/{jeton}/code", tags=[TAG])
    async def demander_code(jeton: str, d: DemandeCode, request: Request):
        """Réponse IDENTIQUE que le numéro soit autorisé ou non."""
        c = await _depuis_jeton(jeton)
        cle, ip, t = cle_numero(d.telephone), _ip(request), time.time()
        recents = [x for x in demandes_ip.get(ip, []) if t - x < 900]
        if len(recents) >= 15:
            raise HTTPException(status_code=429, detail="Trop de demandes depuis cette connexion : réessayez dans 15 minutes")
        demandes_ip[ip] = recents + [t]
        derniers = await codes.find({"campagne": c["id"], "cle": cle}, {"_id": 0, "cree_ts": 1}).sort("cree_ts", -1).to_list(10)
        if derniers and t - derniers[0]["cree_ts"] < C.DELAI_RENVOI_S:
            raise HTTPException(status_code=429, detail="Patientez 60 secondes avant de redemander un code")
        if len([x for x in derniers if t - x["cree_ts"] < 3600]) >= 10:
            raise HTTPException(status_code=429, detail="Trop de demandes pour ce numéro : réessayez dans 1 heure")
        dest = await _autorise(c, d.telephone)
        code = f"{secrets.randbelow(1_000_000):06d}"
        await codes.insert_one({"id": uuid.uuid4().hex, "campagne": c["id"], "cle": cle, "cree_ts": t, "expire_ts": t + C.DUREE_CODE_MIN * 60,
                                "essais": 0, "utilise": not dest, "empreinte": C.empreinte_code(_secret(), c["id"], cle, code) if dest else ""})

        async def _envoi() -> None:
            try:
                ok = bool(await envoyer_code(dest["numero"], code))       # toujours au numéro ENREGISTRÉ, jamais à la saisie
            except Exception:  # noqa: BLE001
                ok = False
            await _noter(c["id"], "code_envoye" if ok else "code_echec_envoi", nom=dest["nom"], ip=ip)

        if dest:
            _en_fond(_envoi())
        else:
            await _noter(c["id"], "numero_non_autorise", ip=ip, nom=masquer_numero(d.telephone))
        return {"envoye": True}

    @api.post("/public/inventaire/{jeton}/verification", tags=[TAG])
    async def verifier(jeton: str, d: DemandeVerification, request: Request):
        c = await _depuis_jeton(jeton)
        cle, t = cle_numero(d.telephone), time.time()
        fiche = (await codes.find({"campagne": c["id"], "cle": cle, "utilise": False}, {"_id": 0}).sort("cree_ts", -1).to_list(1) or [None])[0]
        dest = await _autorise(c, d.telephone)
        if not dest or not fiche or fiche["expire_ts"] < t or fiche["essais"] >= C.ESSAIS_MAX:
            raise HTTPException(status_code=401, detail="Code incorrect ou expiré")
        if not secrets.compare_digest(fiche["empreinte"], C.empreinte_code(_secret(), c["id"], cle, d.code.strip())):
            await codes.update_one({"id": fiche["id"]}, {"$inc": {"essais": 1}})
            raise HTTPException(status_code=401, detail="Code incorrect ou expiré")
        jeton_session = secrets.token_urlsafe(32)
        await asyncio.gather(
            codes.update_one({"id": fiche["id"]}, {"$set": {"utilise": True}}),
            sessions.insert_one({"id": uuid.uuid4().hex, "empreinte": C.empreinte_session(jeton_session), "campagne": c["id"], "cle": cle,
                                 "nom": dest["nom"], "expire_ts": t + C.DUREE_SESSION_MIN * 60}),
            _noter(c["id"], "connexion", nom=dest["nom"], ip=_ip(request)))
        return {"session": jeton_session, "nom": dest["nom"]}

    async def _session(jeton: str, request: Request):
        c = await _depuis_jeton(jeton)
        recu = (request.headers.get("x-inventaire-session") or "").strip()
        s = await sessions.find_one({"empreinte": C.empreinte_session(recu), "campagne": c["id"]}, {"_id": 0}) if recu else None
        if not s or s["expire_ts"] < time.time() or not await _autorise(c, s["cle"]):
            raise HTTPException(status_code=401, detail="Session expirée : redemandez un code")
        return c, s

    @api.get("/public/inventaire/{jeton}/contenu", tags=[TAG])
    async def contenu(jeton: str, request: Request):
        c, s = await _session(jeton, request)
        liste, documents_ = await asyncio.gather(
            photos.find({"campagne": c["id"], "ecartee": {"$ne": True}}, {"_id": 0, "id": 1, "rang": 1, "nom": 1, "recue_le": 1}).sort("rang", 1).to_list(600),
            _liste_documents(c))
        vignettes = await interne["vignettes"](c["id"])
        return {"nom": c["nom"], "moi": s["nom"], "cloture_le": c.get("cloture_le"),
                "photos": [{**p, "vignette": vignettes.get(p["id"])} for p in liste],
                "documents": [{k: d[k] for k in ("id", "libelle", "fichier", "le")} for d in documents_]}

    @api.get("/public/inventaire/{jeton}/photos/{pid}", tags=[TAG])
    async def photo(jeton: str, pid: str, request: Request):
        c, _ = await _session(jeton, request)
        d = await photos.find_one({"id": pid, "campagne": c["id"], "ecartee": {"$ne": True}}, {"_id": 0, "contenu": 1, "mime": 1})
        if not d:
            raise HTTPException(status_code=404, detail="Photo introuvable")
        return {"pages": await interne["images"](bytes(d["contenu"]), d["mime"])}

    @api.get("/public/inventaire/{jeton}/documents/{did}", tags=[TAG])
    async def document(jeton: str, did: str, request: Request):
        c, s = await _session(jeton, request)
        reponse = await _telecharger(c, did)
        await _noter(c["id"], "telechargement", nom=s["nom"], document=did)
        return reponse
