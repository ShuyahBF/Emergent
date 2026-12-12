"""Lot 559 — consigne de nature « rappel » : Liluvine ENVOIE d'elle-même un message WhatsApp à une date prévue.

Exemple : « rappelle-moi que le premier samedi de janvier il y a un inventaire, chaque jour à partir de 3 jours avant ».
Jusqu'ici une consigne ne s'appliquait que lorsqu'un contact écrivait ; un rappel, lui, est ENVOYÉ par une tâche de fond (toutes les 5 minutes).

Règles :
* dates d'envoi calculées par le CODE (jamais par l'IA) : « chaque jour » = du jour J-N au jour J inclus, sinon un seul envoi à J-N ;
* heure d'envoi en UTC = heure du Burkina Faso (08:00 par défaut) ; un envoi manqué (serveur arrêté toute la journée) n'est PAS rattrapé le lendemain ;
* un envoi réussi n'est JAMAIS refait (état gardé date par date) ; un échec est retenté à chaque passage jusqu'à la fin du jour, 6 essais au plus ;
* WhatsApp : texte libre si la fenêtre de 24 h du destinataire est ouverte, sinon le modèle Meta des envois en masse (s'il est approuvé et activé), sinon « non envoyé »
  avec la raison (jamais un envoi deviné) ; destinataire = le numéro choisi par la personne (ou, pour une consigne donnée par WhatsApp, son propre numéro) ;
* un rappel n'entre jamais dans les instructions de réponse de Liluvine (`bloc_prompt` ne prend que « reponse » et « blocage »).
"""
from __future__ import annotations

import asyncio
import logging
import re
from datetime import date, datetime, timedelta, timezone
from typing import Any, Awaitable, Callable, Dict, List, Optional

logger = logging.getLogger("sawali.consignes_rappels")

HEURE_DEFAUT = "08:00"
JOURS_AVANT_MAX = 30
ESSAIS_MAX = 6
MAX_TEXTE_RAPPEL = 600
PAUSE_BOUCLE_S = 300


def chiffres(numero: Any) -> str:
    """Numéro WhatsApp en chiffres seuls (indicatif compris), 8 à 15 chiffres ; '' si invalide."""
    c = re.sub(r"\D", "", str(numero or ""))
    return c if 8 <= len(c) <= 15 else ""


def _date(valeur: Any) -> Optional[date]:
    try:
        return datetime.strptime(str(valeur or "").strip()[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


def _heure(valeur: Any) -> str:
    t = str(valeur or "").strip().lower().replace("h", ":")
    if t.endswith(":"):
        t += "00"
    try:
        return datetime.strptime(t, "%H:%M").strftime("%H:%M")
    except ValueError:
        return HEURE_DEFAUT


def dates_envoi(date_evenement: date, jours_avant: int, chaque_jour: bool) -> List[str]:
    """Jours d'envoi (AAAA-MM-JJ, ordre croissant) : « chaque jour » = de J-N à J inclus ; sinon un seul envoi à J-N."""
    n = max(0, min(JOURS_AVANT_MAX, int(jours_avant)))
    if chaque_jour and n > 0:
        return [(date_evenement - timedelta(days=k)).isoformat() for k in range(n, -1, -1)]
    return [(date_evenement - timedelta(days=n)).isoformat()]


def normaliser(brut: Dict[str, Any]) -> Dict[str, Any]:
    """Champs d'un rappel, SÛRS : numéro, texte, jour de l'événement, nombre de jours avant, « chaque jour », heure, liste des jours d'envoi.
    Ne lève rien : un champ illisible est laissé vide ; `verifier` dit ce qui manque."""
    d = _date(brut.get("rappel_date"))
    try:
        n = int(float(brut.get("rappel_jours_avant") or 0))
    except (TypeError, ValueError):
        n = 0
    n = max(0, min(JOURS_AVANT_MAX, n))
    chaque = brut.get("rappel_chaque_jour") in (True, "true", "True", 1, "1", "oui")
    sortie = {
        "rappel_numero": chiffres(brut.get("rappel_numero")),
        "rappel_texte": re.sub(r"\s+", " ", str(brut.get("rappel_texte") or "")).strip()[:MAX_TEXTE_RAPPEL],
        "rappel_date": d.isoformat() if d else "",
        "rappel_jours_avant": n,
        "rappel_chaque_jour": bool(chaque and n > 0),
        "rappel_heure": _heure(brut.get("rappel_heure")),
    }
    sortie["rappel_dates"] = dates_envoi(d, n, sortie["rappel_chaque_jour"]) if d else []
    return sortie


def verifier(r: Dict[str, Any]) -> None:
    """Lève ValueError (message en français) si le rappel ne peut pas être activé."""
    if not r.get("rappel_numero"):
        raise ValueError("Indiquez le numéro WhatsApp qui recevra le rappel (avec l'indicatif, ex. 22607332313) : la consigne n'a PAS été activée.")
    if len(r.get("rappel_texte") or "") < 5:
        raise ValueError("Écrivez le texte du rappel (5 caractères au moins) : la consigne n'a PAS été activée.")
    if not r.get("rappel_date"):
        raise ValueError("Indiquez le jour de l'événement à rappeler : la consigne n'a PAS été activée.")


def fenetre_activite(r: Dict[str, Any]) -> tuple:
    """(début, fin) de la consigne : premier envoi → fin du dernier jour d'envoi (naïfs UTC, 'AAAA-MM-JJTHH:MM')."""
    jours = r.get("rappel_dates") or []
    if not jours:
        return "", ""
    return f"{jours[0]}T{r.get('rappel_heure') or HEURE_DEFAUT}", f"{jours[-1]}T23:59"


def echeances(c: Dict[str, Any], instant: datetime) -> List[str]:
    """Jours d'envoi DUS maintenant pour cette consigne : heure du jour atteinte, jour pas encore terminé, pas encore envoyé, essais non épuisés."""
    sortie = []
    envoyes = c.get("rappel_envoyes") or {}
    for jour in c.get("rappel_dates") or []:
        etat = envoyes.get(jour) or {}
        if etat.get("etat") == "envoye" or int(etat.get("essais") or 0) >= ESSAIS_MAX:
            continue
        try:
            debut = datetime.strptime(f"{jour}T{c.get('rappel_heure') or HEURE_DEFAUT}", "%Y-%m-%dT%H:%M")
        except ValueError:
            continue
        if debut <= instant < debut.replace(hour=0, minute=0) + timedelta(days=1):
            sortie.append(jour)
    return sortie


def texte_message(c: Dict[str, Any], jour: str) -> str:
    """Texte WhatsApp du rappel : le texte voulu, précédé de « 🔔 Rappel » et du nombre de jours restants."""
    d = _date(c.get("rappel_date"))
    j = _date(jour)
    if d and j:
        reste = (d - j).days
        quand = "aujourd'hui" if reste <= 0 else ("demain" if reste == 1 else f"dans {reste} jours")
        entete = f"🔔 Rappel ({quand}, le {d.strftime('%d/%m/%Y')})"
    else:
        entete = "🔔 Rappel"
    return f"{entete} : {c.get('rappel_texte')}"


async def envoyer_un(c: Dict[str, Any], jour: str, envoyeurs, modele: Dict[str, str]) -> Dict[str, Any]:
    """Envoie UN rappel. `envoyeurs` = (texte, fenetre, modeleur) de consignes_masse.envoyeurs_serveur(). Rend {etat, detail} (jamais d'exception)."""
    envoyeur, fenetre, modeleur = envoyeurs
    tel = c.get("rappel_numero") or ""
    texte = texte_message(c, jour)
    try:
        if await fenetre(tel):
            await envoyeur(tel, texte)
            return {"etat": "envoye", "detail": "texte libre (fenêtre de 24 h ouverte)"}
        if modele.get("nom"):
            await modeleur(tel, modele["nom"], modele.get("langue") or "fr", ["", texte[:900]])
            return {"etat": "envoye", "detail": "modèle Meta (fenêtre de 24 h fermée)"}
        return {"etat": "non_envoye", "detail": "fenêtre de 24 h fermée et aucun modèle Meta activé : écrivez un message à Liluvine depuis ce numéro, ou activez le modèle (Paramètres)"}
    except Exception as exc:  # noqa: BLE001 — l'échec est noté, jamais propagé
        return {"etat": "echec", "detail": str(exc)[:200]}


async def traiter_echeances(db, envoyeurs, instant: Optional[datetime] = None, lire_modele: Optional[Callable[[Any], Awaitable[Dict[str, str]]]] = None) -> int:
    """UN passage : envoie les rappels dus et range le résultat date par date. Rend le nombre de rappels traités. Ne lève jamais d'exception."""
    import consignes_liluvine as cl
    instant = instant or cl.maintenant()
    nb = 0
    try:
        toutes = await cl.charger(db)
        dus = [(c, jour) for c in toutes if c.get("nature") == "rappel" and c.get("statut") == "active" for jour in echeances(c, instant)]
        if not dus:
            return 0
        if lire_modele is None:
            import consignes_masse as cm
            lire_modele = cm.lire_modele
        modele = await lire_modele(db)
        for c, jour in dus:
            etat = (c.setdefault("rappel_envoyes", {}).get(jour) or {})
            # on note « en cours » AVANT d'envoyer : un second passage ne peut pas doubler l'envoi
            c["rappel_envoyes"][jour] = {"etat": "en_cours", "essais": int(etat.get("essais") or 0) + 1, "le": instant.isoformat(timespec="minutes")}
            await cl._enregistrer(db, toutes)
            res = await envoyer_un(c, jour, envoyeurs, modele)
            c["rappel_envoyes"][jour] = {**c["rappel_envoyes"][jour], **res, "le": instant.isoformat(timespec="minutes")}
            await cl._enregistrer(db, toutes)
            nb += 1
    except Exception:  # noqa: BLE001
        logger.warning("[consignes_rappels] passage interrompu", exc_info=True)
    return nb


async def boucle(db, is_preview_env: Callable[[], bool] = lambda: False, pause: int = PAUSE_BOUCLE_S) -> None:
    """Tâche de fond (règle 7 : jamais dans une requête de page). Jamais dans la preview (sa base est une copie de la production)."""
    if is_preview_env():
        return
    import consignes_masse as cm
    envoyeurs = cm.envoyeurs_serveur()
    while True:
        try:
            await traiter_echeances(db, envoyeurs)
        except Exception:  # noqa: BLE001
            logger.warning("[consignes_rappels] erreur de passage", exc_info=True)
        await asyncio.sleep(pause)
