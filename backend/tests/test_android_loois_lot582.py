"""Lot 582 — Loois mobile : documents de caisse sur une période (reçus + factures d'hospitalisation) et jours sans facture.

Lancer : cd backend && python -m pytest tests/test_android_loois_lot582.py -q
"""
import re
from datetime import date

import pytest

import android_loois as al
from tests.test_android_loois_lot475 import construire_banc, entetes, se_connecter, session_superviseur, RECUS, FACTURES


@pytest.fixture()
def banc():
    return construire_banc()


def _brancher(b, reponses_extra):
    """Ajoute des réponses pour les requêtes du lot 582 devant la file simulée du lot 475."""
    import routes.loois_sql_distant as lsd
    detail_origine = lsd.INTERNE["detail"]
    envoyees = b["envoyees"]

    async def detail(rid):
        sql = envoyees[int(rid[1:])][0]
        for motif, fabrique in reponses_extra:
            if motif(sql):
                return {"id": rid, "etat": "terminee", "ok": True, "lignes": fabrique(sql), "colonnes": [], "message": ""}
        return await detail_origine(rid)
    lsd.INTERNE["detail"] = detail


# ------------------------------------------------------------------------------------------------------------------ logique pure
def test_requetes_de_pieces_par_nature_sans_pieces_supprimees():
    j = date(2026, 3, 18)
    tous = al.sql_pieces_du_jour(j, None, "tous")
    assert "LIKE 'R-%'" in tous and "LIKE '%/%'" in tous and "(Mag <> 'SUP' OR Mag IS NULL)" in tous and "TOP 201" in tous
    assert "'20260318'" in tous and "'20260319'" in tous
    assert "LIKE '%/%'" not in al.sql_pieces_du_jour(j, None, "recus")
    f = al.sql_pieces_du_jour(j, "tassembh", "factures")
    assert "LIKE 'R-%'" not in f and "Machine = 'TASSEMBH'" in f
    assert al.sql_nombre_pieces_du_jour(j).startswith("SELECT COUNT(*) FROM VenteClinique")


def test_lecture_des_pieces_nature_et_reglement():
    ligne = ["0461/2026", "20261126110000000", "Paul KABORE", "D-12", "1", "40 000", "C9", "ASI2020", "8000", "32000", "80"]
    p = al.lire_pieces([ligne])[0]
    assert p["nature"] == "facture" and p["regle"] is True and p["montant"] == 40000 and p["dossier"] == "D-12" and p["date_heure"] == "2026-11-26 11:00:00"
    assert al.lire_pieces([["R-1", "20261126", "A", "", "0", "10", "", "", "", "", ""]])[0]["nature"] == "recu"
    # lot 667 : le matricule (n° du patient) est la 12e cellule ; une ligne de 11 cellules (ancienne lecture) donne un matricule vide, jamais une erreur
    assert p["matricule"] == "" and al.lire_pieces([ligne + [" 00012345 "]])[0]["matricule"] == "00012345"
    assert al.COLONNES_PIECE.endswith(", [Matricule], [HAppel]") and al.COLONNES_PIECE in al.sql_pieces_du_jour(date(2026, 11, 26), None, "tous")


def test_periode_valide_refuse_les_periodes_fausses_ou_trop_longues():
    assert al.periode_valide("2026-03-01", "2026-03-07", 7)[1] == date(2026, 3, 7)
    for debut, fin in [("2026-03-08", "2026-03-01"), ("2026-03-01", "2026-03-09"), ("pas", "une date")]:
        with pytest.raises(ValueError):
            al.periode_valide(debut, fin, 7)


# ------------------------------------------------------------------------------------------------------------------ routes
def test_pieces_de_la_periode_avec_noms_des_preneurs(banc):
    c, b = banc
    s = session_superviseur(c, b)

    def pieces(sql):
        jour = re.search(r"\[Date Vente\] >= '(\d{8})'", sql).group(1)
        if jour != "20261126":
            return []
        return [["R-0003", "20261126101500000", "Awa BADINI", "D1", "1", "15 000", "C1", "TASSEMBH", "15000", "0", "0"],
                ["0461/2026", "20261126110000000", "Paul KABORE", "D2", "0", "40 000", "C9", "ASI2020", "8000", "32000", "80"]]

    _brancher(b, [(lambda q: q.startswith("SELECT TOP 201 [Référence], [Date Vente], [Libellé], [Dossier]"), pieces),
                  (lambda q: "FROM PreneurC" in q, lambda q: [["C9", "ASSURANCE SOLIDARITÉ", "", "", "", "0", "", "", "", "", "", "", "", "", "", "", "", "", "", ""]])])
    r = c.post("/api/android/caisse/pieces", json={"debut": "2026-11-25", "fin": "2026-11-27", "nature": "tous"}, headers=entetes(b, s))
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["nombre"] == 2 and d["jours_coupes"] == [] and d["portee"] == "tous les caissiers"
    assert {p["nature"] for p in d["pieces"]} == {"recu", "facture"}
    # période trop longue / nature inconnue : refus clair
    assert c.post("/api/android/caisse/pieces", json={"debut": "2026-11-01", "fin": "2026-11-30"}, headers=entetes(b, s)).status_code == 422
    assert c.post("/api/android/caisse/pieces", json={"debut": "2026-11-25", "fin": "2026-11-26", "nature": "x"}, headers=entetes(b, s)).status_code == 422


def test_un_caissier_ne_recoit_que_ses_pieces(banc):
    c, b = banc
    s = se_connecter(c, b).json()["session"]            # caissier TASSEMBH
    _brancher(b, [(lambda q: q.startswith("SELECT TOP 201 [Référence]"), lambda q: [["R-1", "20261126101500000", "A", "", "1", "10", "", "TASSEMBH", "10", "0", "0"]] if "Machine = 'TASSEMBH'" in q else [["x"]])])
    r = c.post("/api/android/caisse/pieces", json={"debut": "2026-11-26", "fin": "2026-11-26", "caissier": "AUTRE"}, headers=entetes(b, s))
    assert r.status_code == 200 and r.json()["nombre"] == 1 and r.json()["portee"] == "TASSEMBH"


def test_comptes_par_jour_reserves_a_l_administrateur(banc):
    c, b = banc
    _brancher(b, [(lambda q: q.startswith("SELECT COUNT(*) FROM VenteClinique"), lambda q: [["0"]] if ">= '20261127'" in q else [["12"]])])
    caissier = se_connecter(c, b).json()["session"]
    assert c.post("/api/android/caisse/comptes-jours", json={"debut": "2026-11-26", "fin": "2026-11-28"}, headers=entetes(b, caissier)).status_code == 403
    s = session_superviseur(c, b)
    r = c.post("/api/android/caisse/comptes-jours", json={"debut": "2026-11-26", "fin": "2026-11-28"}, headers=entetes(b, s))
    assert r.status_code == 200
    assert [(j["date"], j["nombre"]) for j in r.json()["jours"]] == [("2026-11-26", 12), ("2026-11-27", 0), ("2026-11-28", 12)]
    assert c.post("/api/android/caisse/comptes-jours", json={"debut": "2026-11-01", "fin": "2026-12-31"}, headers=entetes(b, s)).status_code == 422


# ------------------------------------------------------------------------------------------------------------------ lot 583 : documents préparés en arrière-plan
def test_plages_horaires_et_moitie():
    from datetime import datetime
    d = datetime(2026, 2, 5)
    sql = al.sql_pieces_plage(d, datetime(2026, 2, 6), None, "tous")
    assert "'20260205000000000'" in sql and "'20260206000000000'" in sql and "TOP 201" in sql
    assert al.moitie_de_plage(d, datetime(2026, 2, 6)) == datetime(2026, 2, 5, 12)
    assert al.moitie_de_plage(d, datetime(2026, 2, 5, 1)) is None


def _attendre_fin(c, b, s, tid, essais=80):
    import time
    for _ in range(essais):
        e = c.post("/api/android/caisse/document/etat", json={"travail": tid}, headers=entetes(b, s)).json()
        if e["etat"] != "en_cours":
            return e
        time.sleep(0.1)
    raise AssertionError("préparation jamais terminée")


def test_document_historique_coupe_un_jour_de_plus_de_200_pieces(banc):
    c, b = banc
    s = session_superviseur(c, b)

    def pieces(sql):
        d = re.search(r"\[Date Vente\] >= '(\d{8})(\d{2})", sql)
        f = re.search(r"\[Date Vente\] < '(\d{8})(\d{2})", sql)
        if d.group(1) != "20261126":
            return []
        h0 = int(d.group(2)); h1 = 24 if f.group(1) != "20261126" else int(f.group(2))
        # 3 pièces par heure de 0 h à 24 h : 72 pièces au total, mais 201 lignes renvoyées dès que la plage dépasse 12 h pour forcer la coupe
        lignes = [[f"R-{h:02d}-{k}", f"20261126{h:02d}1500000", "A", "", "1", "10", "C1", "TASSEMBH", "10", "0", "0"] for h in range(h0, h1) for k in range(3)]
        return ([lignes[0]] * 201) if (h1 - h0) > 12 else lignes

    _brancher(b, [(lambda q: q.startswith("SELECT TOP 201 [Référence]"), pieces), (lambda q: "FROM PreneurC" in q, lambda q: [])])
    r = c.post("/api/android/caisse/document/demarrer", json={"type": "historique", "debut": "2026-11-26", "fin": "2026-11-27"}, headers=entetes(b, s))
    assert r.status_code == 200, r.text
    e = _attendre_fin(c, b, s, r.json()["travail"])
    assert e["etat"] == "termine", e
    assert e["nombre"] == 72 and e["pages"] == 1 and e["jours_non_lus"] == []
    page = c.post("/api/android/caisse/document/page", json={"travail": r.json()["travail"], "page": 0}, headers=entetes(b, s)).json()
    assert len(page["pieces"]) == 72
    # un autre utilisateur ne retrouve pas cette préparation
    assert c.post("/api/android/caisse/document/etat", json={"travail": "inconnu12345"}, headers=entetes(b, s)).status_code == 404


def test_document_sans_facture_reserve_a_l_administrateur_et_echoue_si_un_jour_manque(banc):
    c, b = banc
    caissier = se_connecter(c, b).json()["session"]
    assert c.post("/api/android/caisse/document/demarrer", json={"type": "sans_facture", "debut": "2026-11-26", "fin": "2026-11-27"}, headers=entetes(b, caissier)).status_code == 403
    s = session_superviseur(c, b)
    _brancher(b, [(lambda q: q.startswith("SELECT COUNT(*) FROM VenteClinique"), lambda q: [["0"]] if ">= '20261127'" in q else [["12"]])])
    r = c.post("/api/android/caisse/document/demarrer", json={"type": "sans_facture", "debut": "2026-11-26", "fin": "2026-11-28"}, headers=entetes(b, s))
    e = _attendre_fin(c, b, s, r.json()["travail"])
    assert e["etat"] == "termine" and [(j["date"], j["nombre"]) for j in e["comptes"]] == [("2026-11-26", 12), ("2026-11-27", 0), ("2026-11-28", 12)]


# ------------------------------------------------------------------------------------------------------------------ lot 584 : recherche ciblée par critère (patient, n° de pièce, dossier)
def test_filtre_critere_dans_la_requete():
    from datetime import datetime
    sql = al.sql_pieces_plage(datetime(2026, 12, 1), datetime(2026, 12, 19), None, "tous", "kafando w'; DROP")
    assert "[Libellé] LIKE '%kafando%'" in sql and "[Libellé] LIKE '%w%'" in sql
    assert ";" not in sql and "--" not in sql
    assert "[Libellé] LIKE" not in al.sql_pieces_plage(datetime(2026, 12, 1), datetime(2026, 12, 2), None, "tous")


def test_document_avec_critere_lit_toute_la_periode_en_une_requete(banc):
    c, b = banc
    s = session_superviseur(c, b)
    vues = []

    def pieces(sql):
        vues.append(sql)
        return [["R-202605679", "20261207101500000", "KAFANDO W MATHIS", "372324", "1", "28500", "C1", "TASSEMBH", "28500", "0", "0"],
                ["0618/2026", "20261210110000000", "KAFANDO W MATHIS", "372324", "0", "150000", "C9", "ASI2020", "30000", "120000", "80"]] if "'%kafando%'" in sql else []

    _brancher(b, [(lambda q: q.startswith("SELECT TOP 201 [Référence]"), pieces), (lambda q: "FROM PreneurC" in q, lambda q: [])])
    r = c.post("/api/android/caisse/document/demarrer", json={"type": "historique", "debut": "2026-12-01", "fin": "2026-12-18", "critere": "kafando w"}, headers=entetes(b, s))
    assert r.status_code == 200, r.text
    e = _attendre_fin(c, b, s, r.json()["travail"])
    assert e["etat"] == "termine" and e["nombre"] == 2, e
    assert len(vues) == 1                                   # UNE requête pour 18 jours
    page = c.post("/api/android/caisse/document/page", json={"travail": r.json()["travail"], "page": 0}, headers=entetes(b, s)).json()
    assert {p["reference"] for p in page["pieces"]} == {"R-202605679", "0618/2026"} and {p["nature"] for p in page["pieces"]} == {"recu", "facture"}


# ------------------------------------------------------------------------------------------------------------------ lot 585 : données du reçu au format Biolog
def test_donnees_biolog_assemblees_et_tolerantes():
    d = al.lire_donnees_biolog([["Clinique PHILADELPHIE", "09 BP 863 Ouagadougou 09", "25.33.28.71", "c@gmail.com", "Burkina Faso (+226)"]], [["132413", "1"]], [["77"]],
                               [["77", "KAFANDO", "W Mathis"]], [["ESP"]], [["15"]])
    assert d["entete"]["nom"] == "Clinique PHILADELPHIE" and d["dossier"] == "132413" and d["regle"] is True and d["code_patient"] == "77"
    assert d["nom_patient"] == "KAFANDO W Mathis" and d["type_paiement"] == "ESP" and d["validite_jours"] == 15
    vide = al.lire_donnees_biolog([], [], [], [], [], [])
    assert vide["entete"]["nom"] == "" and vide["regle"] is None and vide["validite_jours"] == 0
    assert al.sql_patient_du_dossier("12; DROP") is None and "Dos_num] = 12" in al.sql_patient_du_dossier("12")


def test_recu_biolog_reserve_a_l_administrateur(banc):
    c, b = banc
    caissier = se_connecter(c, b).json()["session"]
    assert c.post("/api/android/caisse/recu/biolog", json={"reference": "R-0003"}, headers=entetes(b, caissier)).status_code == 403
    s = session_superviseur(c, b)
    _brancher(b, [(lambda q: "FROM [Clinique]" in q, lambda q: [["Clinique PHILADELPHIE", "09 BP 863", "25.33", "c@gmail.com", "Burkina Faso"]]),
                  (lambda q: q.startswith("SELECT [Dossier], [Réglé]"), lambda q: [["132413", "1"]]),
                  (lambda q: "FROM [DOSSIER EXAMEN]" in q, lambda q: [["77"]]), (lambda q: "FROM [Patient]" in q, lambda q: [["77", "KAFANDO", "W Mathis"]]),
                  (lambda q: "FROM [Règlements]" in q, lambda q: [["ESP"]]), (lambda q: q.startswith("SELECT MAX([JoursValidité])"), lambda q: [["15"]])])
    r = c.post("/api/android/caisse/recu/biolog", json={"reference": "R-0003"}, headers=entetes(b, s))
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["entete"]["nom"] == "Clinique PHILADELPHIE" and d["dossier"] == "132413" and d["code_patient"] == "77" and d["validite_jours"] == 15


def test_lot586_autres_parametres_doc_lus_par_nom_de_colonne():
    """Lot 586 : Ligne1, Ligne2, SignLABO et SignDG sont retrouvés PAR LEUR NOM (espaces, casse et accents ignorés) ; le logo mémo n'est jamais lu."""
    assert "AutresParamètresDOC" in al.sql_autres_parametres_doc()
    d = al.lire_autres_parametres_doc(["IdParam", "Logo", "Ligne1", "Ligne 2", "SignLABO", "SignDG"], [["1", "▤ mémo (non transmis)", "CLINIQUE PHILADELPHIE", "Hôpital de jour", "Dr X", "Dr DG"]])
    assert d == {"ligne1": "CLINIQUE PHILADELPHIE", "ligne2": "Hôpital de jour", "sign_labo": "Dr X", "sign_dg": "Dr DG"}
    assert al.lire_autres_parametres_doc([], []) == {"ligne1": "", "ligne2": "", "sign_labo": "", "sign_dg": ""}
    assert al.lire_donnees_biolog([], [], [], [], [], [], d)["doc"]["sign_dg"] == "Dr DG"
    assert al.lire_donnees_biolog([], [], [], [], [], [])["doc"]["ligne1"] == ""


def test_lot587_logo_recolle_et_controle():
    """Lot 587 : les lignes de base64 sont recollées ; une image BMP/PNG/JPEG est acceptée, le reste (ou trop gros, ou base64 faux) est écarté."""
    import base64 as b
    bmp = b"BM" + bytes(range(256)) * 200                      # ~51 Ko
    texte = b.b64encode(bmp).decode()
    lignes = [[texte[i:i + 450]] for i in range(0, len(texte), 450)]
    assert al.assembler_logo(lignes) == bmp
    assert al.assembler_logo([]) is None and al.assembler_logo([[""]]) is None
    assert al.assembler_logo([["pas du base64 !!"]]) is None
    assert al.assembler_logo([[b.b64encode(b"%PDF-1.4 hello").decode()]]) is None            # pas une image
    assert al.assembler_logo([[b.b64encode(b"BM" + b"x" * (al.LOGO_OCTETS_MAX + 1)).decode()]]) is None
    assert al.sql_logo() == "SELECT [Logo] FROM [AutresParamètresDOC]"


def test_lot668_le_matricule_du_patient_est_lu_avec_les_recus():
    """Même contrat que la passerelle locale de Loois : Matricule en FIN de liste, clé « matricule » ; une ligne de 9 cellules donne un matricule vide."""
    assert al.COLONNES_RECU.endswith("PArtAssureur, Matricule")
    ligne = ["R-202600001", "20261126093415000", "C9", "BADINI AWA", "5000", "ASI2020", "80", "1000", "4000"]
    assert al.lire_recus([ligne])[0]["matricule"] == ""
    recu = al.lire_recus([ligne + [" 00012345 "]])[0]
    assert recu["matricule"] == "00012345" and recu["part_assureur"] == 4000 and recu["caissier"] == "ASI2020"


def test_facture_total_des_deux_parts_et_heure_lot682():
    """Lot 682 — facture 2697/2026 : 420 en base, total 126 675, heure lue dans HAppel ; un reçu n'est pas recalculé."""
    f = al.lire_pieces([["2697/2026", "20261230", "", "468043", "0", "420", "C1", "", "420", "126255", "80", "262639", "101734"]])[0]
    assert (f["montant"], f["part_assure"], f["part_assureur"], f["date_heure"]) == (126675, 420, 126255, "2026-12-30 10:17:34")
    z = al.lire_pieces([["2694/2026", "20261229", "", "", "0", "839500", "", "", "0", "0", "0", "", ""]])[0]
    assert z["montant"] == 839500 and z["date_heure"].endswith("00:00:00")
    r = al.lire_pieces([["R-1", "20261126", "", "", "1", "1000", "", "", "600", "0", "0", "", "101734"]])[0]
    assert r["montant"] == 1000 and r["date_heure"].endswith("00:00:00")
