"""Lot 510 — Loois mobile : comptes des médecins (table MédecinT) : liste, recherche, ajout avec refus du doublon, modification, inactivation, suppression refusée si utilisé. Aucun accès réseau (file SQL simulée)."""
import re

import pytest

import android_loois as al
import routes.loois_sql_distant as lsd
from tests.test_android_loois_lot475 import construire_banc, entetes, run, se_connecter  # noqa: F401


def _banc_medecins(tronque=False):
    c, b = construire_banc()
    medecins = [  # IDMédecin, Titre, Nom, Prénoms, Adresse, Téléphone, Cellulaire, E_Mail, Domaine, EnActivité, Commission, Retenue
        ["00001", "Dr", "ZANGRE", "TINBKIETA HERMANE", "", "", "", "", "PRS", "0", "0", "10"],
        ["00004", "DR", "BONKOUNGOU", "HAMIDOU", "", "", "78180450", "", "PRS", "1", "5", "10"],
        ["00013", "Dr", "OUATTARA", "YACOUBA", "", "", "", "", "GYN", "1", "0", "10"],
        [".", "", "CM", "IPALA", "", "", "", "", ".", "1", "0", "10"],
    ]
    utilises = {"00004": 3}
    original = lsd.INTERNE["detail"]

    async def detail(rid):
        sql = b["envoyees"][int(rid[1:])][0]
        if "FROM MédecinT" not in sql and sql != "SELECT Prestation, [Intitulé] FROM Prestations" and not sql.startswith(("INSERT INTO MédecinT", "UPDATE MédecinT", "DELETE FROM MédecinT")) and "A_Acheté WHERE Realisé_par" not in sql and "MédecinsDuJour" not in sql:
            return await original(rid)
        lignes = []
        if sql == "SELECT Prestation, [Intitulé] FROM Prestations":
            lignes = [["PRS", "PRESTATIONS ET SERVICES"], ["GYN", "GYNÉCOLOGIE OBSTÉTRIQUE"], ["PED", "PÉDIATRIE"]]
        elif sql.startswith("SELECT COUNT(*) FROM A_Acheté"):
            lignes = [[str(utilises.get(re.search(r"= '([^']*)'", sql).group(1), 0))]]
        elif sql.startswith("SELECT COUNT(*) FROM MédecinsDuJour"):
            lignes = [["0"]]
        elif sql.startswith("SELECT MAX(IDMédecin)"):
            lignes = [[max((m[0] for m in medecins if m[0].isdigit()), default="")]]
        elif sql.startswith("SELECT") and "WHERE IDMédecin = '" in sql:
            ident = re.search(r"IDMédecin = '([^']*)'", sql).group(1)
            lignes = [m for m in medecins if m[0] == ident]
        elif sql.startswith("SELECT") and "LIKE '%" in sql:
            t = re.search(r"Nom LIKE '%([^%]*)%'", sql).group(1).upper()
            lignes = [m for m in medecins if t in m[2].upper() or t in m[3].upper()]
        elif sql.startswith("SELECT") and "Nom LIKE '" in sql:
            t = re.search(r"Nom LIKE '([^%]*)%'", sql).group(1).upper()
            lignes = [m for m in medecins if m[2].upper().startswith(t)]
        elif sql.startswith("SELECT"):
            lignes = list(medecins)
        elif sql.startswith("INSERT INTO MédecinT"):
            v = re.findall(r"'((?:[^']|'')*)'", sql.split("VALUES")[1])
            fin = re.search(r", (\d), ([0-9.]+), ([0-9.]+)\)$", sql)
            medecins.append([v[0], v[1], v[2], v[3], v[4], v[5], v[6], v[7], v[8], fin.group(1), fin.group(2), fin.group(3)])
        elif sql.startswith("UPDATE MédecinT SET [EnActivité]"):
            ident = re.search(r"IDMédecin = '([^']*)'", sql).group(1)
            val = re.search(r"\[EnActivité\] = (\d)", sql).group(1)
            for m in medecins:
                if m[0] == ident:
                    m[9] = val
        elif sql.startswith("UPDATE MédecinT"):
            ident = re.search(r"WHERE IDMédecin = '([^']*)'$", sql).group(1)
            for m in medecins:
                if m[0] == ident:
                    m[2] = re.search(r"Nom = '((?:[^']|'')*)'", sql).group(1)
                    m[9] = re.search(r"\[EnActivité\] = (\d)", sql).group(1)
        elif sql.startswith("DELETE FROM MédecinT"):
            ident = re.search(r"IDMédecin = '([^']*)'", sql).group(1)
            medecins[:] = [m for m in medecins if m[0] != ident]
        return {"id": rid, "etat": "terminee", "ok": True, "lignes": lignes[:200], "colonnes": [], "message": "", "tronque": tronque and sql.startswith("SELECT") and "WHERE" not in sql}
    lsd.INTERNE["detail"] = detail
    b["etat"]["login"] = "supervisEU"
    r = se_connecter(c, b)
    assert r.status_code == 200 and r.json()["droits"]["administrateur"] is True
    return c, b, entetes(b, r.json()["session"]), medecins


def test_regles_pures_doublon_identifiant_et_validation():
    ms = al.lire_medecins([["00004", "DR", "BONKOUNGOU", "HAMIDOU", "", "", "78180450", "", "PS", "1", "5", "10"]])
    assert ms[0]["en_activite"] is True and ms[0]["commission"] == 5 and ms[0]["cellulaire"] == "78180450"
    assert al.medecin_doublon("bônkoungou", "  hamidou ", ms) is not None and al.medecin_doublon("BONKOUNGOU", "HAMIDOU", ms, sauf_id="00004") is None
    assert al.medecin_doublon("BONKOUNGOU", "AUTRE", ms) is None
    assert al.prochain_identifiant_medecin([{"id": "00018"}, {"id": "."}]) == "00019" and al.prochain_identifiant_medecin([]) == "00001"
    with pytest.raises(ValueError):
        al.medecin_valide({"nom": ""})
    with pytest.raises(ValueError):
        al.medecin_valide({"nom": "X", "retenue": 120})
    with pytest.raises(ValueError):
        al.medecin_valide({"nom": "X" * 31})
    sql = al.sql_inserer_medecin("00019", al.medecin_valide({"nom": "O'BRIEN", "prenoms": "Paul"}))
    assert "'O''BRIEN'" in sql and sql.startswith("INSERT INTO MédecinT") and "_Synchro" not in sql


def test_liste_recherche_et_droits():
    c, b, h, _ = _banc_medecins()
    r = c.post("/api/android/medecins/liste", json={}, headers=h)
    assert r.status_code == 200 and r.json()["total"] == 4 and r.json()["medecins"][0]["en_activite"] is True and r.json()["domaines"] == [{"code": "GYN", "libelle": "GYNÉCOLOGIE OBSTÉTRIQUE"}, {"code": "PED", "libelle": "PÉDIATRIE"}, {"code": "PRS", "libelle": "PRESTATIONS ET SERVICES"}]
    # le code est enregistré, l'intitulé est affiché (liste et fiche)
    assert {m["nom"]: (m["domaine"], m["domaine_libelle"]) for m in r.json()["medecins"]}["OUATTARA"] == ("GYN", "GYNÉCOLOGIE OBSTÉTRIQUE")
    # recherche sans accent ni casse, et filtre « actifs seulement »
    assert [m["nom"] for m in c.post("/api/android/medecins/liste", json={"recherche": "ouattara"}, headers=h).json()["medecins"]] == ["OUATTARA"]
    assert [m["nom"] for m in c.post("/api/android/medecins/liste", json={"recherche": "gynecologie"}, headers=h).json()["medecins"]] == ["OUATTARA"]
    assert all(m["en_activite"] for m in c.post("/api/android/medecins/liste", json={"actifs_seulement": True}, headers=h).json()["medecins"])
    # un caissier ordinaire n'y a pas accès
    b["etat"]["login"] = "tassembh"
    s2 = se_connecter(c, b).json()["session"]
    assert c.post("/api/android/medecins/liste", json={}, headers=entetes(b, s2)).status_code == 403


def test_ajout_refuse_le_doublon_attribue_le_code_et_confirme():
    c, b, h, medecins = _banc_medecins()
    r = c.post("/api/android/medecins/enregistrer", json={"nom": "Bônkoungou", "prenoms": "hamidou"}, headers=h)
    assert r.status_code == 409 and "00004" in r.json()["detail"] and len(medecins) == 4
    r = c.post("/api/android/medecins/enregistrer", json={"titre": "Dr", "nom": "SAWADOGO", "prenoms": "Aïcha", "cellulaire": "70123456", "domaine": "PED", "retenue": 10}, headers=h)
    assert r.status_code == 200 and r.json()["ajoute"] is True and r.json()["medecin"]["id"] == "00014" and r.json()["medecin"]["nom"] == "SAWADOGO"
    assert r.json()["medecin"]["domaine"] == "PED" and r.json()["medecin"]["domaine_libelle"] == "PÉDIATRIE" and medecins[-1][8] == "PED"        # code enregistré, intitulé rendu
    assert medecins[-1][0] == "00014" and medecins[-1][9] == "1"
    # modification (le code ne change pas) ; renommer vers un nom déjà pris est refusé
    r = c.post("/api/android/medecins/enregistrer", json={"id": "00014", "nom": "SAWADOGO N", "prenoms": "Aïcha", "en_activite": False}, headers=h)
    assert r.status_code == 200 and r.json()["ajoute"] is False and medecins[-1][2] == "SAWADOGO N" and medecins[-1][9] == "0"
    assert c.post("/api/android/medecins/enregistrer", json={"id": "00014", "nom": "OUATTARA", "prenoms": "YACOUBA"}, headers=h).status_code == 409
    assert c.post("/api/android/medecins/enregistrer", json={"id": "99999", "nom": "NOUVEAU"}, headers=h).status_code == 404
    assert c.post("/api/android/medecins/enregistrer", json={"nom": ""}, headers=h).status_code == 422
    # spécialité : liste finie liée à la table des domaines ; la valeur déjà enregistrée du médecin reste admise
    r = c.post("/api/android/medecins/enregistrer", json={"nom": "NOUVEAU", "domaine": "ASTROLOGIE"}, headers=h)
    assert r.status_code == 422 and "Spécialité inconnue" in r.json()["detail"]
    assert c.post("/api/android/medecins/enregistrer", json={"id": "00014", "nom": "SAWADOGO N", "prenoms": "Aïcha", "domaine": "PED"}, headers=h).status_code == 200
    journal = run(b["db"].settings.find_one({"_id": "android_journal"}))["lignes"]
    assert any(l["action"] == "medecin_enregistrer" and l["resultat"] == "refuse" for l in journal)


def test_ajout_avec_liste_tronquee_utilise_la_recherche_hfsql():
    c, b, h, medecins = _banc_medecins(tronque=True)
    assert c.post("/api/android/medecins/enregistrer", json={"nom": "OUATTARA", "prenoms": "yacouba"}, headers=h).status_code == 409
    r = c.post("/api/android/medecins/enregistrer", json={"nom": "KABORE", "prenoms": "Eric"}, headers=h)
    assert r.status_code == 200 and r.json()["medecin"]["id"] == "00014"


def test_inactivation_et_suppression_protegee():
    c, b, h, medecins = _banc_medecins()
    assert c.post("/api/android/medecins/activite", json={"id": "00001", "en_activite": False}, headers=h).status_code == 422          # déjà inactif
    r = c.post("/api/android/medecins/activite", json={"id": "00004", "en_activite": False}, headers=h)
    assert r.status_code == 200 and r.json()["medecin"]["en_activite"] is False and medecins[1][9] == "0"
    # utilisé dans des reçus : suppression refusée, on propose d'inactiver
    r = c.post("/api/android/medecins/supprimer", json={"id": "00004"}, headers=h)
    assert r.status_code == 409 and "Inactivez" in r.json()["detail"] and any(m[0] == "00004" for m in medecins)
    # jamais utilisé : supprimé et confirmé
    r = c.post("/api/android/medecins/supprimer", json={"id": "00001"}, headers=h)
    assert r.status_code == 200 and not any(m[0] == "00001" for m in medecins)
    assert c.post("/api/android/medecins/supprimer", json={"id": "00001"}, headers=h).status_code == 404
    assert c.post("/api/android/medecins/supprimer", json={"id": "00001'; DROP"}, headers=h).status_code == 422


def test_medecins_reserves_au_superviseur_de_biolog_pas_a_aizenta():
    """Aizenta n'a pas de médecins : même son superviseur (AIZ) n'y a pas accès ; Biolog : superviseur seulement, jamais le laboratoire ni un caissier."""
    assert al.droits(al.ESPACES["aizenta"], "AIZ", "", False, False)["medecins"] is False
    assert al.droits(al.ESPACES["biolog"], "SUPERVISEU", "", False, False)["medecins"] is True
    assert al.droits(al.ESPACES["biolog"], "TASSEMBH", "", False, False)["medecins"] is False
    assert al.droits(al.ESPACES["biolog"], "LAB1", "labo", True, True)["medecins"] is False


def test_specialites_secours_sur_la_table_domaine_si_prestations_est_vide():
    c, b, h, _ = _banc_medecins()
    original = lsd.INTERNE["detail"]

    async def detail(rid):
        sql = b["envoyees"][int(rid[1:])][0]
        if sql == "SELECT Prestation, [Intitulé] FROM Prestations":
            return {"id": rid, "etat": "terminee", "ok": True, "lignes": [], "colonnes": [], "message": ""}
        if sql == "SELECT Domaine, Domaine FROM Domaine":
            return {"id": rid, "etat": "terminee", "ok": True, "lignes": [["CARDIOLOGIE", "CARDIOLOGIE"]], "colonnes": [], "message": ""}
        return await original(rid)
    lsd.INTERNE["detail"] = detail
    assert c.post("/api/android/medecins/liste", json={}, headers=h).json()["domaines"] == [{"code": "CARDIOLOGIE", "libelle": "CARDIOLOGIE"}]
