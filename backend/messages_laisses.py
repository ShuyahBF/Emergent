# messages_laisses.py — MESSAGES LAISSÉS PAR LES CONTACTS PENDANT UNE CONSIGNE (lot 546, demande du propriétaire du 12/12/2026).
#
# Contexte : une consigne « week-end » dit au contact « laissez un message, je le remettrai lundi ». Ce message n'était que dans la conversation WhatsApp.
# Maintenant, chaque message laissé (le contact répond APRÈS avoir reçu le texte de la consigne) est :
#   1) enregistré dans la collection `consignes_messages_laisses` (liste consultable dans Paramètres → « Consignes à Liluvine ») avec un statut « à traiter » / « traité » ;
#   2) inscrit dans un agenda Google (par défaut sup.alphasofti@gmail.com, PARAMÉTRABLE, désactivable), à l'heure de reprise de la consigne.
# Règle 7 : l'inscription dans l'agenda part en ARRIÈRE-PLAN (jamais dans la requête du message). Rien de secret n'est écrit dans le journal.
from __future__ import annotations

import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Awaitable, Callable, Dict, List, Optional

COLLECTION = "consignes_messages_laisses"
ID_REGLAGES = "liluvine_messages_laisses_reglages"      # fiche de `settings`
CALENDRIER_DEFAUT = "sup.alphasofti@gmail.com"
MAX_MESSAGE = 1000
MAX_LISTE = 300
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def maintenant_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")


def valider_calendrier(valeur: Any) -> str:
    """Adresse du calendrier Google (l'e-mail du compte, ou l'identifiant d'un calendrier partagé). ValueError si elle n'a pas la forme d'une adresse."""
    v = str(valeur or "").strip().lower()
    if not _EMAIL.match(v) or len(v) > 200:
        raise ValueError("Saisissez l'adresse du calendrier Google (exemple : sup.alphasofti@gmail.com)")
    return v


async def lire_reglages(db) -> Dict[str, Any]:
    fiche = await db.settings.find_one({"_id": ID_REGLAGES}) or {}
    return {"agenda_actif": bool(fiche.get("agenda_actif", True)), "calendrier": fiche.get("calendrier") or CALENDRIER_DEFAUT}


async def ecrire_reglages(db, agenda_actif: bool, calendrier: str) -> Dict[str, Any]:
    cal = valider_calendrier(calendrier)
    await db.settings.update_one({"_id": ID_REGLAGES}, {"$set": {"agenda_actif": bool(agenda_actif), "calendrier": cal}}, upsert=True)
    return {"agenda_actif": bool(agenda_actif), "calendrier": cal}


def evenement(doc: Dict[str, Any], reprise: Optional[datetime], instant: Optional[datetime] = None) -> Dict[str, str]:
    """Événement d'agenda d'un message laissé : à l'heure de REPRISE de la consigne (sa fin) si elle est à venir, sinon demain 08:00 (UTC = heure du Burkina Faso). 30 minutes."""
    instant = instant or datetime.now(timezone.utc).replace(tzinfo=None)
    debut = reprise if reprise and reprise > instant else (instant + timedelta(days=1)).replace(hour=8, minute=0, second=0, microsecond=0)
    nom = doc.get("nom") or "Contact inconnu"
    tel = f"+{doc.get('telephone')}" if doc.get("telephone") else "numéro inconnu"
    return {
        "titre": f"📩 Message laissé — {nom}"[:120],
        "description": (f"Message laissé à Liluvine pendant une consigne (reçu le {str(doc.get('cree_le') or '')[:16].replace('T', ' ')} UTC).\n"
                        f"Contact : {nom} ({tel})\n\n« {str(doc.get('message') or '')[:MAX_MESSAGE]} »\n\n"
                        "À remettre au responsable ou à l'équipe, puis marquer « traité » dans SAWALI (Paramètres → Consignes à Liluvine → Messages laissés)."),
        "debut": debut.strftime("%Y-%m-%dT%H:%M:%S"),
        "fin": (debut + timedelta(minutes=30)).strftime("%Y-%m-%dT%H:%M:%S"),
    }


async def enregistrer(db, *, session_id: str, tenant: str, telephone: str, nom: str, message: str, consigne_id: str = "") -> Dict[str, Any]:
    """Range un message laissé (statut « à traiter », agenda « en attente »). Ne lève pas d'exception pour un message vide : il est simplement ignoré (None)."""
    texte = re.sub(r"[ \t]+", " ", str(message or "")).strip()[:MAX_MESSAGE]
    if not texte:
        return {}
    doc = {"id": uuid.uuid4().hex[:12], "cree_le": maintenant_iso(), "session_id": str(session_id)[:200], "tenant": str(tenant or "")[:80],
           "telephone": re.sub(r"\D", "", str(telephone or ""))[:20], "nom": str(nom or "").strip()[:120], "message": texte, "consigne_id": str(consigne_id or "")[:40],
           "statut": "a_traiter", "agenda": {"etat": "en_attente"}}
    await db[COLLECTION].insert_one(dict(doc))
    try:                                                        # index des filtres fréquents (règle 7) ; sans conséquence s'il existe déjà
        await db[COLLECTION].create_index("cree_le")
        await db[COLLECTION].create_index("statut")
    except Exception:  # noqa: BLE001
        pass
    return doc


def evenement_groupe(docs: List[Dict[str, Any]], reprise: Optional[datetime], instant: Optional[datetime] = None) -> Dict[str, str]:
    """Lot 553 — UN événement par contact : tous ses messages laissés (du plus ancien au plus récent) dans la description. Même créneau que `evenement`."""
    docs = sorted(docs, key=lambda d: str(d.get("cree_le") or ""))
    base = evenement(docs[-1], reprise, instant)
    nom = docs[-1].get("nom") or "Contact inconnu"
    tel = f"+{docs[-1].get('telephone')}" if docs[-1].get("telephone") else "numéro inconnu"
    lignes = [f"• {str(d.get('cree_le') or '')[:16].replace('T', ' ')} UTC : « {str(d.get('message') or '')[:MAX_MESSAGE]} »" for d in docs]
    base["titre"] = (f"📩 Message laissé — {nom}" if len(docs) == 1 else f"📩 {len(docs)} messages laissés — {nom}")[:120]
    base["description"] = (f"Messages laissés à Liluvine pendant une consigne.\nContact : {nom} ({tel})\n\n" + "\n".join(lignes) +
                           "\n\nÀ remettre au responsable ou à l'équipe, puis marquer « traité » dans SAWALI (Consignes à Liluvine → messages laissés).")
    return base


async def vers_agenda(db, doc: Dict[str, Any], reprise: Optional[datetime],
                      creer: Callable[..., Awaitable[Optional[str]]],
                      modifier: Optional[Callable[..., Awaitable[bool]]] = None) -> Dict[str, Any]:
    """Inscrit le message dans l'agenda choisi (réglages) et note le résultat dans la fiche. `creer(summary, description, start_iso, end_iso, calendar_id=…)` rend l'id de l'événement ou None.
    Lot 553 : UN SEUL événement par contact et par consigne. Si ce contact a déjà un événement (même consigne, même calendrier), il est MIS À JOUR (`modifier(id, summary, description, calendar_id=…)`
    rend vrai/faux) avec tous ses messages ; événement introuvable ou refusé : on en crée un nouveau (jamais de message sans trace dans l'agenda)."""
    reglages = await lire_reglages(db)
    if not reglages["agenda_actif"]:
        etat = {"etat": "desactive"}
    else:
        cal = reglages["calendrier"]
        existant = None
        tous: List[Dict[str, Any]] = [doc]
        try:
            if modifier is not None and doc.get("telephone"):
                freres = await db[COLLECTION].find({"telephone": doc.get("telephone"), "consigne_id": doc.get("consigne_id") or "", "id": {"$ne": doc["id"]}}, {"_id": 0}).to_list(200)
                tous = freres + [doc]
                existant = next((f for f in sorted(freres, key=lambda d: str(d.get("cree_le") or ""), reverse=True)
                                 if (f.get("agenda") or {}).get("etat") == "ok" and (f.get("agenda") or {}).get("evenement") and (f.get("agenda") or {}).get("calendrier") == cal), None)
        except Exception:  # noqa: BLE001 — au pire, un événement séparé comme avant
            existant, tous = None, [doc]
        ev = evenement_groupe(tous, reprise)
        etat = None
        try:
            if existant is not None:
                ident = existant["agenda"]["evenement"]
                if await modifier(ident, ev["titre"], ev["description"], calendar_id=cal):
                    etat = {"etat": "ok", "calendrier": cal, "evenement": ident, "le": existant["agenda"].get("le") or ev["debut"], "groupe": True}
            if etat is None:
                ident = await creer(ev["titre"], ev["description"], ev["debut"], ev["fin"], calendar_id=cal)
                etat = {"etat": "ok", "calendrier": cal, "evenement": ident, "le": ev["debut"]} if ident else \
                       {"etat": "echec", "calendrier": cal, "erreur": "Google Agenda n'a pas créé l'événement (compte non relié, ou calendrier non accessible)"}
        except Exception as exc:  # noqa: BLE001
            etat = {"etat": "echec", "calendrier": cal, "erreur": str(exc)[:160]}
    await db[COLLECTION].update_one({"id": doc["id"]}, {"$set": {"agenda": etat}})
    return etat


async def lister(db, limite: int = MAX_LISTE, consigne_id: str = "") -> List[Dict[str, Any]]:
    """Messages laissés, du plus récent au plus ancien ; `consigne_id` limite la liste à ceux d'UNE consigne (lot 547 : suivi sous le tableau des consignes)."""
    filtre = {"consigne_id": str(consigne_id)} if consigne_id else {}
    docs = await db[COLLECTION].find(filtre, {"_id": 0}).sort("cree_le", -1).limit(max(1, min(limite, MAX_LISTE))).to_list(MAX_LISTE)
    return docs


async def marquer(db, identifiant: str, traite: bool, par: str) -> Optional[Dict[str, Any]]:
    """« Traité » (message remis) ou de nouveau « à traiter » ; None si le message n'existe pas."""
    champs = {"statut": "traite", "traite_le": maintenant_iso(), "traite_par": str(par or "")[:120]} if traite else {"statut": "a_traiter", "traite_le": "", "traite_par": ""}
    r = await db[COLLECTION].update_one({"id": identifiant}, {"$set": champs})
    if not r.matched_count:
        return None
    return await db[COLLECTION].find_one({"id": identifiant}, {"_id": 0})


DELAI_SANS_NOUVELLE_REPONSE_MIN = 10


async def recent(db, session_id: str, minutes: int = DELAI_SANS_NOUVELLE_REPONSE_MIN) -> bool:
    """Un message a-t-il déjà été laissé (et donc remercié) dans cette conversation depuis `minutes` minutes ? Sert à ne pas remercier trois fois de suite un contact
    qui écrit plusieurs messages à la suite : ils sont tous enregistrés, un seul remerciement est envoyé."""
    depuis = (datetime.now(timezone.utc) - timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M:%S")
    return bool(await db[COLLECTION].find_one({"session_id": str(session_id), "cree_le": {"$gte": depuis}}, {"_id": 1}))


async def annoter_clients(db, messages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Lot 558 — ajoute à chaque message le NOM du client lié au contact (`client_lie`), quand le numéro retrouve une fiche de contact rattachée à un client.
    Règle 7 : lectures en BLOC (contacts des comptes concernés, puis comptes clients), jamais une lecture par message. Rien n'est inventé : sans fiche ou sans
    rattachement, `client_lie` reste vide. Le rapprochement se fait sur les 8 derniers chiffres du numéro."""
    def suffixe(valeur: Any) -> str:
        c = re.sub(r"\D", "", str(valeur or ""))
        return c[-8:] if len(c) >= 8 else ""

    tenants = sorted({str(m.get("tenant") or "") for m in messages if m.get("telephone")} - {""})
    voulus = {suffixe(m.get("telephone")) for m in messages} - {""}
    if not messages or not voulus:
        return messages
    # contacts des comptes concernés (fiches du carnet), triés par numéro
    filtre: Dict[str, Any] = {"client_id": {"$in": tenants}} if tenants else {}
    contacts = await db.directory_contacts.find(filtre, {"_id": 0, "client_id": 1, "linked_client_id": 1, "whatsapp": 1, "phone": 1, "company": 1}).to_list(5000) if tenants else []
    par_tel: Dict[str, Dict[str, Any]] = {}
    for c in contacts:
        for cle in (suffixe(c.get("whatsapp")), suffixe(c.get("phone"))):
            if cle in voulus and (cle not in par_tel or (c.get("linked_client_id") and not par_tel[cle].get("linked_client_id"))):
                par_tel[cle] = c
    ids = {c.get("linked_client_id") for c in par_tel.values() if c.get("linked_client_id")}
    comptes: Dict[str, str] = {}
    if ids:
        async for u in db.users.find({"id": {"$in": list(ids)}}, {"_id": 0, "id": 1, "company": 1, "full_name": 1, "email": 1}):
            comptes[u["id"]] = (u.get("company") or u.get("full_name") or u.get("email") or "").strip()
    for m in messages:
        c = par_tel.get(suffixe(m.get("telephone")))
        m["client_lie"] = (comptes.get(c.get("linked_client_id")) or str(c.get("company") or "").strip()) if c else ""
    return messages
