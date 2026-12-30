"""pointage_consultations.py — LECTURE DES PAGES DE POINTAGE DES CONSULTATIONS ET RECHERCHE DES REÇUS (lot 601, propriétaire 24/12/2026).

Les médecins notent sur une page : identité du patient, numéro (le N° DU PATIENT, colonne « Matricule » de VenteClinique, au lieu du reçu « R-… ») et le montant.
Ici la LOGIQUE PURE (aucune base, aucun réseau) :
  - comprendre la réponse de l'IA qui transcrit une photo ;
  - fabriquer les requêtes Biolog en lecture seule (DOSSIER EXAMEN → Patient, VenteClinique) ;
  - rapprocher chaque ligne manuscrite d'un reçu et dire ce qui reste douteux (jamais de choix silencieux).
"""
from __future__ import annotations

import io
import json
import re
import unicodedata
import uuid
from difflib import SequenceMatcher
from typing import Any, Dict, List, Optional

MAX_PHOTOS = 10
MAX_OCTETS_PHOTO = 12 * 1024 * 1024
MAX_LIGNES = 400
PAQUET = 30                       # numéros par requête distante (une réponse est limitée à 200 lignes)
LIGNES_REPONSE_MAX = 200

PROMPT_LECTURE = """Tu transcris une page manuscrite de pointage des consultations d'une clinique (Burkina Faso).
En tête : le nom du médecin et la date (jj/mm/aa). Chaque ligne : identité du patient, puis un numéro (numéro du patient, ou numéro de reçu s'il commence par « R- »),
puis parfois un montant en francs CFA (souvent au crayon, dans la marge de droite ; la page est penchée : suis bien chaque ligne).
Réponds UNIQUEMENT par un objet JSON, sans texte autour :
{"medecin": "", "date": "jj/mm/aaaa", "total_ecrit": null,
 "lignes": [{"patient": "NOM Prénoms", "numero": "117912", "montant": null, "doute": ""}]}
Recopie TOUS les chiffres du numéro : un « 1 » de tête est souvent fin ou collé au nom, ne l'omets pas ; les numéros d'une même page ont en général le même nombre de chiffres.
Règles : une entrée par ligne écrite, dans l'ordre ; ne devine jamais un montant absent (null) ; si un chiffre ou un nom est incertain, donne ta meilleure lecture et dis lequel dans "doute"."""


def _texte(v: Any, taille: int = 120) -> str:
    return re.sub(r"\s+", " ", str(v or "")).strip()[:taille]


def nombre(v: Any) -> Optional[float]:
    """Montant : « 5 000 », « 5000,0 » ou 5000 → 5000 ; None si vide ou illisible (jamais zéro inventé)."""
    t = re.sub(r"[^\d,.\-]", "", str(v if v is not None else "")).replace(",", ".")
    if not t:
        return None
    try:
        n = float(t)
    except ValueError:
        return None
    return int(n) if n == int(n) else n


def separer_numero(v: Any) -> Dict[str, str]:
    """Ce qui est écrit dans la 2e colonne : « R-… » = reçu, sinon numéro de dossier (chiffres seuls)."""
    t = re.sub(r"\s+", "", str(v or "")).upper()
    if t.startswith("R-") or (t.startswith("R") and t[1:].isdigit()):
        chiffres = re.sub(r"\D", "", t)
        return {"dossier": "", "reference_lue": f"R-{chiffres}" if chiffres else ""}
    chiffres = re.sub(r"\D", "", t)[:9]
    return {"dossier": chiffres, "reference_lue": ""}


def date_iso(v: Any) -> str:
    """« 15/12/26 », « 15-12-2026 », « 20261215… », « 2026-12-15T… » → « 2026-12-15 » ; vide si illisible."""
    t = str(v or "").strip()
    m = re.match(r"^(\d{4})-?(\d{2})-?(\d{2})", t)
    if not m:
        m2 = re.match(r"^(\d{1,2})\s*[/.\-]\s*(\d{1,2})\s*[/.\-]\s*(\d{2,4})", t)
        if not m2:
            return ""
        j, mo, a = int(m2.group(1)), int(m2.group(2)), int(m2.group(3))
        a = a + 2000 if a < 100 else a
    else:
        a, mo, j = int(m.group(1)), int(m.group(2)), int(m.group(3))
    return f"{a:04d}-{mo:02d}-{j:02d}" if 1 <= mo <= 12 and 1 <= j <= 31 and 2000 <= a <= 2100 else ""


def nouvelle_ligne(page: int, ordre: int, brut: Dict[str, Any]) -> Dict[str, Any]:
    """Une ligne propre, à partir de la lecture de l'IA ou d'une correction à l'écran (les résultats de recherche repartent à vide)."""
    n = separer_numero(brut.get("numero") if brut.get("numero") is not None else (brut.get("reference_lue") or brut.get("dossier")))
    return {"id": str(brut.get("id") or uuid.uuid4().hex[:12])[:40], "page": page, "ordre": ordre,
            "patient": _texte(brut.get("patient")).upper(), "dossier": n["dossier"], "reference_lue": n["reference_lue"],
            "montant": nombre(brut.get("montant")), "doute": _texte(brut.get("doute"), 200),
            "verdict": "", "remarques": [], "patient_biolog": "", "recus": [], "reference": "", "montant_recu": None, "date_recu": "", "nature": ""}


def lire_reponse_ia(texte: str) -> Dict[str, Any]:
    """Réponse de l'IA → {medecin, date, total_ecrit, lignes}. ValueError si ce n'est pas le JSON attendu."""
    m = re.search(r"\{.*\}", str(texte or ""), re.S)
    if not m:
        raise ValueError("réponse de l'IA illisible")
    d = json.loads(m.group(0))
    lignes = [l for l in (d.get("lignes") or []) if isinstance(l, dict)]
    if not lignes:
        raise ValueError("aucune ligne lue sur la photo")
    total = nombre(d.get("total_ecrit"))
    return {"medecin": _texte(d.get("medecin")).upper(), "date": date_iso(d.get("date")), "total_ecrit": total, "lignes": lignes[:MAX_LIGNES]}


# ------------------------------------------------------------------ lot 604 : numéro de départ et chiffres perdus
def numero_depart(v: Any) -> str:
    """Numéro de départ saisi par l'utilisateur (ou écrit en légende WhatsApp) : 4 à 9 chiffres, sinon vide."""
    m = re.search(r"(?<!\d)\d{4,9}(?!\d)", re.sub(r"(?<=\d)\s(?=\d)", "", str(v or "")))
    return m.group(0) if m else ""


def completer_numero(lu: str, depart: str) -> str:
    """Chiffres de tête perdus : « 55221 » avec le départ « 455000 » → « 455221 » (le complément le plus proche du départ)."""
    if not (str(lu).isdigit() and str(depart).isdigit()) or len(lu) >= len(depart):
        return lu
    tete = int(depart[:len(depart) - len(lu)])
    return min((f"{t}{lu}" for t in (tete - 1, tete, tete + 1) if t > 0), key=lambda n: abs(int(n) - int(depart)))


def candidats_numero(lu: str, depart: str, deduit: str) -> List[str]:
    """Le numéro tel qu'écrit, puis complété d'après le départ saisi ou déduit des autres lignes, puis avec un « 1 » de tête."""
    liste = [lu, completer_numero(lu, depart), completer_numero(lu, deduit)]
    if deduit and len(lu) < len(deduit):
        liste.append("1" + lu)
    return [n for n in dict.fromkeys(liste) if n and len(n) <= 9]


def depart_deduit(numeros: List[str]) -> str:
    """Sans numéro de départ : le numéro médian parmi les plus longs (au moins 3) ; vide si rien ne s'en dégage."""
    chiffres = [n for n in numeros if str(n).isdigit()]
    if not chiffres:
        return ""
    longueur = max(len(n) for n in chiffres)
    longs = sorted((n for n in chiffres if len(n) == longueur), key=int)
    return longs[len(longs) // 2] if len(longs) >= 3 else ""


# Diagnostic quand AUCUN reçu n'est retrouvé : quelques reçus récents, SANS nom, pour voir ce que contient la colonne Dossier.
SQL_EXEMPLES_RECUS = "SELECT TOP 5 [Référence], [Matricule], [Date Vente] FROM [VenteClinique] WHERE [Référence] LIKE 'R-%' ORDER BY [Référence] DESC"


# ------------------------------------------------------------------ requêtes (lecture seule)
def paquets(valeurs: List[str], taille: int = PAQUET) -> List[List[str]]:
    uniques = list(dict.fromkeys(v for v in valeurs if v))
    return [uniques[i:i + taille] for i in range(0, len(uniques), taille)]


def _entiers(valeurs: List[str]) -> str:
    return ", ".join(str(int(v)) for v in valeurs if str(v).isdigit() and 0 < int(v) < 2_000_000_000)


def sql_dossiers(numeros: List[str]) -> str:
    return f"SELECT [Dos_num], [Numéro_Enreg] FROM [DOSSIER EXAMEN] WHERE [Dos_num] IN ({_entiers(numeros)})"


def sql_patients(codes: List[str]) -> str:
    return f"SELECT [Numéro_Enreg], [Nom], [Prénoms] FROM [Patient] WHERE [Numéro_Enreg] IN ({_entiers(codes)})"


def debuts_de_mots(nom: str) -> List[str]:
    """Lot 616 — les 4 premières lettres (A-Z seulement) de chaque mot : une fin mal orthographiée (Y pour I) reste trouvée."""
    return list(dict.fromkeys(m[:4] for m in _mots(nom)))[:4]


def sql_patients_par_nom(debuts: List[str]) -> str:
    conditions = " AND ".join(f"([Nom] LIKE '%{d}%' OR [Prénoms] LIKE '%{d}%')" for d in debuts if d.isalpha())
    return f"SELECT [Numéro_Enreg], [Nom], [Prénoms] FROM [Patient] WHERE {conditions} LIMIT 200"


def classer_patients(nom: str, lignes: List[List[Any]], maximum: int = 30) -> List[Dict[str, str]]:
    """Les patients trouvés, du plus ressemblant au nom saisi au moins ressemblant."""
    voulu = " ".join(_mots(nom))
    trouves = {str(x[0]).strip(): f"{x[1]} {x[2]}".strip().upper() for x in lignes if len(x) > 2 and str(x[0]).strip().isdigit()}
    tri = sorted(trouves.items(), key=lambda c: (-SequenceMatcher(None, voulu, " ".join(_mots(c[1]))).ratio(), c[1]))
    return [{"numero": n, "nom": v} for n, v in tri[:maximum]]


_COLONNES_RECU = "[Référence], [Date Vente], [Dossier], [Montant], [PArtAssuré], [PArtAssureur], [Matricule], [Caisse], [PPC]"
_NON_SUPPRIME = "(Mag <> 'SUP' OR Mag IS NULL)"
# Lot 681 — la nature se lit dans la RÉFÉRENCE : « R-… » = reçu de caisse, « numéro/année » = facture d'hospitalisation.
# (Constat du 30/12/2026 : une facture porte Caisse = « NTC » comme un reçu, « FCT » est dans « Mag » ; l'ancien filtre les écartait toutes.)
# Les deux sont cherchés et la nature est affichée ; les brouillons (autres références) restent écartés.
_PIECES = "([Référence] LIKE 'R-%' OR [Référence] LIKE '%/%')"
NATURES = {"recu": "Reçu de caisse", "facture": "Facture d'hospitalisation"}


def sql_recus_des_patients(codes: List[str]) -> str:
    """Lot 607 — le numéro écrit par les médecins est la colonne « Matricule » de VenteClinique (le n° du patient), un TEXTE :
    les numéros (chiffres seuls, contrôlés) sont mis entre apostrophes."""
    liste = ", ".join(f"'{int(v)}'" for v in codes if str(v).isdigit())
    return f"SELECT {_COLONNES_RECU} FROM [VenteClinique] WHERE [Matricule] IN ({liste}) AND {_PIECES} AND {_NON_SUPPRIME}"


def sql_recus_par_reference(references: List[str]) -> str:
    liste = ", ".join(f"'{r}'" for r in references if re.fullmatch(r"R-\d{3,20}", r))
    return f"SELECT {_COLONNES_RECU} FROM [VenteClinique] WHERE [Référence] IN ({liste}) AND {_NON_SUPPRIME}"


def recu_de(ligne: List[Any]) -> Dict[str, Any]:
    c = list(ligne) + [""] * 9
    reference = str(c[0] or "").strip()
    facture = "/" in reference
    montant, assure, assureur = nombre(c[3]), nombre(c[4]), nombre(c[5])
    if facture and (assure or assureur):
        montant = (assure or 0) + (assureur or 0)       # lot 681 : « Montant » d'une facture = les deux parts
    if str(c[8] if c[8] is not None else "").strip() != "" and nombre(c[8]) == 0:
        montant = nombre(c[3])                          # lot 685 : % PEC = 0, client comptant : on reporte « Montant »
        assure, assureur = montant, 0
    return {"reference": reference, "date": date_iso(c[1]), "dossier": str(c[2] or "").strip(),
            "montant": montant, "part_assure": assure, "part_assureur": assureur,
            "matricule": str(c[6] or "").strip(),
            "nature": "facture" if facture else "recu"}


# ------------------------------------------------------------------ rapprochement
def _mots(nom: str) -> List[str]:
    sans = unicodedata.normalize("NFD", str(nom or "")).encode("ascii", "ignore").decode().upper()
    return [m for m in re.split(r"[^A-Z]+", sans) if len(m) > 1]


def noms_proches(manuscrit: str, biolog: str) -> bool:
    """Tolérant (écriture manuscrite) : la moitié au moins des mots lus ressemble à un mot du nom de Biolog. Sert à repérer un numéro mal lu."""
    a, b = _mots(manuscrit), _mots(biolog)
    if not a or not b:
        return True                                   # rien à comparer : on ne signale pas
    bons = sum(1 for m in a if max(SequenceMatcher(None, m, x).ratio() for x in b) >= 0.7)
    return bons * 2 >= len(a)


def _meme_montant(recu: Dict[str, Any], montant: float) -> bool:
    return any(recu.get(k) is not None and abs(recu[k] - montant) < 0.5 for k in ("montant", "part_assure"))


def choisir(recu: Dict[str, Any], ligne: Dict[str, Any]) -> None:
    ligne["reference"] = recu["reference"]
    ligne["montant_recu"] = recu["montant"]
    ligne["date_recu"] = recu.get("date") or ""
    ligne["nature"] = recu.get("nature") or "recu"


def rapprocher(ligne: Dict[str, Any], recus: List[Dict[str, Any]], dossier_connu: bool, patient_biolog: str, date_page: str) -> Dict[str, Any]:
    """Verdict d'une ligne : « trouve », « a_verifier », « plusieurs », « sans_recu », « dossier_inconnu » ou « sans_numero »."""
    ligne.update(patient_biolog=patient_biolog, recus=recus[:20], reference="", montant_recu=None, date_recu="", nature="", remarques=[])
    if ligne.get("reference_lue"):
        trouve = [r for r in recus if r["reference"] == ligne["reference_lue"]]
        if not trouve:
            ligne["verdict"] = "sans_recu"
            return ligne
        choisir(trouve[0], ligne)
        if ligne.get("montant") is not None and not _meme_montant(trouve[0], ligne["montant"]):
            ligne["remarques"].append("montant différent")
        ligne["verdict"] = "a_verifier" if ligne["remarques"] else "trouve"
        return ligne
    if not ligne.get("dossier"):
        ligne["verdict"] = "sans_numero"
        return ligne
    if not dossier_connu and not recus:
        ligne["verdict"] = "dossier_inconnu"
        return ligne
    if patient_biolog and not noms_proches(ligne["patient"], patient_biolog):
        ligne["remarques"].append("le nom ne correspond pas : vérifiez le numéro")
    if not recus:
        ligne["verdict"] = "sans_recu"
        return ligne
    candidats = list(recus)
    if ligne.get("montant") is not None:
        egaux = [r for r in candidats if _meme_montant(r, ligne["montant"])]
        if egaux:
            candidats = egaux
        else:
            ligne["remarques"].append("montant différent")
    if date_page:
        du_jour = [r for r in candidats if r["date"] == date_page]
        if du_jour:
            candidats = du_jour
        else:
            ligne["remarques"].append("aucun reçu à la date de la page")
    if len(candidats) > 1:
        ligne["verdict"] = "plusieurs"
        ligne["recus"] = candidats[:20]
        return ligne
    choisir(candidats[0], ligne)
    ligne["verdict"] = "a_verifier" if ligne["remarques"] else "trouve"
    return ligne


# ------------------------------------------------------------------ lot 614 : le numéro fait foi, le nom vient du fichier Patient
def reprendre_identite(ligne: Dict[str, Any], date_page: str) -> None:
    """Remplace le nom lu (souvent mal déchiffré) par celui du fichier « Patient » pour le numéro lu ; le nom de la page reste dans `patient_lu`.
    Si le nom lu ne ressemble pas ET que ni le montant ni la date ne recoupent le reçu, la ligne reste « à vérifier » (chiffre mal lu possible)."""
    biolog, lu = ligne.get("patient_biolog") or "", ligne.get("patient_lu") or ""
    if not biolog or not (ligne.get("numero_type") == "patient" or noms_proches(lu, biolog)):
        return
    ligne["patient"] = biolog
    remarques = [r for r in ligne.get("remarques") or [] if "nom ne correspond" not in r]
    montant_ok = ligne.get("montant") is not None and "montant différent" not in remarques
    date_ok = bool(date_page) and ligne.get("date_recu") == date_page
    if ligne.get("reference") and not noms_proches(lu, biolog) and not (montant_ok or date_ok):
        remarques.append("nom repris de Biolog : confirmez le numéro (rien d'autre ne le recoupe)")
    ligne["remarques"] = remarques
    if ligne.get("verdict") in ("trouve", "a_verifier"):
        ligne["verdict"] = "a_verifier" if remarques else "trouve"


# ------------------------------------------------------------------ lot 602 : numéro mal lu retrouvé par l'identité, motif, PDF
def variantes(numero: str) -> List[str]:
    """Numéros de dossier voisins d'une lecture douteuse : un chiffre différent, ou deux chiffres voisins inversés."""
    t = str(numero or "")
    if not t.isdigit() or len(t) < 4:
        return []
    voisins = [t[:i] + c + t[i + 1:] for i in range(len(t)) for c in "0123456789" if c != t[i]]
    voisins += [t[:i] + t[i + 1] + t[i] + t[i + 2:] for i in range(len(t) - 1) if t[i] != t[i + 1]]
    return [v for v in dict.fromkeys(voisins) if not v.startswith("0")]


def meme_identite(manuscrit: str, biolog: str) -> bool:
    """Plus strict que `noms_proches` (on va remplacer un numéro) : au moins DEUX mots du nom lu ressemblent nettement à ceux de Biolog."""
    a, b = _mots(manuscrit), _mots(biolog)
    return bool(b) and sum(1 for m in a if max(SequenceMatcher(None, m, x).ratio() for x in b) >= 0.75) >= 2


def motif(ligne: Dict[str, Any]) -> str:
    """Pourquoi un reçu n'est pas (ou pas sûrement) retrouvé ; vide quand tout concorde."""
    verdict, remarques = ligne.get("verdict"), " ; ".join(ligne.get("remarques") or [])
    if verdict == "trouve":
        return ""
    if verdict == "a_verifier":
        return f"À vérifier : {remarques}"
    if verdict == "plusieurs":
        return "Plusieurs reçus possibles : " + ", ".join(r["reference"] for r in (ligne.get("recus") or [])[:4])
    if verdict == "sans_recu":
        texte = f"Reçu {ligne['reference_lue']} introuvable" if ligne.get("reference_lue") else "Aucun reçu pour ce patient"
        return f"{texte} ; {remarques}" if remarques else texte
    if verdict == "dossier_inconnu":
        return "N° de patient introuvable dans Biolog"
    if verdict == "sans_numero":
        return "N° absent ou illisible"
    return "Non recherché"


def _fr_date(iso: str) -> str:
    return "/".join(reversed(iso.split("-"))) if iso else ""


def _fr_montant(n: Any) -> str:
    return "" if n is None else f"{n:,.0f}".replace(",", " ")


# ------------------------------------------------------------------ lot 615 : historique des modifications
CHAMPS_SUIVIS = {"patient": "Patient", "numero": "ID patient / reçu", "montant": "Montant lu", "reference": "Reçu ou facture"}


def differences(anciennes: List[Dict[str, Any]], nouvelles: List[Dict[str, Any]], champs=("patient", "numero", "montant")) -> List[Dict[str, Any]]:
    """Ce qui a changé entre deux états des lignes : champ, valeur avant, valeur après ; lignes ajoutées et retirées comprises."""
    def valeurs(l: Dict[str, Any]) -> Dict[str, Any]:
        return {"patient": l.get("patient") or "", "numero": l.get("reference_lue") or l.get("dossier") or "",
                "montant": "" if l.get("montant") is None else l["montant"], "reference": l.get("reference") or ""}

    def repere(l: Dict[str, Any]) -> str:
        return f"page {l.get('page')} · {l.get('patient') or l.get('dossier') or ''}".strip()

    avant = {l["id"]: l for l in anciennes}
    details: List[Dict[str, Any]] = []
    for l in nouvelles:
        a = avant.pop(l["id"], None)
        if a is None:
            details.append({"repere": repere(l), "champ": "Ligne", "avant": "", "apres": f"ajoutée : {valeurs(l)['numero']} {valeurs(l)['montant']}".strip()})
            continue
        va, vn = valeurs(a), valeurs(l)
        details += [{"repere": repere(a), "champ": CHAMPS_SUIVIS[c], "avant": va[c], "apres": vn[c]} for c in champs if va[c] != vn[c]]
    details += [{"repere": repere(a), "champ": "Ligne", "avant": f"{valeurs(a)['numero']} {valeurs(a)['montant']}".strip(), "apres": "retirée"} for a in avant.values()]
    return details


def regrouper_periode(docs: List[Dict[str, Any]], du: str, au: str):
    """Lot 611 — lignes de plusieurs envois dont la consultation tombe entre `du` et `au` (AAAA-MM-JJ) : date de la page, à défaut celle de l'envoi.
    Une même pièce n'est comptée qu'une fois ; sans pièce, seule la répétition dans un AUTRE envoi (photo renvoyée) est écartée.
    Rend (lignes gardées, lignes écartées, pages retenues)."""
    lignes: List[Dict[str, Any]] = []
    ecartees: List[Dict[str, Any]] = []
    pages: List[Dict[str, Any]] = []
    vues: Dict[tuple, str] = {}
    for d in sorted(docs, key=lambda x: str(x.get("cree_le") or "")):
        de_page = {p["page"]: p for p in d.get("pages") or []}
        retenues = set()
        for l in d.get("lignes") or []:
            page = de_page.get(l.get("page")) or {}
            jour = page.get("date") or str(d.get("cree_le") or "")[:10]
            if not du <= jour <= au:
                continue
            copie = {**l, "jour": jour, "medecin": page.get("medecin") or "", "photo": page.get("photo") or ""}
            cle = (("piece", l["reference"]) if l.get("reference")
                   else ("ligne", jour, l.get("dossier") or "", l.get("patient") or "", l.get("montant")))
            if cle in vues and (cle[0] == "piece" or vues[cle] != d.get("id")):
                ecartees.append(copie)
                continue
            vues[cle] = d.get("id")
            lignes.append(copie)
            retenues.add(l.get("page"))
        pages.extend(p for n, p in de_page.items() if n in retenues)
    lignes.sort(key=lambda l: (l["jour"], l["medecin"], str(l.get("patient") or "")))
    return lignes, ecartees, pages


def construire_pdf(doc: Dict[str, Any], traite_le: str, periode: str = "", ecartees: Optional[List[Dict[str, Any]]] = None,
                   photos: Optional[Dict[str, Dict[str, Any]]] = None) -> bytes:
    """Le tableau complété (A4 paysage) : numéro de reçu, date, montant, et le motif des lignes non retrouvées."""
    from xml.sax.saxutils import escape
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape, portrait
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import BaseDocTemplate, Frame, Image, NextPageTemplate, PageBreak, PageTemplate, Paragraph, Spacer, Table, TableStyle

    base = getSampleStyleSheet()
    cellule = ParagraphStyle("c", parent=base["Normal"], fontSize=8, leading=9.5)
    droite = ParagraphStyle("d", parent=cellule, alignment=2)
    p = lambda t, s=cellule: Paragraph(escape(str(t or "")), s)
    lignes = doc.get("lignes") or []
    pages = doc.get("pages") or []
    medecins = ", ".join(dict.fromkeys(x["medecin"] for x in pages if x.get("medecin")))
    dates = ", ".join(dict.fromkeys(_fr_date(x["date"]) for x in pages if x.get("date")))
    trouves = [l for l in lignes if l.get("reference")]
    rouge = ParagraphStyle("r", parent=cellule, fontSize=7, leading=8.5, textColor=colors.HexColor("#B91C1C"))

    def patient(l: Dict[str, Any]):
        """Identité, puis en rouge dessous ce qui n'est pas retrouvé ou pas sûr (mêmes phrases qu'à l'écran)."""
        texte = escape(str(l.get("patient") or l.get("patient_biolog") or ""))
        note = motif(l)
        if not note:
            return Paragraph(texte, cellule)
        return [Paragraph(texte, cellule), Paragraph(escape(note), rouge)]

    def montant(l: Dict[str, Any]) -> str:
        """Montant du reçu ; à défaut, celui écrit sur la page (signalé par une étoile)."""
        if l.get("montant_recu") is not None:
            return _fr_montant(l["montant_recu"])
        return f"{_fr_montant(l['montant'])} *" if l.get("montant") is not None else ""

    def piece(l: Dict[str, Any]):
        """Numéro de la pièce, puis sa nature (les factures d'hospitalisation ressortent en violet)."""
        if not l.get("reference"):
            return p("")
        nature = l.get("nature") or "recu"
        couleur = "#6D28D9" if nature == "facture" else "#047857"
        return [p(l["reference"]), Paragraph(f'<font size="7" color="{couleur}">{escape(NATURES[nature])}</font>', cellule)]

    photo_de = {x.get("page"): x.get("photo") for x in pages}

    def repere(l: Dict[str, Any]):
        """Première colonne : la page (ou la date et le médecin sur une période), puis le numéro de la photo qui sert de preuve."""
        ref = l.get("photo") if periode else photo_de.get(l.get("page"))
        preuve = [Paragraph(f'<font size="6" color="#6D28D9">{escape(ref)}</font>', cellule)] if ref else []
        if not periode:
            return [p(f"p. {l['page']}"), *preuve]
        return [p(_fr_date(l.get("jour", ""))), Paragraph(f'<font size="6">{escape(l.get("medecin") or "")}</font>', cellule), *preuve]

    donnees = [["Date · preuve" if periode else "Page · preuve", "Patient", "ID patient", "Reçu ou facture", "Date du reçu", "Montant"]]
    for l in lignes:
        donnees.append([repere(l), patient(l), p(l.get("dossier"), droite), piece(l),
                        p(_fr_date(l.get("date_recu", ""))), p(montant(l), droite)])
    total = sum((l["montant_recu"] if l.get("montant_recu") is not None else l.get("montant")) or 0 for l in lignes)
    donnees.append([p(f"{len(lignes)} ligne(s) · {len(trouves)} pièce(s) retrouvée(s)"), "", "", "", "", p(_fr_montant(total), droite)])
    table = Table(donnees, colWidths=[32 * mm, 130 * mm, 28 * mm, 36 * mm, 25 * mm, 26 * mm], repeatRows=1)
    table.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")), ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0E1F3D")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white), ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"), ("FONTSIZE", (0, 0), (-1, 0), 8),
        ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#F1F5F9")), ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("SPAN", (0, -1), (1, -1)), ("ALIGN", (0, 0), (0, 0), "RIGHT"), ("ALIGN", (2, 0), (2, 0), "RIGHT"), ("ALIGN", (5, 0), (5, 0), "RIGHT")]))
    notes = []
    if ecartees:
        doubles = " ; ".join(f"{l.get('patient') or ''} {l.get('reference') or l.get('dossier') or ''} ({_fr_date(l.get('jour', ''))})".strip() for l in ecartees[:60])
        notes = [Spacer(1, 2 * mm), Paragraph(escape(f"{len(ecartees)} ligne(s) en double écartée(s), non comptée(s) : {doubles}"), cellule)]
    # Lot 615 — annexe : chaque photo archivée sur sa page, avec son numéro (le report manuscrit sert de preuve)
    annexe: List[Any] = []
    for x in pages:
        ref = x.get("photo")
        photo = (photos or {}).get(ref)
        if not photo:
            continue
        legende = (f"Pièce justificative {ref} — reçue le {_fr_date(str(photo.get('le') or '')[:10])} — médecin : {x.get('medecin') or 'non lu'} — "
                   f"date de la page : {_fr_date(x.get('date') or '') or 'non lue'} — empreinte {str(photo.get('sha256') or '')[:16]}")
        image = Image(io.BytesIO(photo["octets"]))
        image._restrictSize(188 * mm, 250 * mm)          # feuille en hauteur : le manuscrit reste lisible imprimé
        annexe += [NextPageTemplate("preuve"), PageBreak(), Paragraph(escape(legende), base["Heading4"]), image]
    if pages and not annexe:
        notes = [*notes, Spacer(1, 2 * mm), Paragraph("Photos non archivées (envoi antérieur à l'archivage des preuves).", cellule)]
    sortie = io.BytesIO()
    def gabarit(nom: str, format_page) -> PageTemplate:
        largeur, hauteur = format_page
        return PageTemplate(id=nom, pagesize=format_page, frames=[Frame(10 * mm, 10 * mm, largeur - 20 * mm, hauteur - 20 * mm, id=nom)])

    BaseDocTemplate(sortie, pagesize=landscape(A4), title="Pointage des consultations",
                    pageTemplates=[gabarit("tableau", landscape(A4)), gabarit("preuve", portrait(A4))]).build([
        Paragraph(escape(f"Pointage des consultations — {doc.get('client', '')}" + (f" — {periode}" if periode else "")), base["Title"]),
        Paragraph(escape(f"Médecin : {medecins or 'non lu'} — Date(s) des pages : {dates or 'non lue'} — Traité le {traite_le} (heure du Burkina Faso)"), base["Normal"]),
        Spacer(1, 4 * mm), table, Spacer(1, 2 * mm),
        Paragraph("* montant écrit sur la page de pointage, sans reçu ni facture retrouvé. Le total additionne la colonne « Montant ».", cellule), *notes, *annexe])
    return sortie.getvalue()
