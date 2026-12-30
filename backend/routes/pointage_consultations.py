"""routes/pointage_consultations.py — lot 601 : « Pointages Des Consultations » (administrateur).

1. Des photos de pages de pointage sont transcrites par l'IA (en arrière-plan). Lot 615 : chaque photo est ARCHIVÉE comme preuve, numérotée « PH-année-numéro ».
2. L'administrateur corrige les lignes à l'écran et enregistre.
3. SAWALI cherche les reçus dans la base Biolog du client choisi, en LECTURE SEULE, par le service Windows Loois (file des requêtes SQL distantes).
Collections `pointage_consultations` (un document par lecture), `pointage_photos` (preuves), `pointage_modifications` (historique).
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import io
import logging
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional

from fastapi import Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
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
    depart: str = Field(default="", max_length=12)         # lot 604 : numéro de départ, facultatif


class CorpsPeriode(BaseModel):
    client: str = Field(min_length=1, max_length=20)
    du: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    au: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")


class CorpsPage(BaseModel):
    date: str = Field(default="", max_length=10)
    medecin: str = Field(default="", max_length=80)


class CorpsNom(BaseModel):
    client: str = Field(min_length=1, max_length=20)
    nom: str = Field(min_length=2, max_length=120)


class CorpsPatient(BaseModel):
    client: str = Field(min_length=1, max_length=20)
    numero: str = Field(min_length=1, max_length=12)
    montant: Any = None


class CorpsVerrous(BaseModel):
    ids: List[str] = Field(min_length=1, max_length=2000)
    verrouiller: bool


class CorpsCloture(BaseModel):
    cloturer: bool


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


def setup_pointage_consultations_routes(*, db, api, get_current_user, lire_image: Optional[Callable] = None, interroger: Optional[Callable] = None,
                                        wa_send_text: Optional[Callable] = None, wa_send_template: Optional[Callable] = None) -> None:
    """`lire_image` et `interroger` sont injectables pour les tests (aucun réseau)."""
    col, historique = db.pointage_consultations, db.pointage_traitements
    preuves, modifications = db.pointage_photos, db.pointage_modifications   # lot 615 : jamais supprimées par l'écran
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
            vue = await interne["creer"]({"client": client, "application": "biolog", "sql": sql, "ephemere": True}, "admin", auteur)   # lot 671 : clinique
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

    # ---- Lot 604 : historique des traitements (durée, motif), avancement et notification WhatsApp -------------------------
    async def _tracer(ident: str, **champs: Any) -> None:
        """Une ligne d'historique par envoi de photos (jamais les photos ni les noms). Ne lève jamais."""
        try:
            await historique.update_one({"id": ident}, {"$set": champs, "$setOnInsert": {"le": _maintenant().isoformat()}}, upsert=True)
        except Exception:  # noqa: BLE001
            logger.warning("[pointage-consultations] historique non écrit", exc_info=True)

    async def _duree(ident: str, debut: float, **champs: Any) -> None:
        """Ajoute la durée de cette étape à la durée totale de traitement."""
        ligne = await historique.find_one({"id": ident}, {"_id": 0, "duree_s": 1}) or {}
        await _tracer(ident, duree_s=round((ligne.get("duree_s") or 0) + time.monotonic() - debut, 1), termine_le=_maintenant().isoformat(), **champs)

    async def _avancer(ident: str, pourcent: int, etape: str) -> None:
        await col.update_one({"id": ident}, {"$set": {"avancement": pourcent, "etape": etape}})

    async def _notifier(numero: str, texte: str) -> bool:
        """WhatsApp : texte libre si le destinataire a écrit depuis moins de 24 h, sinon le modèle de la Transmission universelle."""
        chiffres = "".join(c for c in str(numero or "") if c.isdigit())
        if len(chiffres) < 8 or not wa_send_text:
            return False
        try:
            from routes.liluvine_send_webhook import date_heure_affichee, fenetre_ouverte, texte_variable
            reglages = await db.settings.find_one({"_id": "global"}) or {}
            modele = (reglages.get("liluvine_transmission_modele") or "").strip()
            if modele and wa_send_template and not await fenetre_ouverte(db, chiffres, _maintenant()):
                res = await wa_send_template(f"+{chiffres}", modele, (reglages.get("liluvine_transmission_langue") or "fr").strip() or "fr", [{"type": "body", "parameters": [
                    {"type": "text", "text": date_heure_affichee(_maintenant())}, {"type": "text", "text": "Pointages des consultations"},
                    {"type": "text", "text": texte_variable(texte)}]}])
            else:
                res = await wa_send_text(f"+{chiffres}", texte)
            return bool((res or {}).get("ok", True))
        except Exception as exc:  # noqa: BLE001
            logger.warning("[pointage-consultations] notification non envoyée : %s", type(exc).__name__)
            return False

    async def _prevenir_admin(ident: str) -> None:
        """Fin d'une étape lancée à l'écran : l'administrateur est prévenu sur son WhatsApp (il a pu quitter la page)."""
        doc = await col.find_one({"id": ident}, {"_id": 0})
        if not doc or not doc.get("notifier"):
            return
        lignes = doc.get("lignes") or []
        if doc.get("cherche_le") or doc.get("client"):
            bilan = f"recherche chez {doc['client']} terminée : {sum(1 for l in lignes if l.get('reference'))} reçu(s) retrouvé(s) sur {len(lignes)} ligne(s)."
        else:
            bilan = f"lecture des photos terminée : {len(lignes)} ligne(s) lue(s)."
        erreur = f" Erreur : {doc['erreur']}" if doc.get("erreur") else ""
        await _notifier(doc["notifier"], f"Pointages : {bilan}{erreur}")

    async def _archiver(ident: str, page: int, b64: str) -> str:
        """Lot 615 — garde la photo reçue et lui donne son numéro « PH-2026-000001 » (compteur annuel)."""
        maintenant = _maintenant()
        compteur = await db.counters.find_one_and_update({"_id": f"pointage_photo_{maintenant.year}"}, {"$inc": {"value": 1}}, upsert=True, return_document=True)
        ref = f"PH-{maintenant.year}-{int(compteur['value']):06d}"
        octets = base64.b64decode(b64)
        await preuves.insert_one({"ref": ref, "envoi": ident, "page": page, "le": maintenant.isoformat(), "taille": len(octets),
                                  "sha256": hashlib.sha256(octets).hexdigest(), "octets": octets})
        return ref

    async def _photos_de(refs: List[str]) -> Dict[str, dict]:
        """Photos à joindre à un PDF, par numéro."""
        return {d["ref"]: d async for d in preuves.find({"ref": {"$in": [r for r in refs if r]}}, {"_id": 0})}

    async def _historiser(ident: str, par: str, action: str, details: List[dict]) -> None:
        if details:
            await modifications.insert_one({"id": uuid.uuid4().hex[:16], "envoi": ident, "le": _maintenant().isoformat(), "par": par, "action": action, "details": details})

    async def _lecture(ident: str, photos: List[str]) -> None:
        """Arrière-plan : transcrit les photos (3 à la fois) puis range les lignes."""
        porte = asyncio.Semaphore(3)
        debut, faites = time.monotonic(), 0
        await _avancer(ident, 5, f"Lecture de {len(photos)} photo(s) par l'IA")
        await _tracer(ident, photos=len(photos), etape="lecture", etat="en_cours")

        async def une(b64: str) -> Dict[str, Any]:
            nonlocal faites
            try:
                async with porte:
                    return P.lire_reponse_ia(await lire_image(b64))
            finally:
                faites += 1
                await _avancer(ident, 5 + round(45 * faites / len(photos)), f"Photos lues : {faites} / {len(photos)}")

        refs: List[str] = []
        pages, lignes, erreurs = [], [], []
        for n, b64 in enumerate(photos, 1):                  # lot 615 : archivées AVANT la lecture, même si l'IA échoue ensuite
            try:
                refs.append(await _archiver(ident, n, b64))
            except Exception as exc:  # noqa: BLE001
                logger.warning("[pointage-consultations] photo %d non archivée : %s", n, type(exc).__name__)
                refs.append("")
                erreurs.append(f"Photo {n} non archivée comme preuve : renvoyez-la.")
        resultats = await asyncio.gather(*[une(b) for b in photos], return_exceptions=True)
        for n, r in enumerate(resultats, 1):
            if isinstance(r, BaseException):
                logger.warning("[pointage-consultations] photo %d non lue : %s", n, type(r).__name__)
                erreurs.append(f"Photo {n} non lue : {str(r)[:160]}")
                pages.append({"page": n, "medecin": "", "date": "", "total_ecrit": None, "photo": refs[n - 1]})
                continue
            pages.append({"page": n, "medecin": r["medecin"], "date": r["date"], "total_ecrit": r["total_ecrit"], "photo": refs[n - 1]})
            lignes += [P.nouvelle_ligne(n, i, l) for i, l in enumerate(r["lignes"], 1)]
        await col.update_one({"id": ident}, {"$set": {"etat": "pret" if lignes else "echec", "pages": pages, "lignes": lignes[:P.MAX_LIGNES],
                                                      "erreur": " · ".join(erreurs)[:600], "avancement": 50, "etape": "Lecture terminée"}})
        await _duree(ident, debut, lignes=len(lignes), etat="termine" if lignes and not erreurs else "erreur", motif=" · ".join(erreurs)[:600])

    async def _corriger_par_identite(client: str, lignes: List[dict], date_de: Dict[int, str], auteur: str) -> None:
        """Numéro INCONNU seulement (lot 614 : un numéro qui existe dans « Patient » n'est jamais changé à cause du nom lu) : on cherche, parmi les numéros voisins, LE patient ou LE dossier qui porte le nom écrit (un seul, sinon rien)."""
        douteuses = [l for l in lignes if l.get("dossier") and l["verdict"] == "dossier_inconnu"][:CORRECTIONS_MAX]
        voisins = {l["id"]: P.variantes(l["dossier"]) for l in douteuses}
        tous = [n for v in voisins.values() for n in v]
        if not tous:
            return
        code_de, nom_de = await _lire_identites(client, tous, auteur)
        choisis = {}
        for l in douteuses:
            bons = [(n, "patient") for n in voisins[l["id"]] if P.meme_identite(l["patient"], nom_de.get(n, ""))]
            bons += [(n, "dossier") for n in voisins[l["id"]] if n in code_de and P.meme_identite(l["patient"], nom_de.get(code_de[n], ""))]
            if len(bons) == 1:
                choisis[l["id"]] = bons[0]
        await _rapprocher_choisis(client, douteuses, choisis, code_de, nom_de, date_de, auteur, "d'après le nom")

    async def _lire_identites(client: str, numeros: List[str], auteur: str):
        """Chaque numéro peut être un N° DE DOSSIER ou un N° DE PATIENT : on lit les deux. Rend (dossier → code patient, code → nom)."""
        dossiers = await _par_paquets(client, numeros, P.sql_dossiers, auteur, PAQUET_UNIQUE)
        code_de = {str(x[0]).strip(): str(x[1]).strip() for x in dossiers if len(x) > 1}
        codes = [c for c in [*numeros, *code_de.values()] if c.isdigit()]
        patients = await _par_paquets(client, codes, P.sql_patients, auteur, PAQUET_UNIQUE)
        return code_de, {str(x[0]).strip(): f"{x[1]} {x[2]}".strip().upper() for x in patients if len(x) > 2}

    async def _rapprocher_choisis(client, lignes, choisis, code_de, nom_de, date_de, auteur, raison) -> int:
        """Lignes dont le numéro est identifié (n° de patient, ou n° de dossier qui mène à son patient) : reçus par « Matricule », puis verdict."""
        patient_de = {i: (n if nature == "patient" else code_de.get(n, "")) for i, (n, nature) in choisis.items()}
        tous = [c for c in patient_de.values() if c]
        recus = [P.recu_de(x) for x in await _par_paquets(client, tous, P.sql_recus_des_patients, auteur)] if tous else []
        for l in lignes:
            if l["id"] not in choisis:
                continue
            numero, nature = choisis[l["id"]]
            ecrit, l["dossier"] = l["dossier"], numero
            l["numero_type"] = nature
            code = patient_de[l["id"]]
            P.rapprocher(l, [r for r in recus if r["matricule"] == code], True, nom_de.get(code, ""), date_de.get(l["page"], ""))
            if nature == "patient" and l["verdict"] == "sans_recu":
                l["remarques"].append("patient trouvé par son numéro, sans reçu de caisse")
            if ecrit != numero:
                l["remarques"].insert(0, f"n° {'complété' if numero.endswith(ecrit) else 'corrigé'} {raison} (lu : {ecrit})")
                if l["verdict"] == "trouve":
                    l["verdict"] = "a_verifier"
        return len(recus)

    async def _recherche(ident: str, client: str, auteur: str) -> None:
        """Arrière-plan : identifier chaque numéro (dossier ou patient, complété au besoin) par le nom, puis les reçus."""
        debut = time.monotonic()
        doc = await col.find_one({"id": ident}, {"_id": 0})
        toutes = doc.get("lignes") or []
        lignes = [l for l in toutes if not l.get("verrou")]    # lot 618 : une ligne verrouillée n'est jamais relue ni modifiée
        await _tracer(ident, etape="recherche", etat="en_cours", client=client, lignes=len(toutes))
        anciens = {l["id"]: l["reference"] for l in lignes if l.get("reference")}
        avant_relecture = [dict(l) for l in lignes]
        for l in lignes:                                       # lot 614 : on compare toujours avec le nom LU sur la page
            l["patient"] = l.setdefault("patient_lu", l.get("patient") or "")
            l.pop("numero_type", None)
        try:
            await _avancer(ident, 55, "Recherche des patients dans la base")
            a_dossier = [l for l in lignes if l.get("dossier") and not l.get("reference_lue")]
            depart = P.numero_depart(doc.get("depart"))
            deduit = depart or P.depart_deduit([l["dossier"] for l in toutes if l.get("dossier") and not l.get("reference_lue")])
            candidats = {l["id"]: P.candidats_numero(l["dossier"], depart, deduit) for l in a_dossier}
            refs = [l["reference_lue"] for l in lignes if l.get("reference_lue")]
            (code_de, nom_de), l_refs = await asyncio.gather(
                _lire_identites(client, [n for v in candidats.values() for n in v], auteur),
                _par_paquets(client, refs, P.sql_recus_par_reference, auteur))
            date_de = {p["page"]: p.get("date") or "" for p in doc.get("pages") or []}
            choisis = {}
            for l in a_dossier:
                essais = [(n, nature) for n in candidats[l["id"]] for nature in ("patient", "dossier")]
                concorde = lambda n, nature: P.meme_identite(l["patient"], nom_de.get(n if nature == "patient" else code_de.get(n, ""), ""))
                # Lot 614 : un numéro complet qui existe dans « Patient » est retenu tel quel, quel que soit le nom lu
                entier = l["dossier"] in nom_de and len(l["dossier"]) >= len(deduit)
                bon = (l["dossier"], "patient") if entier else next((e for e in essais if concorde(*e)), None)
                if not bon and l["dossier"] in nom_de:             # nom illisible ou d'un seul mot : le n° de patient écrit
                    bon = (l["dossier"], "patient")
                elif not bon and l["dossier"] in code_de:
                    bon = (l["dossier"], "dossier")
                if bon:
                    choisis[l["id"]] = bon
            await _avancer(ident, 70, "Recherche des reçus")
            nb_recus = await _rapprocher_choisis(client, a_dossier, choisis, code_de, nom_de, date_de, auteur,
                                                 "avec le numéro de départ" if depart else "d'après les autres lignes")
            par_ref = [P.recu_de(x) for x in l_refs]
            for l in lignes:
                if l.get("reference_lue"):
                    P.rapprocher(l, par_ref, True, "", date_de.get(l["page"], ""))
                elif l["id"] not in choisis:
                    P.rapprocher(l, [], False, "", date_de.get(l["page"], ""))
            await _avancer(ident, 85, "Vérification des numéros douteux")
            await _corriger_par_identite(client, lignes, date_de, auteur)
            for l in lignes:                                   # lot 611 : le choix fait à la main survit à une relecture
                deja = next((r for r in l.get("recus") or [] if r["reference"] == anciens.get(l["id"])), None)
                if l.get("verdict") == "plusieurs" and deja:
                    P.choisir(deja, l)
                    l["verdict"] = "trouve"
            for l in lignes:                                   # lot 614 : nom repris du fichier « Patient »
                P.reprendre_identite(l, date_de.get(l["page"], ""))
            champs = ("patient", "numero", "reference") if doc.get("cherche_le") else ("patient", "numero")
            await _historiser(ident, auteur, "Relecture Biolog", P.differences(avant_relecture, lignes, champs))
            diagnostic = None
            if a_dossier and not nb_recus and not any(l.get("reference") for l in toutes):
                try:
                    exemples = await interroger_(client, P.SQL_EXEMPLES_RECUS, auteur)
                except Exception as e:  # noqa: BLE001
                    exemples = str(e)[:200]
                diagnostic = {"dossiers_lus": len(code_de), "patients_lus": len(nom_de), "exemples_recus": exemples}
            await col.update_one({"id": ident}, {"$set": {"etat": "pret", "erreur": "", "lignes": toutes, "cherche_le": _maintenant().isoformat(),
                                                          "diagnostic": diagnostic, "avancement": 100, "etape": "Terminé"}})
            trouves = sum(1 for l in toutes if l.get("reference"))
            await _duree(ident, debut, etat="termine", trouves=trouves, motif="" if trouves else "Aucun reçu retrouvé")
        except Exception as e:  # noqa: BLE001
            logger.warning("[pointage-consultations] recherche interrompue : %s", e)
            erreur = f"Recherche interrompue : {str(e)[:300]}"
            await col.update_one({"id": ident}, {"$set": {"etat": "pret", "erreur": erreur, "avancement": 100, "etape": "Interrompu"}})
            await _duree(ident, debut, etat="erreur", motif=erreur)

    async def _lire_doc(ident: str) -> dict:
        doc = await col.find_one({"id": ident}, {"_id": 0})
        if not doc:
            raise HTTPException(status_code=404, detail="Lecture introuvable")
        if doc.get("etat") in ("lecture", "recherche") and _maintenant() - datetime.fromisoformat(doc["travail_le"]) > TRAVAIL_MAX:
            doc.update(etat="pret" if doc.get("lignes") else "echec", erreur="Travail interrompu (serveur redémarré) : relancez.")
            await col.update_one({"id": ident}, {"$set": {"etat": doc["etat"], "erreur": doc["erreur"]}})
        return doc

    def _page_close(doc: dict, page: int) -> bool:
        return any(p.get("close") for p in doc.get("pages") or [] if p["page"] == page)

    def _non_verrouillee(ligne: Optional[dict]) -> None:
        if ligne and ligne.get("verrou"):
            raise HTTPException(status_code=409, detail="Ligne verrouillée : déverrouillez-la d'abord.")

    def _libre(doc: dict) -> None:
        if doc.get("etat") in ("lecture", "recherche"):
            raise HTTPException(status_code=409, detail="Un travail est déjà en cours sur cette lecture : patientez.")

    INTERNE_POINTAGES.update(photos=_photos_de, lecture=_lecture, recherche=_recherche, lancer=_lancer, tracer=_tracer, notifier=_notifier)

    async def _puis_prevenir(travail, ident: str) -> None:
        await travail
        await _prevenir_admin(ident)

    # ---- Lot 611 : un seul PDF par client et par période, après relecture de tous les envois concernés -----------------
    globaux = db.pointage_globaux

    async def _envois_de_la_periode(client: str, du: str, au: str) -> List[dict]:
        docs = await col.find({"client": client}, {"_id": 0}).sort("cree_le", 1).to_list(2000)
        return [d for d in docs if P.regrouper_periode([d], du, au)[0]]

    async def _relire(ident: str, client: str, du: str, au: str, ids: List[str], auteur: str) -> None:
        """Arrière-plan : relit chaque envoi (2 à la fois) ; un envoi non relu arrête tout : jamais de PDF avec des données périmées."""
        porte, faits, echecs = asyncio.Semaphore(2), 0, []

        async def un(envoi: str) -> None:
            nonlocal faits
            async with porte:
                await col.update_one({"id": envoi}, {"$set": {"etat": "recherche", "erreur": "", "travail_le": _maintenant().isoformat()}})
                await _recherche(envoi, client, auteur)
                d = await col.find_one({"id": envoi}, {"_id": 0, "erreur": 1}) or {}
                if d.get("erreur"):
                    echecs.append(d["erreur"])
            faits += 1
            await globaux.update_one({"id": ident}, {"$set": {"avancement": round(100 * faits / len(ids)), "etape": f"Envois relus : {faits} / {len(ids)}"}})

        try:
            await asyncio.gather(*[un(i) for i in ids])
            if echecs:
                raise RuntimeError(f"{len(echecs)} envoi(s) sur {len(ids)} non relu(s). {echecs[0]}")
            lignes, ecartees, _ = P.regrouper_periode(await _envois_de_la_periode(client, du, au), du, au)
            bilan = f"{len(lignes)} ligne(s), {sum(1 for l in lignes if l.get('reference'))} pièce(s) retrouvée(s)" + (f", {len(ecartees)} doublon(s) écarté(s)" if ecartees else "")
            await globaux.update_one({"id": ident}, {"$set": {"etat": "pret", "bilan": bilan, "avancement": 100, "etape": "Terminé"}})
        except Exception as e:  # noqa: BLE001
            logger.warning("[pointage-consultations] PDF de période : %s", e)
            await globaux.update_one({"id": ident}, {"$set": {"etat": "echec", "erreur": str(e)[:400]}})

    async def _global(ident: str) -> dict:
        g = await globaux.find_one({"id": ident}, {"_id": 0})
        if not g:
            raise HTTPException(status_code=404, detail="Demande introuvable")
        if g["etat"] == "recherche" and _maintenant() - datetime.fromisoformat(g["cree_le"]) > TRAVAIL_MAX * 2:
            g.update(etat="echec", erreur="Travail interrompu (serveur redémarré) : relancez.")
        return g

    @api.post("/admin/pointage-globaux", tags=["Pointages des consultations"], status_code=201)
    async def preparer_periode(corps: CorpsPeriode, user: dict = Depends(_admin)):
        from routes.loois_sql_distant import code_client
        client = code_client(corps.client)
        if not client or corps.au < corps.du:
            raise HTTPException(status_code=422, detail="Client ou période invalide.")
        docs = await _envois_de_la_periode(client, corps.du, corps.au)
        if not docs:
            raise HTTPException(status_code=404, detail=f"Aucun envoi de {client} avec des consultations sur cette période.")
        for d in docs:
            _libre(await _lire_doc(d["id"]))
        g = {"id": uuid.uuid4().hex[:16], "client": client, "du": corps.du, "au": corps.au, "cree_le": _maintenant().isoformat(), "etat": "recherche",
             "avancement": 0, "etape": "Relecture des reçus", "erreur": "", "bilan": "", "lectures": len(docs), "cree_par": user.get("email") or ""}
        await globaux.insert_one(dict(g))
        _lancer(_relire(g["id"], client, corps.du, corps.au, [d["id"] for d in docs], f"Pointages {user.get('email') or ''}"[:120]))
        return g

    @api.get("/admin/pointage-globaux/{ident}", tags=["Pointages des consultations"])
    async def etat_periode(ident: str, _: dict = Depends(_admin)):
        return await _global(ident)

    @api.get("/admin/pointage-globaux/{ident}/pdf", tags=["Pointages des consultations"])
    async def pdf_periode(ident: str, _: dict = Depends(_admin)):
        g = await _global(ident)
        if g["etat"] != "pret":
            raise HTTPException(status_code=409, detail="Le PDF n'est pas prêt.")
        lignes, ecartees, pages = P.regrouper_periode(await _envois_de_la_periode(g["client"], g["du"], g["au"]), g["du"], g["au"])
        jj = lambda d: "/".join(reversed(d.split("-")))
        photos = await _photos_de([p.get("photo") for p in pages])
        octets = P.construire_pdf({"client": g["client"], "lignes": lignes, "pages": pages}, _maintenant().strftime("%d/%m/%Y %H:%M"), photos=photos,
                                  periode=f"du {jj(g['du'])} au {jj(g['au'])}", ecartees=ecartees)
        return Response(content=octets, media_type="application/pdf", headers={
            "Content-Disposition": f'attachment; filename="pointages-{g["client"]}-{g["du"]}-au-{g["au"]}.pdf"', "Cache-Control": "no-store"})

    @api.get("/admin/pointage-traitements", tags=["Pointages des consultations"])
    async def traitements(_: dict = Depends(_admin)):
        return {"traitements": await historique.find({}, {"_id": 0}).sort("le", -1).to_list(500)}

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
    async def deposer(photos: List[UploadFile] = File(...), depart: str = Form(""), user: dict = Depends(_admin)):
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
                              "etat": "lecture", "client": "", "pages": [], "lignes": [], "erreur": "", "depart": P.numero_depart(depart),
                              "avancement": 0, "etape": "Photos reçues", "notifier": user.get("phone") or ""})
        await _tracer(ident, origine="admin", numero="", client="", photos=len(pretes), etat="en_cours")
        _lancer(_puis_prevenir(_lecture(ident, pretes), ident))
        return {"id": ident}

    @api.get("/admin/pointage-consultations/{ident}", tags=["Pointages des consultations"])
    async def detail(ident: str, _: dict = Depends(_admin)):
        return await _lire_doc(ident)

    @api.put("/admin/pointage-consultations/{ident}/lignes", tags=["Pointages des consultations"])
    async def enregistrer(ident: str, corps: CorpsLignes, user: dict = Depends(_admin)):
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
            if a and a.get("verrou"):                            # lot 618 : verrouillée = gardée telle quelle
                nouvelles.append({**a, "ordre": ordre})
                continue
            if _page_close(doc, l["page"]):
                raise HTTPException(status_code=409, detail=f"La page {l['page']} est clôturée.")
            if a and all(a.get(k) == l.get(k) for k in ("patient", "dossier", "reference_lue", "montant")):
                l = {**a, "ordre": ordre}
            elif a and a.get("patient_lu") and a.get("patient") == l.get("patient"):
                l["patient_lu"] = a["patient_lu"]                # lot 614 : numéro corrigé, le nom lu sur la page est gardé
            nouvelles.append(l)
        gardees = {l["id"] for l in nouvelles}                    # une ligne verrouillée ne se retire pas non plus
        nouvelles += [a for a in anciennes.values() if a.get("verrou") and a["id"] not in gardees]
        await col.update_one({"id": ident}, {"$set": {"lignes": nouvelles}})
        await _historiser(ident, user.get("email") or user.get("id") or "", "Correction", P.differences(list(anciennes.values()), nouvelles))
        return await _lire_doc(ident)

    @api.put("/admin/pointage-consultations/{ident}/pages/{page}", tags=["Pointages des consultations"])
    async def modifier_page(ident: str, page: int, corps: CorpsPage, user: dict = Depends(_admin)):
        """Lot 615 — date et médecin d'une page : corrigeables, avec trace de l'ancienne valeur."""
        doc = await _lire_doc(ident)
        _libre(doc)
        pages = doc.get("pages") or []
        cible = next((p for p in pages if p["page"] == page), None)
        if not cible:
            raise HTTPException(status_code=404, detail="Page introuvable.")
        if cible.get("close"):
            raise HTTPException(status_code=409, detail="Page clôturée : rouvrez-la d'abord.")
        date = P.date_iso(corps.date)
        if corps.date and not date:
            raise HTTPException(status_code=422, detail="Date invalide.")
        neuf = {"date": date, "medecin": " ".join(corps.medecin.split()).upper()}
        details = [{"repere": f"page {page}", "champ": libelle, "avant": cible.get(c) or "", "apres": neuf[c]}
                   for c, libelle in (("date", "Date de la page"), ("medecin", "Médecin")) if (cible.get(c) or "") != neuf[c]]
        cible.update(neuf)
        await col.update_one({"id": ident}, {"$set": {"pages": pages}})
        await _historiser(ident, user.get("email") or user.get("id") or "", "Correction de page", details)
        return await _lire_doc(ident)

    # ---- Lot 616 : recherche du patient pendant la correction d'une ligne -----------------------------------------
    async def _chez_le_client(client: str, sql: str, auteur: str) -> List[List[Any]]:
        try:
            return await asyncio.wait_for(interroger_(client, sql, auteur), 60)
        except (RuntimeError, OverflowError) as e:
            raise HTTPException(status_code=502, detail=str(e)) from e
        except asyncio.TimeoutError as e:
            raise HTTPException(status_code=504, detail="Aucune machine du client n'a répondu à temps.") from e

    def _client_valide(saisi: str) -> str:
        from routes.loois_sql_distant import code_client
        client = code_client(saisi)
        if not client:
            raise HTTPException(status_code=422, detail="Choisissez d'abord le client.")
        return client

    @api.post("/admin/pointage-consultations/patients", tags=["Pointages des consultations"])
    async def chercher_par_nom(corps: CorpsNom, user: dict = Depends(_admin)):
        """Patients dont le nom ressemble à celui saisi (fichier « Patient » du client, lecture seule)."""
        client, debuts = _client_valide(corps.client), P.debuts_de_mots(corps.nom)
        if not debuts:
            raise HTTPException(status_code=422, detail="Nom trop court.")
        auteur = f"Pointages {user.get('email') or ''}"[:120]
        lignes = await _chez_le_client(client, P.sql_patients_par_nom(debuts), auteur)
        if not lignes and len(debuts) > 1:                 # un mot est peut-être faux : on essaie le premier seul
            lignes = await _chez_le_client(client, P.sql_patients_par_nom(debuts[:1]), auteur)
        return {"patients": P.classer_patients(corps.nom, lignes)}

    @api.post("/admin/pointage-consultations/{ident}/lignes/{ligne_id}/patient", tags=["Pointages des consultations"])
    async def appliquer_patient(ident: str, ligne_id: str, corps: CorpsPatient, user: dict = Depends(_admin)):
        """Le numéro donne l'identité (fichier « Patient ») puis les reçus de la ligne sont rapprochés et la ligne enregistrée."""
        client = _client_valide(corps.client)
        numero = "".join(corps.numero.split())
        if not numero.isdigit() or not 0 < int(numero) < 2_000_000_000:
            raise HTTPException(status_code=422, detail="Numéro de patient : chiffres seulement.")
        doc = await _lire_doc(ident)
        _libre(doc)
        lignes = doc.get("lignes") or []
        ligne = next((l for l in lignes if l["id"] == ligne_id), None)
        if not ligne:
            raise HTTPException(status_code=404, detail="Ligne introuvable : enregistrez d'abord.")
        _non_verrouillee(ligne)
        avant = dict(ligne)
        auteur = f"Pointages {user.get('email') or ''}"[:120]
        patients, recus = await asyncio.gather(_chez_le_client(client, P.sql_patients([numero]), auteur),
                                               _chez_le_client(client, P.sql_recus_des_patients([numero]), auteur))
        nom = next((f"{x[1]} {x[2]}".strip().upper() for x in patients if str(x[0]).strip() == numero), "")
        if not nom:
            raise HTTPException(status_code=404, detail=f"Aucun patient n° {numero} chez {client}.")
        ligne.setdefault("patient_lu", ligne.get("patient") or "")
        ligne.update(patient=nom, dossier=numero, reference_lue="", numero_type="patient", montant=P.nombre(corps.montant))
        date_page = next((p.get("date") or "" for p in doc.get("pages") or [] if p["page"] == ligne.get("page")), "")
        P.rapprocher(ligne, [r for r in (P.recu_de(x) for x in recus) if r["matricule"] == numero], True, nom, date_page)
        await col.update_one({"id": ident}, {"$set": {"lignes": lignes, "client": client}})
        await _historiser(ident, user.get("email") or user.get("id") or "", "Recherche du patient", P.differences([avant], [ligne], ("patient", "numero", "montant", "reference")))
        return ligne

    @api.post("/admin/pointage-consultations/{ident}/pages/{page}/photo", tags=["Pointages des consultations"])
    async def joindre_photo(ident: str, page: int, photo: UploadFile = File(...), user: dict = Depends(_admin)):
        """Page lue avant l'archivage : on lui joint sa photo. Une preuve déjà présente n'est jamais remplacée."""
        doc = await _lire_doc(ident)
        _libre(doc)
        pages = doc.get("pages") or []
        cible = next((p for p in pages if p["page"] == page), None)
        if not cible:
            raise HTTPException(status_code=404, detail="Page introuvable.")
        if cible.get("close"):
            raise HTTPException(status_code=409, detail="Page clôturée : rouvrez-la d'abord.")
        if cible.get("photo"):
            raise HTTPException(status_code=409, detail="Cette page a déjà sa photo.")
        octets = await photo.read()
        if len(octets) > P.MAX_OCTETS_PHOTO:
            raise HTTPException(status_code=413, detail="La photo dépasse 12 Mo.")
        try:
            b64 = await asyncio.to_thread(preparer_photo, octets)
        except ValueError as e:
            raise HTTPException(status_code=422, detail=f"Photo refusée : {e}.") from e
        cible["photo"] = await _archiver(ident, page, b64)
        await col.update_one({"id": ident}, {"$set": {"pages": pages}})
        await _historiser(ident, user.get("email") or user.get("id") or "", "Photo jointe", [{"repere": f"page {page}", "champ": "Photo", "avant": "", "apres": cible["photo"]}])
        return await _lire_doc(ident)

    @api.get("/admin/pointage-consultations/{ident}/historique", tags=["Pointages des consultations"])
    async def historique_modifications(ident: str, _: dict = Depends(_admin)):
        return {"modifications": await modifications.find({"envoi": ident}, {"_id": 0}).sort("le", -1).to_list(500)}

    @api.get("/admin/pointage-consultations/{ident}/photos", tags=["Pointages des consultations"])
    async def lister_photos(ident: str, _: dict = Depends(_admin)):
        return {"photos": await preuves.find({"envoi": ident}, {"_id": 0, "octets": 0}).sort("page", 1).to_list(100)}

    @api.get("/admin/pointage-photos/{ref}", tags=["Pointages des consultations"])
    async def voir_photo(ref: str, _: dict = Depends(_admin)):
        photo = await preuves.find_one({"ref": ref}, {"_id": 0, "octets": 1})
        if not photo:
            raise HTTPException(status_code=404, detail="Photo introuvable")
        return Response(content=bytes(photo["octets"]), media_type="image/jpeg", headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})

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
        await col.update_one({"id": ident}, {"$set": {"etat": "recherche", "client": client, "erreur": "", "travail_le": _maintenant().isoformat(),
                                                      "depart": P.numero_depart(corps.depart), "avancement": 50, "etape": "Recherche demandée",
                                                      "notifier": user.get("phone") or ""}})
        _lancer(_puis_prevenir(_recherche(ident, client, f"Pointages {user.get('email') or user.get('id') or ''}"[:120]), ident))
        return {"etat": "recherche"}

    @api.put("/admin/pointage-consultations/{ident}/lignes/{ligne_id}/recu", tags=["Pointages des consultations"])
    async def choisir_recu(ident: str, ligne_id: str, corps: CorpsChoix, user: dict = Depends(_admin)):
        """L'administrateur tranche quand plusieurs reçus conviennent (seulement un reçu réellement trouvé)."""
        doc = await _lire_doc(ident)
        _libre(doc)
        lignes = doc.get("lignes") or []
        ligne = next((l for l in lignes if l["id"] == ligne_id), None)
        _non_verrouillee(ligne)
        ancien = (ligne or {}).get("reference") or ""
        recu = next((r for r in (ligne or {}).get("recus") or [] if r["reference"] == corps.reference), None)
        if not recu:
            raise HTTPException(status_code=404, detail="Reçu introuvable pour cette ligne.")
        P.choisir(recu, ligne)
        ligne["verdict"] = "trouve"
        await col.update_one({"id": ident}, {"$set": {"lignes": lignes}})
        await _historiser(ident, user.get("email") or user.get("id") or "", "Choix du reçu",
                          [{"repere": f"page {ligne.get('page')} · {ligne.get('patient') or ''}", "champ": "Reçu ou facture", "avant": ancien, "apres": corps.reference}])
        return ligne

    # ---- Lot 618 : verrouillage des lignes et clôture des pages ----------------------------------------------------
    @api.put("/admin/pointage-consultations/{ident}/verrous", tags=["Pointages des consultations"])
    async def verrouiller(ident: str, corps: CorpsVerrous, user: dict = Depends(_admin)):
        doc = await _lire_doc(ident)
        _libre(doc)
        lignes, voulues, par = doc.get("lignes") or [], set(corps.ids), user.get("email") or user.get("id") or ""
        changees = [l for l in lignes if l["id"] in voulues and bool(l.get("verrou")) != corps.verrouiller]
        closes = sorted({l["page"] for l in changees if _page_close(doc, l["page"])})
        if closes:
            raise HTTPException(status_code=409, detail=f"Page {closes[0]} clôturée : rouvrez-la d'abord.")
        for l in changees:
            if corps.verrouiller:
                l["verrou"] = {"par": par, "le": _maintenant().isoformat()}
            else:
                l.pop("verrou", None)
        await col.update_one({"id": ident}, {"$set": {"lignes": lignes}})
        await _historiser(ident, par, "Verrouillage" if corps.verrouiller else "Déverrouillage",
                          [{"repere": f"page {l['page']} · {l.get('patient') or ''}", "champ": "Verrou",
                            "avant": "" if corps.verrouiller else "verrouillée", "apres": "verrouillée" if corps.verrouiller else ""} for l in changees])
        return await _lire_doc(ident)

    @api.put("/admin/pointage-consultations/{ident}/pages/{page}/cloture", tags=["Pointages des consultations"])
    async def cloturer_page(ident: str, page: int, corps: CorpsCloture, user: dict = Depends(_admin)):
        """Clôture : seulement quand toutes les lignes de la page sont verrouillées. La réouverture est possible et tracée."""
        doc = await _lire_doc(ident)
        _libre(doc)
        pages = doc.get("pages") or []
        cible = next((p for p in pages if p["page"] == page), None)
        if not cible:
            raise HTTPException(status_code=404, detail="Page introuvable.")
        de_la_page = [l for l in doc.get("lignes") or [] if l["page"] == page]
        if corps.cloturer and (not de_la_page or not all(l.get("verrou") for l in de_la_page)):
            raise HTTPException(status_code=409, detail="Verrouillez d'abord toutes les lignes de la page.")
        if bool(cible.get("close")) == corps.cloturer:
            return doc
        par = user.get("email") or user.get("id") or ""
        if corps.cloturer:
            cible["close"] = {"par": par, "le": _maintenant().isoformat()}
        else:
            cible.pop("close", None)
        await col.update_one({"id": ident}, {"$set": {"pages": pages}})
        await _historiser(ident, par, "Clôture de page" if corps.cloturer else "Réouverture de page",
                          [{"repere": f"page {page}", "champ": "État", "avant": "ouverte" if corps.cloturer else "clôturée",
                            "apres": "clôturée" if corps.cloturer else "ouverte"}])
        return await _lire_doc(ident)

    @api.delete("/admin/pointage-consultations/{ident}", tags=["Pointages des consultations"])
    async def supprimer(ident: str, user: dict = Depends(_admin)):
        ancienne = await col.find_one({"id": ident}, {"_id": 0, "lignes": 1, "pages": 1})
        if any(p.get("close") for p in (ancienne or {}).get("pages") or []):
            raise HTTPException(status_code=409, detail="Une page est clôturée : cette lecture ne se supprime plus sans la rouvrir.")
        r = await col.delete_one({"id": ident})
        if not r.deleted_count:
            raise HTTPException(status_code=404, detail="Lecture introuvable")
        # Lot 615 : la suppression est tracée ; les photos (preuves) et l'historique sont conservés
        await _historiser(ident, user.get("email") or user.get("id") or "", "Suppression",
                          [{"repere": "lecture", "champ": "Lecture", "avant": f"{len((ancienne or {}).get('lignes') or [])} ligne(s)", "apres": "supprimée"}])
        return {"ok": True}
