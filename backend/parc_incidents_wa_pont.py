"""Lot 513 — pont entre la réponse automatique WhatsApp de Liluvine et les pannes du Parc informatique (routes/parc_incidents.py).

Il fournit à `traiter_wa` ce qui vient du reste de SAWALI : le code client (`slugifier`) et l'envoi du message aux administrateurs (même rapport
« 🤖 Liluvine » que les rapports signés du parc, lot 47). Tout reste dans la tâche d'arrière-plan du message : le webhook de Meta n'attend jamais."""
from __future__ import annotations

import re
from typing import Optional


def _slugifier(s: str) -> str:
    """Même repli que le parc (4 caractères majuscules) quand le client n'a pas de code."""
    return re.sub(r"[^A-Z0-9]", "", (s or "").upper())[:4] or "CLI"


async def _notifier(sujet: str, texte: str):
    from routes.migration_programmation import envoyer_rapport, lire_reglage
    return await envoyer_rapport(sujet, texte, await lire_reglage(), important=True)


async def traiter(db, digits: str, texte: str) -> Optional[str]:
    from routes.parc_incidents import traiter_wa
    return await traiter_wa(db, digits, texte, slugifier=_slugifier, notifier=_notifier)
