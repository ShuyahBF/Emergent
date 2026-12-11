"""Lot 532 — Bulles Meta de la barre latérale, « vu » Messenger, statut groupé des campagnes, liens Facebook."""
import os
from datetime import datetime, timezone

import meta_compteurs as mc
import routes.meta as meta

DOSSIER = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _lire(chemin):
    with open(os.path.join(DOSSIER, chemin), encoding="utf-8") as f:
        return f.read()


# ---------------------------------------------------------------- fonctions pures
def test_date_meta_sans_deux_points():
    d = mc._date_meta("2026-12-11T09:12:30+0000")
    assert d == datetime(2026, 12, 11, 9, 12, 30, tzinfo=timezone.utc)
    assert mc._date_meta("2026-12-11T09:12:30+00:00") == d
    assert mc._date_meta("") is None and mc._date_meta("n'importe quoi") is None


def test_nouveaux_commentaires_hors_page_et_apres_la_date():
    feed = {"data": [
        {"comments": {"data": [
            {"created_time": "2026-12-11T10:00:00+0000", "from": {"id": "VISITEUR"}},   # compte
            {"created_time": "2026-12-11T10:05:00+0000", "from": {"id": "P1"}},         # réponse de la Page
            {"created_time": "2026-12-10T08:00:00+0000", "from": {"id": "VISITEUR"}},   # trop ancien
        ]}},
        {"id": "post sans commentaire"},
    ]}
    depuis = datetime(2026, 12, 11, 0, 0, tzinfo=timezone.utc)
    assert mc.compter_nouveaux_commentaires(feed, "P1", depuis) == 1
    assert mc.compter_nouveaux_commentaires(feed, "P1", None) == 2          # jamais ouvert : tous ceux des visiteurs
    assert mc.compter_nouveaux_commentaires({}, "P1", depuis) == 0


def test_conversations_non_lues_et_incidents():
    assert mc.compter_conversations_non_lues({"data": [{"unread_count": 2}, {"unread_count": 0}, {}]}) == 1
    comptes = [{"account_status": 1}, {"account_status": 3}, {"account_status": 9}, {"account_status": 2}]
    assert mc.comptes_en_incident(comptes) == 2                               # 2 (désactivé) n'est pas un paiement
    assert mc.resume_compteurs(1, 2, 3) == {"pages": 1, "messenger": 2, "ads": 3, "total": 6}


def test_modeles_et_routes():
    assert meta.StatutGroupePayload(ids=["1", "2"], status="PAUSED").ids == ["1", "2"]
    assert meta.MetaVuPayload(module="pages").module == "pages"
    src = _lire("backend/routes/meta.py")
    for route in ('"/me/meta/compteurs"', '"/me/meta/compteurs/vu"', '"/me/meta/messenger/vu"',
                  '"/me/meta/ads/objets/statut-groupe"', '"sender_action": "mark_seen"'):
        assert route in src


# ---------------------------------------------------------------- interface
def test_interface_barre_et_page_meta():
    barre = _lire("frontend/src/components/PortalLayout.jsx")
    assert barre.count("metaBadges: true") == 2 and "/me/meta/compteurs" in barre and "sawali:meta-vu" in barre
    for cle in ("badge-meta-${cle}", '"pages", "bg-blue-500"', '"messenger", "bg-violet-500"', '"ads", "bg-rose-600"'):
        assert cle in barre
    page = _lire("frontend/src/pages/portal/MetaIntegration.jsx")
    assert "non lu(s)" not in page and "à lire" in page and "/me/meta/messenger/vu" in page
    assert "meta-ads-tout-cocher" in page and "/me/meta/ads/objets/statut-groupe" in page
    assert "adsmanager.facebook.com/adsmanager/manage/" in page and "selected_campaign_ids" in page
    assert "meta-erreur-statut" in page and "Rôles et accès du compte publicitaire" in page
