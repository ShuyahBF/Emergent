"""routes/pointage_consultations.py — lot 601 : « Pointages Des Consultations » (administrateur).

1. Des photos de pages de pointage sont transcrites par l'IA (en arrière-plan ; les photos ne sont PAS gardées).
2. L'administrateur corrige les lignes à l'écran et enregistre.
3. SAWALI cherche les reçus dans la base Biolog du client choisi, en LECTURE SEULE, par le service Windows Loois (file des requêtes SQL distantes).
Collection `pointage_consultations` (un document par lecture).
"""
from __future__ import annotations

import asyncio
import base64
import io
import logging
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional

from fastapi import Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, Field

import pointage_consultations as P
from routes.liluvine_partage import est_admin

logger = logging.getLogger("uvicorn.error")

ATTENTE_REQUETE_S = 120
PAS_S = 1.5
REQUETES_ENSEMBLE = 4                     # la file des requêtes distantes est partagée : pas plus à la fois
PAQUET_UNIQUE = 150                       # requêtes à une ligne par numéro (dossiers, patients)
CORRECTIONS_MAX = 15                      # numéros douteux recherchés par l'identité, par passage
TRAVAIL_MAX = timedelta(minutes=15)       # au-delà, un travail « en cours » est considéré interrompu (redémarrage du serveur)


class CorpsLignes(BaseModel):
    lignes: List[Dict[str, Any]] = Field(default_factory=list, max_length=P.MAX_LIGNES)


class CorpsRecherche(BaseModel):
    client: str = Field(min_length=1, max_length=20)


class CorpsChoix(BaseModel):
    reference: str = Field(min_length=3, max_length=30)


def preparer_photo(octets: bytes) -> str:
    """Photo redressée (EXIF), réduite à 2000 px et ré-encodée en JPEG : base64 envoyé à l'IA. ValueError si ce n'est pas une image."""
    from PIL import Image, ImageOps
    try:
        image = ImageOps.exif_transpose(Image.open(io.BytesIO(octets))).convert("RGB")
    except Exception as e:  # noqa: BLE001
        raise ValueError("ce fichier n'est pas une image lisible") from e
    image.thumbnail((2000, 2000))
    sortie = io.BytesIO()
    image.save(sortie, "JPEG", quality=88)
    return base64.b64encode(sortie.getvalue()).decode("ascii")


async def _lire_par_ia(b64: str) -> str:
    """Transcription d'une photo par Claude (clé ANTHROPIC_API_KEY du serveur)."""
    from ia_client import ImageContent, LlmChat, UserMessage, cle_ia
    if not cle_ia("anthropic"):
        raise RuntimeError("IA indisponible : clé ANTHROPIC_API_KEY absente sur le serveur.")
    chat = LlmChat(api_key="", session_id=f"pointage-consultations-{uuid.uuid4().hex[:8]}", system_message=P.PROMPT_LECTURE).with_max_tokens(8000)
    return str(await chat.send_message(UserMessage(text="Transcris cette page.", file_contents=[ImageContent(b64)])))


INTERNE_POINTAGES: Dict[str, Any] = {}    # fonctions prêtées à `routes/pointage_correspondants` (lot 602)


def _maintenant() -> datetime:
    return datetime.now(timezone.utc)


def setup_pointage_consultations_routes(*, db, api, get_current_user, lire_image: Optional[Callable] = None, interroger: Optional[Callable] = None) -> None:
    """`lire_image` et `interroger` sont injectables pour les tests (aucun réseau)."""
    col = db.pointage_consultations
    taches: set = set()                                   # références gardées : une tâche sans référence peut être abandonnée
    lire_image = lire_image or _lire_par_ia

    async def _admin(user: dict = Depends(get_current_user)) -> dict:
        if not est_admin(user):
            raise HTTPException(status_code=403, detail="Réservé à l'administrateur")
        return user

    def _lancer(coro) -> None:
        t = asyncio.create_task(coro)
        taches.add(t)
        t.add_done_callback(taches.discard)

    def _interne() -> Dict[str, Any]:
        from routes.loois_sql_distant import INTERNE
        if not INTERNE:
            raise HTTPException(status_code=503, detail="Service SQL à distance indisponible.")
        return INTERNE

    async def _interroger_distant(client: str, sql: str, auteur: str) -> List[List[Any]]:
        """Dépose une lecture pour le client et attend ses lignes ; RuntimeError avec le message du moteur sinon."""
        interne = _interne()
        try:
            vue = await interne["creer"]({"client": client, "sql": sql, "ephemere": True}, "admin", auteur)
        except HTTPException as e:
            raise RuntimeError(str(e.detail)) from e
        debut = time.monotonic()
        while time.monotonic() - debut < ATTENTE_REQUETE_S:
            etat = await interne["detail"](vue["id"])
            if etat.get("etat") not in ("attente", "prise"):
                if etat.get("etat") == "terminee" and etat.get("ok"):
                    lignes = etat.get("lignes") or []
                    if etat.get("tronque"):
                        raise OverflowError("réponse coupée")
                    return lignes
                raise RuntimeError((etat.get("message") or "Lecture impossible chez le client.")[:300])
            await asyncio.sleep(PAS_S)
        raise RuntimeError("Aucune machine du client n'a répondu à temps.")

    interroger_ = interroger or _interroger_distant

    async def _par_paquets(client: str, valeurs: List[str], sql: Callable[[List[str]], str], auteur: str, taille: int = P.PAQUET) -> List[List[Any]]:
        """Une requête par paquet (lancées ensemble) ; un paquet dont la réponse est pleine ou coupée est coupé en deux."""
        async def un(paquet: List[str]) -> List[List[Any]]:
            try:
                async with porte:
                    lignes = await interroger_(client, sql(paquet), auteur)
            except OverflowError:
                lignes = None
            if lignes is None or (len(lignes) >= P.LIGNES_REPONSE_MAX and len(paquet) > 1):
                if len(paquet) == 1:
                    raise RuntimeError("Réponse trop grande pour un seul numéro.")
                milieu = len(paquet) // 2
                a, b = await asyncio.gather(un(paquet[:milieu]), un(paquet[milieu:]))
                return a + b
            return lignes

        porte = asyncio.Semaphore(REQUETES_ENSEMBLE)
        resultats = await asyncio.gather(*[un(p) for p in P.paquets(valeurs, taille)])
        return [l for r in resultats for l in r]

    async def _lecture(ident: str, photos: List[str]) -> None:
        """Arrière-plan : transcrit les photos (3 à la fois) puis range les lignes."""
        porte = asyncio.Semaphore(3)

        async def une(b64: str) -> Dict[str, Any]:
            async with porte:
                return P.lire_reponse_ia(await lire_image(b64))

        resultats = await asyncio.gather(*[une(b) for b in photos], return_exceptions=True)
        pages, lignes, erreurs = [], [], []
        for n, r in enumerate(resultats, 1):
            if isinstance(r, BaseException):
                logger.warning("[pointage-consultations] photo %d non lue : %s", n, type(r).__name__)
                erreurs.append(f"Photo {n} non lue : {str(r)[:160]}")
                pages.append({"page": n, "medecin": "", "date": "", "total_ecrit": None})
                continue
            pages.append({"page": n, "medecin": r["medecin"], "date": r["date"], "total_ecrit": r["total_ecrit"]})
            lignes += [P.nouvelle_ligne(n, i, l) for i, l in enumerate(r["lignes"], 1)]
        await col.update_one({"id": ident}, {"$set": {"etat": "pret" if lignes else "echec", "pages": pages, "lignes": lignes[:P.MAX_LIGNES],
                                                      "erreur": " · ".join(erreurs)[:600]}})

    async def _corriger_par_identite(client: str, lignes: List[dict], date_de: Dict[int, str], auteur: str) -> None:
        """Numéro inconnu ou au nom d'un autre : on cherche, parmi les numéros voisins, LE dossier qui porte le nom écrit (un seul, sinon rien)."""
        douteuses = [l for l in lignes if l.get("dossier") and (l["verdict"] == "dossier_inconnu" or any("nom ne correspond" in r for r in l.get("remarques") or []))][:CORRECTIONS_MAX]
        voisins = {l["id"]: P.variantes(l["dossier"]) for l in douteuses}
        tous = [n for v in voisins.values() for n in v]
        if not tous:
            return
        code_de = {str(x[0]).strip(): str(x[1]).strip() for x in await _par_paquets(client, tous, P.sql_dossiers, auteur, PAQUET_UNIQUE) if len(x) > 1}
        patients = await _par_paquets(client, [c for c in code_de.values() if c.isdigit()], P.sql_patients, auteur, PAQUET_UNIQUE)
        nom_de = {str(x[0]).strip(): f"{x[1]} {x[2]}".strip().upper() for x in patients if len(x) > 2}
        choisis = {}
        for l in douteuses:
            bons = [n for n in voisins[l["id"]] if n in code_de and P.meme_identite(l["patient"], nom_de.get(code_de[n], ""))]
            if len(bons) == 1:
                choisis[l["id"]] = bons[0]
        if not choisis:
            return
        recus = [P.recu_de(x) for x in await _par_paquets(client, list(choisis.values()), P.sql_recus_des_dossiers, auteur)]
        for l in douteuses:
            numero = choisis.get(l["id"])
            if not numero:
                continue
            ecrit, l["dossier"] = l["dossier"], numero
            P.rapprocher(l, [r for r in recus if r["dossier"] == numero], True, nom_de[code_de[numero]], date_de.get(l["page"], ""))
            l["remarques"].insert(0, f"n° corrigé d'après le nom (lu : {ecrit})")
            if l["verdict"] == "trouve":
                l["verdict"] = "a_verifier"

    async def _recherche(ident: str, client: str, auteur: str) -> None:
        """Arrière-plan : dossiers et reçus en parallèle, puis les noms des patients, puis le rapprochement."""
        doc = await col.find_one({"id": ident}, {"_id": 0})
        lignes = doc.get("lignes") or []
        try:
            dossiers = [l["dossier"] for l in lignes if l.get("dossier")]
            refs = [l["reference_lue"] for l in lignes if l.get("reference_lue")]
            l_dossiers, l_recus, l_refs = await asyncio.gather(
                _par_paquets(client, dossiers, P.sql_dossiers, auteur, PAQUET_UNIQUE),
                _par_paquets(client, dossiers, P.sql_recus_des_dossiers, auteur),
                _par_paquets(client, refs, P.sql_recus_par_reference, auteur))
            code_de = {str(x[0]).strip(): str(x[1]).strip() for x in l_dossiers if len(x) > 1}
            patients = await _par_paquets(client, [c for c in code_de.values() if c.isdigit()], P.sql_patients, auteur, PAQUET_UNIQUE)
            nom_de = {str(x[0]).strip(): f"{x[1]} {x[2]}".strip().upper() for x in patients if len(x) > 2}
            par_dossier: Dict[str, List[dict]] = {}
            for r in map(P.recu_de, l_recus):
                par_dossier.setdefault(r["dossier"], []).append(r)
            par_ref = [P.recu_de(x) for x in l_refs]
            date_de = {p["page"]: p.get("date") or "" for p in doc.get("pages") or []}
            for l in lignes:
                recus = par_ref if l.get("reference_lue") else par_dossier.get(l.get("dossier"), [])
                P.rapprocher(l, recus, l.get("dossier") in code_de, nom_de.get(code_de.get(l.get("dossier"), ""), ""), date_de.get(l["page"], ""))
            await _corriger_par_identite(client, lignes, date_de, auteur)
            await col.update_one({"id": ident}, {"$set": {"etat": "pret", "erreur": "", "lignes": lignes, "cherche_le": _maintenant().isoformat()}})
        except Exception as e:  # noqa: BLE001
            logger.warning("[pointage-consultations] recherche interrompue : %s", e)
            await col.update_one({"id": ident}, {"$set": {"etat": "pret", "erreur": f"Recherche interrompue : {str(e)[:300]}"}})

    async def _lire_doc(ident: str) -> dict:
        doc = await col.find_one({"id": ident}, {"_id": 0})
        if not doc:
            raise HTTPException(status_code=404, detail="Lecture introuvable")
        if doc.get("etat") in ("lecture", "recherche") and _maintenant() - datetime.fromisoformat(doc["travail_le"]) > TRAVAIL_MAX:
            doc.update(etat="pret" if doc.get("lignes") else "echec", erreur="Travail interrompu (serveur redémarré) : relancez.")
            await col.update_one({"id": ident}, {"$set": {"etat": doc["etat"], "erreur": doc["erreur"]}})
        return doc

    def _libre(doc: dict) -> None:
        if doc.get("etat") in ("lecture", "recherche"):
            raise HTTPException(status_code=409, detail="Un travail est déjà en cours sur cette lecture : patientez.")

    INTERNE_POINTAGES.update(lecture=_lecture, recherche=_recherche, lancer=_lancer)

    @api.get("/admin/pointage-consultations", tags=["Pointages des consultations"])
    async def lister(_: dict = Depends(_admin)):
        docs = [d async for d in col.find({}, {"_id": 0}).sort("cree_le", -1).limit(100)]
        return {"lectures": [{"id": d["id"], "cree_le": d["cree_le"], "etat": d["etat"], "client": d.get("client", ""),
                              "medecins": ", ".join(dict.fromkeys(p["medecin"] for p in d.get("pages") or [] if p.get("medecin"))),
                              "dates": ", ".join(dict.fromkeys(p["date"] for p in d.get("pages") or [] if p.get("date"))),
                              "lignes": len(d.get("lignes") or []), "trouves": sum(1 for l in d.get("lignes") or [] if l.get("reference"))}
                             for d in docs]}

    @api.get("/admin/pointage-consultations/clients", tags=["Pointages des consultations"])
    async def clients(_: dict = Depends(_admin)):
        try:
            liste = (await _interne()["clients"]()).get("clients") or []
        except HTTPException:
            liste = []
        return {"clients": sorted(({"code": c.get("code"), "en_ligne": bool(c.get("en_ligne"))} for c in liste), key=lambda c: (not c["en_ligne"], str(c["code"])))}

    @api.post("/admin/pointage-consultations", tags=["Pointages des consultations"], status_code=201)
    async def deposer(photos: List[UploadFile] = File(...), user: dict = Depends(_admin)):
        if not 1 <= len(photos) <= P.MAX_PHOTOS:
            raise HTTPException(status_code=422, detail=f"Choisissez de 1 à {P.MAX_PHOTOS} photos.")
        pretes: List[str] = []
        for f in photos:
            octets = await f.read()
            if len(octets) > P.MAX_OCTETS_PHOTO:
                raise HTTPException(status_code=413, detail=f"« {f.filename} » dépasse 12 Mo.")
            try:
                pretes.append(await asyncio.to_thread(preparer_photo, octets))
            except ValueError as e:
                raise HTTPException(status_code=422, detail=f"« {f.filename} » : {e}.") from e
        maintenant = _maintenant().isoformat()
        ident = uuid.uuid4().hex[:16]
        await col.insert_one({"id": ident, "cree_le": maintenant, "travail_le": maintenant, "cree_par": user.get("email") or user.get("id") or "",
                              "etat": "lecture", "client": "", "pages": [], "lignes": [], "erreur": ""})
        _lancer(_lecture(ident, pretes))
        return {"id": ident}

    @api.get("/admin/pointage-consultations/{ident}", tags=["Pointages des consultations"])
    async def detail(ident: str, _: dict = Depends(_admin)):
        return await _lire_doc(ident)

    @api.put("/admin/pointage-consultations/{ident}/lignes", tags=["Pointages des consultations"])
    async def enregistrer(ident: str, corps: CorpsLignes, _: dict = Depends(_admin)):
        """Corrections de l'écran. Une ligne dont le patient, le numéro et le montant n'ont pas bougé garde son résultat."""
        doc = await _lire_doc(ident)
        _libre(doc)
        anciennes = {l["id"]: l for l in doc.get("lignes") or []}
        nouvelles = []
        for ordre, brut in enumerate(corps.lignes, 1):
            try:
                page = int(brut.get("page") or 1)
            except (TypeError, ValueError):
                page = 1
            numero = brut.get("reference_lue") or brut.get("dossier") or ""
            l = P.nouvelle_ligne(page, ordre, {**brut, "numero": numero})
            a = anciennes.get(l["id"])
            if a and all(a.get(k) == l.get(k) for k in ("patient", "dossier", "reference_lue", "montant")):
                l = {**a, "ordre": ordre}
            nouvelles.append(l)
        await col.update_one({"id": ident}, {"$set": {"lignes": nouvelles}})
        return await _lire_doc(ident)

    @api.post("/admin/pointage-consultations/{ident}/rechercher", tags=["Pointages des consultations"])
    async def rechercher(ident: str, corps: CorpsRecherche, user: dict = Depends(_admin)):
        from routes.loois_sql_distant import code_client
        client = code_client(corps.client)
        if not client:
            raise HTTPException(status_code=422, detail="Client invalide (lettres, chiffres, « _ » ou « - », 20 au plus).")
        doc = await _lire_doc(ident)
        _libre(doc)
        if not doc.get("lignes"):
            raise HTTPException(status_code=422, detail="Aucune ligne à chercher.")
        await col.update_one({"id": ident}, {"$set": {"etat": "recherche", "client": client, "erreur": "", "travail_le": _maintenant().isoformat()}})
        _lancer(_recherche(ident, client, f"Pointages {user.get('email') or user.get('id') or ''}"[:120]))
        return {"etat": "recherche"}

    @api.put("/admin/pointage-consultations/{ident}/lignes/{ligne_id}/recu", tags=["Pointages des consultations"])
    async def choisir_recu(ident: str, ligne_id: str, corps: CorpsChoix, _: dict = Depends(_admin)):
        """L'administrateur tranche quand plusieurs reçus conviennent (seulement un reçu réellement trouvé)."""
        doc = await _lire_doc(ident)
        _libre(doc)
        lignes = doc.get("lignes") or []
        ligne = next((l for l in lignes if l["id"] == ligne_id), None)
        recu = next((r for r in (ligne or {}).get("recus") or [] if r["reference"] == corps.reference), None)
        if not recu:
            raise HTTPException(status_code=404, detail="Reçu introuvable pour cette ligne.")
        P.choisir(recu, ligne)
        ligne["verdict"] = "trouve"
        await col.update_one({"id": ident}, {"$set": {"lignes": lignes}})
        return ligne

    @api.delete("/admin/pointage-consultations/{ident}", tags=["Pointages des consultations"])
    async def supprimer(ident: str, _: dict = Depends(_admin)):
        r = await col.delete_one({"id": ident})
        if not r.deleted_count:
            raise HTTPException(status_code=404, detail="Lecture introuvable")
        return {"ok": True}
