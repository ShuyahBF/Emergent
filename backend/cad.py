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


def ligne_journal(s: dict, comptes: dict) -> dict:
    """Lot 702 — une prise en main d'un appareil d'abonné, telle qu'elle apparaît dans le journal d'activité."""
    par_abonne = bool(s.get("par_abonne"))
    actions = s.get("actions") or []
    motif = str(s.get("motif_fin") or "")
    if par_abonne:
        motif = motif.replace("par le technicien", "par l'abonné")
    compte_id = str(s.get("cle_client_code") or "").removeprefix("CAD-")
    return {"numero": s.get("numero") or "", "le": s.get("cree_le") or "", "fin_le": s.get("fin_le") or "",
            "compte_id": compte_id, "compte": comptes.get(compte_id) or "Compte supprimé",
            "appareil": s.get("poste_nom") or "", "par": "Abonné" if par_abonne else (s.get("technicien_nom") or "Support"),
            "par_abonne": par_abonne, "mode": "Contrôler" if (s.get("mode") or s.get("mode_demande")) == "controler" else "Voir",
            "statut": s.get("statut") or "", "duree_s": int(s.get("duree_s") or 0), "attente_s": s.get("delai_accord_s"),
            "motif_fin": motif,
            "fichiers_envoyes": sum(1 for a in actions if a.get("type") == "fichier_envoye"),
            "fichiers_recus": sum(1 for a in actions if a.get("type") == "fichier_recupere")}
