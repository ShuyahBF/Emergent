"""Lot 514 — Loois mobile : Registre des prestations (Biolog) : lecture par pages des lignes de reçus d'une période, filtres, correction du médecin (Realisé_par + IdentitéPrestataire) relue, droits.
Aucun accès réseau (file SQL simulée). Mêmes règles que Loois Windows (RegistrePrestationsLogique)."""
import re
from datetime import date, datetime

import android_loois as al
import routes.loois_sql_distant as lsd
from tests.test_android_loois_lot475 import construire_banc, entetes, se_connecter  # noqa: F401


def test_regles_pures_identite_requetes_filtres_et_correction():
    assert al.identite_prestataire("BARRAALI", "", "DR") == "BARRAALI (DR)"
    assert al.identite_prestataire(" OUEDRAOGO ", "Awa", "(Pr)") == "OUEDRAOGO Awa (Pr)" and al.identite_prestataire("KONE", None, None) == "KONE"
    sql = al.sql_registre_recus(date(2026, 10, 3), date(2026, 10, 3), 200, "diallo", "2683")
    assert "'20261003'" in sql and "'20261004'" in sql and "LIKE '%diallo%'" in sql and "'%2683%'" in sql and sql.endswith("LIMIT 200 OFFSET 200") and "JOIN" not in sql
    assert "'" not in al._recherche_sql("x'; DROP")                                   # texte de recherche nettoyé
    recus = al.lire_registre_recus([["R-1", "20261003", "diallo karfa", "340167", "0", "8000"], ["", "", "", "", "", ""]])
    assert len(recus) == 1 and recus[0]["patient"] == "DIALLO KARFA" and recus[0]["part_assureur"] == 8000
    lignes = [["R-1", "P1", "1", "8000", "CONSULT", "", ""], ["R-1", "P2", "2", "1 500", "LABO", "M7", "BARRAALI (DR)"], ["R-9", "P1", "1", "1", "X", "", ""]]
    reg = al.assembler_registre(recus, lignes, {"P1": "CONSULTATION GENERALE (-)"})
    assert [l["code_produit"] for l in reg] == ["P1", "P2"] and reg[0]["produit"] == "CONSULTATION GENERALE (-)" and reg[1]["produit"] == "P2" and reg[1]["montant"] == 3000
    assert reg[1]["prestataire"] == "BARRAALI (DR)" and reg[0]["prestataire"] == ""
    assert [l["code_produit"] for l in al.filtrer_registre(reg, al.SANS_PRESTATAIRE)] == ["P1"] and [l["code_produit"] for l in al.filtrer_registre(reg, "m7")] == ["P2"]
    assert [l["code_produit"] for l in al.filtrer_registre(reg, "", "labo")] == ["P2"]
    maj = al.sql_corriger_prestataire("R-1", "P1", "", "", "M9", "TRAORE Ali (DR)")
    assert maj.startswith("UPDATE A_Acheté SET Realisé_par = 'M9', IdentitéPrestataire = 'TRAORE Ali (DR)' WHERE") and "(Realisé_par = '' OR Realisé_par IS NULL)" in maj
    assert "Realisé_par = 'M7'" in al.sql_corriger_prestataire("R-1", "P2", "M7", "BARRAALI (DR)", "", "")
    assert "D''ARC" in al.sql_corriger_prestataire("R-1", "P1", "", "", "M9", "D'ARC (DR)")
    assert al.correction_confirmee([["M9", "TRAORE Ali (DR)"]], "M9", "TRAORE Ali (DR)") and not al.correction_confirmee([["M7", "X"]], "M9", "TRAORE Ali (DR)")
    assert al.code_prestataire_valide("M7") and not al.code_prestataire_valide("M7'; DROP") and not al.code_prestataire_valide("")


def _banc_registre():
    c, b = construire_banc()
    lignes_achat = [
        {"Référence": "R-202683991", "Code Produit": "P1", "Qte Livrée": "1", "Prix Public": "8000", "Domaine": "CONSULT", "Realisé_par": "", "IdentitéPrestataire": ""},
        {"Référence": "R-202684067", "Code Produit": "P2", "Qte Livrée": "1", "Prix Public": "10000", "Domaine": "NEURO", "Realisé_par": "M7", "IdentitéPrestataire": "BARRAALI (DR)"},
    ]
    recus = [{"Référence": "R-202683991", "Date Vente": "20261003", "Libellé": "diallo karfa", "Dossier": "340167", "PArtAssuré": "0", "PArtAssureur": "8000", "Code Client": "CL1", "Matricule": "00101"},
             {"Référence": "R-202684067", "Date Vente": "20261003", "Libellé": "barraali x", "Dossier": "340253", "PArtAssuré": "10000", "PArtAssureur": "0", "Code Client": "CL2   ", "Matricule": ""}]
    medecins = [["M7", "DR", "BARRAALI", "", "", "", "", "", "NEURO", "1", "0", "0"], ["M9", "DR", "TRAORE", "Ali", "", "", "", "", "GYNECO", "1", "0", "0"]]
    original = lsd.INTERNE["detail"]
    b["ecritures"] = []
    b["rapprochement"] = [{"Ref": "R-202684067", "Code": "M7", "Nom": "BARRAALI", "Prestation": "CONSULTATION NEUROLOGIE"}]

    async def detail(rid):
        sql = b["envoyees"][int(rid[1:])][0]
        lignes = []
        if "FROM VenteClinique" in sql and "LIMIT 200 OFFSET" in sql:
            lignes = [[r[k] for k in ("Référence", "Date Vente", "Libellé", "Dossier", "PArtAssuré", "PArtAssureur", "Code Client", "Matricule")] for r in recus
                      if (not re.search(r"\[Code Client\] LIKE '([^']*)%'", sql) or r["Code Client"].startswith(re.search(r"\[Code Client\] LIKE '([^']*)%'", sql).group(1))) and (not re.search(r"Libellé LIKE '%([^%]*)%'", sql) or re.search(r"Libellé LIKE '%([^%]*)%'", sql).group(1).lower() in r["Libellé"].lower())]
        elif "FROM A_Acheté WHERE Référence IN" in sql:
            refs = re.findall(r"'(R-[^']*)'", sql)
            lignes = [[x[k] for k in ("Référence", "Code Produit", "Qte Livrée", "Prix Public", "Domaine", "Realisé_par", "IdentitéPrestataire")] for x in lignes_achat if x["Référence"] in refs]
        elif "FROM [Patient] WHERE [Numéro_Enreg] IN" in sql:          # lot 678 : nom lu dans le fichier Patient par ID Patient
            lignes = [["101", "Diallo", "Karfa Issa"]]
        elif "FROM PreneurC" in sql:
            lignes = [["CL2", "SONABEL"], ["CL1", "AIR BURKINA"]]
        elif "FROM ProduitClinique" in sql:
            lignes = [["P1", "CONSULTATION GENERALE (-)"], ["P2", "CONSULTATION NEUROLOGIE (-)"]]
        elif "FROM MédecinT WHERE IDMédecin = " in sql:
            code = re.search(r"IDMédecin = '([^']*)'", sql).group(1)
            lignes = [m for m in medecins if m[0] == code]
        elif "FROM MédecinT" in sql:
            lignes = medecins
        elif "FROM Prestations" in sql:
            lignes = [["NEURO", "Neurologie"], ["CONSULT", "Consultation"]]
        elif sql.startswith("SELECT Prestation FROM ComptaMédecinsRapprochementPrestations"):
            ref, cod = re.search(r"NumRecuPrestation = '([^']*)' AND CodeMédecin = '([^']*)'", sql).groups()
            lignes = [[x["Prestation"]] for x in b["rapprochement"] if x["Ref"] == ref and x["Code"] == cod]
        elif sql.startswith("UPDATE ComptaMédecinsRapprochementPrestations"):
            m = re.search(r"SET CodeMédecin = '([^']*)', NomPrénomsMédecin = '([^']*)' WHERE NumRecuPrestation = '([^']*)' AND CodeMédecin = '([^']*)' AND Prestation = '([^']*)'", sql)
            for x in b["rapprochement"]:
                if (x["Ref"], x["Code"], x["Prestation"]) == (m.group(3), m.group(4), m.group(5)):
                    x["Code"], x["Nom"] = m.group(1), m.group(2)
        elif sql.startswith("UPDATE A_Acheté"):
            b["ecritures"].append(sql)
            m = re.search(r"SET Realisé_par = '([^']*)', IdentitéPrestataire = '((?:[^']|'')*)'(?:, Dateheure_modification = '\d{17}')? WHERE Référence = '([^']*)' AND \[Code Produit\] = '([^']*)'", sql)
            for x in lignes_achat:
                if x["Référence"] == m.group(3) and x["Code Produit"] == m.group(4):
                    x["Realisé_par"], x["IdentitéPrestataire"] = m.group(1), m.group(2).replace("''", "'")
        elif sql.startswith("SELECT Realisé_par, IdentitéPrestataire FROM A_Acheté"):
            ref = re.search(r"Référence = '([^']*)'", sql).group(1)
            lignes = [[x["Realisé_par"], x["IdentitéPrestataire"]] for x in lignes_achat if x["Référence"] == ref]
        else:
            return await original(rid)
        return {"id": rid, "etat": "terminee", "ok": True, "lignes": lignes[:200], "colonnes": [], "message": "", "tronque": False}
    lsd.INTERNE["detail"] = detail
    b["etat"]["login"] = "supervisEU"
    r = se_connecter(c, b)
    assert r.status_code == 200 and r.json()["droits"]["registre"] is True
    return c, b, entetes(b, r.json()["session"]), lignes_achat


def test_lecture_par_page_filtres_et_referentiels():
    c, b, h, _ = _banc_registre()
    r = c.post("/api/android/registre/lire", json={"debut": "2026-10-03", "fin": "2026-10-03"}, headers=h).json()
    assert r["recus_lus"] == 2 and r["a_suite"] is False and r["suivant"] == 2 and [l["reference"] for l in r["lignes"]] == ["R-202683991", "R-202684067"]
    assert r["lignes"][0]["produit"] == "CONSULTATION GENERALE (-)" and r["lignes"][1]["prestataire"] == "BARRAALI (DR)" and r["lignes"][0]["patient"] == "DIALLO KARFA ISSA"
    assert r["lignes"][1]["patient"] == "BARRAALI X (non vérifié)"      # pas d'ID Patient sur la vente
    assert [m["code"] for m in r["medecins"]] == ["M7", "M9"] and r["medecins"][1]["identite"] == "TRAORE Ali (DR)" and {d["code"] for d in r["domaines"]} == {"NEURO", "CONSULT"}
    sans = c.post("/api/android/registre/lire", json={"debut": "2026-10-03", "fin": "2026-10-03", "medecin": al.SANS_PRESTATAIRE}, headers=h).json()
    assert [l["reference"] for l in sans["lignes"]] == ["R-202683991"] and "medecins" in sans
    suite = c.post("/api/android/registre/lire", json={"debut": "2026-10-03", "fin": "2026-10-03", "decalage": 200}, headers=h).json()
    assert [x["code"] for x in r["souscripteurs"]] == ["CL1", "CL2"] and r["lignes"][0]["code_client"] == "CL1"      # liste du filtre « souscripteur », triée par libellé
    par_client = c.post("/api/android/registre/lire", json={"debut": "2026-10-03", "fin": "2026-10-03", "client": "CL2"}, headers=h).json()
    assert [l["reference"] for l in par_client["lignes"]] == ["R-202684067"]                              # filtre fait par HFSQL sur [Code Client]
    listes = c.post("/api/android/registre/lire", json={"debut": "2026-10-03", "fin": "2026-10-03", "listes": True}, headers=h).json()
    assert listes["lignes"] if False else "lignes" not in listes and [x["code"] for x in listes["souscripteurs"]] == ["CL1", "CL2"] and [m["code"] for m in listes["medecins"]] == ["M7", "M9"]   # listes SEULES, avant toute recherche
    assert "medecins" not in suite                                                  # listes de filtre : première page seulement
    assert [l["reference"] for l in c.post("/api/android/registre/lire", json={"debut": "2026-10-03", "fin": "2026-10-03", "patient": "diallo"}, headers=h).json()["lignes"]] == ["R-202683991"]
    assert c.post("/api/android/registre/lire", json={"debut": "2026-10-01", "fin": "2026-12-31"}, headers=h).status_code == 422          # plus de 31 jours
    assert c.post("/api/android/registre/lire", json={"debut": "2026-10-05", "fin": "2026-10-03"}, headers=h).status_code == 422
    b["etat"]["login"] = "tassembh"
    s2 = se_connecter(c, b).json()["session"]
    assert c.post("/api/android/registre/lire", json={"debut": "2026-10-03", "fin": "2026-10-03"}, headers=entetes(b, s2)).status_code == 403


def test_correction_ecrit_code_et_identite_calculee_par_le_serveur_et_releue():
    c, b, h, achat = _banc_registre()
    corps = {"code_medecin": "M9", "lignes": [{"reference": "R-202684067", "code_produit": "P2", "code_prestataire": "M7", "identite_prestataire": "BARRAALI (DR)"}]}
    r = c.post("/api/android/registre/corriger", json=corps, headers=h).json()
    assert r["corrigees"] == 1 and r["identite_prestataire"] == "TRAORE Ali (DR)" and r["resultats"][0]["ok"] is True
    assert (achat[1]["Realisé_par"], achat[1]["IdentitéPrestataire"]) == ("M9", "TRAORE Ali (DR)")
    assert re.search(r"Dateheure_modification = '\d{17}' WHERE", b["ecritures"][0])                                                      # date/heure de la correction écrite sur la ligne
    assert r["resultats"][0]["rapprochement"] == "mis_a_jour" and (b["rapprochement"][0]["Code"], b["rapprochement"][0]["Nom"]) == ("M9", "TRAORE Ali")      # répercuté dans le rapprochement
    assert "WHERE Référence = 'R-202684067'" in b["ecritures"][0] and "Realisé_par = 'M7'" in b["ecritures"][0]       # l'ancien prestataire sert à retrouver la ligne
    vide = c.post("/api/android/registre/corriger", json={"code_medecin": "", "lignes": [{"reference": "R-202684067", "code_produit": "P2", "code_prestataire": "M9", "identite_prestataire": "TRAORE Ali (DR)"}]}, headers=h).json()
    assert vide["corrigees"] == 1 and (achat[1]["Realisé_par"], achat[1]["IdentitéPrestataire"]) == ("", "")                # « aucun prestataire »
    assert c.post("/api/android/registre/corriger", json={**corps, "code_medecin": "ZZ"}, headers=h).status_code == 404                           # médecin inconnu de MédecinT
    assert c.post("/api/android/registre/corriger", json={**corps, "code_medecin": "M9'; DROP"}, headers=h).status_code == 422
    mauvaise = c.post("/api/android/registre/corriger", json={"code_medecin": "M9", "lignes": [{"reference": "pas-un-recu", "code_produit": "P2"}]}, headers=h).json()
    assert mauvaise["corrigees"] == 0 and mauvaise["resultats"][0]["ok"] is False
    b["etat"]["login"] = "tassembh"
    s2 = se_connecter(c, b).json()["session"]
    assert c.post("/api/android/registre/corriger", json=corps, headers=entetes(b, s2)).status_code == 403


def test_journal_sql_reserve_au_super_administrateur():
    from tests.test_android_loois_lot475 import run, aa
    c, b, h, _ = _banc_registre()
    assert c.post("/api/android/sql/journal", json={}, headers=h).status_code == 403            # superviseur ordinaire : refusé
    run(aa.modifier(b["db"], b["fiche"]["id"], {"profil": "super_admin"}))
    run(b["db"].loois_reglages.update_one({"id": "sql_distant"}, {"$set": {"requetes": [
        {"id": "a", "client": b["fiche"]["client_code"], "sql": "SELECT 1", "etat": "terminee", "ok": True, "machine": "SRV", "cree_par": "Android x", "cree_le": "2026-12-05T10:00:00+00:00", "message": ""},
        {"id": "l", "client": b["fiche"]["client_code"], "sql": "SELECT x FROM T WHERE a IN (" + ",".join(["'R-1'"] * 200) + ") ORDER BY x LIMIT 200", "etat": "terminee", "ok": True, "cree_le": "2026-12-05T10:00:30+00:00"},
        {"id": "b", "client": "AUTRE", "sql": "SELECT 2", "etat": "terminee", "ok": True, "cree_le": "2026-12-05T10:01:00+00:00"},
        {"id": "c", "client": b["fiche"]["client_code"], "sql": "UPDATE T SET x = 1 WHERE y = 2", "etat": "echec", "ok": False, "cree_le": "2026-12-05T10:02:00+00:00", "message": "refusé"}]}}, upsert=True))
    cx = se_connecter(c, b).json()
    assert cx["droits"]["journal_sql"] is True
    r = c.post("/api/android/sql/journal", json={}, headers=entetes(b, cx["session"])).json()
    sqls = [x["sql"] for x in r["requetes"]]
    assert "SELECT 2" not in sqls and sqls.index("UPDATE T SET x = 1 WHERE y = 2") < sqls.index("SELECT 1")          # seulement ce client, la plus récente d'abord
    un = next(x for x in r["requetes"] if x["sql"] == "SELECT 1")
    assert un["quand"].startswith("2026-12-05T10:00") and un["machine"] == "SRV" and un["par"] == "Android x"
    assert not any("mot de passe" in x["sql"].lower() and "secret" in x["sql"].lower() for x in r["requetes"])
    long = next(x for x in r["requetes"] if x["sql"].startswith("SELECT x FROM T"))
    assert long["sql"].endswith("ORDER BY x LIMIT 200") and len(long["sql"]) > 1000              # texte COMPLet : WHERE, ORDER BY et LIMIT visibles


def test_choix_de_la_ligne_du_rapprochement():
    assert al.choisir_rapprochement(["CONSULTATION NEUROLOGIE"], "") == "CONSULTATION NEUROLOGIE"                       # une seule ligne pour ce médecin sur ce reçu
    assert al.choisir_rapprochement(["ECHO", "RX FEMUR"], "Rx fémur") == "RX FEMUR"                                     # plusieurs : l'intitulé du produit tranche
    assert al.choisir_rapprochement(["ECHO", "RX FEMUR"], "AUTRE") is None and al.choisir_rapprochement([], "X") is None  # ambigu ou absent : on ne touche à rien
    assert al.horodatage_hfsql(datetime(2026, 12, 5, 10, 30, 45, 123000)) == "20261205103045123"
    assert "Rapproché" not in al.sql_rapprochement_maj("R-1", "M7", "ECHO", "M9", "TRAORE Ali")                          # Rapproché et sa date ne sont jamais écrits
