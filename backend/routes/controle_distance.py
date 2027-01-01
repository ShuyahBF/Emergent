"""Lot 131 — Contrôle à distance des postes Loois depuis SAWALI (« Prendre la main »).

Demande du propriétaire (12/10/2026) : « Créer un outil de contrôle à distance plus complet et performant que
Splashtop », intégré à Loois (choix du propriétaire : étendre Loois).

Principes (non négociables) :
  - CONSENTEMENT : aucune session sans l'accord explicite de l'utilisateur du poste (fenêtre Loois au premier plan,
    « Accepter / Refuser ») ; il choisit « voir seulement » ou « contrôler » et peut tout arrêter à tout moment
    (bandeau permanent côté Loois) ;
  - seul un technicien SAWALI (super-admin ou compte support) peut demander une session, et seulement vers un poste
    qui s'est présenté avec une CLÉ CLIENT valide (jamais la clé commune) ;
  - jetons à usage unique et de courte durée, conservés uniquement sous forme d'empreinte (SHA-256) ;
  - tout passe par SAWALI en WebSocket chiffré (wss) ; le serveur relaie sans rien enregistrer des images ;
  - mode « voir seulement » IMPOSÉ PAR LE SERVEUR : les commandes clavier / souris / presse-papiers du technicien
    sont rejetées si la session n'est pas en mode « contrôler » ;
  - journal de chaque session : qui, quel poste, mode, début, fin, durée, motif de fin.

Déroulé (pour un développeur WinDev : une « machine à états » simple) :
  1. Technicien → POST /api/controle-distance/sessions {poste_id, mode}        → statut « demandee »
  2. Loois interroge GET /api/controle-distance/poste/demande (toutes les 5 s, clé X-Loois-Cle)
     et affiche la fenêtre d'accord ;
  3. Loois → POST /api/controle-distance/poste/sessions/{sid}/reponse {accepte, mode}
     → « acceptee » + jeton du poste (renvoyé UNE fois) ;
  4. Technicien → GET /api/controle-distance/sessions/{sid}  → jeton du technicien (renvoyé UNE fois) ;
  5. Les deux bouts ouvrent wss://…/api/ws/controle-distance et envoient d'abord
     {"type": "auth", "role": "poste"|"technicien", "session_id", "jeton"} ;
  6. Relais : images (trames binaires) du poste vers le technicien ; commandes JSON du technicien vers le poste
     (filtrées selon le mode) ; informations JSON du poste (écrans, curseur, statistiques) vers le technicien ;
  7. Fin : « arreter » d'un côté, déconnexion, durée maximale atteinte → statut « terminee » + journal.

Format des trames binaires (images) — décrit ici pour Loois et la visionneuse, le serveur ne les lit pas :
  octet 0 = type (1 = tuile JPEG) ; puis entiers 16 bits petit-boutiste : écran, x, y, largeur, hauteur ;
  puis les octets JPEG de la tuile.
Le transport est isolé dans la classe Relais : un lot suivant pourra passer en pair-à-pair (WebRTC) sans changer
les droits, le consentement ni le journal.

Lot 707 — FICHIERS EN LIAISON DIRECTE (WebRTC) : en mode « contrôler », le technicien propose {"type":"direct_offre","sdp"} ; un poste
qui sait faire répond {"type":"direct_reponse","sdp"}. Les messages et trames de FICHIERS passent alors d'un appareil à l'autre sans
traverser SAWALI (le poste continue de vérifier le mode). Le poste déclare au serveur {"type":"fichier_direct","sens":"recu|envoye|en_cours"}
pour le journal et pour ne pas couper la session pendant un transfert. Sans réponse, les fichiers passent par le relais comme avant.
Les serveurs STUN (ou TURN) sont donnés dans le message « debut » (variable CAD_ICE_SERVEURS pour les changer).

Lot 135 (propriétaire, 12/10/2026) — EXTENSIONS :
  - commandes système (mode « contrôler ») : {"type":"systeme","action":"deconnecter|redemarrer|eteindre|verrouiller|
    ctrl_alt_suppr"} ; blocage du clavier et de la souris du poste {"type":"bloquer_entrees","valeur":1|0} ;
  - transfert de fichiers dans les deux sens : technicien → poste {"type":"fichier_debut","id","nom","taille"}, trames
    binaires de type 2 (octet 0 = 2, octets 1-4 = id u32 petit-boutiste, puis les données), {"type":"fichier_fin","id"} ;
    poste → technicien : {"type":"fichiers_lister","chemin"} / {"type":"fichier_demander","chemin"} puis trames de type 3 ;
  - réglages d'affichage : {"type":"echelle","valeur":100|75|50|25} (connexions lentes), {"type":"infos_demander"} ;
  - le poste envoie {"type":"infos_poste",…} (matériel, logiciels), {"type":"perf",…} (processeur, mémoire, disques,
    réseau), {"type":"bureau","nom","securise"} (écran de connexion ou verrouillé), {"type":"capture","moteur"} ;
  - identifiants Windows mémorisés par poste (chiffrés) : le technicien envoie {"type":"identifiants_windows"} et c'est LE
    SERVEUR qui transmet {"type":"saisir_identifiants",…} au poste — le mot de passe ne passe jamais par le navigateur ;
    avec « saisie automatique », il est saisi dès que le poste signale l'écran de connexion ;
  - numéro « CD-AAAA-NNNNN », ticket du client ouvert au début et clôturé à la fin (intervention dans la fiche client) ;
  - délais mesurés (accord, connexion, durée) + mesures de la visionneuse, résumé dans le journal d'activités ;
  - vidéo de la session envoyée par parties par la visionneuse, relue par un lien signé de courte durée ;
  - lot 281 : REPRISE des transferts de fichiers — {"type":"fichier_debut",…,"reprise":true,"modifie":ms} : le poste garde le fichier
    partiel (« nom.partiel ») et répond {"type":"fichier_pret","id","octets"} ; {"type":"fichier_demander","chemin","depuis","modifie"} :
    le poste reprend l'envoi à cette position si le fichier n'a pas changé (« fichier_debut » annonce la position réelle) ;
    la session n'est jamais coupée en plein transfert (plafond 12 h) et le technicien peut la prolonger : {"type":"prolonger"} ;
    le journal garde le code de fermeture du WebSocket (« déconnexion du poste (code 1006) ») ;
  - agent du SERVICE WINDOWS Loois (en-tête X-Loois-Agent: service) : fiche « machine » distincte, qui fonctionne
    écran verrouillé, à l'écran de connexion et session fermée.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import re
import time
import logging
import os
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Awaitable, Callable, Dict, List, Optional

import assistance_windows
from fastapi import APIRouter, Body, Depends, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from routes import controle_distance_outils as outils   # lot 135 : numéro, mesures, identifiants, vidéo, réglages
from routes.loois_relais_maj import derniere_version_connue
from versions_postes_loois import completer as completer_versions

logger = logging.getLogger("sawali.controle_distance")

# ---------------------------------------------------------------------------------------------------------------------
# Constantes
# ---------------------------------------------------------------------------------------------------------------------
MODES = ("voir", "controler")
DELAI_REPONSE_S = 120            # le poste a 2 minutes pour accepter, sinon la demande expire
DELAI_CONNEXION_S = 120          # après l'accord, 2 minutes pour ouvrir les deux connexions
DUREE_MAX_S = outils.DUREE_MAX_S   # une session dure 4 heures, prolongeable (lot 281), jamais coupée en plein transfert
TAILLE_MAX_TRAME = 2 * 1024 * 1024   # 2 Mo par trame binaire (une tuile JPEG est bien plus petite)
# Commandes du technicien qui AGISSENT sur le poste : refusées en mode « voir seulement »
COMMANDES_ENTREE = {"souris", "clavier", "presse_papiers", "texte", "maintenance",   # lot 140 : maintenance du disque
                    "presse_papiers_demander",   # lot 332 : le technicien réclame le presse-papiers du poste (mode « contrôler » seulement)
                    # Lot 135 : système, blocage des entrées, fichiers
                    "direct_offre",   # lot 707 : proposition de liaison directe pour les fichiers
                    "systeme", "bloquer_entrees", "fichier_debut", "fichier_fin", "fichier_annuler",
                    "fichiers_lister", "fichier_demander", "fichier_arreter",   # lot 284 : arrêter l'envoi d'un fichier par le poste
                   "applications_lister", "application_ouvrir"}   # lot 703 : applications d'un appareil Android
# Commandes du technicien autorisées dans tous les modes (réglages de l'affichage)
COMMANDES_AFFICHAGE = {"choix_ecran", "qualite", "image_complete", "ping", "arreter",
                       "echelle", "infos_demander",   # lot 135
                       "message"}   # lot 703 : discussion pendant la séance (relayée, jamais enregistrée)
# Lot 135 — commandes TRAITÉES PAR LE SERVEUR (jamais relayées telles quelles), mode « contrôler » seulement
COMMANDES_SERVEUR = {"identifiants_windows"}
# Lot 281 — le technicien peut PROLONGER la session de 2 h (plafond 12 h) ; traité par le serveur, jamais relayé au poste
COMMANDE_PROLONGER = "prolonger"
# Lot 135 — actions système acceptées
# Lot 135.2 : bureaux virtuels de Windows (Win+Tab) — bascule VISIBLE de l'écran de l'utilisateur (raccourcis Win+Ctrl+→ / ← / D)
ACTIONS_SYSTEME = {"deconnecter", "redemarrer", "eteindre", "verrouiller", "ctrl_alt_suppr",
                   "bureau_suivant", "bureau_precedent", "bureau_nouveau",
                   # Lot 698 : navigation d'un appareil Android
                   "retour", "accueil", "recents", "notifications"}
# Lot 140 — MAINTENANCE DU DISQUE (outils Windows seulement, mode « contrôler », confirmée dans la visionneuse) :
# {"type":"maintenance","id","action","chemin":"C:"} ; le poste répond {"type":"maintenance_etat","etat":"demarre|en_cours|termine|echec",…}.
ACTIONS_MAINTENANCE = {
    "chkdsk_scan": "Analyse du disque (chkdsk /scan, lecture seule)",
    "defrag_analyser": "Analyse de la fragmentation (defrag /A)",
    "defrag_optimiser": "Défragmentation / optimisation du disque (defrag /O)",
    "sfc_scan": "Vérification des fichiers système (sfc /scannow)",
}
RE_VOLUME = re.compile(r"^[A-Za-z]:?$")
# Informations que le poste peut envoyer au technicien
MESSAGES_POSTE = {"direct_reponse", "ecrans", "curseur", "stats", "presse_papiers", "pong", "arreter", "erreur",
                  # Lot 135
                  "infos_poste", "perf", "bureau", "capture", "fichier_debut", "fichier_fin", "fichier_recu", "fichier_pret",   # lot 281 : fichier_pret = reprise d'un envoi
                  "fichiers_liste", "systeme_resultat", "entrees_bloquees", "maintenance_etat",
                  "applications_liste", "message"}   # lot 703
# Lot 135 — types des trames binaires (octet 0)
TRAME_TUILE, TRAME_FICHIER_VERS_POSTE, TRAME_FICHIER_VERS_TECHNICIEN = 1, 2, 3


def maintenant() -> datetime:
    return datetime.now(timezone.utc)


def iso(d: datetime) -> str:
    return d.isoformat()


def empreinte(jeton: str) -> str:
    """Empreinte SHA-256 d'un jeton : seul ce condensé est conservé en base (jamais le jeton lui-même)."""
    return hashlib.sha256(jeton.encode("utf-8")).hexdigest()


def nouveau_jeton() -> str:
    """Jeton aléatoire de 256 bits, transmis une seule fois."""
    return secrets.token_urlsafe(32)


def id_fiche_service(code: Optional[str], ecole: str, poste: str) -> str:
    """Lot 672 — fiche « machine » du service Windows : le CLIENT (clé Loois) fait partie de l'identifiant. Avant, deux clients
    dont le serveur s'appelle « XERVEUR », sans nom de site, partageaient la MÊME fiche : « Prendre la main » ouvrait le
    serveur du premier qui interrogeait SAWALI."""
    from routes.support_loois import poste_id as calculer_poste_id
    return calculer_poste_id(f"{code or ''}|{ecole}", poste, "")


def est_super_admin(user: Optional[Dict[str, Any]]) -> bool:
    """Lot 131.1 — seul le super-admin SAWALI (SUPER_ADMIN_EMAIL) prend la main sur un poste SANS SURVEILLANCE."""
    email = str((user or {}).get("email") or "").strip().lower()
    super_admin = (os.environ.get("SUPER_ADMIN_EMAIL") or "admin@sawalismartsystems.com").strip().lower()
    return bool(email) and email == super_admin


def est_technicien(user: Optional[Dict[str, Any]]) -> bool:
    """Peut prendre la main : le super-admin SAWALI et les comptes du support Loois."""
    if not user:
        return False
    email = str(user.get("email") or "").strip().lower()
    super_admin = (os.environ.get("SUPER_ADMIN_EMAIL") or "admin@sawalismartsystems.com").strip().lower()
    if email and email == super_admin:
        return True
    try:
        from routes.support_loois import est_compte_support
        return bool(est_compte_support(user))
    except Exception:  # noqa: BLE001 — module indisponible : seul le super-admin
        return False


def commande_autorisee(mode: str, message: Dict[str, Any]) -> bool:
    """Le serveur impose le mode : une commande d'entrée n'est relayée que si la session est en « contrôler »."""
    type_ = str(message.get("type") or "")
    if type_ in COMMANDES_AFFICHAGE:
        return True
    if type_ == "systeme" and str(message.get("action") or "") not in ACTIONS_SYSTEME:
        return False   # lot 135 : action système inconnue, jamais relayée
    if type_ == "maintenance" and commande_maintenance_propre(message) is None:
        return False   # lot 140 : action ou lecteur inconnu, jamais relayé
    if type_ in COMMANDES_ENTREE:
        return mode == "controler"
    return False   # type inconnu : jamais relayé


def trame_binaire_autorisee(role: str, mode: str, donnees: bytes) -> bool:
    """Lot 135 — trames binaires : tuiles et fichiers du poste vers le technicien ; fichiers du technicien vers le poste
    seulement en mode « contrôler » ; taille bornée."""
    if not donnees or len(donnees) > TAILLE_MAX_TRAME:
        return False
    if role == "poste":
        return donnees[0] in (TRAME_TUILE, TRAME_FICHIER_VERS_TECHNICIEN)
    return donnees[0] == TRAME_FICHIER_VERS_POSTE and mode == "controler"


def commande_maintenance_propre(message: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Lot 140 — commande de maintenance du disque RECONSTRUITE par le serveur (aucun champ du navigateur n'est relayé tel quel) :
    action de la liste fermée et lecteur « C: » ; None si l'un des deux est invalide."""
    action = str(message.get("action") or "")
    volume = str(message.get("chemin") or "C:").strip()
    if action not in ACTIONS_MAINTENANCE or not RE_VOLUME.match(volume):
        return None
    try:
        ident = int(message.get("id") or 0)
    except (TypeError, ValueError):
        ident = 0
    return {"type": "maintenance", "id": max(0, ident), "action": action,
            "chemin": volume[0].upper() + ":"}


def tache_depuis_etat(message: Dict[str, Any], quand: str) -> Optional[Dict[str, Any]]:
    """Lot 140 — tâche terminée (réussie ou en échec) tirée d'un message « maintenance_etat » du poste ; None sinon.
    Le texte est borné ; l'action doit être connue."""
    action = str(message.get("action") or "")
    etat = str(message.get("etat") or "")
    if action not in ACTIONS_MAINTENANCE or etat not in ("termine", "echec"):
        return None
    return {"id": message.get("id"), "action": action, "libelle": ACTIONS_MAINTENANCE[action],
            "volume": str(message.get("volume") or "")[:3], "ok": etat == "termine",
            "code": message.get("code") if isinstance(message.get("code"), int) else None,
            "resume": str(message.get("resume") or "")[:1800], "le": quand}


def taches_effectuees(taches: Optional[list]) -> list:
    """Lot 140 — tâches à inscrire dans l'intervention : une ligne par tâche (« ✔ Analyse du disque (C:) — Aucune erreur… »)."""
    sortie = []
    for t in taches or []:
        premiere = (str(t.get("resume") or "").split("\n") or [""])[0].strip()
        sortie.append({"libelle": t.get("libelle"), "volume": t.get("volume"), "ok": bool(t.get("ok")),
                       "resultat": premiere[:200], "detail": t.get("resume") or "", "le": t.get("le")})
    return sortie


def accord_seul(identite: Dict[str, Any], session: Dict[str, Any]) -> bool:
    """Le poste peut-il accepter sans personne devant lui ? Pour un appareil d'abonné (lot 705) : seulement si le PC l'a
    autorisé ET si c'est le titulaire de l'abonnement qui demande."""
    if not identite.get("sans_surveillance"):
        return False
    return bool(session.get("par_abonne")) if identite.get("appareil") else True


def action_journal(message: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Lot 135 — commande du technicien à garder dans le journal de la session (sans contenu sensible) ; None sinon."""
    type_ = str(message.get("type") or "")
    if type_ == "systeme":
        return {"type": "systeme", "detail": str(message.get("action") or "")}
    if type_ == "maintenance":
        propre = commande_maintenance_propre(message)
        return {"type": "maintenance", "detail": f"{ACTIONS_MAINTENANCE[propre['action']]} — {propre['chemin']}"} if propre else None
    if type_ == "bloquer_entrees":
        return {"type": "bloquer_entrees", "detail": "bloquées" if message.get("valeur") else "débloquées"}
    if type_ == "fichier_debut":
        dossier = str(message.get("chemin") or "")[:260]
        return {"type": "fichier_envoye", "detail": f"{str(message.get('nom') or '')[:120]} ({message.get('taille') or 0} o)"
                + (f" → {dossier}" if dossier else "")}
    if type_ == "application_ouvrir":
        return {"type": "application_ouverte", "detail": str(message.get("paquet") or "")[:120]}
    if type_ == "fichier_demander":
        return {"type": "fichier_recupere", "detail": str(message.get("chemin") or "")[:260]}
    return None


def serveurs_ice() -> List[Dict[str, Any]]:
    """Lot 707 — serveurs qui aident deux appareils à se joindre directement (STUN ; TURN possible plus tard par la variable)."""
    try:
        liste = json.loads(os.environ.get("CAD_ICE_SERVEURS") or "")
        if isinstance(liste, list) and liste:
            return liste
    except ValueError:
        pass
    return [{"urls": "stun:stun.l.google.com:19302"}, {"urls": "stun:stun.cloudflare.com:3478"}]


def action_fichier_direct(message: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Lot 707 — fichier passé en direct, déclaré par l'appareil : mêmes types que par le relais (les compteurs restent justes)."""
    sens = str(message.get("sens") or "")
    if sens not in ("recu", "envoye"):
        return None
    try:
        taille = max(0, int(message.get("taille") or 0))
    except (TypeError, ValueError):
        taille = 0
    return {"type": "fichier_envoye" if sens == "recu" else "fichier_recupere",
            "detail": f"{str(message.get('nom') or '')[:120]} ({taille} o, liaison directe)"}


def message_poste_autorise(message: Dict[str, Any], mode: str = "controler") -> bool:
    """Le message du poste est-il relayé au technicien ? Lot 332 : le presse-papiers du poste (texte copié, parfois confidentiel) n'est
    JAMAIS relayé en mode « voir seulement » : même si un poste modifié l'envoyait, le serveur l'écarte."""
    type_ = str(message.get("type") or "")
    if type_ == "presse_papiers" and mode != "controler":
        return False
    return type_ in MESSAGES_POSTE


# ---------------------------------------------------------------------------------------------------------------------
# Lot 718 — un spectateur : sa file d'attente évite qu'une connexion lente ne ralentisse l'appareil et les autres
# ---------------------------------------------------------------------------------------------------------------------
class Spectateur:
    def __init__(self, ws: Any, nom: str) -> None:
        self.ws, self.nom = ws, nom
        self.file: asyncio.Queue = asyncio.Queue(maxsize=240)
        self.tache = asyncio.create_task(self._envoyer())

    def deposer(self, donnees: Any) -> bool:
        try:
            self.file.put_nowait(donnees)
            return True
        except asyncio.QueueFull:
            return False

    async def _envoyer(self) -> None:
        try:
            while True:
                d = await self.file.get()
                await (self.ws.send_bytes(d) if isinstance(d, bytes) else self.ws.send_json(d))
        except Exception:  # noqa: BLE001 — connexion fermée
            pass

    async def fermer(self, motif: str) -> None:
        self.tache.cancel()
        try:
            await self.ws.send_json({"type": "fin", "motif": motif})
            await self.ws.close(code=1000)
        except Exception:  # noqa: BLE001
            pass


# ---------------------------------------------------------------------------------------------------------------------
# Relais en mémoire (le serveur SAWALI tourne en un seul processus)
# ---------------------------------------------------------------------------------------------------------------------
class Relais:
    """Associe, pour chaque session, la connexion du poste et celle du technicien, et transmet les messages."""

    def __init__(self) -> None:
        self.bouts: Dict[str, Dict[str, Any]] = {}     # session_id → {"poste": ws, "technicien": ws}
        self.spectateurs: Dict[str, Dict[Any, "Spectateur"]] = {}     # lot 718 : techniciens qui regardent en plus

    def diffuser(self, sid: str, donnees: Any) -> bool:
        """Copie une tuile (octets) ou un message (dict) vers les spectateurs, sans jamais les attendre. Vrai si l'un a du retard."""
        return any([not s.deposer(donnees) for s in list((self.spectateurs.get(sid) or {}).values())])

    def brancher(self, sid: str, role: str, ws: Any) -> None:
        self.bouts.setdefault(sid, {})[role] = ws

    def debrancher(self, sid: str, role: str) -> None:
        bouts = self.bouts.get(sid) or {}
        bouts.pop(role, None)
        if not bouts:
            self.bouts.pop(sid, None)

    def autre(self, sid: str, role: str) -> Any:
        return (self.bouts.get(sid) or {}).get("technicien" if role == "poste" else "poste")

    async def envoyer_json(self, sid: str, role_dest: str, message: Dict[str, Any]) -> bool:
        ws = (self.bouts.get(sid) or {}).get(role_dest)
        if ws is None:
            return False
        try:
            await ws.send_json(message)
            return True
        except Exception:  # noqa: BLE001 — bout déjà fermé
            return False

    async def envoyer_binaire(self, sid: str, role_dest: str, donnees: bytes) -> bool:
        ws = (self.bouts.get(sid) or {}).get(role_dest)
        if ws is None:
            return False
        try:
            await ws.send_bytes(donnees)
            return True
        except Exception:  # noqa: BLE001
            return False

    async def fermer(self, sid: str, motif: str) -> None:
        """Prévient les deux bouts puis ferme les connexions."""
        for role, ws in list((self.bouts.get(sid) or {}).items()):
            try:
                await ws.send_json({"type": "fin", "motif": motif})
                await ws.close(code=1000)
            except Exception:  # noqa: BLE001
                pass
        self.bouts.pop(sid, None)
        for s in list((self.spectateurs.pop(sid, None) or {}).values()):
            await s.fermer(motif)


# ---------------------------------------------------------------------------------------------------------------------
# Modèles des requêtes
# ---------------------------------------------------------------------------------------------------------------------
class TicketModif(BaseModel):
    """Lot 282 — modification du ticket d'intervention d'une prise en main : motif et/ou note (rappel à la prochaine connexion)."""
    motif: Optional[str] = Field(None, max_length=300)
    note: Optional[str] = Field(None, max_length=1000)


class ClientSession(BaseModel):
    """Lot 581 — changement du client / tenant d'une prise en main, à tout moment (même en cours de contrôle)."""
    client_id: str = Field(..., min_length=1, max_length=100)


class DemandeSession(BaseModel):
    poste_id: str = Field(..., min_length=1, max_length=200)
    mode: str = Field("controler", pattern="^(voir|controler)$")
    motif: Optional[str] = Field(None, max_length=200)
    # Lot 135 : client SAWALI du poste (ticket automatique) — facultatif si le poste est déjà rattaché à un client
    client_id: Optional[str] = Field(None, max_length=100)
    # Lot 695 : fermer de force la prise en main restée ouverte sur ce poste (administrateur, ou le technicien qui l'a ouverte)
    forcer: bool = False


class IdentifiantsWindows(BaseModel):
    """Lot 135 — identifiant Windows mémorisé pour un poste (mot de passe vide = garder celui déjà enregistré)."""
    utilisateur: str = Field("", max_length=outils.MAX_UTILISATEUR)
    domaine: str = Field("", max_length=80)
    mot_de_passe: Optional[str] = Field(None, max_length=outils.MAX_MOT_DE_PASSE)
    saisie_auto: bool = True


class ReponsePoste(BaseModel):
    accepte: bool
    # L'utilisateur du poste peut réduire le mode demandé (« contrôler » → « voir seulement »), jamais l'augmenter
    mode: Optional[str] = Field(None, pattern="^(voir|controler)$")
    # Lot 131.1 : accord donné AUTOMATIQUEMENT par un poste sans surveillance (clé « LKS-… » obligatoire)
    automatique: bool = False


class StockageR2:
    """Lot 135 — accès au stockage des vidéos (R2 via storage.py) ; remplacé par un faux stockage dans les tests."""

    async def ecrire(self, chemin: str, donnees: bytes, type_mime: str) -> None:
        import storage
        await asyncio.to_thread(storage.upload_bytes, chemin, donnees, type_mime, False)

    async def lire(self, chemin: str) -> bytes:
        import storage
        donnees, _ = await asyncio.to_thread(storage.fetch_bytes, chemin)
        return donnees

    async def supprimer(self, chemin: str) -> None:
        import storage
        await asyncio.to_thread(storage.delete_bytes, chemin, False)


async def purger_videos(db, stockage: Any, *, jours: Optional[int] = None,
                        quand: Optional[datetime] = None) -> Dict[str, Any]:
    """Lot 135.1 — PURGE AUTOMATIQUE des vidéos des prises en main (réglage « conservation_jours », 90 par défaut).

    Pour un développeur WinDev : chaque nuit (planificateur, voir server_parts/p17_demarrage_planificateur.py), on
    cherche les sessions terminées depuis plus de N jours qui ont encore une vidéo ; on supprime ses parties dans R2
    et on note la purge dans la session (le journal garde tout le reste : numéro, durée, ticket, mesures, actions).
    Une partie impossible à supprimer est réessayée la nuit suivante (la session garde alors sa vidéo)."""
    if jours is None:
        doc = await db.controle_distance_reglages.find_one({"id": "reglages"}, {"_id": 0}) or {}
        jours = outils.reglages_valides(doc)["conservation_jours"]
    limite = iso((quand or maintenant()) - timedelta(days=int(jours)))
    curseur = db.controle_distance_sessions.find(
        {"video": True, "video_purgee": {"$ne": True},
         "$or": [{"fin_le": {"$lt": limite}}, {"fin_le": None, "cree_le": {"$lt": limite}}]},
        {"_id": 0, "id": 1, "video_parties": 1, "video_octets": 1})
    sessions, octets, erreurs = 0, 0, 0
    async for s in curseur:
        restantes = []
        for index in s.get("video_parties") or []:
            try:
                await stockage.supprimer(outils.chemin_partie_video(s["id"], int(index)))
            except Exception as exc:  # noqa: BLE001 — réessayée la nuit suivante
                erreurs += 1
                restantes.append(index)
                logger.warning("[controle_distance] purge vidéo %s partie %s : %s", s["id"], index, exc)
        if restantes:
            await db.controle_distance_sessions.update_one({"id": s["id"]}, {"$set": {"video_parties": restantes}})
            continue
        await db.controle_distance_sessions.update_one(
            {"id": s["id"]}, {"$set": {"video": False, "video_purgee": True, "video_purgee_le": iso(maintenant()),
                                       "video_parties": []}})
        sessions += 1
        octets += int(s.get("video_octets") or 0)
    if sessions or erreurs:
        logger.info("[controle_distance] purge des vidéos (> %s j) : %s session(s), %s octet(s), %s erreur(s)",
                    jours, sessions, octets, erreurs)
    return {"jours": int(jours), "sessions": sessions, "octets": octets, "erreurs": erreurs}


def creer_routeur(*, db, get_current_user: Callable[..., Awaitable[Dict[str, Any]]],
                  identifier_cle: Optional[Callable[..., Awaitable[Optional[Dict[str, Any]]]]] = None,
                  decode_token: Optional[Callable[[str], Dict[str, Any]]] = None,
                  tickets: Any = None, stockage: Any = None) -> APIRouter:
    """Routes du contrôle à distance. Dépendances injectées pour que les tests puissent les simuler.
    Lot 135 : `tickets` (module tickets_clients, clôture du ticket) et `stockage` (vidéos) injectables."""
    router = APIRouter(tags=["Contrôle à distance"])
    relais = Relais()
    router.relais = relais  # accès pour les tests
    stockage = stockage or StockageR2()

    if identifier_cle is None:
        from routes.loois_cles_clients import identifier_cle as _identifier
        identifier_cle = _identifier
    if decode_token is None:
        from auth import decode_token as _decode
        decode_token = _decode

    # --- Outils internes ----------------------------------------------------------------------------------------
    _derniere_fiche: Dict[str, float] = {}   # lot 131.1 : poste → dernière écriture de sa fiche (time.monotonic)

    async def _technicien(user: Dict[str, Any] = Depends(get_current_user)) -> Dict[str, Any]:
        if not est_technicien(user):
            raise HTTPException(status_code=403, detail="Réservé au support SAWALI")
        return user

    async def _poste_de_la_requete(request: Request) -> Dict[str, Any]:
        """Le poste prouve son identité par sa clé CLIENT (en-tête X-Loois-Cle) ; la clé commune est refusée."""
        # Lot 698 : un appareil Android d'un abonné prouve la sienne par son jeton propre (X-CaD-Appareil)
        jeton_cad = request.headers.get("x-cad-appareil")
        if jeton_cad:
            from routes.cad import identifier_appareil
            appareil = await identifier_appareil(db, jeton_cad)
            if not appareil:
                raise HTTPException(status_code=401, detail="Appareil non rattaché à un abonnement actif")
            return appareil
        identite = await identifier_cle(db, request.headers.get("x-loois-cle"))
        if not identite or identite.get("type") != "client":
            raise HTTPException(status_code=401, detail="Clé client Loois requise")
        return identite

    # --- Lot 135 : outils internes des extensions --------------------------------------------------------------------
    _identifiants_saisis: set = set()      # sessions où l'identifiant Windows a déjà été saisi automatiquement
    # Lot 281 — durée de chaque session, PARTAGÉE par les deux connexions : {debut, limite, fichier} (fichier = dernier passage d'une trame de fichier)
    _durees: Dict[str, Dict[str, Any]] = {}
    _jalons: Dict[str, Any] = {}   # lot 714 : avancement des envois de fichiers, par session
    _billets: Dict[str, Any] = {}      # lot 718 : jeton de spectateur (usage unique) → (session, nom, limite)
    _ecrans: Dict[str, dict] = {}      # lot 718 : dernière liste d'écrans de chaque session, remise à l'arrivant
    _image_demandee: Dict[str, float] = {}

    async def _billet_spectateur(poste: dict, session: dict, user: dict) -> Optional[dict]:
        """Lot 718 — appareil d'un abonné déjà observé : un technicien de plus le REGARDE, dans la limite de l'abonnement."""
        code = str(poste.get("cle_client_code") or "")
        if not code.startswith("CAD-") or session.get("statut") not in ("acceptee", "en_cours"):
            return None
        compte = await db.cad_comptes.find_one({"id": code[4:]}, {"_id": 0, "techniciens_max": 1}) or {}
        t = time.monotonic()
        for j in [j for j, (_, _, fin) in _billets.items() if fin < t]:
            _billets.pop(j, None)
        presents = 1 + len(relais.spectateurs.get(session["id"]) or {}) + sum(1 for s, _, _ in _billets.values() if s == session["id"])
        if presents >= int(compte.get("techniciens_max") or 1):
            return None
        jeton = secrets.token_urlsafe(32)
        _billets[jeton] = (session["id"], user.get("full_name") or user.get("email") or "Un technicien", t + 60)
        return {"session_id": session["id"], "numero": session.get("numero"), "statut": "acceptee", "observateur": True,
                "jeton": jeton, "client_nom": session.get("client_nom")}

    async def _reglages() -> Dict[str, Any]:
        doc = await db.controle_distance_reglages.find_one({"id": "reglages"}, {"_id": 0}) or {}
        return outils.reglages_valides(doc)

    async def _numero() -> str:
        """Numéro « CD-AAAA-NNNNN » tiré d'un compteur atomique annuel."""
        annee = maintenant().year
        res = await db.counters.find_one_and_update({"_id": outils.compteur_annuel(annee)}, {"$inc": {"seq": 1}},
                                                    upsert=True, return_document=True)
        if res is None:   # certains pilotes renvoient None à la création
            res = await db.counters.find_one({"_id": outils.compteur_annuel(annee)})
        return outils.numero_session(annee, int((res or {}).get("seq", 1)))

    async def _client_du_poste(poste: Dict[str, Any], demande: Optional[str]) -> Optional[Dict[str, Any]]:
        """Client SAWALI de la prise en main : choisi par le technicien, sinon celui du poste, sinon par le nom du site."""
        candidats = [demande, poste.get("client_id")]
        for cid in candidats:
            if cid:
                c = await db.users.find_one({"id": cid}, {"_id": 0, "id": 1, "company": 1, "full_name": 1})
                if c:
                    return c
        try:
            from routes.support_loois_sessions import client_par_nom
            cid = await client_par_nom(db, poste.get("ecole"))
        except Exception:  # noqa: BLE001 — recherche facultative
            cid = None
        if cid:
            return await db.users.find_one({"id": cid}, {"_id": 0, "id": 1, "company": 1, "full_name": 1})
        return None

    def _id_machine(poste: Dict[str, Any]) -> str:
        """Identifiant de l'ORDINATEUR (sans l'utilisateur Windows) : sert aux identifiants Windows mémorisés,
        communs à toutes les fiches d'un même poste (icône de l'utilisateur et service Windows)."""
        if poste.get("ecole") is not None and poste.get("poste"):
            from routes.support_loois import poste_id as calculer_poste_id
            # Lot 135.7 : le CLIENT (clé Loois) fait partie de l'identifiant. Avant, deux clients ayant un ordinateur de même
            # nom (ex. « XVERSER » chez trois pharmacies, « école » = nom de la machine) partageaient les mêmes
            # identifiants Windows et les mêmes dossiers : on affichait ceux d'une autre machine.
            ecole = f"{poste.get('cle_client_code') or ''}|{poste.get('ecole') or ''}"
            return calculer_poste_id(ecole, poste.get("poste") or "", "")
        return str(poste.get("id") or "")

    async def _ids_identifiants(poste: Dict[str, Any]) -> List[str]:
        """Lot 677 : toutes les clés d'identifiants d'un même ordinateur (client + nom de machine). Le nom du SITE peut changer
        d'une prise en main à l'autre (clinique / pharmacie) : l'identifiant mémorisé ne doit pas être perdu pour autant."""
        ids = [_id_machine(poste)]
        nom = str(poste.get("poste") or "").lower()
        if nom and poste.get("cle_client_code"):
            fiches = await db.support_loois_postes.find(
                {"cle_client_code": poste.get("cle_client_code")}, {"_id": 0, "id": 1, "poste": 1, "ecole": 1, "cle_client_code": 1}).to_list(500)
            ids += [_id_machine(f) for f in fiches if str(f.get("poste") or "").lower() == nom]
        return list(dict.fromkeys(ids))

    async def _identifiants_du_poste(poste: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Lot 677 : l'identifiant Windows le plus récent de cet ordinateur, quel que soit le site sous lequel il a été saisi."""
        docs = await db.controle_distance_identifiants.find({"id": {"$in": await _ids_identifiants(poste)}}, {"_id": 0}).to_list(50)
        return max((d for d in docs if d.get("mdp_chiffre")), key=lambda d: d.get("maj_le") or "", default=None)

    async def _ouvrir_ticket(session: Dict[str, Any]) -> None:
        """Ticket du client ouvert au DÉBUT de la prise en main (même forme que les tickets du support Loois)."""
        if session.get("ticket_id") or not session.get("client_id") or not (await _reglages())["ticket_automatique"]:
            return
        client_doc = await db.users.find_one({"id": session["client_id"]}, {"_id": 0, "password_hash": 0})
        if not client_doc:
            return
        try:
            from routes.support_loois_sessions import numero_ticket
            numero_tk = await numero_ticket(db, client_doc)
        except Exception:  # noqa: BLE001
            numero_tk = f"TKT-{session.get('numero')}"
        quand = iso(maintenant())
        motif = f"Prise en main {session.get('numero') or ''} — {session.get('poste_nom') or 'poste Loois'}"
        if session.get("motif"):
            motif += f" ({session['motif']})"
        ticket = {
            "id": uuid.uuid4().hex, "number": numero_tk, "client_id": client_doc["id"],
            "contact_id": session.get("poste_id"), "contact_name": session.get("poste_nom"), "contact_phone": None,
            "contact_ids": [], "motif": motif[:300], "status": "open", "notes": None,
            "opened_at": quand, "opened_by_id": session.get("technicien_id"), "opened_by_label": session.get("technicien_nom"),
            "closed_at": None, "closed_by_id": None, "closed_by_label": None, "outcome": None, "resolution_note": None,
            "created_at": quand, "updated_at": quand, "session_wa_minutes": None, "session_wa_debut": None,
            "session_wa_fin": None, "rappels_envoyes": [],
            "source": "controle_distance", "controle_distance_id": session["id"], "poste_id": session.get("poste_id"),
        }
        await db.support_tickets.insert_one(dict(ticket))
        await db.controle_distance_sessions.update_one(
            {"id": session["id"]}, {"$set": {"ticket_id": ticket["id"], "ticket_number": numero_tk}})
        await _evenement(client_doc["id"], "ticket", "created", f"{numero_tk} — {motif[:80]}", ticket["id"], session)

    async def _evenement(client_id: Optional[str], kind: str, action: str, libelle: str, cible: str,
                         session: Dict[str, Any]) -> None:
        """Fil d'activité du client (journal d'activités) ; jamais bloquant."""
        if not client_id:
            return
        try:
            await db.activity_events.insert_one({
                "id": uuid.uuid4().hex, "client_id": client_id, "kind": kind, "action": action, "label": libelle,
                "target_id": cible, "actor_id": session.get("technicien_id"), "actor_label": session.get("technicien_nom"),
                "ts": iso(maintenant())})
        except Exception:  # noqa: BLE001
            pass

    async def _cloturer_ticket(session: Dict[str, Any], motif: str) -> None:
        """Ticket clôturé à la fin (intervention créée dans l'historique du client)."""
        if not session.get("ticket_id"):
            return
        ticket = await db.support_tickets.find_one({"id": session["ticket_id"]}, {"_id": 0})
        if not ticket:
            return
        try:
            module = tickets
            if module is None:
                import tickets_clients as module  # noqa: PLW0127 — import tardif (base réelle)
            bilan = await module.cloturer_ticket(
                ticket, outcome="done",
                acteur={"id": session.get("technicien_id"), "full_name": session.get("technicien_nom")},
                note=f"Prise en main {session.get('numero') or ''} terminée ({motif})"
                     + (f"\nNote du technicien : {session['note_intervention']}" if session.get("note_intervention") else ""),   # lot 282
                taches=taches_effectuees(session.get("taches")))   # lot 140 : maintenance du disque → tâches effectuées
            inter = (bilan or {}).get("intervention") or {}
            if inter:
                await db.controle_distance_sessions.update_one({"id": session["id"]}, {"$set": {
                    "intervention_id": inter.get("id"), "intervention_number": inter.get("intervention_number")}})
        except Exception:  # noqa: BLE001 — la session se termine même si l'historique échoue
            logger.exception("[controle_distance] clôture du ticket %s impossible", session.get("ticket_id"))

    async def _noter_action(sid: str, action: Dict[str, Any]) -> None:
        """Action du technicien gardée dans le journal de la session (200 dernières)."""
        try:
            await db.controle_distance_sessions.update_one(
                {"id": sid}, {"$push": {"actions": {"$each": [{**action, "le": iso(maintenant())}], "$slice": -200}}})
        except Exception:  # noqa: BLE001
            pass

    async def _injecter_identifiants(sid: str, session: Dict[str, Any], origine: str) -> Optional[str]:
        """Envoie au POSTE l'identifiant Windows mémorisé (le navigateur ne le reçoit jamais). Renvoie une erreur lisible."""
        poste = await db.support_loois_postes.find_one({"id": session.get("poste_id")}, {"_id": 0}) or {}
        doc = await _identifiants_du_poste(poste or {"id": session.get("poste_id")})
        trame = outils.trame_identifiants(doc or {})
        if not trame:
            return "Aucun identifiant Windows mémorisé pour ce poste (ou à saisir de nouveau)."
        if not await relais.envoyer_json(sid, "poste", trame):
            return "Poste injoignable."
        await _noter_action(sid, {"type": "identifiants_windows", "detail": origine})
        return None

    async def _expirer(session: Dict[str, Any]) -> Dict[str, Any]:
        """Passe en « expiree » une demande sans réponse ou un accord sans connexion, au-delà du délai."""
        if session.get("statut") == "demandee" and session.get("expire_le", "") < iso(maintenant()):
            await db.controle_distance_sessions.update_one(
                {"id": session["id"], "statut": "demandee"},
                {"$set": {"statut": "expiree", "fin_le": iso(maintenant()), "motif_fin": "sans réponse du poste"}})
            session["statut"] = "expiree"
        return session

    async def _terminer(sid: str, motif: str) -> None:
        """Clôt la session et complète le journal (durée)."""
        s = await db.controle_distance_sessions.find_one({"id": sid}, {"_id": 0})
        _durees.pop(sid, None)
        _jalons.pop(sid, None)
        _ecrans.pop(sid, None)
        _image_demandee.pop(sid, None)
        if not s or s.get("statut") in ("terminee", "refusee", "expiree"):
            await relais.fermer(sid, motif)
            return
        fin = maintenant()
        debut = s.get("debut_le") or s.get("accepte_le") or s.get("cree_le")
        try:
            duree = int((fin - datetime.fromisoformat(debut)).total_seconds()) if debut else 0
        except ValueError:
            duree = 0
        # Lot 135 : délais mesurés (accord, connexion) gardés avec la session
        delais = outils.delais_session(s, iso(fin))
        resultat = await db.controle_distance_sessions.update_one(
            {"id": sid, "statut": {"$nin": ["terminee", "refusee", "expiree"]}},
            {"$set": {"statut": "terminee", "fin_le": iso(fin), "duree_s": max(0, duree),
                      "delai_accord_s": delais["delai_accord_s"], "delai_connexion_s": delais["delai_connexion_s"],
                      "motif_fin": motif}})
        await relais.fermer(sid, motif)
        _identifiants_saisis.discard(sid)
        if not resultat.modified_count:
            return   # déjà clôturée par l'autre bout
        logger.info("[controle_distance] session %s terminée (%s, %s s)", sid, motif, duree)
        # Lot 135 : ticket clôturé + journal d'activités du client (temps de connexion)
        s = await db.controle_distance_sessions.find_one({"id": sid}, {"_id": 0}) or s
        await _cloturer_ticket(s, motif)
        await _evenement(s.get("client_id"), "controle_distance", "terminee", outils.resume_mesures(s), sid, s)

    # --- 1. Le technicien demande une session -------------------------------------------------------------------
    @router.post("/controle-distance/sessions")
    async def demander(payload: DemandeSession, user: Dict[str, Any] = Depends(_technicien)):
        poste = await db.support_loois_postes.find_one({"id": payload.poste_id}, {"_id": 0})
        if not poste:
            raise HTTPException(status_code=404, detail="Poste Loois inconnu")
        if not poste.get("cle_client_code"):
            raise HTTPException(status_code=403,
                                detail="Ce poste n'utilise pas de clé client : prise en main impossible")
        if str(poste.get("cle_client_code") or "").startswith("CAD-"):   # appareil d'un abonné
            from routes.cad import appareil_utilisable
            if not await appareil_utilisable(db, payload.poste_id[4:]):
                raise HTTPException(status_code=403, detail="Appareil retiré ou abonnement inactif : prise en main impossible")
        # Lot 131.1 : poste sans surveillance (clé « LKS-… ») → il accepte seul : réservé au super-admin
        if poste.get("sans_surveillance") and not est_super_admin(user):
            raise HTTPException(status_code=403, detail="Poste sans surveillance : prise en main réservée au super-admin")
        # Une seule demande ou session ouverte à la fois par poste
        # Lot 695 : un administrateur (ou le technicien de la session) peut la fermer de force puis reprendre la main
        ouvertes = await db.controle_distance_sessions.find(
            {"poste_id": payload.poste_id, "statut": {"$in": ["demandee", "acceptee", "en_cours"]}}, {"_id": 0}).to_list(20)
        ouvertes = [s for s in [await _expirer(o) for o in ouvertes] if s.get("statut") != "expiree"]
        if ouvertes:
            admin = est_super_admin(user) or str(user.get("role") or "").lower() in ("admin", "super_admin")
            peut_forcer = admin or all(s.get("technicien_id") == user.get("id") for s in ouvertes)
            if not payload.forcer:
                billet = await _billet_spectateur(poste, ouvertes[0], user)
                if billet:
                    return billet
            if not (payload.forcer and peut_forcer):
                par = ouvertes[0].get("technicien_nom") or "un autre technicien"
                raise HTTPException(status_code=409, detail={
                    "code": "session_ouverte", "peut_forcer": peut_forcer,
                    "message": f"Une session est déjà ouverte pour ce poste (par {par})"})
            for s in ouvertes:
                await _terminer(s["id"], f"déconnexion forcée par {user.get('full_name') or user.get('email')}")
        # Lot 135 : client SAWALI de la prise en main (ticket automatique) ; le choix du technicien est retenu pour le poste
        client = await _client_du_poste(poste, payload.client_id)
        if client and payload.client_id and client["id"] == payload.client_id and poste.get("client_id") != client["id"]:
            await db.support_loois_postes.update_one({"id": payload.poste_id}, {"$set": {"client_id": client["id"]}})
        session = {
            "id": str(uuid.uuid4()), "numero": await _numero(),   # lot 135 : « CD-AAAA-NNNNN »
            "poste_id": payload.poste_id, "poste_nom": poste.get("nom"),
            "agent_service": bool(poste.get("agent_service")),
            "type_poste": poste.get("type_poste") or "windows",   # lot 698
            "client_id": (client or {}).get("id"),
            "client_nom": (client or {}).get("company") or (client or {}).get("full_name"),
            "cle_client_code": poste.get("cle_client_code"),
            "technicien_id": user.get("id"), "technicien_nom": user.get("full_name") or user.get("email"),
            "mode_demande": payload.mode, "mode": payload.mode, "motif": (payload.motif or "").strip(),
            "statut": "demandee", "cree_le": iso(maintenant()),
            "par_abonne": user.get("role") == "abonne",   # posé dès la création : l'appareil peut interroger aussitôt
            "poste_sans_surveillance": bool(poste.get("sans_surveillance")),
            "expire_le": iso(maintenant() + timedelta(seconds=DELAI_REPONSE_S)),
        }
        await db.controle_distance_sessions.insert_one(dict(session))
        session.pop("_id", None)
        # Lot 515 : une demande vient d'être créée → plus aucun poste ne doit répondre « rien » de mémoire
        _sans_demande["generation"] += 1
        _sans_demande["postes"].clear()
        return {"session_id": session["id"], "numero": session["numero"], "statut": "demandee",
                "delai_reponse_s": DELAI_REPONSE_S, "client_nom": session["client_nom"]}

    # --- 2. Le poste vérifie s'il a une demande en attente --------------------------------------------------------
    # Lot 515 — chaque poste interroge toutes les 5 s (plus de 200 000 appels en une demi-journée, le premier poste de charge
    # du serveur) et la réponse est presque toujours « aucune demande ». Ce « rien » est gardé en mémoire par poste et par clé
    # (60 s au plus) et effacé dès qu'une demande est créée (fonction demander, la SEULE qui crée une demande, dans ce même
    # processus : le serveur tourne en une seule instance). Le numéro de génération évite le cas limite d'une interrogation
    # commencée juste avant la création d'une demande : son « rien » n'est alors pas gardé.
    _sans_demande: Dict[str, Any] = {"generation": 0, "postes": {}}
    SANS_DEMANDE_TTL_S = 60

    # --- Lot 711 : installation silencieuse de SAWALI Assistance par le service Loois -----------------------------
    ORDRE_VALIDE = timedelta(hours=24)

    def _avant(version: str, reference: str) -> bool:
        """Vrai si « version » (1.2.0) est plus ancienne que « reference » ; faux si elle est illisible."""
        try:
            return tuple(int(x) for x in version.split(".")[:3]) < tuple(int(x) for x in reference.split(".")[:3])
        except ValueError:
            return False

    async def _ordre_assistance(poste_id: str) -> Dict[str, Any]:
        """Ordre joint à la réponse du sondage du service Loois : installation demandée à la console, ou, si le réglage
        automatique est actif, installation d'un poste qui n'a jamais eu le programme et mise à jour des anciennes versions."""
        p = await db.support_loois_postes.find_one(
            {"id": poste_id}, {"_id": 0, "assistance": 1, "assistance_ordre": 1, "assistance_eu": 1}) or {}
        installe = p.get("assistance")
        if installe is None:
            return {}
        absent, ancien = installe == "non", _avant(installe, assistance_windows.VERSION_AUTONOME)
        if not absent and not ancien:
            return {}
        o = p.get("assistance_ordre") or {}
        valide = iso(maintenant() - ORDRE_VALIDE)
        if not (o.get("etat") == "demandee" and str(o.get("le")) >= valide):
            if not (await _reglages())["assistance_auto"]:
                return {}
            # Un programme retiré par le client n'est pas réinstallé d'office ; un échec n'est retenté qu'après 24 h
            if absent and p.get("assistance_eu"):
                return {}
            if o.get("etat") == "echec" and o.get("version") == assistance_windows.VERSION and str(o.get("fini_le")) >= valide:
                return {}
            o = {"etat": "demandee", "le": iso(maintenant()), "par": "automatique", "version": assistance_windows.VERSION}
            await db.support_loois_postes.update_one(
                {"id": poste_id}, {"$set": {"assistance_ordre": o}, "$push": {"assistance_journal": {"$each": [o], "$slice": -20}}})
        return {"installer_assistance": {"sha256": assistance_windows.SHA256, "version": assistance_windows.VERSION}}

    @router.get("/controle-distance/assistance-windows")
    async def version_assistance_windows():
        # Public : lu par le service SAWALI Assistance des PC pour se mettre à jour (le programme est déjà public)
        return {"version": assistance_windows.VERSION, "sha256": assistance_windows.SHA256}

    @router.post("/controle-distance/postes/{poste_id}/installer-assistance")
    async def installer_assistance(poste_id: str, user: Dict[str, Any] = Depends(_technicien)):
        # Installer un programme de prise en main chez un client : super-administrateur seul
        if not est_super_admin(user):
            raise HTTPException(status_code=403, detail="Installation à distance réservée au super-admin")
        p = await db.support_loois_postes.find_one({"id": poste_id}, {"_id": 0})
        if not p or p.get("cad") or not p.get("agent_service") or not p.get("cle_client_code"):
            raise HTTPException(status_code=400, detail="Installation possible seulement sur une fiche « service Windows » de Loois")
        if p.get("assistance") is None:
            raise HTTPException(status_code=409, detail="Le service Loois de ce poste doit d'abord être mis à jour")
        if p.get("assistance") != "non":
            raise HTTPException(status_code=409, detail="SAWALI Assistance est déjà installé sur ce poste")
        ordre = {"etat": "demandee", "le": iso(maintenant()), "par": user.get("full_name") or user.get("email"),
                 "version": assistance_windows.VERSION}
        await db.support_loois_postes.update_one(
            {"id": poste_id}, {"$set": {"assistance_ordre": ordre}, "$push": {"assistance_journal": {"$each": [ordre], "$slice": -20}}})
        _derniere_fiche.pop(poste_id, None)   # remis dès le prochain sondage du poste
        return {"assistance_ordre": ordre}

    @router.post("/controle-distance/poste/assistance")
    async def compte_rendu_assistance(request: Request, payload: Dict[str, Any] = Body(...),
                                      identite: Dict[str, Any] = Depends(_poste_de_la_requete)):
        from urllib.parse import unquote
        from routes.support_loois import nettoyer
        etat = str(payload.get("etat") or "")
        if identite.get("appareil") or etat not in ("installee", "deja", "echec"):
            raise HTTPException(status_code=400, detail="Compte rendu invalide")
        # Même calcul d'identifiant que le sondage du service : un poste ne parle que pour sa propre fiche
        h = request.headers
        poste_id = id_fiche_service(identite.get("code"), nettoyer(unquote(h.get("x-loois-ecole") or ""), 80),
                                    nettoyer(unquote(h.get("x-loois-poste") or ""), 60))
        p = await db.support_loois_postes.find_one({"id": poste_id}, {"_id": 0, "assistance_ordre": 1})
        if not p or (p.get("assistance_ordre") or {}).get("etat") != "demandee":
            raise HTTPException(status_code=404, detail="Aucune installation demandée pour ce poste")
        ordre = {**p["assistance_ordre"], "etat": etat, "detail": str(payload.get("detail") or "")[:200], "fini_le": iso(maintenant())}
        maj: Dict[str, Any] = {"assistance_ordre": ordre}
        if etat != "echec":
            maj["assistance"] = str(payload.get("version") or "")[:30] or "oui"
            maj["assistance_eu"] = True
        await db.support_loois_postes.update_one(
            {"id": poste_id}, {"$set": maj, "$push": {"assistance_journal": {"$each": [ordre], "$slice": -20}}})
        return {"ok": True}

    @router.get("/controle-distance/poste/demande")
    async def demande_en_attente(request: Request, poste_id: Optional[str] = None,
                                 identite: Dict[str, Any] = Depends(_poste_de_la_requete)):
        # Sans poste_id : identifiant déduit des en-têtes X-Loois-Ecole / -Poste / -Utilisateur (même calcul
        # que le support Loois, donc le même fil de discussion et la même fiche de poste)
        ordre: Dict[str, Any] = {}   # lot 711 : installation de SAWALI Assistance demandée pour ce poste
        if identite.get("appareil"):
            # Lot 698 : l'identifiant vient du REGISTRE, jamais de ce que l'appareil déclare
            a = identite["appareil"]
            poste_id = f"cad-{a['id']}"
            # Lot 715 : la version suit les mises à jour de l'application (avant : figée au rattachement)
            version = (request.headers.get("x-cad-version") or "").strip()[:20]
            if version and version != a.get("version"):
                a["version"] = version
                await db.cad_appareils.update_one({"id": a["id"]}, {"$set": {"version": version}})
                _derniere_fiche.pop(poste_id, None)
            if time.monotonic() - _derniere_fiche.get(poste_id, 0.0) > 60:
                _derniere_fiche[poste_id] = time.monotonic()
                await db.support_loois_postes.update_one(
                    {"id": poste_id},
                    {"$set": {"nom": f"{identite.get('libelle')} — {a.get('nom')} · {'Windows' if identite['type_poste'] == 'windows' else 'Android'}",
                              "type_poste": identite["type_poste"], "cad": True,   # lot 705 : appareil d'un abonné
                              "agent_service": identite["type_poste"] == "windows", "ecole": identite.get("libelle"), "poste": a.get("nom"), "utilisateur": "",
                              "cle_client_code": identite.get("code"), "cle_client_libelle": identite.get("libelle"),
                              "version_poste": a.get("version"), "sans_surveillance": False,
                              "signal_controle_distance": iso(maintenant())},
                     "$setOnInsert": {"id": poste_id, "premier_contact": iso(maintenant())}},
                    upsert=True)
        elif not poste_id:
            from urllib.parse import unquote
            from routes.support_loois import nettoyer, nom_affiche, poste_id as calculer_poste_id
            h = request.headers
            ecole = nettoyer(unquote(h.get("x-loois-ecole") or ""), 80)
            nom_poste = nettoyer(unquote(h.get("x-loois-poste") or ""), 60)
            utilisateur = nettoyer(unquote(h.get("x-loois-utilisateur") or ""), 60)
            # Lot 135 : agent du SERVICE WINDOWS Loois → fiche « machine » (sans utilisateur), qui fonctionne écran
            # verrouillé, à l'écran de connexion et session fermée
            agent_service = (h.get("x-loois-agent") or "").strip().lower() == "service"
            if agent_service:
                utilisateur = ""
            ancien_id = poste_id = calculer_poste_id(ecole, nom_poste, utilisateur)
            if agent_service:
                poste_id = id_fiche_service(identite.get("code"), ecole, nom_poste)
            # Sans nom de site, le service envoie le nom de la machine : on affiche alors le client à la place
            site_affiche = ecole
            if agent_service and ecole.lower() == nom_poste.lower() and identite.get("libelle"):
                site_affiche = identite["libelle"]
            # Lot 131.1 : fiche du poste tenue à jour (au plus une écriture par minute), même s'il n'a jamais ouvert le
            # chat du support : il apparaît ainsi dans la liste des postes de la rubrique « Contrôle à distance »
            if time.monotonic() - _derniere_fiche.get(poste_id, 0.0) > 60:
                _derniere_fiche[poste_id] = time.monotonic()
                nouveaux = {"id": poste_id, "premier_contact": iso(maintenant())}
                if agent_service:
                    # Lot 672 : ancienne fiche (partagée entre homonymes) reprise puis retirée. Le client choisi n'est gardé
                    # que si la machine avait un nom de site : sinon il pouvait venir d'un autre client.
                    ancienne = await db.support_loois_postes.find_one({"id": ancien_id, "agent_service": True}, {"_id": 0})
                    if ancienne:
                        if ancienne.get("cle_client_code") == identite.get("code") and ecole.lower() != nom_poste.lower():
                            for champ in ("client_id", "premier_contact"):
                                if ancienne.get(champ):
                                    nouveaux[champ] = ancienne[champ]
                        await db.support_loois_postes.delete_one({"id": ancien_id, "agent_service": True})
                await db.support_loois_postes.update_one(
                    {"id": poste_id},
                    {"$set": {"nom": nom_affiche(site_affiche, nom_poste, utilisateur) + (" · service Windows" if agent_service else ""),
                              "agent_service": agent_service, "ecole": ecole, "poste": nom_poste,
                              "utilisateur": utilisateur, "cle_client_code": identite.get("code"),
                              "cle_client_libelle": identite.get("libelle"),
                              # Lot 676 : version de Loois annoncée par le poste (postes à jour du lot 676)
                              **({"version_poste": (h.get("x-loois-version") or "").strip()[:30]} if h.get("x-loois-version") else {}),
                              "sans_surveillance": bool(identite.get("sans_surveillance")),
                              # Lot 711 : SAWALI Assistance sur ce poste (« non » ou sa version) ; absent = service trop ancien
                              **({"assistance": h.get("x-loois-assistance").strip()[:30]} if agent_service and h.get("x-loois-assistance") else {}),
                              # Lot 713 : le poste a déjà eu le programme (un retrait par le client sera respecté)
                              **({"assistance_eu": True} if agent_service and (h.get("x-loois-assistance") or "non").strip() != "non" else {}),
                              "signal_controle_distance": iso(maintenant())},
                     "$setOnInsert": nouveaux},
                    upsert=True)
                if agent_service:
                    ordre = await _ordre_assistance(poste_id)
        cle_cache = (poste_id, identite.get("code"))
        vu = _sans_demande["postes"].get(cle_cache)
        if vu is not None and time.monotonic() - vu < SANS_DEMANDE_TTL_S:
            return {"demande": None, **ordre}                      # lot 515 : aucune demande créée depuis la dernière vérification
        generation = _sans_demande["generation"]
        s = await db.controle_distance_sessions.find_one(
            {"poste_id": poste_id, "statut": "demandee", "cle_client_code": identite.get("code")}, {"_id": 0},
            sort=[("cree_le", -1)])
        if s:
            s = await _expirer(s)
        if not s or s.get("statut") != "demandee":
            if generation == _sans_demande["generation"]:
                if len(_sans_demande["postes"]) > 5000:       # garde-fou mémoire
                    _sans_demande["postes"].clear()
                _sans_demande["postes"][cle_cache] = time.monotonic()
            return {"demande": None, **ordre}
        return {**ordre, "demande": {"session_id": s["id"], "technicien": s.get("technicien_nom"), "mode": s.get("mode"),
                            "motif": s.get("motif"), "expire_le": s.get("expire_le"),
                            "numero": s.get("numero"),   # lot 135 : affiché dans la fenêtre d'accord
                            "enregistree": bool(not s.get("sans_video") and (await _reglages())["enregistrement_video"]),   # lot 135 : bandeau « REC »
                            # Lot 131.1 : vrai si CE poste utilise la clé sans surveillance → Loois accepte seul
                            "sans_surveillance": accord_seul(identite, s)}}

    # --- 3. Le poste accepte ou refuse -----------------------------------------------------------------------------
    @router.post("/controle-distance/poste/sessions/{sid}/reponse")
    async def repondre(sid: str, payload: ReponsePoste, identite: Dict[str, Any] = Depends(_poste_de_la_requete)):
        filtre = {"id": sid, "cle_client_code": identite.get("code")}
        if identite.get("appareil"):
            filtre["poste_id"] = f"cad-{identite['appareil']['id']}"      # un appareil ne répond que pour lui-même
        s = await db.controle_distance_sessions.find_one(filtre, {"_id": 0})
        if not s:
            raise HTTPException(status_code=404, detail="Demande introuvable")
        s = await _expirer(s)
        if s.get("statut") != "demandee":
            raise HTTPException(status_code=409, detail="Demande expirée ou déjà traitée")
        # Lot 131.1 : un accord automatique n'est admis que d'un poste muni de la clé sans surveillance
        automatique = bool(payload.accepte and payload.automatique)
        if automatique and not accord_seul(identite, s):
            raise HTTPException(status_code=403, detail="Accord automatique réservé aux postes sans surveillance")
        if not payload.accepte:
            await db.controle_distance_sessions.update_one(
                {"id": sid}, {"$set": {"statut": "refusee", "fin_le": iso(maintenant()),
                                       "motif_fin": "refusée par l'utilisateur du poste"}})
            return {"statut": "refusee"}
        # Le poste peut seulement réduire les droits demandés
        mode = s["mode_demande"]
        if payload.mode == "voir":
            mode = "voir"
        jeton_poste, jeton_tech = nouveau_jeton(), nouveau_jeton()
        resultat = await db.controle_distance_sessions.update_one(
            {"id": sid, "statut": "demandee"},
            {"$set": {"statut": "acceptee", "mode": mode, "accepte_le": iso(maintenant()),
                      "sans_surveillance": automatique,   # lot 131.1 : accord donné par le poste sans surveillance
                      "connexion_avant": iso(maintenant() + timedelta(seconds=DELAI_CONNEXION_S)),
                      "jeton_poste_hash": empreinte(jeton_poste), "jeton_poste_utilise": False,
                      "jeton_tech_hash": empreinte(jeton_tech), "jeton_tech_utilise": False,
                      "jeton_tech_remis": False}})
        if not resultat.modified_count:
            raise HTTPException(status_code=409, detail="Demande déjà traitée")
        # Le jeton du technicien est gardé en mémoire le temps qu'il le récupère (une seule fois)
        _jetons_tech_a_remettre[sid] = jeton_tech
        return {"statut": "acceptee", "mode": mode, "jeton": jeton_poste, "duree_max_s": DUREE_MAX_S}

    _jetons_tech_a_remettre: Dict[str, str] = {}

    # --- 4. Le technicien suit sa demande (et reçoit son jeton une seule fois) -------------------------------------
    @router.get("/controle-distance/sessions/{sid}")
    async def etat(sid: str, user: Dict[str, Any] = Depends(_technicien)):
        s = await db.controle_distance_sessions.find_one({"id": sid}, {"_id": 0})
        if not s or s.get("technicien_id") != user.get("id"):
            raise HTTPException(status_code=404, detail="Session introuvable")
        s = await _expirer(s)
        motif_ticket = s.get("ticket_motif")
        if not motif_ticket and s.get("ticket_id"):   # lot 282 : motif d'origine du ticket (modifiable)
            tk = await db.support_tickets.find_one({"id": s["ticket_id"]}, {"_id": 0, "motif": 1}) or {}
            motif_ticket = tk.get("motif")
        reponse = {"session_id": sid, "statut": s["statut"], "mode": s.get("mode"), "poste_nom": s.get("poste_nom"),
                   "motif_fin": s.get("motif_fin"),
                   # Lot 135
                   "numero": s.get("numero"), "client_nom": s.get("client_nom"), "client_id": s.get("client_id"), "ticket_number": s.get("ticket_number"),
                   # Lot 282 : motif et note actuels du ticket (fenêtre « Modifier le ticket »)
                   "ticket_motif": motif_ticket, "note_intervention": s.get("note_intervention") or ""}
        if s["statut"] == "acceptee" and not s.get("jeton_tech_remis"):
            jeton = _jetons_tech_a_remettre.pop(sid, None)
            if jeton:
                await db.controle_distance_sessions.update_one({"id": sid}, {"$set": {"jeton_tech_remis": True}})
                reponse["jeton"] = jeton
        return reponse

    # --- Lot 282 : modifier le motif du ticket d'intervention et laisser une note de rappel pour la prochaine prise en main -----
    @router.put("/controle-distance/sessions/{sid}/ticket")
    async def modifier_ticket(sid: str, payload: TicketModif, user: Dict[str, Any] = Depends(_technicien)):
        """Le technicien corrige le MOTIF du ticket de la prise en main et/ou écrit une NOTE : la note est ajoutée à l'intervention
        (à la clôture) et affichée en RAPPEL à la prochaine prise en main de ce même ordinateur, jusqu'à ce qu'on la supprime."""
        s = await db.controle_distance_sessions.find_one({"id": sid}, {"_id": 0})
        if not s or s.get("technicien_id") != user.get("id"):
            raise HTTPException(status_code=404, detail="Session introuvable")
        motif = None if payload.motif is None else payload.motif.strip()
        note = None if payload.note is None else payload.note.strip()
        if motif is not None and not motif:
            raise HTTPException(status_code=422, detail="Le motif du ticket ne peut pas être vide")
        maj_session: Dict[str, Any] = {}
        if motif is not None:
            maj_session["ticket_motif"] = motif
            if s.get("ticket_id"):
                await db.support_tickets.update_one({"id": s["ticket_id"]}, {"$set": {"motif": motif, "updated_at": iso(maintenant())}})
        if note is not None:
            maj_session["note_intervention"] = note
            if s.get("ticket_id"):
                await db.support_tickets.update_one({"id": s["ticket_id"]}, {"$set": {"notes": note or None, "updated_at": iso(maintenant())}})
            # Rappel gardé avec l'ordinateur (même document que ses dossiers de transfert) : pas de nouvelle collection
            poste = await db.support_loois_postes.find_one({"id": s.get("poste_id")}, {"_id": 0}) or {"id": s.get("poste_id")}
            mid = _id_machine(poste)
            if note:
                rappel = {"note": note, "session_id": sid, "session_numero": s.get("numero"), "ticket_number": s.get("ticket_number"),
                          "par": user.get("full_name") or user.get("email") or "", "le": iso(maintenant())}
                await db.controle_distance_dossiers.update_one(
                    {"id": mid}, {"$set": {"rappel": rappel, "maj_le": iso(maintenant())}, "$setOnInsert": {"id": mid}}, upsert=True)
            else:
                await db.controle_distance_dossiers.update_one({"id": mid}, {"$unset": {"rappel": ""}})
        if maj_session:
            await db.controle_distance_sessions.update_one({"id": sid}, {"$set": maj_session})
            details = []
            if motif is not None:
                details.append(f"motif : {motif[:80]}")
            if note is not None:
                details.append("note ajoutée" if note else "note retirée")
            await _noter_action(sid, {"type": "ticket_modifie", "detail": " · ".join(details)})
        s = await db.controle_distance_sessions.find_one({"id": sid}, {"_id": 0}) or s
        return {"ticket_number": s.get("ticket_number"), "ticket_motif": s.get("ticket_motif"), "note_intervention": s.get("note_intervention") or ""}

    @router.delete("/controle-distance/postes/{poste_id}/rappel")
    async def supprimer_rappel(poste_id: str, user: Dict[str, Any] = Depends(_technicien)):
        """Lot 282 — le technicien a lu le rappel de la dernière intervention : il n'est plus affiché aux prochaines prises en main."""
        p = await db.support_loois_postes.find_one({"id": poste_id}, {"_id": 0})
        if not p:
            raise HTTPException(status_code=404, detail="Poste Loois inconnu")
        await db.controle_distance_dossiers.update_one({"id": _id_machine(p)}, {"$unset": {"rappel": ""}})
        return {"rappel": None}

    # --- Lot 581 : changer le client / tenant À TOUT MOMENT de la prise en main (souvent la vraie identité n'apparaît qu'une fois connecté) ---
    @router.put("/controle-distance/sessions/{sid}/client")
    async def changer_client(sid: str, payload: ClientSession, user: Dict[str, Any] = Depends(_technicien)):
        """Rattache la session (et le poste, et le ticket automatique) au client choisi ; le journal garde l'ancien et le nouveau nom."""
        s = await db.controle_distance_sessions.find_one({"id": sid}, {"_id": 0})
        if not s or s.get("technicien_id") != user.get("id"):
            raise HTTPException(status_code=404, detail="Session introuvable")
        c = await db.users.find_one({"id": payload.client_id}, {"_id": 0, "id": 1, "company": 1, "full_name": 1})
        if not c:
            raise HTTPException(status_code=404, detail="Client introuvable")
        nom = c.get("company") or c.get("full_name")
        ancien_id, ancien_nom = s.get("client_id"), s.get("client_nom")
        if ancien_id == c["id"]:
            return {"client_id": c["id"], "client_nom": nom, "inchange": True}
        # la session, le poste (prochaines prises en main) et le ticket de la session suivent le nouveau client
        await db.controle_distance_sessions.update_one({"id": sid}, {"$set": {"client_id": c["id"], "client_nom": nom}})
        if s.get("poste_id"):
            await db.support_loois_postes.update_one({"id": s["poste_id"]}, {"$set": {"client_id": c["id"]}})
        if s.get("ticket_id"):
            await db.support_tickets.update_one({"id": s["ticket_id"]}, {"$set": {"client_id": c["id"], "updated_at": iso(maintenant())}})
        s2 = dict(s, client_id=c["id"], client_nom=nom)
        await _evenement(c["id"], "controle_distance", "client_change",
                         f"Prise en main {s.get('numero') or ''} rattachée à ce client (avant : {ancien_nom or 'aucun'})", sid, s2)
        if ancien_id:
            await _evenement(ancien_id, "controle_distance", "client_change",
                             f"Prise en main {s.get('numero') or ''} rattachée finalement à {nom}", sid, s2)
        # un ticket n'existait pas encore (client inconnu au départ) : on l'ouvre maintenant
        if not s.get("ticket_id") and s.get("statut") in ("acceptee", "en_cours"):
            await _ouvrir_ticket(s2)
        return {"client_id": c["id"], "client_nom": nom, "inchange": False}

    @router.post("/controle-distance/sessions/{sid}/arreter")
    async def arreter(sid: str, user: Dict[str, Any] = Depends(_technicien)):
        s = await db.controle_distance_sessions.find_one({"id": sid}, {"_id": 0})
        if not s or s.get("technicien_id") != user.get("id"):
            raise HTTPException(status_code=404, detail="Session introuvable")
        if s.get("statut") == "demandee":
            await db.controle_distance_sessions.update_one(
                {"id": sid}, {"$set": {"statut": "terminee", "fin_le": iso(maintenant()),
                                       "motif_fin": "demande annulée par le technicien"}})
            return {"statut": "terminee"}
        await _terminer(sid, "arrêtée par le technicien")
        return {"statut": "terminee"}

    # --- Lot 700 : l'ABONNÉ pilote ses propres appareils (mêmes adresses que la console, sous /cad/pilote) ------------------
    async def _pilote(request: Request) -> Dict[str, Any]:
        from routes.cad import EN_TETE_PILOTE, identifier_pilote
        compte = await identifier_pilote(db, request.headers.get(EN_TETE_PILOTE) or "")
        if not compte:
            raise HTTPException(status_code=401, detail="Accès expiré : saisissez un nouveau code WhatsApp.")
        qui = f"{compte.get('_technicien')} ({compte.get('nom')})" if compte.get("_technicien") else f"{compte.get('nom')} (abonné)"
        return {"id": f"cad:{compte['id']}", "full_name": qui, "email": "", "role": "abonne", "compte": compte}

    async def _appareil_du_compte(poste_id: str, pilote: Dict[str, Any]) -> Dict[str, Any]:
        """La fiche d'un appareil, SEULEMENT s'il appartient au compte de la personne."""
        p = await db.support_loois_postes.find_one(
            {"id": poste_id, "cle_client_code": f"CAD-{pilote['compte']['id']}"}, {"_id": 0})
        if not p:
            raise HTTPException(status_code=404, detail="Appareil introuvable")
        return p

    @router.get("/cad/pilote/appareils")
    async def mes_appareils(pilote: Dict[str, Any] = Depends(_pilote)):
        compte = pilote["compte"]
        from routes.cad import assurer_index
        asyncio.create_task(assurer_index(db))   # la page n'attend pas la création des index
        # Lot 706 : les deux lectures ne dépendent pas l'une de l'autre, elles partent ensemble
        appareils, fiches = await asyncio.gather(
            db.cad_appareils.find({"compte_id": compte["id"], "actif": True}, {"_id": 0}).to_list(500),
            db.support_loois_postes.find(
                {"cle_client_code": f"CAD-{compte['id']}"}, {"_id": 0, "id": 1, "signal_controle_distance": 1}).to_list(500))
        signaux = {f["id"]: f.get("signal_controle_distance") for f in fiches}
        limite = iso(maintenant() - timedelta(minutes=2))
        liste = [{"poste_id": f"cad-{a['id']}", "nom": a.get("nom"), "modele": a.get("modele"), "android": a.get("android"), "systeme": a.get("type") or "android",
                  "dernier_contact": signaux.get(f"cad-{a['id']}"),
                  "en_ligne": bool((signaux.get(f"cad-{a['id']}") or "") >= limite)} for a in appareils]
        liste.sort(key=lambda x: (not x["en_ligne"], (x["nom"] or "").lower()))
        return {"compte": {"nom": compte.get("nom"), "formule": compte.get("formule"), "echeance": compte.get("echeance")},
                "appareils": liste}

    @router.post("/cad/pilote/controle-distance/sessions")
    async def pilote_demander(payload: DemandeSession, pilote: Dict[str, Any] = Depends(_pilote)):
        await _appareil_du_compte(payload.poste_id, pilote)
        payload.client_id = None
        r = await demander(payload, pilote)
        if r.get("observateur"):      # lot 718 : la session en cours n'est pas modifiée
            return r
        # Pilotage par l'abonné : ni ticket client, ni vidéo
        await db.controle_distance_sessions.update_one(
            {"id": r["session_id"]}, {"$set": {"client_id": None, "client_nom": None, "sans_video": True, "par_abonne": True}})
        r["client_nom"] = None
        return r

    @router.get("/cad/pilote/controle-distance/sessions/{sid}")
    async def pilote_etat(sid: str, pilote: Dict[str, Any] = Depends(_pilote)):
        return await etat(sid, pilote)

    @router.post("/cad/pilote/controle-distance/sessions/{sid}/arreter")
    async def pilote_arreter(sid: str, pilote: Dict[str, Any] = Depends(_pilote)):
        return await arreter(sid, pilote)

    @router.post("/cad/pilote/controle-distance/sessions/{sid}/mesures")
    async def pilote_mesures(sid: str, payload: Dict[str, Any] = Body(...), pilote: Dict[str, Any] = Depends(_pilote)):
        return await enregistrer_mesures(sid, payload, pilote)

    @router.get("/cad/pilote/controle-distance/postes/{poste_id}")
    async def pilote_fiche(poste_id: str, pilote: Dict[str, Any] = Depends(_pilote)):
        p = await _appareil_du_compte(poste_id, pilote)
        return {"possible": True, "sans_surveillance": False, "poste_nom": p.get("nom"), "type_poste": p.get("type_poste") or "android",
                "agent_service": bool(p.get("agent_service")), "dernier_contact": p.get("signal_controle_distance")}

    @router.get("/cad/pilote/controle-distance/reglages")
    async def pilote_reglages(pilote: Dict[str, Any] = Depends(_pilote)):
        return {"enregistrement_video": False, "video_ips": 5}

    @router.get("/cad/pilote/controle-distance/postes/{poste_id}/dossiers")
    async def pilote_dossiers(poste_id: str, pilote: Dict[str, Any] = Depends(_pilote)):
        # Lot 701 : les dossiers mémorisés de SON appareil (avant : toujours vides)
        await _appareil_du_compte(poste_id, pilote)
        return await lire_dossiers(poste_id, pilote)

    @router.put("/cad/pilote/controle-distance/postes/{poste_id}/dossiers")
    async def pilote_enregistrer_dossiers(poste_id: str, payload: Dict[str, Any] = Body(...),
                                          pilote: Dict[str, Any] = Depends(_pilote)):
        # Lot 701 : dossier de base et dernier dossier parcouru, seulement pour un appareil du compte
        await _appareil_du_compte(poste_id, pilote)
        return await enregistrer_dossiers(poste_id, payload, pilote)

    # --- Lot 131.1 : postes Loois munis d'une clé client (les plus récents d'abord) ------------------------------------
    @router.get("/controle-distance/postes")
    async def postes(user: Dict[str, Any] = Depends(_technicien)):
        curseur = db.support_loois_postes.find(
            {"cle_client_code": {"$nin": [None, ""]}},
            {"_id": 0, "id": 1, "nom": 1, "cle_client_code": 1, "cle_client_libelle": 1, "sans_surveillance": 1,
             "signal_controle_distance": 1, "dernier_contact": 1,
             # Lot 135 : agent du service Windows, site, ordinateur, client
             "agent_service": 1, "ecole": 1, "poste": 1, "client_id": 1, "type_poste": 1,
             # Lot 711 : SAWALI Assistance sur le poste et installation demandée
             "assistance": 1, "assistance_ordre": 1,
             # Lot 676 : version de Loois du poste
             "version_poste": 1, "version_loois": 1}).sort("signal_controle_distance", -1).limit(500)
        # Lot 581 : dernière prise en main DU technicien connecté (machine à mettre en évidence dans la liste, même après la fin)
        derniere = await db.controle_distance_sessions.find(
            {"technicien_id": user.get("id"), "statut": {"$in": ["acceptee", "en_cours", "terminee"]}},
            {"_id": 0, "poste_id": 1, "poste_nom": 1, "numero": 1, "statut": 1, "client_nom": 1, "cree_le": 1, "fin_le": 1}
        ).sort("cree_le", -1).limit(1).to_list(1)
        liste = [p async for p in curseur]
        # Lot 676 : version de chaque poste comparée à la version en cours (sans attendre GitHub)
        presences = await db.presences_logiciels.find(
            {"application": {"$in": ["Loois", "LooisSyncService"]}},
            {"_id": 0, "application": 1, "machine": 1, "version": 1, "verifie_client": 1, "vu_le": 1}).to_list(5000)
        courante = derniere_version_connue()
        completer_versions([p for p in liste if p.get("type_poste") != "android" and not p.get("cad")], presences, courante)
        return {"postes": liste, "version_courante": courante, "super_admin": est_super_admin(user),
                "derniere_prise_en_main": derniere[0] if derniere else None}

    # --- Lot 131.1 : le technicien peut-il prendre la main sur ce poste ? ---------------------------------------------
    @router.get("/controle-distance/postes/{poste_id}")
    async def etat_poste(poste_id: str, user: Dict[str, Any] = Depends(_technicien)):
        """Bouton « Prendre la main » : visible si le poste a une clé client ; « sans surveillance » si sa clé est LKS-."""
        p = await db.support_loois_postes.find_one({"id": poste_id}, {"_id": 0})
        if not p:
            return {"possible": False, "sans_surveillance": False}
        ouverte = await db.controle_distance_sessions.find_one(
            {"poste_id": poste_id, "statut": {"$in": ["demandee", "acceptee", "en_cours"]}}, {"_id": 0, "id": 1})
        # Lot 135 : fil du chat du support (pour une fiche « service Windows », celui de l'utilisateur du même ordinateur),
        # client rattaché et identifiant Windows mémorisé (sans le mot de passe)
        fil_id, fiche_service = poste_id, None
        if p.get("agent_service"):
            autre = await db.support_loois_postes.find_one(
                {"ecole": p.get("ecole"), "poste": p.get("poste"), "cle_client_code": p.get("cle_client_code"),
                 "agent_service": {"$ne": True}, "id": {"$ne": poste_id}},
                {"_id": 0, "id": 1}, sort=[("dernier_contact", -1)])
            fil_id = (autre or {}).get("id")
        elif p.get("poste"):
            # Fiche « service Windows » du même ordinateur (proposée quand l'écran de connexion est affiché)
            fiche_service = await db.support_loois_postes.find_one(
                {"ecole": p.get("ecole"), "poste": p.get("poste"), "cle_client_code": p.get("cle_client_code"),
                 "agent_service": True}, {"_id": 0, "id": 1, "nom": 1})
        client = await _client_du_poste(p, None)
        identifiants = await _identifiants_du_poste(p)
        dossiers_machine = await db.controle_distance_dossiers.find_one({"id": _id_machine(p)}, {"_id": 0, "rappel": 1}) or {}   # lot 282
        return {"possible": bool(p.get("cle_client_code")), "sans_surveillance": bool(p.get("sans_surveillance")),
                "rappel": dossiers_machine.get("rappel"),   # lot 282 : note laissée à la dernière intervention (ou null)
                "poste_nom": p.get("nom"), "dernier_contact": p.get("dernier_contact"),
                "session_ouverte": bool(ouverte),
                "type_poste": p.get("type_poste") or "windows",
                "agent_service": bool(p.get("agent_service")), "fil_id": fil_id, "fiche_service": fiche_service,
                "client_id": (client or {}).get("id"),
                "client_nom": (client or {}).get("company") or (client or {}).get("full_name"),
                "identifiants": outils.identifiants_publics(identifiants)}

    # --- Lot 135 : identifiants Windows mémorisés par ordinateur (item 7) ----------------------------------------------
    @router.get("/controle-distance/postes/{poste_id}/identifiants")
    async def lire_identifiants(poste_id: str, user: Dict[str, Any] = Depends(_technicien)):
        p = await db.support_loois_postes.find_one({"id": poste_id}, {"_id": 0})
        if not p:
            raise HTTPException(status_code=404, detail="Poste Loois inconnu")
        return outils.identifiants_publics(await _identifiants_du_poste(p))

    @router.put("/controle-distance/postes/{poste_id}/identifiants")
    async def enregistrer_identifiants(poste_id: str, payload: IdentifiantsWindows,
                                       user: Dict[str, Any] = Depends(_technicien)):
        p = await db.support_loois_postes.find_one({"id": poste_id}, {"_id": 0})
        if not p:
            raise HTTPException(status_code=404, detail="Poste Loois inconnu")
        mid = _id_machine(p)
        champs: Dict[str, Any] = {"utilisateur": payload.utilisateur.strip(), "domaine": payload.domaine.strip(),
                                  "saisie_auto": payload.saisie_auto, "maj_le": iso(maintenant()),
                                  "maj_par": user.get("full_name") or user.get("email"), "poste_nom": p.get("nom")}
        if payload.mot_de_passe:
            champs["mdp_chiffre"] = outils.chiffrer(payload.mot_de_passe)
        else:
            existant = await _identifiants_du_poste(p)
            if not existant:
                raise HTTPException(status_code=400, detail="Saisissez le mot de passe Windows.")
            champs["mdp_chiffre"] = existant["mdp_chiffre"]
        await db.controle_distance_identifiants.update_one({"id": mid}, {"$set": champs, "$setOnInsert": {"id": mid}},
                                                           upsert=True)
        logger.info("[controle_distance] identifiant Windows mémorisé pour %s par %s", p.get("nom"), champs["maj_par"])
        return outils.identifiants_publics(await db.controle_distance_identifiants.find_one({"id": mid}, {"_id": 0}))

    @router.delete("/controle-distance/postes/{poste_id}/identifiants")
    async def oublier_identifiants(poste_id: str, user: Dict[str, Any] = Depends(_technicien)):
        p = await db.support_loois_postes.find_one({"id": poste_id}, {"_id": 0})
        if not p:
            raise HTTPException(status_code=404, detail="Poste Loois inconnu")
        # Lot 677 : « Oublier » retire aussi les copies saisies sous un autre nom de site
        await db.controle_distance_identifiants.delete_many({"id": {"$in": await _ids_identifiants(p)}})
        return outils.identifiants_publics(None)

    # --- Lot 135 : dossiers des transferts de fichiers mémorisés par ordinateur ----------------------------------------
    #   dossier_base   : lecteur + dossier où arrivent les fichiers envoyés au poste (vide = « Reçu du support SAWALI »
    #                    sur le Bureau) et point de départ du parcours ;
    #   dernier_chemin : dernier dossier parcouru, enregistré à la fermeture de la visionneuse (repris à l'ouverture).
    @router.get("/controle-distance/postes/{poste_id}/dossiers")
    async def lire_dossiers(poste_id: str, user: Dict[str, Any] = Depends(_technicien)):
        p = await db.support_loois_postes.find_one({"id": poste_id}, {"_id": 0})
        if not p:
            raise HTTPException(status_code=404, detail="Poste Loois inconnu")
        doc = await db.controle_distance_dossiers.find_one({"id": _id_machine(p)}, {"_id": 0}) or {}
        return {"dossier_base": doc.get("dossier_base") or "", "dernier_chemin": doc.get("dernier_chemin") or ""}

    @router.put("/controle-distance/postes/{poste_id}/dossiers")
    async def enregistrer_dossiers(poste_id: str, payload: Dict[str, Any] = Body(...),
                                   user: Dict[str, Any] = Depends(_technicien)):
        p = await db.support_loois_postes.find_one({"id": poste_id}, {"_id": 0})
        if not p:
            raise HTTPException(status_code=404, detail="Poste Loois inconnu")
        champs: Dict[str, Any] = {}
        for cle in ("dossier_base", "dernier_chemin"):   # seuls les champs envoyés changent
            if cle in (payload or {}):
                champs[cle] = str(payload.get(cle) or "").strip()[:260]
        if champs:
            mid = _id_machine(p)
            await db.controle_distance_dossiers.update_one(
                {"id": mid}, {"$set": {**champs, "maj_le": iso(maintenant())}, "$setOnInsert": {"id": mid}}, upsert=True)
        doc = await db.controle_distance_dossiers.find_one({"id": _id_machine(p)}, {"_id": 0}) or {}
        return {"dossier_base": doc.get("dossier_base") or "", "dernier_chemin": doc.get("dernier_chemin") or ""}

    # --- Lot 135 : réglages de la rubrique (vidéo, ticket automatique) ------------------------------------------------
    @router.get("/controle-distance/reglages")
    async def lire_reglages(user: Dict[str, Any] = Depends(_technicien)):
        return await _reglages()

    @router.put("/controle-distance/reglages")
    async def enregistrer_reglages(payload: Dict[str, Any] = Body(...), user: Dict[str, Any] = Depends(_technicien)):
        reglages = outils.reglages_valides(payload or {})
        await db.controle_distance_reglages.update_one(
            {"id": "reglages"}, {"$set": {**reglages, "maj_le": iso(maintenant()),
                                          "maj_par": user.get("full_name") or user.get("email")}}, upsert=True)
        return reglages

    # --- Lot 135 : mesures de la visionneuse à la fin de la session (item 8) -------------------------------------------
    @router.post("/controle-distance/sessions/{sid}/mesures")
    async def enregistrer_mesures(sid: str, payload: Dict[str, Any] = Body(...),
                                  user: Dict[str, Any] = Depends(_technicien)):
        s = await db.controle_distance_sessions.find_one({"id": sid}, {"_id": 0})
        if not s or s.get("technicien_id") != user.get("id"):
            raise HTTPException(status_code=404, detail="Session introuvable")
        mesures = outils.nettoyer_mesures(payload or {})
        await db.controle_distance_sessions.update_one({"id": sid}, {"$set": {"mesures": mesures}})
        s["mesures"] = mesures
        await _evenement(s.get("client_id"), "controle_distance", "mesures", outils.resume_mesures(s), sid, s)
        return {"mesures": mesures, "resume": outils.resume_mesures(s)}

    # --- Lot 135 : vidéo de la session (item 4), envoyée par parties par la visionneuse --------------------------------
    @router.post("/controle-distance/sessions/{sid}/video/{index}")
    async def recevoir_video(sid: str, index: int, request: Request, user: Dict[str, Any] = Depends(_technicien)):
        s = await db.controle_distance_sessions.find_one({"id": sid}, {"_id": 0})
        if not s or s.get("technicien_id") != user.get("id"):
            raise HTTPException(status_code=404, detail="Session introuvable")
        if not 0 <= index <= 99_999:
            raise HTTPException(status_code=400, detail="Numéro de partie invalide")
        donnees = await request.body()
        if not donnees or len(donnees) > outils.TAILLE_MAX_PARTIE_VIDEO:
            raise HTTPException(status_code=413, detail="Partie de vidéo vide ou trop lourde")
        try:
            await stockage.ecrire(outils.chemin_partie_video(sid, index), donnees, "video/webm")
        except Exception as exc:  # noqa: BLE001 — stockage indisponible : la prise en main continue sans vidéo
            logger.warning("[controle_distance] vidéo %s partie %s non enregistrée : %s", sid, index, exc)
            raise HTTPException(status_code=503, detail="Stockage des vidéos indisponible")
        await db.controle_distance_sessions.update_one(
            {"id": sid}, {"$addToSet": {"video_parties": index}, "$inc": {"video_octets": len(donnees)},
                          "$set": {"video": True}})
        return {"ok": True}

    @router.post("/controle-distance/videos/purger")
    async def purger(user: Dict[str, Any] = Depends(_technicien)):
        """Lot 135.1 — purge immédiate (bouton de la rubrique) ; sinon chaque nuit par le planificateur."""
        return await purger_videos(db, stockage)

    @router.get("/controle-distance/sessions/{sid}/video/lien")
    async def lien_video(sid: str, user: Dict[str, Any] = Depends(_technicien)):
        s = await db.controle_distance_sessions.find_one({"id": sid}, {"_id": 0, "video_parties": 1})
        if not s or not s.get("video_parties"):
            raise HTTPException(status_code=404, detail="Aucune vidéo pour cette session")
        p = outils.lien_video(sid)
        return {"url": f"/api/controle-distance/videos/{sid}?exp={p['exp']}&sig={p['sig']}"}

    @router.get("/controle-distance/videos/{sid}")
    async def lire_video(sid: str, exp: int = 0, sig: str = ""):
        """Lecture de la vidéo (lien signé de 15 minutes) : parties lues l'une après l'autre, bout à bout."""
        if not outils.lien_video_valide(sid, exp, sig):
            raise HTTPException(status_code=403, detail="Lien expiré ou invalide")
        s = await db.controle_distance_sessions.find_one({"id": sid}, {"_id": 0, "video_parties": 1})
        parties = sorted(int(i) for i in (s or {}).get("video_parties") or [])
        if not parties:
            raise HTTPException(status_code=404, detail="Aucune vidéo")

        async def flux():
            for i in parties:
                try:
                    yield await stockage.lire(outils.chemin_partie_video(sid, i))
                except Exception:  # noqa: BLE001 — partie manquante : on passe à la suivante
                    continue
        return StreamingResponse(flux(), media_type="video/webm")

    # --- Lot 135 : historique des prises en main d'un client (fiche client, item 9) ------------------------------------
    @router.get("/controle-distance/clients/{client_id}/sessions")
    async def sessions_du_client(client_id: str, user: Dict[str, Any] = Depends(_technicien)):
        curseur = db.controle_distance_sessions.find(
            {"client_id": client_id}, {"_id": 0, "jeton_poste_hash": 0, "jeton_tech_hash": 0}).sort("cree_le", -1).limit(200)
        return {"sessions": [x async for x in curseur]}

    # --- Journal des sessions --------------------------------------------------------------------------------------
    @router.get("/controle-distance/journal")
    async def journal(limite: int = 100, poste_id: Optional[str] = None, user: Dict[str, Any] = Depends(_technicien)):
        filtre = {"poste_id": poste_id} if poste_id else {}   # lot 135 : historique d'un poste (onglet de la visionneuse)
        curseur = db.controle_distance_sessions.find(
            filtre, {"_id": 0, "jeton_poste_hash": 0, "jeton_tech_hash": 0}).sort("cree_le", -1).limit(max(1, min(limite, 500)))
        return {"sessions": [s async for s in curseur]}

    # --- 5 à 7. Relais WebSocket -------------------------------------------------------------------------------------
    # Lot 719 — mur d'écrans de la télé (routes dans routes/assistance_mur.py, mêmes contrôles que la console)
    from routes.assistance_mur import setup_assistance_mur
    setup_assistance_mur(db=db, router=router, demander=demander, etat=etat, arreter=arreter, technicien=_technicien,
                         pilote=_pilote, appareil_du_compte=_appareil_du_compte, est_super_admin=est_super_admin,
                         modele_demande=DemandeSession)

    async def _authentifier(msg: Any) -> Optional[Dict[str, Any]]:
        """Premier message obligatoire : {"type":"auth","role","session_id","jeton"} ; jeton à usage unique."""
        if not isinstance(msg, dict) or msg.get("type") != "auth":
            return None
        role, sid, jeton = msg.get("role"), str(msg.get("session_id") or ""), str(msg.get("jeton") or "")
        if role not in ("poste", "technicien") or not sid or not jeton:
            return None
        champ = "jeton_poste" if role == "poste" else "jeton_tech"
        # Consommation atomique du jeton : il ne peut servir qu'une fois, avant la limite de connexion
        s = await db.controle_distance_sessions.find_one_and_update(
            {"id": sid, "statut": {"$in": ["acceptee", "en_cours"]}, f"{champ}_hash": empreinte(jeton),
             f"{champ}_utilise": False, "connexion_avant": {"$gte": iso(maintenant())}},
            {"$set": {f"{champ}_utilise": True}}, projection={"_id": 0})
        if not s:
            return None
        return {"role": role, "session": s}

    async def _regarder(websocket: WebSocket, billet: tuple) -> None:
        """Lot 718 — un spectateur reçoit l'écran ; il ne peut rien commander. La personne devant l'appareil est prévenue."""
        sid, nom, _ = billet
        s = Spectateur(websocket, nom)
        relais.spectateurs.setdefault(sid, {})[websocket] = s
        try:
            for m in ({"type": "pret", "mode": "voir", "role": "technicien"}, {"type": "debut", "mode": "voir"}, _ecrans.get(sid)):
                if m:
                    s.deposer(m)
            await relais.envoyer_json(sid, "poste", {"type": "message", "texte": f"👁 {nom} regarde aussi cet écran."})
            await relais.envoyer_json(sid, "poste", {"type": "image_complete"})
            await _noter_action(sid, {"type": "spectateur", "detail": f"{nom} regarde aussi"})
            while True:
                trame = await websocket.receive()
                if trame.get("type") == "websocket.disconnect":
                    break
                try:
                    message = json.loads(trame.get("text") or "{}")
                except ValueError:
                    continue
                if message.get("type") == "arreter":
                    break
                if message.get("type") == "ping":
                    s.deposer({"type": "pong", "t": message.get("t")})
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            (relais.spectateurs.get(sid) or {}).pop(websocket, None)
            s.tache.cancel()

    @router.websocket("/ws/controle-distance")
    async def ws_controle(websocket: WebSocket):
        await websocket.accept()
        try:
            premier = await asyncio.wait_for(websocket.receive_json(), timeout=10.0)
        except Exception:  # noqa: BLE001
            premier = {}
        premier = premier if isinstance(premier, dict) else {}
        billet = _billets.pop(str(premier.get("jeton") or ""), None) if premier.get("role") == "observateur" else None
        if billet and billet[2] >= time.monotonic():
            await _regarder(websocket, billet)
            return
        auth = await _authentifier(premier)
        if not auth:
            await websocket.send_json({"type": "erreur", "detail": "Jeton invalide, expiré ou déjà utilisé"})
            await websocket.close(code=4401)
            return
        role, session = auth["role"], auth["session"]
        sid, mode = session["id"], session.get("mode", "voir")
        relais.brancher(sid, role, websocket)
        if role == "technicien":
            _jalons[sid] = outils.Jalons()   # lot 714 : le compte repart avec la console
        await websocket.send_json({"type": "pret", "mode": mode, "role": role})
        # Les deux bouts sont là : la session commence (début du chronomètre et du journal)
        if relais.autre(sid, role) is not None:
            await db.controle_distance_sessions.update_one(
                {"id": sid}, {"$set": {"statut": "en_cours", "debut_le": iso(maintenant())}})
            debut = {"type": "debut", "mode": mode, "ice": serveurs_ice()}
            await relais.envoyer_json(sid, "poste", debut)
            await relais.envoyer_json(sid, "technicien", debut)
            # Lot 135 : ticket du client ouvert au début de la prise en main (jamais bloquant)
            try:
                await _ouvrir_ticket(await db.controle_distance_sessions.find_one({"id": sid}, {"_id": 0}) or session)
            except Exception:  # noqa: BLE001
                logger.exception("[controle_distance] ticket de la session %s non créé", sid)
        debut_session = maintenant()
        duree = _durees.setdefault(sid, {"debut": debut_session, "limite": debut_session + timedelta(seconds=DUREE_MAX_S), "fichier": None})
        motif = "connexion fermée"
        try:
            while True:
                # Lot 281 : fin à la limite (4 h, prolongeable) SAUF si un fichier est en cours de transfert (plafond 12 h)
                if outils.session_expiree(duree["debut"], maintenant(), duree["limite"], duree["fichier"]):
                    motif = "durée maximale atteinte"
                    break
                trame = await websocket.receive()
                if trame.get("type") == "websocket.disconnect":
                    motif = outils.motif_deconnexion(role, trame.get("code"))   # lot 281 : code de fermeture dans le journal
                    break
                donnees_bin, texte = trame.get("bytes"), trame.get("text")
                if donnees_bin is not None:
                    # Images et fichiers du poste vers le technicien ; fichiers du technicien vers le poste (lot 135),
                    # seulement en mode « contrôler » ; taille bornée
                    if trame_binaire_autorisee(role, mode, donnees_bin):
                        if donnees_bin[0] in (TRAME_FICHIER_VERS_POSTE, TRAME_FICHIER_VERS_TECHNICIEN):
                            duree["fichier"] = maintenant()   # lot 281 : un transfert est en cours, la session n'est pas coupée
                        if role == "poste" and donnees_bin[0] == 1 and relais.diffuser(sid, donnees_bin) \
                                and time.monotonic() - _image_demandee.get(sid, 0.0) > 10:
                            _image_demandee[sid] = time.monotonic()      # un spectateur a perdu des tuiles : image entière
                            await relais.envoyer_json(sid, "poste", {"type": "image_complete"})
                        if await relais.envoyer_binaire(sid, "technicien" if role == "poste" else "poste", donnees_bin) \
                                and donnees_bin[0] == TRAME_FICHIER_VERS_POSTE and sid in _jalons:
                            # Lot 714 : un jalon suit le morceau ; sa réponse dira à la console qu'il est arrivé
                            _jalons[sid].morceau(len(donnees_bin))
                            await relais.envoyer_json(sid, "poste", {"type": "ping"})
                    continue
                if texte is None:
                    continue
                try:
                    message = json.loads(texte)
                except ValueError:
                    continue
                if not isinstance(message, dict):
                    continue
                if message.get("type") == "arreter":
                    motif = f"arrêtée par le {role}"
                    break
                if role == "technicien":
                    # Lot 281 : « Prolonger la session » (+2 h, plafond 12 h) — traité par le serveur, jamais relayé au poste
                    if message.get("type") == COMMANDE_PROLONGER:
                        duree["limite"] = outils.prolonger_limite(duree["debut"], maintenant(), duree["limite"])
                        reste_min = max(0, int((duree["limite"] - maintenant()).total_seconds() // 60))
                        await websocket.send_json({"type": "info", "detail": f"Session prolongée : encore {reste_min // 60} h {reste_min % 60:02d} avant la fin automatique",
                                                   "reste_s": reste_min * 60})
                        continue
                    # Lot 135 : identifiant Windows mémorisé — envoyé au poste PAR LE SERVEUR (jamais par le navigateur)
                    if message.get("type") in COMMANDES_SERVEUR:
                        if mode != "controler":
                            await websocket.send_json({"type": "refuse", "detail": "Mode « voir seulement » : "
                                                                                  "commande non transmise"})
                            continue
                        erreur = await _injecter_identifiants(sid, session, "demandée par le technicien")
                        await websocket.send_json({"type": "refuse", "detail": erreur} if erreur
                                                  else {"type": "info", "detail": "Identifiant Windows saisi sur le poste"})
                        continue
                    if commande_autorisee(mode, message):
                        if message.get("type") == "maintenance":
                            message = commande_maintenance_propre(message) or message   # lot 140 : reconstruite par le serveur
                        if message.get("type") == "ping" and sid in _jalons:
                            _jalons[sid].ping_console()
                        await relais.envoyer_json(sid, "poste", message)
                        action = action_journal(message)   # lot 135 : actions sensibles gardées dans le journal
                        if action:
                            await _noter_action(sid, action)
                    else:
                        await websocket.send_json({"type": "refuse", "detail": "Mode « voir seulement » : "
                                                                              "commande non transmise"})
                elif message.get("type") == "fichier_direct":
                    # Lot 707 : transfert direct déclaré par l'appareil (journal, session non coupée), jamais relayé
                    if mode == "controler":
                        duree["fichier"] = maintenant()
                        action = action_fichier_direct(message)
                        if action:
                            await _noter_action(sid, action)
                elif message.get("type") == "pong" and sid in _jalons and (arrive := _jalons[sid].pong()) is not None:
                    # Lot 714 : réponse à un jalon de fichier → la console peut envoyer la suite
                    await relais.envoyer_json(sid, "technicien", {"type": "fichier_avance", "total": arrive})
                elif message_poste_autorise(message, mode):
                    await relais.envoyer_json(sid, "technicien", message)
                    if message.get("type") in ("ecrans", "bureau"):      # lot 718 : le strict nécessaire aux spectateurs
                        if message.get("type") == "ecrans":
                            _ecrans[sid] = message
                        relais.diffuser(sid, message)
                    # Lot 140 : maintenance du disque terminée → gardée dans la session, puis inscrite dans l'intervention
                    tache = tache_depuis_etat(message, iso(maintenant())) if message.get("type") == "maintenance_etat" else None
                    if tache:
                        await db.controle_distance_sessions.update_one({"id": sid}, {"$push": {"taches": {"$each": [tache], "$slice": -50}}})
                        await _noter_action(sid, {"type": "maintenance_fin",
                                                  "detail": f"{tache['libelle']} ({tache['volume']}) : {'réussie' if tache['ok'] else 'échec'}"})
                    # Lot 135 : écran de connexion ou verrouillé signalé par le poste → saisie automatique de l'identifiant
                    # Windows mémorisé (une fois par session, mode « contrôler », option « saisie automatique »)
                    # (agent du service Windows seulement : l'icône de l'utilisateur ne peut pas écrire sur cet écran)
                    if (message.get("type") == "bureau" and message.get("securise") and mode == "controler"
                            and session.get("agent_service") and sid not in _identifiants_saisis):
                        poste = await db.support_loois_postes.find_one({"id": session.get("poste_id")}, {"_id": 0}) or {}
                        doc = await _identifiants_du_poste(poste)
                        if doc and doc.get("saisie_auto", True) and doc.get("mdp_chiffre"):
                            _identifiants_saisis.add(sid)
                            if not await _injecter_identifiants(sid, session, "saisie automatique"):
                                await relais.envoyer_json(sid, "technicien", {
                                    "type": "info", "detail": "Identifiant Windows mémorisé saisi automatiquement"})
        except WebSocketDisconnect as exc:
            motif = outils.motif_deconnexion(role, getattr(exc, "code", None))
        except Exception as exc:  # noqa: BLE001
            logger.warning("[controle_distance] relais %s interrompu : %s", sid, exc)
            motif = f"liaison interrompue du {role} ({type(exc).__name__})"   # lot 281 : cause notée au journal
        finally:
            relais.debrancher(sid, role)
            await _terminer(sid, motif)

    return router
