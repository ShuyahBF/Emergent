"""historique_distant.py — HISTORIQUE DES DOCUMENTS DE CAISSE À DISTANCE (lot 683, propriétaire 30/12/2026).

Un numéro AUTORISÉ (réglé par l'administrateur : numéro WhatsApp, identité, e-mail, actif, date d'expiration, CLINIQUES permises,
avec ou sans détails) demande l'historique d'une période. La demande attend dans une file ; le service Windows Loois d'un poste
de la clinique la prend, fait produire le fichier par Loois et le renvoie. SAWALI le remet par WhatsApp (et par e-mail).

Par WhatsApp : « historique PHL 01/12/2026 30/12/2026 [0|1|2] [pdf|excel] [sans détails] »
  0 = toutes les pièces (défaut), 1 = reçus de caisse, 2 = factures d'hospitalisation ; format par défaut : excel.

Règles PURES ici (testées sans base) ; les routes sont dans routes/historique_distant.py.
"""
from __future__ import annotations

import asyncio
import re
import unicodedata
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

MAX_AUTORISES = 100
PERIODE_JOURS_MAX = 366
ATTENTE_MIN = 15              # une demande que personne ne prend expire
PRODUCTION_MIN = 20           # une demande prise sans réponse expire
CONSERVATION_H = 24           # le fichier est effacé après 24 h
DEMANDES_PAR_HEURE = 10       # par demandeur
PAR_JOUR_DEFAUT = 2           # lot 688 : demandes à distance acceptées par jour et par numéro autorisé (réglable)
ECART_H_DEFAUT = 6            # lot 688 : heures au moins entre deux demandes d'un même numéro (réglable ; 0 = sans écart)
PAR_JOUR_MAX = 50
ECART_H_MAX = 24
_verrou_quota = asyncio.Lock()      # deux messages arrivés ensemble ne passent pas tous les deux la limite
TAILLE_MAX = 14 * 1024 * 1024
TYPES = {0: "Toutes les pièces", 1: "Reçus de caisse", 2: "Factures d'hospitalisation"}
MOTIF_CLIENT = re.compile(r"[A-Z0-9_-]{1,20}")


def maintenant() -> datetime:
    return datetime.now(timezone.utc)


def cle_numero(valeur: Any) -> str:
    """Les 8 derniers chiffres reconnaissent un numéro, avec ou sans indicatif."""
    c = "".join(x for x in str(valeur or "") if x.isdigit())
    return c[-8:] if len(c) >= 8 else ""


def nettoyer_autorise(e: Dict[str, Any]) -> Dict[str, Any]:
    """Fiche d'un numéro autorisé ; lève ValueError si elle est incomplète. Au moins UNE clinique : jamais « toutes »."""
    cle = cle_numero(e.get("numero"))
    if not cle:
        raise ValueError("Numéro WhatsApp incomplet (8 chiffres au moins).")
    identite = " ".join(str(e.get("identite") or "").split())[:120]
    if not identite:
        raise ValueError("Saisissez l'identité de la personne.")
    email = str(e.get("email") or "").strip()[:160]
    if email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise ValueError("Adresse e-mail invalide.")
    brut = e.get("clients")
    morceaux = brut if isinstance(brut, list) else re.split(r"[,; ]+", str(brut or ""))
    clients = sorted({str(c).strip().upper() for c in morceaux if MOTIF_CLIENT.fullmatch(str(c).strip().upper())})
    if not clients:
        raise ValueError("Indiquez au moins une clinique permise (ex. PHL).")
    expire = str(e.get("expire") or "").strip()[:10]
    if expire:
        date.fromisoformat(expire)          # ValueError si la date est fausse
    try:
        par_jour = int(e.get("par_jour") if e.get("par_jour") not in (None, "") else PAR_JOUR_DEFAUT)
        ecart_h = int(e.get("ecart_h") if e.get("ecart_h") not in (None, "") else ECART_H_DEFAUT)
    except (TypeError, ValueError):
        raise ValueError("Demandes par jour et écart en heures : des nombres entiers.") from None
    if not 1 <= par_jour <= PAR_JOUR_MAX or not 0 <= ecart_h <= ECART_H_MAX:
        raise ValueError(f"Demandes par jour : 1 à {PAR_JOUR_MAX} ; écart : 0 à {ECART_H_MAX} heures.")
    return {"cle": cle, "par_jour": par_jour, "ecart_h": ecart_h, "numero": re.sub(r"[^\d+ ]", "", str(e.get("numero") or ""))[:30], "identite": identite, "email": email,
            "clients": clients, "actif": bool(e.get("actif", True)), "expire": expire, "avec_details": bool(e.get("avec_details", False))}


def valide(autorise: Optional[Dict[str, Any]], jour: date) -> bool:
    """Actif et non expiré (le jour d'expiration est encore permis)."""
    if not autorise or not autorise.get("actif"):
        return False
    return not autorise.get("expire") or jour.isoformat() <= autorise["expire"]


def _sans_accents(texte: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", texte) if unicodedata.category(c) != "Mn").lower()


def _date_saisie(texte: str) -> Optional[date]:
    for forme in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(texte, forme).date()
        except ValueError:
            continue
    return None


def est_commande(texte: str) -> bool:
    return _sans_accents(str(texte or "").strip()).split(" ")[0] == "historique"


AIDE = ("Écrivez : historique <clinique> <date début> <date fin> [0, 1 ou 2] [pdf ou excel] [sans détails]\n"
        "Exemple : historique PHL 01/12/2026 30/12/2026 2 pdf\n0 = toutes les pièces, 1 = reçus de caisse, 2 = factures d'hospitalisation.")


def analyser(texte: str) -> Optional[Dict[str, Any]]:
    """Commande WhatsApp → {client, debut, fin, type, format, details(None = selon la fiche)} ; None si elle est mal écrite."""
    mots = [m for m in re.split(r"[\s,;]+", _sans_accents(str(texte or "").strip())) if m]
    if len(mots) < 4 or mots[0] != "historique":
        return None
    client = re.sub(r"^/docx?=", "", mots[1]).upper()
    debut, fin = _date_saisie(mots[2]), _date_saisie(mots[3])
    if not MOTIF_CLIENT.fullmatch(client) or not debut or not fin:
        return None
    r: Dict[str, Any] = {"client": client, "debut": debut.isoformat(), "fin": fin.isoformat(), "type": 0, "format": "excel", "details": None}
    reste = mots[4:]
    i = 0
    while i < len(reste):
        m = reste[i]
        if m in ("0", "1", "2"):
            r["type"] = int(m)
        elif m in ("pdf", "excel"):
            r["format"] = m
        elif m in ("sans", "avec") and i + 1 < len(reste) and reste[i + 1].startswith("detail"):
            r["details"] = m == "avec"
            i += 1
        else:
            return None
        i += 1
    return r


def nouvelle_demande(d: Dict[str, Any], *, origine: str, demandeur: str, numero: str = "", email: str = "") -> Dict[str, Any]:
    """Demande contrôlée, prête à être gardée ; lève ValueError (message montrable) sinon."""
    client = str(d.get("client") or "").strip().upper()
    if not MOTIF_CLIENT.fullmatch(client):
        raise ValueError("Clinique invalide.")
    try:
        debut, fin = date.fromisoformat(str(d.get("debut"))), date.fromisoformat(str(d.get("fin")))
    except ValueError:
        raise ValueError("Dates invalides.") from None
    if fin < debut or (fin - debut).days >= PERIODE_JOURS_MAX:
        raise ValueError(f"La période va d'une date de début à une date de fin, {PERIODE_JOURS_MAX} jours au plus.")
    try:
        nature = int(d.get("type") or 0)
    except (TypeError, ValueError):
        raise ValueError("Type de pièce : 0, 1 ou 2.") from None
    if nature not in TYPES:
        raise ValueError("Type de pièce : 0, 1 ou 2.")
    forme = str(d.get("format") or "excel").lower()
    if forme not in ("pdf", "excel"):
        raise ValueError("Format : pdf ou excel.")
    instant = maintenant()
    return {"id": uuid.uuid4().hex, "client": client, "debut": debut.isoformat(), "fin": fin.isoformat(), "type": nature, "format": forme,
            "details": bool(d.get("details")), "origine": origine, "demandeur": demandeur, "numero": numero, "email": email,
            "etat": "attente", "cree_le": instant.isoformat(), "efface_le": instant + timedelta(hours=CONSERVATION_H)}


def nom_fichier(d: Dict[str, Any]) -> str:
    return f"Historique_{d['client']}_{d['debut'].replace('-', '')}_{d['fin'].replace('-', '')}_{d['type']}.{'pdf' if d['format'] == 'pdf' else 'xlsx'}"


def resume(d: Dict[str, Any]) -> str:
    jour = lambda t: datetime.fromisoformat(t).strftime("%d/%m/%Y")
    return (f"{d['client']} du {jour(d['debut'])} au {jour(d['fin'])}, {TYPES[d['type']].lower()}, "
            f"{d['format'].upper() if d['format'] == 'pdf' else 'Excel'}, {'avec' if d['details'] else 'sans'} détails")


def perimee(d: Dict[str, Any], instant: datetime) -> Optional[str]:
    """Motif d'expiration d'une demande, None si elle reste valable."""
    if d.get("etat") == "attente" and instant - datetime.fromisoformat(d["cree_le"]) > timedelta(minutes=ATTENTE_MIN):
        return "Aucun poste de la clinique n'a pris la demande (allumé et Loois à jour ?)."
    if d.get("etat") == "prise" and instant - datetime.fromisoformat(d["prise_le"]) > timedelta(minutes=PRODUCTION_MIN):
        return "Le poste n'a pas renvoyé le fichier."
    return None


async def autorise_du_numero(db, numero: Any) -> Optional[Dict[str, Any]]:
    cle = cle_numero(numero)
    if not cle:
        return None
    fiche, bloque = await asyncio.gather(db["histo_autorises"].find_one({"cle": cle}, {"_id": 0}), motif_blocage(db, "", cle))
    # Lot 691 : un numéro bloqué n'est plus autorisé nulle part (lien, commande WhatsApp, Loois Mobile)
    return fiche if not bloque and valide(fiche, maintenant().date()) else None


async def motif_blocage(db, ip: str, numero: str) -> Optional[str]:
    """Lot 691 — motif si l'adresse IP ou le numéro (8 derniers chiffres) est bloqué, sinon None."""
    for b in await db["histo_blocages"].find({}, {"_id": 0}).to_list(2000):
        if b.get("nature") == "ip" and ip and b.get("valeur") == ip:
            return b.get("motif") or "adresse IP bloquée"
        if b.get("nature") == "numero" and numero and cle_numero(b.get("valeur")) == cle_numero(numero):
            return b.get("motif") or "numéro bloqué"
    return None


def demandes_comptees(demandes: List[Dict[str, Any]], fiche: Dict[str, Any], instant: datetime) -> List[datetime]:
    """Dates des demandes qui comptent dans la limite : ni en échec ni expirées, et postérieures à la dernière remise à zéro."""
    raz = str(fiche.get("raz_le") or "")
    return sorted(datetime.fromisoformat(d["cree_le"]) for d in demandes
                  if d.get("etat") not in ("echec", "expiree") and not perimee(d, instant) and d["cree_le"] > raz)


def refus_quota(demandes: List[Dict[str, Any]], fiche: Dict[str, Any], instant: datetime) -> Optional[str]:
    """Motif de refus (message montrable) si la limite du numéro est atteinte, sinon None. Les heures sont en temps universel."""
    faites = demandes_comptees(demandes, fiche, instant)
    par_jour, ecart_h = int(fiche.get("par_jour") or PAR_JOUR_DEFAUT), int(fiche.get("ecart_h", ECART_H_DEFAUT))
    if sum(1 for t in faites if t.date() == instant.date()) >= par_jour:
        return f"limite atteinte ({par_jour} demande(s) par jour). Réessayez demain, ou demandez à l'administrateur de réinitialiser le compteur."
    if ecart_h and faites and instant - faites[-1] < timedelta(hours=ecart_h):
        prochaine = faites[-1] + timedelta(hours=ecart_h)
        quand = prochaine.strftime("%H:%M" if prochaine.date() == instant.date() else "%d/%m à %H:%M")
        return f"les demandes sont espacées d'au moins {ecart_h} h. La prochaine sera acceptée à {quand}."
    return None


async def demandes_du_numero(db, cle: str) -> List[Dict[str, Any]]:
    return await db["histo_demandes"].find({"quota_cle": cle}, {"_id": 0, "cree_le": 1, "etat": 1, "prise_le": 1}).to_list(500)


async def deposer(db, demande: Dict[str, Any], fiche: Optional[Dict[str, Any]] = None) -> None:
    """Range la demande ; refuse au-delà du quota horaire du demandeur et, pour un numéro autorisé (fiche), de sa limite (ValueError)."""
    async with _verrou_quota:
        depuis = (maintenant() - timedelta(hours=1)).isoformat()
        if await db["histo_demandes"].count_documents({"demandeur": demande["demandeur"], "cree_le": {"$gte": depuis}}) >= DEMANDES_PAR_HEURE:
            raise ValueError(f"Trop de demandes : {DEMANDES_PAR_HEURE} par heure au plus.")
        if fiche:
            motif = refus_quota(await demandes_du_numero(db, fiche["cle"]), fiche, maintenant())
            if motif:
                raise ValueError(motif)
            demande["quota_cle"] = fiche["cle"]
        await db["histo_demandes"].insert_one(dict(demande))


REFUS = "Demande non acceptée : "


async def traiter_whatsapp(db, numero: Any, texte: str) -> Optional[str]:
    """Réponse à envoyer, ou None si ce n'est pas pour nous (autre phrase, ou numéro non autorisé : rien n'est révélé)."""
    if not est_commande(texte):
        return None
    fiche = await autorise_du_numero(db, numero)
    if not fiche:
        # Numéro INCONNU : silence. Numéro enregistré mais désactivé ou expiré : il est prévenu.
        if cle_numero(numero) and await db["histo_autorises"].find_one({"cle": cle_numero(numero)}, {"_id": 0, "cle": 1}):
            return REFUS + "votre autorisation n'est plus active. Contactez l'administrateur."
        return None
    d = analyser(texte)
    if not d:
        return REFUS + "commande mal écrite.\n" + AIDE
    if d["client"] not in fiche["clients"]:
        return REFUS + f"Vous n'êtes pas autorisé(e) pour « {d['client']} ». Cliniques permises : {', '.join(fiche['clients'])}."
    if d["details"] and not fiche["avec_details"]:
        return REFUS + "Les détails ne sont pas permis pour votre numéro : ajoutez « sans détails » ou retirez « avec détails »."
    d["details"] = fiche["avec_details"] if d["details"] is None else d["details"]
    try:
        demande = nouvelle_demande(d, origine="whatsapp", demandeur=fiche["cle"], numero=str(numero), email=fiche.get("email") or "")
        await deposer(db, demande, fiche)
    except ValueError as e:
        return REFUS + str(e)
    return (f"Demande enregistrée : {resume(demande)}. Le fichier arrive ici dès qu'un poste de la clinique l'a produit"
            f" (sans réponse sous {ATTENTE_MIN} minutes, aucun poste à jour n'est allumé).")
