# tickets_attente.py — NUMÉROS DE TICKET D'ATTENTE donnés par Liluvine sur WhatsApp (lot 567) et PENDANT UN APPEL (lot 568).
#
# Quand une consigne active contient la chaîne « @ticket », Liluvine peut donner un numéro de ticket d'attente dans sa réponse WhatsApp :
#   1. l'IA écrit exactement « @ticket » là où le numéro doit apparaître (elle n'invente jamais de numéro) ;
#   2. juste avant l'envoi, le serveur remplace « @ticket » par un VRAI numéro, par exemple « #LLV-SAWALI-202603 ».
#
# Forme du numéro : #LLV-<CODE>-<AAAA><compteur>
#   - <CODE>     : code du client (tenant) dont la ligne a reçu le message ; « SAWALI » pour la plateforme elle-même ;
#   - <AAAA>     : année en cours ; le compteur repart de zéro chaque année ;
#   - <compteur> : avance d'un PAS ALÉATOIRE (1 à 9) à chaque ticket, deux chiffres au moins : 202603, puis 202607, puis 202612…
#                  Le numéro ne révèle donc pas combien de personnes attendent.
# Un même contact garde SON ticket toute la journée : s'il réécrit, Liluvine lui redonne le même numéro (pas un nouveau à chaque message).
#
# Stockage : compteur dans `counters` (comme les numéros de formulaires), ticket du jour dans la fiche du contact de `liluvine_wa_autoreply_state`.
# Aucune nouvelle collection. Heures en UTC = heure du Burkina Faso.
from __future__ import annotations

import re
import secrets
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional

MARQUEUR = re.compile(r"@ticket\b", re.IGNORECASE)      # la chaîne à écrire dans la consigne (et que l'IA recopie)
CODE_PLATEFORME = "SAWALI"
PAS_MAX = 9                                             # pas aléatoire : de 1 à 9

# Ajouté aux instructions de Liluvine (WhatsApp seulement) quand une consigne active contient « @ticket »
INSTRUCTION_WHATSAPP = ("\n\n[TICKET D'ATTENTE — une consigne ci-dessus contient « @ticket ». Là où le numéro de ticket doit apparaître dans ta réponse, écris EXACTEMENT "
                        "@ticket (sans rien changer) : le système le remplacera par le vrai numéro avant l'envoi. N'invente JAMAIS de numéro de ticket et n'explique pas ce mécanisme.]")


def demande_ticket(texte: Any) -> bool:
    """Vrai si le texte (bloc des consignes, ou réponse de l'IA) contient « @ticket »."""
    return bool(MARQUEUR.search(str(texte or "")))


def code_client(client: Optional[Dict[str, Any]]) -> str:
    """Code qui figure dans le numéro : code du client, sinon début de sa raison sociale ; « SAWALI » pour la plateforme ou sans fiche."""
    c = client or {}
    if not c or c.get("role") == "admin":
        return CODE_PLATEFORME
    brut = c.get("client_code") or c.get("company") or c.get("full_name") or ""
    # lettres et chiffres seulement, en majuscules, 12 caractères au plus (le code est lu à voix haute ou recopié par le client)
    code = re.sub(r"[^A-Za-z0-9]", "", str(brut)).upper()[:12]
    return code or CODE_PLATEFORME


def pas_aleatoire() -> int:
    """Pas d'avance du compteur : un entier de 1 à 9, tiré au hasard."""
    return secrets.randbelow(PAS_MAX) + 1


def former_numero(code: str, annee: int, compteur: int) -> str:
    """« #LLV-SAWALI-202603 » : année puis compteur sur deux chiffres au moins."""
    return f"#LLV-{code}-{annee}{compteur:02d}"


async def prochain_numero(db, code: str, instant: Optional[datetime] = None, pas: Optional[Callable[[], int]] = None) -> str:
    """Numéro suivant pour ce code : le compteur de l'année avance d'un pas aléatoire, en UNE opération (deux messages simultanés n'ont jamais le même numéro)."""
    instant = instant or datetime.utcnow()
    avance = max(1, int((pas or pas_aleatoire)()))
    res = await db.counters.find_one_and_update({"_id": f"ticket_attente_{code}_{instant.year}"}, {"$inc": {"value": avance}},
                                                upsert=True, return_document=True)
    return former_numero(code, instant.year, int((res or {}).get("value") or avance))


async def ticket_du_contact(db, phone_digits: str, scope_uid: Optional[str] = "", instant: Optional[datetime] = None,
                            pas: Optional[Callable[[], int]] = None, canal: str = "message") -> str:
    """Ticket de ce contact pour AUJOURD'HUI : celui déjà donné dans la journée (même client), sinon un nouveau numéro, noté dans sa fiche."""
    instant = instant or datetime.utcnow()
    jour = instant.strftime("%Y-%m-%d")
    client = await db.users.find_one({"id": scope_uid}, {"_id": 0, "role": 1, "client_code": 1, "company": 1, "full_name": 1}) if scope_uid else None
    code = code_client(client)
    etat = await db.liluvine_wa_autoreply_state.find_one({"phone_digits": phone_digits}, {"_id": 0, "ticket_attente": 1}) or {}
    deja = etat.get("ticket_attente") or {}
    if deja.get("jour") == jour and deja.get("code") == code and deja.get("numero"):
        return deja["numero"]
    numero = await prochain_numero(db, code, instant, pas)
    await db.liluvine_wa_autoreply_state.update_one(
        {"phone_digits": phone_digits},
        {"$set": {"phone_digits": phone_digits, "ticket_attente": {"numero": numero, "jour": jour, "code": code, "donne_le": instant.strftime("%Y-%m-%dT%H:%M:%S")}}},
        upsert=True)
    await garder(db, numero, code, phone_digits, scope_uid or "", canal, instant)
    return numero


async def garder(db, numero: str, code: str, telephone: str, client_id: str, canal: str, instant: datetime) -> None:
    """Lot 632 — chaque ticket délivré est gardé (liste « qui attend »). Une panne ici ne retire jamais le numéro au contact."""
    try:
        await db.tickets_attente.insert_one({"id": secrets.token_hex(12), "numero": numero, "code": code, "telephone": telephone,
                                             "client_id": client_id, "canal": canal, "donne_le": instant.strftime("%Y-%m-%dT%H:%M:%S"), "rappele": False})
    except Exception:  # noqa: BLE001
        pass


def appliquer(messages: List[str], numero: str) -> List[str]:
    """Remplace « @ticket » par le numéro dans chaque message (le même numéro partout)."""
    return [MARQUEUR.sub(numero, str(m)) for m in messages]


def retirer(messages: List[str]) -> List[str]:
    """Sans numéro disponible (erreur du serveur) : « @ticket » est retiré, il n'est JAMAIS envoyé tel quel au contact."""
    return [re.sub(r"[ \t]{2,}", " ", MARQUEUR.sub("", str(m))).strip() or str(m) for m in messages]


async def remplacer_dans_reponse(db, messages: List[str], bloc_consignes: str, phone_digits: str, scope_uid: Optional[str] = "") -> List[str]:
    """Point d'entrée de la réponse WhatsApp. Ne change rien si l'IA n'a pas écrit « @ticket ».
    Un numéro n'est délivré que si une consigne ACTIVE contient « @ticket » ; sinon le marqueur est simplement retiré. Ne lève jamais d'exception."""
    if not any(demande_ticket(m) for m in messages):
        return messages
    if not demande_ticket(bloc_consignes):
        return retirer(messages)
    try:
        return appliquer(messages, await ticket_du_contact(db, phone_digits, scope_uid))
    except Exception:  # noqa: BLE001 — la réponse part quand même, sans numéro
        return retirer(messages)


# =====================================================================================
# Lot 568 — le même ticket PENDANT UN APPEL décroché par Liluvine
# =====================================================================================
# Au téléphone, l'IA écrit aussi « @ticket » ; le serveur met le vrai numéro, Liluvine ne DIT que le nombre qui suit l'année (« 3 » pour #LLV-SAWALI-202603, lot 569),
# et le texte complet, avec le numéro ENTIER, est ÉCRIT à l'appelant par WhatsApp pendant l'appel (un numéro entendu se note mal). Le contact garde le même ticket que par message, toute la journée.

INSTRUCTION_APPEL = ("\n\n[TICKET D'ATTENTE — une consigne ci-dessus contient « @ticket ». Là où le numéro de ticket doit être dit, écris EXACTEMENT @ticket "
                     "(sans rien changer) : le système dira le vrai numéro à ta place et l'enverra aussi par écrit sur WhatsApp. N'invente JAMAIS de numéro de ticket.]")

# Un numéro de ticket dans un texte (le « # » peut avoir été retiré par le nettoyage pour la voix)
NUMERO = re.compile(r"#?LLV-([A-Z0-9]{1,12})-(\d{4})(\d{2,})")


def forme_orale(code: str, annee: str, compteur: str) -> str:
    """Lot 569 — au téléphone, Liluvine ne dit que le NOMBRE qui suit l'année (« #LLV-SAWALI-202603 » → « 3 », « …2026104 » → « 104 ») :
    le numéro entier était trop long à écouter. Le numéro ENTIER part par écrit sur WhatsApp (ecrire_a_l_appelant)."""
    return str(int(compteur))


def pour_la_voix(texte: str) -> str:
    """Remplace chaque numéro de ticket du texte par sa forme orale (le texte ÉCRIT de la transcription, lui, garde le numéro entier)."""
    return NUMERO.sub(lambda m: forme_orale(m.group(1), m.group(2), m.group(3)), str(texte or ""))


def message_ecrit(numero: str, texte: str = "") -> str:
    """Message WhatsApp envoyé à l'appelant pendant l'appel : le TEXTE COMPLET de ce que Liluvine vient de dire, avec le numéro de ticket EN ENTIER
    (lot 569 : l'appelant peut ne pas avoir compris la réponse vocale). Sans texte : une phrase simple qui porte le numéro."""
    texte = re.sub(r"\s+", " ", str(texte or "")).strip()
    if texte and numero in texte:
        return f"🎫 {texte}"
    return f"🎫 Votre numéro de ticket d'attente : {numero}\nGardez-le : il vous sera demandé quand nous vous rappellerons. — Liluvine"


async def remplacer_dans_appel(db, reponse: str, prompt: str, call_id: str) -> str:
    """Point d'entrée de la réponse PARLÉE. Ne change rien si l'IA n'a pas écrit « @ticket ».
    Un numéro n'est délivré que si le prompt de l'appel porte INSTRUCTION_APPEL (= une consigne active contient « @ticket ») ; sinon le marqueur est retiré.
    Le numéro délivré est noté sur l'appel (`wa_appels.ticket_attente`). Ne lève jamais d'exception."""
    if not demande_ticket(reponse):
        return reponse
    if INSTRUCTION_APPEL not in (prompt or ""):
        return retirer([reponse])[0]
    try:
        appel = await db.wa_appels.find_one({"id": call_id}, {"_id": 0, "telephone": 1, "client_id": 1}) or {}
        tel = re.sub(r"\D", "", str(appel.get("telephone") or ""))
        if not tel:
            return retirer([reponse])[0]
        numero = await ticket_du_contact(db, tel, appel.get("client_id") or "", canal="appel")
        dit = appliquer([reponse], numero)[0]
        # le texte complet de la réponse est gardé sur l'appel : il est écrit à l'appelant par WhatsApp (ecrire_a_l_appelant)
        await db.wa_appels.update_one({"id": call_id}, {"$set": {"ticket_attente": numero, "ticket_attente_texte": dit[:1000]}})
        return dit
    except Exception:  # noqa: BLE001 — l'appel continue, sans numéro
        return retirer([reponse])[0]


async def ecrire_a_l_appelant(db, call_id: str, envoyeur=None) -> str:
    """Dès que le ticket est dit (lot 569 ; filet de sécurité à la fin de l'appel) : écrit à l'appelant, par WhatsApp, le texte complet avec le numéro entier. `envoyeur(tel, texte)` injectable pour les tests.
    Le résultat est noté sur l'appel (`ticket_attente_envoi` : envoye / echec / bloque). Ne lève jamais d'exception. Rend l'état ("" = aucun ticket)."""
    etat = ""
    try:
        appel = await db.wa_appels.find_one({"id": call_id}, {"_id": 0, "telephone": 1, "ticket_attente": 1, "ticket_attente_texte": 1, "ticket_attente_envoi": 1}) or {}
        if appel.get("ticket_attente_envoi") == "envoye":      # un seul message écrit par appel, même si Liluvine redit le ticket
            return "envoye"
        tel, numero = re.sub(r"\D", "", str(appel.get("telephone") or "")), appel.get("ticket_attente")
        if not tel or not numero:
            return ""
        if envoyeur is None:
            import consignes_masse as cm
            envoyeur = cm.envoyeurs_serveur()[0]               # même envoi que les consignes ; la liste noire WhatsApp est respectée
        retour = await envoyeur(tel, message_ecrit(numero, appel.get("ticket_attente_texte") or ""))
        if isinstance(retour, dict) and retour.get("bloque"):
            etat = "bloque"
        elif isinstance(retour, dict) and retour.get("ok") is False:
            etat = "echec"
        else:
            etat = "envoye"
    except Exception:  # noqa: BLE001 — ex. fenêtre de 24 h fermée chez Meta : noté, jamais propagé
        etat = "echec"
    try:
        await db.wa_appels.update_one({"id": call_id}, {"$set": {"ticket_attente_envoi": etat}})
    except Exception:  # noqa: BLE001
        pass
    return etat
