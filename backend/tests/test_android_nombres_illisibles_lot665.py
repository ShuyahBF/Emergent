# Lot 665 — Loois Mobile : un nombre trop grand dans la base du client ne fait plus perdre tout un jour de pièces.
# Le faux « client » ci-dessous refuse toute lecture qui touche le montant de la pièce abîmée, comme le service Windows réel.
import asyncio
from datetime import datetime

import android_loois as al

ERREUR = "The numerical value is too large to fit into a 96 bit decimal."
PIECES = {  # référence → (date, libellé, dossier, réglé, montant, code client, caissier, part assuré, part assureur, ppc)
    "R-202600010": ("20260427091500000", "BADINI AWA", "D1", "1", "5000", "C1", "AWA", "5000", "0", "0"),
    "R-202600011": ("20260427093000000", "SANOU ALI", "D2", "1", "ABIME", "C1", "AWA", "2000", "1000", "33"),
    "R-202600012": ("20260427094500000", "KABORE EVE", "D3", "0", "7500", "C2", "AWA", "7500", "0", "0"),
}


def _client():
    """Rend (lire, journal) : `lire(sql)` imite le client ; lever l'erreur dès que la valeur « ABIME » devrait être renvoyée."""
    journal = []

    async def lire(sql):
        journal.append(sql)
        if al.COLONNES_PIECE_SURES in sql:
            return [[r, v[0], v[1], v[2], v[3], v[5], v[6], "M-" + r] for r, v in PIECES.items()]      # lot 667 : + matricule (texte)
        position = {"[Montant]": 4, "[PArtAssuré]": 7, "[PArtAssureur]": 8, "PPC": 9}
        colonne = next(c for c in position if f" {c} FROM" in sql or f", {c} FROM" in sql)
        une_seule = "[Référence] = '" in sql                 # lecture d'UNE pièce (et non d'une plage)
        concernees = [r for r in PIECES if f"= '{r}'" in sql] if une_seule else list(PIECES)
        valeurs = [(r, PIECES[r][position[colonne]]) for r in concernees]
        if any(v == "ABIME" for _, v in valeurs):
            raise RuntimeError(ERREUR)
        return [[v] for _, v in valeurs] if une_seule else [[r, v] for r, v in valeurs]
    return lire, journal


def test_reconnait_l_erreur_du_pilote():
    assert al.est_depassement_numerique(ERREUR)
    assert al.est_depassement_numerique("System.OverflowException: valeur")
    assert not al.est_depassement_numerique("Le serveur du client ne répond pas") and not al.est_depassement_numerique(None)


def test_seule_la_valeur_illisible_est_laissee_vide_et_signalee():
    lire, journal = _client()
    illisibles = []
    d = datetime(2026, 4, 27, 9)
    lignes = asyncio.run(al.lire_plage_sans_nombres_illisibles(lire, d, datetime(2026, 4, 27, 10), None, "tous", "", illisibles))
    pieces = {p["reference"]: p for p in al.lire_pieces(lignes)}
    assert len(pieces) == 3
    # les pièces saines gardent TOUT, la pièce abîmée garde ses autres nombres
    assert pieces["R-202600010"]["montant"] == 5000 and pieces["R-202600012"]["montant"] == 7500
    abimee = pieces["R-202600011"]
    assert abimee["montant"] == 0 and abimee["part_assure"] == 2000 and abimee["part_assureur"] == 1000 and abimee["ppc"] == 33
    assert abimee["patient"] == "SANOU ALI" and abimee["caissier"] == "AWA" and abimee["code_client"] == "C1"
    assert abimee["matricule"] == "M-R-202600011"                    # lot 667 : le matricule est lu avec les colonnes sans nombre
    # jamais un zéro silencieux : la valeur est nommée, avec sa pièce et son jour
    assert illisibles == ["montant de la pièce R-202600011 du 27/04/2026 (valeur trop grande dans la base du client : comptée 0)"]
    # la lecture « sûre » ne demande aucune colonne numérique
    sure = next(s for s in journal if al.COLONNES_PIECE_SURES in s)
    assert "Montant" not in sure and "PPC" not in sure and "PArt" not in sure


def test_une_autre_erreur_remonte_et_les_requetes_sont_protegees():
    async def panne(sql):
        raise RuntimeError("Le client n'a pas pu exécuter la lecture.")
    try:
        asyncio.run(al.lire_plage_sans_nombres_illisibles(panne, datetime(2026, 4, 27, 9), datetime(2026, 4, 27, 10), None, "tous", "", []))
        assert False, "une panne ordinaire doit remonter : le jour reste « non lu »"
    except RuntimeError:
        pass
    assert "R-1''; DROP" in al.sql_nombre_piece("[Montant]", "R-1'; DROP")                # apostrophe doublée
    s = al.sql_nombre_plage("[Montant]", datetime(2026, 4, 27, 9), datetime(2026, 4, 27, 10), "awa", "recus")
    assert "Machine = 'AWA'" in s and "Mag <> 'SUP'" in s and "2026042709" in s and "2026042710" in s
