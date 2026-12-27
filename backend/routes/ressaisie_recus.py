# routes/ressaisie_recus.py — Lot 580 : routes de la RESSAISIE DES REÇUS ET FACTURES PERDUS (logique : backend/ressaisie_recus.py).
#
#   ADMINISTRATEUR  /api/admin/ressaisie-recus/…   : campagnes (client, jours à ressaisir, numéros WhatsApp autorisés, listes d'aide),
#                                                    lien signé, révocation, pièces saisies, journal.
#   PUBLIC          /api/public/ressaisie/{jeton}/… : celui qui reçoit le lien saisit son numéro WhatsApp, reçoit un code, ouvre une
#                                                    session de 4 heures et saisit les pièces jour par jour.
#
# Pour un développeur WinDev : une « campagne » = une fiche (client + liste de jours) ; une « pièce » = une ligne saisie (en-tête d'un
# reçu ou d'une facture). Rien n'est écrit dans la base de Biolog : les pièces restent dans SAWALI (collection ressaisie_pieces).
#
# Sécurité (règle 21) :
#   - lien SIGNÉ (HMAC) et expirable, révocable ; sans lui, aucune route publique ne répond ;
#   - numéro WhatsApp PROUVÉ par un code (jamais gardé en clair, 5 essais, 5 minutes) ; seuls les numéros AUTORISÉS reçoivent un code ;
#     la réponse est identique que le numéro soit autorisé ou non (aucune fuite sur la liste) ;
#   - chaque pièce garde qui l'a saisie et modifiée (numéro, nom déclaré, date) ; un jour « terminé » n'accepte plus de saisie tant que
#     l'administrateur ne l'a pas rouvert ; journal de tous les accès.
from __future__ import annotations

import asyncio
import hmac
import logging
import os
import secrets
import time
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Any, Awaitable, Callable, Dict, List, Optional

from fastapi import Depends, HTTPException, Request
from pydantic import BaseModel, Field

import ressaisie_recus as R

logger = logging.getLogger("sawali.ressaisie_recus")

COL_CAMPAGNES, COL_PIECES, COL_CODES, COL_SESSIONS, COL_JOURNAL = (
    "ressaisie_campagnes", "ressaisie_pieces", "ressaisie_codes", "ressaisie_sessions", "ressaisie_journal")


# ---------------------------------------------------------------------------------------------------------------------------
# Modèles au NIVEAU DU MODULE (FastAPI ne retrouve pas ceux déclarés dans une fonction : 422)
# ---------------------------------------------------------------------------------------------------------------------------
class DemandeCampagne(BaseModel):
    client: str = Field(min_length=2, max_length=80)                 # nom du client (ex. « Clinique … ») montré à celui qui saisit
    libelle: str = Field(default="", max_length=120)
    jours: str = Field(min_length=6, max_length=20000)               # dates ou périodes, une par ligne
    numeros: List[str] = Field(min_length=1, max_length=R.NUMEROS_MAX)
    indicatif: str = Field(default="226", max_length=5)
    duree_jours: int = Field(default=10, ge=1, le=R.DUREE_MAX_JOURS)
    preneurs: str = Field(default="", max_length=20000)              # aide à la saisie : preneurs en charge, un par ligne
    caissiers: str = Field(default="", max_length=5000)              # aide à la saisie : caissiers, un par ligne


class DemandeModification(BaseModel):
    numeros: Optional[List[str]] = Field(default=None, max_length=R.NUMEROS_MAX)
    indicatif: str = Field(default="226", max_length=5)
    jours_ajoutes: str = Field(default="", max_length=20000)
    preneurs: Optional[str] = Field(default=None, max_length=20000)
    caissiers: Optional[str] = Field(default=None, max_length=5000)


class JoursLoois(BaseModel):
    """Lot 635 — jours sans facture envoyés par Loois (nouvelle campagne, ou ajout à une campagne existante)."""
    campagne_id: str = Field(default="", max_length=40)
    client: str = Field(min_length=2, max_length=80)
    base: str = Field(min_length=1, max_length=80)                    # base HFSQL du client : sert à retrouver les pièces dans Loois
    jours: List[str] = Field(min_length=1, max_length=R.JOURS_MAX)


class DemandeLien(BaseModel):
    duree_jours: int = Field(default=10, ge=1, le=R.DUREE_MAX_JOURS)


class DemandeCode(BaseModel):
    telephone: str = Field(min_length=6, max_length=24)
    indicatif: str = Field(default="226", max_length=5)


class DemandeVerification(BaseModel):
    telephone: str = Field(min_length=6, max_length=24)
    indicatif: str = Field(default="226", max_length=5)
    code: str = Field(min_length=6, max_length=6)
    nom: str = Field(min_length=2, max_length=80)


class DemandePiece(BaseModel):
    reference: str = Field(max_length=30)
    patient: str = Field(max_length=100)
    dossier: str = Field(default="", max_length=30)
    heure: str = Field(default="", max_length=8)
    regle: bool = True
    montant: Any = None
    part_assure: Any = None
    part_assureur: Any = None
    ppc: Any = None
    preneur: str = Field(default="", max_length=100)
    caissier: str = Field(default="", max_length=60)


class DemandeEtatJour(BaseModel):
    termine: bool


async def _envoyer_code_whatsapp(db, numero: str, code: str, objet: str = "Ressaisie des reçus") -> bool:
    """Code envoyé par la ligne WhatsApp de SAWALI (celle de Liluvine) : modèle « authentification » des Paramètres, sinon texte libre.
    Un numéro en liste noire ne reçoit rien. Appelée en ARRIÈRE-PLAN (règle 7)."""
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
                   "text": {"body": f"SAWALI — {objet} : votre code est {code}. Valable {R.DUREE_CODE_MIN} minutes. Ne le communiquez à personne."}})
    async with httpx.AsyncClient(timeout=10.0) as client:
        for corps in essais:
            try:
                if (await client.post(url, json=corps, headers=entetes)).status_code == 200:
                    return True
            except Exception as exc:  # noqa: BLE001
                logger.warning("[ressaisie] envoi du code WhatsApp : %s", type(exc).__name__)
    return False


def setup_ressaisie_recus_routes(*, db, api, get_current_user,
                                 envoyer_code: Optional[Callable[..., Awaitable[bool]]] = None,
                                 horloge: Optional[Callable[[], datetime]] = None) -> None:
    """Branche les routes. `envoyer_code` et `horloge` ne servent qu'aux tests (faux envoi WhatsApp, heure choisie)."""
    campagnes, pieces, codes, sessions, journal = db[COL_CAMPAGNES], db[COL_PIECES], db[COL_CODES], db[COL_SESSIONS], db[COL_JOURNAL]
    envoyer_code = envoyer_code or (lambda numero, code: _envoyer_code_whatsapp(db, numero, code))
    maintenant = horloge or (lambda: datetime.now(timezone.utc))
    demandes_ip: Dict[str, List[float]] = {}        # adresse IP → instants des demandes de code (15 dernières minutes)
    taches: set = set()                             # tâches d'arrière-plan gardées en vie jusqu'à leur fin
    etat_index = {"fait": False}

    # -------------------------------------------------------------------------------------------------------------------
    # Outils internes
    # -------------------------------------------------------------------------------------------------------------------
    def _secret() -> str:
        s = os.environ.get("JWT_SECRET") or ""
        if not s:
            raise HTTPException(status_code=503, detail="Ressaisie indisponible : secret des sessions absent sur le serveur")
        return s

    def _iso(d: Optional[datetime] = None) -> str:
        return (d or maintenant()).isoformat()

    def _en_fond(coroutine) -> None:
        tache = asyncio.create_task(coroutine)
        taches.add(tache)
        tache.add_done_callback(taches.discard)

    def _ip(request: Request) -> str:
        try:
            import ip_client
            return ip_client.ip_reelle(request) or "?"
        except Exception:  # noqa: BLE001
            return (request.client.host if request.client else "?") or "?"

    async def _index() -> None:
        """Index créés une fois (unicité d'une référence dans une campagne, recherches par jour)."""
        if etat_index["fait"]:
            return
        etat_index["fait"] = True
        try:
            await asyncio.gather(
                pieces.create_index([("campagne", 1), ("reference", 1)], unique=True),
                pieces.create_index([("campagne", 1), ("jour", 1)]),
                sessions.create_index([("empreinte", 1)]),
                codes.create_index([("campagne", 1), ("telephone", 1)]),
            )
        except Exception as exc:  # noqa: BLE001 — un index manquant ne bloque pas la saisie
            logger.warning("[ressaisie] index : %s", type(exc).__name__)

    async def _noter(evenement: str, ok: bool = True, **champs: Any) -> None:
        try:
            await journal.insert_one({"id": uuid.uuid4().hex, "evenement": evenement, "ok": ok, "le": _iso(), **champs})
        except Exception:  # noqa: BLE001 — le journal ne casse jamais une saisie
            pass

    async def admin(user: dict = Depends(get_current_user)) -> dict:
        if (user or {}).get("role") != "admin":
            raise HTTPException(status_code=403, detail="Réservé à l'administrateur")
        return user

    def _numeros(liste: List[str], indicatif: str) -> List[str]:
        import centre_formation as cf
        propres, refus = [], []
        for n in liste or []:
            p = cf.normaliser_whatsapp(n, indicatif)
            (propres if p else refus).append(p or str(n))
        if refus:
            raise HTTPException(status_code=422, detail=f"Numéro WhatsApp invalide : {', '.join(refus[:3])}")
        sortie = list(dict.fromkeys(propres))
        if not sortie:
            raise HTTPException(status_code=422, detail="Au moins un numéro WhatsApp autorisé est obligatoire")
        return sortie

    def _lien(c: Dict[str, Any]) -> str:
        return f"/ressaisie/{R.fabriquer_jeton(_secret(), c['id'], datetime.fromisoformat(c['expire_le']))}"

    async def _comptes_par_jour(cid: str) -> Dict[str, Dict[str, float]]:
        """Nombre de pièces et total par jour (une seule agrégation, jamais une lecture par jour)."""
        sortie: Dict[str, Dict[str, float]] = {}
        async for g in pieces.aggregate([{"$match": {"campagne": cid}},
                                         {"$group": {"_id": "$jour", "nombre": {"$sum": 1}, "montant": {"$sum": "$montant"}}}]):
            sortie[g["_id"]] = {"nombre": g["nombre"], "montant": g["montant"]}
        return sortie

    def _jours(c: Dict[str, Any], comptes: Dict[str, Dict[str, float]]) -> List[Dict[str, Any]]:
        termines = c.get("jours_termines") or {}
        sortie = []
        for j in c.get("jours") or []:
            n = int((comptes.get(j) or {}).get("nombre") or 0)
            etat = R.etat_jour(n, j in termines)
            sortie.append({"jour": j, "libelle": R.jour_fr(j), "nombre": n, "montant": (comptes.get(j) or {}).get("montant") or 0,
                           "etat": etat, "etat_libelle": R.LIBELLES_ETAT[etat], "termine_par": (termines.get(j) or {}).get("par", ""),
                           "termine_le": (termines.get(j) or {}).get("le", "")})
        return sortie

    def _resume(c: Dict[str, Any], jours: List[Dict[str, Any]], avec_lien: bool) -> Dict[str, Any]:
        expire = datetime.fromisoformat(c["expire_le"])
        return {"id": c["id"], "client": c["client"], "libelle": c.get("libelle", ""), "cree_le": c["cree_le"], "expire_le": c["expire_le"],
                "expire": expire < maintenant(), "revoque": bool(c.get("revoque")), "numeros": c.get("numeros") or [],
                "preneurs": c.get("preneurs") or [], "caissiers": c.get("caissiers") or [],
                "nb_jours": len(jours), "nb_termines": sum(1 for j in jours if j["etat"] == "termine"),
                "nb_en_cours": sum(1 for j in jours if j["etat"] == "en_cours"), "nb_pieces": sum(j["nombre"] for j in jours),
                "montant": sum(j["montant"] for j in jours), **({"lien": _lien(c)} if avec_lien else {})}

    def _piece_publique(p: Dict[str, Any]) -> Dict[str, Any]:
        return {k: v for k, v in p.items() if k not in ("_id", "campagne", "saisi_tel", "modifie_tel")}

    # ===================================================================================================================
    # Lot 635 — LOOIS (clé « SQL à distance » du propriétaire, comme les raccourcis de commandes)
    # ===================================================================================================================
    echecs_loois: Dict[str, List[float]] = {}

    def loois(request: Request) -> None:
        attendue = os.environ.get("LOOIS_SQL_DISTANT_CLE", "")
        if len(attendue) < 16:
            raise HTTPException(status_code=503, detail="Fonction non activée : saisissez LOOIS_SQL_DISTANT_CLE (16 caractères au moins) dans Render.")
        ip, t = _ip(request), time.monotonic()
        essais = [x for x in echecs_loois.get(ip, []) if t - x < 900]
        if len(essais) >= 10:
            raise HTTPException(status_code=429, detail="Trop d'essais de clé : réessayez dans 15 minutes.")
        recue = request.headers.get("X-Loois-Sql-Cle", "")
        if not recue or not hmac.compare_digest(recue.encode(), attendue.encode()):
            echecs_loois[ip] = essais + [t]
            raise HTTPException(status_code=401, detail="Clé SQL à distance refusée.")

    def _vue_loois(c: Dict[str, Any], nb_pieces: int = 0) -> Dict[str, Any]:
        return {"id": c["id"], "client": c["client"], "libelle": c.get("libelle", ""), "base": c.get("base", ""), "nb_jours": len(c.get("jours") or []),
                "nb_pieces": nb_pieces, "nb_numeros": len(c.get("numeros") or [])}

    @api.get("/loois-ressaisie/campagnes", tags=["Ressaisie des reçus"])
    async def campagnes_loois(request: Request):
        loois(request)
        liste, comptes = await asyncio.gather(
            campagnes.find({}, {"_id": 0}).sort("cree_le", -1).to_list(100),
            pieces.aggregate([{"$group": {"_id": "$campagne", "n": {"$sum": 1}}}]).to_list(1000))
        nb = {x["_id"]: x["n"] for x in comptes}
        return {"campagnes": [_vue_loois(c, nb.get(c["id"], 0)) for c in liste]}

    @api.post("/loois-ressaisie/jours", tags=["Ressaisie des reçus"])
    async def jours_loois(d: JoursLoois, request: Request):
        """Ajoute les jours à ressaisir. Une campagne créée ici n'a AUCUN numéro autorisé : personne ne peut saisir tant que
        l'administrateur ne les a pas ajoutés dans SAWALI."""
        loois(request)
        await _index()
        try:
            jours = sorted({date.fromisoformat(j).isoformat() for j in d.jours})
        except (TypeError, ValueError):
            raise HTTPException(status_code=422, detail="Jours attendus au format AAAA-MM-JJ.")
        if d.campagne_id:
            c = await _campagne(d.campagne_id)
            tous = sorted(set(c.get("jours") or []) | set(jours))
            if len(tous) > R.JOURS_MAX:
                raise HTTPException(status_code=422, detail=f"{R.JOURS_MAX} jours au plus par campagne")
            ajoutes = len(tous) - len(c.get("jours") or [])
            await campagnes.update_one({"id": c["id"]}, {"$set": {"jours": tous, "base": d.base.strip(), "base_k": d.base.strip().lower()}})
            c.update(jours=tous, base=d.base.strip())
        else:
            c = {"id": uuid.uuid4().hex[:16], "client": d.client.strip(), "libelle": "Jours sans facture envoyés par Loois", "jours": jours,
                 "base": d.base.strip(), "base_k": d.base.strip().lower(), "numeros": [], "preneurs": [], "caissiers": [], "jours_termines": {},
                 "revoque": False, "cree_le": _iso(), "cree_par": "Loois", "expire_le": _iso(maintenant() + timedelta(days=R.DUREE_MAX_JOURS))}
            await campagnes.insert_one(dict(c))
            ajoutes = len(jours)
        await _noter("jours_recus_de_loois", campagne=c["id"], par="Loois", jours=ajoutes)
        return {**_vue_loois(c), "ajoutes": ajoutes}

    @api.get("/loois-ressaisie/pieces", tags=["Ressaisie des reçus"])
    async def pieces_loois(request: Request, base: str, du: str, au: str):
        """Pièces ressaisies des campagnes de cette base, entre deux jours (lecture seule : rien n'est écrit chez le client)."""
        loois(request)
        ids = [c["id"] for c in await campagnes.find({"base_k": base.strip().lower()}, {"_id": 0, "id": 1}).to_list(100)]
        if not ids:
            return {"pieces": []}
        lignes = await pieces.find({"campagne": {"$in": ids}, "jour": {"$gte": du[:10], "$lte": au[:10]}}, {"_id": 0}).sort("date_heure", 1).to_list(20000)
        return {"pieces": [_piece_publique(p) for p in lignes]}

    # ===================================================================================================================
    # A. ADMINISTRATEUR
    # ===================================================================================================================
    @api.post("/admin/ressaisie-recus/campagnes")
    async def creer_campagne(d: DemandeCampagne, u: dict = Depends(admin)):
        await _index()
        jours, refus = R.lire_jours(d.jours)
        if refus:
            raise HTTPException(status_code=422, detail=f"Date illisible : {', '.join(refus[:3])} (attendu : 18/03/2026 ou « 18/03/2026 au 25/03/2026 »)")
        if not jours:
            raise HTTPException(status_code=422, detail="Indiquez au moins un jour à ressaisir")
        if len(jours) > R.JOURS_MAX:
            raise HTTPException(status_code=422, detail=f"{R.JOURS_MAX} jours au plus par campagne ({len(jours)} demandés)")
        c = {"id": uuid.uuid4().hex[:16], "client": d.client.strip(), "libelle": d.libelle.strip(), "jours": jours,
             "numeros": _numeros(d.numeros, d.indicatif), "preneurs": R.listes(d.preneurs), "caissiers": [x.upper() for x in R.listes(d.caissiers, 100)],
             "jours_termines": {}, "revoque": False, "cree_le": _iso(), "cree_par": u.get("email") or u.get("id") or "",
             "expire_le": _iso(maintenant() + timedelta(days=d.duree_jours))}
        await campagnes.insert_one(dict(c))
        await _noter("campagne_creee", campagne=c["id"], par=c["cree_par"], jours=len(jours))
        return _resume(c, _jours(c, {}), avec_lien=True)

    @api.get("/admin/ressaisie-recus/campagnes")
    async def lister_campagnes(u: dict = Depends(admin)):
        liste = await campagnes.find({}, {"_id": 0}).sort("cree_le", -1).to_list(200)
        # Comptes de toutes les campagnes lus EN PARALLÈLE (règle de parallélisation)
        comptes = await asyncio.gather(*[_comptes_par_jour(c["id"]) for c in liste])
        return {"campagnes": [_resume(c, _jours(c, k), avec_lien=True) for c, k in zip(liste, comptes)]}

    async def _campagne(cid: str) -> Dict[str, Any]:
        c = await campagnes.find_one({"id": cid}, {"_id": 0})
        if not c:
            raise HTTPException(status_code=404, detail="Campagne introuvable")
        return c

    @api.get("/admin/ressaisie-recus/campagnes/{cid}")
    async def detail_campagne(cid: str, u: dict = Depends(admin)):
        c, comptes, lignes = await asyncio.gather(
            _campagne(cid), _comptes_par_jour(cid),
            pieces.find({"campagne": cid}, {"_id": 0}).sort([("jour", 1), ("date_heure", 1), ("reference", 1)]).to_list(R.JOURS_MAX * R.PIECES_MAX_PAR_JOUR))
        jours = _jours(c, comptes)
        return {"campagne": _resume(c, jours, avec_lien=True), "jours": jours, "pieces": lignes, "totaux": R.totaux(lignes),
                "colonnes": [{"cle": k, "titre": t} for k, t in R.COLONNES]}

    @api.put("/admin/ressaisie-recus/campagnes/{cid}")
    async def modifier_campagne(cid: str, d: DemandeModification, u: dict = Depends(admin)):
        c = await _campagne(cid)
        maj: Dict[str, Any] = {}
        if d.numeros is not None:
            maj["numeros"] = _numeros(d.numeros, d.indicatif)
        if d.preneurs is not None:
            maj["preneurs"] = R.listes(d.preneurs)
        if d.caissiers is not None:
            maj["caissiers"] = [x.upper() for x in R.listes(d.caissiers, 100)]
        if d.jours_ajoutes.strip():
            ajoutes, refus = R.lire_jours(d.jours_ajoutes)
            if refus:
                raise HTTPException(status_code=422, detail=f"Date illisible : {', '.join(refus[:3])}")
            maj["jours"] = sorted(set(c.get("jours") or []) | set(ajoutes))
            if len(maj["jours"]) > R.JOURS_MAX:
                raise HTTPException(status_code=422, detail=f"{R.JOURS_MAX} jours au plus par campagne")
        if maj:
            await campagnes.update_one({"id": cid}, {"$set": maj})
            if "numeros" in maj:
                # Un numéro retiré perd tout de suite ses sessions ouvertes
                gardes = {R.cle_numero(n) for n in maj["numeros"]}
                async for s in sessions.find({"campagne": cid}, {"_id": 0, "id": 1, "telephone": 1}):
                    if R.cle_numero(s.get("telephone")) not in gardes:
                        await sessions.delete_one({"id": s["id"]})
            await _noter("campagne_modifiee", campagne=cid, par=u.get("email") or "", champs=sorted(maj))
        c = await _campagne(cid)
        return _resume(c, _jours(c, await _comptes_par_jour(cid)), avec_lien=True)

    @api.post("/admin/ressaisie-recus/campagnes/{cid}/lien")
    async def nouveau_lien(cid: str, d: DemandeLien, u: dict = Depends(admin)):
        """Prolonge la campagne : nouvelle échéance, donc NOUVEAU lien (l'ancien cesse de fonctionner) ; lève aussi une révocation."""
        await _campagne(cid)
        await campagnes.update_one({"id": cid}, {"$set": {"expire_le": _iso(maintenant() + timedelta(days=d.duree_jours)), "revoque": False}})
        await _noter("lien_renouvele", campagne=cid, par=u.get("email") or "")
        c = await _campagne(cid)
        return _resume(c, _jours(c, await _comptes_par_jour(cid)), avec_lien=True)

    @api.post("/admin/ressaisie-recus/campagnes/{cid}/revoquer")
    async def revoquer(cid: str, u: dict = Depends(admin)):
        await _campagne(cid)
        await asyncio.gather(campagnes.update_one({"id": cid}, {"$set": {"revoque": True}}), sessions.delete_many({"campagne": cid}))
        await _noter("campagne_revoquee", campagne=cid, par=u.get("email") or "")
        return {"revoque": True}

    @api.post("/admin/ressaisie-recus/campagnes/{cid}/jours/{jour}/rouvrir")
    async def rouvrir_jour(cid: str, jour: str, u: dict = Depends(admin)):
        await _campagne(cid)
        await campagnes.update_one({"id": cid}, {"$unset": {f"jours_termines.{jour}": ""}})
        await _noter("jour_rouvert", campagne=cid, jour=jour, par=u.get("email") or "")
        return {"rouvert": True}

    @api.get("/admin/ressaisie-recus/campagnes/{cid}/journal")
    async def lire_journal(cid: str, limite: int = 300, u: dict = Depends(admin)):
        lignes = await journal.find({"campagne": cid}, {"_id": 0}).sort("le", -1).to_list(max(1, min(limite, 1000)))
        return {"journal": lignes}

    # ===================================================================================================================
    # B. PUBLIC : celui qui reçoit le lien
    # ===================================================================================================================
    async def _depuis_jeton(jeton: str) -> Dict[str, Any]:
        """Campagne valide pour ce lien (signature, échéance, non révoquée) ; sinon 404 / 410 sans détail inutile."""
        cid, etat = R.lire_jeton(_secret(), jeton, maintenant())
        if etat == "invalide" or not cid:
            raise HTTPException(status_code=404, detail="Lien invalide")
        c = await campagnes.find_one({"id": cid}, {"_id": 0})
        if not c:
            raise HTTPException(status_code=404, detail="Lien invalide")
        # Le jeton porte SON échéance : un lien renouvelé rend l'ancien inutilisable
        if etat == "expire" or jeton.split(".")[1] != str(int(datetime.fromisoformat(c["expire_le"]).timestamp())):
            raise HTTPException(status_code=410, detail="Ce lien a expiré. Demandez un nouveau lien à l'expéditeur.")
        if c.get("revoque"):
            raise HTTPException(status_code=410, detail="Ce lien n'est plus actif.")
        return c

    def _telephone(saisie: str, indicatif: str) -> str:
        import centre_formation as cf
        t = cf.normaliser_whatsapp(saisie, indicatif)
        if not t:
            raise HTTPException(status_code=422, detail="Numéro WhatsApp invalide (8 chiffres suffisent au Burkina Faso)")
        return t

    @api.get("/public/ressaisie/{jeton}")
    async def infos(jeton: str):
        c = await _depuis_jeton(jeton)
        return {"client": c["client"], "libelle": c.get("libelle", ""), "expire_le": c["expire_le"], "nb_jours": len(c.get("jours") or []),
                "duree_code_min": R.DUREE_CODE_MIN, "delai_s": R.DELAI_RENVOI_S}

    @api.post("/public/ressaisie/{jeton}/code")
    async def demander_code(jeton: str, d: DemandeCode, request: Request):
        """Envoie un code WhatsApp au numéro saisi. Réponse IDENTIQUE que le numéro soit autorisé ou non."""
        c = await _depuis_jeton(jeton)
        telephone, ip, t = _telephone(d.telephone, d.indicatif), _ip(request), time.time()
        # Plafond par adresse IP : 15 demandes par quart d'heure
        recents = [x for x in demandes_ip.get(ip, []) if t - x < 900]
        if len(recents) >= 15:
            raise HTTPException(status_code=429, detail="Trop de demandes depuis cette connexion : réessayez dans 15 minutes")
        demandes_ip[ip] = recents + [t]
        # Délai de 60 s et plafond de 10 codes par heure pour un même numéro
        dernier = await codes.find({"campagne": c["id"], "telephone": telephone}, {"_id": 0, "cree_ts": 1}).sort("cree_ts", -1).to_list(10)
        if dernier and t - dernier[0]["cree_ts"] < R.DELAI_RENVOI_S:
            raise HTTPException(status_code=429, detail=f"Patientez {R.DELAI_RENVOI_S} secondes avant de redemander un code")
        if len([x for x in dernier if t - x["cree_ts"] < 3600]) >= 10:
            raise HTTPException(status_code=429, detail="Trop de demandes pour ce numéro : réessayez dans 1 heure")
        reponse = {"envoye": True, "duree_min": R.DUREE_CODE_MIN, "delai_s": R.DELAI_RENVOI_S, "telephone_masque": R.masquer_numero(telephone)}
        autorise = R.numero_autorise(telephone, c.get("numeros") or [])
        code = f"{secrets.randbelow(1_000_000):06d}"
        cid_code = uuid.uuid4().hex
        # Le code est enregistré AVANT l'envoi ; pour un numéro non autorisé, une fiche SANS empreinte garde seulement le délai (même réponse)
        await codes.insert_one({"id": cid_code, "campagne": c["id"], "telephone": telephone, "cree_ts": t, "expire_ts": t + R.DUREE_CODE_MIN * 60,
                                "essais": 0, "utilise": not autorise,
                                "empreinte": R.empreinte_code(_secret(), c["id"], telephone, code) if autorise else ""})
        if not autorise:
            await _noter("code_refuse_numero_non_autorise", ok=False, campagne=c["id"], ip=ip, telephone=telephone)
            return reponse

        async def _envoi() -> None:
            try:
                ok = bool(await envoyer_code(telephone, code))
            except Exception:  # noqa: BLE001 — jamais d'exception perdue dans une tâche de fond
                ok = False
            if not ok:
                await codes.update_one({"id": cid_code}, {"$set": {"utilise": True}})          # code annulé : il n'est jamais arrivé
            await _noter("code_envoye" if ok else "code_echec_envoi", ok=ok, campagne=c["id"], ip=ip, telephone=telephone)

        _en_fond(_envoi())                                   # règle 7 : l'appel à WhatsApp ne fait pas attendre la page
        return reponse

    @api.post("/public/ressaisie/{jeton}/verification")
    async def verifier_code(jeton: str, d: DemandeVerification, request: Request):
        """Vérifie le code ; ouvre une session de saisie (4 heures)."""
        c = await _depuis_jeton(jeton)
        telephone, ip, t = _telephone(d.telephone, d.indicatif), _ip(request), time.time()
        message = "Code incorrect ou expiré"
        fiche = (await codes.find({"campagne": c["id"], "telephone": telephone, "utilise": False}, {"_id": 0}).sort("cree_ts", -1).to_list(1) or [None])[0]
        if not fiche or fiche["expire_ts"] < t or fiche.get("essais", 0) >= R.ESSAIS_MAX or not R.numero_autorise(telephone, c.get("numeros") or []):
            await _noter("code_refuse", ok=False, campagne=c["id"], ip=ip, telephone=telephone)
            raise HTTPException(status_code=401, detail=message)
        if not secrets.compare_digest(fiche["empreinte"], R.empreinte_code(_secret(), c["id"], telephone, d.code.strip())):
            await codes.update_one({"id": fiche["id"]}, {"$inc": {"essais": 1}})
            await _noter("code_refuse", ok=False, campagne=c["id"], ip=ip, telephone=telephone)
            raise HTTPException(status_code=401, detail=message)
        jeton_session, nom = secrets.token_urlsafe(32), " ".join(d.nom.split())[:80]
        await asyncio.gather(
            codes.update_one({"id": fiche["id"]}, {"$set": {"utilise": True}}),
            sessions.insert_one({"id": uuid.uuid4().hex, "empreinte": R.empreinte_session(jeton_session), "campagne": c["id"], "telephone": telephone,
                                 "nom": nom, "ip": ip, "cree_le": _iso(), "expire_ts": t + R.DUREE_SESSION_MIN * 60}))
        await _noter("connexion", campagne=c["id"], ip=ip, telephone=telephone, nom=nom)
        return {"session": jeton_session, "duree_min": R.DUREE_SESSION_MIN, "nom": nom}

    async def _session(request: Request, c: Dict[str, Any]) -> Dict[str, Any]:
        """Session ouverte par le code, liée à CETTE campagne ; le numéro doit TOUJOURS être autorisé (contrôlé à chaque appel)."""
        jeton = (request.headers.get("x-ressaisie-session") or "").strip()
        s = await sessions.find_one({"empreinte": R.empreinte_session(jeton), "campagne": c["id"]}, {"_id": 0}) if jeton else None
        if not s or s["expire_ts"] < time.time() or not R.numero_autorise(s["telephone"], c.get("numeros") or []):
            raise HTTPException(status_code=401, detail="Session expirée : redemandez un code")
        return s

    def _jour_de(c: Dict[str, Any], jour: str, pour_ecrire: bool) -> None:
        if jour not in (c.get("jours") or []):
            raise HTTPException(status_code=404, detail="Ce jour ne fait pas partie des jours à ressaisir")
        if pour_ecrire and jour in (c.get("jours_termines") or {}):
            raise HTTPException(status_code=409, detail="Ce jour est déclaré terminé : il n'accepte plus de saisie (l'administrateur peut le rouvrir)")

    @api.get("/public/ressaisie/{jeton}/jours")
    async def jours_a_saisir(jeton: str, request: Request):
        c = await _depuis_jeton(jeton)
        s, comptes = await asyncio.gather(_session(request, c), _comptes_par_jour(c["id"]))
        jours = _jours(c, comptes)
        return {"client": c["client"], "libelle": c.get("libelle", ""), "nom": s["nom"], "jours": jours,
                "preneurs": c.get("preneurs") or [], "caissiers": c.get("caissiers") or [],
                "nb_termines": sum(1 for j in jours if j["etat"] == "termine"), "nb_pieces": sum(j["nombre"] for j in jours)}

    @api.get("/public/ressaisie/{jeton}/jours/{jour}")
    async def pieces_du_jour(jeton: str, jour: str, request: Request):
        c = await _depuis_jeton(jeton)
        _jour_de(c, jour, pour_ecrire=False)
        s, lignes = await asyncio.gather(
            _session(request, c),
            pieces.find({"campagne": c["id"], "jour": jour}, {"_id": 0}).sort([("date_heure", 1), ("reference", 1)]).to_list(R.PIECES_MAX_PAR_JOUR))
        return {"jour": jour, "libelle": R.jour_fr(jour), "termine": jour in (c.get("jours_termines") or {}),
                "pieces": [_piece_publique(p) for p in lignes], "totaux": R.totaux(lignes)}

    @api.post("/public/ressaisie/{jeton}/jours/{jour}/pieces")
    async def ajouter_piece(jeton: str, jour: str, d: DemandePiece, request: Request):
        c = await _depuis_jeton(jeton)
        s = await _session(request, c)
        _jour_de(c, jour, pour_ecrire=True)
        await _index()
        piece, erreurs = R.controler_piece(d.model_dump(), jour)
        if erreurs:
            raise HTTPException(status_code=422, detail=" ".join(erreurs))
        # Deux lectures indépendantes ensemble : la référence existe-t-elle déjà ? le jour est-il plein ?
        existante, nombre = await asyncio.gather(pieces.find_one({"campagne": c["id"], "reference": piece["reference"]}, {"_id": 0, "jour": 1}),
                                                 pieces.count_documents({"campagne": c["id"], "jour": jour}))
        if existante:
            raise HTTPException(status_code=409, detail=f"La référence {piece['reference']} est déjà saisie (jour du {R.jour_fr(existante['jour'])}).")
        if nombre >= R.PIECES_MAX_PAR_JOUR:
            raise HTTPException(status_code=409, detail=f"{R.PIECES_MAX_PAR_JOUR} pièces au plus par jour")
        fiche = {**piece, "id": uuid.uuid4().hex, "campagne": c["id"], "saisi_par": s["nom"], "saisi_tel": s["telephone"], "saisi_le": _iso()}
        try:
            await pieces.insert_one(dict(fiche))
        except Exception as exc:  # noqa: BLE001 — index unique : deux personnes ont saisi la même référence au même instant
            if "duplicate" in str(exc).lower() or "E11000" in str(exc):
                raise HTTPException(status_code=409, detail=f"La référence {piece['reference']} vient d'être saisie par quelqu'un d'autre.")
            raise
        await _noter("piece_ajoutee", campagne=c["id"], jour=jour, reference=piece["reference"], telephone=s["telephone"], nom=s["nom"])
        return _piece_publique(fiche)

    @api.put("/public/ressaisie/{jeton}/pieces/{pid}")
    async def modifier_piece(jeton: str, pid: str, d: DemandePiece, request: Request):
        c = await _depuis_jeton(jeton)
        s = await _session(request, c)
        ancienne = await pieces.find_one({"campagne": c["id"], "id": pid}, {"_id": 0})
        if not ancienne:
            raise HTTPException(status_code=404, detail="Pièce introuvable")
        _jour_de(c, ancienne["jour"], pour_ecrire=True)
        piece, erreurs = R.controler_piece(d.model_dump(), ancienne["jour"])
        if erreurs:
            raise HTTPException(status_code=422, detail=" ".join(erreurs))
        if piece["reference"] != ancienne["reference"] and await pieces.find_one({"campagne": c["id"], "reference": piece["reference"]}, {"_id": 0, "id": 1}):
            raise HTTPException(status_code=409, detail=f"La référence {piece['reference']} est déjà saisie.")
        await pieces.update_one({"campagne": c["id"], "id": pid}, {"$set": {**piece, "modifie_par": s["nom"], "modifie_tel": s["telephone"], "modifie_le": _iso()}})
        await _noter("piece_modifiee", campagne=c["id"], jour=ancienne["jour"], reference=piece["reference"], telephone=s["telephone"], nom=s["nom"])
        return _piece_publique({**ancienne, **piece, "modifie_par": s["nom"], "modifie_le": _iso()})

    @api.delete("/public/ressaisie/{jeton}/pieces/{pid}")
    async def supprimer_piece(jeton: str, pid: str, request: Request):
        c = await _depuis_jeton(jeton)
        s = await _session(request, c)
        ancienne = await pieces.find_one({"campagne": c["id"], "id": pid}, {"_id": 0})
        if not ancienne:
            raise HTTPException(status_code=404, detail="Pièce introuvable")
        _jour_de(c, ancienne["jour"], pour_ecrire=True)
        await pieces.delete_one({"campagne": c["id"], "id": pid})
        # La pièce supprimée reste lisible dans le journal (référence, patient, montant) : aucune disparition silencieuse
        await _noter("piece_supprimee", campagne=c["id"], jour=ancienne["jour"], reference=ancienne["reference"], patient=ancienne.get("patient", ""),
                     montant=ancienne.get("montant", 0), telephone=s["telephone"], nom=s["nom"])
        return {"supprime": True}

    @api.post("/public/ressaisie/{jeton}/jours/{jour}/etat")
    async def etat_du_jour(jeton: str, jour: str, d: DemandeEtatJour, request: Request):
        """« Terminé » : le jour n'accepte plus de saisie. Celui qui saisit peut l'annuler tant qu'il est connecté."""
        c = await _depuis_jeton(jeton)
        s = await _session(request, c)
        _jour_de(c, jour, pour_ecrire=False)
        if d.termine:
            await campagnes.update_one({"id": c["id"]}, {"$set": {f"jours_termines.{jour}": {"par": s["nom"], "le": _iso()}}})
        else:
            await campagnes.update_one({"id": c["id"]}, {"$unset": {f"jours_termines.{jour}": ""}})
        await _noter("jour_termine" if d.termine else "jour_rouvert", campagne=c["id"], jour=jour, telephone=s["telephone"], nom=s["nom"])
        return {"termine": d.termine}
