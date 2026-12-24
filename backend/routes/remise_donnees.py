# routes/remise_donnees.py — Lot 596 : REMISE DES DONNÉES d'un client Aizenta, Biolog ou e-Kol (logique pure : backend/remise_donnees.py).
#
#   ADMINISTRATEUR  /api/admin/remise-donnees/…   : plateforme → client → table → colonnes → fichiers Excel / JSON conservés, ZIP,
#                                                   liens signés (10 jours au plus), numéros autorisés, messages WhatsApp, journal, blocages.
#   PUBLIC          /api/public/remise/{jeton}/…  : celui qui reçoit le lien saisit son numéro WhatsApp, reçoit un code, ouvre une
#                                                   session d'une heure et télécharge les fichiers partagés.
#
# Pour un développeur WinDev : la LISTE des tables et leurs colonnes viennent des structures publiées par l'« Explorateur de schéma »
# de Loois (backend/loois_schemas, lot 597). Les DONNÉES viennent des tables que Loois synchronise vers SAWALI (une collection MongoDB
# par plateforme, client et table : « hf_biolog_CMC_Patient ») ; une table pas encore remontée se demande d'un clic (ajoutée à la liste
# de synchro du client). Rien n'est lu ni écrit chez le client par ce module.
#
# Sécurité (règle 21) :
#   - administration réservée à l'administrateur de SAWALI ;
#   - lien SIGNÉ, expirable, révocable ; numéros autorisés OBLIGATOIRES ; code WhatsApp (jamais gardé en clair, 5 minutes, 5 essais) ;
#     réponse identique que le numéro soit autorisé ou non ; blocage d'adresses IP et de numéros ;
#   - mots de passe et clés techniques jamais exportables ; les fichiers ne sont JAMAIS servis par l'adresse publique /api/files ;
#   - journal de chaque accès, code, téléchargement et action d'administration.
from __future__ import annotations

import asyncio
import hashlib
import io
import logging
import os
import re
import secrets
import time
import uuid
import zipfile
from datetime import datetime, timedelta, timezone
from typing import Any, Awaitable, Callable, Dict, List, Optional
from urllib.parse import quote

from fastapi import Depends, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field

import remise_donnees as R
from routes.loois_synchro import (MAX_TABLES_CONFIG, SITE_DEFAUT, charger_schema, cle_mongo, code_site, colonnes_binaires,
                                  config_effective, nettoyer_config, nom_collection, normaliser, table_reference)

logger = logging.getLogger("sawali.remise_donnees")

DOSSIER_STOCKAGE = "remise-donnees"          # préfixe R2 refusé par l'adresse publique /api/files (p20)
TAILLE_MORCEAU = 4 * 1024 * 1024             # sans R2 : fichier découpé en morceaux dans MongoDB
ARCHIVE_OCTETS_MAX = 200 * 1024 * 1024       # taille totale d'une archive ZIP (mémoire du serveur)
DUREE_CODE_MIN = 5
DELAI_RENVOI_S = 60
MAX_ESSAIS = 5
DUREE_SESSION_MIN = 60
LIBELLES_PLATEFORMES = dict(R.PLATEFORMES)


# ---------------------------------------------------------------------------------------------------------------------------
# Modèles au NIVEAU DU MODULE (FastAPI ne retrouve pas ceux déclarés dans une fonction : 422)
# ---------------------------------------------------------------------------------------------------------------------------
class DemandeExport(BaseModel):
    plateforme: str = Field(max_length=12)
    site: str = Field(max_length=60)
    table: str = Field(max_length=120)
    colonnes: List[str] = Field(min_length=1, max_length=400)
    formats: List[str] = Field(min_length=1, max_length=2)
    forcer: bool = False                     # recréer même si un fichier identique existe déjà


class DemandeSynchro(BaseModel):
    plateforme: str = Field(max_length=12)
    site: str = Field(min_length=1, max_length=60)
    table: str = Field(min_length=1, max_length=120)


class DemandeIds(BaseModel):
    ids: List[str] = Field(min_length=1, max_length=200)


class DemandePartage(BaseModel):
    fichiers: List[str] = Field(min_length=1, max_length=100)
    numeros: List[str] = Field(min_length=1, max_length=R.NUMEROS_MAX)
    indicatif: str = Field(default="226", max_length=5)
    jours: int = Field(default=R.DUREE_MAX_JOURS, ge=1, le=R.DUREE_MAX_JOURS)
    libelle: str = Field(default="", max_length=120)


class DemandeAjout(BaseModel):
    fichiers: List[str] = Field(min_length=1, max_length=100)


class DemandeNumeros(BaseModel):
    numeros: List[str] = Field(min_length=1, max_length=R.NUMEROS_MAX)
    indicatif: str = Field(default="226", max_length=5)
    modele_message: Optional[str] = Field(default=None, max_length=R.MESSAGE_MAX)


class DemandeMessage(BaseModel):
    partage: str = Field(max_length=40)
    numeros: List[str] = Field(min_length=1, max_length=R.NUMEROS_MAX)
    texte: str = Field(default="", max_length=R.MESSAGE_MAX)


class DemandeBlocage(BaseModel):
    nature: str = Field(pattern="^(ip|numero)$")
    valeur: str = Field(min_length=3, max_length=64)
    motif: str = Field(default="", max_length=200)


class DemandeCode(BaseModel):
    telephone: str = Field(min_length=6, max_length=24)
    indicatif: str = Field(default="226", max_length=5)


class DemandeVerification(BaseModel):
    telephone: str = Field(min_length=6, max_length=24)
    indicatif: str = Field(default="226", max_length=5)
    code: str = Field(min_length=6, max_length=6)
    nom: str = Field(default="", max_length=80)


def _sha256(octets: bytes) -> str:
    return hashlib.sha256(octets).hexdigest()


def setup_remise_donnees_routes(*, db, api, get_current_user, wa_send_text=None, wa_send_template=None,
                                envoyer_code: Optional[Callable[..., Awaitable[bool]]] = None,
                                horloge: Optional[Callable[[], datetime]] = None) -> None:
    """Branche les routes. `envoyer_code` et `horloge` ne servent qu'aux tests (faux envoi WhatsApp, heure choisie)."""
    fichiers, morceaux, partages = db.remise_fichiers, db.remise_morceaux, db.remise_partages
    messages, codes, sessions = db.remise_messages, db.remise_codes, db.remise_sessions
    journal, blocages = db.remise_journal, db.remise_blocages
    selections = db.remise_selections               # colonnes du dernier export, par plateforme / client / table

    if envoyer_code is None:
        from routes.ressaisie_recus import _envoyer_code_whatsapp

        async def envoyer_code(numero: str, code: str) -> bool:  # noqa: F811
            return await _envoyer_code_whatsapp(db, numero, code, objet="Téléchargement de données")

    maintenant = horloge or (lambda: datetime.now(timezone.utc))
    demandes: Dict[str, List[float]] = {}           # limites anti-abus (mémoire du serveur) : clé → instants
    taches: set = set()                             # tâches d'arrière-plan gardées en vie
    verrou_export = asyncio.Semaphore(1)            # un seul gros fichier construit à la fois (mémoire)
    etat_index = {"fait": False}

    # -------------------------------------------------------------------------------------------------------------------
    # Outils internes
    # -------------------------------------------------------------------------------------------------------------------
    def _secret() -> str:
        s = os.environ.get("JWT_SECRET") or ""
        if not s:
            raise HTTPException(status_code=503, detail="Remise indisponible : secret des sessions absent sur le serveur")
        return s

    def _iso(d: Optional[datetime] = None) -> str:
        return (d or maintenant()).isoformat()

    def _passe(texte: Optional[str]) -> bool:
        try:
            return datetime.fromisoformat(str(texte)) < maintenant()
        except (ValueError, TypeError):
            return True

    def _en_fond(coroutine) -> None:
        tache = asyncio.create_task(coroutine)
        taches.add(tache)
        tache.add_done_callback(taches.discard)

    def _ip(request: Request) -> str:
        import ip_client
        return ip_client.ip_reelle(request) or "?"

    def _trop(cle: str, maxi: int, duree_s: int) -> bool:
        """Vrai si la limite est atteinte ; sinon note cet essai."""
        t = time.monotonic()
        liste = [x for x in demandes.get(cle, []) if t - x < duree_s]
        if len(liste) >= maxi:
            demandes[cle] = liste
            return True
        demandes[cle] = liste + [t]
        if len(demandes) > 5000:
            demandes.clear()
        return False

    async def _index() -> None:
        """Index créés une fois (règle 7)."""
        if etat_index["fait"]:
            return
        etat_index["fait"] = True
        try:
            await asyncio.gather(
                fichiers.create_index([("cree_le", -1)]), morceaux.create_index([("fichier", 1), ("n", 1)]),
                partages.create_index([("id", 1)]), messages.create_index([("cree_le", -1)]),
                journal.create_index([("le", -1)]), sessions.create_index([("empreinte", 1)]),
                codes.create_index([("partage", 1), ("telephone", 1)]))
        except Exception as exc:  # noqa: BLE001 — un index manquant ne bloque rien
            logger.warning("[remise] index : %s", type(exc).__name__)

    async def _noter(evenement: str, ok: bool = True, **champs: Any) -> None:
        try:
            await journal.insert_one({"id": uuid.uuid4().hex, "evenement": evenement, "ok": ok, "le": _iso(), **champs})
        except Exception:  # noqa: BLE001 — le journal ne casse jamais une action
            pass

    async def admin(user: dict = Depends(get_current_user)) -> dict:
        if (user or {}).get("role") != "admin":
            raise HTTPException(status_code=403, detail="Réservé à l'administrateur")
        return user

    def _qui(user: Dict[str, Any]) -> str:
        return str(user.get("name") or user.get("email") or user.get("id") or "administrateur")[:80]

    def _numeros(liste: List[str], indicatif: str) -> List[str]:
        import centre_formation as cf
        propres, refus = [], []
        for n in liste or []:
            if not str(n).strip():
                continue
            p = cf.normaliser_whatsapp(n, indicatif)
            (propres if p else refus).append(p or str(n))
        if refus:
            raise HTTPException(status_code=422, detail=f"Numéro WhatsApp invalide : {', '.join(refus[:3])}")
        sortie = list(dict.fromkeys(propres))
        if not sortie:
            raise HTTPException(status_code=422, detail="Au moins un numéro WhatsApp autorisé est obligatoire")
        return sortie

    def _url_site() -> str:
        return (os.environ.get("FRONTEND_PUBLIC_URL") or "https://sawalismartsystems.com").rstrip("/")

    def _lien(p: Dict[str, Any]) -> str:
        """Chemin du lien (le navigateur y ajoute l'adresse du site) : refabriqué, rien n'est gardé en clair."""
        return f"/remise/{R.fabriquer_jeton(_secret(), p['id'], datetime.fromisoformat(p['expire_le']))}"

    async def _noms_clients() -> Dict[str, str]:
        """Code client Loois → nom lisible."""
        sortie: Dict[str, str] = {}
        async for c in db.loois_cles_clients.find({}, {"_id": 0, "code": 1, "client_nom": 1, "libelle": 1}):
            sortie[code_site(c.get("code"))] = c.get("client_nom") or c.get("libelle") or c.get("code") or ""
        return sortie

    def _reference(plateforme: str, table: str) -> Dict[str, Any]:
        """Table de la structure publiée par l'Explorateur de schéma de Loois."""
        if plateforme not in LIBELLES_PLATEFORMES:
            raise HTTPException(status_code=422, detail="Plateforme inconnue")
        ref = table_reference(plateforme, table)
        if not ref:
            raise HTTPException(status_code=404, detail="Table absente du schéma de cette plateforme")
        return ref

    async def _synchronisee(plateforme: str, site: str, table: str) -> Optional[Dict[str, Any]]:
        """Fiche de la table remontée par le client (None si elle ne l'a pas encore été)."""
        async for e in db.loois_synchro_tables.find({"application": plateforme, "site": site}, {"_id": 0}):
            if normaliser(e.get("table") or "") == normaliser(table) and int(e.get("nb_documents") or 0) > 0:
                return e
        return None

    async def _config(plateforme: str, site: str) -> Dict[str, Any]:
        """Liste de synchro appliquée à ce client (la sienne, sinon celle de l'application, sinon celle d'origine)."""
        defaut, surcharge = await asyncio.gather(
            db.loois_synchro_config.find_one({"application": plateforme, "site": SITE_DEFAUT}, {"_id": 0}),
            db.loois_synchro_config.find_one({"application": plateforme, "site": site}, {"_id": 0}))
        return config_effective(plateforme, defaut, surcharge)

    async def _colonnes_table(plateforme: str, site: str, ref: Dict[str, Any], fiche: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Colonnes exportables : celles du SCHÉMA (sans secrets ni binaires), plus celles que le client aurait en plus."""
        binaires = {cle_mongo(c) for c in colonnes_binaires(ref.get("colonnes", []))}
        lignes = [{cle_mongo(c["nom"]): None for c in ref.get("colonnes", [])}]
        if fiche:
            col = db[nom_collection(plateforme, site, fiche["table"])]
            debut, fin = await asyncio.gather(col.find({}, {"_id": 0}).limit(200).to_list(200),
                                              col.find({}, {"_id": 0}).sort("_hf_cle", -1).limit(100).to_list(100))
            lignes += debut + fin
        return R.colonnes_de_lignes(lignes, binaires)

    # ---- Stockage des fichiers : R2 si configuré, sinon morceaux dans MongoDB -----------------------------------------
    async def _ranger(fid: str, site: str, extension: str, octets: bytes, mime: str) -> Dict[str, str]:
        import storage
        if storage.storage_available():
            try:
                cle = await asyncio.to_thread(storage.upload_bytes, f"{DOSSIER_STOCKAGE}/{site}/{fid}.{extension}", octets, mime)
                return {"stockage": "r2", "cle": cle}
            except Exception as exc:  # noqa: BLE001 — R2 en panne : on garde le fichier dans MongoDB
                logger.warning("[remise] R2 : %s", type(exc).__name__)
        for n in range(max(1, (len(octets) + TAILLE_MORCEAU - 1) // TAILLE_MORCEAU)):
            await morceaux.insert_one({"fichier": fid, "n": n, "data": octets[n * TAILLE_MORCEAU:(n + 1) * TAILLE_MORCEAU]})
        return {"stockage": "mongo", "cle": fid}

    async def _lire(f: Dict[str, Any]) -> Optional[bytes]:
        if f.get("stockage") == "r2":
            import storage
            try:
                donnees, _ = await asyncio.to_thread(storage.fetch_bytes, f["cle"])
                return donnees
            except Exception:  # noqa: BLE001
                return None
        liste = await morceaux.find({"fichier": f["cle"]}, {"_id": 0}).sort("n", 1).to_list(1000)
        return b"".join(bytes(m["data"]) for m in liste) if liste else None

    async def _effacer(f: Dict[str, Any]) -> None:
        if f.get("stockage") == "r2":
            import storage
            try:
                await asyncio.to_thread(storage.delete_bytes, f["cle"], False)
            except Exception as exc:  # noqa: BLE001
                logger.warning("[remise] effacement R2 : %s", type(exc).__name__)
        else:
            await morceaux.delete_many({"fichier": f["cle"]})

    def _reponse(octets: bytes, f: Dict[str, Any]) -> Response:
        mime = R.FORMATS.get(f["format"], ("", "application/octet-stream"))[1]
        return Response(content=octets, media_type=mime, headers={
            "Content-Disposition": f"attachment; filename=\"fichier.{f['format']}\"; filename*=UTF-8''{quote(f['nom'])}",
            "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})

    def _publique(f: Dict[str, Any]) -> Dict[str, Any]:
        return {k: f.get(k) for k in ("id", "plateforme", "site", "client_nom", "table", "format", "nom", "taille", "taille_lisible",
                                      "nb_lignes", "colonnes", "cree_le", "sha256", "nature")}

    async def _etat_partages() -> Dict[str, Dict[str, Any]]:
        """Par fichier : date du dernier partage et nombre de partages (une seule lecture)."""
        etat: Dict[str, Dict[str, Any]] = {}
        async for p in partages.find({}, {"_id": 0, "fichiers": 1, "cree_le": 1}):
            for fid in p.get("fichiers", []):
                e = etat.setdefault(fid, {"partage_le": "", "nb_partages": 0})
                e["nb_partages"] += 1
                e["partage_le"] = max(e["partage_le"], p.get("cree_le", ""))
        return etat

    async def _liste_blocages() -> List[Dict[str, Any]]:
        return await blocages.find({}, {"_id": 0}).sort("cree_le", -1).to_list(2000)

    async def _conserver(plateforme: str, site: str, client_nom: str, table: str, fmt: str, colonnes: List[str], octets: bytes,
                         nb_lignes: int, libelle_nom: str, table_nom: str, user: dict, nature: str = "donnees") -> Dict[str, Any]:
        """Range le fichier, enregistre sa fiche et le note au journal."""
        fid = uuid.uuid4().hex
        rangement = await _ranger(fid, site, fmt, octets, R.FORMATS[fmt][1])
        fiche = {"id": fid, "plateforme": plateforme, "site": site, "client_nom": client_nom, "table": table, "format": fmt, "nature": nature,
                 "colonnes": colonnes, "nom": R.nom_fichier(libelle_nom, site, table_nom, fmt, maintenant()),
                 "taille": len(octets), "taille_lisible": R.taille_lisible(len(octets)), "nb_lignes": nb_lignes,
                 "sha256": _sha256(octets), "cree_le": _iso(), "cree_par": _qui(user), **rangement}
        await fichiers.insert_one(dict(fiche))
        await _noter("export_cree", plateforme=plateforme, site=site, nom_declare=_qui(user), nom_fichier=fiche["nom"],
                     fichier=fid, taille=fiche["taille"], format=fmt)
        return _publique(fiche)

    async def _memoriser(plateforme: str, site: str, table: str, colonnes: List[str], user: dict) -> None:
        """Lot 599 — retient les colonnes exportées, pour les recocher à la prochaine sélection de la même table."""
        cle = {"plateforme": plateforme, "site": site, "table": normaliser(table)}
        await selections.update_one(cle, {"$set": {**cle, "colonnes": colonnes, "le": _iso(), "par": _qui(user)}}, upsert=True)

    # -------------------------------------------------------------------------------------------------------------------
    # A. ADMINISTRATION
    # -------------------------------------------------------------------------------------------------------------------
    @api.get("/admin/remise-donnees/options", tags=["Remise des données"])
    async def options(user: dict = Depends(admin)):
        """Par plateforme : les tables du schéma, les clients connus et, par client, l'état de chaque table (remontée, demandée, exportée)."""
        await _index()
        synchro, noms, cles, configs, docs, etat = await asyncio.gather(
            db.loois_synchro_tables.find({}, {"_id": 0, "application": 1, "site": 1, "table": 1, "nb_documents": 1, "derniere_synchro": 1}).to_list(20000),
            _noms_clients(),
            db.loois_cles_clients.find({"actif": True}, {"_id": 0, "code": 1, "applications": 1}).to_list(2000),
            db.loois_synchro_config.find({}, {"_id": 0, "application": 1, "site": 1, "actif": 1, "tables": 1}).to_list(2000),
            fichiers.find({"supprime": {"$ne": True}}, {"_id": 0, "id": 1, "plateforme": 1, "site": 1, "table": 1, "cree_le": 1, "format": 1, "nature": 1}).to_list(5000),
            _etat_partages())
        defauts = {c["application"]: c for c in configs if c.get("site") == SITE_DEFAUT}
        surcharges = {(c["application"], c["site"]): c for c in configs if c.get("site") != SITE_DEFAUT}
        plateformes = []
        for code, libelle in R.PLATEFORMES:
            tables = sorted(({"table": t["nom"], "colonnes": len(t.get("colonnes", []))} for t in charger_schema(code).get("tables", [])),
                            key=lambda t: t["table"].lower())
            exact = {normaliser(t["table"]): t["table"] for t in tables}
            sites = {code_site(c.get("code")) for c in cles if not c.get("applications") or code in c["applications"]}
            sites |= {t["site"] for t in synchro if t.get("application") == code} | {s for (a, s) in surcharges if a == code}
            avec_cle = {code_site(c.get("code")) for c in cles}
            clients = []
            for site in sites - {"", None, SITE_DEFAUT}:
                infos: Dict[str, Dict[str, Any]] = {}

                def fiche_de(nom: str) -> Optional[Dict[str, Any]]:
                    reel = exact.get(normaliser(nom or ""))
                    if not reel:
                        return None
                    return infos.setdefault(reel, {"lignes": 0, "synchro_le": "", "demandee": False, "exports": 0, "exporte_le": "",
                                                   "formats": [], "partage_le": "", "nb_partages": 0})

                config = config_effective(code, defauts.get(code), surcharges.get((code, site)))
                for t in (config.get("tables") or []) if config.get("actif") else []:
                    i = fiche_de(t.get("nom"))
                    if i:
                        i["demandee"] = True
                for t in synchro:
                    if t.get("application") == code and t.get("site") == site and int(t.get("nb_documents") or 0) > 0:
                        i = fiche_de(t["table"])
                        if i:
                            i["lignes"], i["synchro_le"] = int(t["nb_documents"]), t.get("derniere_synchro") or ""
                for f in docs:
                    if (f["plateforme"], f["site"]) == (code, site) and f.get("nature") != "structure":
                        i = fiche_de(f["table"])
                        if i:
                            i["exports"] += 1
                            i["exporte_le"] = max(i["exporte_le"], f["cree_le"])
                            i["formats"] = sorted(set(i["formats"]) | {f["format"]})
                            if f["id"] in etat:
                                i["partage_le"] = max(i["partage_le"], etat[f["id"]]["partage_le"])
                                i["nb_partages"] += etat[f["id"]]["nb_partages"]
                clients.append({"site": site, "nom": noms.get(site) or site, "avec_cle": site in avec_cle, "tables": infos})
            plateformes.append({"code": code, "libelle": libelle, "tables": tables, "clients": sorted(clients, key=lambda c: c["nom"].lower())})
        return {"plateformes": plateformes, "formats": [{"code": k, "libelle": v[0]} for k, v in R.FORMATS.items()], "duree_max_jours": R.DUREE_MAX_JOURS}

    @api.get("/admin/remise-donnees/colonnes", tags=["Remise des données"])
    async def colonnes(plateforme: str, site: str, table: str, user: dict = Depends(admin)):
        ref = _reference(plateforme, table)
        fiche, config, choix = await asyncio.gather(
            _synchronisee(plateforme, site, ref["nom"]), _config(plateforme, site),
            selections.find_one({"plateforme": plateforme, "site": site, "table": normaliser(ref["nom"])}, {"_id": 0}))
        demandee = bool(config.get("actif")) and any(normaliser(t.get("nom") or "") == normaliser(ref["nom"]) for t in config.get("tables") or [])
        disponibles = await _colonnes_table(plateforme, site, ref, fiche)
        return {"colonnes": disponibles, "lignes": int((fiche or {}).get("nb_documents") or 0),
                "memorisees": R.colonnes_valides((choix or {}).get("colonnes"), [c["cle"] for c in disponibles]),
                "memorisees_le": (choix or {}).get("le") or "",
                "synchro_le": (fiche or {}).get("derniere_synchro") or "", "demandee": demandee}

    @api.post("/admin/remise-donnees/synchro", tags=["Remise des données"])
    async def demander_synchro(d: DemandeSynchro, user: dict = Depends(admin)):
        """Ajoute la table à la liste de synchro du CLIENT : l'icône Loois d'un de ses postes la remontera."""
        ref = _reference(d.plateforme, d.table)
        site = code_site(d.site)
        if not site:
            raise HTTPException(status_code=422, detail="Code client invalide")
        config = await _config(d.plateforme, site)
        if not config.get("actif") and config.get("origine") != "integree":
            raise HTTPException(status_code=409, detail="La synchro de ce client est désactivée : réactivez-la dans Plateformes → Loois → Synchro")
        liste = list(config.get("tables") or [])
        if not any(normaliser(t.get("nom") or "") == normaliser(ref["nom"]) for t in liste):
            liste.append({"nom": ref["nom"]})
        if len(liste) > MAX_TABLES_CONFIG:
            raise HTTPException(status_code=409, detail=f"Liste de synchro pleine ({MAX_TABLES_CONFIG} tables au plus) : retirez-en dans Plateformes → Loois → Synchro")
        try:
            propre = nettoyer_config(d.plateforme, {"actif": True, "tables": liste, "intervalle_sondage_minutes": config.get("intervalle_sondage_minutes")})
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=f"Liste de synchro du client à corriger : {exc}")
        await db.loois_synchro_config.update_one({"application": d.plateforme, "site": site},
                                                 {"$set": {"application": d.plateforme, "site": site, **propre, "maj_le": _iso(), "maj_par": _qui(user)}}, upsert=True)
        await _noter("synchro_demandee", plateforme=d.plateforme, site=site, nom_declare=_qui(user), nom_fichier=ref["nom"])
        return {"ok": True, "table": ref["nom"]}

    @api.post("/admin/remise-donnees/exports", tags=["Remise des données"])
    async def creer_exports(d: DemandeExport, user: dict = Depends(admin)):
        """Crée un fichier par format demandé avec SEULEMENT les colonnes cochées, et le conserve."""
        formats = [f for f in dict.fromkeys(d.formats) if f in R.FORMATS]
        if not formats:
            raise HTTPException(status_code=422, detail="Choisissez au moins un format (Excel ou JSON)")
        ref = _reference(d.plateforme, d.table)
        e = await _synchronisee(d.plateforme, d.site, ref["nom"])
        if not e:
            raise HTTPException(status_code=409, detail="Cette table n'est pas encore remontée par ce client : demandez sa synchronisation")
        table = e["table"]
        disponibles = [c["cle"] for c in await _colonnes_table(d.plateforme, d.site, ref, e)]
        choisies = R.colonnes_valides(d.colonnes, disponibles)
        if not choisies:
            raise HTTPException(status_code=422, detail="Aucune colonne exportable parmi celles choisies (mots de passe et clés techniques exclus)")
        if not d.forcer:
            existants = await fichiers.find({"plateforme": d.plateforme, "site": d.site, "table": table, "format": {"$in": formats},
                                             "supprime": {"$ne": True}, "nature": {"$ne": "structure"}}, {"_id": 0}).to_list(200)
            meme = [f for f in existants if sorted(f.get("colonnes", [])) == sorted(choisies)]
            if meme:
                liste = "; ".join(f"{f['format'].upper()} créé le {f['cree_le'][:10]}" for f in meme[:4])
                raise HTTPException(status_code=409, detail=f"Ces fichiers existent déjà avec les mêmes colonnes ({liste}). Utilisez-les, ou confirmez pour les recréer.")
        async with verrou_export:
            # Lecture des seules colonnes choisies (la mémoire du serveur est comptée)
            projection: Dict[str, int] = {"_id": 0}
            if not any("." in c or c.startswith("$") for c in choisies):
                projection.update({c: 1 for c in choisies})
            col = db[nom_collection(d.plateforme, d.site, table)]
            lignes = await col.find({}, projection).limit(R.LIGNES_MAX + 1).to_list(R.LIGNES_MAX + 1)
            if not lignes:
                raise HTTPException(status_code=404, detail="Cette table n'a aucune ligne pour ce client")
            if len(lignes) > R.LIGNES_MAX:
                raise HTTPException(status_code=413, detail=f"Table trop grande ({R.LIGNES_MAX} lignes au plus par fichier)")
            client_nom = (await _noms_clients()).get(d.site) or d.site
            crees = []
            for fmt in formats:
                construire = R.construire_xlsx if fmt == "xlsx" else R.construire_json
                octets = await asyncio.to_thread(construire, choisies, lignes)
                if len(octets) > R.OCTETS_MAX:
                    raise HTTPException(status_code=413, detail="Fichier trop volumineux : choisissez moins de colonnes")
                crees.append(await _conserver(d.plateforme, d.site, client_nom, table, fmt, choisies, octets, len(lignes),
                                              LIBELLES_PLATEFORMES[d.plateforme], table, user))
            await _memoriser(d.plateforme, d.site, table, choisies, user)
        return {"fichiers": crees}

    @api.post("/admin/remise-donnees/structure", tags=["Remise des données"])
    async def creer_structure(d: DemandeExport, user: dict = Depends(admin)):
        """Lot 598 — STRUCTURE des colonnes cochées (sans aucune donnée), possible même si la table n'est pas remontée."""
        formats = [f for f in dict.fromkeys(d.formats) if f in R.FORMATS]
        if not formats:
            raise HTTPException(status_code=422, detail="Choisissez au moins un format (Excel ou JSON)")
        ref, site = _reference(d.plateforme, d.table), code_site(d.site)
        if not site:
            raise HTTPException(status_code=422, detail="Code client invalide")
        fiche, noms = await asyncio.gather(_synchronisee(d.plateforme, site, ref["nom"]), _noms_clients())
        disponibles = [c["cle"] for c in await _colonnes_table(d.plateforme, site, ref, fiche)]
        choisies = R.colonnes_valides(d.colonnes, disponibles)
        if not choisies:
            raise HTTPException(status_code=422, detail="Aucune colonne exportable parmi celles choisies (mots de passe et clés techniques exclus)")
        lignes = R.lignes_structure(choisies, {cle_mongo(c["nom"]): c for c in ref.get("colonnes", [])})
        table = (fiche or {}).get("table") or ref["nom"]
        crees = []
        for fmt in formats:
            construire = R.construire_xlsx if fmt == "xlsx" else R.construire_json
            octets = await asyncio.to_thread(construire, R.ENTETES_STRUCTURE, lignes)
            crees.append(await _conserver(d.plateforme, site, noms.get(site) or site, table, fmt, choisies, octets, 0,
                                          LIBELLES_PLATEFORMES[d.plateforme], f"{table}_structure", user, nature="structure"))
        await _memoriser(d.plateforme, site, table, choisies, user)
        return {"fichiers": crees}

    @api.get("/admin/remise-donnees/exports", tags=["Remise des données"])
    async def lister_exports(user: dict = Depends(admin)):
        docs, etat = await asyncio.gather(fichiers.find({"supprime": {"$ne": True}}, {"_id": 0}).sort("cree_le", -1).to_list(1000), _etat_partages())
        return {"fichiers": [{**_publique(f), **etat.get(f["id"], {"partage_le": "", "nb_partages": 0})} for f in docs]}

    async def _fiche_fichier(fid: str) -> Dict[str, Any]:
        f = await fichiers.find_one({"id": fid, "supprime": {"$ne": True}}, {"_id": 0})
        if not f:
            raise HTTPException(status_code=404, detail="Fichier introuvable")
        return f

    @api.get("/admin/remise-donnees/exports/{fid}/telecharger", tags=["Remise des données"])
    async def telecharger_admin(fid: str, request: Request, user: dict = Depends(admin)):
        f = await _fiche_fichier(fid)
        octets = await _lire(f)
        if octets is None:
            raise HTTPException(status_code=410, detail="Le contenu de ce fichier n'est plus disponible : recréez l'export")
        await _noter("telechargement_admin", plateforme=f["plateforme"], site=f["site"], ip=_ip(request), nom_declare=_qui(user),
                     fichier=fid, nom_fichier=f["nom"], taille=f["taille"], format=f["format"])
        return _reponse(octets, f)

    @api.post("/admin/remise-donnees/exports/archive", tags=["Remise des données"])
    async def archive(d: DemandeIds, request: Request, user: dict = Depends(admin)):
        """Plusieurs fichiers dans UN ZIP (un dossier par plateforme et client), pour une clé USB."""
        fiches = await fichiers.find({"id": {"$in": d.ids}, "supprime": {"$ne": True}}, {"_id": 0}).to_list(200)
        if not fiches:
            raise HTTPException(status_code=404, detail="Aucun fichier trouvé")
        if sum(f.get("taille", 0) for f in fiches) > ARCHIVE_OCTETS_MAX:
            raise HTTPException(status_code=413, detail="Sélection trop volumineuse (200 Mo au plus par archive) : faites-la en plusieurs fois")
        sortie, manquants, ip = io.BytesIO(), 0, _ip(request)
        with zipfile.ZipFile(sortie, "w", zipfile.ZIP_DEFLATED) as z:
            for f in fiches:
                octets = await _lire(f)
                if octets is None:
                    manquants += 1
                    continue
                dossier = re.sub(r"[^\w\-]+", "_", f"{f['plateforme']}_{f['site']}")
                z.writestr(f"{dossier}/{f['nom']}", octets)
                await _noter("telechargement_admin", plateforme=f["plateforme"], site=f["site"], ip=ip, nom_declare=_qui(user),
                             fichier=f["id"], nom_fichier=f["nom"], taille=f["taille"], format=f["format"], archive=True)
        nom = f"Remise-des-donnees_{maintenant().strftime('%Y-%m-%d')}.zip"
        return Response(content=sortie.getvalue(), media_type="application/zip", headers={
            "Content-Disposition": f"attachment; filename=\"{nom}\"", "Cache-Control": "no-store", "X-Fichiers-Manquants": str(manquants)})

    @api.delete("/admin/remise-donnees/exports/{fid}", tags=["Remise des données"])
    async def supprimer_export(fid: str, user: dict = Depends(admin)):
        f = await _fiche_fichier(fid)
        await fichiers.update_one({"id": fid}, {"$set": {"supprime": True, "supprime_le": _iso()}})
        await _effacer(f)
        await _noter("export_supprime", plateforme=f["plateforme"], site=f["site"], nom_declare=_qui(user), nom_fichier=f["nom"], fichier=fid)
        return {"ok": True}

    # ---- Partages -----------------------------------------------------------------------------------------------------
    @api.post("/admin/remise-donnees/partages", tags=["Remise des données"])
    async def creer_partage(d: DemandePartage, user: dict = Depends(admin)):
        """Lien signé pour UN client d'UNE plateforme, 10 jours au plus, donnant accès aux seuls fichiers cochés."""
        fiches = await fichiers.find({"id": {"$in": d.fichiers}, "supprime": {"$ne": True}}, {"_id": 0}).to_list(200)
        if len(fiches) != len(set(d.fichiers)):
            raise HTTPException(status_code=422, detail="Un des fichiers choisis n'existe plus : actualisez la liste")
        if len({(f["plateforme"], f["site"]) for f in fiches}) != 1:
            raise HTTPException(status_code=422, detail="Un lien ne concerne qu'un seul client d'une seule plateforme")
        numeros = _numeros(d.numeros, d.indicatif)
        p = {"id": uuid.uuid4().hex, "plateforme": fiches[0]["plateforme"], "site": fiches[0]["site"], "client_nom": fiches[0].get("client_nom") or fiches[0]["site"],
             "fichiers": [f["id"] for f in fiches], "numeros": numeros, "libelle": d.libelle.strip(), "cree_le": _iso(),
             "expire_le": _iso(maintenant() + timedelta(days=d.jours)), "revoque": False, "cree_par": _qui(user), "modele_message": ""}
        lien = _lien(p)                                                    # vérifie le secret AVANT d'écrire
        await partages.insert_one(dict(p))
        await _noter("partage_cree", plateforme=p["plateforme"], site=p["site"], partage=p["id"], nom_declare=_qui(user))
        return {"id": p["id"], "lien": lien, "expire_le": p["expire_le"]}

    def _partage_public(p: Dict[str, Any]) -> Dict[str, Any]:
        sortie = {k: p.get(k) for k in ("id", "plateforme", "site", "client_nom", "libelle", "cree_le", "expire_le", "revoque", "numeros", "fichiers", "modele_message")}
        sortie["expire"] = _passe(p.get("expire_le"))
        sortie["lien"] = _lien(p)
        return sortie

    @api.get("/admin/remise-donnees/partages", tags=["Remise des données"])
    async def lister_partages(user: dict = Depends(admin)):
        docs = await partages.find({}, {"_id": 0}).sort("cree_le", -1).to_list(500)
        return {"partages": [_partage_public(p) for p in docs], "modele_defaut": R.MODELE_DEFAUT}

    async def _fiche_partage(pid: str) -> Dict[str, Any]:
        p = await partages.find_one({"id": pid}, {"_id": 0})
        if not p:
            raise HTTPException(status_code=404, detail="Partage introuvable")
        return p

    @api.post("/admin/remise-donnees/partages/{pid}/fichiers", tags=["Remise des données"])
    async def ajouter_fichiers(pid: str, d: DemandeAjout, user: dict = Depends(admin)):
        """Lot 619 — ajoute des fichiers à un lien actif : même lien, mêmes numéros, même échéance. Même client et même plateforme seulement."""
        p = await _fiche_partage(pid)
        if p.get("revoque") or _passe(p.get("expire_le")):
            raise HTTPException(status_code=409, detail="Ce partage est révoqué ou expiré : créez un nouveau lien")
        nouveaux = [i for i in dict.fromkeys(d.fichiers) if i not in p["fichiers"]]
        if not nouveaux:
            raise HTTPException(status_code=409, detail="Ces fichiers sont déjà dans le partage")
        fiches = await fichiers.find({"id": {"$in": nouveaux}, "supprime": {"$ne": True}}, {"_id": 0}).to_list(200)
        if len(fiches) != len(nouveaux):
            raise HTTPException(status_code=422, detail="Un des fichiers choisis n'existe plus : actualisez la liste")
        if any((f["plateforme"], f["site"]) != (p["plateforme"], p["site"]) for f in fiches):
            raise HTTPException(status_code=422, detail="Un lien ne concerne qu'un seul client d'une seule plateforme")
        if len(p["fichiers"]) + len(nouveaux) > 100:
            raise HTTPException(status_code=422, detail="100 fichiers au plus par lien")
        await partages.update_one({"id": pid}, {"$addToSet": {"fichiers": {"$each": nouveaux}}})
        for f in fiches:
            await _noter("fichier_ajoute", plateforme=p["plateforme"], site=p["site"], partage=pid, nom_declare=_qui(user), nom_fichier=f["nom"], fichier=f["id"])
        return {"ok": True, "ajoutes": len(nouveaux)}

    @api.put("/admin/remise-donnees/partages/{pid}/numeros", tags=["Remise des données"])
    async def modifier_numeros(pid: str, d: DemandeNumeros, user: dict = Depends(admin)):
        """Remplace les numéros autorisés (et le message d'envoi). Un numéro retiré perd tout de suite sa session."""
        p = await _fiche_partage(pid)
        if p.get("revoque"):
            raise HTTPException(status_code=409, detail="Ce partage est révoqué : on ne le modifie plus")
        numeros = _numeros(d.numeros, d.indicatif)
        maj: Dict[str, Any] = {"numeros": numeros}
        if d.modele_message is not None:
            maj["modele_message"] = d.modele_message.strip()
        await partages.update_one({"id": pid}, {"$set": maj})
        async for s in sessions.find({"partage": pid}, {"_id": 0, "id": 1, "telephone": 1}):
            if not R.numero_autorise(s.get("telephone") or "", numeros):
                await sessions.delete_one({"id": s["id"]})
        await _noter("numeros_modifies", plateforme=p["plateforme"], site=p["site"], partage=pid, nom_declare=_qui(user))
        return {"ok": True, "numeros": numeros}

    @api.post("/admin/remise-donnees/partages/{pid}/revoquer", tags=["Remise des données"])
    async def revoquer(pid: str, user: dict = Depends(admin)):
        p = await _fiche_partage(pid)
        await partages.update_one({"id": pid}, {"$set": {"revoque": True, "revoque_le": _iso()}})
        await sessions.delete_many({"partage": pid})
        await _noter("partage_revoque", plateforme=p["plateforme"], site=p["site"], partage=pid, nom_declare=_qui(user))
        return {"ok": True}

    # ---- Messages WhatsApp --------------------------------------------------------------------------------------------
    async def _envoyer_messages(ids: List[str]) -> None:
        """EN ARRIÈRE-PLAN (règle 7) : texte libre si le destinataire a écrit depuis moins de 24 h, sinon le modèle de la
        Transmission universelle (Paramètres) ; le résultat est noté sur chaque message."""
        from routes.liluvine_send_webhook import date_heure_affichee, fenetre_ouverte, texte_variable
        reglages = await db.settings.find_one({"_id": "global"}) or {}
        modele = (reglages.get("liluvine_transmission_modele") or "").strip()
        langue = (reglages.get("liluvine_transmission_langue") or "fr").strip() or "fr"
        limite = asyncio.Semaphore(4)

        async def un(mid: str) -> None:
            async with limite:
                m = await messages.find_one({"id": mid}, {"_id": 0})
                if not m:
                    return
                try:
                    canal = "texte"
                    if modele and wa_send_template and not await fenetre_ouverte(db, m["numero"], maintenant()):
                        canal = "modele"
                        composants = [{"type": "body", "parameters": [
                            {"type": "text", "text": date_heure_affichee(maintenant())}, {"type": "text", "text": "Remise des données"},
                            {"type": "text", "text": texte_variable(m["texte_envoye"])}]}]
                        res = await wa_send_template(f"+{m['numero']}", modele, langue, composants)
                    elif wa_send_text:
                        res = await wa_send_text(f"+{m['numero']}", m["texte_envoye"])
                    else:
                        res = {"ok": False, "error": "Envoi WhatsApp indisponible"}
                except Exception as exc:  # noqa: BLE001 — jamais d'exception perdue dans une tâche de fond
                    canal, res = "texte", {"ok": False, "error": type(exc).__name__}
                maj = {"statut": "accepte" if res.get("ok") else "refuse", "message_id": res.get("message_id"), "canal": canal,
                       "envoye_le": _iso(), "erreur": "" if res.get("ok") else str(res.get("error") or "Refusé par WhatsApp")[:300]}
                await messages.update_one({"id": mid}, {"$set": maj})

        await asyncio.gather(*(un(i) for i in ids), return_exceptions=True)

    @api.post("/admin/remise-donnees/messages", tags=["Remise des données"])
    async def envoyer_message(d: DemandeMessage, user: dict = Depends(admin)):
        """Message aux numéros SÉLECTIONNÉS parmi les numéros autorisés du partage (jamais à un autre numéro)."""
        p = await _fiche_partage(d.partage)
        if p.get("revoque") or _passe(p.get("expire_le")):
            raise HTTPException(status_code=409, detail="Ce partage est révoqué ou expiré")
        autorises = p.get("numeros") or []
        choisis = list(dict.fromkeys(d.numeros))
        if any(n not in autorises for n in choisis):
            raise HTTPException(status_code=422, detail="Un des numéros n'est pas dans la liste autorisée de ce partage")
        texte = (d.texte or p.get("modele_message") or R.MODELE_DEFAUT).strip()
        envoye = R.appliquer_modele(texte, f"{_url_site()}{_lien(p)}", p.get("client_nom") or p["site"])
        liste, lot, ids = await _liste_blocages(), uuid.uuid4().hex, []
        for n in choisis:
            mid = uuid.uuid4().hex
            doc = {"id": mid, "lot": lot, "partage": p["id"], "plateforme": p["plateforme"], "site": p["site"], "numero": n, "texte": texte,
                   "texte_envoye": envoye, "lien_joint": "%l" in texte.lower(), "cree_le": _iso(), "cree_par": _qui(user),
                   "statut": "en_cours", "message_id": None, "erreur": ""}
            if R.bloque("", n, liste):
                doc.update({"statut": "bloque", "erreur": "Numéro bloqué par l'administrateur"})
            else:
                ids.append(mid)
            await messages.insert_one(doc)
        await _noter("message_envoye", plateforme=p["plateforme"], site=p["site"], partage=p["id"], nom_declare=_qui(user))
        _en_fond(_envoyer_messages(ids))
        return {"ok": True, "nb": len(choisis)}

    @api.get("/admin/remise-donnees/messages", tags=["Remise des données"])
    async def lister_messages(user: dict = Depends(admin)):
        """Messages (le plus récent d'abord) avec leur état de remise : accepté, envoyé, remis, lu, non remis."""
        docs = await messages.find({}, {"_id": 0}).sort("cree_le", -1).to_list(500)
        ids = [m["message_id"] for m in docs if m.get("message_id")]
        statuts: Dict[str, Dict[str, Any]] = {}
        if ids:
            # Les accusés de Meta sont gardés par message_id (message suivi, ou accusé en attente)
            suivis, attente, parts = await asyncio.gather(
                db.whatsapp_messages.find({"message_id": {"$in": ids}}, {"_id": 0, "message_id": 1, "wa_status": 1, "wa_status_updated_at": 1, "wa_error_message": 1}).to_list(1000),
                db.wa_pending_statuses.find({"message_id": {"$in": ids}}, {"_id": 0}).to_list(1000),
                partages.find({}, {"_id": 0, "id": 1, "libelle": 1, "client_nom": 1}).to_list(500))
            statuts = {s["message_id"]: s for s in attente + suivis if s.get("wa_status")}
        else:
            parts = await partages.find({}, {"_id": 0, "id": 1, "libelle": 1, "client_nom": 1}).to_list(500)
        par_id = {p["id"]: p for p in parts}
        sortie = []
        for m in docs:
            s = statuts.get(m.get("message_id") or "", {})
            etat = R.etat_message(m.get("statut"), s.get("wa_status"))
            sortie.append({"id": m["id"], "partage": m["partage"], "client": (par_id.get(m["partage"]) or {}).get("client_nom") or m["site"],
                           "libelle": (par_id.get(m["partage"]) or {}).get("libelle", ""), "plateforme": m["plateforme"], "numero": f"+{m['numero']}",
                           "texte": m["texte"], "lien_joint": m.get("lien_joint", False), "cree_le": m["cree_le"], "maj_le": s.get("wa_status_updated_at"),
                           "etat": etat, "libelle_etat": R.LIBELLES_ETAT[etat], "erreur": (s.get("wa_error_message") if etat == "echec" else m.get("erreur")) or ""})
        return {"messages": sortie}

    # ---- Journal et blocages -------------------------------------------------------------------------------------------
    @api.get("/admin/remise-donnees/journal", tags=["Remise des données"])
    async def lire_journal(user: dict = Depends(admin)):
        return {"lignes": await journal.find({}, {"_id": 0}).sort("le", -1).to_list(1000)}

    @api.get("/admin/remise-donnees/blocages", tags=["Remise des données"])
    async def lire_blocages(user: dict = Depends(admin)):
        return {"blocages": await _liste_blocages()}

    @api.post("/admin/remise-donnees/blocages", tags=["Remise des données"])
    async def ajouter_blocage(d: DemandeBlocage, user: dict = Depends(admin)):
        """Bloque une adresse IP ou un numéro : plus de code, plus de téléchargement, sessions fermées."""
        valeur = d.valeur.strip()
        if d.nature == "numero" and len(R.cle_numero(valeur)) < 6:
            raise HTTPException(status_code=422, detail="Numéro trop court")
        if await blocages.find_one({"nature": d.nature, "valeur": valeur}):
            return {"ok": True, "deja": True}
        await blocages.insert_one({"id": uuid.uuid4().hex, "nature": d.nature, "valeur": valeur, "motif": d.motif.strip(), "cree_le": _iso(), "cree_par": _qui(user)})
        if d.nature == "ip":
            await sessions.delete_many({"ip": valeur})
        else:
            async for s in sessions.find({}, {"_id": 0, "id": 1, "telephone": 1}):
                if R.cle_numero(s.get("telephone")) == R.cle_numero(valeur):
                    await sessions.delete_one({"id": s["id"]})
        await _noter("blocage_ajoute", nom_declare=_qui(user), motif=f"{d.nature} : {valeur}")
        return {"ok": True}

    @api.delete("/admin/remise-donnees/blocages/{bid}", tags=["Remise des données"])
    async def retirer_blocage(bid: str, user: dict = Depends(admin)):
        b = await blocages.find_one({"id": bid}, {"_id": 0})
        if not b:
            raise HTTPException(status_code=404, detail="Blocage introuvable")
        await blocages.delete_one({"id": bid})
        await _noter("blocage_retire", nom_declare=_qui(user), motif=f"{b['nature']} : {b['valeur']}")
        return {"ok": True}

    # -------------------------------------------------------------------------------------------------------------------
    # B. PUBLIC : celui qui reçoit le lien
    # -------------------------------------------------------------------------------------------------------------------
    async def _partage_du_lien(jeton: str) -> Dict[str, Any]:
        pid, etat = R.lire_jeton(_secret(), jeton, maintenant())
        if etat == "invalide" or not pid:
            raise HTTPException(status_code=404, detail="Lien invalide")
        p = await partages.find_one({"id": pid}, {"_id": 0})
        if not p:
            raise HTTPException(status_code=404, detail="Lien invalide")
        if etat == "expire" or _passe(p.get("expire_le")):
            raise HTTPException(status_code=410, detail="Ce lien a expiré. Demandez un nouveau lien à l'expéditeur.")
        if p.get("revoque"):
            raise HTTPException(status_code=410, detail="Ce lien n'est plus actif.")
        return p

    @api.get("/public/remise/{jeton}", tags=["Remise des données (public)"])
    async def infos(jeton: str):
        p = await _partage_du_lien(jeton)
        return {"client": p.get("client_nom") or p["site"], "plateforme": LIBELLES_PLATEFORMES.get(p["plateforme"], p["plateforme"]),
                "libelle": p.get("libelle", ""), "expire_le": p["expire_le"], "nb_fichiers": len(p["fichiers"])}

    def _empreinte_code(pid: str, telephone: str, code: str) -> str:
        return hashlib.sha256(f"{_secret()}:remise:{pid}:{telephone}:{code}".encode("utf-8")).hexdigest()

    def _telephone(numero: str, indicatif: str) -> str:
        import centre_formation as cf
        t = cf.normaliser_whatsapp(numero, indicatif)
        if not t:
            raise HTTPException(status_code=422, detail="Numéro WhatsApp invalide (8 chiffres suffisent au Burkina Faso)")
        return t

    @api.post("/public/remise/{jeton}/code", tags=["Remise des données (public)"])
    async def demander_code(jeton: str, d: DemandeCode, request: Request):
        """Code WhatsApp au numéro saisi. Réponse IDENTIQUE que le numéro soit autorisé ou non."""
        await _index()
        p = await _partage_du_lien(jeton)
        telephone, ip = _telephone(d.telephone, d.indicatif), _ip(request)
        commun = {"plateforme": p["plateforme"], "site": p["site"], "partage": p["id"], "ip": ip, "telephone": telephone}
        if R.bloque(ip, telephone, await _liste_blocages()):
            await _noter("refus_bloque", ok=False, **commun)
            raise HTTPException(status_code=403, detail="Accès refusé.")
        if _trop(f"delai:{telephone}", 1, DELAI_RENVOI_S):
            raise HTTPException(status_code=429, detail=f"Patientez {DELAI_RENVOI_S} secondes avant de redemander un code")
        if _trop(f"ip:{ip}", 15, 15 * 60):
            raise HTTPException(status_code=429, detail="Trop de demandes depuis cette connexion : réessayez dans 15 minutes")
        if _trop(f"tel:{telephone}", 10, 3600):
            raise HTTPException(status_code=429, detail="Trop de demandes pour ce numéro : réessayez dans 1 heure")
        reponse = {"envoye": True, "duree_min": DUREE_CODE_MIN, "delai_s": DELAI_RENVOI_S, "telephone_masque": R.masquer_telephone(telephone)}
        if not R.numero_autorise(telephone, p.get("numeros") or []):
            await _noter("code_refuse_numero_non_autorise", ok=False, **commun)
            return reponse
        code = f"{secrets.randbelow(1_000_000):06d}"
        await codes.delete_many({"partage": p["id"], "telephone": telephone})
        await codes.insert_one({"id": uuid.uuid4().hex, "partage": p["id"], "telephone": telephone, "empreinte": _empreinte_code(p["id"], telephone, code),
                                "essais": 0, "expire_le": _iso(maintenant() + timedelta(minutes=DUREE_CODE_MIN))})

        async def envoi() -> None:
            try:
                ok = bool(await envoyer_code(telephone, code))
            except Exception:  # noqa: BLE001
                ok = False
            await _noter("code_envoye" if ok else "code_echec_envoi", ok=ok, **commun)

        _en_fond(envoi())
        return reponse

    @api.post("/public/remise/{jeton}/verification", tags=["Remise des données (public)"])
    async def verifier(jeton: str, d: DemandeVerification, request: Request):
        """Vérifie le code ; ouvre une session d'une heure."""
        p = await _partage_du_lien(jeton)
        telephone, ip = _telephone(d.telephone, d.indicatif), _ip(request)
        commun = {"plateforme": p["plateforme"], "site": p["site"], "partage": p["id"], "ip": ip, "telephone": telephone}
        if R.bloque(ip, telephone, await _liste_blocages()):
            await _noter("refus_bloque", ok=False, **commun)
            raise HTTPException(status_code=403, detail="Accès refusé.")
        if _trop(f"essai:{ip}", 30, 15 * 60):
            raise HTTPException(status_code=429, detail="Trop d'essais : réessayez dans 15 minutes")
        c = await codes.find_one({"partage": p["id"], "telephone": telephone}, {"_id": 0})
        valable = bool(c) and not _passe(c.get("expire_le")) and c.get("essais", 0) < MAX_ESSAIS and R.numero_autorise(telephone, p.get("numeros") or [])
        if not valable or not secrets.compare_digest(c["empreinte"], _empreinte_code(p["id"], telephone, d.code.strip())):
            if c:
                await codes.update_one({"id": c["id"]}, {"$inc": {"essais": 1}})
            await _noter("code_refuse", ok=False, **commun)
            raise HTTPException(status_code=401, detail="Code incorrect ou expiré")
        await codes.delete_many({"partage": p["id"], "telephone": telephone})          # code à usage unique
        jeton_session, nom = secrets.token_urlsafe(32), d.nom.strip()
        await sessions.insert_one({"id": uuid.uuid4().hex, "empreinte": _sha256(jeton_session.encode()), "partage": p["id"], "telephone": telephone,
                                   "nom": nom, "ip": ip, "expire_le": _iso(maintenant() + timedelta(minutes=DUREE_SESSION_MIN))})
        await _noter("connexion", nom_declare=nom, **commun)
        return {"session": jeton_session, "duree_min": DUREE_SESSION_MIN}

    async def _session(request: Request, p: Dict[str, Any]) -> Dict[str, Any]:
        """Session liée à CE partage ; les blocages et la liste des numéros sont revérifiés à chaque appel."""
        jeton = (request.headers.get("x-remise-session") or "").strip()
        s = await sessions.find_one({"empreinte": _sha256(jeton.encode()), "partage": p["id"]}, {"_id": 0}) if jeton else None
        if not s or _passe(s.get("expire_le")) or not R.numero_autorise(s["telephone"], p.get("numeros") or []):
            raise HTTPException(status_code=401, detail="Session expirée : redemandez un code")
        if R.bloque(_ip(request), s["telephone"], await _liste_blocages()):
            raise HTTPException(status_code=403, detail="Accès refusé.")
        return s

    @api.get("/public/remise/{jeton}/fichiers", tags=["Remise des données (public)"])
    async def fichiers_partages(jeton: str, request: Request):
        p = await _partage_du_lien(jeton)
        await _session(request, p)
        docs = await fichiers.find({"id": {"$in": p["fichiers"]}, "supprime": {"$ne": True}}, {"_id": 0}).to_list(200)
        return {"fichiers": [{k: f.get(k) for k in ("id", "nom", "format", "taille", "taille_lisible", "nb_lignes", "table", "sha256", "nature")} for f in docs]}

    @api.get("/public/remise/{jeton}/fichiers/{fid}", tags=["Remise des données (public)"])
    async def telecharger(jeton: str, fid: str, request: Request):
        """Télécharge un fichier PARTAGÉ ; chaque téléchargement est noté."""
        p = await _partage_du_lien(jeton)
        s = await _session(request, p)
        if fid not in p["fichiers"]:
            raise HTTPException(status_code=404, detail="Fichier non partagé")
        f = await _fiche_fichier(fid)
        octets = await _lire(f)
        commun = {"plateforme": p["plateforme"], "site": p["site"], "partage": p["id"], "ip": _ip(request), "telephone": s["telephone"],
                  "nom_declare": s.get("nom", ""), "fichier": fid, "nom_fichier": f["nom"], "taille": f["taille"], "format": f["format"]}
        if octets is None:
            await _noter("telechargement_echec", ok=False, **commun)
            raise HTTPException(status_code=410, detail="Ce fichier n'est plus disponible")
        await _noter("telechargement", user_agent=(request.headers.get("user-agent") or "")[:200], **commun)
        return _reponse(octets, f)
