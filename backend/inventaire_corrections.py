"""inventaire_corrections.py — lot 749 : pages d'écarts corrigées à la main.

Seules les écritures MANUSCRITES sont relevées (les chiffres imprimés sont ignorés). Rien n'est appliqué tout seul : chaque lecture est une
PROPOSITION qu'une personne valide, modifie ou refuse. Une correction validée REMPLACE la quantité comptée, y compris par zéro."""
from __future__ import annotations

from typing import Any, Dict, List, Optional

import ocr_pointage as O
from ocr_core.engine import call_llm, parse_json

CHAMPS = (("inv_mag", "IMagasin"), ("inv_sv", "ISalle"))

CONSIGNE = """Tu lis la photo d'une page d'écarts d'inventaire de pharmacie : une liste imprimée que des agents ont corrigée à la main,
chacun à sa façon. Relève UNIQUEMENT les écritures manuscrites ; ignore toutes les valeurs imprimées.
Pour chaque ligne portant une écriture manuscrite, donne : n_ordre (numéro imprimé de la ligne, ou null), libelle (produit imprimé),
inv_mag (quantité manuscrite pour le magasin, ou null), inv_sv (quantité manuscrite pour la salle de vente, ou null), peremption
(date manuscrite « MM/AAAA », ou null), manuscrit (tout ce qui est écrit à la main sur la ligne, tel quel), incertain (true/false), note.
Règles : un chiffre barré puis réécrit = le dernier ; un zéro écrit = 0 ; une simple coche ne donne aucune quantité ; si tu ne sais pas
à quelle colonne appartient un chiffre, laisse inv_mag et inv_sv à null, mets incertain à true et explique dans note. Ne devine jamais.
Réponds seulement en JSON : {"lignes": [ … ]}"""


async def lire(images: List[bytes], nom: str, model_id: str) -> List[dict]:
    """Lecture des écritures manuscrites, page par page."""
    from ocr_core import get_model
    modele = get_model(model_id)
    lignes: List[dict] = []
    for i, image in enumerate(images, start=1):
        reponse, _, _ = await call_llm(modele, CONSIGNE, "", [image], f"{nom} p.{i}", max_tokens=32000)
        donnees = parse_json(reponse)
        if not isinstance(donnees, dict) or not isinstance(donnees.get("lignes"), list):
            raise ValueError("réponse de l'IA inexploitable")
        lignes += [l for l in donnees["lignes"] if isinstance(l, dict)]
    return lignes


def _quantite(v: Any) -> Optional[int]:
    q = O._entier(v) if v not in (None, "") else None
    return q if q is not None and q >= 0 else None


def proposer(lues: List[dict], doc: Dict[str, Any]) -> List[dict]:
    """Chaque ligne lue est rapprochée d'un produit du JSON ; au moindre doute elle est marquée « incertain »."""
    index = O.IndexInventaire(doc[O.CLE_TABLE])
    sortie = []
    for l in lues:
        libelle, n = str(l.get("libelle") or ""), O._entier(l.get("n_ordre"))
        cible, methode, _ = index.trouver(libelle, n)
        propose = {"inv_mag": _quantite(l.get("inv_mag")), "inv_sv": _quantite(l.get("inv_sv")), "peremption": str(l.get("peremption") or "")[:10]}
        sans_valeur = propose["inv_mag"] is None and propose["inv_sv"] is None and not propose["peremption"]
        sortie.append({**propose, "chrono": cible["Chrono"] if cible else None, "n_lu": n, "libelle_lu": libelle[:120],
                       "libelle": (cible or {}).get("Libellé") or libelle[:120], "manuscrit": str(l.get("manuscrit") or "")[:200],
                       "incertain": bool(l.get("incertain")) or not cible or sans_valeur or methode in ("approche", "conditionnement"),
                       "note": str(l.get("note") or "")[:200]})
    return sortie


def appliquer(doc: Dict[str, Any], validees: List[dict]) -> Dict[int, dict]:
    """Reporte les corrections validées (dans l'ordre de validation) sur le JSON. Renvoie, par rang, les champs corrigés et l'ancienne valeur."""
    lignes = {l["Chrono"]: l for l in doc[O.CLE_TABLE]}
    corrigees: Dict[int, dict] = {}
    for c in validees:
        ligne = lignes.get(c.get("chrono"))
        if ligne is None:
            continue
        note = corrigees.setdefault(ligne["Chrono"], {"champs": [], "avant": {k: ligne.get(k) for k in ("IMagasin", "ISalle", "Peremption1")}})
        for lu, champ in CHAMPS:
            if c.get(lu) is not None:
                ligne[champ] = int(c[lu])
                note["champs"].append(champ)
        date = O.peremption_vers_hfsql(c.get("peremption")) if c.get("peremption") else None
        if date:
            ligne["Peremption1"] = date
            note["champs"].append("IPeremption")
        O.recalculer_diff(ligne)
    return {k: v for k, v in corrigees.items() if v["champs"]}
