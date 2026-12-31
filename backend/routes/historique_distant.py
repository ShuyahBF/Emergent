# routes/historique_distant.py — HISTORIQUE DES DOCUMENTS DE CAISSE À DISTANCE (lot 683). Règles : backend/historique_distant.py.
#   GET/POST /admin/historique-distant/autorises, DELETE …/{cle}     numéros autorisés            administrateur
#   GET/POST /admin/historique-distant/demandes, GET …/{id}/fichier   demandes faites depuis SAWALI  administrateur
#   GET  /loois-histo/poste/prochaine, POST /loois-histo/poste/resultat/{id}   service Windows Loois (clé CLIENT)
#   GET  /public/historique-distant/{jeton}                           fichier cherché par WhatsApp (adresse signée, 1 h)
from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import logging
import os
import secrets
import time
from datetime import datetime, timedelta
from typing import Any, Dict, List
from urllib.parse import unquote

from fastapi import Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

import historique_distant as hd
import remise_donnees as R
from routes.historique_liens_suivi import setup_suivi
from routes.liluvine_partage import est_admin

logger = logging.getLogger(__name__)
TYPES_MIME = {"pdf": "application/pdf", "excel": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}


class Autorise(BaseModel):
    numero: str = Field(max_length=40)
    identite: str = Field(max_length=200)
    email: str = Field(default="", max_length=200)
    clients: str = Field(default="", max_length=600)
    expire: str = Field(default="", max_length=10)
    actif: bool = True
    avec_details: bool = False
    par_jour: int = hd.PAR_JOUR_DEFAUT
    ecart_h: int = hd.ECART_H_DEFAUT


class CorpsLien(BaseModel):
    jours: int = Field(default=30, ge=1, le=90)
    envoyer: bool = False


class CorpsNumero(BaseModel):
    telephone: str = Field(min_length=6, max_length=30)


class CorpsCode(CorpsNumero):
    code: str = Field(min_length=4, max_length=10)


class Demande(BaseModel):
    client: str = Field(max_length=20)
    debut: str = Field(max_length=10)
    fin: str = Field(max_length=10)
    type: int = 0
    format: str = Field(default="excel", max_length=6)
    details: bool = False


def setup_historique_distant_routes(*, db, api, get_current_user, identifier_cle=None, wa_send_media=None, send_email=None,
                                    session_android=None, wa_send_text=None, wa_send_template=None, envoyer_code=None) -> None:
    if identifier_cle is None:
        from routes.loois_cles_clients import identifier_cle as _identifier
        identifier_cle = _identifier
    demandes = db["histo_demandes"]
    autorises = db["histo_autorises"]
    taches: set = set()

    async def _admin(user: Dict[str, Any] = Depends(get_current_user)) -> Dict[str, Any]:
        if not est_admin(user):
            raise HTTPException(status_code=403, detail="Réservé à l'administrateur.")
        return user

    async def _index() -> None:
        await asyncio.gather(autorises.create_index("cle", unique=True), demandes.create_index("efface_le", expireAfterSeconds=0),
                             demandes.create_index([("client", 1), ("etat", 1)]), return_exceptions=True)

    def _lancer(coro) -> None:
        t = asyncio.create_task(coro)
        taches.add(t)
        t.add_done_callback(taches.discard)

    async def _vieillir() -> None:
        instant = hd.maintenant()
        async for d in demandes.find({"etat": {"$in": ["attente", "prise"]}}, {"_id": 0, "fichier": 0}):
            motif = hd.perimee(d, instant)
            if motif:
                await demandes.update_one({"id": d["id"], "etat": d["etat"]}, {"$set": {"etat": "expiree", "erreur": motif}})

    def _signer(ident: str, fin: int) -> str:
        cle = (os.environ.get("JWT_SECRET", "") + ":historique").encode()
        return hmac.new(cle, f"{ident}.{fin}".encode(), hashlib.sha256).hexdigest()

    def _jeton(ident: str) -> str:
        fin = int(time.time()) + 3600
        return f"{ident}.{fin}.{_signer(ident, fin)}"

    async def _remettre(d: dict, octets: bytes) -> None:
        """Remise au demandeur : WhatsApp (document) et e-mail ; le résultat de la remise est gardé sur la demande."""
        remis = {}
        if d.get("numero") and wa_send_media:
            base = (os.environ.get("SAWALI_API_PUBLIQUE") or "https://api.sawalismartsystems.com").rstrip("/")
            try:
                r = await wa_send_media(f"+{''.join(c for c in d['numero'] if c.isdigit())}", "document",
                                        public_url=f"{base}/api/public/historique-distant/{_jeton(d['id'])}",
                                        filename=d["nom_fichier"], caption=f"Historique {hd.resume(d)}.")
                remis["whatsapp_envoye"] = bool((r or {}).get("ok"))
            except Exception:  # noqa: BLE001
                logger.warning("[historique] envoi WhatsApp échoué", exc_info=True)
                remis["whatsapp_envoye"] = False
        if d.get("email") and send_email:
            remis["email_envoye"] = bool(await send_email(
                d["email"], f"Historique des documents de caisse — {d['client']}", f"<p>{hd.resume(d)}.</p><p>Fichier en pièce jointe.</p>",
                attachment={"filename": d["nom_fichier"], "content": octets, "mime_type": TYPES_MIME[d["format"]]}, timeout_s=30))
        if remis:
            await demandes.update_one({"id": d["id"]}, {"$set": remis})

    # ------------------------------------------------------------------ administrateur
    @api.get("/admin/historique-distant/autorises", tags=["Historique à distance"])
    async def lister(_: dict = Depends(_admin)):
        await _index()
        fiches = await autorises.find({}, {"_id": 0}).sort("identite", 1).to_list(hd.MAX_AUTORISES)
        # Lot 688 : demandes du jour déjà comptées, lues en une fois pour tous les numéros
        instant = hd.maintenant()
        faites: Dict[str, list] = {}
        async for d in demandes.find({"quota_cle": {"$in": [f["cle"] for f in fiches]}}, {"_id": 0, "quota_cle": 1, "cree_le": 1, "etat": 1, "prise_le": 1}):
            faites.setdefault(d["quota_cle"], []).append(d)
        for f in fiches:
            f.setdefault("par_jour", hd.PAR_JOUR_DEFAUT)
            f.setdefault("ecart_h", hd.ECART_H_DEFAUT)
            f["lien"] = _lien(f)          # lot 689 : lien actif (chemin), sinon vide
            f.pop("lien_id", None)
            f["utilisees"] = sum(1 for t in hd.demandes_comptees(faites.get(f["cle"], []), f, instant) if t.date() == instant.date())
        return {"autorises": fiches}

    @api.post("/admin/historique-distant/autorises/{cle}/reinitialiser", tags=["Historique à distance"])
    async def reinitialiser(cle: str, user: dict = Depends(_admin)):
        r = await autorises.update_one({"cle": cle}, {"$set": {"raz_le": hd.maintenant().isoformat(), "raz_par": user.get("email") or user.get("id")}})
        if not r.matched_count:
            raise HTTPException(status_code=404, detail="Numéro inconnu.")
        return {"ok": True}

    @api.post("/admin/historique-distant/autorises", tags=["Historique à distance"])
    async def enregistrer(corps: Autorise, user: dict = Depends(_admin)):
        try:
            fiche = hd.nettoyer_autorise(corps.model_dump())
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e)) from None
        if not await autorises.find_one({"cle": fiche["cle"]}) and await autorises.count_documents({}) >= hd.MAX_AUTORISES:
            raise HTTPException(status_code=409, detail="Liste pleine.")
        fiche.update(modifie_le=hd.maintenant().isoformat(), modifie_par=user.get("email") or user.get("id"))
        await autorises.update_one({"cle": fiche["cle"]}, {"$set": fiche}, upsert=True)
        return fiche

    @api.delete("/admin/historique-distant/autorises/{cle}", tags=["Historique à distance"])
    async def supprimer(cle: str, _: dict = Depends(_admin)):
        await autorises.delete_one({"cle": cle})
        return {"ok": True}

    @api.get("/admin/historique-distant/demandes", tags=["Historique à distance"])
    async def lister_demandes(_: dict = Depends(_admin)):
        await _vieillir()
        return {"demandes": await demandes.find({}, {"_id": 0, "fichier": 0, "efface_le": 0}).sort("cree_le", -1).to_list(100)}

    @api.post("/admin/historique-distant/demandes", tags=["Historique à distance"], status_code=201)
    async def demander(corps: Demande, user: dict = Depends(_admin)):
        try:
            d = hd.nouvelle_demande(corps.model_dump(), origine="sawali", demandeur=str(user.get("id")))
            await hd.deposer(db, d)
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e)) from None
        return {"id": d["id"]}

    async def _fichier(ident: str) -> Response:
        d = await demandes.find_one({"id": ident, "etat": "terminee"})
        if not d or not d.get("fichier"):
            raise HTTPException(status_code=404, detail="Fichier absent ou effacé (gardé 24 h).")
        return Response(bytes(d["fichier"]), media_type=TYPES_MIME[d["format"]],
                        headers={"Content-Disposition": f'attachment; filename="{d["nom_fichier"]}"', "Cache-Control": "no-store"})

    @api.get("/admin/historique-distant/demandes/{ident}/fichier", tags=["Historique à distance"])
    async def telecharger(ident: str, _: dict = Depends(_admin)):
        return await _fichier(ident)

    @api.get("/public/historique-distant/{jeton}", tags=["Historique à distance"])
    async def par_jeton(jeton: str):
        parties = jeton.split(".")
        if (len(parties) != 3 or not parties[1].isdigit() or int(parties[1]) < time.time()
                or not hmac.compare_digest(parties[2], _signer(parties[0], int(parties[1])))):
            raise HTTPException(status_code=404, detail="Lien expiré.")
        return await _fichier(parties[0])

    # ------------------------------------------------------------------ lot 684 : les boutons Excel / PDF existants
    async def _suivi(ident: str, demandeur: str, avec_fichier: bool) -> Dict[str, Any]:
        """État d'une demande de CE demandeur ; le fichier (base64) n'est joint que s'il est demandé."""
        await _vieillir()
        d = await demandes.find_one({"id": ident, "demandeur": demandeur})
        if not d:
            raise HTTPException(status_code=404, detail="Demande inconnue ou effacée.")
        r = {"id": ident, "etat": d["etat"], "erreur": d.get("erreur", ""), "nom": d.get("nom_fichier", "")}
        if avec_fichier and d.get("fichier"):
            r["fichier"] = base64.b64encode(bytes(d["fichier"])).decode()
        return r

    async def _deposer(corps: Demande, fiche=None, **qui) -> Dict[str, Any]:
        try:
            d = hd.nouvelle_demande(corps.model_dump(), **qui)
            await hd.deposer(db, d, fiche)
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e)) from None
        return {"actif": True, "id": d["id"]}

    # Loois Windows, session « client distant » : la clé « SQL à distance » du propriétaire, avec détails
    from routes.loois_sql_distant import INTERNE as _sql

    def _cle_proprietaire(request: Request) -> None:
        """Même contrôle (et même limite d'essais) que les requêtes SQL à distance."""
        if "proprietaire" not in _sql:
            raise HTTPException(status_code=503, detail="Service SQL à distance indisponible.")
        _sql["proprietaire"](request)

    @api.post("/loois-sql/historique", tags=["Historique à distance"])
    async def windows_demander(corps: Demande, request: Request):
        _cle_proprietaire(request)
        return await _deposer(corps, origine="loois_windows", demandeur="windows")

    @api.get("/loois-sql/historique/{ident}", tags=["Historique à distance"])
    async def windows_suivre(ident: str, request: Request, fichier: bool = False):
        _cle_proprietaire(request)
        return await _suivi(ident, "windows", fichier)

    async def _prevenir(numero: str, texte: str) -> None:
        if not wa_send_text:
            return
        try:
            await wa_send_text(f"+{''.join(c for c in numero if c.isdigit())}", texte)
        except Exception:  # noqa: BLE001 — l'avertissement ne bloque jamais la réponse
            logger.warning("[historique] avertissement WhatsApp non envoyé", exc_info=True)

    # Loois Mobile : le téléphone agit au nom du numéro autorisé que le super-administrateur lui a rattaché
    if session_android:
        @api.post("/android/historique", tags=["Loois mobile (Android)"])
        async def mobile_demander(corps: Demande, s: Dict[str, Any] = Depends(session_android)):
            a, d = s["appareil"], s["d"]
            numero = a.get("numero_historique") or ""
            # Sans numéro rattaché, ou pour un caissier (il ne voit que SES reçus) : le téléphone fabrique le fichier comme avant
            if not numero or not d.get("caisse") or not d.get("voir_tous_les_recus"):
                return {"actif": False}
            fiche = await hd.autorise_du_numero(db, numero)
            try:
                if not fiche or a["client_code"].upper() not in fiche["clients"]:
                    raise HTTPException(status_code=403, detail="Le numéro rattaché à ce téléphone n'est pas (ou plus) autorisé pour cette clinique.")
                corps.client, corps.details = a["client_code"], fiche["avec_details"]      # jamais choisis par le téléphone
                return await _deposer(corps, fiche, origine="loois_mobile", demandeur=f"android:{a['id']}")
            except HTTPException as e:
                # Lot 688 : le numéro est aussi prévenu par WhatsApp (en arrière-plan ; texte libre, remis s'il a écrit depuis moins de 24 h)
                _lancer(_prevenir(numero, hd.REFUS + str(e.detail)))
                if str(e.detail).startswith(("limite atteinte", "les demandes sont espacées")):
                    raise HTTPException(status_code=429, detail=hd.REFUS + str(e.detail)) from None
                raise

        @api.get("/android/historique/{ident}", tags=["Loois mobile (Android)"])
        async def mobile_suivre(ident: str, fichier: bool = False, s: Dict[str, Any] = Depends(session_android)):
            return await _suivi(ident, f"android:{s['appareil']['id']}", fichier)

    # ------------------------------------------------------------------ service Windows Loois
    async def _poste(request: Request) -> Dict[str, str]:
        identite = await identifier_cle(db, request.headers.get("X-Loois-Cle"))
        if not identite or identite.get("type") != "client":
            raise HTTPException(status_code=401, detail="Clé client Loois requise")
        machine = unquote(request.headers.get("X-Loois-Poste", "")).strip()[:80]
        base = unquote(request.headers.get("X-Loois-Base", "")).strip().upper()
        if not machine or not hd.MOTIF_CLIENT.fullmatch(base):
            raise HTTPException(status_code=422, detail="Machine et base requises")
        return {"machine": machine, "base": base}

    @api.get("/loois-histo/poste/prochaine", tags=["Historique à distance"])
    async def prochaine(request: Request):
        poste = await _poste(request)
        await _vieillir()
        async for d in demandes.find({"client": poste["base"], "etat": "attente"}, {"_id": 0, "id": 1, "debut": 1, "fin": 1, "type": 1, "format": 1, "details": 1}):
            r = await demandes.update_one({"id": d["id"], "etat": "attente"},
                                          {"$set": {"etat": "prise", "machine": poste["machine"], "prise_le": hd.maintenant().isoformat()}})
            if r.modified_count == 1:      # une seule machine gagne
                return d
        return Response(status_code=204)

    @api.post("/loois-histo/poste/resultat/{ident}", tags=["Historique à distance"])
    async def resultat(ident: str, request: Request):
        poste = await _poste(request)
        d = await demandes.find_one({"id": ident, "etat": "prise", "machine": poste["machine"], "client": poste["base"]}, {"_id": 0, "fichier": 0})
        if not d:
            raise HTTPException(status_code=404, detail="Demande inconnue pour ce poste.")
        erreur = unquote(request.headers.get("X-Loois-Erreur", ""))[:500]
        octets = b""
        if not erreur:
            annonce = request.headers.get("content-length", "")
            if annonce.isdigit() and int(annonce) > hd.TAILLE_MAX:
                erreur = "Fichier trop gros : réduisez la période ou demandez sans détails."
            else:
                octets = await request.body()
                debut = b"%PDF" if d["format"] == "pdf" else b"PK"
                if len(octets) > hd.TAILLE_MAX or not octets.startswith(debut):
                    erreur, octets = "Fichier reçu illisible ou trop gros.", b""
        if erreur:
            await demandes.update_one({"id": ident}, {"$set": {"etat": "echec", "erreur": erreur}})
            return {"ok": False}
        d["nom_fichier"] = hd.nom_fichier(d)
        await demandes.update_one({"id": ident}, {"$set": {"etat": "terminee", "nom_fichier": d["nom_fichier"], "fichier": octets,
                                                           "taille": len(octets), "fin_le": hd.maintenant().isoformat()}})
        _lancer(_remettre(d, octets))      # WhatsApp et e-mail partent hors de la requête du poste
        return {"ok": True}

    # ------------------------------------------------------------------ lot 689 : lien personnel + code WhatsApp
    # L'administrateur envoie un lien à un numéro autorisé ; la personne saisit son numéro, reçoit un code, demande et télécharge.
    codes, sessions, journal = db.histo_codes, db.histo_sessions, db.histo_journal
    essais_code: Dict[str, list] = {}          # limites anti-abus (mémoire du serveur)
    async def _modele_transmission(numero: str, texte: str):
        """Modèle WhatsApp de la Transmission universelle (Paramètres) : passe même hors des 24 h. None = aucun modèle réglé."""
        from routes.liluvine_send_webhook import date_heure_affichee, texte_variable
        reglages = await db.settings.find_one({"_id": "global"}) or {}
        modele = (reglages.get("liluvine_transmission_modele") or "").strip()
        if not modele or not wa_send_template:
            return None
        return await wa_send_template(f"+{numero}", modele, (reglages.get("liluvine_transmission_langue") or "fr").strip() or "fr", [
            {"type": "body", "parameters": [{"type": "text", "text": date_heure_affichee(hd.maintenant())},
                                            {"type": "text", "text": "Historique de caisse"}, {"type": "text", "text": texte_variable(texte)}]}])

    if envoyer_code is None:
        async def envoyer_code(numero: str, code: str) -> bool:  # noqa: F811
            # Lot 690 : modèle « authentification » s'il est réglé, sinon le modèle de la Transmission universelle (jamais hors 24 h)
            reglages = await db.settings.find_one({"_id": "global"}) or {}
            if not (reglages.get("wa_otp_template") or "").strip():
                r = await _modele_transmission(numero, f"Votre code est {code}. Valable 5 minutes. Ne le communiquez à personne.")
                if r is not None:
                    return bool(r.get("ok"))
            from routes.ressaisie_recus import _envoyer_code_whatsapp
            return await _envoyer_code_whatsapp(db, numero, code, objet="Historique de caisse")

    def _secret() -> str:
        s = os.environ.get("JWT_SECRET") or ""
        if not s:
            raise HTTPException(status_code=503, detail="Secret des sessions absent sur le serveur")
        return s + ":historique-lien"          # signature propre : un autre lien de SAWALI ne vaut pas ici

    def _lien(f: dict) -> str:
        if not f.get("lien_id") or datetime.fromisoformat(f["lien_expire_le"]) <= hd.maintenant():
            return ""
        return f"/historique/{R.fabriquer_jeton(_secret(), f['lien_id'], datetime.fromisoformat(f['lien_expire_le']))}"

    def _empreinte(texte: str) -> str:
        return hashlib.sha256(f"{_secret()}:{texte}".encode()).hexdigest()

    def _e164(numero: str) -> str:
        import centre_formation as cf
        return cf.normaliser_whatsapp(numero, "226") or "".join(c for c in numero if c.isdigit())

    def _trop(cle: str, maximum: int, secondes: int) -> bool:
        instant = time.time()
        essais_code[cle] = [t for t in essais_code.get(cle, []) if instant - t < secondes]
        if len(essais_code[cle]) >= maximum:
            return True
        essais_code[cle].append(instant)
        return False

    def _ip(request: Request) -> str:
        return (request.headers.get("x-forwarded-for") or (request.client.host if request.client else "")).split(",")[0].strip()

    async def _noter(evenement: str, request: Request = None, ok: bool = True, **champs) -> None:
        instant = hd.maintenant()
        await journal.insert_one({"le": instant.isoformat(), "efface_le": instant + timedelta(days=90), "evenement": evenement, "ok": ok,
                                  "ip": _ip(request) if request else "", **champs})

    async def _refuser_bloque(request: Request, numero: str) -> None:
        """Lot 691 : adresse IP ou numéro bloqué par l'administrateur = rien n'est servi, et le refus est journalisé."""
        if await hd.motif_blocage(db, _ip(request), numero):
            await _noter("refus_bloque", request, False, numero=numero)
            raise HTTPException(status_code=403, detail="Accès bloqué. Contactez l'administrateur.")

    async def _fiche_du_lien(jeton: str, request: Request) -> dict:
        lien_id, etat = R.lire_jeton(_secret(), jeton)
        f = await autorises.find_one({"lien_id": lien_id}, {"_id": 0}) if etat == "ok" else None
        if not f or not hd.valide(f, hd.maintenant().date()) or not _lien(f).endswith(jeton):
            raise HTTPException(status_code=404, detail="Ce lien n'est plus valable. Demandez un nouveau lien à l'administrateur.")
        await _refuser_bloque(request, f["numero"])
        return f

    async def _session(jeton: str, request: Request) -> dict:
        f = await _fiche_du_lien(jeton, request)
        s = await sessions.find_one({"empreinte": _empreinte(request.headers.get("x-historique-session", "")), "lien_id": f["lien_id"]})
        if not s or s["expire_le"] <= hd.maintenant().isoformat():
            raise HTTPException(status_code=401, detail="Session expirée : redemandez un code.")
        return f

    async def _envoyer_lien(cle: str, numero: str, texte: str) -> None:
        """EN ARRIÈRE-PLAN : toujours par le modèle WhatsApp ; sans modèle réglé, texte libre seulement si la personne a écrit depuis moins de 24 h."""
        from routes.liluvine_send_webhook import fenetre_ouverte
        canal, motif, r = "modele", "", None
        try:
            r = await _modele_transmission(numero, texte)
            if r is None:
                canal = "texte"
                if await fenetre_ouverte(db, numero, hd.maintenant()):
                    r = await wa_send_text(f"+{numero}", texte)
                else:
                    r = {"ok": False, "error": "Aucun modèle WhatsApp réglé (Transmission universelle) et pas de message reçu depuis 24 h."}
            ok = bool((r or {}).get("ok"))
            motif = "" if ok else str((r or {}).get("error") or "Refusé par WhatsApp")[:200]
        except Exception:  # noqa: BLE001 — jamais d'exception perdue dans une tâche de fond
            logger.warning("[historique] lien non envoyé", exc_info=True)
            ok, motif = False, "Envoi impossible"
        await autorises.update_one({"cle": cle}, {"$set": {"lien_envoi": {"le": hd.maintenant().isoformat(), "ok": ok, "canal": canal, "erreur": motif}}})
        await db.histo_messages.insert_one({"id": secrets.token_hex(12), "numero": numero, "canal": canal, "statut": "accepte" if ok else "refuse",
                                            "message_id": (r or {}).get("message_id"), "erreur": motif, "cree_le": hd.maintenant().isoformat(),
                                            "efface_le": hd.maintenant() + timedelta(days=90)})
        await _noter("lien_envoye" if ok else "lien_echec_envoi", ok=ok, numero=numero, detail=motif or ("par modèle" if canal == "modele" else "texte libre"))

    @api.post("/admin/historique-distant/autorises/{cle}/lien", tags=["Historique à distance"])
    async def creer_lien(cle: str, corps: CorpsLien, _: dict = Depends(_admin)):
        """Rend le lien du numéro (le même tant qu'il est valable) et, au choix, l'envoie par WhatsApp."""
        f = await autorises.find_one({"cle": cle}, {"_id": 0})
        if not f:
            raise HTTPException(status_code=404, detail="Numéro inconnu.")
        if not hd.valide(f, hd.maintenant().date()):
            raise HTTPException(status_code=409, detail="Cette autorisation est désactivée ou expirée : corrigez la fiche d'abord.")
        if not _lien(f):
            nouveau = {"lien_id": secrets.token_hex(12),
                       "lien_expire_le": (hd.maintenant() + timedelta(days=corps.jours)).replace(microsecond=0).isoformat()}
            await autorises.update_one({"cle": cle}, {"$set": nouveau})
            f.update(nouveau)
            await _noter("lien_cree", numero=f["numero"])
        if corps.envoyer:
            if await hd.motif_blocage(db, "", f["numero"]):
                raise HTTPException(status_code=409, detail="Ce numéro est bloqué : débloquez-le d'abord.")
            if not wa_send_text:
                raise HTTPException(status_code=503, detail="Envoi WhatsApp indisponible.")
            site = (os.environ.get("FRONTEND_PUBLIC_URL") or "https://sawalismartsystems.com").rstrip("/")
            fin = datetime.fromisoformat(f["lien_expire_le"]).strftime("%d/%m/%Y")
            texte = (f"Bonjour {f['identite']}, voici votre lien pour obtenir l'historique des documents de caisse : {site}{_lien(f)}\n"
                     f"Ouvrez-le, saisissez ce numéro WhatsApp puis le code reçu. Valable jusqu'au {fin}. Ne le transmettez pas.")
            _lancer(_envoyer_lien(cle, _e164(f["numero"]), texte))
        return {"lien": _lien(f), "expire_le": f["lien_expire_le"], "envoi": corps.envoyer}

    @api.delete("/admin/historique-distant/autorises/{cle}/lien", tags=["Historique à distance"])
    async def retirer_lien(cle: str, _: dict = Depends(_admin)):
        f = await autorises.find_one({"cle": cle}, {"_id": 0})
        if not f:
            raise HTTPException(status_code=404, detail="Numéro inconnu.")
        await sessions.delete_many({"lien_id": f.get("lien_id")})
        await autorises.update_one({"cle": cle}, {"$unset": {"lien_id": "", "lien_expire_le": "", "lien_envoi": ""}})
        await _noter("lien_retire", numero=f["numero"])
        return {"ok": True}

    setup_suivi(db=db, api=api, admin=_admin, noter=_noter)          # lot 691 : envois, journal, blocages

    @api.get("/public/historique-lien/{jeton}", tags=["Historique à distance (public)"])
    async def lien_infos(jeton: str, request: Request):
        return {"expire_le": (await _fiche_du_lien(jeton, request))["lien_expire_le"]}       # rien sur la personne avant le code

    @api.post("/public/historique-lien/{jeton}/code", tags=["Historique à distance (public)"])
    async def lien_code(jeton: str, corps: CorpsNumero, request: Request):
        """Réponse IDENTIQUE que le numéro saisi soit celui du lien ou non ; le code part au numéro de la FICHE."""
        f = await _fiche_du_lien(jeton, request)
        if _trop(f"delai:{f['cle']}:{hd.cle_numero(corps.telephone)}", 1, 60):
            raise HTTPException(status_code=429, detail="Patientez 60 secondes avant de redemander un code.")
        if _trop(f"ip:{_ip(request)}", 15, 900) or _trop(f"lien:{f['cle']}", 10, 3600):
            raise HTTPException(status_code=429, detail="Trop de demandes : réessayez plus tard.")
        if hd.cle_numero(corps.telephone) == f["cle"]:
            code, instant = f"{secrets.randbelow(1_000_000):06d}", hd.maintenant()
            await codes.delete_many({"lien_id": f["lien_id"]})
            await codes.insert_one({"lien_id": f["lien_id"], "empreinte": _empreinte(f"{f['lien_id']}:{code}"), "essais": 0,
                                    "expire_le": (instant + timedelta(minutes=5)).isoformat()})

            async def envoi() -> None:
                try:
                    ok = bool(await envoyer_code(_e164(f["numero"]), code))
                except Exception:  # noqa: BLE001
                    ok = False
                await _noter("code_envoye" if ok else "code_echec_envoi", request, ok, numero=f["numero"])

            _lancer(envoi())
        else:
            await _noter("code_refuse_autre_numero", request, False, numero=corps.telephone[:30])
        return {"ok": True}

    @api.post("/public/historique-lien/{jeton}/verification", tags=["Historique à distance (public)"])
    async def lien_verifier(jeton: str, corps: CorpsCode, request: Request):
        f = await _fiche_du_lien(jeton, request)
        c = await codes.find_one_and_update({"lien_id": f["lien_id"]}, {"$inc": {"essais": 1}})
        if (not c or hd.cle_numero(corps.telephone) != f["cle"] or c["essais"] >= 5 or c["expire_le"] <= hd.maintenant().isoformat()
                or not hmac.compare_digest(c["empreinte"], _empreinte(f"{f['lien_id']}:{corps.code.strip()}"))):
            await _noter("code_faux", request, False, numero=corps.telephone[:30])
            raise HTTPException(status_code=401, detail="Code faux ou expiré.")
        await codes.delete_many({"lien_id": f["lien_id"]})
        jeton_session = secrets.token_urlsafe(32)
        await sessions.delete_many({"expire_le": {"$lte": hd.maintenant().isoformat()}})
        await sessions.insert_one({"empreinte": _empreinte(jeton_session), "lien_id": f["lien_id"],
                                   "expire_le": (hd.maintenant() + timedelta(hours=2)).isoformat()})
        await _noter("acces_ouvert", request, numero=f["numero"])
        return {"session": jeton_session}

    @api.get("/public/historique-lien/{jeton}/moi", tags=["Historique à distance (public)"])
    async def lien_moi(jeton: str, request: Request):
        f = await _session(jeton, request)
        await _vieillir()
        liste = await demandes.find({"quota_cle": f["cle"]}, {"_id": 0, "id": 1, "client": 1, "debut": 1, "fin": 1, "type": 1, "format": 1,
                                    "details": 1, "etat": 1, "erreur": 1, "cree_le": 1, "prise_le": 1, "nom_fichier": 1}).sort("cree_le", -1).to_list(50)
        instant = hd.maintenant()
        faites = sum(1 for t in hd.demandes_comptees(liste, f, instant) if t.date() == instant.date())
        return {"identite": f["identite"], "clients": f["clients"], "avec_details": f["avec_details"], "demandes": liste,
                "par_jour": f.get("par_jour", hd.PAR_JOUR_DEFAUT), "utilisees": faites, "blocage": hd.refus_quota(liste, f, instant) or ""}

    @api.post("/public/historique-lien/{jeton}/demandes", tags=["Historique à distance (public)"], status_code=201)
    async def lien_demander(jeton: str, corps: Demande, request: Request):
        f = await _session(jeton, request)
        try:
            if corps.client.strip().upper() not in f["clients"]:
                raise HTTPException(status_code=403, detail="Vous n'êtes pas autorisé(e) pour cette clinique.")
            if corps.details and not f["avec_details"]:
                raise HTTPException(status_code=403, detail="Les détails ne sont pas permis pour votre numéro.")
            r = await _deposer(corps, f, origine="lien", demandeur=f"lien:{f['cle']}")
        except HTTPException as e:
            _lancer(_prevenir(_e164(f["numero"]), hd.REFUS + str(e.detail)))     # lot 688 : le numéro est aussi prévenu
            raise
        await _noter("demande", request, numero=f["numero"], detail=f"{corps.client.strip().upper()} {corps.debut} → {corps.fin}")
        return r

    @api.get("/public/historique-lien/{jeton}/demandes/{ident}/fichier", tags=["Historique à distance (public)"])
    async def lien_fichier(jeton: str, ident: str, request: Request):
        f = await _session(jeton, request)
        d = await demandes.find_one({"id": ident, "quota_cle": f["cle"]}, {"_id": 0, "client": 1, "format": 1, "nom_fichier": 1, "fichier": 1})
        if not d or d["client"] not in f["clients"]:        # clinique retirée de la fiche depuis la demande
            raise HTTPException(status_code=404, detail="Fichier absent ou effacé (gardé 24 h).")
        octets = bytes(d.get("fichier") or b"")
        await _noter("telechargement", request, numero=f["numero"], client=d["client"], nom_fichier=d.get("nom_fichier", ""),
                     format=d.get("format", ""), taille=len(octets), sha256=hashlib.sha256(octets).hexdigest() if octets else "")
        return await _fichier(ident)
