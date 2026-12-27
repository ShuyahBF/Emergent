"""Lot 633 — Centre de formations : ATTESTATION de réussite et RAPPEL d'un examen (logique pure, testable sans réseau).

Attestation : accordée pour un tiroir quand l'apprenant a une évaluation réussie, passée pendant un examen programmé, ou librement
SANS avoir ouvert le corrigé avant. Elle porte un code que n'importe qui peut vérifier sur le site (règle 21 : dire ce qui est
prouvé et ce qui est seulement déclaré)."""
from __future__ import annotations

import io
import secrets
import time
from typing import Any, Dict, List, Optional

COL_ATTESTATIONS = "cf_attestations"
RAPPEL_ECART_S = 12 * 3600          # un rappel au plus toutes les 12 heures pour un même examen
RAPPEL_MAX = 200                    # destinataires au plus


def tentative_retenue(tentatives: List[dict]) -> Optional[dict]:
    """La réussite qui ouvre l'attestation : examen programmé d'abord, puis la meilleure note. None si aucune ne convient."""
    bonnes = [t for t in tentatives if t.get("reussie") and (t.get("examen_id") or not t.get("corrige_vu_avant"))]
    return max(bonnes, key=lambda t: (bool(t.get("examen_id")), t.get("pourcentage") or 0, t.get("cree_le") or ""), default=None)


def nouveau_code() -> str:
    brut = secrets.token_hex(6).upper()
    return f"{brut[:4]}-{brut[4:8]}-{brut[8:]}"


def condition_lisible(fiche: Dict[str, Any]) -> str:
    """Comment la réussite a été obtenue : jamais plus que ce qui est prouvé."""
    if fiche.get("examen"):
        return "Obtenue à un examen programmé (une seule copie, horaire imposé)."
    return f"Obtenue à une évaluation libre, sans surveillance (essai n° {fiche.get('essai') or 1})."


def pdf_attestation(fiche: Dict[str, Any], lien: str) -> bytes:
    """PDF A4 couché, aux couleurs SAWALI, avec le code de vérification et son QR code."""
    from reportlab.graphics import renderPDF
    from reportlab.graphics.barcode.qr import QrCodeWidget
    from reportlab.graphics.shapes import Drawing
    from reportlab.lib.colors import HexColor
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.pdfgen import canvas

    nuit, bleu, gris = HexColor("#0E1F3D"), HexColor("#1E90FF"), HexColor("#475569")
    largeur, hauteur = landscape(A4)
    tampon = io.BytesIO()
    c = canvas.Canvas(tampon, pagesize=(largeur, hauteur))
    c.setTitle("Attestation de réussite")
    c.setStrokeColor(nuit); c.setLineWidth(5); c.rect(24, 24, largeur - 48, hauteur - 48)
    c.setStrokeColor(bleu); c.setLineWidth(1.2); c.rect(34, 34, largeur - 68, hauteur - 68)

    def centre(texte: str, y: float, taille: float, police: str = "Helvetica", couleur=nuit):
        # la taille diminue si le texte est trop long pour le cadre
        while c.stringWidth(texte, police, taille) > largeur - 130 and taille > 8:
            taille -= 1
        c.setFillColor(couleur); c.setFont(police, taille); c.drawCentredString(largeur / 2, y, texte)

    centre("SAWALI — Centre de formations", hauteur - 90, 15, "Helvetica-Bold", bleu)
    centre("ATTESTATION DE RÉUSSITE", hauteur - 140, 30, "Helvetica-Bold")
    centre("Il est attesté que", hauteur - 185, 13, couleur=gris)
    centre(str(fiche.get("nom") or ""), hauteur - 225, 26, "Helvetica-Bold")
    centre("a réussi l'évaluation", hauteur - 260, 13, couleur=gris)
    centre(f"{fiche.get('tiroir') or ''}" + (f" — {fiche['salle']}" if fiche.get("salle") else ""), hauteur - 295, 19, "Helvetica-Bold", bleu)
    centre(f"Note : {fiche.get('pourcentage')} %   ·   Le {fiche.get('date')}", hauteur - 328, 13)
    centre(condition_lisible(fiche), hauteur - 352, 11, couleur=gris)
    identite = "Nom déclaré par l'apprenant ; numéro WhatsApp vérifié." if fiche.get("numero_verifie") else "Nom déclaré par l'apprenant."
    centre(identite, hauteur - 368, 11, couleur=gris)

    qr = QrCodeWidget(lien)
    x0, y0, x1, y1 = qr.getBounds()
    dessin = Drawing(90, 90, transform=[90 / (x1 - x0), 0, 0, 90 / (y1 - y0), 0, 0])
    dessin.add(qr)
    renderPDF.draw(dessin, c, 58, 62)
    c.setFillColor(nuit); c.setFont("Helvetica-Bold", 11); c.drawString(160, 112, f"Code de vérification : {fiche.get('code')}")
    c.setFont("Helvetica", 9); c.setFillColor(gris); c.drawString(160, 96, "Vérifier l'authenticité :"); c.drawString(160, 83, lien)
    c.showPage(); c.save()
    return tampon.getvalue()


def message_rappel(examen: Dict[str, Any], site: str) -> str:
    """Texte du rappel, sur une seule ligne (les modèles Meta refusent les retours à la ligne). Heures du Burkina Faso (= UTC)."""
    debut = time.gmtime(examen["debut_s"])
    return (f"Rappel : l'examen « {examen.get('titre') or 'Évaluation'} » commence le {time.strftime('%d/%m/%Y', debut)} à {time.strftime('%H:%M', debut)} "
            f"(durée {examen.get('duree_min')} min ; entrée possible jusqu'à {examen.get('tolerance_min')} min après le début). Centre de formations : {site}/centre")
