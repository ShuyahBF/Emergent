"""Lot 559 : consigne « rappel » (envoi WhatsApp à date prévue). Aucun accès réseau : envoyeurs simulés."""
import asyncio
from datetime import date, datetime

import pytest

import consignes_liluvine as cl
import consignes_rappels as cr


def test_dates_envoi():
    assert cr.dates_envoi(date(2027, 1, 9), 3, False) == ["2027-01-06"]
    assert cr.dates_envoi(date(2027, 1, 9), 3, True) == ["2027-01-06", "2027-01-07", "2027-01-08", "2027-01-09"]
    assert cr.dates_envoi(date(2027, 1, 9), 0, True) == ["2027-01-09"]


def test_normaliser_et_verifier():
    r = cr.normaliser({"rappel_numero": "+226 70 12 34 56", "rappel_texte": "Faire l'inventaire", "rappel_date": "2027-01-09", "rappel_jours_avant": 2})
    assert r["rappel_numero"] == "22670123456" and r["rappel_dates"] == ["2027-01-07"]
    cr.verifier(r)
    with pytest.raises(ValueError):
        cr.verifier({**r, "rappel_numero": ""})
    with pytest.raises(ValueError):
        cr.verifier({**r, "rappel_texte": "x"})


def test_rappel_hors_prompt():
    c = {"id": "1", "nature": "rappel", "etat": "active", "statut": "active", "instruction": "x", "debut": "2000-01-01T00:00", "fin": "2999-01-01T00:00"}
    assert "x" not in (cl.bloc_prompt([c]) or "")


class FauxDb:
    """Base minimale en mémoire pour la fiche settings des consignes."""
    pass


def _fiche(jours_avant=0, chaque=False, date="2027-01-09"):
    r = cr.normaliser({"rappel_numero": "22670123456", "rappel_texte": "Faire l'inventaire", "rappel_date": date, "rappel_jours_avant": jours_avant, "rappel_chaque_jour": chaque})
    d, f = cr.fenetre_activite(r)
    return {"id": "c1", "nature": "rappel", "statut": "active", "debut": d, "fin": f, "rappel_envoyes": {}, **r}


def test_echeances_jour_exact_et_une_seule_fois():
    c = _fiche(2)
    assert cr.echeances(c, datetime(2027, 1, 6, 7, 0)) == []          # avant l'heure (08:00)
    assert cr.echeances(c, datetime(2027, 1, 7, 9, 0)) == ["2027-01-07"]
    c["rappel_envoyes"]["2027-01-07"] = {"etat": "envoye"}
    assert cr.echeances(c, datetime(2027, 1, 7, 10, 0)) == []         # déjà envoyé : jamais deux fois


def test_envoyer_un_texte_modele_nonenvoye_echec():
    c = _fiche(0)
    envoyes = []

    async def env(tel, txt):
        envoyes.append((tel, txt)); return True

    async def fen_ouverte(tel): return True
    async def fen_fermee(tel): return False
    async def modeleur(tel, nom, langue, vals): envoyes.append(("modele", nom)); return True

    r = asyncio.run(cr.envoyer_un(c, "2027-01-09", (env, fen_ouverte, modeleur), {}))
    assert r["etat"] == "envoye" and envoyes[0][0] == "22670123456" and "inventaire" in envoyes[0][1]
    r = asyncio.run(cr.envoyer_un(c, "2027-01-09", (env, fen_fermee, modeleur), {}))
    assert r["etat"] == "non_envoye"
    r = asyncio.run(cr.envoyer_un(c, "2027-01-09", (env, fen_fermee, modeleur), {"nom": "info_rdv", "langue": "fr"}))
    assert r["etat"] == "envoye" and ("modele", "info_rdv") in envoyes

    async def casse(tel, txt): raise RuntimeError("boum")
    r = asyncio.run(cr.envoyer_un(c, "2027-01-09", (casse, fen_ouverte, modeleur), {}))
    assert r["etat"] == "echec"


def test_modifier_un_rappel_refuse(monkeypatch):
    async def faux_charger(db): return [_fiche(0)]
    monkeypatch.setattr(cl, "charger", faux_charger)
    with pytest.raises(ValueError, match="ne se modifie pas"):
        asyncio.run(cl.modifier(None, "c1", {"instruction": "y"}, "test"))
