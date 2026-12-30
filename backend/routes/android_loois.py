# routes/android_loois.py — Lot 475 : API « Loois mobile » (Android). Logique et requêtes préparées : backend/android_loois.py.
#
# Toutes les routes (sauf l'enregistrement de l'appareil, lot 468) exigent le JETON de l'appareil (« Authorization: Bearer … ») ET un appareil à l'état « Autorisé » avec une zone, une base et
# un client renseignés : l'administrateur peut interdire un appareil à tout moment, l'effet est immédiat.
#   POST /api/android/connexion              identifiant + mot de passe Loois de l'utilisateur → session signée (8 h) + droits
#   GET  /api/android/moi                    session en cours (droits, appareil, zone, base)
#   POST /api/android/caisse/historique      Historique de Caisse : reçus d'un jour (un caissier ne voit que les siens)
#   POST /api/android/caisse/recu            détail d'un reçu ou d'une facture d'hospitalisation (« 0461/2026 ») : lignes, médecin, validité, date d'expiration, VID, réglé, visé (lots 490-491)
#   POST /api/android/caisse/recu/modifier   (superviseur) changer « Réglé » / « Visée » d'un reçu ; écrit dans HFSQL, relu, journalisé (lot 492)
#   POST /api/android/caisse/recu/recherche  retrouver un reçu par son numéro (complet ou fin du numéro) (lot 490)
#   POST /api/android/corrections/liste      Corrections de reçus : reçus du jour avec le nombre de lignes à corriger
#   POST /api/android/medecins/liste|enregistrer|activite|supprimer   (superviseur de BIOLOG seulement) comptes des médecins (table MédecinT) : recherche, ajout (doublon refusé), modification, inactivation, suppression si inutilisé (lot 510)
#   POST /api/android/tiers/liste|enregistrer   (superviseur de BIOLOG seulement) menu « Tiers » : tables Assurance et PreneurC (liste, recherche, création, modification, inactivation par EstActif) (lot 513)
#   POST /api/android/registre/lire|corriger  (superviseur de BIOLOG) Registre des prestations : lignes des reçus d'une période par pages, correction du médecin associé (Realisé_par + IdentitéPrestataire) (lot 514)
#   GET  /api/admin/android-journal          (administrateur) journal d'audit des actions des appareils
# Les requêtes HFSQL sont exécutées par UNE machine du client (file « SQL à distance ») : la clé « SQL à distance » reste sur SAWALI. Lecture seule, SAUF /caisse/recu/modifier (lot 492) : « Réglé » et « Visée » seulement, superviseur seul.
# Journal d'audit : qui (utilisateur, appareil), quoi (action, date ou référence), résultat, IP vue par le serveur — jamais de mot de passe ni de montant.
from __future__ import annotations

import asyncio
import base64
import hashlib
import logging
import os
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

import jwt
from fastapi import Body, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field

import android_loois as al
import appareils_android as aa
import serveurs_locaux as sl
from ip_client import ip_reelle
from routes.liluvine_partage import est_admin

logger = logging.getLogger("sawali.android_loois")

ATTENTE_RESULTAT_S = 40.0            # une requête vers le client doit répondre dans ce délai (lecture : on peut la redemander)
PAS_SONDAGE_S = 0.5
CACHE_REFERENTIEL_S = 600            # validité de la clinique et durées des prestations : gardées 10 minutes par client
ID_JOURNAL = "android_journal"
MAX_JOURNAL = 1000
MAX_MEDECINS_LISTE = 300           # lot 510 : médecins renvoyés au plus par la liste (recherche pour affiner)
MAX_TIERS_LISTE = 400              # lot 513 : fiches de tiers renvoyées au plus par la liste
_cache: Dict[str, Tuple[float, Any]] = {}
CACHE_LOGO_S = 12 * 3600             # lot 587 : logo de la clinique gardé 12 h par client (un échec de lecture n'est gardé que 60 s)
_cache_logo: Dict[str, Tuple[float, Optional[bytes], str]] = {}


def _secret() -> str:
    """Clé de signature des sessions : ANDROID_JWT_SECRET si elle existe, sinon dérivée du secret JWT du serveur (empreinte de 64 caractères)."""
    return hashlib.sha256((os.environ.get("ANDROID_JWT_SECRET") or (os.environ.get("JWT_SECRET", "fallback-insecure") + "-android")).encode()).hexdigest()


class DemandeConnexion(BaseModel):
    login: str = Field(min_length=1, max_length=40)
    mot_de_passe: str = Field(min_length=1, max_length=80)


class DemandeJour(BaseModel):
    date: str = ""                                   # AAAA-MM-JJ ; vide = aujourd'hui
    caissier: str = Field(default="", max_length=40)  # administrateur / laboratoire seulement


class DemandePieces(BaseModel):
    """Lot 582 — pièces (reçus et/ou factures d'hospitalisation) d'une tranche de période, lue par le téléphone tranche après tranche."""
    debut: str = Field(min_length=10, max_length=10)
    fin: str = Field(min_length=10, max_length=10)
    nature: str = Field(default="tous", max_length=10)       # tous / recus / factures
    caissier: str = Field(default="", max_length=40)         # administrateur / laboratoire seulement
    illisibles: bool = False                                 # lot 666 : le téléphone sait afficher « valeur illisible » (Loois Mobile 1.25.3 et suivants)


class DemandeDocument(BaseModel):
    """Lot 583 — document complet sur une période, préparé par SAWALI en arrière-plan (le téléphone n'a plus qu'à le récupérer)."""
    type: str = Field(default="historique", max_length=12)    # historique / sans_facture
    debut: str = Field(min_length=10, max_length=10)
    fin: str = Field(min_length=10, max_length=10)
    nature: str = Field(default="tous", max_length=10)
    caissier: str = Field(default="", max_length=40)
    critere: str = Field(default="", max_length=60)           # lot 584 : n° de pièce, patient ou dossier (mots), filtré par HFSQL


class DemandeTravail(BaseModel):
    travail: str = Field(min_length=8, max_length=40)
    page: int = Field(default=0, ge=0, le=10000)


class DemandeComptes(BaseModel):
    """Lot 582 — nombre de pièces par jour d'une tranche de période (jours sans facture)."""
    debut: str = Field(min_length=10, max_length=10)
    fin: str = Field(min_length=10, max_length=10)


class DemandeRecu(BaseModel):
    reference: str = Field(min_length=3, max_length=60)


class DemandeModifRecu(BaseModel):
    reference: str = Field(min_length=3, max_length=60)
    regle: Optional[bool] = None            # lot 492 : nouvelle valeur de « Réglé » (None = inchangé)
    vise: Optional[bool] = None             # nouvelle valeur de « Visée » (None = inchangé)
    part_assure: Optional[float] = None     # lot 493 : nouvelle part assuré (la part assureur est DÉDUITE du total si elle n'est pas donnée)
    part_assureur: Optional[float] = None   # nouvelle part assureur (la part assuré est DÉDUITE du total si elle n'est pas donnée)
    date_vente: Optional[str] = Field(default=None, max_length=10)     # lot 494 : nouvelle date de vente « AAAA-MM-JJ » (l'heure est gardée), jamais après la date système


class DemandeMedecins(BaseModel):
    recherche: str = Field(default="", max_length=60)       # lot 510 : tout ou partie du code, du nom, des prénoms ou de la spécialité
    actifs_seulement: bool = False


class DemandeMedecin(BaseModel):
    id: str = Field(default="", max_length=20)               # vide = NOUVEAU médecin (le code est attribué par le serveur) ; renseigné = modification
    titre: str = Field(default="", max_length=40)
    nom: str = Field(default="", max_length=120)
    prenoms: str = Field(default="", max_length=200)
    adresse: str = Field(default="", max_length=600)
    telephone: str = Field(default="", max_length=60)
    cellulaire: str = Field(default="", max_length=60)
    email: str = Field(default="", max_length=200)
    domaine: str = Field(default="", max_length=200)
    en_activite: bool = True
    commission: float = 0
    retenue: float = 0


class DemandeActiviteMedecin(BaseModel):
    id: str = Field(min_length=1, max_length=20)
    en_activite: bool


class DemandeIdMedecin(BaseModel):
    id: str = Field(min_length=1, max_length=20)


class DemandeRegistre(BaseModel):
    debut: str = Field(min_length=10, max_length=10)         # lot 514 : période « AAAA-MM-JJ » (31 jours au plus)
    fin: str = Field(min_length=10, max_length=10)
    decalage: int = Field(default=0, ge=0, le=20000)         # reçus déjà lus : le registre se lit PAR PAGES de 200 reçus
    patient: str = Field(default="", max_length=60)
    recu: str = Field(default="", max_length=20)
    medecin: str = Field(default="", max_length=40)          # code du médecin, ou « __sans__ » = lignes sans prestataire
    domaine: str = Field(default="", max_length=60)
    client: str = Field(default="", max_length=40)           # souscripteur : VenteClinique.[Code Client] (début de code par HFSQL, égalité exacte par SAWALI)
    listes: bool = False                                     # lot 514.2 : true = ne rendre QUE les listes de filtre (médecins, domaines, souscripteurs), sans lire de reçus


class DemandeJournalSql(BaseModel):
    limite: int = Field(default=100, ge=1, le=100)           # lot 514.2 : nombre de requêtes rendues (100 au plus : taille de l'historique gardé)


class LigneCorrectionRegistre(BaseModel):
    reference: str = Field(min_length=1, max_length=40)
    code_produit: str = Field(min_length=1, max_length=60)
    code_prestataire: str = Field(default="", max_length=40)             # prestataire ACTUEL de la ligne (sert à la retrouver)
    identite_prestataire: str = Field(default="", max_length=120)


class DemandeCorrectionRegistre(BaseModel):
    lignes: List[LigneCorrectionRegistre] = Field(min_length=1, max_length=60)
    code_medecin: str = Field(default="", max_length=40)                 # nouveau prestataire (code MédecinT) ; vide = aucun prestataire


class DemandeListeTiers(BaseModel):
    type: str = Field(min_length=1, max_length=20)           # lot 513 : « assurance » ou « preneur » (PreneurC)
    recherche: str = Field(default="", max_length=60)
    decalage: int = Field(default=0, ge=0, le=100000)        # nombre de fiches déjà reçues : la liste se lit PAR PAGES de 200 (« Charger la suite »)


class DemandeTiers(BaseModel):
    type: str = Field(min_length=1, max_length=20)
    id: str = Field(default="", max_length=19)               # le CODE : attribué par le serveur à la création (vide), jamais modifiable ensuite
    nouveau: bool = False                                    # True = création, False = modification d'une fiche existante (id obligatoire)
    nom: str = Field(default="", max_length=200)
    adresse: str = Field(default="", max_length=600)         # assurance
    telephone: str = Field(default="", max_length=60)
    fax: str = Field(default="", max_length=60)
    email: str = Field(default="", max_length=200)
    ppc: float = 0
    rccm: str = Field(default="", max_length=60)
    ifu: str = Field(default="", max_length=60)
    penalites: bool = False                                  # assurance : pénalités de retard de paiements
    date_effet: str = Field(default="", max_length=10)       # assurance : « AAAA-MM-JJ »
    pct_penalite: float = 15                                 # assurance : % pénalité retard
    code_assurance: str = Field(default="", max_length=100)  # preneur
    raison_sociale: str = Field(default="", max_length=400)
    forme_juridique: str = Field(default="", max_length=100)
    adresse_geo: str = Field(default="", max_length=800)
    regime: str = Field(default="", max_length=100)
    division: str = Field(default="", max_length=200)
    type_ppc: str = Field(default="", max_length=3)           # preneur : « INT » (INTERNE), « BON » (BON NORMAL), « EXT » (EXTERNE)


class DemandeRecherche(BaseModel):
    numero: str = Field(min_length=1, max_length=30)        # lot 490 : « R-202630889 », « 202630889 » ou la fin du numéro


# Lot 684 : la dépendance « appareil + session » est réutilisée par l'historique des documents de caisse à distance
DEPENDANCES: Dict[str, Any] = {}


def setup_android_loois_routes(*, db, api, get_current_user) -> None:
    def _interne() -> Dict[str, Any]:
        from routes.loois_sql_distant import INTERNE        # fonctions internes de la file « SQL à distance » (lot 458)
        if not INTERNE:
            raise HTTPException(status_code=503, detail="Service SQL à distance indisponible.")
        return INTERNE

    # ------------------------------------------------------------------------------------------------------------------ accès : appareil puis session
    async def _appareil(request: Request, authorization: Optional[str] = Header(default=None), x_zone: Optional[str] = Header(default=None)) -> Dict[str, Any]:
        fiche = await aa.trouver_par_jeton(db, (authorization or "").removeprefix("Bearer ").strip())
        if fiche is None:
            raise HTTPException(status_code=401, detail="Appareil non reconnu : enregistrez-le de nouveau.")
        if fiche.get("etat") != "autorise":
            raise HTTPException(status_code=403, detail="Accès interdit : cet appareil n'est pas autorisé par l'administrateur SAWALI.")
        # Lot 501 : zone choisie au lancement (en-tête X-Zone), vérifiée à CHAQUE appel contre les zones permises de l'appareil
        fiche, acceptee = aa.zone_effective(fiche, x_zone)
        if not acceptee:
            raise HTTPException(status_code=403, detail="Zone non autorisée pour cet appareil : choisissez une zone de la liste.")
        if not (fiche.get("zone") and fiche.get("client_code")):
            raise HTTPException(status_code=403, detail="Appareil incomplet : l'administrateur doit renseigner sa zone et son code client.")
        fiche["_ip"] = ip_reelle(request)
        return fiche

    async def _session(appareil: Dict[str, Any] = Depends(_appareil), x_session: Optional[str] = Header(default=None)) -> Dict[str, Any]:
        # Session signée avec une clé dérivée du SECRET DU CLIENT (lot 480) : la même session est valable sur la passerelle locale de Loois, sans Internet
        secret = await sl.secret_client(db, appareil["client_code"])
        s = sl.lire_session(secret, x_session or "") if secret else None
        if s is None:
            raise HTTPException(status_code=401, detail="Session expirée : reconnectez-vous.")
        if s.get("aid") != appareil["id"]:
            raise HTTPException(status_code=401, detail="Session d'un autre appareil : reconnectez-vous.")
        if s.get("zone") and s["zone"] != appareil["zone"]:          # lot 501 : une session ouverte dans une zone ne sert pas dans une autre
            raise HTTPException(status_code=401, detail="Session ouverte dans une autre zone : reconnectez-vous.")
        return {**s, "appareil": appareil}

    DEPENDANCES["session"] = _session

    # ------------------------------------------------------------------------------------------------------------------ journal d'audit
    async def _journal(appareil: Dict[str, Any], login: str, action: str, detail: str, resultat: str) -> None:
        """Une ligne d'audit (jamais de mot de passe). Ne casse jamais l'appel."""
        try:
            await db.settings.update_one({"_id": ID_JOURNAL}, {"$push": {"lignes": {"$each": [{
                "quand": datetime.now(timezone.utc).isoformat(), "appareil": appareil["id"], "utilisateur_appareil": appareil.get("nom_utilisateur") or "", "login": login,
                "action": action, "detail": (detail or "")[:120], "resultat": resultat, "ip": appareil.get("_ip", ""), "zone": appareil.get("zone", ""), "client": appareil.get("client_code", "")}],
                "$slice": -MAX_JOURNAL}}}, upsert=True)
        except Exception:  # noqa: BLE001
            logger.warning("[android] journal d'audit non écrit", exc_info=True)

    # ------------------------------------------------------------------------------------------------------------------ exécution chez le client
    async def _executer(appareil: Dict[str, Any], sql: str, tolerant: bool = False) -> Dict[str, Any]:
        """Dépose la requête (lecture éphémère), attend sa fin, rend la vue. Erreurs : 503 client hors ligne, 504 délai, 502 erreur HFSQL (sauf `tolerant` : vue vide)."""
        interne = _interne()
        code = appareil["client_code"]
        try:
            vue = await interne["creer"]({"client": code, "application": al.application_de_la_zone(appareil["zone"]), "sql": sql, "ephemere": True},
                                         appareil.get("_ip", ""), f"Android {appareil['id']}")
        except HTTPException:
            raise
        debut = time.monotonic()
        while time.monotonic() - debut < ATTENTE_RESULTAT_S:
            etat = await interne["detail"](vue["id"])
            if etat.get("etat") in ("terminee", "echec", "expiree", "sans_reponse", "arretee", "refusee"):
                if etat.get("etat") == "terminee" and etat.get("ok"):
                    return etat
                if tolerant:
                    return {"lignes": [], "colonnes": [], "ok": False}
                raise HTTPException(status_code=502, detail=(etat.get("message") or "Le client n'a pas pu exécuter la lecture.")[:300])
            await asyncio.sleep(PAS_SONDAGE_S)
        if tolerant:
            return {"lignes": [], "colonnes": [], "ok": False}
        raise HTTPException(status_code=504, detail="Le serveur du client ne répond pas (aucune machine du client n'a traité la demande). Réessayez.")

    async def _avec_noms(appareil: Dict[str, Any], elements: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Lot 678 : remplace les noms par ceux du fichier Patient (par ID Patient), paquets lus en parallèle ; une lecture qui échoue laisse « (non vérifié) »."""
        requetes = al.sql_noms_patients([e.get("matricule") for e in elements])
        noms: Dict[str, str] = {}
        for d in range(0, len(requetes), 6):
            vues = await asyncio.gather(*[_executer(appareil, q, tolerant=True) for q in requetes[d:d + 6]], return_exceptions=True)
            for vue in vues:
                if isinstance(vue, dict):
                    noms.update(al.lire_noms_patients(vue.get("lignes") or []))
        return al.avec_noms_patients(elements, noms)

    async def _client_en_ligne(appareil: Dict[str, Any]) -> None:
        """Refuse tout de suite (503) quand aucune machine du client n'est en ligne : inutile d'attendre 40 secondes."""
        liste = (await _interne()["clients"]()).get("clients") or []
        fiche = next((c for c in liste if c.get("code") == appareil["client_code"]), None)
        if not (fiche and fiche.get("en_ligne")):
            raise HTTPException(status_code=503, detail=f"Aucune machine du client {appareil['client_code']} n'est en ligne : son service Windows Loois doit être allumé.")

    async def _referentiel(appareil: Dict[str, Any]) -> Tuple[Optional[int], Dict[str, int]]:
        """(validité de la clinique, durées propres des prestations), gardés 10 minutes par client (règle 7 : on ne relit pas à chaque ouverture)."""
        cle = appareil["client_code"]
        t = time.monotonic()
        if cle in _cache and _cache[cle][0] > t:
            return _cache[cle][1]
        clinique, prestations = await asyncio.gather(_executer(appareil, al.sql_validite_clinique(), tolerant=True), _executer(appareil, al.sql_prestations(), tolerant=True))
        valeur = (al.lire_validite_clinique(clinique.get("lignes") or []), al.lire_prestations(prestations.get("lignes") or []))
        if clinique.get("ok") is not False and prestations.get("ok") is not False:
            _cache[cle] = (t + CACHE_REFERENTIEL_S, valeur)
        return valeur

    async def _masquer_plus_tard(requete_id: str, masque: str) -> None:
        """Remplace le texte d'une requête de connexion par une version sans mot de passe, dès qu'elle est terminée (tâche de fond : ne bloque jamais la réponse)."""
        interne = _interne()
        fin = time.monotonic() + 35 * 60
        while time.monotonic() < fin:
            try:
                etat = await interne["detail"](requete_id)
            except Exception:  # noqa: BLE001
                return
            if etat.get("etat") in ("terminee", "echec", "expiree", "sans_reponse", "arretee", "refusee"):
                await db.loois_reglages.update_one({"id": "sql_distant", "requetes.id": requete_id}, {"$set": {"requetes.$.sql": masque}})
                return
            await asyncio.sleep(5)

    # ------------------------------------------------------------------------------------------------------------------ connexion de l'utilisateur
    @api.post("/android/connexion", tags=["Loois mobile (Android)"])
    async def connexion(corps: DemandeConnexion, appareil: Dict[str, Any] = Depends(_appareil)):
        espace = al.espace_de_la_zone(appareil["zone"])
        if espace is None:
            await _journal(appareil, corps.login, "connexion", "zone non prise en charge", "refuse")
            raise HTTPException(status_code=422, detail="Cette zone n'est pas encore prise en charge par Loois mobile (Biolog et Aizenta le sont).")
        if not al.login_valide(corps.login):
            raise HTTPException(status_code=422, detail="Identifiant invalide.")
        cle = al.cle_essais(appareil["id"], corps.login)
        if al.essais_restants(cle) <= 0:
            await _journal(appareil, corps.login, "connexion", "trop d'essais", "refuse")
            raise HTTPException(status_code=429, detail="Trop de mots de passe faux : réessayez dans 15 minutes.")
        await _client_en_ligne(appareil)
        interne = _interne()
        masque = al.masquer_sql_connexion(espace, corps.login)
        sql = al.sql_authentifier(espace, corps.login, corps.mot_de_passe)
        try:
            vue = await _executer_connexion(appareil, sql, masque)
        except HTTPException as e:
            await _journal(appareil, corps.login, "connexion", f"erreur {e.status_code}", "erreur")
            raise
        lignes = vue.get("lignes") or []
        if not lignes:
            al.noter_echec(cle)
            await _journal(appareil, corps.login, "connexion", "identifiants refusés", "refuse")
            raise HTTPException(status_code=401, detail=f"Identifiant ou mot de passe incorrect ({al.essais_restants(cle)} essai(s) restant(s)).")
        al.effacer_echecs(cle)
        login = str(lignes[0][0]).strip() or corps.login
        autoriser = al.vrai(lignes[0][1]) if espace["autoriser"] and len(lignes[0]) > 1 else False
        return await _emettre(appareil, espace, login, autoriser, "réussie")

    async def _emettre(appareil: Dict[str, Any], espace: Dict[str, Any], login: str, autoriser: bool, detail: str) -> Dict[str, Any]:
        """Ouvre la session d'un utilisateur DÉJÀ authentifié (mot de passe vérifié, ou connexion rapide du lot 484) : groupe, droits, jeton signé."""
        q_groupe, q_suppr = al.sql_colonne_utilisateur(espace, "groupe", login), al.sql_colonne_utilisateur(espace, "supprimer", login)
        groupe_v, suppr_v = await asyncio.gather(_executer(appareil, q_groupe, tolerant=True) if q_groupe else _vide(), _executer(appareil, q_suppr, tolerant=True) if q_suppr else _vide())
        groupe = str((groupe_v.get("lignes") or [[""]])[0][0] or "").strip()
        peut_supprimer = al.vrai((suppr_v.get("lignes") or [[""]])[0][0])
        d = al.droits(espace, login, groupe, autoriser, peut_supprimer, profil=appareil.get("profil") or "agent")
        secret = await sl.secret_client(db, appareil["client_code"], creer=True)
        session = sl.creer_session(secret, appareil["id"], login, groupe, d, zone=appareil["zone"])
        await _journal(appareil, login, "connexion", detail, "ok")
        return {"session": session, "expire_dans_s": sl.SESSION_TTL_H * 3600, "utilisateur": {"login": login, "groupe": groupe, "espace": espace["nom"]}, "droits": d,
                "appareil": {"zone": appareil["zone"], "base": appareil.get("base", ""), "client": appareil["client_code"]}}

    async def _vide() -> Dict[str, Any]:
        return {"lignes": []}

    async def _executer_connexion(appareil: Dict[str, Any], sql: str, masque: str) -> Dict[str, Any]:
        """Comme `_executer`, mais le texte (mot de passe compris) est remplacé dans l'historique de la file DÈS que la requête est terminée."""
        interne = _interne()
        vue = await interne["creer"]({"client": appareil["client_code"], "application": al.application_de_la_zone(appareil["zone"]), "sql": sql, "ephemere": True},
                                     appareil.get("_ip", ""), f"Android {appareil['id']} (connexion)")
        asyncio.get_event_loop().create_task(_masquer_plus_tard(vue["id"], masque))
        debut = time.monotonic()
        while time.monotonic() - debut < ATTENTE_RESULTAT_S:
            etat = await interne["detail"](vue["id"])
            if etat.get("etat") in ("terminee", "echec", "expiree", "sans_reponse", "arretee", "refusee"):
                if etat.get("etat") == "terminee" and etat.get("ok"):
                    return etat
                raise HTTPException(status_code=502, detail="La vérification de l'identifiant a échoué chez le client. Réessayez.")
            await asyncio.sleep(PAS_SONDAGE_S)
        raise HTTPException(status_code=504, detail="Le serveur du client ne répond pas. Réessayez.")

    @api.get("/android/moi", tags=["Loois mobile (Android)"])
    async def moi(s: Dict[str, Any] = Depends(_session)):
        a = s["appareil"]
        return {"login": s["login"], "groupe": s.get("groupe", ""), "droits": s["d"], "appareil": {"zone": a["zone"], "base": a.get("base", ""), "client": a["client_code"], "nom": a.get("nom_utilisateur", "")}}

    # ------------------------------------------------------------------------------------------------------------------ Historique de Caisse
    def _jour(corps: DemandeJour) -> Any:
        if not corps.date:
            return datetime.now(timezone.utc).date()
        j = al.jour_valide(corps.date)
        if j is None:
            raise HTTPException(status_code=422, detail="Date invalide : AAAA-MM-JJ.")
        return j

    def _caissier(s: Dict[str, Any], corps: DemandeJour) -> Optional[str]:
        """Login dont on lit les reçus : le caissier connecté (toujours le sien), sauf administrateur / laboratoire (tous, ou le caissier demandé)."""
        if not s["d"].get("caisse"):
            raise HTTPException(status_code=403, detail="La caisse n'est pas disponible pour cette zone.")
        if s["d"].get("voir_tous_les_recus"):
            if corps.caissier.strip():
                if not al.login_valide(corps.caissier.strip()):
                    raise HTTPException(status_code=422, detail="Caissier invalide.")
                return corps.caissier.strip().upper()
            return None
        return s["login"].upper()

    async def _recus_du_jour(s: Dict[str, Any], corps: DemandeJour) -> Tuple[List[Dict[str, Any]], bool, Any]:
        jour, caissier = _jour(corps), _caissier(s, corps)
        await _client_en_ligne(s["appareil"])
        vue = await _executer(s["appareil"], al.sql_recus_du_jour(jour, caissier))
        recus = al.lire_recus(vue.get("lignes") or [])
        tronque = len(recus) > al.MAX_RECUS or bool(vue.get("tronque"))
        return await _avec_noms(s["appareil"], recus[:al.MAX_RECUS]), tronque, jour

    @api.post("/android/caisse/historique", tags=["Loois mobile (Android)"])
    async def historique(corps: DemandeJour = Body(default_factory=DemandeJour), s: Dict[str, Any] = Depends(_session)):
        recus, tronque, jour = await _recus_du_jour(s, corps)
        await _journal(s["appareil"], s["login"], "historique_caisse", f"{jour} {corps.caissier}".strip(), "ok")
        return {"date": jour.isoformat(), "nombre": len(recus), "total_montant": round(sum(r["montant"] for r in recus), 2), "tronque": tronque, "recus": recus,
                "portee": "tous les caissiers" if s["d"].get("voir_tous_les_recus") and not corps.caissier.strip() else (corps.caissier.strip().upper() or s["login"].upper())}

    # ------------------------------------------------------------------------------------------------------------------ lot 582 : documents de caisse sur une période
    async def _par_lots(coroutines_fabrique, jours: List[Any], largeur: int = 6) -> List[Any]:
        """Lit les jours par groupes de `largeur` (requêtes indépendantes en parallèle, règle du propriétaire) sans noyer la file du client."""
        resultat: List[Any] = []
        for i in range(0, len(jours), largeur):
            resultat.extend(await asyncio.gather(*[coroutines_fabrique(j) for j in jours[i:i + largeur]]))
        return resultat

    @api.post("/android/caisse/pieces", tags=["Loois mobile (Android)"])
    async def pieces_periode(corps: DemandePieces, s: Dict[str, Any] = Depends(_session)):
        """Reçus et factures d'une tranche de 7 jours au plus + noms des preneurs en charge. Un caissier ne reçoit que SES reçus (comme l'historique du jour)."""
        pseudo = DemandeJour(caissier=corps.caissier)
        caissier = _caissier(s, pseudo)                      # 403 sans caisse ; caissier simple = toujours le sien
        if corps.nature not in al.NATURES_PIECES:
            raise HTTPException(status_code=422, detail="Nature inconnue : tous, recus ou factures.")
        try:
            debut, fin = al.periode_valide(corps.debut, corps.fin, al.PERIODE_PIECES_JOURS_MAX)
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e))
        a = s["appareil"]
        await _client_en_ligne(a)
        jours = [debut + timedelta(days=i) for i in range((fin - debut).days + 1)]
        # caissier None = tous les caissiers (administrateur / laboratoire) ; un caissier simple ne reçoit que ses propres pièces
        illisibles: List[str] = []       # lot 666 : valeurs numériques trop grandes dans la base du client (comptées 0, signalées)
        heures_coupees: List[str] = []

        async def un_jour(j: Any) -> Dict[str, Any]:
            """Pièces d'un jour. Lot 666 : si la lecture est refusée pour un NOMBRE trop grand et que le téléphone sait l'afficher (`illisibles`),
            le jour est relu comme dans la préparation par SAWALI (lot 665) : seule la valeur illisible reste vide. Un ancien téléphone garde l'échec (jamais un zéro silencieux)."""
            try:
                vue = await _executer(a, al.sql_pieces_du_jour(j, caissier, corps.nature))
                lues = al.lire_pieces(vue.get("lignes") or [])
                # lecture ordinaire : 200 pièces au plus, la ligne en trop signale un jour coupé
                return {"lues": lues[:al.MAX_RECUS], "tronque": bool(vue.get("tronque")) or len(lues) > al.MAX_RECUS}
            except HTTPException as e:
                if not (corps.illisibles and al.est_depassement_numerique(e.detail)):
                    raise
            d0 = datetime(j.year, j.month, j.day)
            avant = len(heures_coupees)
            lues = await _lire_plage(a, d0, d0 + timedelta(days=1), caissier, corps.nature, heures_coupees, "", illisibles)
            return {"lues": lues, "tronque": len(heures_coupees) > avant}
        vues, preneurs = await asyncio.gather(
            _par_lots(un_jour, jours),
            _toutes_les_fiches(a, "preneur", pages_max=6, tolerant=True))
        pieces: List[Dict[str, Any]] = []
        jours_coupes: List[str] = []
        for j, vue in zip(jours, vues):
            # un jour relu heure par heure (lot 666) peut porter plus de 200 pièces sans être coupé : c'est le drapeau du jour qui compte
            if vue["tronque"]:
                jours_coupes.append(j.isoformat())
            pieces.extend(vue["lues"])
        noms = {str(f.get("id") or ""): str(f.get("nom") or "") for f in preneurs}
        for p in pieces:
            p["preneur"] = noms.get(p["code_client"], "")
        await _avec_noms(a, pieces)
        await _journal(a, s["login"], "caisse_pieces_periode", f"{debut}→{fin} {corps.nature} {len(pieces)}", "ok")
        return {"debut": debut.isoformat(), "fin": fin.isoformat(), "nature": corps.nature, "nombre": len(pieces), "pieces": pieces, "jours_coupes": jours_coupes,
                "valeurs_illisibles": illisibles[:30],
                "portee": "tous les caissiers" if caissier is None else caissier}

    @api.post("/android/caisse/comptes-jours", tags=["Loois mobile (Android)"])
    async def comptes_jours(corps: DemandeComptes, s: Dict[str, Any] = Depends(_session)):
        """Nombre de pièces (reçus + factures) de chaque jour d'une tranche de 15 jours au plus : le téléphone en déduit les jours SANS facture. Administrateur seulement (comme Loois)."""
        if not s["d"].get("caisse"):
            raise HTTPException(status_code=403, detail="La caisse n'est pas disponible pour cette zone.")
        if not s["d"].get("administrateur"):
            raise HTTPException(status_code=403, detail="Les jours sans facture sont réservés à l'administrateur.")
        try:
            debut, fin = al.periode_valide(corps.debut, corps.fin, al.PERIODE_COMPTES_JOURS_MAX)
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e))
        a = s["appareil"]
        await _client_en_ligne(a)
        jours = [debut + timedelta(days=i) for i in range((fin - debut).days + 1)]
        vues = await _par_lots(lambda j: _executer(a, al.sql_nombre_pieces_du_jour(j)), jours, largeur=8)
        comptes = [{"date": j.isoformat(), "nombre": al.lire_nombre_pieces(v.get("lignes") or [])} for j, v in zip(jours, vues)]
        await _journal(a, s["login"], "caisse_comptes_jours", f"{debut}→{fin}", "ok")
        return {"debut": debut.isoformat(), "fin": fin.isoformat(), "jours": comptes}

    # ------------------------------------------------------------------------------------------------------------------ lot 583 : documents complets préparés en arrière-plan par SAWALI
    _travaux: Dict[str, "asyncio.Task[Any]"] = {}

    async def _avec_reprises(fabrique) -> Dict[str, Any]:
        """3 essais (pauses de 2 s puis 5 s) pour une lecture chez le client : une erreur passagère (502 / 503 / 504) ne perd plus rien."""
        derniere: Optional[Exception] = None
        for essai in range(3):
            try:
                return await fabrique()
            except HTTPException as e:
                derniere = e
                # lot 665 : un nombre trop grand dans la base n'est pas une panne passagère : inutile de réessayer
                if e.status_code not in (502, 503, 504) or al.est_depassement_numerique(e.detail):
                    raise
            if essai < 2:
                await asyncio.sleep(2 if essai == 0 else 5)
        raise derniere  # type: ignore[misc]

    async def _lire_plage(a: Dict[str, Any], debut: datetime, fin: datetime, caissier: Optional[str], nature: str, coupes: List[str], critere: str = "",
                          illisibles: Optional[List[str]] = None) -> List[Dict[str, Any]]:
        """Pièces d'une plage horaire ; plus de 200 pièces = la plage est COUPÉE EN DEUX et relue, jusqu'à l'heure ronde (au-delà, l'heure est notée « coupée »).
        Lot 665 : une lecture refusée parce qu'un NOMBRE de la base est trop grand est aussi coupée en deux ; dans l'heure fautive, seule la valeur illisible est laissée vide et signalée."""
        illisibles = illisibles if illisibles is not None else []
        try:
            vue = await _avec_reprises(lambda: _executer(a, al.sql_pieces_plage(debut, fin, caissier, nature, critere)))
        except HTTPException as e:
            if not al.est_depassement_numerique(e.detail):
                raise
            milieu = al.moitie_de_plage(debut, fin)
            if milieu is not None:
                return (await _lire_plage(a, debut, milieu, caissier, nature, coupes, critere, illisibles)
                        + await _lire_plage(a, milieu, fin, caissier, nature, coupes, critere, illisibles))

            async def lire(sql: str) -> List[List[Any]]:
                return (await _avec_reprises(lambda: _executer(a, sql))).get("lignes") or []
            lignes = await al.lire_plage_sans_nombres_illisibles(lire, debut, fin, caissier, nature, critere, illisibles)
            if len(lignes) > al.MAX_RECUS:
                coupes.append(debut.strftime("%d/%m/%Y %Hh"))
            return al.lire_pieces(lignes)[:al.MAX_RECUS]
        lues = al.lire_pieces(vue.get("lignes") or [])
        if len(lues) <= al.MAX_RECUS and not vue.get("tronque"):
            return lues
        milieu = al.moitie_de_plage(debut, fin)
        if milieu is None:
            coupes.append(debut.strftime("%d/%m/%Y %Hh"))
            return lues[:al.MAX_RECUS]
        premiere = await _lire_plage(a, debut, milieu, caissier, nature, coupes, critere, illisibles)
        seconde = await _lire_plage(a, milieu, fin, caissier, nature, coupes, critere, illisibles)
        return premiere + seconde

    async def _maj_travail(tid: str, champs: Dict[str, Any]) -> None:
        await db.android_docs.update_one({"_id": tid}, {"$set": {**champs, "maj": datetime.now(timezone.utc).isoformat()}})

    async def _executer_travail(tid: str, a: Dict[str, Any], corps: DemandeDocument, debut: Any, fin: Any, caissier: Optional[str]) -> None:
        """Lit TOUTE la période (jours par groupes de 6 en parallèle), range le résultat par morceaux, met à jour la progression. Jamais d'arrêt silencieux : tout échec est écrit dans la fiche."""
        try:
            jours = [debut + timedelta(days=i) for i in range((fin - debut).days + 1)]
            total, fait = len(jours), 0
            echecs: List[str] = []
            coupes: List[str] = []
            illisibles: List[str] = []      # lot 665 : valeurs numériques trop grandes dans la base du client (comptées 0, signalées)
            await _maj_travail(tid, {"total": total, "fait": 0})
            if corps.type == "sans_facture":
                comptes: List[Dict[str, Any]] = []

                async def un_compte(j: Any) -> None:
                    try:
                        v = await _avec_reprises(lambda: _executer(a, al.sql_nombre_pieces_du_jour(j)))
                        comptes.append({"date": j.isoformat(), "nombre": al.lire_nombre_pieces(v.get("lignes") or [])})
                    except HTTPException as e:
                        echecs.append(f"{j.strftime('%d/%m/%Y')} ({e.detail})")
                for i in range(0, total, 8):
                    await asyncio.gather(*[un_compte(j) for j in jours[i:i + 8]])
                    fait = min(total, i + 8)
                    await _maj_travail(tid, {"fait": fait})
                if echecs:
                    await _maj_travail(tid, {"etat": "echec", "erreur": "Lecture incomplète, document non généré (un jour non lu fausserait les jours sans facture) : " + " ; ".join(echecs[:8])})
                    return
                comptes.sort(key=lambda c: c["date"])
                await _maj_travail(tid, {"etat": "termine", "fait": total, "comptes": comptes, "nombre": len(comptes)})
                return
            # historique : noms des preneurs lus UNE seule fois pour toute la période
            preneurs = await _toutes_les_fiches(a, "preneur", pages_max=6, tolerant=True)
            noms = {str(f.get("id") or ""): str(f.get("nom") or "") for f in preneurs}
            pieces: List[Dict[str, Any]] = []
            if corps.critere.strip():
                # Recherche CIBLÉE (lot 584) : le filtre est fait par HFSQL, une seule requête couvre toute la période (coupée en deux seulement si plus de 200 pièces répondent)
                d0 = datetime(debut.year, debut.month, debut.day)
                try:
                    pieces = await _lire_plage(a, d0, datetime(fin.year, fin.month, fin.day) + timedelta(days=1), caissier, corps.nature, coupes, corps.critere, illisibles)
                except HTTPException as e:
                    await _maj_travail(tid, {"etat": "echec", "erreur": f"Recherche impossible : {e.detail}"})
                    return
                total = fait = 1
            async def un_jour(j: Any) -> List[Dict[str, Any]]:
                d0 = datetime(j.year, j.month, j.day)
                try:
                    return await _lire_plage(a, d0, d0 + timedelta(days=1), caissier, corps.nature, coupes, "", illisibles)
                except HTTPException as e:
                    echecs.append(f"{j.strftime('%d/%m/%Y')} ({e.detail})")
                    return []
            if not corps.critere.strip():
                for i in range(0, total, 6):
                    for lot in await asyncio.gather(*[un_jour(j) for j in jours[i:i + 6]]):
                        pieces.extend(lot)
                    fait = min(total, i + 6)
                    await _maj_travail(tid, {"fait": fait, "nombre": len(pieces)})
            if echecs and len(echecs) == total:
                await _maj_travail(tid, {"etat": "echec", "erreur": "Aucun jour n'a pu être lu. Dernière erreur : " + echecs[-1]})
                return
            for p in pieces:
                p["preneur"] = noms.get(p["code_client"], "")
            await _avec_noms(a, pieces)
            pieces.sort(key=lambda p: (p["date_heure"], p["reference"]))
            await db.android_docs_pieces.delete_many({"travail": tid})
            for n in range(0, len(pieces), al.PIECES_PAR_PAGE):
                await db.android_docs_pieces.insert_one({"travail": tid, "page": n // al.PIECES_PAR_PAGE, "pieces": pieces[n:n + al.PIECES_PAR_PAGE]})
            await _maj_travail(tid, {"etat": "termine", "fait": total, "nombre": len(pieces), "pages": (len(pieces) + al.PIECES_PAR_PAGE - 1) // al.PIECES_PAR_PAGE,
                                     # lot 665 : les valeurs illisibles sont annoncées avec les jours non lus (le téléphone les affiche déjà en rouge)
                                     "jours_non_lus": (echecs + illisibles)[:30], "valeurs_illisibles": illisibles[:30], "heures_coupees": coupes[:30]})
        except asyncio.CancelledError:
            await _maj_travail(tid, {"etat": "annule", "erreur": "Annulé."})
            raise
        except Exception as e:  # noqa: BLE001
            logger.warning("[android] document %s en échec", tid, exc_info=True)
            await _maj_travail(tid, {"etat": "echec", "erreur": f"Erreur inattendue : {str(e)[:200]}"})
        finally:
            _travaux.pop(tid, None)

    @api.post("/android/caisse/document/demarrer", tags=["Loois mobile (Android)"])
    async def document_demarrer(corps: DemandeDocument, s: Dict[str, Any] = Depends(_session)):
        """Lance la lecture complète d'une période EN ARRIÈRE-PLAN sur SAWALI (le téléphone peut se mettre en veille) ; le téléphone interroge ensuite l'état puis récupère le résultat."""
        if corps.type not in ("historique", "sans_facture"):
            raise HTTPException(status_code=422, detail="Type inconnu : historique ou sans_facture.")
        if corps.nature not in al.NATURES_PIECES:
            raise HTTPException(status_code=422, detail="Nature inconnue : tous, recus ou factures.")
        if corps.type == "sans_facture":
            if not s["d"].get("caisse"):
                raise HTTPException(status_code=403, detail="La caisse n'est pas disponible pour cette zone.")
            if not s["d"].get("administrateur"):
                raise HTTPException(status_code=403, detail="Les jours sans facture sont réservés à l'administrateur.")
            caissier = None
        else:
            caissier = _caissier(s, DemandeJour(caissier=corps.caissier))
        try:
            debut, fin = al.periode_valide(corps.debut, corps.fin, al.PERIODE_DOCUMENT_JOURS_MAX)
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e))
        a = s["appareil"]
        await _client_en_ligne(a)
        limite = (datetime.now(timezone.utc) - timedelta(hours=al.DUREE_DOCUMENT_H)).isoformat()
        anciens = await db.android_docs.find({"cree": {"$lt": limite}}, {"_id": 1}).to_list(200)
        for an in anciens:                                                      # ménage : résultats de plus de 24 h
            await db.android_docs_pieces.delete_many({"travail": an["_id"]})
            await db.android_docs.delete_one({"_id": an["_id"]})
        if await db.android_docs.find_one({"appareil": a["id"], "etat": "en_cours"}):
            raise HTTPException(status_code=409, detail="Une préparation est déjà en cours pour cet appareil : attendez sa fin ou annulez-la.")
        tid = hashlib.sha256(f"{a['id']}{time.time_ns()}".encode()).hexdigest()[:24]
        await db.android_docs.insert_one({"_id": tid, "appareil": a["id"], "login": s["login"], "type": corps.type, "debut": debut.isoformat(), "fin": fin.isoformat(), "nature": corps.nature,
                                          "etat": "en_cours", "fait": 0, "total": (fin - debut).days + 1, "nombre": 0, "cree": datetime.now(timezone.utc).isoformat()})
        _travaux[tid] = asyncio.get_event_loop().create_task(_executer_travail(tid, a, corps, debut, fin, caissier))
        await _journal(a, s["login"], "document_demarrer", f"{corps.type} {debut}→{fin} {corps.nature}", "ok")
        return {"travail": tid}

    async def _travail_du_demandeur(corps: DemandeTravail, s: Dict[str, Any]) -> Dict[str, Any]:
        t = await db.android_docs.find_one({"_id": corps.travail})
        if not t or t.get("appareil") != s["appareil"]["id"] or t.get("login") != s["login"]:
            raise HTTPException(status_code=404, detail="Préparation introuvable (peut-être effacée après 24 h).")
        if t.get("etat") == "en_cours" and corps.travail not in _travaux:        # le serveur a redémarré pendant la lecture
            await _maj_travail(corps.travail, {"etat": "echec", "erreur": "Préparation interrompue par un redémarrage du serveur SAWALI. Relancez-la."})
            t = await db.android_docs.find_one({"_id": corps.travail})
        return t

    @api.post("/android/caisse/document/etat", tags=["Loois mobile (Android)"])
    async def document_etat(corps: DemandeTravail, s: Dict[str, Any] = Depends(_session)):
        t = await _travail_du_demandeur(corps, s)
        return {"etat": t["etat"], "fait": t.get("fait", 0), "total": t.get("total", 0), "nombre": t.get("nombre", 0), "pages": t.get("pages", 0), "type": t["type"],
                "erreur": t.get("erreur", ""), "jours_non_lus": t.get("jours_non_lus", []), "valeurs_illisibles": t.get("valeurs_illisibles", []), "heures_coupees": t.get("heures_coupees", []), "comptes": t.get("comptes", [])}

    @api.post("/android/caisse/document/page", tags=["Loois mobile (Android)"])
    async def document_page(corps: DemandeTravail, s: Dict[str, Any] = Depends(_session)):
        """Une page (1000 pièces) du résultat d'un historique terminé."""
        t = await _travail_du_demandeur(corps, s)
        if t.get("etat") != "termine":
            raise HTTPException(status_code=409, detail="La préparation n'est pas terminée.")
        morceau = await db.android_docs_pieces.find_one({"travail": corps.travail, "page": corps.page}, {"_id": 0})
        return {"page": corps.page, "pieces": (morceau or {}).get("pieces", [])}

    @api.post("/android/caisse/document/annuler", tags=["Loois mobile (Android)"])
    async def document_annuler(corps: DemandeTravail, s: Dict[str, Any] = Depends(_session)):
        t = await _travail_du_demandeur(corps, s)
        tache = _travaux.get(corps.travail)
        if tache:
            tache.cancel()
        elif t.get("etat") == "en_cours":
            await _maj_travail(corps.travail, {"etat": "annule", "erreur": "Annulé."})
        return {"ok": True}

    @api.post("/android/caisse/recu/biolog", tags=["Loois mobile (Android)"])
    async def recu_biolog(corps: DemandeRecu, s: Dict[str, Any] = Depends(_session)):
        """Lot 585 — données du reçu à imprimer AU FORMAT BIOLOG (administrateur seulement) : en-tête de la clinique, patient, dossier, mode de paiement, validité. Lecture seule, tolérante."""
        if not s["d"].get("caisse"):
            raise HTTPException(status_code=403, detail="La caisse n'est pas disponible pour cette zone.")
        if not s["d"].get("administrateur"):
            raise HTTPException(status_code=403, detail="L'impression au format Biolog est réservée à l'administrateur.")
        reference = corps.reference.strip()
        if not al.reference_valide(reference):
            raise HTTPException(status_code=422, detail="Référence invalide : « R-… » (reçu) ou « 0461/2026 » (facture d'hospitalisation).")
        a = s["appareil"]
        await _client_en_ligne(a)
        entete, dossier_regle, paiement, validite, doc = await asyncio.gather(
            _executer(a, al.sql_entete_clinique(), tolerant=True), _executer(a, al.sql_dossier_et_regle(reference), tolerant=True),
            _executer(a, al.sql_type_paiement(reference), tolerant=True), _executer(a, al.sql_validite_recu(reference), tolerant=True),
            _executer(a, al.sql_autres_parametres_doc(), tolerant=True))             # lot 586 : lignes d'en-tête et signature du DG
        dr = dossier_regle.get("lignes") or []
        # Lot 678 : l'ID Patient de la vente (Matricule) désigne le patient ; le dossier ne sert que si cet ID est vide
        matricule = str(dr[0][2] or "").strip() if dr and len(dr[0]) > 2 else ""
        sql_p = None if matricule else al.sql_patient_du_dossier(str(dr[0][0]) if dr and dr[0] else "")
        patient_dossier = await _executer(a, sql_p, tolerant=True) if sql_p else {"lignes": []}
        lignes_pd = patient_dossier.get("lignes") or []
        sql_pat = al.sql_patient(matricule or (str(lignes_pd[0][0]) if lignes_pd and lignes_pd[0] else ""))
        patient = await _executer(a, sql_pat, tolerant=True) if sql_pat else {"lignes": []}
        donnees = al.lire_donnees_biolog(entete.get("lignes") or [], dr, lignes_pd, patient.get("lignes") or [], paiement.get("lignes") or [], validite.get("lignes") or [],
                                       al.lire_autres_parametres_doc(doc.get("colonnes") or [], doc.get("lignes") or []))
        await _journal(a, s["login"], "recu_biolog", reference, "ok")
        return donnees

    class DemandeLogo(BaseModel):
        sha: str = Field("", max_length=64)           # empreinte du logo déjà gardé sur le téléphone : si elle est à jour, l'image n'est pas renvoyée

    @api.post("/android/doc/logo", tags=["Loois mobile (Android)"])
    async def logo_clinique(corps: DemandeLogo, s: Dict[str, Any] = Depends(_session)):
        """Lot 587 — logo de la clinique (AutresParamètresDOC) du client de l'appareil, lu UNE fois chez le client puis gardé 12 h sur SAWALI (par code client) ; le téléphone le garde aussi et ne le
        retélécharge que s'il a changé. Administrateur seulement (réservé à l'impression au format Biolog)."""
        if not s["d"].get("caisse") or not s["d"].get("administrateur"):
            raise HTTPException(status_code=403, detail="Le logo n'est lu que pour l'impression au format Biolog (administrateur).")
        a = s["appareil"]
        cle, t = a["client_code"], time.monotonic()
        if cle not in _cache_logo or _cache_logo[cle][0] < t:
            await _client_en_ligne(a)
            vue = await _executer(a, al.sql_logo(), tolerant=True)
            octets = al.assembler_logo(vue.get("lignes") or [])
            _cache_logo[cle] = (t + (CACHE_LOGO_S if octets else 60), octets, hashlib.sha256(octets).hexdigest() if octets else "")
        _, octets, sha = _cache_logo[cle]
        if not octets:
            return {"present": False, "sha": "", "logo": None}
        return {"present": True, "sha": sha, "logo": None if corps.sha == sha else base64.b64encode(octets).decode()}

    @api.post("/android/caisse/recu", tags=["Loois mobile (Android)"])
    async def detail_recu(corps: DemandeRecu, s: Dict[str, Any] = Depends(_session)):
        if not s["d"].get("caisse"):
            raise HTTPException(status_code=403, detail="La caisse n'est pas disponible pour cette zone.")
        reference = corps.reference.strip()
        if not al.reference_valide(reference):
            raise HTTPException(status_code=422, detail="Référence invalide : « R-… » (reçu) ou « 0461/2026 » (facture d'hospitalisation).")
        a = s["appareil"]
        await _client_en_ligne(a)
        entete, lignes, (clinique, prestations), infos_v = await asyncio.gather(_executer(a, al.sql_entete_recu(reference)), _executer(a, al.sql_lignes_recu(reference)), _referentiel(a),
                                                                                  _executer(a, al.sql_infos_recu(reference), tolerant=True))      # lot 490 : VID, réglé, visé (lecture tolérante)
        recus = al.lire_recus(entete.get("lignes") or [])
        if not recus:
            raise HTTPException(status_code=404, detail="Reçu introuvable.")
        recu = (await _avec_noms(a, recus[:1]))[0]
        if not al.est_facture_hospi(reference) and not s["d"].get("voir_tous_les_recus") and recu["caissier"].strip().upper() != s["login"].upper():
            await _journal(a, s["login"], "detail_recu", reference, "refuse")
            raise HTTPException(status_code=403, detail="Ce reçu appartient à un autre caissier.")
        brutes = lignes.get("lignes") or []
        codes = sorted({str(l[0]).strip() for l in brutes if l and str(l[0]).strip()})
        ids = sorted({str(l[1]).strip() for l in brutes if len(l) > 1 and str(l[1]).strip()})
        q_des, q_med = al.sql_designations(codes), al.sql_medecins(ids)
        des_v, med_v = await asyncio.gather(_executer(a, q_des, tolerant=True) if q_des else _vide(), _executer(a, q_med, tolerant=True) if q_med else _vide())
        designations = {str(l[0]).strip(): str(l[1]).strip() for l in (des_v.get("lignes") or []) if len(l) > 1}
        medecins = {str(l[0]).strip(): " ".join(x for x in (str(l[1]).strip(), str(l[2]).strip() if len(l) > 2 else "") if x) for l in (med_v.get("lignes") or [])}
        details = al.lire_lignes_recu(brutes, designations, medecins, prestations, clinique, al.date_vente(recu["date_heure_iso"].replace("T", " ")))
        await _journal(a, s["login"], "detail_recu", reference, "ok")
        return {"recu": recu, "lignes": details, "total": round(sum(l["montant"] for l in details), 2), "validite_clinique": clinique, "a_corriger": any(l["necessite_correction"] for l in details),
                "infos": al.lire_infos_recu(infos_v.get("lignes") or [])}

    @api.post("/android/caisse/recu/modifier", tags=["Loois mobile (Android)"])
    async def modifier_recu(corps: DemandeModifRecu, s: Dict[str, Any] = Depends(_session)):
        """Lots 492-493 — le SUPERVISEUR (administrateur de l'espace, jamais le laboratoire) change « Réglé », « Visée » et / ou les parts assuré / assureur (l'une donnée, l'autre déduite du total) d'un reçu ou d'une facture d'hospitalisation ; la modification est
        écrite dans la base HFSQL du client par une machine du client (file « SQL à distance », contrôle « Prudent »), RELUE pour confirmation, et journalisée (ancienne → nouvelle valeur)."""
        d = s["d"]
        if not d.get("caisse"):
            raise HTTPException(status_code=403, detail="La caisse n'est pas disponible pour cette zone.")
        a = s["appareil"]
        reference = corps.reference.strip()
        if not al.reference_valide(reference):
            raise HTTPException(status_code=422, detail="Référence invalide : « R-… » (reçu) ou « 0461/2026 » (facture d'hospitalisation).")
        if not d.get("administrateur") or d.get("consultation_seule"):
            await _journal(a, s["login"], "modifier_recu", reference, "refuse")
            raise HTTPException(status_code=403, detail="Seul le superviseur peut modifier « Réglé » et « Visé ».")
        if corps.regle is None and corps.vise is None and corps.part_assure is None and corps.part_assureur is None and corps.date_vente is None:
            raise HTTPException(status_code=422, detail="Rien à modifier : choisissez « Réglé », « Visé » et / ou une part.")
        await _client_en_ligne(a)
        entete, avant_v = await asyncio.gather(_executer(a, al.sql_entete_recu(reference)), _executer(a, al.sql_infos_recu(reference)))
        recus_avant = al.lire_recus(entete.get("lignes") or [])
        if not recus_avant:
            raise HTTPException(status_code=404, detail="Reçu introuvable.")
        avant = al.lire_infos_recu(avant_v.get("lignes") or [])
        recu_avant = recus_avant[0]
        # Parts : une seule donnée = l'autre est déduite du MONTANT TOTAL (colonne Montant) ; contrôles de cohérence avant toute écriture
        parts = None
        if corps.part_assure is not None or corps.part_assureur is not None:
            try:
                parts = al.parts_deduites(avant["montant_total"], corps.part_assure, corps.part_assureur)
            except ValueError as e:
                raise HTTPException(status_code=422, detail=str(e))
            if abs(parts[0] - recu_avant["part_assure"]) < 0.005 and abs(parts[1] - recu_avant["part_assureur"]) < 0.005:
                parts = None                                                                              # mêmes parts qu'avant : rien à écrire pour elles
        # Date de vente : jamais après la date système ; l'HEURE d'origine est conservée ; même jour = rien à écrire
        nouvelle_date = None
        if corps.date_vente is not None:
            try:
                jour = al.date_vente_valide(corps.date_vente, datetime.now(timezone.utc).date())
            except ValueError as e:
                raise HTTPException(status_code=422, detail=str(e))
            origine = datetime.strptime(recu_avant["date_heure_iso"], "%Y-%m-%dT%H:%M:%S") if recu_avant["date_heure_iso"] else None
            if origine is None:
                raise HTTPException(status_code=422, detail="La date de vente actuelle est illisible : impossible de la modifier.")
            if jour != origine.date():
                nouvelle_date = datetime.combine(jour, origine.time())
        nouveau_regle = avant["regle"] if corps.regle is None else corps.regle
        nouveau_vise = avant["vise"] if corps.vise is None else corps.vise
        regle_change = corps.regle is not None and corps.regle != avant["regle"]
        vise_change = corps.vise is not None and corps.vise != avant["vise"]
        if not regle_change and not vise_change and parts is None and nouvelle_date is None:
            raise HTTPException(status_code=422, detail="Aucun changement : ces valeurs sont déjà enregistrées.")
        detail = f"{reference} réglé {avant['regle']}→{nouveau_regle} visé {avant['vise']}→{nouveau_vise}"
        if parts is not None:
            detail += f" assuré {recu_avant['part_assure']:g}→{parts[0]:g} assureur {recu_avant['part_assureur']:g}→{parts[1]:g} (total {avant['montant_total']:g})"
        if nouvelle_date is not None:
            detail += f" date {recu_avant['date_vente']}→{nouvelle_date.date().isoformat()}"
        try:
            await _executer(a, al.sql_modifier_recu(reference, corps.regle if regle_change else None, corps.vise if vise_change else None,
                                                    parts[0] if parts else None, parts[1] if parts else None, nouvelle_date))
        except HTTPException as e:
            await _journal(a, s["login"], "modifier_recu", detail, f"erreur {e.status_code}")
            raise
        # Relecture : on n'affirme « enregistré » que si la base le confirme (réglé, visé ET parts)
        entete_apres, infos_apres_v = await asyncio.gather(_executer(a, al.sql_entete_recu(reference)), _executer(a, al.sql_infos_recu(reference)))
        apres = al.lire_infos_recu(infos_apres_v.get("lignes") or [])
        recus_apres = al.lire_recus(entete_apres.get("lignes") or [])
        recu_apres = recus_apres[0] if recus_apres else recu_avant
        confirme = apres["regle"] == nouveau_regle and apres["vise"] == nouveau_vise
        if parts is not None:
            confirme = confirme and abs(recu_apres["part_assure"] - parts[0]) < 0.01 and abs(recu_apres["part_assureur"] - parts[1]) < 0.01
        if nouvelle_date is not None:
            confirme = confirme and recu_apres["date_vente"] == nouvelle_date.date().isoformat()
        await _journal(a, s["login"], "modifier_recu", detail, "ok" if confirme else "non confirmé")
        if not confirme:
            raise HTTPException(status_code=502, detail="La modification a été envoyée mais la base ne la confirme pas : rouvrez le reçu pour vérifier.")
        return {"reference": reference, "infos": apres, "recu": (await _avec_noms(a, [recu_apres]))[0]}

    # ------------------------------------------------------------------------------------------------------------------ lot 510 : comptes des médecins (table MédecinT)
    def _superviseur_medecins(s: Dict[str, Any]) -> Dict[str, Any]:
        """Liste, ajout, modification, inactivation et suppression des médecins : le SUPERVISEUR seul (administrateur de l'espace, jamais le laboratoire) ; il y va des commissions et retenues."""
        d = s["d"]
        if not d.get("medecins"):
            raise HTTPException(status_code=403, detail="Seul le superviseur de Biolog peut gérer les comptes des médecins (Aizenta n'a pas de médecins).")
        return s["appareil"]

    async def _tous_les_medecins(a: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], bool]:
        """Médecins lus et « liste tronquée ? » (le client ne renvoie que 200 lignes : au-delà, aucune décision ne se prend sur la liste partielle)."""
        etat = await _executer(a, al.sql_liste_medecins())
        return al.lire_medecins(etat.get("lignes") or []), bool(etat.get("tronque"))

    async def _domaines(a: Dict[str, Any]) -> List[Dict[str, str]]:
        """Spécialités permises [{code, libelle}] : table « Prestations » (code = Prestation, libellé = Intitulé), à défaut la table « Domaine »."""
        liste = al.lire_domaines((await _executer(a, al.sql_domaines_medecin(), tolerant=True)).get("lignes") or [])
        return liste or al.lire_domaines((await _executer(a, al.sql_domaines_secours(), tolerant=True)).get("lignes") or [])

    @api.post("/android/medecins/liste", tags=["Loois mobile (Android)"])
    async def medecins_liste(corps: DemandeMedecins = Body(default_factory=DemandeMedecins), s: Dict[str, Any] = Depends(_session)):
        """Lot 510 — liste des médecins (recherche sur le code, le nom, les prénoms ou la spécialité, sans tenir compte des accents ni des majuscules) ; actifs en premier, puis par nom."""
        a = _superviseur_medecins(s)
        await _client_en_ligne(a)
        medecins, tronque_serveur = await _tous_les_medecins(a)
        if tronque_serveur and corps.recherche.strip():          # plus de 200 médecins : la recherche est faite par HFSQL, pas sur une liste partielle
            medecins = al.lire_medecins((await _executer(a, al.sql_recherche_medecins(corps.recherche))).get("lignes") or [])
        # Spécialités : table « Prestations » (code enregistré, intitulé affiché) ; à défaut les codes déjà utilisés par des médecins
        domaines = await _domaines(a) or [{"code": c, "libelle": c} for c in sorted({m["domaine"] for m in medecins if m["domaine"]}, key=str.lower)]
        medecins = al.avec_libelles(medecins, domaines)
        cible = al.identite_normalisee(corps.recherche, "")
        trouves = [m for m in medecins if (not corps.actifs_seulement or m["en_activite"])
                   and (not cible or cible in al.identite_normalisee(f"{m['id']} {m['titre']} {m['nom']} {m['prenoms']} {m['domaine_libelle']}", ""))]
        trouves.sort(key=lambda m: (not m["en_activite"], al.identite_normalisee(m["nom"], m["prenoms"])))
        await _journal(a, s["login"], "medecins_liste", corps.recherche[:40], "ok")
        return {"medecins": trouves[:MAX_MEDECINS_LISTE], "total": len(trouves), "tronque": len(trouves) > MAX_MEDECINS_LISTE or (tronque_serveur and not corps.recherche.strip()), "domaines": domaines}

    @api.post("/android/medecins/enregistrer", tags=["Loois mobile (Android)"])
    async def medecin_enregistrer(corps: DemandeMedecin, s: Dict[str, Any] = Depends(_session)):
        """Lot 510 — AJOUTE (id vide : code attribué par le serveur, refus si un médecin de même nom et prénoms existe) ou MODIFIE un médecin (le code n'est jamais modifiable) ; écrit dans HFSQL, RELU pour confirmation, journalisé."""
        a = _superviseur_medecins(s)
        try:
            m = al.medecin_valide(corps.model_dump())
        except (ValueError, TypeError) as e:
            raise HTTPException(status_code=422, detail=str(e))
        identifiant = corps.id.strip()
        if identifiant and not al.identifiant_medecin_valide(identifiant):
            raise HTTPException(status_code=422, detail="Code médecin invalide.")
        await _client_en_ligne(a)
        medecins, tronque_serveur = await _tous_les_medecins(a)
        # La spécialité est un choix FINI (table des domaines) : une valeur inconnue est refusée, sauf celle que le médecin a déjà
        if m["domaine"]:
            domaines = await _domaines(a)
            connus = {d["code"] for d in domaines}
            actuel = next((x["domaine"] for x in medecins if x["id"] == identifiant), "") if identifiant else ""
            if connus and m["domaine"] not in connus and m["domaine"] != actuel:
                raise HTTPException(status_code=422, detail=f"Spécialité inconnue : « {m['domaine']} ». Choisissez-la dans la liste.")
        if tronque_serveur:                                       # liste partielle : doublon cherché par HFSQL (même début de nom), prochain code = le plus grand code existant + 1
            medecins = al.lire_medecins((await _executer(a, al.sql_medecins_nom_proche(m["nom"]))).get("lignes") or [])
        doublon = al.medecin_doublon(m["nom"], m["prenoms"], medecins, identifiant)
        if doublon:
            await _journal(a, s["login"], "medecin_enregistrer", f"doublon {doublon['id']}", "refuse")
            raise HTTPException(status_code=409, detail=f"Un médecin de même nom existe déjà : {doublon['titre']} {doublon['nom']} {doublon['prenoms']} (code {doublon['id']}).".replace("  ", " "))
        if identifiant:
            if not any(x["id"] == identifiant for x in medecins) and not al.lire_medecins((await _executer(a, al.sql_un_medecin(identifiant))).get("lignes") or []):
                raise HTTPException(status_code=404, detail="Médecin introuvable.")
            sql, action, nouveau = al.sql_modifier_medecin(identifiant, m), "modifier", False
        else:
            if tronque_serveur:
                dernier = (await _executer(a, al.sql_dernier_identifiant_medecin())).get("lignes") or [[""]]
                medecins = [{"id": str(dernier[0][0] or "").strip()}]
            identifiant, nouveau = al.prochain_identifiant_medecin(medecins), True
            sql, action = al.sql_inserer_medecin(identifiant, m), "ajouter"
        try:
            await _executer(a, sql)
        except HTTPException as e:
            await _journal(a, s["login"], "medecin_enregistrer", f"{action} {identifiant}", f"erreur {e.status_code}")
            raise
        relu = al.lire_medecins((await _executer(a, al.sql_un_medecin(identifiant))).get("lignes") or [])
        ok = bool(relu) and al.identite_normalisee(relu[0]["nom"], relu[0]["prenoms"]) == al.identite_normalisee(m["nom"], m["prenoms"]) and relu[0]["en_activite"] == m["en_activite"]
        await _journal(a, s["login"], "medecin_enregistrer", f"{action} {identifiant}", "ok" if ok else "non confirmé")
        if not ok:
            raise HTTPException(status_code=502, detail="L'enregistrement a été envoyé mais la base ne le confirme pas : actualisez la liste pour vérifier.")
        al.avec_libelles(relu, await _domaines(a))
        return {"medecin": relu[0], "ajoute": nouveau}

    @api.post("/android/medecins/activite", tags=["Loois mobile (Android)"])
    async def medecin_activite(corps: DemandeActiviteMedecin, s: Dict[str, Any] = Depends(_session)):
        """Lot 510 — INACTIVE ou réactive un médecin (« En activité ») ; relu pour confirmation. C'est la voie à préférer à la suppression."""
        a = _superviseur_medecins(s)
        identifiant = corps.id.strip()
        if not al.identifiant_medecin_valide(identifiant):
            raise HTTPException(status_code=422, detail="Code médecin invalide.")
        await _client_en_ligne(a)
        avant = al.lire_medecins((await _executer(a, al.sql_un_medecin(identifiant))).get("lignes") or [])
        if not avant:
            raise HTTPException(status_code=404, detail="Médecin introuvable.")
        if avant[0]["en_activite"] == corps.en_activite:
            raise HTTPException(status_code=422, detail="Aucun changement : ce médecin est déjà " + ("en activité." if corps.en_activite else "inactif."))
        await _executer(a, al.sql_activite_medecin(identifiant, corps.en_activite))
        apres = al.lire_medecins((await _executer(a, al.sql_un_medecin(identifiant))).get("lignes") or [])
        ok = bool(apres) and apres[0]["en_activite"] == corps.en_activite
        await _journal(a, s["login"], "medecin_activite", f"{identifiant} {'activé' if corps.en_activite else 'inactivé'}", "ok" if ok else "non confirmé")
        if not ok:
            raise HTTPException(status_code=502, detail="Le changement a été envoyé mais la base ne le confirme pas : actualisez la liste.")
        al.avec_libelles(apres, await _domaines(a))
        return {"medecin": apres[0]}

    @api.post("/android/medecins/supprimer", tags=["Loois mobile (Android)"])
    async def medecin_supprimer(corps: DemandeIdMedecin, s: Dict[str, Any] = Depends(_session)):
        """Lot 510 — SUPPRIME un médecin, SEULEMENT s'il n'est utilisé nulle part (lignes de reçus, médecins du jour) : sinon refus (409) et on propose de l'inactiver. Relu pour confirmation."""
        a = _superviseur_medecins(s)
        identifiant = corps.id.strip()
        if not al.identifiant_medecin_valide(identifiant):
            raise HTTPException(status_code=422, detail="Code médecin invalide.")
        await _client_en_ligne(a)
        avant = al.lire_medecins((await _executer(a, al.sql_un_medecin(identifiant))).get("lignes") or [])
        if not avant:
            raise HTTPException(status_code=404, detail="Médecin introuvable.")
        lignes, jour = await asyncio.gather(_executer(a, al.sql_usage_medecin_lignes(identifiant)), _executer(a, al.sql_usage_medecin_jour(identifiant), tolerant=True))
        utilisations = int(al.nombre((lignes.get("lignes") or [[0]])[0][0] if lignes.get("lignes") else 0)) + int(al.nombre((jour.get("lignes") or [[0]])[0][0] if jour.get("lignes") else 0))
        if utilisations > 0:
            await _journal(a, s["login"], "medecin_supprimer", f"{identifiant} utilisé {utilisations}", "refuse")
            raise HTTPException(status_code=409, detail=f"Ce médecin est utilisé ({utilisations} enregistrement(s) de reçus ou de présence) : il ne peut pas être supprimé. Inactivez-le plutôt.")
        await _executer(a, al.sql_supprimer_medecin(identifiant))
        apres = al.lire_medecins((await _executer(a, al.sql_un_medecin(identifiant))).get("lignes") or [])
        ok = not apres
        m = avant[0]
        await _journal(a, s["login"], "medecin_supprimer", f"{identifiant} {m['nom']}"[:100], "ok" if ok else "non confirmé")
        if not ok:
            raise HTTPException(status_code=502, detail="La suppression a été envoyée mais la base ne la confirme pas : actualisez la liste.")
        return {"supprime": identifiant}

    # ------------------------------------------------------------------------------------------------------------------ lot 513 : menu « Tiers » (tables Assurance et PreneurC)
    def _superviseur_tiers(s: Dict[str, Any]) -> Dict[str, Any]:
        """Assurances et preneurs en charge pèsent sur les prises en charge des reçus : le SUPERVISEUR de Biolog seul (même règle que les médecins)."""
        if not s["d"].get("tiers"):
            raise HTTPException(status_code=403, detail="Seul le superviseur de Biolog peut gérer les assurances et les preneurs en charge.")
        return s["appareil"]

    def _type_tiers(t: str) -> str:
        if not al.tiers_type_valide(t):
            raise HTTPException(status_code=422, detail="Type inconnu : « assurance » ou « preneur ».")
        return t

    async def _page_fiches(a: Dict[str, Any], t: str, decalage: int = 0, recherche: str = "") -> Tuple[List[Dict[str, Any]], bool]:
        """Une page de 200 fiches et « y a-t-il une suite ? » (page pleine)."""
        etat = await _executer(a, al.sql_liste_tiers(t, decalage, recherche))
        lignes = etat.get("lignes") or []
        return al.lire_tiers(t, lignes), len(lignes) >= al.PAGE_TIERS

    async def _toutes_les_fiches(a: Dict[str, Any], t: str, pages_max: int = 6, tolerant: bool = False) -> List[Dict[str, Any]]:
        """Toutes les fiches (jusqu'à `pages_max` pages de 200) : listes de choix internes (assurances, formes juridiques)."""
        sortie: List[Dict[str, Any]] = []
        for p in range(pages_max):
            etat = await _executer(a, al.sql_liste_tiers(t, p * al.PAGE_TIERS), tolerant=tolerant)
            lignes = etat.get("lignes") or []
            sortie += al.lire_tiers(t, lignes)
            if len(lignes) < al.PAGE_TIERS:
                break
        return sortie

    async def _assurances_choix(a: Dict[str, Any]) -> List[Dict[str, str]]:
        """Assurances proposées dans la fiche d'un preneur (liste FINIE : règle 10) : [{code, libelle}] par nom ; vide si la table est illisible."""
        fiches = await _toutes_les_fiches(a, "assurance", tolerant=True)
        return sorted(({"code": f["id"], "libelle": f"{f['nom'] or f['id']} ({f['ppc']}%)"} for f in fiches if f["id"]), key=lambda x: al.identite_normalisee(x["libelle"], ""))

    @api.post("/android/tiers/liste", tags=["Loois mobile (Android)"])
    async def tiers_liste(corps: DemandeListeTiers, s: Dict[str, Any] = Depends(_session)):
        """Lot 513 — UNE PAGE (200 fiches, `decalage` = fiches déjà reçues) d'une table de tiers, triée par nom ; recherche faite par HFSQL sur le code et le nom de TOUTE la table. `a_suite` = page pleine (d'autres fiches suivent). Première page : assurances → souscripteurs affiliés ; preneurs → assurances proposées et formes juridiques."""
        a = _superviseur_tiers(s)
        t = _type_tiers(corps.type)
        await _client_en_ligne(a)
        fiches, a_suite = await _page_fiches(a, t, corps.decalage, corps.recherche)
        fiches.sort(key=lambda f: al.identite_normalisee(f["nom"], ""))
        reponse: Dict[str, Any] = {"type": t, "fiches": fiches, "decalage": corps.decalage, "suivant": corps.decalage + len(fiches), "a_suite": a_suite, "recherche": corps.recherche.strip()}
        if corps.decalage == 0:                                   # listes annexes : une seule fois, avec la première page
            if t == "assurance":
                affilies: List[Dict[str, Any]] = []
                for p in range(6):
                    lignes = (await _executer(a, al.sql_souscripteurs(p * al.PAGE_TIERS), tolerant=True)).get("lignes") or []
                    affilies += al.lire_souscripteurs(lignes)
                    if len(lignes) < al.PAGE_TIERS:
                        break
                reponse["souscripteurs"] = affilies
            else:
                reponse["assurances"] = await _assurances_choix(a)
                reponse["formes_juridiques"] = sorted({f["forme_juridique"] for f in await _toutes_les_fiches(a, t) if f["forme_juridique"]}, key=lambda x: al.identite_normalisee(x, ""))
        await _journal(a, s["login"], "tiers_liste", f"{t} {corps.recherche[:30]}", "ok")
        return reponse

    @api.post("/android/tiers/enregistrer", tags=["Loois mobile (Android)"])
    async def tiers_enregistrer(corps: DemandeTiers, s: Dict[str, Any] = Depends(_session)):
        """Lot 513 — CRÉE (nouveau = vrai : code ATTRIBUÉ par le serveur, refus si un nom identique existe) ou MODIFIE une fiche (le code n'est jamais modifiable) ; écrit dans HFSQL, RELU pour confirmation, journalisé."""
        a = _superviseur_tiers(s)
        t = _type_tiers(corps.type)
        try:
            d = al.tiers_valide(t, corps.model_dump())
        except (ValueError, TypeError) as e:
            raise HTTPException(status_code=422, detail=str(e))
        code = corps.id.strip()
        if not corps.nouveau and not al.code_tiers_valide(code):
            raise HTTPException(status_code=422, detail="Code de la fiche manquant ou invalide.")
        await _client_en_ligne(a)
        # Le preneur ne peut dépendre que d'une assurance EXISTANTE (liste finie) ; celle qu'il a déjà reste permise
        if t == "preneur" and d["code_assurance"]:
            connues = {c["code"] for c in await _assurances_choix(a)}
            actuel = ""
            if not corps.nouveau:
                deja = al.lire_tiers(t, (await _executer(a, al.sql_un_tiers(t, code))).get("lignes") or [])
                actuel = deja[0]["code_assurance"] if deja else ""
            if connues and d["code_assurance"] not in connues and d["code_assurance"] != actuel:
                raise HTTPException(status_code=422, detail=f"Assurance inconnue : « {d['code_assurance']} ». Choisissez-la dans la liste.")
        fiches = al.lire_tiers(t, (await _executer(a, al.sql_nom_proche_tiers(t, d["nom"]))).get("lignes") or [])      # doublon de nom cherché par HFSQL (même début de nom) : pas besoin de lire toute la table
        doublon = al.tiers_doublon(d["nom"], fiches, code if not corps.nouveau else "")
        if doublon:
            await _journal(a, s["login"], "tiers_enregistrer", f"{t} doublon {doublon['id']}", "refuse")
            raise HTTPException(status_code=409, detail=f"Un(e) {al.TIERS[t]['libelle']} de même nom existe déjà : {doublon['nom']} (code {doublon['id']}).")
        if corps.nouveau:
            # Code attribué automatiquement : premier candidat libre (nom sans pourcentage, puis avec pourcentage, puis avec numéro)
            code = ""
            for candidat in al.candidats_code(d["nom"], d["ppc"]):
                if not al.lire_tiers(t, (await _executer(a, al.sql_un_tiers(t, candidat))).get("lignes") or []):
                    code = candidat
                    break
            if not code:
                raise HTTPException(status_code=409, detail="Aucun code libre n'a pu être attribué : changez légèrement le nom.")
            sql, action = al.sql_inserer_tiers(t, code, d), "ajouter"
        else:
            if not al.lire_tiers(t, (await _executer(a, al.sql_un_tiers(t, code))).get("lignes") or []):
                raise HTTPException(status_code=404, detail="Fiche introuvable.")
            sql, action = al.sql_modifier_tiers(t, code, d), "modifier"
        try:
            await _executer(a, sql)
        except HTTPException as e:
            await _journal(a, s["login"], "tiers_enregistrer", f"{t} {action} {code}", f"erreur {e.status_code}")
            raise
        relu = al.lire_tiers(t, (await _executer(a, al.sql_un_tiers(t, code))).get("lignes") or [])
        ok = bool(relu) and al.identite_normalisee(relu[0]["nom"], "") == al.identite_normalisee(d["nom"], "") and relu[0]["ppc"] == d["ppc"]
        await _journal(a, s["login"], "tiers_enregistrer", f"{t} {action} {code}", "ok" if ok else "non confirmé")
        if not ok:
            raise HTTPException(status_code=502, detail="L'enregistrement a été envoyé mais la base ne le confirme pas : actualisez la liste pour vérifier.")
        return {"fiche": relu[0], "ajoute": corps.nouveau, "type": t}

    @api.post("/android/caisse/recu/recherche", tags=["Loois mobile (Android)"])
    async def recherche_recu(corps: DemandeRecherche, s: Dict[str, Any] = Depends(_session)):
        """Lot 490 — retrouver un reçu par son numéro (complet ou fin du numéro). Un caissier ne retrouve que SES reçus ; l'ouverture se fait ensuite par /android/caisse/recu."""
        if not s["d"].get("caisse"):
            raise HTTPException(status_code=403, detail="La caisse n'est pas disponible pour cette zone.")
        n = al.numero_recherche(corps.numero)
        if n is None:
            raise HTTPException(status_code=422, detail="Tapez le numéro du reçu (« R-202630889 », « 202630889 » ou la fin du numéro, 3 chiffres au moins) ou d'une facture d'hospitalisation (« 0461/2026 »).")
        a = s["appareil"]
        await _client_en_ligne(a)
        facture = bool(n.get("facture"))
        vue = await _executer(a, al.sql_recherche_facture(n["reference"], n["sans_zero"]) if facture else al.sql_recherche_recu(n["chiffres"]))
        recus = al.lire_recus(vue.get("lignes") or [])
        if not facture and not s["d"].get("voir_tous_les_recus"):          # une facture d'hospitalisation reste visible de tout caissier
            recus = [r for r in recus if r["caissier"].strip().upper() == s["login"].upper()]
        # Un numéro EXACT passe en premier : « 30889 » peut aussi finir d'autres numéros plus anciens
        recus.sort(key=lambda r: r["reference"].upper() != n["reference"].upper())
        await _avec_noms(a, recus)
        await _journal(a, s["login"], "recherche_recu", n["reference"], "ok" if recus else "introuvable")
        return {"numero": n["reference"], "nombre": len(recus), "recus": recus}

    # ------------------------------------------------------------------------------------------------------------------ Corrections de reçus (lecture seule)
    @api.post("/android/corrections/liste", tags=["Loois mobile (Android)"])
    async def corrections(corps: DemandeJour = Body(default_factory=DemandeJour), s: Dict[str, Any] = Depends(_session)):
        if not s["d"].get("corrections"):
            await _journal(s["appareil"], s["login"], "corrections", "droit absent", "refuse")
            raise HTTPException(status_code=403, detail="Votre compte n'a pas le droit de corriger les reçus (AutoriserCorrectionReçu).")
        recus, tronque, jour = await _recus_du_jour(s, corps)
        a = s["appareil"]
        refs = [r["reference"] for r in recus if al.reference_valide(r["reference"])]
        morceaux = [refs[i:i + al.MAX_REFERENCES_PAR_REQUETE] for i in range(0, len(refs), al.MAX_REFERENCES_PAR_REQUETE)]
        (clinique, prestations), *domaines_v = await asyncio.gather(_referentiel(a), *[_executer(a, al.sql_domaines(m)) for m in morceaux])
        domaines = [l for v in domaines_v for l in (v.get("lignes") or [])]
        enrichis = al.recus_a_corriger(recus, domaines, prestations, clinique)
        await _journal(a, s["login"], "corrections", f"{jour}", "ok")
        a_corriger = [r for r in enrichis if r["a_corriger"]]
        return {"date": jour.isoformat(), "nombre": len(enrichis), "nombre_a_corriger": len(a_corriger), "validite_clinique": clinique, "consultation_seule": bool(s["d"].get("consultation_seule")),
                "tronque": tronque, "recus": sorted(enrichis, key=lambda r: (not r["a_corriger"], r["date_heure_iso"]), reverse=False)}

    # ------------------------------------------------------------------------------------------------------------------ lot 514 : Registre des prestations
    def _droit_registre(s: Dict[str, Any]) -> Dict[str, Any]:
        """Le registre corrige les prestataires des reçus (donc les honoraires) : le SUPERVISEUR de Biolog ; le profil comptable viendra quand le propriétaire dira comment le reconnaître."""
        if not s["d"].get("registre"):
            raise HTTPException(status_code=403, detail="Le registre des prestations est réservé au superviseur de Biolog.")
        return s["appareil"]

    async def _lignes_registre(a: Dict[str, Any], references: List[str]) -> List[List[Any]]:
        """Lignes d'achat d'un groupe de reçus ; réponse pleine (200 lignes) = groupe coupé en deux pour ne rien perdre."""
        sql = al.sql_registre_lignes(references)
        if not sql:
            return []
        lignes = (await _executer(a, sql)).get("lignes") or []
        if len(lignes) >= 200 and len(references) > 1:
            m = len(references) // 2
            a1, a2 = await asyncio.gather(_lignes_registre(a, references[:m]), _lignes_registre(a, references[m:]))
            return a1 + a2
        return lignes

    async def _listes_registre(a: Dict[str, Any]) -> Dict[str, Any]:
        """Listes des filtres du registre : médecins (code, identité, actif), domaines, souscripteurs (PreneurC : code, nom)."""
        (medecins, _), domaines, souscripteurs = await asyncio.gather(_tous_les_medecins(a), _domaines(a), _toutes_les_fiches(a, "preneur", tolerant=True))
        return {"medecins": sorted(({"code": m["id"], "identite": al.identite_prestataire(m["nom"], m["prenoms"], m["titre"]), "actif": m["en_activite"]} for m in medecins if m["id"]),
                                   key=lambda x: al.identite_normalisee(x["identite"], "")),
                "domaines": domaines,
                "souscripteurs": sorted(({"code": f["id"], "libelle": f["nom"] or f["id"]} for f in souscripteurs if f["id"]), key=lambda x: al.identite_normalisee(x["libelle"], ""))}

    @api.post("/android/sql/journal", tags=["Loois mobile (Android)"])
    async def sql_journal(corps: DemandeJournalSql, s: Dict[str, Any] = Depends(_session)):
        """Lot 514.2 — SUPER-ADMINISTRATEUR : les dernières requêtes SQL passées chez le client de l'appareil (toutes sources : Loois mobile, Loois Windows, WhatsApp), la plus récente d'abord, avec horodatage (UTC), état, machine
        qui a répondu et auteur. L'historique gardé par SAWALI compte 100 requêtes au plus (tous clients confondus). Les mots de passe de connexion y sont déjà masqués."""
        if not s["d"].get("journal_sql"):
            raise HTTPException(status_code=403, detail="Le journal des requêtes SQL est réservé au téléphone du super-administrateur.")
        a = s["appareil"]
        doc = await db.loois_reglages.find_one({"id": "sql_distant"}, {"_id": 0, "requetes": 1}) or {}
        mes = [r for r in doc.get("requetes", []) if r.get("client") == a["client_code"]]
        sortie = [{"quand": r.get("cree_le", ""), "sql": str(r.get("sql", ""))[:4000], "etat": r.get("etat", ""), "ok": r.get("ok"), "machine": r.get("machine") or "", "par": r.get("cree_par") or "Loois",
                   "message": str(r.get("message", ""))[:300]} for r in reversed(mes)][:corps.limite]       # texte SQL COMPLET (WHERE, ORDER BY, LIMIT compris)
        await _journal(a, s["login"], "journal_sql", f"{len(sortie)} requête(s)", "ok")
        return {"requetes": sortie, "total": len(sortie)}

    @api.post("/android/registre/lire", tags=["Loois mobile (Android)"])
    async def registre_lire(corps: DemandeRegistre, s: Dict[str, Any] = Depends(_session)):
        """Lot 514 — UNE page (200 reçus) du registre : lignes des reçus de la période avec prestataire, patient, parts ; patient et n° de reçu filtrés par HFSQL, médecin et domaine ensuite. `a_suite` = page pleine.
        Première page : médecins (code, identité, actif) et domaines proposés dans les filtres."""
        a = _droit_registre(s)
        debut, fin = al.jour_valide(corps.debut), al.jour_valide(corps.fin)
        if not debut or not fin or fin < debut:
            raise HTTPException(status_code=422, detail="Période invalide : dates « AAAA-MM-JJ », fin après le début.")
        if (fin - debut).days > 31:
            raise HTTPException(status_code=422, detail="La période est limitée à 31 jours : réduisez-la.")
        await _client_en_ligne(a)
        if corps.listes:                                          # listes de filtre SEULES : l'écran les remplit à son ouverture, avant toute recherche
            reponse = await _listes_registre(a)
            await _journal(a, s["login"], "registre_listes", "", "ok")
            return reponse
        etat = await _executer(a, al.sql_registre_recus(debut, fin, corps.decalage, corps.patient, corps.recu, corps.client))
        brutes = etat.get("lignes") or []
        recus = al.lire_registre_recus(brutes)
        if corps.client.strip():                                  # égalité EXACTE du souscripteur, sans espaces ni casse (le début de code a déjà été filtré par HFSQL)
            voulu = corps.client.strip().upper()
            recus = [r for r in recus if str(r.get("code_client", "")).strip().upper() == voulu]
        await _avec_noms(a, recus)
        refs = [r["reference"] for r in recus]
        groupes = [refs[i:i + 30] for i in range(0, len(refs), 30)]
        lignes_brutes = [l for g in await asyncio.gather(*[_lignes_registre(a, g) for g in groupes]) for l in g] if groupes else []
        codes = sorted({str(l[1]).strip() for l in lignes_brutes if len(l) > 1 and l[1]})
        produits: Dict[str, str] = {}
        for vue in await asyncio.gather(*[_executer(a, al.sql_designations(codes[i:i + 100]) or "", tolerant=True) for i in range(0, len(codes), 100)]) if codes else []:
            for l in vue.get("lignes") or []:
                if l and l[0]:
                    produits[str(l[0]).strip()] = str(l[1] or "").strip() if len(l) > 1 else ""
        lignes = al.filtrer_registre(al.assembler_registre(recus, lignes_brutes, produits), corps.medecin.strip(), corps.domaine.strip())
        reponse: Dict[str, Any] = {"lignes": lignes, "suivant": corps.decalage + len(brutes), "a_suite": len(brutes) >= al.PAGE_REGISTRE, "recus_lus": len(recus)}
        if corps.decalage == 0:                                   # listes de filtre : une seule fois, avec la première page (l'écran les a normalement déjà reçues à son ouverture)
            reponse.update(await _listes_registre(a))
        await _journal(a, s["login"], "registre_lire", f"{debut}..{fin} p{corps.decalage}", "ok")
        return reponse

    @api.post("/android/registre/corriger", tags=["Loois mobile (Android)"])
    async def registre_corriger(corps: DemandeCorrectionRegistre, s: Dict[str, Any] = Depends(_session)):
        """Lot 514 — CORRIGE le prestataire de lignes de reçus : écrit Realisé_par (code) ET IdentitéPrestataire (« Nom Prénoms (Titre) », calculée ICI d'après MédecinT, jamais reprise du téléphone), relit chaque ligne pour confirmation, journalise."""
        a = _droit_registre(s)
        code = corps.code_medecin.strip()
        identite = ""
        nom_complet = ""
        await _client_en_ligne(a)
        if code:
            if not al.code_prestataire_valide(code):
                raise HTTPException(status_code=422, detail="Code médecin invalide.")
            m = al.lire_medecins((await _executer(a, al.sql_un_medecin(code))).get("lignes") or [])
            if not m:
                raise HTTPException(status_code=404, detail="Ce médecin n'existe pas dans la table MédecinT.")
            identite = al.identite_prestataire(m[0]["nom"], m[0]["prenoms"], m[0]["titre"])
            nom_complet = " ".join(x for x in (m[0]["nom"], m[0]["prenoms"]) if x)            # « Nom Prénoms » pour NomPrénomsMédecin (rapprochement)
        resultats: List[Dict[str, Any]] = []
        for l in corps.lignes:
            if not al.reference_valide(l.reference):
                resultats.append({"reference": l.reference, "code_produit": l.code_produit, "ok": False, "message": "Référence invalide."})
                continue
            try:
                ancien = l.code_prestataire.strip()
                try:      # Dateheure_modification = date/heure de la correction de CETTE ligne ; si HFSQL refuse la date, la correction est faite sans elle (message)
                    await _executer(a, al.sql_corriger_prestataire(l.reference, l.code_produit, ancien, l.identite_prestataire.strip(), code, identite, datetime.now(timezone.utc)))
                    note = ""
                except HTTPException:
                    await _executer(a, al.sql_corriger_prestataire(l.reference, l.code_produit, ancien, l.identite_prestataire.strip(), code, identite))
                    note = "Dateheure_modification non écrite (refusée par HFSQL). "
                relues = (await _executer(a, al.sql_relire_prestataire(l.reference, l.code_produit))).get("lignes") or []
                ok = al.correction_confirmee(relues, code, identite)
                rapprochement = ""
                if ok and code and ancien:                        # répercussion dans ComptaMédecinsRapprochementPrestations (jamais bloquante)
                    try:
                        prestations = [x[0] for x in ((await _executer(a, al.sql_rapprochement_lire(l.reference, ancien))).get("lignes") or []) if x]
                        if len(prestations) > 1:
                            designation = (await _executer(a, al.sql_designations([l.code_produit]) or "", tolerant=True)).get("lignes") or []
                            produit = str(designation[0][1]) if designation and len(designation[0]) > 1 else ""
                        else:
                            produit = ""
                        choisie = al.choisir_rapprochement(prestations, produit)
                        if not prestations:
                            rapprochement = "aucune"
                        elif choisie is None:
                            rapprochement = "ambigu"
                        else:
                            await _executer(a, al.sql_rapprochement_maj(l.reference, ancien, choisie, code, nom_complet))
                            rapprochement = "mis_a_jour"
                    except HTTPException as e:
                        rapprochement = "echec"
                        note += f"Rapprochement non mis à jour : {str(e.detail)[:120]} "
                resultats.append({"reference": l.reference, "code_produit": l.code_produit, "ok": ok, "rapprochement": rapprochement,
                                  "message": (note + ("" if ok else "La base ne confirme pas la correction : actualisez.")).strip()})
            except HTTPException as e:
                resultats.append({"reference": l.reference, "code_produit": l.code_produit, "ok": False, "message": str(e.detail)})
        corrigees = sum(1 for r in resultats if r["ok"])
        await _journal(a, s["login"], "registre_corriger", f"{code or 'aucun'} {corrigees}/{len(resultats)}", "ok" if corrigees == len(resultats) else "partiel")
        return {"code_prestataire": code, "identite_prestataire": identite, "resultats": resultats, "corrigees": corrigees}

    # ------------------------------------------------------------------------------------------------------------------ Tableau de bord de suivi (lot 483)
    cache_tdb: Dict[str, Tuple[float, Any]] = {}

    def _droit_tdb(s: Dict[str, Any]) -> None:
        if not s["d"].get("tableau_de_bord"):
            raise HTTPException(status_code=403, detail="Le tableau de bord est réservé à l'administrateur et aux téléphones « client ».")

    async def _gardee(cle: str, duree_s: float, calcul):
        """Résultat gardé quelques instants (règle 7) : plusieurs ouvertures du tableau de bord ne relancent pas les mêmes totaux."""
        t = time.monotonic()
        if cle in cache_tdb and cache_tdb[cle][0] > t:
            return cache_tdb[cle][1]
        valeur = await calcul()
        cache_tdb[cle] = (t + duree_s, valeur)
        return valeur

    @api.post("/android/tableau-de-bord", tags=["Loois mobile (Android)"])
    async def tableau_de_bord(corps: DemandeJour = Body(default_factory=DemandeJour), s: Dict[str, Any] = Depends(_session)):
        """Un jour : nombre de reçus, montant, panier moyen et détail par caissier (totaux calculés par la base)."""
        _droit_tdb(s)
        jour = _jour(corps)
        a = s["appareil"]
        await _client_en_ligne(a)
        vue = await _gardee(f"{a['client_code']}|jour|{jour}", 60, lambda: _executer(a, al.sql_agregat_par_caissier(jour)))
        par_caissier = al.lire_par_caissier(vue.get("lignes") or [])
        nombre_recus, total = sum(c["nombre"] for c in par_caissier), round(sum(c["montant"] for c in par_caissier), 2)
        await _journal(a, s["login"], "tableau_de_bord", str(jour), "ok")
        return {"date": jour.isoformat(), "nombre": nombre_recus, "total_montant": total, "panier_moyen": round(total / nombre_recus, 2) if nombre_recus else 0.0, "par_caissier": par_caissier}

    @api.post("/android/tableau-de-bord/semaine", tags=["Loois mobile (Android)"])
    async def tableau_de_bord_semaine(corps: DemandeJour = Body(default_factory=DemandeJour), s: Dict[str, Any] = Depends(_session)):
        """Les 7 derniers jours jusqu'à la date donnée : une ligne par jour (nombre, montant) — chargée à part pour ne pas retarder le tableau du jour."""
        _droit_tdb(s)
        fin = _jour(corps)
        a = s["appareil"]
        await _client_en_ligne(a)
        jours = [fin - timedelta(days=i) for i in range(6, -1, -1)]

        async def calcul():
            vues = await asyncio.gather(*[_executer(a, al.sql_agregat_jour(j)) for j in jours])
            return [{"date": j.isoformat(), "nombre": n, "montant": m} for j, (n, m) in zip(jours, [al.lire_agregat_jour(v.get("lignes") or []) for v in vues])]
        semaine = await _gardee(f"{a['client_code']}|semaine|{fin}", 120, calcul)
        await _journal(a, s["login"], "tableau_de_bord_semaine", str(fin), "ok")
        return {"fin": fin.isoformat(), "jours": semaine, "total_montant": round(sum(j["montant"] for j in semaine), 2), "nombre": sum(j["nombre"] for j in semaine)}

    # ------------------------------------------------------------------------------------------------------------------ journal (administrateur)
    @api.get("/admin/android-journal", tags=["Loois mobile (Android)"])
    async def journal_admin(limite: int = 200, user: dict = Depends(get_current_user)):
        if not est_admin(user):
            raise HTTPException(status_code=403, detail="Réservé à l'administrateur")
        fiche = await db.settings.find_one({"_id": ID_JOURNAL}) or {}
        lignes = list(reversed(fiche.get("lignes") or []))[:max(1, min(limite, MAX_JOURNAL))]
        return {"lignes": lignes, "total": len(fiche.get("lignes") or [])}

    # ------------------------------------------------------------------------------------------------------------------ connexion rapide (lot 484)
    from routes.connexion_rapide import attacher_connexion_rapide
    attacher_connexion_rapide(db=db, api=api, get_current_user=get_current_user, appareil_dep=_appareil, session_dep=_session, journal=_journal,
                              emettre=_emettre, executer=_executer, interne=_interne)
