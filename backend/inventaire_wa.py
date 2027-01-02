"""inventaire_wa.py — lot 722 : pointage d'inventaire par photos WhatsApp. Logique PURE (aucune base, aucun réseau).

Chaque photo est lue seule ; à la fin, les lectures de TOUTES les photos sont fusionnées ligne par ligne avant d'être reportées dans le JSON
d'Aizenta par `ocr_pointage.appliquer_lectures`. Ainsi une page reprise, ou comptée en deux passages (salle puis magasin), se complète :
la dernière valeur NON VIDE gagne, une case vide n'efface rien, la péremption la plus proche est gardée, et un désaccord est signalé.
"""
from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional, Tuple

import ocr_pointage as O

CHAMPS = ("inv_mag", "inv_sv")


def _cle(ligne: dict) -> Tuple[Any, str]:
    return (O._entier(ligne.get("n_ordre")), O._norm(str(ligne.get("libelle") or "")))


def fusionner_lectures(photos: List[dict], resoudre: Optional[Callable[[dict], Optional[int]]] = None) -> Tuple[List[dict], List[dict]]:
    """photos : [{"nom": "photo 3 (Awa)", "pages": [...]}] dans l'ordre d'arrivée. Renvoie (pages à appliquer, désaccords)."""
    lignes: Dict[Tuple[Any, str], dict] = {}
    desaccords: List[dict] = []
    entetes: List[dict] = []
    for photo in photos:
        for page in photo.get("pages") or []:
            entetes.append({"page": photo["nom"], "titre": page.get("titre"), "compteur": page.get("compteur"),
                            "annotations": page.get("annotations"), "nombre_de_lignes_pied": page.get("nombre_de_lignes_pied"), "lignes": []})
            for lue in page.get("lignes") or []:
                # Lot 727 — un même produit lu sur la liste numérotée (salle) et sur une liste sans N° (magasin) = UNE ligne
                chrono = resoudre(lue) if resoudre else None
                cle = (chrono, "") if chrono is not None else _cle(lue)
                ancienne = lignes.get(cle)
                if ancienne is None:
                    lignes[cle] = {**lue, "_page": photo["nom"]}
                    continue
                for champ in CHAMPS:
                    nouvelle = lue.get(champ)
                    if nouvelle is None:
                        continue
                    if ancienne.get(champ) is not None and O._entier(ancienne[champ]) != O._entier(nouvelle):
                        desaccords.append({"n_ordre": cle[0], "libelle": lue.get("libelle"), "champ": "magasin" if champ == "inv_mag" else "salle",
                                           "avant": ancienne[champ], "apres": nouvelle, "photos": [ancienne["_page"], photo["nom"]]})
                    ancienne[champ] = nouvelle
                    ancienne["_page"] = photo["nom"]
                    ancienne["incertain"] = bool(ancienne.get("incertain") or lue.get("incertain"))
                    ancienne["note"] = lue.get("note") or ancienne.get("note")
                per = lue.get("peremption")
                if per:
                    deja = O.peremption_vers_hfsql(ancienne.get("peremption") or "")
                    neuve = O.peremption_vers_hfsql(per)
                    if not deja or (neuve and neuve < deja):
                        ancienne["peremption"] = per
    par_ligne = [{"page": l["_page"], "lignes": [l]} for l in lignes.values()]
    return entetes + par_ligne, desaccords


def comptee(ligne: dict) -> bool:
    return any(ligne.get(c) is not None for c in ("inv_mag", "inv_sv", "quantite"))


def bilan_photo(pages: List[dict]) -> Dict[str, Any]:
    """Ce qu'on répond à l'expéditeur : nombre de lignes lues, comptées, N° couverts, lignes à revoir."""
    lignes = [l for p in pages for l in (p.get("lignes") or [])]
    numeros = sorted(n for n in (O._entier(l.get("n_ordre")) for l in lignes) if n is not None)
    douteux = sorted(n for n in (O._entier(l.get("n_ordre")) for l in lignes if l.get("incertain")) if n is not None)
    sans_titre = any(any(l.get("quantite") is not None for l in p.get("lignes") or []) and not O.zone_du_titre(p.get("titre")) for p in pages)
    return {"sans_titre": sans_titre, "lues": len(lignes), "comptees": sum(1 for l in lignes if comptee(l)),
            "premier": numeros[0] if numeros else None, "dernier": numeros[-1] if numeros else None, "douteux": douteux}


def message_photo(numero: int, b: Dict[str, Any]) -> str:
    if not b["lues"]:
        return (f"Photo {numero} : je n'ai reconnu aucune ligne de la liste. Reprenez la page entière, bien à plat et nette, puis renvoyez-la.")
    etendue = f" (N° {b['premier']} à {b['dernier']})" if b["premier"] is not None else ""
    texte = f"Photo {numero} lue : {b['lues']} lignes{etendue}, {b['comptees']} avec une quantité."
    if b.get("sans_titre"):
        texte += "\nCette page ne dit pas la zone : elle est comptée au MAGASIN, sauf si votre page titrée dit la salle de vente."
    if b["douteux"]:
        texte += "\nÀ vérifier sur la feuille : N° " + ", ".join(map(str, b["douteux"][:20])) + (" …" if len(b["douteux"]) > 20 else "") + "."
    if b["comptees"] == 0:
        texte += "\nAucune quantité lue : si la page est remplie, reprenez la photo de plus près."
    return texte


def assembler(json_bytes: bytes, photos: List[dict], nom_json: str) -> Dict[str, Any]:
    """JSON complété, rapport, compte rendu et état d'avancement, à partir de toutes les photos lues."""
    doc = O.charger_json_inventaire(json_bytes)
    index = O.IndexInventaire(doc[O.CLE_TABLE])

    def _chrono(lue: dict) -> Optional[int]:
        cible = index.trouver(str(lue.get("libelle") or ""), O._entier(lue.get("n_ordre")))[0]
        return cible["Chrono"] if cible else None

    # Lot 728 — la zone d'une liste simple vient du titre, page après page d'un MÊME compteur
    par_compteur: Dict[Any, List[Tuple[int, int, dict]]] = {}
    for i, photo in enumerate(photos):
        for j, page in enumerate(photo.get("pages") or []):
            par_compteur.setdefault(photo.get("qui"), []).append((i, j, page))
    zonees: Dict[Tuple[int, int], dict] = {}
    for suite in par_compteur.values():
        for (i, j, _), page in zip(suite, O.repartir_quantites([p for _, _, p in suite])):
            zonees[(i, j)] = page
    preparees = [{**photo, "pages": [zonees[(i, j)] for j in range(len(photo.get("pages") or []))]} for i, photo in enumerate(photos)]
    pages, desaccords = fusionner_lectures(preparees, _chrono)
    complet, rapport = O.appliquer_lectures(doc, pages, code_attendu=nom_json)
    for d in desaccords:
        texte = (f"N° {d['n_ordre']} « {d['libelle']} » : deux photos différentes en {d['champ']} ({d['avant']} puis {d['apres']}, "
                 f"{' et '.join(d['photos'])}) ; la dernière est gardée")
        rapport.ajouter("a_verifier", texte, d["n_ordre"], d["photos"][1], type="note", texte=texte)
    # Lot 731 — N° lus sur des pages numérotées (avec ou sans quantité) : ils disent quelles pages de la liste sont arrivées
    numerotes = {_chrono(l) for photo in photos for page in photo.get("pages") or [] for l in page.get("lignes") or []
                 if O._entier(l.get("n_ordre")) is not None} - {None}
    # Lot 733 — chaque feuille lue : qui l'a envoyée et les N° de ses lignes numérotées
    feuilles = [{"expediteur": photo.get("expediteur") or photo["nom"],
                 "chronos": [c for c in (_chrono(l) for l in page.get("lignes") or [] if O._entier(l.get("n_ordre")) is not None) if c is not None],
                 "sans_numero": any(O._entier(l.get("n_ordre")) is None for l in page.get("lignes") or [])}
                for photo in photos for page in photo.get("pages") or []]
    total = len(doc[O.CLE_TABLE])
    pointes = set(rapport.chronos_pointes)
    restants = [l["Chrono"] for l in doc[O.CLE_TABLE] if l["Chrono"] not in pointes]
    return {"json": O.json_windev(complet), "rapport": rapport.as_dict(),
            "compte_rendu": O.synthese_detaillee(rapport, doc, complet, nb_pages=len(photos)),
            "total": total, "comptees": len(pointes), "restants": sorted(restants), "numerotes": sorted(numerotes), "feuilles": feuilles}


def lire_plan_pages(pdf: bytes) -> List[List[int]]:
    """Lot 731 — « Liste de pointage » vierge (PDF) → les N° Ordre imprimés sur chaque page. Le N° est à droite de « __/__ »
    (il peut être coupé en deux : « 1 162 »). Lève ValueError si le fichier n'est pas cette liste."""
    import fitz
    try:
        document = fitz.open(stream=pdf, filetype="pdf")
    except Exception as exc:  # noqa: BLE001 — PyMuPDF a ses propres erreurs
        raise ValueError("Ce fichier n'est pas un PDF lisible.") from exc
    plan: List[List[int]] = []
    with document:
        for page in document:
            mots = page.get_text("words")          # (x0, y0, x1, y1, mot, …)
            numeros = []
            for m in mots:
                if m[4] != "__/__":
                    continue
                milieu = (m[1] + m[3]) / 2
                droite = sorted((d for d in mots if d[0] >= m[2] and abs((d[1] + d[3]) / 2 - milieu) < 4), key=lambda d: d[0])
                chiffres = "".join(d[4] for d in droite if d[4].isdigit())
                if chiffres:
                    numeros.append(int(chiffres))
            plan.append(numeros)
    if not any(plan):
        raise ValueError("Aucun N° Ordre trouvé : chargez la « Liste de pointage » vierge imprimée par Aizenta.")
    return plan


def etat_des_pages(plan: List[List[int]], lus: List[int]) -> Dict[str, Any]:
    """Page reçue : au moins la moitié de ses lignes lues. Moins : incomplète. Aucune : manquante."""
    vus = set(lus)
    recues, incompletes, manquantes = [], [], []
    for rang, numeros in enumerate(plan, 1):
        if not numeros:
            continue
        n = len(vus.intersection(numeros))
        (recues if 2 * n >= len(numeros) else incompletes if n else manquantes).append(rang)
    return {"total": len(recues) + len(incompletes) + len(manquantes), "recues": len(recues),
            "liste": plages(recues, 120), "incompletes": plages(incompletes, 60), "manquantes": plages(manquantes, 60)}


def texte_des_pages(e: Dict[str, Any]) -> str:
    """Lot 733 — réponse à « état » : la liste des pages reçues (et celles à reprendre), rien de plus."""
    texte = f"\nPages reçues ({e['recues']} sur {e['total']}) : {e['liste'] or 'aucune'}"
    if e["incompletes"]:
        texte += f"\nPages incomplètes (à reprendre) : {e['incompletes']}"
    return texte


def par_expediteur(photos: List[dict], feuilles: List[dict], plan: Optional[List[List[int]]], avec_photos: bool = True) -> List[str]:
    """Lot 733 — une ligne par expéditeur : nombre de photos, pages de la liste couvertes (ou N° si la liste PDF manque),
    feuilles sans numéro (liste magasin) et photos non lues. Une feuille compte pour la page qui contient le plus de ses N°."""
    noms = list(dict.fromkeys(p["nom"] for p in photos))
    sortie = []
    for nom in noms:
        siennes = [p for p in photos if p["nom"] == nom]
        lues = [f for f in feuilles if f["expediteur"] == nom]
        details = []
        numerotees = [f for f in lues if f["chronos"]]
        if plan and numerotees:
            pages = set()
            for f in numerotees:
                communs = [len(set(f["chronos"]).intersection(numeros)) for numeros in plan]
                if max(communs, default=0):
                    pages.add(communs.index(max(communs)) + 1)
            details.append("page(s) " + plages(sorted(pages), 40))
        elif numerotees:
            details.append("N° " + plages(sorted({c for f in numerotees for c in f["chronos"]}), 12))
        simples = sum(1 for f in lues if not f["chronos"] and f["sans_numero"])
        if simples:
            details.append(f"{simples} feuille(s) sans numéro")
        non_lues = sum(1 for p in siennes if p.get("etat") != "lue")
        if non_lues:
            details.append(f"{non_lues} non lue(s)")
        if avec_photos:
            sortie.append(f"{nom} : {len(siennes)} photo(s)" + (" — " + " ; ".join(details) if details else ""))
        elif details:
            sortie.append(f"{nom} : " + " ; ".join(details))
    return sortie


def plages(numeros: List[int], maximum: int = 25) -> str:
    """[1,2,3,7] → « 1 à 3, 7 » (les trous de numérotation restent visibles)."""
    blocs: List[List[int]] = []
    for n in numeros:
        if blocs and n == blocs[-1][1] + 1:
            blocs[-1][1] = n
        else:
            blocs.append([n, n])
    textes = [str(a) if a == b else f"{a} à {b}" for a, b in blocs]
    return ", ".join(textes[:maximum]) + (" …" if len(textes) > maximum else "")


def lire_correspondants(texte: str, normaliser) -> Tuple[List[dict], List[str]]:
    """Une ligne « numéro ; prénom » (ou « numéro prénom ») → [{numero (chiffres), nom}], et les lignes refusées."""
    sortie, refus, vus = [], [], set()
    for brute in (texte or "").splitlines():
        ligne = brute.strip()
        if not ligne:
            continue
        i = 0
        while i < len(ligne) and (ligne[i].isdigit() or ligne[i] in "+ .-()"):
            i += 1
        chiffres = "".join(c for c in (normaliser(ligne[:i]) or "") if c.isdigit())
        if len(chiffres) < 10:
            refus.append(ligne)
        elif chiffres not in vus:
            vus.add(chiffres)
            sortie.append({"numero": chiffres, "nom": ligne[i:].strip(" ;:,-\t")[:60] or f"…{chiffres[-2:]}"})
    return sortie, refus
