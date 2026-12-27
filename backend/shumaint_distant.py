# shumaint_distant.py — Lot 623 : parc distant de ShuMaint (formules « Réseau local » et « Multisites ») — logique PURE.
#
# Demande du propriétaire (26/12/2026) : l'administrateur d'un client suit et lance la maintenance de ses postes, sur place ou à
# distance ; chaque poste a une clé propre au client (ajouter, modifier, supprimer, régénérer) ; SAWALI ne peut agir (infogérance)
# qu'avec l'autorisation du client.
#
# En résumé (pour un développeur WinDev) : le poste vient CHERCHER ses ordres (rien n'entre chez le client). Un ordre est un code
# pris dans une LISTE FERMÉE, signé par SAWALI, lié au poste et valable 24 h. Aucune action qui efface, formate ou clone n'existe ici.
from __future__ import annotations

import hashlib
import hmac
import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Dict

import shumaint_licences as SL

PARCS = ("", "reseau", "multisites")           # option d'une licence Pro ou Entreprise
FORMULES_PARC = ("pro", "entreprise")
MACHINES_MAX = 500
VALIDITE_ORDRE_H = 24
ORDRES_EN_ATTENTE_MAX = 10                     # par poste

# LISTE FERMÉE des actions à distance : code → (libellé, formule minimale). ShuMaint porte la même liste et refuse tout autre code.
ACTIONS = {
    "sante": ("Contrôler la santé des disques", "pro"),
    "analyse": ("Analyser la fragmentation", "pro"),
    "optimiser": ("Optimiser (TRIM ou défragmentation)", "pro"),
    "temporaires": ("Vider les fichiers temporaires", "pro"),
    "fichiers_systeme": ("Vérifier les fichiers système", "entreprise"),
    "image": ("Contrôler l'image de Windows", "entreprise"),
    "disque": ("Vérifier le système de fichiers", "entreprise"),
}


def action_permise(action: str, formule: str) -> bool:
    if action not in ACTIONS:
        return False
    return ACTIONS[action][1] == "pro" and formule in FORMULES_PARC or formule == "entreprise"


def parc_actif(licence: Dict[str, Any], aujourdhui) -> str:
    """Rend "" si la licence permet le parc distant, sinon la raison du refus (phrase à montrer)."""
    if SL.etat_licence(licence, aujourdhui) != "active":
        return "La licence n'est plus active."
    if licence.get("formule") not in FORMULES_PARC or licence.get("parc") not in ("reseau", "multisites"):
        return "Cette licence ne comprend pas la formule « Réseau local » ou « Multisites »."
    return ""


def generer_cle_poste() -> str:
    """Clé d'un poste « XXXX-XXXX-XXXX-XXXX-XXXX » (≈ 99 bits), montrée une seule fois."""
    brut = "".join(secrets.choice(SL.ALPHABET) for _ in range(20))
    return "-".join(brut[i:i + 4] for i in range(0, 20, 4))


def empreinte_cle_poste(cle: Any) -> str:
    """Empreinte gardée en base ("" si la saisie n'a pas la forme d'une clé)."""
    brut = "".join(c for c in str(cle or "").upper() if c.isalnum())
    if len(brut) != 20 or any(c not in SL.ALPHABET for c in brut):
        return ""
    return hmac.new(hashlib.sha256(b"sawali-shumaint-poste::" + SL._secret()).digest(), brut.encode(), hashlib.sha256).hexdigest()


def texte_ordre(*, ordre: str, poste: str, empreinte: str, action: str, emis: datetime) -> str:
    """Texte EXACT signé par SAWALI et vérifié par ShuMaint avant d'exécuter."""
    expire = emis.astimezone(timezone.utc) + timedelta(hours=VALIDITE_ORDRE_H)
    return f"ordre={ordre}\nposte={poste}\nempreinte={empreinte}\naction={action}\nexpire={expire.strftime('%Y-%m-%dT%H:%M:%SZ')}\n"


# Lot 637 : le plan devient un diagramme (mêmes listes que ShuMaint, PlanReseauLogique).
TYPES_NOEUD = ("internet", "box", "switch", "wifi", "serveur", "poste", "portable", "imprimante",
               "camera", "onduleur", "telephone", "smartphone", "tablette", "autre",
               "dessin",   # lot 639 : image importée
               "rectangle", "arrondi", "ellipse", "triangle", "texte", "jonction", "cadre",
               "losange", "donnee", "base", "document", "terminal", "acteur",
               "resistance", "condensateur", "bobine", "diode", "pile", "lampe", "interrupteur", "masse", "moteur",
               "mur", "porte", "fenetre", "escalier", "table", "prise")
# Apparence permise d'une ligne : champ -> valeurs acceptées
STYLES_LIEN = {"debut": ("fleche", "ouverte", "rond", "losange", "barre"), "fin": ("fleche", "ouverte", "rond", "losange", "barre"),
               "trait": ("tirets", "pointilles", "mixte"), "forme": ("coude", "courbe")}
CLE_DESSIN = re.compile(r"d[0-9a-f]{1,16}")
BASE64 = re.compile(r"[A-Za-z0-9+/]+={0,2}")
COULEUR = re.compile(r"#[0-9A-Fa-f]{6}")
IPV4 = re.compile(r"((25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(25[0-5]|2[0-4]\d|1?\d?\d)")


def _entier(v: Any, maximum: int) -> int:
    """Nombre entier borné ; 0 si absent ou hors bornes."""
    return int(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= maximum else 0


def _motif(v: Any, forme: re.Pattern) -> str:
    """La valeur si elle est bien écrite (couleur, adresse IP), sinon ""."""
    return v if isinstance(v, str) and forme.fullmatch(v) else ""


def _dessins(brut: Any) -> Dict[str, str]:
    """Lot 639 — dessins importés : PNG écrit en base 64 (30 au plus, 60 000 caractères chacun), rien d'autre."""
    gardes: Dict[str, str] = {}
    for cle, contenu in (brut.items() if isinstance(brut, dict) else []):
        if len(gardes) >= 30:
            break
        if (isinstance(cle, str) and CLE_DESSIN.fullmatch(cle) and isinstance(contenu, str) and len(contenu) <= 60000
                and contenu.startswith("iVBORw0KGgo") and BASE64.fullmatch(contenu)):
            gardes[cle] = contenu
    return gardes


def nettoyer_plan(brut: Any) -> Dict[str, Any]:
    """Plan du réseau : 200 éléments et 400 liaisons au plus, positions bornées, liaisons entre éléments existants seulement.
    Lot 637 : taille, couleurs et adresse IP des éléments, apparence des lignes (`styles`), toujours par listes permises."""
    brut = brut if isinstance(brut, dict) else {}
    liste = lambda cle, maxi: (brut.get(cle) if isinstance(brut.get(cle), list) else [])[:maxi]
    noeuds, ids = [], set()
    dessins, utilises = _dessins(brut.get("images")), {}
    for n in liste("noeuds", 200):
        if not isinstance(n, dict):
            continue
        i = str(n.get("id") or "")[:12]
        if not i or i in ids or n.get("type") not in TYPES_NOEUD:
            continue
        if n["type"] == "dessin" and n.get("image") not in dessins:
            continue
        ids.add(i)
        noeud = {"id": i, "type": n["type"], "nom": SL.nettoyer_texte(n.get("nom"), 40), "x": _entier(n.get("x"), 3000), "y": _entier(n.get("y"), 3000)}
        extra = {"l": _entier(n.get("l"), 3000), "h": _entier(n.get("h"), 3000), "ip": _motif(n.get("ip"), IPV4),
                 "couleur": _motif(n.get("couleur"), COULEUR), "fond": _motif(n.get("fond"), COULEUR)}
        if n["type"] == "dessin":
            extra["image"] = n["image"]
            utilises[n["image"]] = dessins[n["image"]]
        noeuds.append({**noeud, **{k: v for k, v in extra.items() if v}})
    liens = []
    for l in liste("liens", 400):
        if isinstance(l, list) and len(l) == 2 and l[0] != l[1] and all(isinstance(x, str) and x in ids for x in l):
            liens.append([l[0], l[1]])
    styles = []
    for s in liste("styles", 400):
        if not isinstance(s, dict) or [s.get("de"), s.get("a")] not in liens:
            continue
        garde = {k: s[k] for k, permises in STYLES_LIEN.items() if s.get(k) in permises}
        couleur, epaisseur, texte = _motif(s.get("couleur"), COULEUR), _entier(s.get("epaisseur"), 12), SL.nettoyer_texte(s.get("texte"), 40)
        # Lot 638 : points de passage de la ligne (8 au plus), coordonnées bornées
        points = [[int(p[0]), int(p[1])] for p in (s.get("points") if isinstance(s.get("points"), list) else [])[:8]
                  if isinstance(p, list) and len(p) == 2 and all(isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= 3000 for v in p)]
        garde.update({k: v for k, v in (("couleur", couleur), ("epaisseur", epaisseur), ("texte", texte), ("points", points)) if v})
        if garde:
            styles.append({"de": s["de"], "a": s["a"], **garde})
    return {"noeuds": noeuds, "liens": liens, "styles": styles, **({"images": utilises} if utilises else {})}


def nettoyer_tableau(brut: Any) -> Dict[str, Any]:
    """Tableau de bord remonté par un poste : textes courts, listes bornées ; rien d'autre n'est gardé."""
    brut = brut if isinstance(brut, dict) else {}

    def lignes(cle: str, n: int):
        v = brut.get(cle)
        return [SL.nettoyer_texte(x, 200) for x in v[:n] if isinstance(x, str) and x.strip()] if isinstance(v, list) else []

    reco = []
    for r in (brut.get("recommandations") if isinstance(brut.get("recommandations"), list) else [])[:12]:
        if isinstance(r, dict) and r.get("action") in ACTIONS:
            reco.append({"action": r["action"], "raison": SL.nettoyer_texte(r.get("raison"), 160)})
    return {"systeme": SL.nettoyer_texte(brut.get("systeme"), 120), "disques": lignes("disques", 20), "volumes": lignes("volumes", 30),
            "alertes": lignes("alertes", 20), "recommandations": reco}


def poste_public(p: Dict[str, Any]) -> Dict[str, Any]:
    """Jamais l'empreinte de la clé ni celle du matériel."""
    return {"id": p.get("id"), "nom": p.get("nom", ""), "site": p.get("site", ""), "machine": p.get("machine", ""), "version": p.get("version", ""),
            "lie": bool(p.get("empreinte")), "vu_le": p.get("vu_le"), "tableau": p.get("tableau") or {}, "cree_le": p.get("cree_le")}


def ordre_public(o: Dict[str, Any], maintenant: datetime) -> Dict[str, Any]:
    statut = o.get("statut")
    if statut in ("attente", "remis") and o.get("expire_le", "") < maintenant.astimezone(timezone.utc).isoformat():
        statut = "expire"
    return {"id": o.get("id"), "action": o.get("action"), "libelle": ACTIONS.get(o.get("action"), ("?", ""))[0], "statut": statut,
            "resultat": o.get("resultat", ""), "cree_le": o.get("cree_le"), "fini_le": o.get("fini_le"), "par": o.get("par", "")}
