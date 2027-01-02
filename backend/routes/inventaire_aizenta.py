"""routes/inventaire_aizenta.py — lot 743 : envoyer le pointage dans Aizenta par le service Loois de la pharmacie.

Trois temps : COMPARER (lecture seule, garde les anciennes valeurs) → ESSAYER 5 lignes → ENVOYER TOUT. Une requête à la fois, par la file
« SQL à distance ». Une ligne sans réponse ou refusée n'est jamais rejouée dans le même envoi ; « Comparer » repart de ce qu'Aizenta contient.
Écriture réservée au super-administrateur (écran, ou WhatsApp avec deux « OUI »)."""
from __future__ import annotations

import asyncio
import json
import logging
import re
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List

from fastapi import Depends, HTTPException, Response
from pydantic import BaseModel, Field

import inventaire_aizenta as A
import inventaire_questions as Q
from routes.liluvine_partage import est_admin

logger = logging.getLogger(__name__)
TAG = "Inventaire par WhatsApp"
ATTENTE_S = 90            # une requête sans réponse au bout de ce délai arrête l'envoi
ECHECS_MAX = 3            # échecs d'affilée avant l'arrêt
COMPARAISON_VALIDE = timedelta(minutes=30)
ESSAI_LIGNES = 5
COPIES_MAX = 10            # comparaisons sauvegardées par inventaire
TAILLE_PAQUET = 100        # lot 747 : lignes envoyées d'un coup au service Loois
COMMANDE = re.compile(r"^\s*envoy(er|ez)?\s+(l['’ ]\s*)?inventaire\s*[.!]?\s*$", re.IGNORECASE)


class Demande(BaseModel):
    client: str = Field(default="", max_length=20)      # code de la base Loois (ex. WDD)
    numero: str = Field(default="", max_length=6)       # numéro d'inventaire d'Aizenta, deviné s'il est vide
    peremptions: bool = False


class Envoi(BaseModel):
    essai: bool = False
    confirmation: str = ""                              # doit valoir « ECRIRE »


def setup_inventaire_aizenta_routes(*, db, api, get_current_user, interne: Dict[str, Any], loois: Dict[str, Any],
                                    est_super_admin, attente_s: float = ATTENTE_S, pause_s: float = 0.4) -> None:
    envois = db.inventaire_wa_envois            # une fiche par inventaire : plan, avancement, anciennes valeurs
    campagnes = db.inventaire_wa
    sauvegardes = db.inventaire_wa_sauvegardes  # lot 745 : JSON initial, JSON à comparer et contenu d'Aizenta, à chaque comparaison
    taches: Dict[str, asyncio.Task] = {}
    propositions: Dict[str, Dict[str, Any]] = {}   # WhatsApp : étape des « OUI » par numéro

    def _maintenant() -> str:
        return datetime.now(timezone.utc).isoformat()

    def _admin(user: dict) -> None:
        if not est_admin(user):
            raise HTTPException(status_code=403, detail="Réservé à l'administrateur")

    async def _requete(client: str, sql: str, auteur: str, paquet: Any = None) -> Dict[str, Any]:
        """Dépose une requête dans la file et attend la réponse de la machine de la pharmacie."""
        corps = {"client": client, "sql": sql, "application": "aizenta", "ephemere": True}
        vue = await loois["creer"](corps, "serveur", auteur, sans_quota=True, **({"paquet": paquet} if paquet else {}))
        limite = time.monotonic() + attente_s * (4 if paquet else 1)     # un paquet a droit à plus de temps
        while time.monotonic() < limite:
            await asyncio.sleep(pause_s)
            vue = await loois["detail"](vue["id"])
            if vue.get("etat") not in ("attente", "prise"):
                if vue.get("etat") != "terminee":
                    raise RuntimeError(str(vue.get("message") or f"requête {vue.get('etat')}")[-300:])
                return vue
        raise RuntimeError("La pharmacie ne répond pas (ordinateur éteint, sans Internet ou service Loois arrêté).")

    async def _fiche(cid: str) -> dict:
        return (await envois.find_one({"_id": cid})) or {"_id": cid}

    async def _noter(cid: str, **champs: Any) -> None:
        await envois.update_one({"_id": cid}, {"$set": champs}, upsert=True)

    async def _exiger_ouvert(client: str, numero: str, auteur: str) -> None:
        """Lot 748 — règle du propriétaire : écriture possible seulement si Inventory.Clôturé = 0 pour ce numéro."""
        vue = await _requete(client, A.sql_cloture(numero), auteur)
        if not A.est_ouvert(vue.get("lignes") or []):
            raise RuntimeError(f"Inventaire {numero} clôturé (ou absent de la table Inventory) dans Aizenta : aucune écriture possible.")

    async def _comparer(cid: str, d: Demande) -> None:
        """Lecture seule : retrouve l'inventaire dans Aizenta, le lit en entier et prépare le plan d'écriture."""
        c = await campagnes.find_one({"id": cid})
        resultat = await interne["assembler"](c)
        lignes = A.comptees(json.loads(resultat["json"].decode("utf-8-sig")), resultat["restants"])
        if not lignes:
            raise RuntimeError("Aucune ligne comptée pour l'instant.")
        client = (d.client or (c.get("client") or {}).get("code") or "").strip().upper()
        if not client:
            raise RuntimeError("Indiquez le code de la base Loois de la pharmacie (ex. WDD).")
        # Lot 745 — AVANT de comparer : le JSON initial et le JSON à comparer sont sauvegardés (téléchargeables même si la lecture échoue)
        sauvegarde = uuid.uuid4().hex
        await sauvegardes.insert_one({"_id": sauvegarde, "campagne": cid, "le": _maintenant(), "fichier": c.get("fichier") or "inventaire.json",
                                      "initial": bytes(c["json"]), "complet": resultat["json"]})
        anciennes_copies = await sauvegardes.find({"campagne": cid}, {"_id": 1}).sort("le", -1).skip(COPIES_MAX).to_list(100)
        for copie in anciennes_copies:
            await sauvegardes.delete_one({"_id": copie["_id"]})
        numero = A.numero_propre(d.numero)
        if not numero:
            essai = lignes[0]
            vue = await _requete(client, A.sql_chercher_numero(essai.get("Code_Produit") or ""), "Inventaire (comparaison)")
            trouves = A.choisir_numero(vue.get("lignes") or [], int(essai["Chrono"]), c["nom"])
            if len(trouves) != 1:
                raise RuntimeError("Numéro d'inventaire à préciser. Trouvés dans Aizenta : " + (", ".join(trouves[:15]) or "aucun") + ".")
            numero = A.numero_propre(trouves[0])
        await _exiger_ouvert(client, numero, "Inventaire (comparaison)")
        aizenta: List[List[str]] = []
        while True:
            vue = await _requete(client, A.sql_lire(numero, len(aizenta)), "Inventaire (comparaison)")
            page = vue.get("lignes") or []
            aizenta += page
            await _noter(cid, message=f"Lecture d'Aizenta : {len(aizenta)} lignes…", fait=len(aizenta), total=c.get("lignes") or 0)
            # Une page tronquée par la taille est reprise à la suite ; une page complète est peut-être suivie d'autres
            if not page or (len(page) < A.PAGE and not vue.get("tronque")):
                break
        if not aizenta:
            raise RuntimeError(f"Inventaire {numero} vide ou absent dans Aizenta.")
        await sauvegardes.update_one({"_id": sauvegarde}, {"$set": {"aizenta": A.en_csv(aizenta), "numero": numero}})
        fiche = await _fiche(cid)
        plan = A.planifier(lignes, aizenta, fiche.get("envoyees") or {}, d.peremptions, resultat.get("corrections"))
        await _noter(cid, client=client, numero=numero, plan=plan, comptees=len(lignes), lues=len(aizenta), compare_le=_maintenant(),
                     peremptions=d.peremptions, exemple_peremption=A.exemple_peremption(aizenta),
                     message=A.resume(plan, numero, len(lignes)), faites=0, echecs=[])

    async def _ecrire(cid: str, essai: bool, auteur: str) -> None:
        """Écrit les lignes du plan une par une ; s'arrête sur une absence de réponse ou trois échecs d'affilée."""
        fiche = await _fiche(cid)
        lignes = fiche["plan"]["a_ecrire"]
        lignes = lignes[:ESSAI_LIGNES] if essai else lignes
        faites, echecs, suite = 0, [], 0
        await _noter(cid, operation="envoi", fait=0, total=len(lignes), debut=_maintenant())
        await _exiger_ouvert(fiche["client"], fiche["numero"], auteur)
        # Lot 747 — service Loois à jour : les lignes partent par paquets, le service renvoie le journal des erreurs
        if loois.get("paquets") and loois["paquets"](fiche["client"]):
            await _ecrire_par_paquets(cid, fiche, lignes, essai, auteur)
            return
        for rang, ligne in enumerate(lignes):
            if rang and rang % TAILLE_PAQUET == 0:
                await _exiger_ouvert(fiche["client"], fiche["numero"], auteur)
            if (await _fiche(cid)).get("arret"):
                await _noter(cid, message=f"Arrêté à la demande : {faites} ligne(s) écrite(s).")
                return
            try:
                vue = await _requete(fiche["client"], A.sql_ecrire(fiche["numero"], ligne), auteur)
                if vue.get("lignes_affectees") != 1:
                    raise ValueError(f"{vue.get('lignes_affectees')} ligne(s) modifiée(s) au lieu d'une")
            except ValueError as exc:
                suite += 1
                echecs.append({"chrono": ligne["chrono"], "motif": str(exc)[:200]})
                await _noter(cid, echecs=echecs[-50:])
                if suite >= ECHECS_MAX:
                    raise RuntimeError(f"Arrêt après {suite} échecs d'affilée : {echecs[-1]['motif']}") from exc
                continue
            faites, suite = faites + 1, 0
            await _noter(cid, faites=faites, fait=faites, message=f"Écriture : {faites} / {len(lignes)}",
                         **{f"envoyees.{ligne['chrono']}.{k}": v for k, v in ligne["valeurs"].items()}, **{f"avant.{ligne['chrono']}": ligne["avant"]})
        reste = len(fiche["plan"]["a_ecrire"]) - faites
        await _noter(cid, message=f"{'Essai' if essai else 'Envoi'} terminé : {faites} ligne(s) écrite(s), {len(echecs)} échec(s)"
                                  + (f", {reste} restante(s)." if reste else "."), termine_le=_maintenant())

    async def _ecrire_par_paquets(cid: str, fiche: dict, lignes: List[dict], essai: bool, auteur: str) -> None:
        faites, echecs = 0, []
        for debut in range(0, len(lignes), TAILLE_PAQUET):
            if (await _fiche(cid)).get("arret"):
                await _noter(cid, message=f"Arrêté à la demande : {faites} ligne(s) écrite(s).")
                return
            if debut:
                await _exiger_ouvert(fiche["client"], fiche["numero"], auteur)
            paquet = lignes[debut:debut + TAILLE_PAQUET]
            instructions = [A.sql_ecrire(fiche["numero"], l) for l in paquet]
            vue = await _requete(fiche["client"], instructions[0], auteur, paquet=instructions)
            fautes = {int(e["i"]): e["message"] for e in vue.get("journal") or []}
            notes: Dict[str, Any] = {}
            for rang, ligne in enumerate(paquet):
                if rang in fautes:
                    echecs.append({"chrono": ligne["chrono"], "motif": fautes[rang]})
                else:
                    faites += 1
                    notes.update({f"envoyees.{ligne['chrono']}.{k}": v for k, v in ligne["valeurs"].items()})
                    notes[f"avant.{ligne['chrono']}"] = ligne["avant"]
            await _noter(cid, faites=faites, fait=debut + len(paquet), echecs=echecs[-50:], message=f"Écriture : {faites} / {len(lignes)}", **notes)
            if len(fautes) == len(paquet):
                raise RuntimeError(f"Arrêt : aucune ligne du paquet n'a été écrite ({echecs[-1]['motif']})")
        reste = len(fiche["plan"]["a_ecrire"]) - faites
        await _noter(cid, message=f"{'Essai' if essai else 'Envoi'} terminé : {faites} ligne(s) écrite(s), {len(echecs)} échec(s)"
                                  + (f", {reste} restante(s)." if reste else "."), termine_le=_maintenant())

    def _lancer(cid: str, travail, apres=None) -> None:
        if cid in taches and not taches[cid].done():
            raise HTTPException(status_code=409, detail="Une opération est déjà en cours pour cet inventaire.")

        async def _executer() -> None:
            try:
                await travail
            except Exception as exc:  # noqa: BLE001 — le motif est montré à l'écran
                # La fin du message (erreur HFSQL ; mots de passe déjà masqués par Loois) sert au diagnostic
                logger.warning("[inventaire-aizenta] %s : %s", type(exc).__name__, str(getattr(exc, "detail", exc))[-300:])
                await _noter(cid, message=str(getattr(exc, "detail", exc))[:400], erreur=True)
            finally:
                if apres:
                    await apres()

        taches[cid] = asyncio.create_task(_executer())

    def _pret(fiche: dict) -> bool:
        compare = fiche.get("compare_le")
        return bool(compare and not fiche.get("erreur") and datetime.fromisoformat(compare) > datetime.now(timezone.utc) - COMPARAISON_VALIDE)

    def _vue(cid: str, fiche: dict) -> dict:
        plan = fiche.get("plan") or {}
        return {"en_cours": cid in taches and not taches[cid].done(), "pret": _pret(fiche), "erreur": bool(fiche.get("erreur")),
                **{k: fiche.get(k) for k in ("client", "numero", "message", "comptees", "lues", "compare_le", "faites", "exemple_peremption", "operation", "fait", "total", "debut")},
                "a_ecrire": len(plan.get("a_ecrire") or []), "identiques": plan.get("identiques"),
                "introuvables": len(plan.get("absentes") or []) + len(plan.get("codes_differents") or []),
                "deja_saisies": (plan.get("deja_saisies") or [])[:30], "nb_deja_saisies": len(plan.get("deja_saisies") or []),
                "exemples": (plan.get("a_ecrire") or [])[:ESSAI_LIGNES], "echecs": fiche.get("echecs") or []}

    async def _campagne(cid: str) -> dict:
        c = await campagnes.find_one({"id": cid}, {"_id": 0, "id": 1, "nom": 1})
        if not c:
            raise HTTPException(status_code=404, detail="Inventaire introuvable")
        return c

    @api.get("/admin/inventaire-wa/{cid}/aizenta", tags=[TAG])
    async def etat(cid: str, user: dict = Depends(get_current_user)):
        _admin(user)
        await _campagne(cid)
        fiche, copies = await asyncio.gather(
            _fiche(cid), sauvegardes.find({"campagne": cid}, {"initial": 0, "complet": 0}).sort("le", -1).to_list(COPIES_MAX))
        liste = [{"id": x["_id"], "le": x["le"], "aizenta": bool(x.get("aizenta"))} for x in copies]
        return {**_vue(cid, fiche), "en_bloc": bool(loois.get("paquets") and loois["paquets"](fiche.get("client") or "")), "peut_ecrire": est_super_admin(user), "sauvegardes": liste}

    @api.post("/admin/inventaire-wa/{cid}/aizenta/comparer", tags=[TAG])
    async def comparer(cid: str, d: Demande, user: dict = Depends(get_current_user)):
        _admin(user)
        await _campagne(cid)
        if cid in taches and not taches[cid].done():
            raise HTTPException(status_code=409, detail="Une opération est déjà en cours pour cet inventaire.")
        await _noter(cid, erreur=False, arret=False, compare_le=None, plan=None, message="Comparaison en cours…", operation="comparaison", fait=0, total=0)
        _lancer(cid, _comparer(cid, d))
        return {"lance": True}

    @api.post("/admin/inventaire-wa/{cid}/aizenta/envoyer", tags=[TAG])
    async def envoyer(cid: str, d: Envoi, user: dict = Depends(get_current_user)):
        _admin(user)
        if not est_super_admin(user):
            raise HTTPException(status_code=403, detail="Écriture dans Aizenta réservée au super-administrateur.")
        await _campagne(cid)
        fiche = await _fiche(cid)
        if d.confirmation != "ECRIRE" or not _pret(fiche):
            raise HTTPException(status_code=409, detail="Comparez d'abord (moins de 30 minutes), puis confirmez l'écriture.")
        if cid in taches and not taches[cid].done():
            raise HTTPException(status_code=409, detail="Une opération est déjà en cours pour cet inventaire.")
        await _noter(cid, arret=False, echecs=[])
        _lancer(cid, _ecrire(cid, d.essai, f"Inventaire ({user.get('email')})"))
        return {"lance": True}

    @api.post("/admin/inventaire-wa/{cid}/aizenta/arreter", tags=[TAG])
    async def arreter(cid: str, user: dict = Depends(get_current_user)):
        _admin(user)
        await _noter(cid, arret=True)
        return {"ok": True}

    @api.get("/admin/inventaire-wa/{cid}/aizenta/anciennes-valeurs", tags=[TAG])
    async def anciennes(cid: str, user: dict = Depends(get_current_user)):
        """Copie de sécurité : ce que contenait Aizenta avant chaque ligne écrite."""
        _admin(user)
        avant = (await _fiche(cid)).get("avant") or {}
        lignes = ["N° ordre;INV Mag avant;INV Salle avant;Péremption avant"]
        lignes += [f"{k};{v['IMagasin']:g};{v['ISalle']:g};{v['IPeremption']}" for k, v in sorted(avant.items(), key=lambda x: int(x[0]))]
        return Response("\ufeff" + "\r\n".join(lignes), media_type="text/csv",
                        headers={"Content-Disposition": 'attachment; filename="aizenta.anciennes-valeurs.csv"'})

    @api.get("/admin/inventaire-wa/{cid}/aizenta/sauvegardes/{sid}/{nature}", tags=[TAG])
    async def sauvegarde_telecharger(cid: str, sid: str, nature: str, user: dict = Depends(get_current_user)):
        """Lot 745 — JSON initial, JSON à comparer, ou contenu d'Aizenta au moment de la comparaison."""
        _admin(user)
        x = await sauvegardes.find_one({"_id": sid, "campagne": cid})
        if not x or nature not in ("initial", "complet", "aizenta") or not x.get(nature):
            raise HTTPException(status_code=404, detail="Sauvegarde introuvable")
        base = re.sub(r"[^A-Za-z0-9_.-]", "_", x["fichier"].rsplit(".", 1)[0])
        quand = re.sub(r"\D", "", x["le"])[:14]
        nom = f"{base}.{quand}.{nature}." + ("csv" if nature == "aizenta" else "json")
        return Response(bytes(x[nature]), media_type="text/csv" if nature == "aizenta" else "application/json",
                        headers={"Content-Disposition": f'attachment; filename="{nom}"'})

    # ------------------------------------------------------------------------------------------------ WhatsApp : deux « OUI »
    async def _est_patron(numero: str) -> bool:
        s = await db.settings.find_one({"_id": "global"}, {"inventaire_super_admin_whatsapp": 1}) or {}
        patron = re.sub(r"\D", "", str(s.get("inventaire_super_admin_whatsapp") or ""))
        return len(patron) >= 8 and re.sub(r"\D", "", numero)[-8:] == patron[-8:]

    # ---- Lot 750 : questions « #Aizenta … » du responsable ou du super-administrateur (lecture seule)
    questions: Dict[str, List[float]] = {}
    reponses: set = set()
    listes: Dict[str, Dict[str, Any]] = {}     # lot 751 : dernière liste envoyée à chaque numéro (10 minutes)

    async def _campagnes_de(numero: str) -> List[dict]:
        """Inventaires dont ce numéro peut interroger la base : tous pour le super-administrateur, sinon ceux dont il est responsable."""
        patron = await _est_patron(numero)
        fin = re.sub(r"\D", "", numero)[-8:]
        liste = await campagnes.find({}, {"_id": 0, "pdf_cloture": 0, "plan_pages": 0}).sort("cree_le", -1).to_list(100)
        return [c for c in liste if patron or (len(fin) == 8 and str((c.get("responsable") or {}).get("numero") or "")[-8:] == fin)]

    async def _repondre(numero: str, texte: str, siennes: List[dict]) -> None:
        dire = interne["dire"]
        q = Q.analyser(texte)
        if not q:
            await dire(numero, Q.AIDE)
            return
        recentes = questions[numero] = [t for t in questions.get(numero, []) if time.monotonic() - t < 3600]
        if len(recentes) >= 60:
            await dire(numero, "Trop de questions cette heure : réessayez plus tard.")
            return
        recentes.append(time.monotonic())
        try:
            # L'inventaire demandé, sinon le plus récent où ce numéro est autorisé (pour la base à interroger)
            voulu = next((c for c in siennes if q["numero"] in [x.lstrip("0") for x in re.findall(r"\d+", c.get("nom") or "")]), None)
            c = voulu or siennes[0]
            fiche = await _fiche(c["id"])
            client = (fiche.get("client") or (c.get("client") or {}).get("code") or "").strip().upper()
            if not client:
                await dire(numero, "La base de la pharmacie n'est pas renseignée pour cet inventaire.")
                return
            inventaire = f"INV{q['numero'].zfill(3)}"
            if voulu and str(fiche.get("numero") or "").endswith(q["numero"]):
                inventaire = fiche["numero"]
            entete = await _requete(client, Q.sql_entete(inventaire), "Inventaire (question WhatsApp)")
            vue = await _requete(client, Q.sql(q["sujet"], q["terme"], inventaire), "Inventaire (question WhatsApp)")
            lignes = vue.get("lignes") or []
            feuilles = (await interne["assembler"](voulu))["feuilles"] if voulu else []
            listes[numero] = {"produits": Q.produits(q, lignes), "inventaire": inventaire, "client": client, "feuilles": feuilles,
                              "jusqua": time.monotonic() + 600}
            texte = Q.entete(inventaire, entete.get("lignes") or []) + "\n" + Q.reponse(q, inventaire, lignes, feuilles)
            await dire(numero, texte if len(texte) <= 4000 else texte[:3999] + "…")
        except Exception as exc:  # noqa: BLE001
            logger.warning("[inventaire-questions] %s : %s", type(exc).__name__, str(getattr(exc, "detail", exc))[-300:])
            await dire(numero, "La pharmacie n'a pas pu répondre : ordinateur allumé, Internet et service Loois nécessaires.")

    def _choix(numero: str, texte: str) -> Any:
        """Le numéro répondu correspond-il à un produit de la dernière liste ?"""
        liste = listes.get(re.sub(r"\D", "", numero))
        t = (texte or "").strip().rstrip(".")
        if not liste or liste["jusqua"] < time.monotonic() or not t.isdigit() or not 0 < int(t) <= len(liste["produits"]):
            return None
        return liste, liste["produits"][int(t) - 1]

    async def _fiche_produit(numero: str, liste: dict, produit: dict) -> None:
        try:
            stock = await _requete(liste["client"], Q.sql_produit(produit["code"]), "Inventaire (question WhatsApp)")
            saisies = await _requete(liste["client"], Q.sql_saisie_produit(produit["code"], liste["inventaire"]), "Inventaire (question WhatsApp)")
            await interne["dire"](numero, Q.fiche_produit(produit, liste["inventaire"], stock.get("lignes") or [], saisies.get("lignes") or [], liste["feuilles"]))
        except Exception as exc:  # noqa: BLE001
            logger.warning("[inventaire-questions] %s : %s", type(exc).__name__, str(getattr(exc, "detail", exc))[-300:])
            await interne["dire"](numero, "La pharmacie n'a pas pu répondre : ordinateur allumé, Internet et service Loois nécessaires.")

    async def _concerne_commande(numero: str, texte: str) -> bool:
        if _choix(numero, texte):
            return True
        if re.match(r"^\s*#\s*aizenta\b", texte or "", re.IGNORECASE):
            return bool(await _campagnes_de(numero))
        if not await _est_patron(numero):
            return False
        propose = propositions.get(re.sub(r"\D", "", numero))
        reponse = (texte or "").strip().lower().rstrip(" .!")
        return bool(COMMANDE.match(texte or "") or (propose and propose["jusqua"] > time.monotonic() and reponse in ("oui", "non")))

    async def _commande(numero: str, texte: str) -> bool:
        if not await _concerne_commande(numero, texte):
            return False
        numero = re.sub(r"\D", "", numero)
        dire = interne["dire"]
        choisi = _choix(numero, texte)
        if choisi:
            tache = asyncio.create_task(_fiche_produit(numero, *choisi))
            reponses.add(tache)
            tache.add_done_callback(reponses.discard)
            return True
        if re.match(r"^\s*#\s*aizenta\b", texte or "", re.IGNORECASE):
            tache = asyncio.create_task(_repondre(numero, texte, await _campagnes_de(numero)))   # en arrière-plan
            reponses.add(tache)
            tache.add_done_callback(reponses.discard)
            return True
        if COMMANDE.match(texte or ""):
            ouvertes = await campagnes.find({}, {"_id": 0, "id": 1, "nom": 1}).sort("cree_le", -1).to_list(1)
            if not ouvertes:
                await dire(numero, "Aucun inventaire à envoyer.")
                return True
            cid = ouvertes[0]["id"]
            if cid in taches and not taches[cid].done():
                await dire(numero, "Une opération est déjà en cours : patientez.")
                return True
            await _noter(cid, erreur=False, arret=False, compare_le=None, plan=None, message="Comparaison en cours…", operation="comparaison", fait=0, total=0)

            async def _proposer() -> None:
                fiche = await _fiche(cid)
                if not _pret(fiche) or not fiche["plan"]["a_ecrire"]:
                    await dire(numero, fiche.get("message") or "Rien à écrire.")
                    return
                propositions[numero] = {"cid": cid, "etape": 1, "jusqua": time.monotonic() + 900}
                await dire(numero, f"{ouvertes[0]['nom']}\n{fiche['message']}\nÉcrire dans Aizenta ? Répondez OUI ou NON (15 minutes).")

            await dire(numero, "Je compare le pointage avec Aizenta (lecture seule)…")
            _lancer(cid, _comparer(cid, Demande()), _proposer)
            return True
        p = propositions[numero]
        if texte.strip().lower().startswith("non"):
            propositions.pop(numero, None)
            await dire(numero, "Envoi annulé : rien n'a été écrit.")
            return True
        if p["etape"] == 1:
            p["etape"] = 2
            await dire(numero, "Dernière confirmation : les quantités comptées seront écrites dans Aizenta. Répondez OUI pour lancer.")
            return True
        cid = propositions.pop(numero)["cid"]
        if not _pret(await _fiche(cid)) or (cid in taches and not taches[cid].done()):
            await dire(numero, "La comparaison n'est plus valable : renvoyez « envoyer inventaire ».")
            return True

        async def _rendre_compte() -> None:
            await dire(numero, (await _fiche(cid)).get("message") or "Envoi terminé.")

        await dire(numero, "Envoi lancé. Je vous écris à la fin.")
        _lancer(cid, _ecrire(cid, False, "Inventaire (WhatsApp)"), _rendre_compte)
        return True

    interne["concerne_commande"], interne["commande"] = _concerne_commande, _commande
