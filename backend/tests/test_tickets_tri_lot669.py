"""Lot 669 — la liste des tickets d'intervention est triée par date d'ouverture décroissante, quelles que soient les formes d'écriture de la date."""
from datetime import datetime, timezone

import tickets_tri as tt


def test_les_formes_de_date_sont_ramenees_au_meme_instant():
    attendu = datetime(2026, 12, 25, 2, 3, tzinfo=timezone.utc).timestamp()
    for forme in ("2026-12-25T02:03:00Z", "2026-12-25T02:03:00+00:00", "2026-12-25T02:03:00", datetime(2026, 12, 25, 2, 3), datetime(2026, 12, 25, 2, 3, tzinfo=timezone.utc)):
        assert tt.instant(forme) == attendu
    assert tt.instant("") is None and tt.instant(None) is None and tt.instant("hier") is None


def test_du_plus_recent_au_plus_ancien_sans_date_en_dernier():
    tickets = [
        {"number": "A", "opened_at": "2026-11-24T10:21:00+00:00"},
        {"number": "B", "opened_at": ""},
        {"number": "C", "opened_at": "2026-12-25T02:03:00Z"},                 # forme « Z » : triée comme du texte, elle se mélangeait
        {"number": "D", "opened_at": datetime(2026, 12, 21, 13, 23)},          # vraie date, sans fuseau
        {"number": "E", "opened_at": "2026-12-21T08:48:00.123456+00:00"},
        {"number": "F"},
    ]
    assert [t["number"] for t in tt.plus_recents_d_abord(tickets)] == ["C", "D", "E", "A", "B", "F"]
    assert tt.plus_recents_d_abord([]) == []
