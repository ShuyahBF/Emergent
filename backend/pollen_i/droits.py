"""Droits d'un apprenant : essai, niveau d'abonnement, blocage et quota de QUESTIONS.

Les règles (durée de l'essai, plafonds, blocage) viennent de SAWALI ; ici on ne garde que la DATE DE DÉBUT de l'essai, par téléphone
(empreinte) et par compte : la plus ancienne des deux fait foi, réinstaller ou créer un autre compte ne relance pas l'essai."""
import hashlib
import hmac
import json
import os
import time
from datetime import datetime, timedelta, timezone
from typing import Optional

import httpx
from fastapi import FastAPI, Header, HTTPException, Query

QUOTAS_DEFAUT = {"basique_semaine": 10, "pro_mois": 30, "platinium_mois": 60}
BLOQUE = "Votre essai est terminé : choisissez un abonnement (Plus → Abonnement)."


def _libres() -> set:
    """Comptes dispensés d'abonnement (le propriétaire, les testeurs) : identifiants séparés par des virgules."""
    from .comptes import normaliser                                  # « 70 00 00 00 » vaut « 22670000000 »
    sortie = set()
    for x in os.environ.get("POLLENI_COMPTES_LIBRES", "").split(","):
        try:
            sortie.add(normaliser(x))
        except HTTPException:                                       # saisie vide ou mal écrite : ignorée
            pass
    return sortie


def monter_droits(app: FastAPI, base, transport=None) -> None:
    async def depuis_sawali(identifiant: str) -> dict:
        """Règles et abonnement. En panne : aucun blocage (un service indisponible ne pénalise pas l'apprenant honnête)."""
        secours = {"niveau": "", "expire_le": None, "blocage": False, "essai_jours": 10, "quotas": QUOTAS_DEFAUT}
        cle = os.environ.get("LILUVINE_WA_HMAC", "").strip()
        if not cle:
            return secours
        brut = json.dumps({"utilisateur": {"id": identifiant}})
        ts = str(int(time.time()))
        entetes = {"Content-Type": "application/json", "X-Emetteur": "polleni", "X-Timestamp": ts,
                   "X-Signature": hmac.new(cle.encode(), f"{ts}.{brut}".encode(), hashlib.sha256).hexdigest()}
        sawali = os.environ.get("SAWALI_URL", "https://api.sawalismartsystems.com").rstrip("/")
        try:
            async with httpx.AsyncClient(timeout=20, transport=transport) as client:
                r = await client.post(f"{sawali}/api/formules-plateformes/droits", content=brut.encode(), headers=entetes)
            r.raise_for_status()
            return {**secours, **r.json()}
        except (httpx.HTTPError, ValueError, TypeError):
            return {**secours, "injoignable": True}

    async def abonne(compte: dict) -> Optional[bool]:
        """Vrai si le compte a un abonnement en cours ; None si on ne peut pas le savoir (service injoignable)."""
        if compte.get("identifiant", "").lower() in _libres():
            return True
        s = await depuis_sawali(f"polleni-{compte['_id']}")
        if s.get("injoignable"):
            return None
        return s["niveau"] in ("basique", "pro", "platinium")

    app.state.abonne = abonne

    async def grande_photo(compte: dict) -> bool:
        """Lot 647 : photos jusqu'à 6 Mo pour PLATINIUM et la liste LIBRE. Service des formules injoignable : on ne pénalise pas."""
        if compte.get("identifiant", "").lower() in _libres():
            return True
        s = await depuis_sawali(f"polleni-{compte['_id']}")
        return bool(s.get("injoignable")) or s["niveau"] == "platinium"

    app.state.grande_photo = grande_photo

    async def droits_de(appareil: str, empreinte: str, x_jeton: Optional[str], compte: Optional[dict] = None) -> dict:
        if x_jeton:
            try:
                compte = await app.state.compte_de(x_jeton)
            except HTTPException:
                compte = None
        depot = await base()
        maintenant = datetime.now(timezone.utc)
        cles = [f"appareil:{empreinte or appareil}"] + ([f"compte:{compte['_id']}"] if compte else [])
        debuts = [await depot.debut_essai(c, maintenant) for c in cles]
        debut = min(debuts)
        for c in cles:                                                     # la date la plus ancienne est reportée partout
            await depot.reculer_essai(c, debut)
        s = await depuis_sawali(f"polleni-{compte['_id']}" if compte else "polleni-anonyme")
        fin = debut + timedelta(days=int(s["essai_jours"]))
        libre = bool(compte) and compte.get("identifiant", "").lower() in _libres()
        niveau = "libre" if libre else (s["niveau"] if compte and s["niveau"] else ("essai" if maintenant < fin else "aucun"))
        bloque = niveau == "aucun" and bool(s["blocage"])
        q = {**QUOTAS_DEFAUT, **(s.get("quotas") or {})}
        periode, maxi = (("mois", q["platinium_mois"]) if niveau in ("platinium", "libre") else
                         ("mois", q["pro_mois"]) if niveau == "pro" else ("semaine", q["basique_semaine"]))
        iso = maintenant.isocalendar()
        tranche = f"{maintenant:%Y-%m}" if periode == "mois" else f"{iso[0]}-S{iso[1]:02d}"
        qui = compte["_id"] if compte else (empreinte or appareil)
        nom = f"evalq:{periode}:{tranche}:{qui}"
        return {"niveau": niveau, "bloque": bloque, "blocage": bool(s["blocage"]), "essai_fin": fin.isoformat(), "expire_le": s["expire_le"],
                "periode": periode, "quota": int(maxi), "restant": max(0, int(maxi) - await depot.lire_compteur(nom)), "compteur": nom,
                "fin_compteur": maintenant + timedelta(days=40)}

    async def droits_enfant(id_: str, x_retour: str) -> Optional[dict]:
        """Droits de l'apprenant suivi, pour le parent qui détient le lien (suivi gratuit : c'est l'abonnement de l'enfant qui couvre).
        L'identité de l'enfant est celle qu'IL a présentée en publiant : le parent ne peut ni la choisir ni la changer."""
        f = await (await base()).lire(id_)
        if not f or f.get("type") != "bulletin" or not f.get("retour") or not hmac.compare_digest(f["retour"], hashlib.sha256((x_retour or "").encode()).hexdigest()):
            raise HTTPException(404, "Partage introuvable ou arrêté.")
        q = f.get("qui")
        return await droits_de(q["appareil"], q["empreinte"], None, q["compte"]) if q else None

    app.state.droits_de = droits_de
    app.state.droits_enfant = droits_enfant

    @app.get("/api/bulletins/{id_}/droits")
    async def droits_suivi(id_: str, x_jeton: Optional[str] = Header(None)):
        d = await droits_enfant(id_, x_jeton or "")
        return {k: v for k, v in (d or {"niveau": "", "bloque": False, "blocage": False}).items() if k not in ("compteur", "fin_compteur")}

    @app.get("/api/droits")
    async def droits(appareil: str = Query(pattern=r"^[a-f0-9]{32}$"), empreinte: str = Query("", pattern=r"^([a-f0-9]{32})?$"),
                     x_jeton: Optional[str] = Header(None)):
        d = await droits_de(appareil, empreinte, x_jeton)
        return {k: v for k, v in d.items() if k not in ("compteur", "fin_compteur")}
