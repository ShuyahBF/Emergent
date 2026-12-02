"""Lot 513 — Loois mobile : menu « Tiers » (tables Assurance et PreneurC) : liste, recherche, création (code saisi, doublons refusés), modification, inactivation, droits. Aucun accès réseau (file SQL simulée)."""
import re

import android_loois as al
import routes.loois_sql_distant as lsd
from tests.test_android_loois_lot475 import construire_banc, entetes, se_connecter  # noqa: F401


def _banc_tiers():
    c, b = construire_banc()
    # Assurance : Assurance, Nom, Adresse, Téléphone, Fax, EMail, PPC, EstActif
    assurances = [["00001", "SONAR ASSURANCES", "Ouaga", "25300000", "", "", "80", "1"], ["00002", "ALLIANZ", "", "", "", "", "70", "0"]]
    # PreneurC : Code_PreneurC, Nom, Adresse, Téléphone, Fax, EMail, PPC, EstActif, Code_Assurance, Ville, Bp, IFU, RCCM, PlafondConsultation
    preneurs = [["00010", "BANQUE ATLANTIQUE", "", "", "", "", "100", "1", "", "OUAGA", "", "", "", "15000"],
                ["00011", "MINISTERE SANTE", "", "", "", "", "80", "1", "00001", "", "", "", "", ""]]
    tables = {"Assurance": (assurances, "Assurance"), "PreneurC": (preneurs, "Code_PreneurC")}
    original = lsd.INTERNE["detail"]

    async def detail(rid):
        sql = b["envoyees"][int(rid[1:])][0]
        m = re.search(r"(?:FROM|INTO|UPDATE) (Assurance|PreneurC)\b", sql)
        if not m:
            return await original(rid)
        lignes_t, cle = tables[m.group(1)]
        lignes = []
        if sql.startswith("SELECT"):
            w = re.search(rf"WHERE {cle} = '((?:[^']|'')*)'$", sql)
            n = re.search(r"Nom LIKE '%([^%]*)%'", sql)
            p = re.search(r"Nom LIKE '([^%]*)%'$", sql)
            if w:
                lignes = [x for x in lignes_t if x[0] == w.group(1).replace("''", "'")]
            elif n:
                lignes = [x for x in lignes_t if n.group(1).upper() in x[1].upper()]
            elif p:
                lignes = [x for x in lignes_t if x[1].upper().startswith(p.group(1).upper())]
            else:
                lignes = list(lignes_t)
        elif sql.startswith("INSERT INTO"):
            v = re.findall(r"'((?:[^']|'')*)'|(?<![\w'])(-?[0-9]+(?:\.[0-9]+)?)(?![\w'])", sql.split("VALUES")[1])
            lignes_t.append([(a or b2).replace("''", "'") for a, b2 in v])
        elif sql.startswith("UPDATE"):
            code = re.search(rf"WHERE {cle} = '([^']*)'$", sql).group(1)
            for x in lignes_t:
                if x[0] == code:
                    x[1] = re.search(r"Nom = '((?:[^']|'')*)'", sql).group(1).replace("''", "'")
                    x[6] = re.search(r"PPC = (\d+)", sql).group(1)
                    x[7] = re.search(r"EstActif = (\d)", sql).group(1)
        return {"id": rid, "etat": "terminee", "ok": True, "lignes": lignes[:200], "colonnes": [], "message": "", "tronque": False}
    lsd.INTERNE["detail"] = detail
    b["etat"]["login"] = "supervisEU"
    r = se_connecter(c, b)
    assert r.status_code == 200 and r.json()["droits"]["tiers"] is True
    return c, b, entetes(b, r.json()["session"]), tables


def test_regles_pures_validation_code_suivant_et_doublon():
    assert al.code_suivant_tiers([{"id": "00009"}, {"id": "00012"}]) == "00013"
    assert al.code_suivant_tiers([{"id": "A1"}, {"id": "00012"}]) == ""          # codes non numériques : pas de suggestion
    assert al.code_suivant_tiers([]) == ""
    assert al.code_tiers_valide("0042") and not al.code_tiers_valide("a b") and not al.code_tiers_valide("x" * 20)
    d = al.tiers_valide("preneur", {"nom": "  Banque   Atlantique ", "ppc": "80", "plafond": "12 000".replace(" ", ""), "email": "a@b.bf"})
    assert d["nom"] == "Banque Atlantique" and d["ppc"] == 80 and d["plafond"] == 12000.0
    for mauvais in ({"nom": ""}, {"nom": "X", "ppc": 101}, {"nom": "X", "ppc": 80.5}, {"nom": "X", "email": "pas-un-mail"}, {"nom": "x" * 61}):
        try:
            al.tiers_valide("assurance", mauvais)
            raise AssertionError("aurait dû être refusé")
        except ValueError:
            pass
    assert al.tiers_doublon("Sonar  assurances", [{"id": "1", "nom": "SONAR ASSURANCES"}]) is not None
    assert al.tiers_doublon("Sonar assurances", [{"id": "1", "nom": "SONAR ASSURANCES"}], sauf_id="1") is None
    sql = al.sql_modifier_tiers("assurance", "00001", al.tiers_valide("assurance", {"nom": "L'Union", "ppc": 60}))
    assert sql.startswith("UPDATE Assurance SET Nom = 'L''Union'") and sql.endswith("WHERE Assurance = '00001'") and "Assurance = '00001', " not in sql


def test_liste_recherche_et_droits():
    c, b, h, _ = _banc_tiers()
    r = c.post("/api/android/tiers/liste", json={"type": "assurance"}, headers=h)
    assert r.status_code == 200 and r.json()["total"] == 2 and r.json()["fiches"][0]["actif"] is True and r.json()["code_suivant"] == "00003"
    assert [f["nom"] for f in c.post("/api/android/tiers/liste", json={"type": "assurance", "recherche": "allianz"}, headers=h).json()["fiches"]] == ["ALLIANZ"]
    assert all(f["actif"] for f in c.post("/api/android/tiers/liste", json={"type": "assurance", "actifs_seulement": True}, headers=h).json()["fiches"])
    p = c.post("/api/android/tiers/liste", json={"type": "preneur"}, headers=h).json()
    assert p["total"] == 2 and {f["id"]: f["plafond"] for f in p["fiches"]} == {"00010": 15000.0, "00011": 0.0}
    assert {x["code"] for x in p["assurances"]} == {"00001", "00002"}
    assert c.post("/api/android/tiers/liste", json={"type": "inconnu"}, headers=h).status_code == 422
    b["etat"]["login"] = "tassembh"
    s2 = se_connecter(c, b).json()["session"]
    assert c.post("/api/android/tiers/liste", json={"type": "assurance"}, headers=entetes(b, s2)).status_code == 403


def test_creation_refuse_code_existant_et_nom_identique_puis_confirme():
    c, b, h, tables = _banc_tiers()
    base = {"type": "assurance", "nouveau": True, "ppc": 75}
    assert c.post("/api/android/tiers/enregistrer", json={**base, "id": "00001", "nom": "AUTRE NOM"}, headers=h).status_code == 409          # code existant
    assert c.post("/api/android/tiers/enregistrer", json={**base, "id": "00003", "nom": "sonar assurances"}, headers=h).status_code == 409    # nom identique
    assert c.post("/api/android/tiers/enregistrer", json={**base, "id": "", "nom": "NSIA"}, headers=h).status_code == 422                       # code obligatoire
    r = c.post("/api/android/tiers/enregistrer", json={**base, "id": "00003", "nom": "NSIA VIE"}, headers=h)
    assert r.status_code == 200 and r.json()["ajoute"] is True and r.json()["fiche"]["id"] == "00003" and r.json()["fiche"]["ppc"] == 75
    assert [x[1] for x in tables["Assurance"][0]][-1] == "NSIA VIE"


def test_modification_inactivation_et_preneur_avec_assurance_connue():
    c, b, h, tables = _banc_tiers()
    r = c.post("/api/android/tiers/enregistrer", json={"type": "assurance", "id": "00002", "nom": "ALLIANZ BF", "ppc": 70, "actif": True}, headers=h)
    assert r.status_code == 200 and r.json()["ajoute"] is False and r.json()["fiche"]["actif"] is True and tables["Assurance"][0][1][1] == "ALLIANZ BF"
    r = c.post("/api/android/tiers/enregistrer", json={"type": "assurance", "id": "00001", "nom": "SONAR ASSURANCES", "ppc": 80, "actif": False}, headers=h)
    assert r.status_code == 200 and tables["Assurance"][0][0][7] == "0"                                                                       # inactivée, jamais supprimée
    assert c.post("/api/android/tiers/enregistrer", json={"type": "assurance", "id": "99999", "nom": "FANTOME", "ppc": 1}, headers=h).status_code == 404
    # preneur : l'assurance doit exister
    ko = c.post("/api/android/tiers/enregistrer", json={"type": "preneur", "nouveau": True, "id": "00012", "nom": "NOUVEAU", "ppc": 50, "code_assurance": "ZZZ"}, headers=h)
    assert ko.status_code == 422 and "Assurance inconnue" in ko.json()["detail"]
    ok = c.post("/api/android/tiers/enregistrer", json={"type": "preneur", "nouveau": True, "id": "00012", "nom": "NOUVEAU", "ppc": 50, "code_assurance": "00002", "plafond": 20000}, headers=h)
    assert ok.status_code == 200 and ok.json()["fiche"]["code_assurance"] == "00002" and ok.json()["fiche"]["plafond"] == 20000.0


def test_tiers_reserves_au_superviseur_de_biolog():
    assert al.droits(al.ESPACES["aizenta"], "AIZ", "", False, False)["tiers"] is False
    assert al.droits(al.ESPACES["biolog"], "SUPERVISEU", "", False, False)["tiers"] is True
    assert al.droits(al.ESPACES["biolog"], "TASSEMBH", "", False, False)["tiers"] is False
    assert al.droits(al.ESPACES["biolog"], "LAB1", "labo", True, True)["tiers"] is False
