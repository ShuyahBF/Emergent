"""Lot 513 — Loois mobile : menu « Tiers » (tables Assurance et PreneurC, écrans calqués sur Biolog) : liste, recherche, création avec CODE AUTOMATIQUE, modification, doublons, droits. Aucun accès réseau (file SQL simulée)."""
import re

import android_loois as al
import routes.loois_sql_distant as lsd
from tests.test_android_loois_lot475 import construire_banc, entetes, se_connecter  # noqa: F401


def _separer(texte):
    """Découpe « a, 'b, c', 3 » en éléments, sans couper dans les apostrophes (doublées : '')."""
    morceaux, courant, dans = [], "", False
    for c in texte:
        if c == "'":
            dans = not dans
        if c == "," and not dans:
            morceaux.append(courant.strip()); courant = ""
        else:
            courant += c
    morceaux.append(courant.strip())
    return morceaux


def _valeur(v):
    return v[1:-1].replace("''", "'") if v.startswith("'") else v


def _banc_tiers():
    c, b = construire_banc()
    # lignes = dictionnaires colonne → valeur (colonnes HFSQL sans crochets), rendues dans l'ordre demandé par la requête
    assurances = [{"Assurance": "SONAR ASSURANCES", "Nom": "SONAR ASSURANCES", "PPC": "80", "pourcPénalitéRetard": "15", "avecPénalitésRetardPaiement": "0", "DateEffetCalculPénalités": ""},
                  {"Assurance": "ALLIANZ", "Nom": "ALLIANZ 100%", "PPC": "100", "pourcPénalitéRetard": "15", "avecPénalitésRetardPaiement": "1", "DateEffetCalculPénalités": "20260101"}]
    preneurs = [{"Code_PreneurC": "AIR BURKINA", "Nom": "AIR BURKINA 80%", "PPC": "80", "Part_Assure_Fixe": "1600", "PlafondConsultation": "8000", "LimiteBons_Relevé": "45", "Frais_Traitement_Bon": "0", "Code_Assurance": "ALLIANZ", "FN_FormeJuridique": "SARL"},
                {"Code_PreneurC": "AFDC", "Nom": "AFDC 80%", "PPC": "80", "LimiteBons_Relevé": "45"}]
    tables = {"Assurance": (assurances, "Assurance"), "PreneurC": (preneurs, "Code_PreneurC")}
    original = lsd.INTERNE["detail"]

    async def detail(rid):
        sql = b["envoyees"][int(rid[1:])][0]
        m = re.search(r"(?:FROM|INTO|UPDATE) (Assurance|PreneurC)\b", sql)
        if not m:
            return await original(rid)
        lignes_t, cle = tables[m.group(1)]
        sans = lambda x: x.strip("[]")
        lignes = []
        if sql.startswith("SELECT"):
            colonnes = [sans(x) for x in _separer(re.match(r"SELECT (.*?) FROM", sql).group(1))]
            pag = re.search(r" ORDER BY Nom LIMIT (\d+) OFFSET (\d+)$", sql)
            sql_sans = sql[:pag.start()] if pag else sql
            w = re.search(rf"WHERE {cle} = '((?:[^']|'')*)'$", sql_sans)
            n = re.search(r"Nom LIKE '%([^%]*)%'", sql_sans)
            d = re.search(r"Nom LIKE '([^%']*)%'$", sql_sans)
            affilies = "Code_Assurance <> ''" in sql_sans
            if w:
                sel = [x for x in lignes_t if x[cle] == w.group(1).replace("''", "'")]
            elif n:
                sel = [x for x in lignes_t if n.group(1).upper() in x["Nom"].upper() or n.group(1).upper() in x[cle].upper()]
            elif d:
                sel = [x for x in lignes_t if x["Nom"].upper().startswith(d.group(1).upper())]
            elif affilies:
                sel = [x for x in lignes_t if x.get("Code_Assurance")]
            else:
                sel = list(lignes_t)
            if pag:
                sel = sorted(sel, key=lambda x: x["Nom"])[int(pag.group(2)):][:int(pag.group(1))]      # LIMIT … OFFSET comme HFSQL
            lignes = [[x.get(col, "") for col in colonnes] for x in sel]
        elif sql.startswith("INSERT INTO"):
            cols = [sans(x) for x in _separer(re.search(r"\((.*?)\) VALUES", sql).group(1))]
            vals = [_valeur(v) for v in _separer(sql.split("VALUES (", 1)[1].rsplit(")", 1)[0])]
            assert len(cols) == len(vals)
            lignes_t.append(dict(zip(cols, vals)))
        elif sql.startswith("UPDATE"):
            code = re.search(rf"WHERE {cle} = '((?:[^']|'')*)'$", sql).group(1)
            corps = sql.split(" SET ", 1)[1].rsplit(" WHERE ", 1)[0]
            for x in lignes_t:
                if x[cle] == code:
                    for aff in _separer(corps):
                        col, val = aff.split(" = ", 1)
                        x[sans(col)] = _valeur(val)
        return {"id": rid, "etat": "terminee", "ok": True, "lignes": lignes[:200], "colonnes": [], "message": "", "tronque": False}
    lsd.INTERNE["detail"] = detail
    b["etat"]["login"] = "supervisEU"
    r = se_connecter(c, b)
    assert r.status_code == 200 and r.json()["droits"]["tiers"] is True
    return c, b, entetes(b, r.json()["session"]), tables


def test_regles_pures_code_automatique_validation_et_sql():
    # code automatique comme dans Biolog : nom sans son pourcentage ; avec le pourcentage collé si déjà pris
    assert al.candidats_code("AFDC 80%", 80)[:2] == ["AFDC", "AFDC80"]
    assert al.candidats_code("AIR BURKINA 100 %", 100)[:2] == ["AIR BURKINA", "AIR BURKINA100"]
    assert al.candidats_code("ALINK TELECOM FASO 80%", 80)[0] == "ALINK TELECOM FASO" and all(len(x) <= 19 for x in al.candidats_code("UNE ASSURANCE AU NOM VRAIMENT TROP LONG 80%", 80))
    assert al.code_tiers_valide("AIR BURKINA") and al.code_tiers_valide("A C I") and not al.code_tiers_valide(" X") and not al.code_tiers_valide("x" * 20) and not al.code_tiers_valide("")
    d = al.tiers_valide("preneur", {"nom": "  AFDC   80% ", "ppc": "80", "telephone": "70", "rccm": "R1", "ifu": "I1", "raison_sociale": "Action"})
    assert d["nom"] == "AFDC 80%" and d["ppc"] == 80
    sql = al.sql_inserer_tiers("preneur", "AFDC", d)
    assert sql.startswith("INSERT INTO PreneurC (Code_PreneurC, Nom, [Téléphone]") and "RCCM, FN_RCCM, IFU, FN_IFU" in sql and sql.endswith("1)") and "Frais_Traitement_Bon" not in sql and "PlafondConsultation" not in sql
    upd = al.sql_modifier_tiers("preneur", "AFDC", d)
    assert upd.endswith("WHERE Code_PreneurC = 'AFDC'") and "EstActif" not in upd and "Code_PreneurC =" not in upd.split(" WHERE ")[0]
    da = al.tiers_valide("assurance", {"nom": "L'UNION", "ppc": 70, "penalites": True, "date_effet": "2026-01-31", "pct_penalite": 12.5})
    assert "'20260131'" in al.sql_inserer_tiers("assurance", "UNION", da) and "L''UNION" in al.sql_inserer_tiers("assurance", "UNION", da)
    sans_date = al.sql_modifier_tiers("assurance", "UNION", al.tiers_valide("assurance", {"nom": "X", "ppc": 1}))
    assert "DateEffetCalculPénalités" not in sans_date                          # date vide : colonne laissée telle quelle
    assert al.date_hfsql("20260115") == "2026-01-15" and al.date_hfsql("00000000") == "" and al.date_hfsql("") == ""
    for mauvais in ({"nom": ""}, {"nom": "X", "ppc": 101}, {"nom": "X", "ppc": 80.5}, {"nom": "X", "email": "pas-un-mail"}, {"nom": "x" * 61}, {"nom": "X", "date_effet": "31/01/2026"}, {"nom": "X", "pct_penalite": 150}):
        try:
            al.tiers_valide("assurance", mauvais)
            raise AssertionError("aurait dû être refusé")
        except ValueError:
            pass
    try:
        al.tiers_valide("preneur", {"nom": "X", "rccm": "x" * 21})
        raise AssertionError("RCCM trop long")
    except ValueError:
        pass
    assert al.tiers_doublon("Sonar  assurances", [{"id": "1", "nom": "SONAR ASSURANCES"}]) is not None
    assert al.tiers_doublon("Sonar assurances", [{"id": "1", "nom": "SONAR ASSURANCES"}], sauf_id="1") is None


def test_listes_colonnes_de_biolog_souscripteurs_et_droits():
    c, b, h, _ = _banc_tiers()
    r = c.post("/api/android/tiers/liste", json={"type": "assurance"}, headers=h).json()
    assert r["a_suite"] is False and r["suivant"] == 2 and [f["id"] for f in r["fiches"]] == ["ALLIANZ", "SONAR ASSURANCES"]
    allianz = r["fiches"][0]
    assert allianz["penalites"] is True and allianz["date_effet"] == "2026-01-01" and allianz["pct_penalite"] == 15.0 and allianz["ppc"] == 100
    assert [x["id"] for x in r["souscripteurs"]] == ["AIR BURKINA"] and r["souscripteurs"][0]["code_assurance"] == "ALLIANZ" and r["souscripteurs"][0]["plafond"] == 8000.0
    p = c.post("/api/android/tiers/liste", json={"type": "preneur"}, headers=h).json()
    air = next(f for f in p["fiches"] if f["id"] == "AIR BURKINA")
    assert (air["part_fixe"], air["plafond"], air["limite_bons"], air["frais_bon"]) == (1600.0, 8000.0, 45, 0.0) and air["code_assurance"] == "ALLIANZ"
    assert p["formes_juridiques"] == ["SARL"] and {x["code"] for x in p["assurances"]} == {"ALLIANZ", "SONAR ASSURANCES"}
    assert [f["nom"] for f in c.post("/api/android/tiers/liste", json={"type": "preneur", "recherche": "afdc"}, headers=h).json()["fiches"]] == ["AFDC 80%"]
    assert c.post("/api/android/tiers/liste", json={"type": "inconnu"}, headers=h).status_code == 422
    b["etat"]["login"] = "tassembh"
    s2 = se_connecter(c, b).json()["session"]
    assert c.post("/api/android/tiers/liste", json={"type": "assurance"}, headers=entetes(b, s2)).status_code == 403


def test_creation_attribue_le_code_automatiquement_et_refuse_le_doublon():
    c, b, h, tables = _banc_tiers()
    base = {"type": "preneur", "nouveau": True}
    assert c.post("/api/android/tiers/enregistrer", json={**base, "nom": "afdc 80%", "ppc": 80}, headers=h).status_code == 409                    # nom identique
    assert c.post("/api/android/tiers/enregistrer", json={**base, "nom": "NSIA", "ppc": 80, "code_assurance": "ZZZ"}, headers=h).status_code == 422     # assurance inconnue
    r = c.post("/api/android/tiers/enregistrer", json={**base, "nom": "AIR BURKINA 100 %", "ppc": 100, "raison_sociale": "Air Burkina SA", "rccm": "BF-1", "ifu": "0001"}, headers=h)
    assert r.status_code == 200 and r.json()["ajoute"] is True and r.json()["fiche"]["id"] == "AIR BURKINA100"                                 # « AIR BURKINA » est pris : pourcentage collé
    ligne = next(x for x in tables["PreneurC"][0] if x["Code_PreneurC"] == "AIR BURKINA100")
    assert ligne["FN_Raison_Sociale"] == "Air Burkina SA" and ligne["RCCM"] == "BF-1" and ligne["FN_RCCM"] == "BF-1" and ligne["EstActif"] == "1"
    r = c.post("/api/android/tiers/enregistrer", json={"type": "assurance", "nouveau": True, "nom": "NSIA VIE 70%", "ppc": 70}, headers=h)
    assert r.status_code == 200 and r.json()["fiche"]["id"] == "NSIA VIE" and r.json()["fiche"]["penalites"] is False


def test_modification_garde_le_code_et_ne_touche_pas_aux_parametres_de_facturation():
    c, b, h, tables = _banc_tiers()
    r = c.post("/api/android/tiers/enregistrer", json={"type": "preneur", "id": "AIR BURKINA", "nom": "AIR BURKINA 80%", "ppc": 85, "code_assurance": "SONAR ASSURANCES", "telephone": "25000000"}, headers=h)
    assert r.status_code == 200 and r.json()["ajoute"] is False and r.json()["fiche"]["ppc"] == 85 and r.json()["fiche"]["code_assurance"] == "SONAR ASSURANCES"
    ligne = tables["PreneurC"][0][0]
    assert ligne["Code_PreneurC"] == "AIR BURKINA" and ligne["PlafondConsultation"] == "8000" and ligne["Part_Assure_Fixe"] == "1600"        # facturation intacte
    r = c.post("/api/android/tiers/enregistrer", json={"type": "assurance", "id": "SONAR ASSURANCES", "nom": "SONAR ASSURANCES", "ppc": 80, "penalites": True, "date_effet": "2026-02-01", "pct_penalite": 20}, headers=h)
    assert r.status_code == 200 and r.json()["fiche"]["penalites"] is True and r.json()["fiche"]["date_effet"] == "2026-02-01" and r.json()["fiche"]["pct_penalite"] == 20.0
    assert c.post("/api/android/tiers/enregistrer", json={"type": "assurance", "id": "FANTOME", "nom": "FANTOME", "ppc": 1}, headers=h).status_code == 404
    assert c.post("/api/android/tiers/enregistrer", json={"type": "assurance", "id": "SONAR ASSURANCES", "nom": "ALLIANZ 100%", "ppc": 1}, headers=h).status_code == 409       # nom déjà pris par une autre fiche


def test_pagination_au_dela_de_200_fiches_et_recherche_sur_toute_la_table():
    c, b, h, tables = _banc_tiers()
    tables["PreneurC"][0].extend({"Code_PreneurC": f"P{i:03d}", "Nom": f"PRENEUR {i:03d}", "PPC": "80"} for i in range(448))        # 450 preneurs en tout
    p1 = c.post("/api/android/tiers/liste", json={"type": "preneur"}, headers=h).json()
    assert len(p1["fiches"]) == 200 and p1["a_suite"] is True and p1["suivant"] == 200 and "assurances" in p1                                  # annexes seulement avec la 1re page
    p2 = c.post("/api/android/tiers/liste", json={"type": "preneur", "decalage": p1["suivant"]}, headers=h).json()
    p3 = c.post("/api/android/tiers/liste", json={"type": "preneur", "decalage": p2["suivant"]}, headers=h).json()
    assert len(p2["fiches"]) == 200 and p2["a_suite"] is True and len(p3["fiches"]) == 50 and p3["a_suite"] is False and "assurances" not in p2
    ids = [f["id"] for f in p1["fiches"] + p2["fiches"] + p3["fiches"]]
    assert len(ids) == 450 and len(set(ids)) == 450                                                                                           # aucune fiche perdue ni répétée
    # la recherche porte sur TOUTE la table (pas seulement sur les pages lues)
    trouve = c.post("/api/android/tiers/liste", json={"type": "preneur", "recherche": "PRENEUR 447"}, headers=h).json()
    assert [f["id"] for f in trouve["fiches"]] == ["P447"] and trouve["recherche"] == "PRENEUR 447"


def test_type_prise_en_charge_int_bon_ext_et_libelle_des_assurances():
    c, b, h, tables = _banc_tiers()
    p = c.post("/api/android/tiers/liste", json={"type": "preneur"}, headers=h).json()
    assert {x["code"]: x["libelle"] for x in p["assurances"]} == {"ALLIANZ": "ALLIANZ 100% (100%)", "SONAR ASSURANCES": "SONAR ASSURANCES (80%)"}     # « NOM (PPC %) » comme dans Biolog
    base = {"type": "preneur", "nouveau": True, "ppc": 100}
    assert c.post("/api/android/tiers/enregistrer", json={**base, "nom": "AIR FRANCE 100%", "type_ppc": "ZZZ"}, headers=h).status_code == 422
    r = c.post("/api/android/tiers/enregistrer", json={**base, "nom": "AIR FRANCE 100%", "type_ppc": "EXT", "code_assurance": "ALLIANZ"}, headers=h)
    assert r.status_code == 200 and r.json()["fiche"]["id"] == "AIR FRANCE" and r.json()["fiche"]["type_ppc"] == "EXT"
    # modification sans type précisé : la valeur enregistrée n'est pas touchée
    r = c.post("/api/android/tiers/enregistrer", json={"type": "preneur", "id": "AIR FRANCE", "nom": "AIR FRANCE 100%", "ppc": 100, "telephone": "70"}, headers=h)
    assert r.status_code == 200 and r.json()["fiche"]["type_ppc"] == "EXT"
    assert al.TYPES_PPC == {"INT": "INTERNE", "BON": "BON NORMAL", "EXT": "EXTERNE"}


def test_tiers_reserves_au_superviseur_de_biolog():
    assert al.droits(al.ESPACES["aizenta"], "AIZ", "", False, False)["tiers"] is False
    assert al.droits(al.ESPACES["biolog"], "SUPERVISEU", "", False, False)["tiers"] is True
    assert al.droits(al.ESPACES["biolog"], "TASSEMBH", "", False, False)["tiers"] is False
    assert al.droits(al.ESPACES["biolog"], "LAB1", "labo", True, True)["tiers"] is False
