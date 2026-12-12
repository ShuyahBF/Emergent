# consignes_stats.py — lot 551 : chiffres des CARTES de l'écran « Consignes » (en-tête fixe) et du rapport de synthèse journalier de Liluvine.
# UNE seule source pour l'écran, les bulles du menu et la synthèse : les nombres sont toujours les mêmes partout.
#
# Définitions (à valider avec le propriétaire) :
#   - consignes « traitées » = consignes TERMINÉES : arrêtées par une personne, ou dont la date de fin est dépassée ;
#   - consignes actives = en vigueur maintenant ; suspendues = en pause (ni actives ni traitées) ;
#   - messages « traités » / « non traités » = statut des messages laissés par les contacts (écran Consignes, bouton ✓ traité) ;
#   - intervalle de dates des non traités = du plus ancien au plus récent (heure du Burkina = UTC).
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any, Dict, Optional

import consignes_liluvine as cl
import messages_laisses as ml


def consigne_terminee(c: Dict[str, Any]) -> bool:
    """Terminée = arrêtée, ou fin dépassée (une consigne suspendue n'est PAS terminée : elle peut être relancée)."""
    if c.get("statut") == "arretee":
        return True
    if c.get("statut") == "suspendue":
        return False
    try:
        fin = cl.lire_date(c.get("fin"))
    except ValueError:
        return False
    return bool(fin and cl.maintenant() > fin)


async def statistiques(db) -> Dict[str, Any]:
    """Chiffres des cartes. Lot 555 : tous les comptages et lectures (indépendants) partent EN PARALLÈLE (`asyncio.gather`) au lieu de s'enchaîner. Ne lève jamais d'exception."""
    sortie: Dict[str, Any] = {"total": 0, "traitees": 0, "actives": 0, "suspendues": 0,
                              "messages_traites": 0, "a_traiter": 0, "depuis": "", "jusqu_a": "", "recus_jour": 0}
    col = db[ml.COLLECTION]
    non_traite = {"statut": {"$ne": "traite"}}
    debut_jour = datetime.now(timezone.utc).strftime("%Y-%m-%dT00:00:00")
    resultats = await asyncio.gather(
        cl.charger(db),
        col.count_documents({"statut": "traite"}),
        col.count_documents(non_traite),
        col.count_documents({"cree_le": {"$gte": debut_jour}}),
        col.find(non_traite, {"_id": 0, "cree_le": 1}).sort("cree_le", 1).limit(1).to_list(1),
        col.find(non_traite, {"_id": 0, "cree_le": 1}).sort("cree_le", -1).limit(1).to_list(1),
        return_exceptions=True,                         # une lecture qui échoue laisse sa valeur à zéro, sans casser les autres
    )
    consignes, traites, a_traiter, recus, ancien, recent = [None if isinstance(r, BaseException) else r for r in resultats]
    if consignes is not None:
        sortie["total"] = len(consignes)
        sortie["actives"] = sum(1 for c in consignes if cl.est_active(c))
        sortie["suspendues"] = sum(1 for c in consignes if c.get("statut") == "suspendue")
        sortie["traitees"] = sum(1 for c in consignes if consigne_terminee(c))
    sortie["messages_traites"] = traites or 0
    sortie["a_traiter"] = a_traiter or 0
    sortie["recus_jour"] = recus or 0
    if sortie["a_traiter"]:
        sortie["depuis"] = str((ancien or [{}])[0].get("cree_le") or "")
        sortie["jusqu_a"] = str((recent or [{}])[0].get("cree_le") or "")
    return sortie


def _jj_mm(iso: str) -> str:
    """« 2026-12-12T15:26:32 » → « 12/12 15:26 » (vide si illisible)."""
    s = str(iso or "")
    if len(s) < 16:
        return ""
    return f"{s[8:10]}/{s[5:7]} {s[11:16]}"


def bloc_synthese(st: Optional[Dict[str, Any]]) -> str:
    """Bloc texte de la synthèse journalière (WhatsApp / e-mail) : les chiffres des cartes, tels quels. Vide s'il n'y a ni consigne ni message."""
    st = st or {}
    if not st.get("total") and not st.get("messages_traites") and not st.get("a_traiter") and not st.get("recus_jour"):
        return ""
    lignes = ["💬 *Consignes à Liluvine*",
              f"• Consignes : {st.get('total', 0)} au total, {st.get('actives', 0)} active(s), "
              f"{st.get('traitees', 0)} traitée(s) (terminées ou arrêtées), {st.get('suspendues', 0)} suspendue(s)",
              f"• Messages laissés reçus aujourd'hui : {st.get('recus_jour', 0)}",
              f"• Messages laissés traités : {st.get('messages_traites', 0)}"]
    n = st.get("a_traiter", 0)
    if n:
        d, f = _jj_mm(st.get("depuis")), _jj_mm(st.get("jusqu_a"))
        lignes.append(f"• Messages laissés NON traités : {n}" + (f" (du {d} au {f})" if d and f else ""))
    else:
        lignes.append("• Messages laissés non traités : 0")
    return "\n".join(lignes)
