"""Lot 513 — PANNES (incidents) du parc informatique, déclaration par WhatsApp, et MTTR.

Constat : le Parc informatique (lot 47) sait suivre les équipements et les interventions, mais pas le MOMENT où une panne est signalée ;
or le MTTR (temps moyen de rétablissement) se calcule du signalement à la remise en service, pas de la seule durée d'intervention.
Inspiré de GeMAO (déclaration « PANNE <équipement> <description> » par WhatsApp, états demande → prise en charge → rétabli, tableau de bord MTTR).

PANNE (incident) — collection `parc_incidents` (nouvelles collections permises depuis le 28/11/2026 ; index : voir `creer_index`, appelé au démarrage). Chaque panne : numéro INC-<CODE>-<AAAA>-0001 (par client et par année), canal (portail, WhatsApp, webhook, téléphone, manuel),
déclarant, description, urgence, dates : signalée / prise en charge / rétablie, interventions liées, statut (signale, pris_en_charge, retabli, annule).
  - Déclarer une panne met l'équipement « En panne » ; la prise en charge le met « En réparation » ; le rétablissement le remet « En service »
    (seulement s'il n'a plus aucune autre panne ouverte).
  - Une intervention TERMINÉE reliée à la panne, avec « état après » = En service, la rétablit toute seule à l'heure de fin de l'intervention.

DÉCLARATION PAR WHATSAPP (comme GeMAO) : un numéro connu d'un client (compte, utilisateur du compte ou responsable du parc) écrit à Liluvine :
    « PANNE PARC-SAV-0007 L'imprimante ne démarre plus »     (inventaire, n° de série ou nom d'hôte, puis la description)
SAWALI enregistre la panne, répond avec son numéro et prévient les administrateurs ; si l'équipement est introuvable, la réponse liste ceux du client.
Même panne déjà ouverte sur l'équipement : pas de doublon, la réponse donne le numéro existant. Fonction « Parc informatique » obligatoire.

MTTR / MTBF / DISPONIBILITÉ (`statistiques`, fonction pure testée) sur une fenêtre de jours (90 par défaut), par équipement, catégorie, site ou fabricant :
  - MTTR = moyenne (et médiane) de « rétablie − signalée » des pannes rétablies dans la fenêtre ; MTTA = « prise en charge − signalée » ;
  - temps d'arrêt = durée des pannes (celles encore ouvertes comptent jusqu'à la fin de la fenêtre) ; MTBF = (exposition − arrêt) / nombre de pannes ;
  - disponibilité = 1 − arrêt / exposition. Un seul poste tombe rarement en panne : le regroupement par catégorie, site ou fabricant est le plus fiable.

  GET  /api/me/parc/incidents                  liste (statut, equipement_id, q, compte_client_id)
  POST /api/me/parc/incidents                  déclarer une panne
  POST /api/me/parc/incidents/{id}/prendre     prise en charge
  POST /api/me/parc/incidents/{id}/retablir    équipement rétabli (heure facultative pour l'Admin : saisie a posteriori)
  POST /api/me/parc/incidents/{id}/annuler
  GET  /api/me/parc/mttr                       tableau de bord (jours, groupe, compte_client_id)
  GET  /api/me/parc/mttr/export.csv
"""
from __future__ import annotations

import asyncio
import csv
import io
import logging
import re
import secrets
import statistics
import unicodedata
from datetime import datetime, timedelta, timezone
from typing import Any, Awaitable, Callable, Dict, List, Literal, Optional, Tuple

from fastapi import Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field

logger = logging.getLogger("sawali.parc_incidents")

CLE_FONCTION = "parc_informatique"
CANAUX = ("portail", "whatsapp", "webhook", "telephone", "manuel")
OUVERTS = ("signale", "pris_en_charge")
MAX_PAR_EQUIPEMENT = 300
GROUPES = ("categorie", "site", "fabricant", "equipement")
# « PANNE … » ou « incident … » au début du message (le « ! » est toléré comme pour les autres commandes de Liluvine)
DECLENCHEUR_WA = re.compile(r"^\s*!?\s*(?:panne|incident)\b[\s:,\-–—]*(.*)$", re.I | re.S)


def _maintenant() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _dt(iso: Optional[str]) -> Optional[datetime]:
    """ISO → datetime UTC (tolère « Z » et l'absence de fuseau) ; None si illisible."""
    if not iso:
        return None
    try:
        d = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def minutes_entre(debut: Optional[str], fin: Optional[str]) -> Optional[int]:
    """Minutes entières entre deux instants ISO (jamais négatives) ; None si l'un manque."""
    a, b = _dt(debut), _dt(fin)
    if not a or not b:
        return None
    return max(0, round((b - a).total_seconds() / 60))


def _sans_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s or "") if unicodedata.category(c) != "Mn")


def _chiffres(s: Any) -> str:
    return re.sub(r"\D", "", str(s or ""))


def _cle(s: Any) -> str:
    """Clé de comparaison d'un identifiant : sans accents, minuscules, sans espace ni ponctuation."""
    return re.sub(r"[^a-z0-9]", "", _sans_accents(str(s or "")).lower())


# ---------------------------------------------------------------------------------------------
# Calculs (fonctions PURES, testées sans base)
# ---------------------------------------------------------------------------------------------

def duree_incident(inc: Dict[str, Any], fin_fenetre: Optional[str] = None) -> Optional[int]:
    """Durée d'une panne en minutes : jusqu'au rétablissement, sinon jusqu'à `fin_fenetre` (panne encore ouverte)."""
    return minutes_entre(inc.get("signale_le"), inc.get("retabli_le") or fin_fenetre)


def _recouvrement(a_debut: datetime, a_fin: datetime, b_debut: datetime, b_fin: datetime) -> float:
    """Minutes communes à deux intervalles."""
    debut, fin = max(a_debut, b_debut), min(a_fin, b_fin)
    return max(0.0, (fin - debut).total_seconds() / 60)


def _indicateurs(durees: List[int], attentes: List[int], nb_pannes: int, en_cours: int, arret_min: float, exposition_min: float) -> Dict[str, Any]:
    """Indicateurs d'un groupe d'équipements (ou d'un équipement) à partir de ses mesures brutes."""
    dispo = round(100 * (1 - arret_min / exposition_min), 2) if exposition_min > 0 else None
    mtbf = round((exposition_min - arret_min) / nb_pannes) if nb_pannes and exposition_min > arret_min else None
    return {"nb_pannes": nb_pannes, "nb_retablis": len(durees), "en_cours": en_cours,
            "mttr_min": round(statistics.mean(durees)) if durees else None,
            "mttr_median_min": round(statistics.median(durees)) if durees else None,
            "mtta_min": round(statistics.mean(attentes)) if attentes else None,
            "arret_min": round(arret_min), "mtbf_min": mtbf, "disponibilite_pct": dispo}


def statistiques(equipements: List[Dict[str, Any]], incidents: List[Dict[str, Any]], debut: datetime, fin: datetime, groupe: str = "categorie") -> Dict[str, Any]:
    """Tableau de bord MTTR / MTTA / MTBF / disponibilité sur [debut, fin].
    - une panne compte si elle a été SIGNALÉE dans la fenêtre (les annulées sont ignorées) ;
    - le MTTR ne porte que sur les pannes RÉTABLIES (une panne ouverte n'a pas encore de durée de réparation) ;
    - le temps d'arrêt d'une panne ouverte court jusqu'à `fin` ; l'exposition d'un équipement commence à sa création si elle est postérieure à `debut`."""
    fin_iso = fin.isoformat()
    par_equipement: Dict[str, List[Dict[str, Any]]] = {}
    for i in incidents:
        if i.get("statut") != "annule":
            par_equipement.setdefault(i.get("equipement_id"), []).append(i)
    cumul: Dict[str, Dict[str, Any]] = {}
    total = {"durees": [], "attentes": [], "pannes": 0, "en_cours": 0, "arret": 0.0, "expo": 0.0, "equipements": 0}
    for e in equipements:
        depart = max(debut, _dt(e.get("cree_le")) or debut)
        expo = max(0.0, (fin - depart).total_seconds() / 60)
        durees, attentes, nb, ouvert, arret = [], [], 0, 0, 0.0
        for i in par_equipement.get(e.get("id"), []):
            sig = _dt(i.get("signale_le"))
            if not sig:
                continue
            fin_i = _dt(i.get("retabli_le")) or fin
            arret += _recouvrement(sig, fin_i, depart, fin)          # arrêt compté seulement dans la fenêtre
            if not (debut <= sig <= fin):
                continue
            nb += 1
            if i.get("statut") == "retabli" and i.get("retabli_le"):
                durees.append(duree_incident(i, fin_iso) or 0)
                a = minutes_entre(i.get("signale_le"), i.get("pris_en_charge_le"))
                if a is not None:
                    attentes.append(a)
            elif i.get("statut") in OUVERTS:
                ouvert += 1
        cle_groupe = {"categorie": e.get("categorie"), "site": e.get("site"), "fabricant": e.get("fabricant"),
                      "equipement": e.get("numero_inventaire")}.get(groupe) or "(Non renseigné)"
        libelle = cle_groupe if groupe != "equipement" else " ".join(
            x for x in (e.get("numero_inventaire"), e.get("categorie"), e.get("fabricant"), e.get("modele")) if x)
        g = cumul.setdefault(cle_groupe, {"libelle": libelle, "durees": [], "attentes": [], "pannes": 0, "en_cours": 0,
                                          "arret": 0.0, "expo": 0.0, "equipements": 0})
        for cible in (g, total):
            cible["durees"] += durees
            cible["attentes"] += attentes
            cible["pannes"] += nb
            cible["en_cours"] += ouvert
            cible["arret"] += arret
            cible["expo"] += expo
            cible["equipements"] += 1
    groupes = [{"cle": k, "libelle": v["libelle"], "nb_equipements": v["equipements"],
                **_indicateurs(v["durees"], v["attentes"], v["pannes"], v["en_cours"], v["arret"], v["expo"])} for k, v in cumul.items()]
    groupes.sort(key=lambda g: (-(g["nb_pannes"]), -(g["mttr_min"] or 0), g["libelle"]))
    return {"fenetre": {"debut": debut.isoformat(), "fin": fin_iso, "jours": round((fin - debut).total_seconds() / 86400)},
            "groupe": groupe,
            "global": {"nb_equipements": total["equipements"],
                       **_indicateurs(total["durees"], total["attentes"], total["pannes"], total["en_cours"], total["arret"], total["expo"])},
            "groupes": groupes}


def analyser_declaration(texte: str) -> Optional[Tuple[str, str]]:
    """« PANNE PARC-SAV-0007 L'imprimante ne démarre plus » → (« PARC-SAV-0007 L'imprimante… », corps brut) ;
    None si le message ne commence pas par « panne » / « incident ». Le découpage référence / description se fait
    ensuite, à la lumière des équipements du client (`resoudre_equipement`)."""
    m = DECLENCHEUR_WA.match(texte or "")
    if not m:
        return None
    return m.group(1).strip(), (texte or "").strip()


def resoudre_equipement(equipements: List[Dict[str, Any]], corps: str) -> Tuple[Optional[Dict[str, Any]], str]:
    """Trouve l'équipement visé par le début du message et rend (équipement, description restante).
    On essaie, dans l'ordre, les premiers mots comme n° d'inventaire, n° de série, nom d'hôte (comparaison sans casse ni ponctuation) ;
    le 1er mot seul peut aussi être le numéro court de l'inventaire (« 7 » ou « 0007 » → PARC-…-0007)."""
    mots = (corps or "").split()
    if not mots:
        return None, ""
    index: Dict[str, Dict[str, Any]] = {}
    for e in equipements:
        for champ in ("numero_inventaire", "numero_serie", "nom_hote"):
            k = _cle(e.get(champ))
            if k and k not in index:
                index[k] = e
    for n in (3, 2, 1):                                   # « PARC SAV 0007 » écrit avec des espaces : jusqu'à 3 mots
        if len(mots) >= n and _cle("".join(mots[:n])) in index:
            return index[_cle("".join(mots[:n]))], " ".join(mots[n:]).strip()
    court = re.fullmatch(r"#?(\d{1,5})", mots[0])
    if court:
        suffixe = f"{int(court.group(1)):04d}"
        trouves = [e for e in equipements if _cle(e.get("numero_inventaire")).endswith(suffixe)]
        if len(trouves) == 1:
            return trouves[0], " ".join(mots[1:]).strip()
    return None, corps.strip()


def texte_equipement(e: Dict[str, Any]) -> str:
    return " ".join(x for x in (e.get("categorie"), e.get("fabricant"), e.get("modele")) if x) or "équipement"


# ---------------------------------------------------------------------------------------------
# Accès aux données (fonctions communes aux routes et à WhatsApp)
# ---------------------------------------------------------------------------------------------

async def _compteur(db, cle: str) -> int:
    c = await db.compteurs.find_one_and_update({"_id": cle}, {"$inc": {"n": 1}}, upsert=True, return_document=True)
    return (c or {}).get("n") or 1


async def code_client(db, tenant_id: str, slugifier: Callable[[str], str]) -> str:
    c = await db.users.find_one({"id": tenant_id}, {"_id": 0, "company": 1, "full_name": 1, "email": 1, "client_code": 1}) or {}
    return c.get("client_code") or slugifier(c.get("company") or c.get("full_name") or c.get("email") or "CLI")


async def creer_index(db) -> None:
    """Index de la collection `parc_incidents` (appelé au démarrage ; idempotent)."""
    await db.parc_incidents.create_index("id", unique=True)
    await db.parc_incidents.create_index([("tenant_id", 1), ("signale_le", -1)])
    await db.parc_incidents.create_index([("equipement_id", 1), ("signale_le", -1)])
    await db.parc_incidents.create_index("statut")


async def _ouvert_de(db, eid: str) -> Optional[Dict[str, Any]]:
    """Panne ouverte (signalée ou prise en charge) d'un équipement, sinon None."""
    return await db.parc_incidents.find_one({"equipement_id": eid, "statut": {"$in": list(OUVERTS)}}, {"_id": 0})


async def _etat_equipement(db, eid: str, etat: str, seulement_si: Tuple[Optional[str], ...]) -> None:
    """Change l'état d'un équipement (seulement s'il est dans l'un des états `seulement_si`) : jamais d'écrasement d'un état choisi à la main (stock, réformé)."""
    filtre: Dict[str, Any] = {"id": eid, "$or": [{"etat": {"$in": [x for x in seulement_si if x]}}] + ([{"etat": None}, {"etat": {"$exists": False}}] if None in seulement_si else [])}
    await db.parc_equipements.update_one(filtre, {"$set": {"etat": etat, "maj_le": _maintenant()}})


async def _apres_cloture(db, eid: str) -> None:
    """Après un rétablissement ou une annulation : « En service » s'il ne reste aucune panne ouverte ; sinon l'état suit la panne restante."""
    reste = await _ouvert_de(db, eid)
    if not reste:
        await _etat_equipement(db, eid, "en_service", ("en_panne", "en_reparation"))
    else:
        await _etat_equipement(db, eid, "en_reparation" if reste.get("statut") == "pris_en_charge" else "en_panne", ("en_service", "en_panne", "en_reparation"))


async def declarer(db, equipement: Dict[str, Any], *, description: str, canal: str, par_nom: str = "", par_tel: str = "",
                   urgence: str = "normale", signale_le: Optional[str] = None, slugifier: Callable[[str], str],
                   auteur: str = "") -> Tuple[Dict[str, Any], bool]:
    """Enregistre une panne sur l'équipement. Rend (panne, créée) : si une panne est déjà OUVERTE sur l'équipement, aucune nouvelle n'est créée
    (créée = False, on rend la panne existante) : un client qui renvoie son message ne fabrique pas de doublon."""
    tenant_id = equipement.get("tenant_id")
    if not tenant_id:
        raise HTTPException(status_code=400, detail="Affectez d'abord l'équipement à un compte client")
    existe = await _ouvert_de(db, equipement["id"])
    if existe:
        return existe, False
    annee = (_dt(signale_le) or datetime.now(timezone.utc)).year
    numero = f"INC-{await code_client(db, tenant_id, slugifier)}-{annee}-{await _compteur(db, f'parc-inc:{tenant_id}:{annee}'):04d}"
    inc = {"id": secrets.token_hex(8), "numero": numero, "tenant_id": tenant_id, "equipement_id": equipement["id"],
           "numero_inventaire": equipement.get("numero_inventaire"),           # copie : la panne reste lisible même si la fiche disparaît
           "signale_le": signale_le or _maintenant(), "canal": canal if canal in CANAUX else "portail",
           "description": description.strip()[:2000], "urgence": urgence if urgence in ("normale", "haute") else "normale",
           "signale_par": {"nom": (par_nom or "").strip()[:160], "telephone": _chiffres(par_tel)}, "enregistre_par": auteur or None,
           "statut": "signale", "pris_en_charge_le": None, "pris_par": None, "retabli_le": None, "retabli_par": None,
           "intervention_ids": [], "cree_le": _maintenant()}
    await db.parc_incidents.insert_one(dict(inc))
    await _etat_equipement(db, equipement["id"], "en_panne", ("en_service", "en_stock", None))
    return inc, True


async def _panne(db, iid: str, filtre_extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    inc = await db.parc_incidents.find_one({"id": iid, **(filtre_extra or {})}, {"_id": 0})
    if not inc:
        raise HTTPException(status_code=404, detail="Panne introuvable")
    return inc


async def _transition(db, inc: Dict[str, Any], champs: Dict[str, Any]) -> Dict[str, Any]:
    """Applique `champs` à une panne OUVERTE de façon atomique (le filtre « statut ouvert » empêche deux clôtures simultanées)."""
    r = await db.parc_incidents.update_one({"id": inc["id"], "statut": {"$in": list(OUVERTS)}}, {"$set": {**champs, "maj_le": _maintenant()}})
    if not r.matched_count:
        raise HTTPException(status_code=409, detail="Panne déjà clôturée")
    return {**inc, **champs}


async def prendre_en_charge(db, iid: str, par: str, quand: Optional[str] = None, filtre_extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    inc = await _panne(db, iid, filtre_extra)
    if inc["statut"] == "signale":
        inc = await _transition(db, inc, {"statut": "pris_en_charge", "pris_en_charge_le": quand or _maintenant(), "pris_par": par})
    elif inc["statut"] != "pris_en_charge":
        raise HTTPException(status_code=409, detail="Panne déjà clôturée")
    await _etat_equipement(db, inc["equipement_id"], "en_reparation", ("en_service", "en_panne", None))
    return inc


async def retablir(db, iid: str, par: str, quand: Optional[str] = None, filtre_extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    inc = await _panne(db, iid, filtre_extra)
    fin = quand or _maintenant()
    if inc["statut"] not in OUVERTS:
        raise HTTPException(status_code=409, detail="Panne déjà clôturée")
    if _dt(fin) is None or _dt(fin) < _dt(inc["signale_le"]):
        raise HTTPException(status_code=400, detail="Le rétablissement ne peut pas précéder le signalement")
    if _dt(fin) > datetime.now(timezone.utc) + timedelta(minutes=2):
        raise HTTPException(status_code=400, detail="Le rétablissement ne peut pas être dans le futur")
    inc = await _transition(db, inc, {"statut": "retabli", "retabli_le": fin, "retabli_par": par})
    await _apres_cloture(db, inc["equipement_id"])
    return inc


async def annuler(db, iid: str, par: str, filtre_extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    inc = await _transition(db, await _panne(db, iid, filtre_extra), {"statut": "annule", "retabli_le": None, "retabli_par": par})
    await _apres_cloture(db, inc["equipement_id"])
    return inc


async def relier_intervention(db, tenant_id: str, incident_id: str, iv: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Relie une intervention à une panne (appelée à la création d'une intervention avec `incident_id`) : la panne est prise en charge
    à l'heure de début de l'intervention (sinon maintenant). Panne introuvable ou d'un autre client : ignorée sans erreur."""
    inc = await db.parc_incidents.find_one({"id": incident_id, "tenant_id": tenant_id}, {"_id": 0})
    if not inc:
        return None
    await db.parc_incidents.update_one({"id": incident_id}, {"$addToSet": {"intervention_ids": iv["id"]}, "$set": {"maj_le": _maintenant()}})
    if inc["statut"] == "signale":
        return await prendre_en_charge(db, incident_id, (iv.get("auteur") or {}).get("nom") or "intervention", iv.get("debut"))
    return inc


async def cloturer_apres_intervention(db, iv: Dict[str, Any]) -> None:
    """Une intervention TERMINÉE (fin renseignée) qui laisse l'équipement « En service » rétablit les pannes ouvertes qui lui sont reliées,
    à l'heure de fin de l'intervention. Ne lève jamais d'erreur (la clôture de l'intervention ne doit pas échouer à cause d'une panne)."""
    if not iv.get("fin") or iv.get("etat_apres") != "en_service":
        return
    try:
        async for inc in db.parc_incidents.find({"tenant_id": iv.get("tenant_id"), "intervention_ids": iv["id"], "statut": {"$in": list(OUVERTS)}}, {"_id": 0}):
            await retablir(db, inc["id"], f"intervention {iv.get('numero')}", iv["fin"])
    except Exception:  # noqa: BLE001
        logger.warning("[parc_incidents] clôture automatique après l'intervention %s impossible", iv.get("numero"), exc_info=True)


# ---------------------------------------------------------------------------------------------
# Déclaration par WhatsApp
# ---------------------------------------------------------------------------------------------

async def _expediteur(db, digits: str) -> Optional[Dict[str, Any]]:
    """Qui est ce numéro ? → {tenant_id, nom} : un compte client, un utilisateur de ce compte ou le responsable du parc (8 derniers chiffres)."""
    fin = _chiffres(digits)[-8:]
    if len(fin) < 8:
        return None
    motif = {"$regex": r"\D*".join(fin[-4:]) + r"\D*$"}          # présélection large ; le contrôle exact des 8 chiffres se fait ensuite
    for nom_coll, champs in (("users", ("whatsapp_number", "phone")), ("parc_responsables", ("telephone",))):
        async for d in db[nom_coll].find({"$or": [{c: motif} for c in champs]}, {"_id": 0}).limit(50):
            if any(_chiffres(d.get(c))[-8:] == fin for c in champs):
                if nom_coll == "parc_responsables":
                    return {"tenant_id": d.get("tenant_id"), "nom": d.get("nom") or ""}
                if d.get("role") in ("admin", "superviseur"):
                    continue                                     # les administrateurs déclarent depuis le portail, pas pour un client précis
                return {"tenant_id": d.get("parent_client_id") or d.get("client_id") or d.get("id"), "nom": d.get("full_name") or d.get("company") or ""}
    return None


def _lister_connus(equipements: List[Dict[str, Any]], n: int = 8) -> str:
    lignes = [f"{e.get('numero_inventaire')} ({texte_equipement(e)})" for e in equipements[:n]]
    return "; ".join(lignes) + (f"… (+{len(equipements) - n})" if len(equipements) > n else "")


async def traiter_wa(db, digits: str, texte: str, *, slugifier: Callable[[str], str],
                     notifier: Optional[Callable[[str, str], Awaitable[Any]]] = None) -> Optional[str]:
    """Message WhatsApp « PANNE … » → texte de la réponse ; None si le message n'est pas une déclaration de panne (traitement habituel de Liluvine)."""
    decl = analyser_declaration(texte)
    if decl is None:
        return None
    corps, _ = decl
    qui = await _expediteur(db, digits)
    if not qui or not qui.get("tenant_id"):
        return "SAWALI : votre numéro n'est pas enregistré chez un client suivi. Contactez votre prestataire pour déclarer une panne."
    parent = await db.users.find_one({"id": qui["tenant_id"]}, {"_id": 0, "features": 1}) or {}
    if not (parent.get("features") or {}).get(CLE_FONCTION):
        return "SAWALI : le suivi des pannes du parc informatique n'est pas activé pour votre compte."
    equipements = await db.parc_equipements.find({"tenant_id": qui["tenant_id"]}, {"_id": 0}).to_list(3000)
    if not equipements:
        return "SAWALI : aucun équipement n'est enregistré dans votre parc."
    eq, description = resoudre_equipement(equipements, corps)
    aide = "Écrivez : PANNE <n° d'inventaire> <ce qui ne va pas>."
    if not eq:
        return f"SAWALI : équipement non reconnu. {aide} Vos équipements : {_lister_connus(sorted(equipements, key=lambda e: e.get('numero_inventaire') or ''))}"
    if len(description) < 3:
        return f"SAWALI : décrivez la panne de {eq.get('numero_inventaire')} ({texte_equipement(eq)}). {aide}"
    inc, creee = await declarer(db, eq, description=description, canal="whatsapp", par_nom=qui.get("nom") or "", par_tel=digits, slugifier=slugifier)
    if not creee:
        return (f"SAWALI : une panne est déjà ouverte sur {eq.get('numero_inventaire')} : {inc['numero']} (signalée le "
                f"{(_dt(inc['signale_le']) or datetime.now(timezone.utc)).strftime('%d/%m à %H:%M')}). Notre équipe s'en occupe.")
    if notifier:
        try:                                                     # prévenir l'équipe sans jamais retarder la réponse
            asyncio.create_task(notifier(f"Panne {inc['numero']}", f"🛠️ {inc['numero']} — {eq.get('numero_inventaire')} ({texte_equipement(eq)}) : {description[:300]}"
                                         f"\nDéclarée par WhatsApp : {qui.get('nom') or '+' + _chiffres(digits)}"))
        except Exception:  # noqa: BLE001
            logger.warning("[parc_incidents] notification de l'équipe impossible", exc_info=True)
    return (f"SAWALI : panne {inc['numero']} enregistrée pour {eq.get('numero_inventaire')} ({texte_equipement(eq)}). "
            "Un technicien va la prendre en charge ; vous serez prévenu(e) du rétablissement.")


# ---------------------------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------------------------

class PanneIn(BaseModel):
    compte_client_id: Optional[str] = None
    equipement_id: str
    description: str = Field(..., min_length=3, max_length=2000)
    urgence: Literal["normale", "haute"] = "normale"
    canal: Literal["portail", "whatsapp", "webhook", "telephone", "manuel"] = "portail"
    signale_par_nom: Optional[str] = Field(None, max_length=160)
    signale_par_telephone: Optional[str] = Field(None, max_length=40)
    signale_le: Optional[str] = None                 # saisie a posteriori : réservée à l'Admin / au Superviseur


class RetabliIn(BaseModel):
    retabli_le: Optional[str] = None                 # a posteriori : réservée à l'Admin / au Superviseur


def attach_parc_incidents_routes(*, api, db, get_current_user, fonction_active=None,
                                 slugify_code: Callable[[str], str] = lambda s: re.sub(r"[^A-Z0-9]", "", s.upper())[:4] or "CLI",
                                 is_admin_like: Callable[[dict], bool] = lambda u: u.get("role") in ("admin", "superviseur"),
                                 notifier_admin: Optional[Callable[[str, str], Awaitable[Any]]] = None) -> Dict[str, Any]:

    def _tenant(user: dict) -> str:
        return user.get("parent_client_id") or user.get("client_id") or user["id"]

    async def utilisateur(user: dict = Depends(get_current_user)) -> dict:
        if fonction_active is not None and not await fonction_active(user, CLE_FONCTION):
            raise HTTPException(status_code=403, detail="La fonction « Parc informatique » n'est pas activée pour votre compte.")
        return user

    def _auteur(user: dict) -> str:
        return user.get("full_name") or user.get("email") or user["id"]

    def _perimetre(user: dict, compte_client_id: Optional[str] = None) -> Dict[str, Any]:
        """Admin / Superviseur : tous les clients (ou celui choisi) ; sinon le compte du client."""
        if is_admin_like(user):
            return {"tenant_id": compte_client_id} if compte_client_id else {"tenant_id": {"$ne": None}}
        return {"tenant_id": _tenant(user)}

    def _presenter(inc: Dict[str, Any], e: Optional[Dict[str, Any]], client_nom: str = "") -> Dict[str, Any]:
        e = e or {}
        return {**inc, "client_nom": client_nom,
                "equipement": {"numero_inventaire": e.get("numero_inventaire") or inc.get("numero_inventaire"), "categorie": e.get("categorie"),
                               "fabricant": e.get("fabricant"), "modele": e.get("modele"), "site": e.get("site"), "service": e.get("service"),
                               "bureau": e.get("bureau"), "etat": e.get("etat")},
                "duree_min": duree_incident(inc, _maintenant()), "attente_min": minutes_entre(inc.get("signale_le"), inc.get("pris_en_charge_le"))}

    async def _contexte(incs: List[Dict[str, Any]]) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, str]]:
        """Équipements et noms de clients des pannes, lus EN BLOC (jamais une lecture par panne : règle 7)."""
        eqs = {e["id"]: e async for e in db.parc_equipements.find({"id": {"$in": list({i["equipement_id"] for i in incs})}}, {"_id": 0})}
        noms: Dict[str, str] = {}
        async for u in db.users.find({"id": {"$in": list({i["tenant_id"] for i in incs})}}, {"_id": 0, "id": 1, "company": 1, "full_name": 1, "email": 1}):
            noms[u["id"]] = u.get("company") or u.get("full_name") or u.get("email") or ""
        return eqs, noms

    @api.get("/me/parc/incidents", tags=["Parc informatique"])
    async def lister_pannes(statut: Optional[str] = None, equipement_id: Optional[str] = None, q: Optional[str] = None,
                            compte_client_id: Optional[str] = None, user: dict = Depends(utilisateur)):
        filtre: Dict[str, Any] = dict(_perimetre(user, compte_client_id))
        if equipement_id:
            filtre["equipement_id"] = equipement_id
        incs = await db.parc_incidents.find(filtre, {"_id": 0}).to_list(5000)
        eqs, noms = await _contexte(incs)
        lignes = [_presenter(i, eqs.get(i["equipement_id"]), noms.get(i["tenant_id"], "")) for i in incs]
        compte = {"signale": 0, "pris_en_charge": 0, "retabli": 0, "annule": 0}
        for i in lignes:
            compte[i["statut"]] = compte.get(i["statut"], 0) + 1
        if statut == "ouvertes":
            lignes = [i for i in lignes if i["statut"] in OUVERTS]
        elif statut in compte:
            lignes = [i for i in lignes if i["statut"] == statut]
        if q and q.strip():
            k = _cle(q)
            lignes = [i for i in lignes if k in _cle(" ".join(str(x or "") for x in (i["numero"], i["description"], i["equipement"]["numero_inventaire"],
                                                                                      i["equipement"]["modele"], i["client_nom"])))]
        lignes.sort(key=lambda i: i.get("signale_le") or "", reverse=True)
        return {"pannes": lignes, "compte": compte}

    @api.post("/me/parc/incidents", tags=["Parc informatique"])
    async def declarer_panne(data: PanneIn, user: dict = Depends(utilisateur)):
        e = await db.parc_equipements.find_one({"id": data.equipement_id, **_perimetre(user, data.compte_client_id)}, {"_id": 0})
        if not e:
            raise HTTPException(status_code=404, detail="Équipement introuvable")
        quand = None
        if data.signale_le:
            if not is_admin_like(user):
                raise HTTPException(status_code=403, detail="Seuls l'Admin et le Superviseur saisissent une panne a posteriori")
            d = _dt(data.signale_le)
            if not d or d > datetime.now(timezone.utc) + timedelta(minutes=2):
                raise HTTPException(status_code=400, detail="Date de signalement invalide (pas dans le futur)")
            quand = d.replace(microsecond=0).isoformat()
        inc, creee = await declarer(db, e, description=data.description, canal=data.canal, urgence=data.urgence,
                                    par_nom=data.signale_par_nom or _auteur(user), par_tel=data.signale_par_telephone or "",
                                    signale_le=quand, slugifier=slugify_code, auteur=_auteur(user))
        if not creee:
            raise HTTPException(status_code=409, detail=f"Une panne est déjà ouverte sur cet équipement : {inc['numero']}")
        if notifier_admin and not is_admin_like(user):                  # prévenir l'équipe sans retarder la réponse (règle 7)
            asyncio.create_task(notifier_admin(f"Panne {inc['numero']}", f"🛠️ {inc['numero']} — {e.get('numero_inventaire')} : {data.description[:300]}"))
        return _presenter(inc, {**e, "etat": "en_panne"})

    async def _vue(inc: Dict[str, Any]) -> Dict[str, Any]:
        return _presenter(inc, await db.parc_equipements.find_one({"id": inc["equipement_id"]}, {"_id": 0}))

    @api.post("/me/parc/incidents/{iid}/prendre", tags=["Parc informatique"])
    async def prendre(iid: str, user: dict = Depends(utilisateur)):
        return await _vue(await prendre_en_charge(db, iid, _auteur(user), None, _perimetre(user)))

    @api.post("/me/parc/incidents/{iid}/retablir", tags=["Parc informatique"])
    async def retablir_panne(iid: str, data: RetabliIn, user: dict = Depends(utilisateur)):
        quand = None
        if data.retabli_le:
            if not is_admin_like(user):
                raise HTTPException(status_code=403, detail="Seuls l'Admin et le Superviseur saisissent un rétablissement a posteriori")
            d = _dt(data.retabli_le)
            if not d:
                raise HTTPException(status_code=400, detail="Date de rétablissement invalide")
            quand = d.replace(microsecond=0).isoformat()
        return await _vue(await retablir(db, iid, _auteur(user), quand, _perimetre(user)))

    @api.post("/me/parc/incidents/{iid}/annuler", tags=["Parc informatique"])
    async def annuler_panne(iid: str, user: dict = Depends(utilisateur)):
        return await _vue(await annuler(db, iid, _auteur(user), _perimetre(user)))

    async def _stats(user: dict, jours: int, groupe: str, compte_client_id: Optional[str]) -> Dict[str, Any]:
        if groupe not in GROUPES:
            raise HTTPException(status_code=400, detail="Regroupement inconnu (categorie, site, fabricant ou equipement)")
        fin = datetime.now(timezone.utc)
        perimetre = _perimetre(user, compte_client_id)
        # Lectures indépendantes lancées EN PARALLÈLE (règle 7)
        equipements, incidents = await asyncio.gather(
            db.parc_equipements.find({**perimetre, "etat": {"$ne": "reforme"}},
                                     {"_id": 0, "id": 1, "numero_inventaire": 1, "categorie": 1, "fabricant": 1, "modele": 1, "site": 1, "cree_le": 1}).to_list(5000),
            db.parc_incidents.find(perimetre, {"_id": 0}).to_list(20000))
        return statistiques(equipements, incidents, fin - timedelta(days=jours), fin, groupe)

    @api.get("/me/parc/mttr", tags=["Parc informatique"])
    async def mttr(jours: int = 90, groupe: str = "categorie", compte_client_id: Optional[str] = None, user: dict = Depends(utilisateur)):
        return await _stats(user, max(7, min(jours, 730)), groupe, compte_client_id)

    @api.get("/me/parc/mttr/export.csv", tags=["Parc informatique"])
    async def mttr_csv(jours: int = 90, groupe: str = "categorie", compte_client_id: Optional[str] = None, user: dict = Depends(utilisateur)):
        s = await _stats(user, max(7, min(jours, 730)), groupe, compte_client_id)
        sortie = io.StringIO()
        w = csv.writer(sortie, delimiter=";")
        w.writerow([groupe.capitalize(), "Équipements", "Pannes", "Rétablies", "En cours", "MTTR (min)", "MTTR médian (min)", "MTTA (min)", "MTBF (min)",
                    "Arrêt (min)", "Disponibilité (%)"])
        for g in s["groupes"]:
            w.writerow([g["libelle"], g["nb_equipements"], g["nb_pannes"], g["nb_retablis"], g["en_cours"], g["mttr_min"], g["mttr_median_min"],
                        g["mtta_min"], g["mtbf_min"], g["arret_min"], g["disponibilite_pct"]])
        return Response("\ufeff" + sortie.getvalue(), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="mttr-{groupe}-{jours}j.csv"'})

    return {}
