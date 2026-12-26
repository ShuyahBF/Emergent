"""Lot 630 : chaque élément lent du démarrage est daté dans ce que reçoit l'IA."""
import shumaint_licences as SL


def test_ralentisseur_date():
    base = {"demarrages": [{"le": "26/12/2026 22:29", "total": 133000, "bureau": 120000, "apres": 13000}]}
    element = {"genre": "Programme", "nom": "Ancien Outil", "ms": 28000, "exces": 22000}
    date = SL.texte_demarrage({**base, "ralentisseurs": [{**element, "le": "03/11/2023 14:16"}]})
    assert "Ralentisseur relevé par Windows le 03/11/2023 14:16 (Programme) : Ancien Outil" in date
    # ShuMaint plus ancien : pas de date, pas de « le » inventé
    assert "relevé par Windows (Programme)" in SL.texte_demarrage({**base, "ralentisseurs": [element]})
    assert "6 mois" in SL.PROMPT_DEMARRAGE
