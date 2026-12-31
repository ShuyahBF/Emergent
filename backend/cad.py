# cad.py — Lot 698 : CONTRÔLE À DISTANCE PAR ABONNEMENT (règles pures, sans base ni réseau).
# Un « compte » = un numéro WhatsApp abonné, avec sa formule, son échéance et son nombre de postes. Un « appareil » = une
# installation du streamer rattachée à ce compte par un code reçu sur WhatsApp.
from datetime import date
from typing import Any, Dict, Optional

FORMULES = ("basic", "pro", "entreprise")
POSTES_MAX = 500
CODE_VALIDITE_S = 300            # un code reste valable 5 minutes
CODE_ESSAIS = 5                  # essais par code
CODE_DELAI_S = 60                # un envoi par minute et par numéro
CODES_PAR_JOUR = 5               # envois par jour et par numéro
CODES_PAR_IP_HEURE = 20


def numero(brut: Any) -> str:
    """Chiffres seuls, indicatif compris ; 8 chiffres = Burkina Faso (226). « » si le numéro n'est pas valable."""
    c = "".join(x for x in str(brut or "") if x.isdigit())
    if c.startswith("00"):
        c = c[2:]
    if len(c) == 8:
        c = "226" + c
    return c if 10 <= len(c) <= 15 else ""


def texte(brut: Any, maximum: int) -> str:
    """Texte déclaré par un appareil : une ligne, sans caractère de contrôle, borné."""
    return " ".join("".join(x if x.isprintable() else " " for x in str(brut or "")).split())[:maximum]


def etat_compte(compte: Optional[Dict[str, Any]], aujourdhui: date) -> str:
    """« actif », « revoque », « echu » ou « absent »."""
    if not compte:
        return "absent"
    if compte.get("statut") != "active":
        return "revoque"
    if str(compte.get("echeance") or "") < aujourdhui.isoformat():
        return "echu"
    return "actif"


def code_compte(compte_id: str) -> str:
    """Code « client » d'un compte dans le contrôle à distance (jamais confondu avec une clé Loois)."""
    return f"CAD-{compte_id}"


def compte_public(compte: Dict[str, Any]) -> Dict[str, Any]:
    """Ce qu'un appareil rattaché a le droit de savoir de son compte."""
    return {"nom": compte.get("nom"), "formule": compte.get("formule"), "echeance": compte.get("echeance"),
            "postes_max": compte.get("postes_max")}
