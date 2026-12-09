# fichiers_absents.py — Lot 516 : un fichier ABSENT du stockage ne fait plus attendre jusqu'à 13 s.
#
# Constat en production (journaux Render du 09/12/2026) : presque tous les appels lents de GET /api/files/{id} étaient des
# 404, c'est-à-dire des fichiers enregistrés en base mais présents nulle part. Chaque absence coûtait 4 à 6 lectures R2
# (~1 s), deux à la fois seulement, et le souvenir de l'absence ne durait que 10 min en mémoire (perdu à chaque déploiement).
#
# Principe :
#   - quand R2 répond « n'existe pas » pour TOUTES les clés essayées (sans aucune erreur), on note la date dans le document
#     du fichier (champ `absent_stockage_le` de la collection `files`) ;
#   - pendant 24 h, une nouvelle demande de ce fichier répond 404 immédiatement, sans interroger R2 ;
#   - au-delà de 24 h on revérifie une fois ; si le fichier est revenu (migration, restauration), la marque est effacée ;
#   - une PANNE de R2 (réseau, droits…) n'écrit jamais cette marque : rien n'est prouvé dans ce cas.
from __future__ import annotations

import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)

ABSENCE_FICHIER_DUREE_S = 24 * 3600   # durée pendant laquelle un fichier absent de R2 n'est pas recherché à nouveau


def absence_recente(marque: Any, maintenant: Optional[datetime] = None) -> bool:
    """True si la marque « absent_stockage_le » (date ISO) date de moins de 24 h.
    Marque absente ou illisible → False (on cherche le fichier normalement)."""
    if not marque:
        return False
    try:
        quand = datetime.fromisoformat(str(marque).replace("Z", "+00:00"))
        if quand.tzinfo is None:                 # date sans fuseau : considérée comme UTC
            quand = quand.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return False
    maintenant = maintenant or datetime.now(timezone.utc)
    return 0 <= (maintenant - quand).total_seconds() < ABSENCE_FICHIER_DUREE_S


async def rapatrier_fichier(db, meta: Dict[str, Any], path: Path) -> bool:
    """Fichier manquant sur le disque local (conteneur Render redéployé) : le rapatrie depuis le stockage.
    True si le fichier est maintenant sur le disque ; False → l'appelant répond 404. Ne lève jamais."""
    # 1) Absence déjà prouvée il y a moins de 24 h : réponse immédiate, aucune lecture R2
    if absence_recente(meta.get("absent_stockage_le")):
        return False
    statut = "erreur"
    storage_path = meta.get("storage_path") or f"files/{meta['stored_name']}"
    try:
        from storage import arehydrater_statut  # dans un thread, au plus 2 téléchargements simultanés
        statut = await arehydrater_statut(local_path=path, remote_path=storage_path)
        if statut == "ok":
            logger.info("[serve_file] rehydrated %s from storage", meta.get("id"))
    except Exception as exc:  # noqa: BLE001
        logger.warning("[serve_file] rehydrate failed for %s: %s", meta.get("id"), exc)
    try:
        if statut == "absent":
            # 2) R2 a répondu « n'existe pas » partout, sans erreur : on le note en base (survit aux redéploiements)
            await db.files.update_one({"id": meta["id"]}, {"$set": {"absent_stockage_le": datetime.now(timezone.utc).isoformat()}})
        elif statut == "ok" and meta.get("absent_stockage_le"):
            # 3) Le fichier est revenu : on efface la marque d'absence
            await db.files.update_one({"id": meta["id"]}, {"$unset": {"absent_stockage_le": ""}})
    except Exception as exc:  # noqa: BLE001 — la marque n'est qu'une optimisation : jamais bloquante
        logger.warning("[serve_file] marque d'absence non écrite pour %s : %s", meta.get("id"), exc)
    return statut == "ok"
