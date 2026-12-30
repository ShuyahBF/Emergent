"""Lot 671 — Un même client a une clinique (Biolog) et une pharmacie (Aizenta) : chaque demande « SQL à distance » vise l'une des deux,
la réponse d'une autre base est refusée, et un service pas encore à jour ne reçoit jamais une écriture destinée à l'autre base.
Lancer : cd backend && python -m pytest tests/test_lot671_bases_clinique_pharmacie.py -q
"""
from __future__ import annotations

import android_loois as al
import routes.loois_sql_distant as sd
from test_lot439_loois_sql_distant import OWNER, env, poste  # noqa: F401  (même harnais, MongoDB simulé)

LECTURE = "SELECT Référence FROM VenteClinique WHERE Caisse = 'NTC'"
ECRITURE = "UPDATE VenteClinique SET Mag = 'CAI' WHERE Référence = 'R-1'"


def _deposer(client, application, sql=LECTURE):
    return client.post("/api/loois-sql/requetes", headers=OWNER, json={"client": "IPM", "sql": sql, "application": application}).json()["id"]


def _prendre(client, machine="XERVEUR", multi=True):
    en_tetes = {**poste("LK-ipm-1", machine, "IPM"), **({"X-Loois-Multi": "1"} if multi else {})}
    return client.get("/api/loois-sql/poste/prochaine", headers=en_tetes)


def _repondre(client, rid, base, machine="XERVEUR"):
    return client.post("/api/loois-sql/poste/resultat", headers=poste("LK-ipm-1", machine, "IPM"),
                       json={"id": rid, "ok": True, "base": base, "colonnes": ["Référence"], "lignes": [["R-1"]]})


def _vue(client, rid):
    return client.get(f"/api/loois-sql/requetes/{rid}", headers=OWNER).json()


def test_base_attendue_et_zones():
    assert sd.base_attendue("biolog", "phl") == "myAurora"            # exception : la clinique PHL n'a pas de suffixe
    assert sd.base_attendue("biolog", "CMC") == "myAurora-CMC" and sd.base_attendue("aizenta", "PHL") == "myAizenta-PHL"
    assert sd.base_attendue("", "PHL") == "" and sd.application_demandee("autre") == ""
    assert al.application_de_la_zone("docx=PHL") == "biolog" and al.application_de_la_zone("doc=PHL") == "aizenta"


def test_la_demande_porte_l_application_et_la_bonne_base_est_rendue(env):  # noqa: F811
    client, _ = env
    rid = _deposer(client, "biolog")
    assert _prendre(client).json()["application"] == "biolog"
    assert _repondre(client, rid, "myAurora-IPM").status_code == 200
    vue = _vue(client, rid)
    assert vue["etat"] == "terminee" and vue["lignes"] == [["R-1"]]


def test_la_reponse_d_une_autre_base_est_refusee(env):  # noqa: F811
    client, _ = env
    rid = _deposer(client, "biolog")
    _prendre(client, multi=False)                                      # service pas encore à jour : il lit sa propre base
    _repondre(client, rid, "myAizenta-IPM")
    vue = _vue(client, rid)
    assert vue["etat"] == "echec" and not vue["ok"] and vue["lignes"] == []
    assert "myAurora-IPM" in vue["message"] and "myAizenta-IPM" in vue["message"]


def test_un_ancien_service_n_ecrit_jamais_dans_une_autre_base(env):  # noqa: F811
    client, _ = env
    premiere = _deposer(client, "")                                    # une lecture ordinaire : la machine répond depuis la pharmacie
    _prendre(client, multi=False)
    _repondre(client, premiere, "myAizenta-IPM")
    ecriture = _deposer(client, "biolog", ECRITURE)
    assert _prendre(client, multi=False).status_code == 204            # jamais remise : elle s'écrirait dans la pharmacie
    vue = _vue(client, ecriture)
    assert vue["etat"] == "refusee" and "NON exécutée" in vue["message"]
    # La même modification destinée à la pharmacie, elle, est remise ; et un service à jour reçoit celle de la clinique
    pharmacie = _deposer(client, "aizenta", ECRITURE)
    assert _prendre(client, multi=False).json()["id"] == pharmacie
    clinique = _deposer(client, "biolog", ECRITURE)
    assert _prendre(client, multi=True).json()["id"] == clinique
