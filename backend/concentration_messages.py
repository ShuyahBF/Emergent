"""Lot 557 — messages enregistrés du mode Concentration, génération par IA et moteur de dictée par défaut.

* Bibliothèque de messages : fiche `settings` `liluvine_concentration_messages` (aucune nouvelle collection), UNE liste par compte
  (`tenant` = compte de la personne), 30 messages au plus par compte, sans doublon (même texte = mis à jour, remonté en tête).
* Génération par IA : l'IA ne fait que RÉDIGER un texte proposé ; il reste dans le champ tant que la personne ne l'a pas enregistré / activé.
  Sans clé d'IA ou en cas d'échec : repli sûr (le brouillon nettoyé, ou le texte par défaut) et `ia` = False.
* Moteur de dictée par défaut (« navigateur » ou « whisper ») : fiche `settings` `liluvine_dictee`, réglée par l'administrateur dans les Paramètres.
"""
from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

ID_MESSAGES = "liluvine_concentration_messages"
ID_DICTEE = "liluvine_dictee"
MAX_PAR_COMPTE = 30
MIN_TEXTE = 5
MAX_TEXTE = 600
MOTEURS = ("navigateur", "whisper")


def _propre(texte: Any) -> str:
    """Texte nettoyé : espaces normalisés, borné."""
    return re.sub(r"[ \t]+", " ", str(texte or "").replace("\r", "")).strip()[:MAX_TEXTE]


async def _toutes(db) -> List[Dict[str, Any]]:
    fiche = await db.settings.find_one({"_id": ID_MESSAGES}) or {}
    return [m for m in (fiche.get("messages") or []) if isinstance(m, dict) and m.get("id")]


async def lister(db, tenant: str) -> List[Dict[str, Any]]:
    """Messages enregistrés de CE compte, du plus récent au plus ancien."""
    mine = [m for m in await _toutes(db) if str(m.get("tenant") or "") == str(tenant or "")]
    return sorted(mine, key=lambda m: str(m.get("le") or ""), reverse=True)


async def enregistrer(db, tenant: str, texte: str, par: str) -> Dict[str, Any]:
    """Enregistre (ou met à jour s'il existe déjà, sans tenir compte de la casse) un message. Lève ValueError si trop court."""
    t = _propre(texte)
    if len(t) < MIN_TEXTE:
        raise ValueError(f"Le message doit faire au moins {MIN_TEXTE} caractères")
    tous = await _toutes(db)
    maintenant = datetime.now(timezone.utc).replace(tzinfo=None).isoformat(timespec="seconds")
    cible = next((m for m in tous if str(m.get("tenant") or "") == str(tenant or "") and str(m.get("texte", "")).casefold() == t.casefold()), None)
    if cible:
        cible.update({"texte": t, "le": maintenant, "par": par})
        fiche = cible
    else:
        fiche = {"id": uuid.uuid4().hex[:10], "tenant": str(tenant or ""), "texte": t, "par": par, "le": maintenant}
        tous.append(fiche)
        # 30 au plus par compte : on retire les plus anciens de ce compte
        mine = sorted([m for m in tous if m.get("tenant") == fiche["tenant"]], key=lambda m: str(m.get("le") or ""), reverse=True)
        trop = {m["id"] for m in mine[MAX_PAR_COMPTE:]}
        tous = [m for m in tous if m["id"] not in trop]
    await db.settings.update_one({"_id": ID_MESSAGES}, {"$set": {"messages": tous}}, upsert=True)
    return fiche


async def supprimer(db, tenant: str, identifiant: str) -> bool:
    """Supprime un message de CE compte (jamais celui d'un autre compte)."""
    tous = await _toutes(db)
    reste = [m for m in tous if not (m["id"] == identifiant and str(m.get("tenant") or "") == str(tenant or ""))]
    if len(reste) == len(tous):
        return False
    await db.settings.update_one({"_id": ID_MESSAGES}, {"$set": {"messages": reste}}, upsert=True)
    return True


CONSIGNE_GENERATION = (
    "Tu rédiges, en français, le court message que Liluvine (l'assistante WhatsApp) enverra aux personnes qui écrivent pendant que son responsable est en concentration. "
    "Ton poli, chaleureux, professionnel ; 2 à 3 phrases ; 400 caractères au plus ; dis que le message est bien reçu et sera transmis ; ne promets aucune heure précise de réponse ; "
    "n'invente ni nom, ni numéro, ni lieu. Si un brouillon est fourni, améliore-le en gardant son sens. Réponds UNIQUEMENT par le texte du message, sans guillemets ni explication."
)


async def generer(brouillon: str = "", heures: Optional[float] = None, defaut: str = "") -> Dict[str, Any]:
    """Texte proposé par l'IA (jamais enregistré ici). Repli sûr sans clé d'IA ou en cas d'échec."""
    base = _propre(brouillon)
    repli = base if len(base) >= MIN_TEXTE else _propre(defaut)
    try:
        from ia_client import LlmChat, UserMessage, cle_ia
        if cle_ia("anthropic"):
            chat = LlmChat(api_key="", session_id=f"concentration-{uuid.uuid4().hex[:8]}", system_message=CONSIGNE_GENERATION).with_model("anthropic", "claude-haiku-4-5-20251001").with_params(max_tokens=400)
            duree = f"\nDurée prévue de la concentration : environ {int(heures)} heure(s)." if heures and heures > 0 else ""
            rep = await chat.send_message(UserMessage(text=(f"Brouillon à améliorer : {base}" if base else "Aucun brouillon : propose un message standard.") + duree))
            texte = _propre(str(rep).strip().strip('"«» '))
            if len(texte) >= MIN_TEXTE:
                return {"texte": texte, "ia": True}
    except Exception:  # noqa: BLE001 — l'IA ne doit jamais bloquer l'écran
        pass
    return {"texte": repli, "ia": False}


async def lire_moteur_dictee(db) -> str:
    fiche = await db.settings.find_one({"_id": ID_DICTEE}) or {}
    return fiche.get("moteur") if fiche.get("moteur") in MOTEURS else "navigateur"


async def ecrire_moteur_dictee(db, moteur: str) -> str:
    if moteur not in MOTEURS:
        raise ValueError("Moteur inconnu : « navigateur » ou « whisper »")
    await db.settings.update_one({"_id": ID_DICTEE}, {"$set": {"moteur": moteur}}, upsert=True)
    return moteur
