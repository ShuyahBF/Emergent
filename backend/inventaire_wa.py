"""inventaire_wa.py — lot 722 : pointage d'inventaire par photos WhatsApp. Logique PURE (aucune base, aucun réseau).

Chaque photo est lue seule ; à la fin, les lectures de TOUTES les photos sont fusionnées ligne par ligne avant d'être reportées dans le JSON
d'Aizenta par `ocr_pointage.appliquer_lectures`. Ainsi une page reprise, ou comptée en deux passages (salle puis magasin), se complète :
la dernière valeur NON VIDE gagne, une case vide n'efface rien, la péremption la plus proche est gardée, et un désaccord est signalé.
"""
from __future__ import annotations

import re
import unicodedata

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
    feuilles = [{"expediteur": photo.get("expediteur") or photo["nom"], "pied": page.get("pied"),
                 "chronos": [c for c in (_chrono(l) for l in page.get("lignes") or [] if O._entier(l.get("n_ordre")) is not None) if c is not None],
                 "sans_numero": any(O._entier(l.get("n_ordre")) is None for l in page.get("lignes") or []),
                 # lot 750 : tous les produits de la feuille, numérotée ou non (question « saisie » par WhatsApp)
                 "tous": [c for c in (_chrono(l) for l in page.get("lignes") or []) if c is not None]}
                for photo in photos for page in photo.get("pages") or []]
    total = len(doc[O.CLE_TABLE])
    pointes = set(rapport.chronos_pointes)
    restants = [l["Chrono"] for l in doc[O.CLE_TABLE] if l["Chrono"] not in pointes]
    return {"json": O.json_windev(complet), "rapport": rapport.as_dict(),
            "compte_rendu": O.synthese_detaillee(rapport, doc, complet, nb_pages=len(photos)),
            "total": total, "comptees": len(pointes), "restants": sorted(restants), "numerotes": sorted(numerotes), "feuilles": feuilles}


def _pied(feuille: dict) -> Tuple[Optional[int], Optional[int]]:
    """« 2/117 » (imprimé en bas de la feuille) → (2, 117) ; (None, None) si absent ou incohérent."""
    trouve = re.search(r"(\d{1,4})\s*/\s*(\d{1,4})\s*$", str(feuille.get("pied") or ""))
    if not trouve:
        return None, None
    page, total = int(trouve.group(1)), int(trouve.group(2))
    return (page, total) if 1 <= page <= total else (None, None)


def etat_des_pages(feuilles: List[dict]) -> Dict[str, Any]:
    """Lot 734 — pages reçues d'après le bas de chaque feuille. La liste d'inventaire (avec N° Ordre) et la liste
    « magasin » (sans numéro de ligne) ont chacune leur propre pagination."""
    principales = [_pied(f) for f in feuilles if f["chronos"]]
    magasin = [_pied(f) for f in feuilles if not f["chronos"] and f["sans_numero"]]
    totaux_mag = [t for _, t in magasin if t]
    total_mag = max(set(totaux_mag), key=totaux_mag.count) if totaux_mag else 0
    manque_mag = sorted(set(range(1, total_mag + 1)) - {p for p, t in magasin if p and t == total_mag})
    totaux = [t for _, t in principales if t]
    total = max(set(totaux), key=totaux.count) if totaux else 0
    recues = sorted({p for p, t in principales if p and t == total})
    return {"total": total, "recues": len(recues), "liste": plages(recues, 120),
            "manquantes": plages(sorted(set(range(1, total + 1)) - set(recues)), 60),
            "magasin": ", ".join(f"{p}/{t}" for p, t in sorted({x for x in magasin if x[0]})),
            "magasin_manquantes": plages(manque_mag, 60), "magasin_total": total_mag,
            "sans_numero_de_page": sum(1 for p, _ in principales + magasin if not p)}


def texte_des_pages(e: Dict[str, Any]) -> str:
    """Réponse à « état » : pages reçues puis pages manquantes, nommées une à une (lot 745)."""
    texte = f"\nPages reçues ({e['recues']} sur {e['total']}) : {e['liste']}" if e["total"] else "\nPages reçues : aucun numéro de page lu"
    if e["total"]:
        texte += f"\nPages manquantes : {e['manquantes'] or 'aucune'}"
    if e["magasin"]:
        texte += f"\nListe magasin : pages {e['magasin']}"
        if e["magasin_total"]:
            texte += f"\nMagasin, pages manquantes : {e['magasin_manquantes'] or 'aucune'}"
    if e["sans_numero_de_page"]:
        texte += f"\n{e['sans_numero_de_page']} feuille(s) dont le bas de page n'a pas été lu."
    return texte


def par_expediteur(photos: List[dict], feuilles: List[dict], avec_photos: bool = True) -> List[str]:
    """Une ligne par expéditeur : pages reçues (liste d'inventaire, puis liste magasin), et photos non lues."""
    sortie = []
    for nom in dict.fromkeys(p["nom"] for p in photos):
        siennes = [p for p in photos if p["nom"] == nom]
        e = etat_des_pages([f for f in feuilles if f["expediteur"] == nom])
        details = []
        if e["liste"]:
            details.append("pages " + e["liste"])
        if e["magasin"]:
            details.append("magasin " + e["magasin"])
        if e["sans_numero_de_page"]:
            details.append(f"{e['sans_numero_de_page']} sans numéro de page")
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


def dossier_sur(texte: str, secours: str = "sans-nom") -> str:
    """Lot 737 — nom de dossier ou de fichier sans accents ni signes (rangement R2)."""
    brut = unicodedata.normalize("NFD", str(texte or "")).encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Za-z0-9]+", "-", brut).strip("-")[:60] or secours


def chemin_page(campagne: dict, rang: int, expediteur: str, identifiant: str, extension: str) -> str:
    """Lot 737 — inventaire-pages/<client>/<inventaire>/<numéro>-<compteur>-<suffixe>.<extension>."""
    client = campagne.get("client") or {}
    return "/".join(["inventaire-pages", dossier_sur(client.get("code") or client.get("nom"), "sans-client"),
                     f"{dossier_sur(campagne.get('nom'), 'inventaire')}-{str(campagne.get('id'))[:6]}",
                     f"{rang:03d}-{dossier_sur(expediteur)}-{identifiant[:6]}.{extension}"])


def limite_du_compte_ia(erreur: str) -> bool:
    """Lot 742 — refus pour limite de dépense ou crédit épuisé : la photo n'y est pour rien."""
    t = str(erreur or "").lower()
    return any(m in t for m in ("usage limits", "credit balance", "spending limit"))


MESSAGE_LIMITE = "La lecture est arrêtée : la limite du compte IA est atteinte. Vos photos sont gardées ; prévenez le responsable."
