"""Lot 513 — Liluvine au téléphone : annonce COURTE paramétrable, directives de réponse paramétrables, réponses brèves.
Lancer : cd backend && python -m pytest tests/test_lot513_liluvine_appels_courts.py -q"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import routes.liluvine_decroche as ld  # noqa: E402


def test_annonce_par_defaut_courte_et_modifiable():
    assert ld.ACCUEIL_DEFAUT == "Bonjour, SAWALI, je suis Liluvine, je vous écoute."
    assert ld.reglages_decroche({})["accueil"] == ld.ACCUEIL_DEFAUT
    assert ld.reglages_decroche({"liluvine_decroche_accueil": "  Allô, ici SAWALI.  "})["accueil"] == "Allô, ici SAWALI."
    assert ld.TEXTE_ESSAI == ld.ACCUEIL_DEFAUT                        # « Écouter un essai » dit la même annonce courte


def test_reglages_longueur_et_directives():
    r = ld.reglages_decroche({})
    assert r["max_mots"] == 25 and r["directives"] == ""
    r = ld.reglages_decroche({"liluvine_decroche_max_mots": 3, "liluvine_decroche_directives": "  Tutoie l'appelant.  "})
    assert r["max_mots"] == 8 and r["directives"] == "Tutoie l'appelant."                  # borne basse
    assert ld.reglages_decroche({"liluvine_decroche_max_mots": 500})["max_mots"] == 80        # borne haute
    assert "liluvine_decroche_directives" in ld.CHAMPS and "liluvine_decroche_max_mots" in ld.CHAMPS


def test_prompt_contient_la_longueur_et_les_directives():
    p = ld.assembler_prompt("Tu es Liluvine.", contact_nom="Awa", telephone="22670000001", plateforme=None, ligne=None, max_mots=18,
                            directives="Ne cite jamais de prix. Termine par « Autre chose ? ».")
    assert "18 mots au plus" in p and "Directives de réponse de SAWALI" in p and "Ne cite jamais de prix" in p
    assert p.index("Directives de réponse") > p.index("LONGUEUR")                  # les directives viennent après le style par défaut : elles priment
    sans = ld.assembler_prompt("Tu es Liluvine.", contact_nom=None, telephone="22670000001", plateforme=None, ligne=None)
    assert "25 mots au plus" in sans and "Directives de réponse" not in sans


def test_limiter_mots_garde_la_question_finale_et_coupe_en_fin_de_phrase():
    court = "D'accord. Quel est votre numéro de client ?"
    assert ld.limiter_mots(court, 25) == court                                        # rien à couper
    long = ("Je comprends parfaitement votre situation et je suis vraiment désolée pour ce désagrément. "
            "Nous allons examiner votre dossier avec la plus grande attention et revenir vers vous. "
            "En attendant, vérifiez votre connexion et redémarrez le routeur. Quel équipement est concerné ?")
    r = ld.limiter_mots(long, 10)
    assert r.endswith("Quel équipement est concerné ?") and r.startswith("Je comprends")
    assert len(r.split()) < len(long.split()) and "routeur" not in r                 # phrases du milieu retirées, jamais coupées au milieu
    sans_question = "Bien sûr. " + "Voici une phrase assez longue pour dépasser. " * 6
    assert ld.limiter_mots(sans_question, 8).startswith("Bien sûr.")
    assert ld.limiter_mots("Une seule phrase très longue " * 10, 8)                   # une seule phrase : conservée entière


def test_plafond_de_jetons_suit_la_longueur():
    assert ld.jetons_pour(25) == 65 and ld.jetons_pour(8) == 60 and ld.jetons_pour(80) == 208
