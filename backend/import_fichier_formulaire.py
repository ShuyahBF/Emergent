"""Lot 566 — « Importer un formulaire (fichier) » : contrôle d'une définition de formulaire reçue en JSON.

Ce module est PUR (aucun accès à la base ni au réseau) : il reçoit le contenu du fichier déjà décodé et renvoie
la structure propre à enregistrer, ou lève ValueError avec un message clair en français.

Format attendu (le même que celui d'un formulaire de SAWALI) :
  {"title": "...", "description": "...",
   "pages": [{"id": "...", "title": "...",
              "fields": [{"id", "type", "label", "required", "options", "placeholder", "accept", "columns"}]}]}

Règles de prudence (le fichier vient de l'extérieur) :
  - seuls les champs connus sont repris, tout le reste est ignoré (jamais de champ interne : client, auteur, accès…) ;
  - les types de champ hors de la liste sont refusés (jamais transformés en silence) ;
  - les tailles sont bornées : rien n'est tronqué sans le dire, un fichier trop gros est refusé.
"""
from __future__ import annotations

import json
import re
from typing import Any, Callable, Dict, List

# Types de champ que l'éditeur de formulaires de SAWALI sait dessiner
TYPES_PERMIS = {"text", "textarea", "number", "boolean", "select", "multiselect", "date", "datetime", "email", "tel",
                "url", "location", "table", "file", "signature"}
TYPES_A_OPTIONS = {"select", "multiselect"}
TYPES_COLONNE = {"text", "number", "date"}

OCTETS_MAX = 500_000        # même plafond que la transmission aux plateformes (transmission_plateformes.TAILLE_MAX)
PAGES_MAX = 30
CHAMPS_MAX = 300            # sur l'ensemble du formulaire
OPTIONS_MAX = 100           # par champ
TITRE_MAX = 190
LIBELLE_MAX = 300
OPTION_MAX = 200
DESCRIPTION_MAX = 2000

_ID_SUR = re.compile(r"^[A-Za-z0-9_-]{1,40}$")


def _texte(valeur: Any, maxi: int) -> str:
    """Texte nettoyé (espaces de bord retirés), vide si la valeur n'est ni un texte ni un nombre."""
    if isinstance(valeur, bool) or not isinstance(valeur, (str, int, float)):
        return ""
    return str(valeur).strip()[:maxi]


def _entier(valeur: Any, defaut: int, mini: int, maxi: int) -> int:
    """Entier borné ; la valeur par défaut si ce n'est pas un nombre."""
    if isinstance(valeur, bool) or not isinstance(valeur, (int, float)):
        return defaut
    return max(mini, min(maxi, int(valeur)))


def _identifiant(brut: Any, pris: set, uuid_fn: Callable[[], str]) -> str:
    """Identifiant du fichier s'il est sûr et pas déjà pris, sinon un identifiant neuf."""
    ident = brut if isinstance(brut, str) and _ID_SUR.match(brut) and brut not in pris else uuid_fn()
    pris.add(ident)
    return ident


def _champ(brut: Any, ou: str, pris: set, uuid_fn: Callable[[], str]) -> Dict[str, Any]:
    """Contrôle UN champ ; `ou` situe l'erreur pour l'utilisateur (« page 2, champ 3 »)."""
    if not isinstance(brut, dict):
        raise ValueError(f"{ou} : un champ doit être un objet.")
    type_champ = _texte(brut.get("type"), 30)
    if type_champ not in TYPES_PERMIS:
        raise ValueError(f"{ou} : type de champ inconnu « {type_champ or '(vide)'} ». Types acceptés : {', '.join(sorted(TYPES_PERMIS))}.")
    libelle = _texte(brut.get("label"), LIBELLE_MAX)
    if not libelle:
        raise ValueError(f"{ou} : le libellé du champ est obligatoire.")
    col_start = _entier(brut.get("col_start"), 1, 1, 12)
    champ: Dict[str, Any] = {
        "id": _identifiant(brut.get("id"), pris, uuid_fn), "type": type_champ, "label": libelle,
        "required": brut.get("required") is True,
        "options": None, "placeholder": _texte(brut.get("placeholder"), LIBELLE_MAX) or None, "default_value": None,
        # grille de 12 colonnes : le champ ne déborde jamais (col_start + col_span <= 13)
        "col_start": col_start, "col_span": _entier(brut.get("col_span"), 12, 1, 13 - col_start),
        "row": _entier(brut.get("row"), 0, 0, 10_000), "columns": None, "accept": None,
    }
    if type_champ in TYPES_A_OPTIONS:
        options = brut.get("options")
        if not isinstance(options, list) or not options:
            raise ValueError(f"{ou} (« {libelle[:60]} ») : une liste d'options est obligatoire pour ce type de champ.")
        if len(options) > OPTIONS_MAX:
            raise ValueError(f"{ou} (« {libelle[:60]} ») : {len(options)} options, {OPTIONS_MAX} au maximum.")
        propres = [_texte(o, OPTION_MAX) for o in options]
        if not all(propres):
            raise ValueError(f"{ou} (« {libelle[:60]} ») : une option est vide ou n'est pas un texte.")
        # comparaison sans tenir compte des majuscules : « A » et « a » sont la même option pour qui répond
        if len({o.casefold() for o in propres}) != len(propres):
            raise ValueError(f"{ou} (« {libelle[:60]} ») : deux options portent le même texte.")
        champ["options"] = propres
    if type_champ == "table":
        colonnes, cles = [], set()
        for c in (brut.get("columns") if isinstance(brut.get("columns"), list) else [])[:12]:
            if not isinstance(c, dict) or not _texte(c.get("label"), 100):
                continue
            colonnes.append({"key": _identifiant(c.get("key"), cles, lambda: f"c{len(cles) + 1}"),
                             "label": _texte(c.get("label"), 100),
                             "type": c.get("type") if c.get("type") in TYPES_COLONNE else "text"})
        if not colonnes:
            raise ValueError(f"{ou} (« {libelle[:60]} ») : un tableau a besoin d'au moins une colonne (label).")
        champ["columns"] = colonnes
    if type_champ == "file":
        champ["accept"] = _texte(brut.get("accept"), 200) or None
    return champ


def controler(brut: Any, uuid_fn: Callable[[], str]) -> Dict[str, Any]:
    """Contrôle la définition complète. Renvoie {"structure": {title, description, pages}, "compte_rendu": {...}}."""
    if not isinstance(brut, dict):
        raise ValueError("Le fichier doit contenir un objet JSON décrivant le formulaire (titre et pages).")
    if len(json.dumps(brut, ensure_ascii=False, default=str).encode("utf-8")) > OCTETS_MAX:
        raise ValueError(f"Formulaire trop volumineux ({OCTETS_MAX // 1000} Ko au maximum).")
    titre = _texte(brut.get("title"), TITRE_MAX)
    if not titre:
        raise ValueError("Le titre du formulaire (« title ») est obligatoire.")
    pages_brutes = brut.get("pages")
    if not isinstance(pages_brutes, list) or not pages_brutes:
        raise ValueError("Le formulaire doit avoir au moins une page (« pages »).")
    if len(pages_brutes) > PAGES_MAX:
        raise ValueError(f"{len(pages_brutes)} pages : {PAGES_MAX} au maximum.")
    pages: List[Dict[str, Any]] = []
    ids_pages, ids_champs, nb_champs, par_type = set(), set(), 0, {}
    for i, p in enumerate(pages_brutes, start=1):
        if not isinstance(p, dict):
            raise ValueError(f"Page {i} : une page doit être un objet.")
        champs_bruts = p.get("fields") if isinstance(p.get("fields"), list) else []
        nb_champs += len(champs_bruts)
        if nb_champs > CHAMPS_MAX:
            raise ValueError(f"Plus de {CHAMPS_MAX} champs dans le formulaire : découpez-le en plusieurs formulaires.")
        champs = [_champ(c, f"Page {i}, champ {j}", ids_champs, uuid_fn) for j, c in enumerate(champs_bruts, start=1)]
        for c in champs:
            par_type[c["type"]] = par_type.get(c["type"], 0) + 1
        pages.append({"id": _identifiant(p.get("id"), ids_pages, uuid_fn),
                      "title": _texte(p.get("title"), TITRE_MAX) or f"Page {i}", "fields": champs})
    return {
        "structure": {"title": titre, "description": _texte(brut.get("description"), DESCRIPTION_MAX), "pages": pages},
        "compte_rendu": {"pages": len(pages), "champs": nb_champs, "par_type": par_type},
    }
