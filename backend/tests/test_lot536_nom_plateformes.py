"""Lot 536 — « Paiement Mobile » renommé auRor dans les alertes ; nom des plateformes modifiable."""
import asyncio
import os
import re

import routes.alertes_connexions as ac
import routes.liluvine_emetteurs as le

DOSSIER = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class Resultat:
    def __init__(self, n):
        self.modified_count = n


class Col:
    """Collection en mémoire : update_many avec $regex insensible à la casse sur « nom »."""
    def __init__(self, docs):
        self.docs = docs

    async def update_many(self, filtre, maj):
        motif = re.compile(filtre["nom"]["$regex"], re.I)
        n = 0
        for d in self.docs:
            if motif.search(d.get("nom") or "") and d["nom"] != maj["$set"]["nom"]:
                d.update(maj["$set"])
                n += 1
        return Resultat(n)


class Db:
    def __init__(self, docs):
        self.liluvine_emetteurs = Col(docs)


def test_renommage_idempotent():
    docs = [{"code": "paiement-mobile", "nom": "Paiement Mobile"}, {"code": "zandgo", "nom": "ZandGo"},
            {"code": "pm2", "nom": " paiement mobile "}]
    db = Db(docs)
    assert asyncio.run(le.renommer_anciens_noms(db)) == 2
    assert [d["nom"] for d in docs] == ["auRor", "ZandGo", "auRor"]
    assert asyncio.run(le.renommer_anciens_noms(db)) == 0               # déjà fait : rien ne change


def test_alerte_porte_le_nom_de_la_fiche():
    from datetime import datetime, timezone
    texte = ac.texte_alerte("auRor", {"type": "visite", "ip": "1.2.3.4", "page": "/connexion"}, datetime.now(timezone.utc))
    assert texte.startswith("👀 Visite sur *auRor*")


def test_branchements():
    with open(os.path.join(DOSSIER, "backend/server_parts/p17_demarrage_planificateur.py"), encoding="utf-8") as f:
        assert "renommer_plateformes_demarrage" in f.read()
    with open(os.path.join(DOSSIER, "frontend/src/pages/admin/sections/LiluvineEmetteursSection.jsx"), encoding="utf-8") as f:
        assert "emetteur-nom-${e.code}" in f.read()
