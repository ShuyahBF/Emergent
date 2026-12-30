"""Lot 676 — version de Loois de chaque poste du tableau « Postes Loois » (logique pure, testée)."""
from __future__ import annotations

from typing import Any, Dict, List, Optional


def cle(version: Any) -> Optional[tuple]:
    """« 1.2612.3012.51 » → (1, 2612, 3012, 51) ; None si ce n'est pas un numéro de version (ou poste de développement)."""
    morceaux = str(version or "").strip().split(".")
    if len(morceaux) != 4 or not all(m.isdigit() for m in morceaux):
        return None
    valeur = tuple(int(m) for m in morceaux)
    return None if valeur == (1, 0, 0, 0) else valeur


def completer(postes: List[Dict[str, Any]], presences: List[Dict[str, Any]], courante: Optional[str]) -> List[Dict[str, Any]]:
    """Ajoute à chaque poste « version » (ou None) et « ancienne » (vrai si inférieure à la version en cours).

    Sources, dans l'ordre : version envoyée par le poste lui-même (version_poste) ; signal de présence de la même machine
    (seulement s'il ne peut pas s'agir d'un homonyme d'un autre client) ; version notée par le chat du support."""
    clients: Dict[str, set] = {}
    for p in postes:
        clients.setdefault(str(p.get("poste") or "").lower(), set()).add(p.get("cle_client_code"))
    for p in postes:
        version = p.get("version_poste")
        if not cle(version):
            machine = str(p.get("poste") or "").lower()
            application = "loois" + ("syncservice" if p.get("agent_service") else "")
            memes = [s for s in presences
                     if str(s.get("machine") or "").lower() == machine and str(s.get("application") or "").lower() == application
                     and (s.get("verifie_client") == (p.get("cle_client_libelle") or p.get("cle_client_code"))
                          or (not s.get("verifie_client") and len(clients.get(machine, ())) == 1))]
            version = max(memes, key=lambda s: s.get("vu_le") or "")["version"] if memes else p.get("version_loois")
        lue, actuelle = cle(version), cle(courante)
        p["version"] = version if lue else None
        p["ancienne"] = bool(lue and actuelle and lue < actuelle)
        p.pop("version_poste", None)
        p.pop("version_loois", None)
    return postes
