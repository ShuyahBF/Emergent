# routes/historique_liens_suivi.py — lot 691 : SUIVI DES ENVOIS DE LIENS, JOURNAL ET BLOCAGES de l'historique de caisse (comme eKol).
#   GET  /admin/historique-distant/messages            envois de liens avec leur état de remise      administrateur
#   GET  /admin/historique-distant/journal             journal filtré (évènement, du, au)
#   GET/POST /admin/historique-distant/blocages, DELETE …/{id}   adresses IP et numéros bloqués
from __future__ import annotations

import asyncio
import uuid
from datetime import date, timedelta
from typing import Any, Dict, Optional

from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field

import historique_distant as hd
import remise_donnees as R


class Blocage(BaseModel):
    nature: str = Field(pattern="^(ip|numero)$")
    valeur: str = Field(min_length=3, max_length=64)
    motif: str = Field(default="", max_length=200)


async def _noms(db, numeros: set) -> Dict[str, Dict[str, str]]:
    """Identité déclarée (fiche) et nom affiché WhatsApp de chaque numéro, lus EN BLOC (clé = 8 derniers chiffres)."""
    cles = {hd.cle_numero(n) for n in numeros} - {""}
    if not cles:
        return {}
    motif = "(" + "|".join(sorted(cles)) + ")$"
    fiches, recus = await asyncio.gather(
        db["histo_autorises"].find({"cle": {"$in": list(cles)}}, {"_id": 0, "cle": 1, "identite": 1}).to_list(1000),
        db.whatsapp_messages.find({"direction": "inbound", "phone_digits": {"$regex": motif}, "from_profile_name": {"$nin": [None, ""]}},
                                  {"_id": 0, "phone_digits": 1, "from_profile_name": 1}).sort("created_at", -1).to_list(500))
    noms = {f["cle"]: {"nom_declare": f.get("identite", ""), "nom_wa": ""} for f in fiches}
    for m in recus:      # le plus récent d'abord : le premier gardé est le bon
        n = noms.setdefault(hd.cle_numero(m["phone_digits"]), {"nom_declare": "", "nom_wa": ""})
        n["nom_wa"] = n["nom_wa"] or m["from_profile_name"]
    return noms


def setup_suivi(*, db, api, admin, noter) -> None:
    messages, journal, blocages = db["histo_messages"], db["histo_journal"], db["histo_blocages"]

    @api.get("/admin/historique-distant/messages", tags=["Historique à distance"])
    async def lister_messages(_: dict = Depends(admin)):
        """Envois de liens, le plus récent d'abord : accepté, envoyé, remis, lu, non remis."""
        docs = await messages.find({}, {"_id": 0, "efface_le": 0}).sort("cree_le", -1).to_list(500)
        ids = [m["message_id"] for m in docs if m.get("message_id")]
        suivis, attente = [], []
        if ids:
            suivis, attente = await asyncio.gather(
                db.whatsapp_messages.find({"message_id": {"$in": ids}}, {"_id": 0, "message_id": 1, "wa_status": 1, "wa_status_updated_at": 1, "wa_error_message": 1}).to_list(1000),
                db.wa_pending_statuses.find({"message_id": {"$in": ids}}, {"_id": 0}).to_list(1000))
        statuts = {s["message_id"]: s for s in attente + suivis if s.get("wa_status")}
        noms = await _noms(db, {m["numero"] for m in docs})
        sortie = []
        for m in docs:
            s = statuts.get(m.get("message_id") or "", {})
            etat = R.etat_message(m.get("statut"), s.get("wa_status"))
            sortie.append({**m, **noms.get(hd.cle_numero(m["numero"]), {}), "etat": etat, "libelle_etat": R.LIBELLES_ETAT[etat],
                           "maj_le": s.get("wa_status_updated_at"), "erreur": (s.get("wa_error_message") if etat == "echec" else m.get("erreur")) or ""})
        return {"messages": sortie}

    @api.get("/admin/historique-distant/journal", tags=["Historique à distance"])
    async def lire_journal(evenement: Optional[str] = None, du: Optional[str] = None, au: Optional[str] = None, _: dict = Depends(admin)):
        q: Dict[str, Any] = {}
        bornes: Dict[str, str] = {}
        for texte, operateur, decalage in ((du, "$gte", 0), (au, "$lt", 1)):
            if texte:
                try:
                    bornes[operateur] = (date.fromisoformat(texte) + timedelta(days=decalage)).isoformat()
                except ValueError:
                    raise HTTPException(status_code=422, detail="Date invalide : AAAA-MM-JJ.") from None
        if bornes:
            q["le"] = bornes
        if evenement:
            q["evenement"] = evenement
        lignes = await journal.find(q, {"_id": 0, "efface_le": 0}).sort("le", -1).to_list(500)
        noms = await _noms(db, {l.get("numero") for l in lignes if l.get("numero")})
        return {"lignes": [{**noms.get(hd.cle_numero(l.get("numero")), {}), **l} for l in lignes]}

    @api.get("/admin/historique-distant/blocages", tags=["Historique à distance"])
    async def lire_blocages(_: dict = Depends(admin)):
        return {"blocages": await blocages.find({}, {"_id": 0}).sort("cree_le", -1).to_list(2000)}

    @api.post("/admin/historique-distant/blocages", tags=["Historique à distance"])
    async def ajouter_blocage(d: Blocage, user: dict = Depends(admin)):
        """Plus de code, plus de demande, plus de téléchargement ; les sessions ouvertes du numéro sont fermées."""
        valeur = d.valeur.strip()
        if d.nature == "numero" and len(R.cle_numero(valeur)) < 6:
            raise HTTPException(status_code=422, detail="Numéro trop court.")
        if await blocages.find_one({"nature": d.nature, "valeur": valeur}):
            return {"ok": True, "deja": True}
        qui = user.get("email") or user.get("id")
        await blocages.insert_one({"id": uuid.uuid4().hex, "nature": d.nature, "valeur": valeur, "motif": d.motif.strip(),
                                   "cree_le": hd.maintenant().isoformat(), "cree_par": qui})
        if d.nature == "numero":
            f = await db["histo_autorises"].find_one({"cle": hd.cle_numero(valeur)}, {"_id": 0, "lien_id": 1})
            if f and f.get("lien_id"):
                await asyncio.gather(db.histo_sessions.delete_many({"lien_id": f["lien_id"]}), db.histo_codes.delete_many({"lien_id": f["lien_id"]}))
        else:
            await db.histo_sessions.delete_many({"ip": valeur})
        await noter("blocage_ajoute", detail=f"{d.nature} : {valeur} (par {qui})")
        return {"ok": True}

    @api.delete("/admin/historique-distant/blocages/{bid}", tags=["Historique à distance"])
    async def retirer_blocage(bid: str, user: dict = Depends(admin)):
        b = await blocages.find_one({"id": bid}, {"_id": 0})
        if not b:
            raise HTTPException(status_code=404, detail="Blocage introuvable.")
        await blocages.delete_one({"id": bid})
        await noter("blocage_retire", detail=f"{b['nature']} : {b['valeur']} (par {user.get('email') or user.get('id')})")
        return {"ok": True}
