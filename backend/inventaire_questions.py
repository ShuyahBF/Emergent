"""inventaire_questions.py — lot 750 : questions « #Aizenta … » par WhatsApp (responsable et super-administrateur). Logique PURE.

« #Aizenta inv662 stock efferal » · « #Aizenta inv662 saisie amoxic » · « #Aizenta inv662 péremption château ».
Lecture seule. Colonnes de stock confirmées par le propriétaire : « Stock Ouaga » = salle de vente, « Stock Bobo » = magasin."""
from __future__ import annotations

import re
import unicodedata
from typing import Any, Dict, List, Optional

MAXIMUM = 15
COMMANDE = re.compile(r"^\s*#\s*aizenta\s+inv\s*0*(\d{1,3})\s+(stock|saisies?|p[eé]remptions?)\s+(.+?)\s*$", re.IGNORECASE)
AIDE = ("Exemples :\n#Aizenta inv662 stock efferal\n#Aizenta inv662 saisie amoxic\n#Aizenta inv662 péremption château")


def analyser(texte: str) -> Optional[Dict[str, str]]:
    """{numero, sujet, terme} ; None si ce n'est pas une question complète. Le terme ne garde que des caractères sans danger."""
    m = COMMANDE.match(texte or "")
    if not m:
        return None
    sujet = m.group(2).lower()
    sujet = "stock" if sujet.startswith("stock") else "saisie" if sujet.startswith("saisie") else "peremption"
    plat = unicodedata.normalize("NFD", m.group(3)).encode("ascii", "ignore").decode().upper()
    terme = re.sub(r"\s+", " ", re.sub(r"[^A-Z0-9 .,/+()-]", " ", plat)).strip()[:40]
    return {"numero": m.group(1), "sujet": sujet, "terme": terme} if len(terme) >= 2 else None


def sql(sujet: str, terme: str, inventaire: str) -> str:
    comme = f"[Libellé] LIKE '{terme}%'"                      # terme déjà nettoyé : ni apostrophe ni %
    if sujet == "saisie":
        return (f"SELECT Chrono, [Libellé], Mesure, IMagasin, ISalle, Saisie_par FROM [DInventaire] "
                f"WHERE Numero = '{inventaire}' AND {comme} ORDER BY [Libellé] LIMIT {MAXIMUM + 1}")
    colonnes = "[Libellé], Mesure, [Stock Ouaga], [Stock Bobo]" + (", Peremption1, Peremption" if sujet == "peremption" else "")
    return f"SELECT {colonnes} FROM [Produit] WHERE {comme} ORDER BY [Libellé] LIMIT {MAXIMUM + 1}"


def _q(v: Any) -> str:
    t = str(v or "0").replace(",", ".")
    try:
        n = float(t)
    except ValueError:
        return t
    return str(int(n)) if n == int(n) else f"{n:.2f}"


def _date(v: Any) -> str:
    chiffres = re.sub(r"\D", "", str(v or ""))
    if len(chiffres) >= 8 and chiffres[:2] == "20":
        return f"{chiffres[6:8]}/{chiffres[4:6]}/{chiffres[:4]}"
    return str(v or "").strip()


def pages_de(chrono: int, feuilles: List[dict]) -> str:
    """Pages de pointage (d'après le bas de chaque feuille reçue) où le produit a été saisi."""
    trouvees = []
    for f in feuilles:
        if chrono in (f.get("tous") or f.get("chronos") or []):
            m = re.search(r"(\d{1,4})\s*/\s*(\d{1,4})\s*$", str(f.get("pied") or ""))
            page = f"{m.group(1)}/{m.group(2)}" if m else "sans numéro"
            trouvees.append(("magasin " if f.get("sans_numero") else "") + f"{page} ({f.get('expediteur')})")
    return ", ".join(dict.fromkeys(trouvees))


def reponse(q: Dict[str, str], inventaire: str, lignes: List[List[str]], feuilles: List[dict]) -> str:
    if not lignes:
        return f"Aucun produit commençant par « {q['terme']} »" + (f" dans {inventaire}." if q["sujet"] == "saisie" else ".")
    sortie = [f"{inventaire} — saisies « {q['terme']} » :" if q["sujet"] == "saisie" else
              f"Stock actuel « {q['terme']} »" + (" et péremptions :" if q["sujet"] == "peremption" else " :")]
    for l in lignes[:MAXIMUM]:
        if q["sujet"] == "saisie":
            chrono = int(float(l[0] or 0))
            pages = pages_de(chrono, feuilles)
            sortie.append(f"• N° {chrono} {l[1]} [{l[2]}]\n  Magasin {_q(l[3])}, salle {_q(l[4])}" + (f" ; saisi par {l[5]}" if str(l[5]).strip() else "")
                          + (f"\n  Page(s) : {pages}" if pages else "\n  Page de pointage : aucune"))
        else:
            texte = f"• {l[0]} [{l[1]}] : salle {_q(l[2])}, magasin {_q(l[3])}"
            if q["sujet"] == "peremption":
                texte += f" ; péremption {_date(l[4]) or _date(l[5]) or 'non renseignée'}"
            sortie.append(texte)
    if len(lignes) > MAXIMUM:
        sortie.append(f"… plus de {MAXIMUM} produits : précisez le nom.")
    texte = "\n".join(sortie)
    return texte if len(texte) <= 4000 else texte[:3999] + "…"
