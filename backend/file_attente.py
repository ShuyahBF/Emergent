# file_attente.py — Lot 662 : ÉCRAN DE FILE D'ATTENTE pour une télé de salle d'attente (demande du propriétaire, 29/12/2026 :
# « l'affichage d'une file d'attente basculerait par moments sur les chaînes d'actualités avant de revenir à la liste »).
#
# En résumé (pour un développeur WinDev) :
#   1. Les tickets viennent de la collection `tickets_attente` (numéros donnés par Liluvine, lot 632, ou créés au guichet).
#   2. Un ticket passe par trois états : EN ATTENTE → APPELÉ (à un guichet) → TERMINÉ (champ `rappele`, déjà existant).
#   3. Une télé ouvre la page /api/file-attente/tv : elle affiche un CODE à 6 chiffres ; l'administrateur saisit ce code dans les
#      Paramètres pour relier la télé, puis règle son nom, le client suivi, la source des actualités et les durées.
#   4. La télé relit son état toutes les 3 secondes : liste des numéros, tickets appelés, réglages.
# Ce module ne contient que des règles PURES (sans base ni réseau) : il se teste sans rien lancer.
# VIE PRIVÉE : la télé ne reçoit que des NUMÉROS de ticket, jamais un nom ni un numéro de téléphone.
from __future__ import annotations

import hashlib
import re
import secrets
from typing import Any, Dict, List, Optional

# Sources d'actualités possibles (liste finie : liste déroulante à l'écran)
SOURCES = {
    "aucune": "Aucune : la liste reste affichée",
    "video": "Flux vidéo (adresse .m3u8 ou .mp4)",
    "page": "Page web à afficher (lecteur intégré d'une chaîne)",
}
DUREE_MIN, DUREE_MAX = 15, 3600          # secondes : bornes des deux durées d'alternance
DUREE_LISTE, DUREE_ACTUALITES = 60, 180  # valeurs proposées
APPELS_AFFICHES = 4                      # derniers tickets appelés montrés en grand
ATTENTE_AFFICHEE = 60                    # numéros en attente montrés au plus
ECRANS_MAX = 50                          # télés reliées au plus
CODE_VALIDITE_S = 3600                   # une télé jamais reliée est oubliée après une heure
GUICHET_MAX = 20                         # longueur du nom d'un guichet (« 3 », « Caisse 2 », « Dr KONÉ »)


def nouveau_code() -> str:
    """Code à 6 chiffres montré par la télé (tiré au hasard, jamais deviné à partir du précédent)."""
    return f"{secrets.randbelow(1_000_000):06d}"


def empreinte(secret: str) -> str:
    """Seule l'empreinte du secret de la télé est gardée en base."""
    return hashlib.sha256(str(secret or "").encode("utf-8")).hexdigest()


def code_propre(saisie: Any) -> str:
    """Le code saisi par l'administrateur : chiffres seulement (« 123 456 » et « 123-456 » sont acceptés)."""
    return re.sub(r"\D", "", str(saisie or ""))[:6]


def adresse_valable(adresse: str) -> bool:
    """Une source d'actualités est une adresse HTTPS publique, sans espace ni caractère de mise en page, 500 caractères au plus."""
    a = str(adresse or "")
    return bool(re.fullmatch(r"https://[A-Za-z0-9.-]+\.[A-Za-z]{2,}(:\d{2,5})?(/[^\s<>\"'`]*)?", a)) and len(a) <= 500


def borner(valeur: Any, defaut: int) -> int:
    """Durée en secondes ramenée entre les bornes ; une valeur illisible prend la valeur proposée."""
    try:
        n = int(valeur)
    except (TypeError, ValueError):
        return defaut
    return max(DUREE_MIN, min(DUREE_MAX, n))


def nettoyer_reglages(brut: Dict[str, Any]) -> Dict[str, Any]:
    """Réglages d'un écran, nettoyés et bornés. Lève ValueError avec un message clair quand une saisie est refusée."""
    b = brut or {}
    nom = re.sub(r"\s+", " ", str(b.get("nom") or "")).strip()[:60]
    if not nom:
        raise ValueError("Donnez un nom à l'écran (ex. « Salle d'attente »).")
    source = str(b.get("source") or "aucune")
    if source not in SOURCES:
        raise ValueError("Source d'actualités inconnue.")
    adresse = str(b.get("adresse") or "").strip()
    if source != "aucune" and not adresse_valable(adresse):
        raise ValueError("L'adresse des actualités doit commencer par https:// et ne contenir aucun espace.")
    return {
        "nom": nom,
        "client_id": str(b.get("client_id") or "")[:80],              # "" = les tickets de SAWALI lui-même
        "source": source,
        "adresse": adresse if source != "aucune" else "",
        "son": bool(b.get("son")),                                    # son des actualités (coupé au départ)
        "duree_liste": borner(b.get("duree_liste"), DUREE_LISTE),
        "duree_actualites": borner(b.get("duree_actualites"), DUREE_ACTUALITES),
        "message": re.sub(r"\s+", " ", str(b.get("message") or "")).strip()[:200],   # texte du bas de l'écran
        "actif": b.get("actif") is not False,
    }


def guichet_propre(saisie: Any) -> str:
    """Nom du guichet où le ticket est appelé : texte court, sans retour à la ligne."""
    return re.sub(r"\s+", " ", str(saisie or "")).strip()[:GUICHET_MAX]


def numero_court(numero: str) -> str:
    """Ce qui s'affiche en GRAND : le nombre qui suit l'année (« #LLV-SAWALI-202603 » → « 03 »), comme Liluvine le dit au téléphone.
    Un numéro d'une autre forme est montré tel quel."""
    m = re.fullmatch(r"#?LLV-[A-Z0-9]{1,12}-\d{4}(\d{2,})", str(numero or ""))
    return m.group(1) if m else str(numero or "")


def etat_ticket(t: Dict[str, Any]) -> str:
    """« termine » (rappelé / servi), « appele » (attendu à un guichet) ou « attente »."""
    if t.get("rappele"):
        return "termine"
    return "appele" if t.get("appele_le") else "attente"


def vue_tele(tickets: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Ce que la télé reçoit à partir des tickets DU JOUR d'un client : numéros seulement.
    - `appels` : les derniers appelés, le plus récent d'abord (numéro, numéro court, guichet, heure de l'appel) ;
    - `attente` : les numéros qui attendent, dans l'ordre d'arrivée ;
    - `nb_attente` : leur nombre total (la liste affichée est plafonnée)."""
    appels = sorted((t for t in tickets if etat_ticket(t) == "appele"), key=lambda t: str(t.get("appele_le") or ""), reverse=True)
    attente = sorted((t for t in tickets if etat_ticket(t) == "attente"), key=lambda t: str(t.get("donne_le") or ""))
    return {
        "appels": [{"numero": t.get("numero") or "", "court": numero_court(t.get("numero") or ""), "guichet": t.get("guichet") or "",
                    "appele_le": t.get("appele_le") or ""} for t in appels[:APPELS_AFFICHES]],
        "attente": [{"numero": t.get("numero") or "", "court": numero_court(t.get("numero") or "")} for t in attente[:ATTENTE_AFFICHEE]],
        "nb_attente": len(attente),
    }


def reglages_tele(ecran: Dict[str, Any]) -> Dict[str, Any]:
    """Les réglages utiles à la page de la télé (jamais le client, le secret ni le code)."""
    return {k: ecran.get(k) for k in ("nom", "source", "adresse", "son", "duree_liste", "duree_actualites", "message")}


def fiche_admin(ecran: Dict[str, Any], maintenant_s: float) -> Dict[str, Any]:
    """Ligne du tableau des Paramètres : réglages, et « en ligne » si la télé a interrogé le serveur depuis moins de 30 secondes."""
    vu = float(ecran.get("vu_s") or 0)
    return {"id": ecran.get("id"), **{k: ecran.get(k) for k in ("nom", "client_id", "source", "adresse", "son", "duree_liste", "duree_actualites", "message", "actif", "relie_le")},
            "en_ligne": bool(vu and maintenant_s - vu < 30), "vu_le_s": int(vu) if vu else None}


def limite_atteinte(journal: List[float], maintenant_s: float, maximum: int, fenetre_s: int) -> bool:
    """Limite d'essais (codes faux, télés créées) : vrai si `maximum` essais ont déjà eu lieu dans la fenêtre. La liste est purgée sur place."""
    journal[:] = [h for h in journal if maintenant_s - h < fenetre_s]
    return len(journal) >= maximum


def ticket_public(t: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Sécurité : jamais de téléphone ni de nom dans ce que la télé reçoit (utilisé par les tests)."""
    return {k: v for k, v in t.items() if k in ("numero", "court", "guichet", "appele_le")} if t else None
