"""Lot 596 — REMISE DES DONNÉES : logique PURE (sans base ni réseau, testée seule). Portage du module d'e-Kol pour Aizenta, Biolog et e-Kol.

Pour un développeur WinDev : ce fichier ne contient que des « procédures » qui calculent. Il sert à remettre à un client SES données
(copie demandée, archivage, contrôle…) ; la structure d'une table ne sort que sur demande explicite (lot 598). Ce n'est PAS une procédure de fin de contrat.

  1. colonnes_de_lignes               : colonnes exportables d'une table (mots de passe et clés internes toujours retirés, colonnes sensibles signalées) ;
  2. construire_xlsx / construire_json : les octets du fichier, seulement les colonnes COCHÉES ;
  3. fabriquer_jeton / lire_jeton      : lien de partage SIGNÉ (HMAC-SHA256) et expirable (10 jours au plus) ;
  4. numero_autorise / bloque          : contrôle d'accès (numéros autorisés, blocage d'adresses IP et de numéros).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import io
import json
import re
import unicodedata
from datetime import date, datetime, timezone
from typing import Any, Dict, Iterable, List, Optional, Tuple

PLATEFORMES = (("Aizenta", "Aizenta"), ("Biolog", "Biolog"), ("eKol", "e-Kol"))     # codes de la synchro Loois

DUREE_MAX_JOURS = 10                 # un lien expire au plus tard 10 jours après sa création
LIGNES_MAX = 200_000                 # garde-fou : lignes d'un fichier exporté (mémoire du serveur)
OCTETS_MAX = 80 * 1024 * 1024        # garde-fou : taille d'un fichier
NUMEROS_MAX = 50                     # numéros autorisés par partage
MESSAGE_MAX = 900                    # caractères du message saisi

# Colonnes JAMAIS exportables : mots de passe, secrets, clés techniques de synchronisation
COLONNES_SECRETES = re.compile(r"mot.?(de.?)?passe|passw|pwd|^mdp|[_ ]mdp|^pass$|code.?pin|^pin$|secret|jeton|token|hash|^_hf_|^_id$", re.I)
# Colonnes SENSIBLES : exportables seulement si l'administrateur les coche (avertissement affiché)
COLONNES_SENSIBLES = re.compile(r"m[ée]dic|ant[ée]c[ée]d|photo|image|allerg|sant[ée]|maladie|handicap|sang|empreinte|biom|diagnos|r[ée]sultat|patholog|ordonnance", re.I)

FORMATS = {"xlsx": ("Excel (.xlsx)", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
           "json": ("JSON (.json)", "application/json")}


def est_secrete(colonne: str) -> bool:
    """Vrai pour une colonne qui ne sort jamais (mot de passe, jeton, clé technique)."""
    return bool(COLONNES_SECRETES.search(colonne or ""))


def est_sensible(colonne: str) -> bool:
    """Vrai pour une colonne de santé, photo ou donnée biométrique (cochable, avec avertissement)."""
    return bool(COLONNES_SENSIBLES.search(colonne or ""))


def colonnes_de_lignes(lignes: Iterable[Dict[str, Any]], exclues: Iterable[str] = ()) -> List[Dict[str, Any]]:
    """Colonnes exportables rencontrées dans des lignes (ordre d'apparition) : [{cle, sensible}]. `exclues` = colonnes binaires."""
    vues: Dict[str, None] = {}
    interdites = set(exclues)
    for ligne in lignes:
        for cle in (ligne or {}):
            if cle not in vues and cle not in interdites and not est_secrete(str(cle)):
                vues[cle] = None
    return [{"cle": c, "sensible": est_sensible(c)} for c in vues]


def colonnes_valides(demandees: List[str], disponibles: List[str]) -> List[str]:
    """Colonnes choisies, dans l'ordre demandé, sans doublon, seulement celles qui existent et ne sont pas secrètes."""
    ok, vus = [], set()
    dispo = set(disponibles)
    for c in demandees or []:
        if c in dispo and c not in vus and not est_secrete(c):
            ok.append(c)
            vus.add(c)
    return ok


def _valeur(v: Any) -> Any:
    """Valeur écrite dans le fichier : texte, nombre, booléen ou vide ; date en texte lisible ; liste ou objet en texte JSON."""
    if v is None or isinstance(v, (str, int, float, bool)):
        return v
    if isinstance(v, datetime):
        return v.strftime("%Y-%m-%d %H:%M:%S") if (v.hour or v.minute or v.second) else v.strftime("%Y-%m-%d")
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, (list, dict)):
        return json.dumps(v, ensure_ascii=False, default=str)
    return str(v)


def construire_json(colonnes: List[str], lignes: Iterable[Dict[str, Any]]) -> bytes:
    """Fichier JSON : un tableau d'objets {colonne: valeur}, seulement les colonnes choisies (aucune structure)."""
    sortie = [{c: _valeur((ligne or {}).get(c)) for c in colonnes} for ligne in lignes]
    return json.dumps(sortie, ensure_ascii=False, indent=1, default=str).encode("utf-8")


def construire_xlsx(colonnes: List[str], lignes: Iterable[Dict[str, Any]], titre_feuille: str = "Données") -> bytes:
    """Fichier Excel : une feuille, première ligne = noms des colonnes choisies ; un texte commençant par « = » reste du TEXTE."""
    from openpyxl import Workbook
    from openpyxl.cell import WriteOnlyCell
    classeur = Workbook(write_only=True)
    feuille = classeur.create_sheet(title=re.sub(r"[\\/*?:\[\]]", " ", titre_feuille)[:31] or "Données")

    def cellule(v: Any) -> Any:
        v = _valeur(v)
        if not isinstance(v, str):
            return v
        v = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", v)[:32000]      # caractères interdits dans Excel, limite d'une cellule
        if not v.startswith("="):
            return v
        c = WriteOnlyCell(feuille, value=v)
        c.data_type = "s"                                              # jamais une formule exécutée à l'ouverture
        return c

    feuille.append([cellule(c) for c in colonnes])
    for ligne in lignes:
        feuille.append([cellule((ligne or {}).get(c)) for c in colonnes])
    sortie = io.BytesIO()
    classeur.save(sortie)
    return sortie.getvalue()


ENTETES_STRUCTURE = ["Colonne", "Type", "Taille", "Décimales", "Sensible"]


def lignes_structure(colonnes: List[str], schema: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Lot 598 — une ligne par colonne choisie (type, taille, décimales d'après le schéma ; vides si la colonne n'y figure pas)."""
    return [{"Colonne": c, "Type": (schema.get(c) or {}).get("type") or "", "Taille": (schema.get(c) or {}).get("taille"),
             "Décimales": (schema.get(c) or {}).get("echelle"), "Sensible": "oui" if est_sensible(c) else "non"} for c in colonnes]


def nom_fichier(plateforme: str, site: str, table: str, extension: str, quand: Optional[datetime] = None) -> str:
    """« Biolog_CMC_Patient_2026-12-23.xlsx » : nom lisible, sans caractère interdit."""
    d = (quand or datetime.now(timezone.utc)).strftime("%Y-%m-%d")
    brut = f"{plateforme}_{site}_{table}_{d}"
    propre = re.sub(r"[^\w\-.]+", "_", unicodedata.normalize("NFC", brut), flags=re.UNICODE).strip("_")
    return f"{propre}.{extension}"


# ---------------------------------------------------------------------------------------------------------------------------------
# Lien signé et expirable : « <id du partage>.<échéance en secondes>.<signature> »
# ---------------------------------------------------------------------------------------------------------------------------------
def _signature(secret: str, partage_id: str, echeance: int) -> str:
    mac = hmac.new(secret.encode("utf-8"), f"remise:{partage_id}:{echeance}".encode("utf-8"), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(mac).decode("ascii").rstrip("=")[:32]


def fabriquer_jeton(secret: str, partage_id: str, echeance: datetime) -> str:
    """Jeton du lien (impossible à fabriquer ou à prolonger sans la clé du serveur)."""
    e = int(echeance.timestamp())
    return f"{partage_id}.{e}.{_signature(secret, partage_id, e)}"


def lire_jeton(secret: str, jeton: str, maintenant: Optional[datetime] = None) -> Tuple[Optional[str], str]:
    """(identifiant du partage, état) : état = « ok », « invalide » (signature fausse) ou « expire »."""
    parties = (jeton or "").split(".")
    if len(parties) != 3 or not parties[1].isdigit():
        return None, "invalide"
    partage_id, e, sig = parties[0], int(parties[1]), parties[2]
    if not hmac.compare_digest(sig.encode("utf-8"), _signature(secret, partage_id, e).encode("utf-8")):
        return None, "invalide"
    if (maintenant or datetime.now(timezone.utc)).timestamp() > e:
        return partage_id, "expire"
    return partage_id, "ok"


# ---------------------------------------------------------------------------------------------------------------------------------
# Contrôle d'accès
# ---------------------------------------------------------------------------------------------------------------------------------
def cle_numero(numero: Any) -> str:
    """Clé de comparaison d'un numéro : ses 8 derniers chiffres (« +226 70 11 22 33 » = « 70112233 »)."""
    return re.sub(r"\D", "", str(numero or ""))[-8:]


def numero_autorise(numero: str, autorises: List[str]) -> bool:
    """Vrai seulement si le numéro figure dans la liste. Liste vide = PERSONNE (ce sont des données de clients)."""
    cle = cle_numero(numero)
    return bool(cle) and cle in {cle_numero(a) for a in autorises or []}


def bloque(ip: str, numero: str, blocages: List[Dict[str, Any]]) -> Optional[str]:
    """Motif du blocage si l'adresse IP ou le numéro est bloqué, sinon None."""
    for b in blocages:
        if b.get("nature") == "ip" and ip and b.get("valeur") == ip:
            return b.get("motif") or "adresse IP bloquée"
        if b.get("nature") == "numero" and numero and cle_numero(b.get("valeur")) == cle_numero(numero):
            return b.get("motif") or "numéro bloqué"
    return None


def masquer_telephone(numero: str) -> str:
    """« 22670112233 » → « +226 •• •• 22 33 » (montré à celui qui saisit)."""
    c = re.sub(r"\D", "", numero or "")
    return f"+{c[:-8]} •• •• {c[-4:-2]} {c[-2:]}".replace("+ ", "") if len(c) >= 8 else "••••"


def taille_lisible(octets: int) -> str:
    """12 345 678 → « 11,8 Mo »."""
    if octets < 1024:
        return f"{octets} o"
    if octets < 1024 * 1024:
        return f"{octets / 1024:.1f} Ko".replace(".", ",")
    return f"{octets / 1024 / 1024:.1f} Mo".replace(".", ",")


# ---------------------------------------------------------------------------------------------------------------------------------
# Messages WhatsApp aux numéros autorisés d'un partage
# ---------------------------------------------------------------------------------------------------------------------------------
MODELE_DEFAUT = "Vous venez de recevoir un lien partagé avec vous par Mr OUOBA pour %e: %l"


def appliquer_modele(modele: str, lien: str, client: str) -> str:
    """Remplace les variables du message : %l = lien sécurisé du partage, %e = nom du client (majuscule ou minuscule)."""
    valeurs = {"l": lien, "e": client}
    return re.sub(r"%([leLE])", lambda m: valeurs[m.group(1).lower()], modele or "")


LIBELLES_ETAT = {"en_cours": "Envoi en cours", "refuse": "Refusé", "bloque": "Numéro bloqué", "accepte": "Accepté, en attente de remise",
                 "envoye": "Envoyé", "remis": "Remis", "lu": "Lu", "echec": "Non remis"}


def etat_message(statut_local: Any, statut_whatsapp: Any) -> str:
    """État affiché : l'état local tant que WhatsApp n'a rien accepté, ensuite le statut de remise (sent / delivered / read / failed)."""
    local = str(statut_local or "")
    if local in ("en_cours", "refuse", "bloque"):
        return local
    return {"sent": "envoye", "delivered": "remis", "read": "lu", "failed": "echec"}.get(str(statut_whatsapp or "").lower(), "accepte")
