"""inventaire_aizenta.py — lot 743 : écrire le pointage compté dans Aizenta, à distance. Logique PURE (aucune base, aucun réseau).

La table d'Aizenta est « DInventaire » (précisé par le propriétaire, lot 744) : une ligne par produit et par inventaire (Numero, Chrono, Code Produit, IMagasin, ISalle,
IPeremption). Règles : seules les lignes COMPTÉES sont écrites ; une ligne déjà saisie à la pharmacie n'est jamais écrasée.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

TABLE = "[DInventaire]"
PAGE = 200
CHAMPS = (("IMagasin", "magasin"), ("ISalle", "salle"))


def _texte(valeur: Any) -> str:
    """Texte SQL entre apostrophes (apostrophes doublées, retours à la ligne retirés)."""
    return "'" + re.sub(r"[\r\n\t]+", " ", str(valeur)).replace("'", "''") + "'"


def _nombre(valeur: Any) -> float:
    try:
        return float(str(valeur or "0").replace("\u00a0", "").replace(" ", "").replace(",", "."))
    except ValueError:
        return 0.0


def _ecrit(valeur: float) -> str:
    return str(int(valeur)) if valeur == int(valeur) else f"{valeur:.2f}"


def numero_propre(numero: str) -> str:
    """Numéro d'inventaire d'Aizenta (6 caractères au plus) ; chaîne vide s'il n'est pas utilisable."""
    n = str(numero or "").strip()
    return n if re.fullmatch(r"[A-Za-z0-9_-]{1,6}", n) else ""


def sql_cloture(numero: str) -> str:
    """Lot 748 — l'entête de l'inventaire : on n'écrit dans DInventaire que s'il n'est pas clôturé."""
    return f"SELECT [Clôturé] FROM [Inventory] WHERE Numero = {_texte(numero)}"


def est_ouvert(lignes: List[List[str]]) -> bool:
    """Vrai seulement si l'entête existe et dit « non clôturé » : au moindre doute, rien n'est écrit."""
    return len(lignes) == 1 and bool(lignes[0]) and str(lignes[0][0]).strip().lower() in ("0", "false", "faux", "non")


def sql_chercher_numero(code_produit: str) -> str:
    return f"SELECT Numero, Chrono FROM {TABLE} WHERE [Code Produit] = {_texte(code_produit)}"


def choisir_numero(lignes: List[List[str]], chrono: int, nom_campagne: str) -> List[str]:
    """Inventaires d'Aizenta qui contiennent ce produit au même rang ; ceux dont le numéro figure dans le nom passent devant."""
    chiffres = re.findall(r"\d+", nom_campagne or "")
    trouves = [str(l[0]).strip() for l in lignes if len(l) > 1 and int(_nombre(l[1])) == chrono]
    proches = [n for n in trouves if any(re.sub(r"\D", "", n).lstrip("0") == c.lstrip("0") for c in chiffres)]
    return list(dict.fromkeys(proches or trouves))


def sql_lire(numero: str, decalage: int) -> str:
    return (f"SELECT Chrono, [Code Produit], IMagasin, ISalle, IPeremption, Saisie_par FROM {TABLE} "
            f"WHERE Numero = {_texte(numero)} ORDER BY Chrono LIMIT {PAGE} OFFSET {int(decalage)}")


def comptees(doc: Dict[str, Any], restants: List[int]) -> List[dict]:
    """Lignes du JSON complété qui ont été comptées (les autres ne sont jamais écrites)."""
    absents = set(restants)
    return [l for l in doc["REQ_DétailInventaire"] if l["Chrono"] not in absents]


def planifier(lignes: List[dict], aizenta: List[List[str]], deja_envoyees: Dict[str, dict], avec_peremption: bool = False,
              corrigees: Optional[Dict[int, dict]] = None) -> Dict[str, Any]:
    """Compare le pointage à ce qu'Aizenta contient : quoi écrire, quoi laisser, et les anciennes valeurs (copie de sécurité)."""
    actuelles = {int(_nombre(l[0])): {"code": str(l[1]).strip(), "IMagasin": _nombre(l[2]), "ISalle": _nombre(l[3]),
                                      "IPeremption": str(l[4] or "").strip(), "Saisie_par": str(l[5] or "").strip()} for l in aizenta if len(l) > 5}
    r: Dict[str, Any] = {"a_ecrire": [], "identiques": 0, "deja_saisies": [], "absentes": [], "codes_differents": []}
    for ligne in lignes:
        chrono, code = int(ligne["Chrono"]), str(ligne.get("Code_Produit") or "").strip()
        a = actuelles.get(chrono)
        if a is None:
            r["absentes"].append(chrono)
            continue
        if a["code"] != code:
            r["codes_differents"].append(chrono)
            continue
        voulu = {champ: _nombre(ligne.get(champ)) for champ, _ in CHAMPS}
        correction = (corrigees or {}).get(chrono)
        if correction:                                   # lot 749 : correction validée à la main
            _corriger(r, ligne, code, a, voulu, correction, deja_envoyees.get(str(chrono)) or {})
            continue
        # Un zéro compté n'efface jamais une valeur d'Aizenta : seules les quantités non nulles et différentes sont écrites
        change: Dict[str, Any] = {c: v for c, v in voulu.items() if v and v != a[c]}
        peremption = str(ligne.get("Peremption1") or "").strip()
        if avec_peremption and peremption and peremption != a["IPeremption"]:
            change["IPeremption"] = peremption[:10]
        if not change:
            r["identiques"] += 1
            continue
        # Saisie faite à la pharmacie : des valeurs (ou un nom) qui ne viennent pas d'un envoi précédent de SAWALI
        envoyee = deja_envoyees.get(str(chrono)) or {}
        saisie = any(a[c] and a[c] != envoyee.get(c) and a[c] != voulu[c] for c, _ in CHAMPS) or (a["Saisie_par"] and not envoyee)
        if saisie:
            r["deja_saisies"].append({"chrono": chrono, "libelle": ligne.get("Libellé"), "aizenta": [a["IMagasin"], a["ISalle"]],
                                      "pointage": [voulu["IMagasin"], voulu["ISalle"]]})
            continue
        r["a_ecrire"].append({"chrono": chrono, "code": code, "libelle": ligne.get("Libellé"), "valeurs": change,
                              "avant": {"IMagasin": a["IMagasin"], "ISalle": a["ISalle"], "IPeremption": a["IPeremption"]}})
    return r


def sql_ecrire(numero: str, ligne: Dict[str, Any]) -> str:
    """Une instruction par ligne, visant UNE ligne : numéro d'inventaire + rang + code produit."""
    poses = ", ".join(f"{champ} = {_texte(v) if champ == 'IPeremption' else _ecrit(v)}" for champ, v in ligne["valeurs"].items())
    return f"UPDATE {TABLE} SET {poses} WHERE Numero = {_texte(numero)} AND Chrono = {int(ligne['chrono'])} AND [Code Produit] = {_texte(ligne['code'])}"


def _corriger(r: Dict[str, Any], ligne: dict, code: str, a: dict, voulu: dict, correction: dict, envoyee: dict) -> None:
    """Lot 749 — une correction validée remplace la valeur, zéro compris ; une valeur changée directement dans Aizenta est protégée."""
    change: Dict[str, Any] = {}
    directe = False
    for champ, _ in CHAMPS:
        if champ not in correction["champs"] or voulu[champ] == a[champ]:
            continue
        change[champ] = voulu[champ]
        # Intacte : encore la valeur comptée avant correction, celle que SAWALI a envoyée, ou jamais remplie
        references = {_nombre(correction["avant"].get(champ)), envoyee.get(champ)}
        directe = directe or not (a[champ] in references or (champ not in envoyee and not a[champ]))
    peremption = str(ligne.get("Peremption1") or "").strip()
    if "IPeremption" in correction["champs"] and peremption != a["IPeremption"]:
        change["IPeremption"] = peremption[:10]
        directe = directe or a["IPeremption"] not in ("", str(correction["avant"].get("Peremption1") or "").strip(), envoyee.get("IPeremption"))
    if not change:
        r["identiques"] += 1
    elif directe:
        r["deja_saisies"].append({"chrono": int(ligne["Chrono"]), "libelle": ligne.get("Libellé"), "aizenta": [a["IMagasin"], a["ISalle"]],
                                  "pointage": [voulu["IMagasin"], voulu["ISalle"]]})
    else:
        r["a_ecrire"].append({"chrono": int(ligne["Chrono"]), "code": code, "libelle": ligne.get("Libellé"), "valeurs": change,
                              "avant": {"IMagasin": a["IMagasin"], "ISalle": a["ISalle"], "IPeremption": a["IPeremption"]}})


def exemple_peremption(aizenta: List[List[str]]) -> Optional[str]:
    """Une péremption déjà présente dans Aizenta : elle montre le format attendu."""
    return next((str(l[4]).strip() for l in aizenta if len(l) > 5 and str(l[4] or "").strip()), None)


def resume(plan: Dict[str, Any], numero: str, total_comptees: int) -> str:
    return (f"Aizenta, inventaire {numero} : {total_comptees} lignes comptées. À écrire : {len(plan['a_ecrire'])}. "
            f"Déjà identiques : {plan['identiques']}. Saisies à la pharmacie (non touchées) : {len(plan['deja_saisies'])}. "
            f"Introuvables : {len(plan['absentes']) + len(plan['codes_differents'])}.")


def en_csv(aizenta: List[List[str]]) -> bytes:
    """Lot 745 — contenu d'Aizenta lu à la comparaison, ouvrable dans Excel (les débuts de formule sont neutralisés)."""
    def _cellule(v: Any) -> str:
        t = re.sub(r"[;\r\n]+", " ", str(v if v is not None else ""))
        return "'" + t if t[:1] in ("=", "+", "@") else t
    lignes = ["Chrono;Code Produit;IMagasin;ISalle;IPeremption;Saisie_par"] + [";".join(_cellule(v) for v in l) for l in aizenta]
    return ("\ufeff" + "\r\n".join(lignes)).encode("utf-8")
