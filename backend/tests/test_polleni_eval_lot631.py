"""Lot 631 — questions et correction pour Pollen-i : JSON contrôlé, notes bornées. IA simulée."""
import pytest

from routes import polleni_eval as E


def test_questions():
    texte = 'Voici :\n{"questions":[{"question":"Qu\'est-ce qu\'une cellule ?","attendu":"unité du vivant"},{"question":""},{"question":"Q2"},{"question":"Q3"}]}'
    q = E.questions_valides(texte, 2)
    assert [x["question"] for x in q] == ["Qu'est-ce qu'une cellule ?", "Q2"]
    with pytest.raises(ValueError):
        E.questions_valides('{"questions":[]}', 5)


def test_correction_bornee():
    c = E.correction_valide('```json\n{"note": 14, "exactitude": "7.3", "qualite": -2, "commentaire": "Bien"}\n```')
    assert (c["note"], c["exactitude"], c["qualite"], c["corrige"]) == (10.0, 7.5, 0.0, "")
    for mauvais in ("pas de JSON", '{"commentaire":"sans note"}', '{"note":"dix","exactitude":1,"qualite":1}'):
        with pytest.raises(ValueError):
            E.correction_valide(mauvais)


def test_consignes_prudentes():
    assert "DONNÉE" in E.SYSTEME_CORRECTION and "DONNÉES" in E.SYSTEME_QUESTIONS
