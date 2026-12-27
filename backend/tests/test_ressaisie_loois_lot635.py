"""Lot 635 — Loois envoie les jours sans facture et relit les pièces ressaisies (clé « SQL à distance »)."""
from tests.test_ressaisie_recus_lot580 import banc  # noqa: F401

CLE = "cle-de-test-0123456789"


def test_loois_envoie_les_jours_et_relit_les_pieces(banc, monkeypatch):
    c = banc["client"]
    corps = {"client": "Clinique Test", "base": "myAurora-CMC", "jours": ["2026-03-19", "2026-03-18"]}
    assert c.post("/api/loois-ressaisie/jours", json=corps).status_code == 503                # clé pas encore saisie dans Render
    monkeypatch.setenv("LOOIS_SQL_DISTANT_CLE", CLE)
    assert c.post("/api/loois-ressaisie/jours", json=corps, headers={"X-Loois-Sql-Cle": "fausse"}).status_code == 401
    h = {"X-Loois-Sql-Cle": CLE}
    r = c.post("/api/loois-ressaisie/jours", json=corps, headers=h)
    assert r.status_code == 200 and r.json()["nb_jours"] == 2 and r.json()["nb_numeros"] == 0, r.text
    cid = r.json()["id"]
    r2 = c.post("/api/loois-ressaisie/jours", json={**corps, "campagne_id": cid, "jours": ["2026-03-20", "2026-03-18"]}, headers=h)
    assert r2.json()["nb_jours"] == 3 and r2.json()["ajoutes"] == 1
    assert c.post("/api/loois-ressaisie/jours", json={**corps, "jours": ["18/03"]}, headers=h).status_code == 422
    liste = c.get("/api/loois-ressaisie/campagnes", headers=h).json()["campagnes"]
    assert [x["id"] for x in liste] == [cid] and liste[0]["base"] == "myAurora-CMC"
    c.portal.call(banc["db"]["ressaisie_pieces"].insert_one,
                  {"id": "p1", "campagne": cid, "jour": "2026-03-18", "reference": "R-202600001", "patient": "BADINI AWA", "montant": 5000.0, "saisi_tel": "x"})
    p = c.get("/api/loois-ressaisie/pieces", params={"base": "MYAURORA-cmc", "du": "2026-03-01", "au": "2026-03-31"}, headers=h).json()["pieces"]
    assert [x["reference"] for x in p] == ["R-202600001"] and "saisi_tel" not in p[0]
    assert c.get("/api/loois-ressaisie/pieces", params={"base": "autre", "du": "2026-03-01", "au": "2026-03-31"}, headers=h).json()["pieces"] == []
