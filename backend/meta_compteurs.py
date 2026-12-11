"""Lot 532 — Bulles de la barre latérale pour la page Meta : Pages, Messenger et Ads.

Trois compteurs, calculés à partir des réponses de l'API Graph (aucune fonction ici ne fait d'appel réseau,
tout est testable sans Meta) :
  - Pages     : commentaires laissés par des visiteurs sur les derniers posts, plus récents que la dernière
                ouverture de l'onglet Pages (la Page elle-même n'est pas comptée) ;
  - Messenger : conversations dont des messages REÇUS n'ont pas encore été lus par la Page (unread_count) ;
  - Ads       : comptes publicitaires en incident de paiement + campagnes « avec problèmes ».
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, Iterable, Optional

# account_status de Meta qui signalent un incident de PAIEMENT (3 impayé, 8 règlement en attente, 9 période de grâce)
STATUTS_INCIDENT_PAIEMENT = {3, 8, 9}


def _date_meta(valeur: Any) -> Optional[datetime]:
    """Convertit une date de Meta (« 2026-12-11T09:12:30+0000 ») ou ISO (« …+00:00 ») en datetime ; None sinon."""
    if not valeur:
        return None
    texte = str(valeur)
    # Meta écrit le fuseau sans deux-points (+0000) : on l'ajoute pour fromisoformat
    if len(texte) >= 5 and texte[-5] in "+-" and texte[-3] != ":":
        texte = texte[:-2] + ":" + texte[-2:]
    try:
        return datetime.fromisoformat(texte.replace("Z", "+00:00"))
    except ValueError:
        return None


def compter_nouveaux_commentaires(feed: Dict[str, Any], page_id: str, depuis: Optional[datetime]) -> int:
    """Nombre de commentaires de visiteurs postés après `depuis` sur les posts du flux d'une Page.

    `feed` est la réponse de GET /{page}/feed?fields=comments{created_time,from}. Les réponses de la Page
    elle-même ne comptent pas. Sans date `depuis` (onglet jamais ouvert), tous les commentaires comptent."""
    total = 0
    for post in (feed or {}).get("data") or []:
        for com in ((post.get("comments") or {}).get("data")) or []:
            if ((com.get("from") or {}).get("id")) == page_id:
                continue                                    # réponse de la Page : pas une nouveauté
            quand = _date_meta(com.get("created_time"))
            if depuis is None or (quand is not None and quand > depuis):
                total += 1
    return total


def compter_conversations_non_lues(conversations: Dict[str, Any]) -> int:
    """Nombre de conversations Messenger ayant des messages reçus non lus par la Page (unread_count > 0)."""
    return sum(1 for c in (conversations or {}).get("data") or [] if int(c.get("unread_count") or 0) > 0)


def comptes_en_incident(comptes: Iterable[Dict[str, Any]]) -> int:
    """Nombre de comptes publicitaires en incident de paiement (account_status 3, 8 ou 9)."""
    return sum(1 for c in comptes or [] if int(c.get("account_status") or 0) in STATUTS_INCIDENT_PAIEMENT)


def resume_compteurs(pages: int = 0, messenger: int = 0, ads: int = 0) -> Dict[str, int]:
    """Réponse de GET /me/meta/compteurs : les trois bulles et leur total."""
    return {"pages": pages, "messenger": messenger, "ads": ads, "total": pages + messenger + ads}
