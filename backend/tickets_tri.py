# tickets_tri.py — ordre de la liste des tickets d'intervention (lot 669, propriétaire 29/12/2026 : « trier par date décroissante, je peine à me retrouver »).
# Fonctions PURES (aucune base) : la date d'ouverture d'un ticket peut avoir été enregistrée sous plusieurs formes selon l'endroit qui l'a créé
# (texte ISO avec « Z », avec « +00:00 », sans fuseau, ou vraie date). Triées comme du TEXTE par la base, ces formes se mélangent ;
# ici chaque date est ramenée à un instant, puis la liste est triée du plus récent au plus ancien. Un ticket sans date lisible va en dernier.
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional


def instant(valeur: Any) -> Optional[float]:
    """Date d'ouverture → nombre de secondes (UTC) ; None si elle est vide ou illisible."""
    if isinstance(valeur, datetime):
        d = valeur
    else:
        texte = str(valeur or "").strip()
        if not texte:
            return None
        try:
            d = datetime.fromisoformat(texte.replace("Z", "+00:00"))
        except ValueError:
            return None
    if d.tzinfo is None:                      # une date sans fuseau est prise en UTC (heure du Burkina Faso)
        d = d.replace(tzinfo=timezone.utc)
    return d.timestamp()


def plus_recents_d_abord(tickets: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Tickets du plus récent au plus ancien (date d'ouverture) ; sans date lisible : en dernier, dans leur ordre d'arrivée."""
    dates = [(instant(t.get("opened_at")), t) for t in tickets]
    avec = sorted((x for x in dates if x[0] is not None), key=lambda x: x[0], reverse=True)   # tri stable : deux tickets de la même seconde gardent leur ordre
    return [t for _, t in avec] + [t for i, t in dates if i is None]
