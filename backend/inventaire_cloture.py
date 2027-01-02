"""inventaire_cloture.py — lot 729 : ce qui suit la CLÔTURE d'un pointage d'inventaire. Logique PURE (aucune base, aucun réseau) :
le PDF du pointage, le lien signé du responsable, les empreintes des codes et des sessions.
Rien n'est inventé : le PDF reprend seulement les quantités et péremptions pointées."""
from __future__ import annotations

import base64
import hashlib
import hmac
import io
import json
from datetime import datetime, timezone
from typing import Any, Dict, Optional, Tuple
from xml.sax.saxutils import escape

DUREE_LIEN_JOURS = 90      # « à n'importe quel moment » : trois mois, renouvelable par « Renvoyer le lien »
DUREE_CODE_MIN = 10        # même durée que celle annoncée par le modèle WhatsApp des codes
DELAI_RENVOI_S = 60
ESSAIS_MAX = 5
DUREE_SESSION_MIN = 120
TAILLE_DOC_MAX = 14_000_000   # un document MongoDB ne dépasse pas 16 Mo
TYPES_DOCUMENTS = {"aizenta_pdf": "Inventaire validé — PDF Aizenta", "aizenta_json": "Inventaire validé — JSON Aizenta",
                   "rapport": "Rapport d'analyse d'inventaire"}


def _hmac(secret: str, texte: str) -> str:
    return hmac.new(secret.encode(), texte.encode(), hashlib.sha256).hexdigest()


def fabriquer_jeton(secret: str, cid: str, echeance: int) -> str:
    """Jeton du lien : impossible à fabriquer ou à prolonger sans la clé du serveur."""
    return f"{cid}.{echeance}.{_hmac(secret, f'inventaire-lien:{cid}:{echeance}')[:32]}"


def lire_jeton(secret: str, jeton: str, maintenant: Optional[datetime] = None) -> Tuple[Optional[str], int, str]:
    """(identifiant, échéance, « ok » | « invalide » | « expire »)."""
    p = (jeton or "").split(".")
    if len(p) != 3 or not p[1].isdigit() or not hmac.compare_digest(fabriquer_jeton(secret, p[0], int(p[1])), jeton):
        return None, 0, "invalide"
    etat = "expire" if (maintenant or datetime.now(timezone.utc)).timestamp() > int(p[1]) else "ok"
    return p[0], int(p[1]), etat


def empreinte_code(secret: str, cid: str, numero: str, code: str) -> str:
    return _hmac(secret, f"inventaire-code:{cid}:{numero}:{code}")


def empreinte_session(jeton: str) -> str:
    return hashlib.sha256(f"inventaire-session:{jeton}".encode()).hexdigest()


def pdf_du_pointage(nom: str, json_complete: bytes, rapport: Dict[str, Any], cloture_le: str) -> bytes:
    """PDF du pointage : les lignes pointées (magasin, salle, péremption), les totaux et les N° non pointés."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    donnees = json.loads(json_complete.decode("utf-8-sig"))
    lignes = next(v for v in donnees.values() if isinstance(v, list))
    pointes = set(rapport.get("chronos_pointes") or [])
    styles = getSampleStyleSheet()
    petit = styles["BodyText"].clone("petit", fontSize=8, leading=10)

    def _qte(v: Any) -> str:
        return "" if v in (None, "") else str(v)

    def _per(v: Any) -> str:
        t = str(v or "")
        return f"{t[4:6]}/{t[:4]}" if len(t) >= 6 and t[:6].isdigit() and t[:4] != "0000" else ""

    corps = [["N°", "Libellé", "Magasin", "Salle", "Péremption"]]
    total_mag = total_salle = 0
    for l in lignes:
        if l.get("Chrono") not in pointes:
            continue
        mag, salle = l.get("IMagasin"), l.get("ISalle")
        total_mag += int(mag or 0)
        total_salle += int(salle or 0)
        corps.append([str(l.get("Chrono")), Paragraph(escape(str(l.get("Libellé") or "")), petit), _qte(mag), _qte(salle), _per(l.get("Peremption1"))])
    corps.append([f"{len(corps) - 1} ligne(s)", "Totaux", str(total_mag), str(total_salle), ""])
    tableau = Table(corps, colWidths=[55, 290, 55, 55, 60], repeatRows=1)
    tableau.setStyle(TableStyle([
        ("FONTSIZE", (0, 0), (-1, -1), 8), ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"), ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#0A1E3D")), ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EFF6FF")),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")), ("ALIGN", (2, 0), (3, -1), "RIGHT"), ("ALIGN", (0, 0), (0, -2), "RIGHT"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]))
    restants = [str(l.get("Chrono")) for l in lignes if l.get("Chrono") not in pointes]
    histoire = [Paragraph(escape(f"Pointage d'inventaire — {nom}"), styles["Title"]),
                Paragraph(escape(f"Clôturé le {cloture_le} (heure de Ouagadougou). {len(pointes)} ligne(s) pointée(s) sur {len(lignes)}. "
                                 "Document de pointage, à valider dans Aizenta."), styles["BodyText"]), Spacer(1, 10), tableau]
    if restants:
        histoire += [Spacer(1, 10), Paragraph(f"N° non pointés ({len(restants)})", styles["Heading3"]), Paragraph(", ".join(restants), petit)]
    sortie = io.BytesIO()
    SimpleDocTemplate(sortie, pagesize=A4, leftMargin=30, rightMargin=30, topMargin=30, bottomMargin=30, title=f"Pointage {nom}").build(histoire)
    return sortie.getvalue()


def data_url(octets: bytes, mime: str) -> str:
    return f"data:{mime};base64," + base64.b64encode(octets).decode()
