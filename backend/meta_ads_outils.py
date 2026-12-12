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

import re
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
    # Lot 561 — limite de dépense : atteinte (reste <= 0) = Meta ARRÊTE la diffusion de toutes les campagnes ; proche = au moins 90 % consommés
    atteint, proche = False, False
    if plafond["valeur"] and depense["valeur"] is not None:
        atteint = depense["valeur"] >= plafond["valeur"]
        proche = (not atteint) and depense["valeur"] >= 0.9 * plafond["valeur"]
    financement = brut.get("funding_source_details") or {}
    return {
        "plafond_atteint": atteint,
        "plafond_proche": proche,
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
        # Lot 534 — droits du compte Facebook connecté et entreprise propriétaire (lien direct vers ses paramètres)
        "lecture_seule": acces_lecture_seule(brut),
        "business_id": (brut.get("business") or {}).get("id"),
        "business_nom": (brut.get("business") or {}).get("name"),
        # Compte prépayé dont le solde disponible est à zéro : les campagnes sont en « Erreur de paiement »
        "fonds_epuises": bool(brut.get("is_prepay_account")) and fonds_a_zero(financement.get("display_string")),
    }


def fonds_a_zero(texte: Any) -> bool:
    """« Solde disponible (0,00 € (EUR)) » -> True : un compte prépayé sans fonds ne diffuse plus."""
    import re
    m = re.search(r"\(\s*0+(?:[.,]0+)?\s", str(texte or ""))
    return bool(m)


# Objectif de campagne -> but d'optimisation par défaut de l'ensemble de publicités
OPTIMISATION_PAR_OBJECTIF = {
    "OUTCOME_AWARENESS": "REACH",
    "OUTCOME_TRAFFIC": "LINK_CLICKS",
    "OUTCOME_ENGAGEMENT": "POST_ENGAGEMENT",
}


# ---------------------------------------------------------------------------------------------------------------
# Lot 534 — Pourquoi Facebook refuse-t-il de modifier une campagne ? Diagnostic à partir de l'objet et du compte.
# ---------------------------------------------------------------------------------------------------------------

# Débuts de nom que Facebook donne aux campagnes créées par « Booster la publication » depuis une Page
PREFIXES_BOOST = ("publication :", "publication:", "post:", "post :", "boosted", "booster")
# Tâches (user_tasks) qui permettent de modifier les campagnes d'un compte publicitaire
TACHES_MODIFICATION = {"MANAGE", "ADVERTISE"}


def est_publication_boostee(objet: Dict[str, Any]) -> bool:
    """Campagne née d'un « Booster la publication » : champ boosted_object_id ou nom « Publication : « … » »."""
    if objet.get("boosted_object_id"):
        return True
    # Lot 535 — espaces insécables (« Publication\u00a0: ») ramenées à une espace simple avant la comparaison
    nom = re.sub(r"[\u00a0\u202f\s]+", " ", str(objet.get("name") or "")).strip().lower()
    return nom.startswith(PREFIXES_BOOST)


def acces_lecture_seule(compte: Dict[str, Any]) -> bool:
    """Le compte Facebook connecté ne peut que CONSULTER ce compte publicitaire (rôle Analyste / « Read-Only »)."""
    taches = compte.get("user_tasks")
    if isinstance(taches, list) and taches:
        return not (TACHES_MODIFICATION & {str(t).upper() for t in taches})
    return "(read-only)" in str(compte.get("name") or "").lower()


def diagnostic_modification(objet: Dict[str, Any], compte: Dict[str, Any]) -> list:
    """Causes probables d'un refus de modification, en français, de la plus fréquente à la moins fréquente."""
    causes = []
    if est_publication_boostee(objet):
        causes.append("C'est une publication BOOSTÉE depuis la Page (« Booster la publication ») : Facebook ne permet de la "
                      "mettre en pause ou de la relancer que depuis la publication elle-même ou le Gestionnaire de publicités, "
                      "pas depuis une autre application.")
    if acces_lecture_seule(compte):
        causes.append("Le compte Facebook connecté à SAWALI n'a qu'un accès en LECTURE sur ce compte publicitaire. "
                      "Dans Paramètres de l'entreprise → Comptes publicitaires → ce compte → « Affecter des personnes », "
                      "donnez-lui l'accès « Gérer les campagnes », puis Déconnecter / reconnecter Facebook dans SAWALI.")
    statut = statut_compte(compte.get("account_status"), compte.get("disable_reason")) if compte.get("account_status") else None
    if statut and statut.get("incident"):
        causes.append(f"Le compte publicitaire est en incident : {statut.get('libelle')}.")
    return causes
