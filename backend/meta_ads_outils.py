"""Lot 530 — Outils purs pour la publicité Meta (Ads) : montants, conversion en FCFA, état du compte.

Rappels sur l'API Marketing de Meta :
  - les montants (balance, amount_spent, spend_cap, daily_budget…) sont des CHAÎNES en « plus petite unité »
    de la devise : des centimes pour l'USD ou l'EUR (offset 100), l'unité elle-même pour les devises sans
    décimales comme le FCFA ou le yen (offset 1) ;
  - account_status et disable_reason sont des codes numériques, traduits ici en français ;
  - les taux de conversion en FCFA sont ceux de la rubrique « Services à renouveler » (lot 175) :
    euro à parité fixe 655,957 ; dollar et autres saisis par l'administrateur.
Aucune fonction ne fait d'appel réseau : tout est testable sans Meta.
"""
from __future__ import annotations

from typing import Any, Dict, Optional

from routes.services_renouveler import en_fcfa

# Devises que Meta compte SANS décimales (offset 1) ; toutes les autres sont en centimes (offset 100).
DEVISES_SANS_DECIMALES = {"XOF", "XAF", "JPY", "KRW", "CLP", "COP", "CRC", "HUF", "ISK", "IDR", "PYG", "TWD", "VND"}

# account_status de Meta -> (libellé, est-ce un incident ?)
STATUTS_COMPTE: Dict[int, tuple] = {
    1: ("Actif", False),
    2: ("Désactivé", True),
    3: ("Paiement en souffrance (solde impayé)", True),
    7: ("En cours de vérification des risques", True),
    8: ("Règlement en attente", True),
    9: ("Période de grâce (paiement à régulariser)", True),
    100: ("Fermeture en cours", True),
    101: ("Fermé", True),
    201: ("Actif", False),
    202: ("Fermé", True),
}

# disable_reason de Meta -> libellé (0 = aucune raison)
RAISONS_DESACTIVATION: Dict[int, str] = {
    1: "Non-respect des règles publicitaires",
    2: "Examen de propriété intellectuelle",
    3: "Problème de paiement (risque)",
    4: "Compte fermé par Meta",
    5: "Examen en cours",
    6: "Intégrité de l'entreprise",
    7: "Fermeture définitive",
    8: "Compte revendeur inutilisé",
    9: "Compte inutilisé",
    10: "Compte d'entreprise désactivé",
    11: "Compte désactivé",
}


def offset_devise(devise: str) -> int:
    """Nombre de « plus petites unités » dans une unité de la devise (100 pour l'USD, 1 pour le FCFA)."""
    return 1 if (devise or "").upper() in DEVISES_SANS_DECIMALES else 100


def montant_meta(valeur: Any, devise: str) -> Optional[float]:
    """Montant Meta (chaîne en plus petite unité) -> montant en unités de la devise ; None si absent/illisible."""
    if valeur in (None, ""):
        return None
    try:
        return round(float(valeur) / offset_devise(devise), 2)
    except (TypeError, ValueError):
        return None


def en_unites_meta(montant: float, devise: str) -> int:
    """Montant saisi (ex. 5,50 USD) -> entier attendu par Meta (550). Sert aux budgets des ensembles de pubs."""
    return int(round(float(montant) * offset_devise(devise)))


def statut_compte(account_status: Any, disable_reason: Any) -> Dict[str, Any]:
    """Libellé du statut + incident éventuel (paiement en souffrance, compte désactivé…)."""
    try:
        code = int(account_status)
    except (TypeError, ValueError):
        code = 0
    try:
        raison = int(disable_reason or 0)
    except (TypeError, ValueError):
        raison = 0
    libelle, incident = STATUTS_COMPTE.get(code, (f"Statut inconnu ({account_status})", False))
    raison_txt = RAISONS_DESACTIVATION.get(raison, f"Raison {raison}") if raison else ""
    return {"code": code, "libelle": libelle, "incident": bool(incident or raison),
            "raison": raison_txt, "paiement": code in (3, 8, 9) or raison == 3}


def resume_compte(brut: Dict[str, Any], taux: Dict[str, float]) -> Dict[str, Any]:
    """Réponse Graph du compte publicitaire -> résumé affichable (montants en devise ET en FCFA, incidents)."""
    devise = (brut.get("currency") or "").upper()

    def montant(cle: str) -> Dict[str, Any]:
        v = montant_meta(brut.get(cle), devise)
        return {"valeur": v, "fcfa": en_fcfa(v, devise, taux) if v is not None else None}

    plafond = montant("spend_cap")
    depense = montant("amount_spent")
    # Plafond de dépenses à 0 = pas de plafond chez Meta
    reste = None
    if plafond["valeur"] and depense["valeur"] is not None:
        r = round(plafond["valeur"] - depense["valeur"], 2)
        reste = {"valeur": r, "fcfa": en_fcfa(r, devise, taux)}
    financement = brut.get("funding_source_details") or {}
    return {
        "id": brut.get("id"),
        "nom": brut.get("name"),
        "devise": devise,
        "solde": montant("balance"),            # montant dû, pas encore facturé
        "depense_totale": depense,
        "plafond": plafond if plafond["valeur"] else None,
        "reste_plafond": reste,
        "prepaye": bool(brut.get("is_prepay_account")),
        "moyen_paiement": financement.get("display_string") or None,
        "statut": statut_compte(brut.get("account_status"), brut.get("disable_reason")),
        "taux_fcfa": taux.get(devise) if devise not in ("XOF", "XAF") else 1,
    }


# Objectif de campagne -> but d'optimisation par défaut de l'ensemble de publicités
OPTIMISATION_PAR_OBJECTIF = {
    "OUTCOME_AWARENESS": "REACH",
    "OUTCOME_TRAFFIC": "LINK_CLICKS",
    "OUTCOME_ENGAGEMENT": "POST_ENGAGEMENT",
}
