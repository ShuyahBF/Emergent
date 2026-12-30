# Lot 678 — Loois Mobile : le nom montré est celui du fichier Patient pour l'ID Patient (Matricule) de la pièce.
import android_loois as al


def test_le_nom_vient_du_fichier_patient_sinon_il_est_marque():
    noms = al.lire_noms_patients([["42", "Ouédraogo", "Awa"], ["x", "Ignoré", ""]])
    pieces = [{"matricule": "00042", "patient": "AUTRE NOM"}, {"matricule": "42", "patient": ""},
              {"matricule": "7", "patient": "KABORE"}, {"matricule": "", "patient": "SANOU"}, {"matricule": "7", "patient": ""}]
    assert [p["patient"] for p in al.avec_noms_patients(pieces, noms)] == [
        "OUÉDRAOGO AWA", "OUÉDRAOGO AWA", "KABORE (non vérifié)", "SANOU (non vérifié)", ""]
    # appliqué deux fois : la mention n'est pas répétée
    assert al.avec_noms_patients(pieces, noms)[2]["patient"] == "KABORE (non vérifié)"


def test_requetes_par_paquets_d_id_distincts():
    assert al.sql_noms_patients(["", None, "abc"]) == []
    requetes = al.sql_noms_patients([str(i) for i in range(1, 152)] + ["1", "1'; DROP"])
    assert len(requetes) == 2 and requetes[1].endswith("IN (151)") and "DROP" not in "".join(requetes)
