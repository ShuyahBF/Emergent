# ressaisie_recus.py — Lot 580 : RESSAISIE DES REÇUS ET FACTURES PERDUS (logique PURE : ni base, ni réseau, testée seule).
#
# Besoin (propriétaire, 17/12/2026) : une panne de disque dur le 18 mars 2026 a fait perdre une grande partie des factures de Biolog.
# Loois liste les « jours sans facture » ; ce module permet de RESSAISIR à la main, à partir des souches papier, l'en-tête de chaque
# pièce de ces jours (les colonnes du tableau « Historique des reçus de caisse » de Loois).
#
# Pour un développeur WinDev : ce fichier ne contient que des « procédures » qui calculent ou contrôlent :
#   1. lire_jours            : texte collé (dates ou périodes) → liste de jours à ressaisir ;
#   2. controler_piece       : une pièce saisie → pièce propre + liste des erreurs (rien n'est enregistré s'il y a une erreur) ;
#   3. fabriquer_jeton / lire_jeton : lien d'accès SIGNÉ (HMAC-SHA256) et expirable ;
#   4. numero_autorise, empreinte_code, etat_jour : contrôle d'accès par numéro WhatsApp et suivi des jours.
#
# Même principe d'accès que la « Remise des données » d'e-Kol : lien signé + code reçu par WhatsApp + liste de numéros autorisés.
# Différence voulue : ici on ÉCRIT des montants, donc la liste des numéros autorisés est OBLIGATOIRE (jamais « tout numéro »).
from __future__ import annotations

import base64
import hashlib
import hmac
import re
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

DUREE_MAX_JOURS = 30          # un lien de ressaisie expire au plus tard 30 jours après sa création (prolongeable par un nouveau lien)
JOURS_MAX = 400               # jours à ressaisir dans une campagne
NUMEROS_MAX = 20              # numéros WhatsApp autorisés par campagne
PIECES_MAX_PAR_JOUR = 600     # garde-fou : pièces d'un même jour
DUREE_CODE_MIN = 5            # validité d'un code WhatsApp
DELAI_RENVOI_S = 60           # secondes entre deux demandes de code pour un même numéro
ESSAIS_MAX = 5                # essais par code
DUREE_SESSION_MIN = 240       # une session de saisie dure 4 heures (une journée de souches se saisit d'une traite)

# Colonnes d'une pièce, dans l'ordre du tableau de Loois (titres affichés et clés enregistrées)
COLONNES = [
    ("reference", "Référence"), ("patient", "Patient"), ("dossier", "N° Dossier"), ("date_heure", "Date/Heure"), ("regle", "Réglé"),
    ("montant", "Montant"), ("part_assure", "Part Assuré"), ("part_assureur", "Part Assureur"), ("ppc", "% PEC"),
    ("preneur", "Pour (client preneur en charge)"), ("caissier", "Caissier"),
]

_RE_RECU = re.compile(r"^R-\d{5,12}$")
_RE_FACTURE = re.compile(r"^\d{1,6}/\d{4}$")


# ---------------------------------------------------------------------------------------------------------------------------
# 1. Jours à ressaisir
# ---------------------------------------------------------------------------------------------------------------------------
def _une_date(texte: str) -> Optional[date]:
    """« 18/03/2026 », « 18-03-2026 », « 18.03.2026 » ou « 2026-03-18 » → date ; None si illisible."""
    t = (texte or "").strip()
    m = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", t)
    if m:
        a, mo, j = int(m.group(1)), int(m.group(2)), int(m.group(3))
    else:
        m = re.fullmatch(r"(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4})", t)
        if not m:
            return None
        j, mo, a = int(m.group(1)), int(m.group(2)), int(m.group(3))
    try:
        return date(a, mo, j)
    except ValueError:
        return None


def lire_jours(texte: str) -> Tuple[List[str], List[str]]:
    """Texte collé (une date ou une période par ligne ; « 18/03/2026 », « 18/03/2026 au 25/03/2026 », « 2026-03-18 → 2026-03-25 »)
    → (jours AAAA-MM-JJ triés sans doublon, lignes refusées). Une colonne « Date » copiée depuis l'export Excel de Loois convient."""
    jours, refus = set(), []
    for ligne in re.split(r"[\n;,]+", texte or ""):
        l = ligne.strip()
        if not l:
            continue
        l = re.sub(r"\s+\d{1,2}:\d{2}(:\d{2})?$", "", l)                     # « 18/03/2026 00:00:00 » (cellule Excel) → la date seule
        parties = re.split(r"\s+(?:au|à|a|-|–|—|→|>)\s+|\s*(?:→|–|—)\s*", l, maxsplit=1, flags=re.I)
        debut = _une_date(parties[0])
        fin = _une_date(parties[1]) if len(parties) == 2 else debut
        if debut is None or fin is None or fin < debut or (fin - debut).days > JOURS_MAX:
            refus.append(ligne.strip()[:40])
            continue
        d = debut
        while d <= fin:
            jours.add(d.isoformat())
            d += timedelta(days=1)
    return sorted(jours), refus


def jour_fr(iso: str) -> str:
    """« 2026-03-18 » → « mercredi 18/03/2026 »."""
    noms = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
    try:
        d = date.fromisoformat(iso)
    except (TypeError, ValueError):
        return str(iso or "")
    return f"{noms[d.weekday()]} {d.strftime('%d/%m/%Y')}"


# ---------------------------------------------------------------------------------------------------------------------------
# 2. Contrôle d'une pièce saisie
# ---------------------------------------------------------------------------------------------------------------------------
def nature(reference: str) -> Optional[str]:
    """« recu » pour « R-202612345 », « facture » pour une facture d'hospitalisation « 0426/2026 » (numéro / année), sinon None."""
    r = (reference or "").strip().upper()
    if _RE_RECU.fullmatch(r):
        return "recu"
    if _RE_FACTURE.fullmatch(r):
        return "facture"
    return None


def _nombre(v: Any) -> Optional[float]:
    """« 12 500 », « 12500,50 », 12500 → nombre ; "" ou None → None ; texte illisible → NaN (signalé comme erreur)."""
    if v is None or v == "":
        return None
    if isinstance(v, bool):
        return float("nan")
    if isinstance(v, (int, float)):
        return float(v)
    t = re.sub(r"[\s\u00a0\u202f]", "", str(v)).replace(",", ".")
    try:
        return float(t)
    except ValueError:
        return float("nan")


def _texte(v: Any, maxi: int) -> str:
    return re.sub(r"\s+", " ", str(v or "")).strip()[:maxi]


def controler_piece(saisie: Dict[str, Any], jour: str) -> Tuple[Dict[str, Any], List[str]]:
    """Pièce saisie → (pièce propre, erreurs en français). `jour` = jour ressaisi (AAAA-MM-JJ) : la date de la pièce doit y tomber.

    Règles (les mêmes que l'historique de Loois) :
      - référence « R-… » (reçu de caisse) ou « numéro/année » (facture d'hospitalisation) ;
      - patient en MAJUSCULES, obligatoire ;
      - Montant = Part Assuré (net payé par le patient) + Part Assureur (pris en charge). Si les deux parts sont vides, tout le
        montant est à la charge du patient ; si une seule est saisie, l'autre est calculée ; le % PEC est calculé s'il est vide.
    """
    erreurs: List[str] = []
    s = saisie or {}
    reference = _texte(s.get("reference"), 24).upper().replace(" ", "")
    nat = nature(reference)
    if nat is None:
        erreurs.append("Référence : « R- » suivi de chiffres pour un reçu (R-202612345), ou « numéro/année » pour une facture (0426/2026).")
    patient = _texte(s.get("patient"), 80).upper()
    if len(patient) < 2:
        erreurs.append("Patient : nom obligatoire.")
    # Heure de la pièce (facultative sur la souche) : « HH:MM » ; la date est TOUJOURS celle du jour ressaisi
    heure = _texte(s.get("heure"), 8) or "00:00"
    m = re.fullmatch(r"(\d{1,2})[:hH](\d{2})(?::(\d{2}))?", heure)
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        erreurs.append("Heure : format HH:MM (ex. 14:35).")
        heure_propre = "00:00"
    else:
        heure_propre = f"{int(m.group(1)):02d}:{m.group(2)}"
    try:
        date.fromisoformat(jour)
    except (TypeError, ValueError):
        erreurs.append("Jour invalide.")
    montant, part_assure, part_assureur, ppc = _nombre(s.get("montant")), _nombre(s.get("part_assure")), _nombre(s.get("part_assureur")), _nombre(s.get("ppc"))
    for libelle, v in (("Montant", montant), ("Part Assuré", part_assure), ("Part Assureur", part_assureur), ("% PEC", ppc)):
        if v is not None and (v != v or v < 0 or v > 1_000_000_000):            # v != v : NaN (texte illisible)
            erreurs.append(f"{libelle} : nombre positif attendu.")
    if montant is None or montant != montant or montant <= 0:
        if not any(e.startswith("Montant") for e in erreurs):
            erreurs.append("Montant : obligatoire et supérieur à zéro.")
    if not erreurs:
        # Parts manquantes déduites du montant (jamais devinées autrement)
        if part_assure is None and part_assureur is None:
            if ppc:
                part_assureur = round(montant * ppc / 100)
                part_assure = montant - part_assureur
            else:
                part_assure, part_assureur = montant, 0.0
        elif part_assure is None:
            part_assure = montant - part_assureur
        elif part_assureur is None:
            part_assureur = montant - part_assure
        if abs(montant - (part_assure + part_assureur)) > 0.5 or part_assure < 0 or part_assureur < 0:
            erreurs.append(f"Montant ({montant:,.0f}) ≠ Part Assuré ({part_assure:,.0f}) + Part Assureur ({part_assureur:,.0f}).".replace(",", " "))
        if ppc is None:
            ppc = round(part_assureur * 100 / montant, 2) if montant else 0.0
        elif ppc > 100:
            erreurs.append("% PEC : entre 0 et 100.")
    piece = {
        "reference": reference, "nature": nat or "", "patient": patient, "dossier": _texte(s.get("dossier"), 20),
        "jour": jour, "date_heure": f"{jour}T{heure_propre}", "regle": bool(s.get("regle", True)),
        "montant": montant or 0.0, "part_assure": part_assure or 0.0, "part_assureur": part_assureur or 0.0, "ppc": ppc or 0.0,
        "preneur": _texte(s.get("preneur"), 80), "caissier": _texte(s.get("caissier"), 40).upper(),
    }
    return piece, erreurs


def totaux(pieces: List[Dict[str, Any]]) -> Dict[str, float]:
    """Totaux sous les colonnes de montants (règle 25) : Montant, Part Assuré, Part Assureur, et le nombre de pièces."""
    return {"nombre": len(pieces), "montant": sum(p.get("montant") or 0 for p in pieces),
            "part_assure": sum(p.get("part_assure") or 0 for p in pieces), "part_assureur": sum(p.get("part_assureur") or 0 for p in pieces)}


def etat_jour(nombre_pieces: int, termine: bool) -> str:
    """« termine » si le jour a été déclaré terminé, « en_cours » dès la première pièce, sinon « a_saisir »."""
    if termine:
        return "termine"
    return "en_cours" if nombre_pieces > 0 else "a_saisir"


LIBELLES_ETAT = {"a_saisir": "À saisir", "en_cours": "En cours", "termine": "Terminé"}


def listes(texte: Any, maxi: int = 300) -> List[str]:
    """Texte « une valeur par ligne » (preneurs en charge, caissiers) → liste propre, sans doublon, ordre gardé."""
    vues: Dict[str, str] = {}
    for ligne in re.split(r"[\n;]+", str(texte or "")):
        v = _texte(ligne, 80)
        if v and v.lower() not in vues:
            vues[v.lower()] = v
    return list(vues.values())[:maxi]


# ---------------------------------------------------------------------------------------------------------------------------
# 3. Lien signé et expirable : « <id de la campagne>.<échéance en secondes>.<signature> »
# ---------------------------------------------------------------------------------------------------------------------------
def _signature(secret: str, campagne_id: str, echeance: int) -> str:
    mac = hmac.new(secret.encode("utf-8"), f"ressaisie:{campagne_id}:{echeance}".encode("utf-8"), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(mac).decode("ascii").rstrip("=")[:32]


def fabriquer_jeton(secret: str, campagne_id: str, echeance: datetime) -> str:
    """Jeton du lien : impossible à fabriquer ou à prolonger sans la clé du serveur."""
    e = int(echeance.timestamp())
    return f"{campagne_id}.{e}.{_signature(secret, campagne_id, e)}"


def lire_jeton(secret: str, jeton: str, maintenant: Optional[datetime] = None) -> Tuple[Optional[str], str]:
    """(identifiant de la campagne, état) : « ok », « invalide » (signature fausse) ou « expire »."""
    parties = (jeton or "").split(".")
    if len(parties) != 3 or not parties[1].isdigit():
        return None, "invalide"
    campagne_id, e, sig = parties[0], int(parties[1]), parties[2]
    if not hmac.compare_digest(sig, _signature(secret, campagne_id, e)):
        return None, "invalide"
    if (maintenant or datetime.now(timezone.utc)).timestamp() > e:
        return campagne_id, "expire"
    return campagne_id, "ok"


# ---------------------------------------------------------------------------------------------------------------------------
# 4. Contrôle d'accès
# ---------------------------------------------------------------------------------------------------------------------------
def cle_numero(numero: Any) -> str:
    """Clé de comparaison d'un numéro : ses 8 derniers chiffres (« +226 70 11 22 33 » = « 70112233 »)."""
    return re.sub(r"\D", "", str(numero or ""))[-8:]


def numero_autorise(numero: str, autorises: List[str]) -> bool:
    """Vrai seulement si le numéro figure dans la liste. Liste VIDE = personne (on écrit des montants : jamais « tout numéro »)."""
    cle = cle_numero(numero)
    return len(cle) == 8 and cle in {cle_numero(a) for a in (autorises or [])}


def empreinte_code(secret: str, campagne_id: str, numero: str, code: str) -> str:
    """Empreinte du code WhatsApp : le code n'est jamais gardé en clair, et ne vaut que pour CETTE campagne et CE numéro."""
    return hmac.new(secret.encode("utf-8"), f"ressaisie-code:{campagne_id}:{numero}:{code}".encode("utf-8"), hashlib.sha256).hexdigest()


def empreinte_session(jeton_session: str) -> str:
    return hashlib.sha256(f"ressaisie-session:{jeton_session}".encode("utf-8")).hexdigest()


def masquer_numero(numero: str) -> str:
    """« 22670123456 » → « +226 •••• 56 » (jamais le numéro complet dans une réponse publique)."""
    n = re.sub(r"\D", "", str(numero or ""))
    return f"+{n[:3]} •••• {n[-2:]}" if len(n) >= 8 else "••••"
