# Lot 685 — « % PEC = 0 » : client comptant, on reporte la colonne « Montant » et les parts enregistrées sont ignorées.
import android_loois as al
import pointage_consultations as P


def _piece(ref, montant, assure, assureur, ppc):
    return al.lire_pieces([[ref, "20261230000000000", "PATIENT", "1", "0", montant, "C", "CAISSIER", assure, assureur, ppc, "7", "101734"]])[0]


def test_comptant_reporte_le_montant():
    p = _piece("2693/2026", "199100", "0", "0", "0")
    assert (p["montant"], p["part_assure"], p["part_assureur"]) == (199100, 199100, 0)
    assert _piece("R-202600001", "5000", "1", "2", "0")["montant"] == 5000


def test_assure_inchange_et_ppc_non_lu_ne_decide_rien():
    p = _piece("2697/2026", "420", "420", "126255", "80")
    assert (p["montant"], p["part_assure"], p["part_assureur"]) == (126675, 420, 126255)
    assert _piece("2697/2026", "420", "420", "126255", "")["montant"] == 126675


def test_pointage_des_consultations():
    r = P.recu_de(["2693/2026", "20261230000000000", "1", "199100", "0", "0", "7", "NTC", "0"])
    assert (r["montant"], r["part_assure"], r["part_assureur"]) == (199100, 199100, 0)
