# routes/consignes_liluvine.py — CONSIGNES À LILUVINE (lot 454). Règles et stockage : voir backend/consignes_liluvine.py.
#   GET    /admin/liluvine-consignes               consignes (actives et récentes)       administrateur, superviseur (élément « consignes » partagé)
#   POST   /admin/liluvine-consignes/interpreter   la phrase est comprise ET MONTRÉE, rien n'est activé
#   POST   /admin/liluvine-consignes               la personne VALIDE : la consigne devient active
#   POST   /admin/liluvine-consignes/{id}/arreter  arrêt immédiat
#   POST   /admin/liluvine-consignes/{id}/suspendre | /relancer ; PUT /admin/liluvine-consignes/{id} (modifier)   lot 515
#   GET/PUT /admin/liluvine-consignes/acces        numéros WhatsApp autorisés à donner des consignes (par client / tenant)   administrateur SEUL
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, List, Optional

from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field

import consignes_liluvine as cl
import commande_hfsql_wa as chw
import raccourcis_hfsql as rh
import consignes_masse as cm
import messages_laisses as ml
import concentration_messages as cmsg
from routes.liluvine_partage import est_admin, verifier_element


# Modèles au NIVEAU DU MODULE (FastAPI ne retrouve pas ceux déclarés dans une fonction)
class PhraseConsigne(BaseModel):
    texte: str = Field(min_length=3, max_length=cl.MAX_TEXTE)


class ValidationConsigne(BaseModel):
    texte: str = Field(default="", max_length=cl.MAX_TEXTE)
    nature: str = "reponse"
    resume: str = Field(default="", max_length=300)
    instruction: str = Field(default="", max_length=cl.MAX_TEXTE)
    debut: str = ""
    fin: str = ""
    creneau_debut: str = ""                    # blocage : heure du jour de début (« 12:00 »)
    creneau_fin: str = ""
    # lot 559 : rappel envoyé par WhatsApp (nature « rappel ») ; les jours d'envoi sont recalculés par le serveur
    rappel_numero: str = Field(default="", max_length=40)
    rappel_texte: str = Field(default="", max_length=700)
    rappel_date: str = Field(default="", max_length=10)
    rappel_jours_avant: int = Field(default=0, ge=0, le=30)
    rappel_chaque_jour: bool = False
    rappel_heure: str = Field(default="", max_length=5)
    # lot 560 : clients (tenants) auxquels la consigne s'applique ; vide = tous les clients (administrateur seul : le serveur ignore ce champ pour un superviseur)
    tenants: List[str] = Field(default_factory=list, max_length=cl.MAX_TENANTS)


class ModificationConsigne(BaseModel):
    """Champs modifiables d'une consigne ; un champ absent (None) reste tel quel."""
    instruction: Optional[str] = Field(default=None, max_length=cl.MAX_TEXTE)
    debut: Optional[str] = None
    fin: Optional[str] = None
    creneau_debut: Optional[str] = None
    creneau_fin: Optional[str] = None


class RelanceConsigne(BaseModel):
    debut: str = ""                            # vide = on garde le début actuel
    fin: str = ""                              # vide = on garde la fin actuelle (refusé si elle est dépassée)


class ApercuMasse(BaseModel):
    message: str = Field(min_length=5, max_length=1000)
    rdv_du: str = ""                           # AAAA-MM-JJ
    rdv_au: str = ""


class ConfirmationMasse(BaseModel):
    apercu_id: str = Field(min_length=4, max_length=40)
    empreinte: str = Field(min_length=8, max_length=64)       # celle de l'aperçu que la personne a VU


class ModeleMasse(BaseModel):
    nom: str = Field(default="", max_length=120)
    langue: str = Field(default="fr", max_length=10)


class SoumissionModele(BaseModel):
    nom: str = Field(default="", max_length=120)             # vide = nom par défaut (cm.MODELE_NOM)


class RaccourciHfsql(BaseModel):
    nom: str = Field(default="", max_length=80)
    sql: str = Field(default="", max_length=4100)
    zone: str = Field(default="", max_length=40)
    confirmer: bool = False


class ReglagesMessagesLaisses(BaseModel):
    agenda_actif: bool = True
    calendrier: str = Field(default="", max_length=200)


class MarqueTraite(BaseModel):
    traite: bool = True


class ConcentrationDemande(BaseModel):
    """Lot 555 : bouton « Concentration » de la barre latérale."""
    texte_reponse: str = ""
    heures: Optional[float] = None
    fin: str = ""
    portee: str = "compte"                 # « compte » (le compte de la personne), « general » (tout SAWALI) ou « clients » (sélection, administrateur seul)
    tenants: List[str] = Field(default_factory=list, max_length=cl.MAX_TENANTS)     # lot 560 : clients choisis quand portee = « clients »


class MessageConcentration(BaseModel):
    """Lot 557 : message de concentration à enregistrer."""
    texte: str = Field(default="", max_length=cmsg.MAX_TEXTE * 2)


class GenerationConcentration(BaseModel):
    """Lot 557 : brouillon (facultatif) à faire rédiger / améliorer par l'IA."""
    brouillon: str = Field(default="", max_length=cmsg.MAX_TEXTE * 2)
    heures: Optional[float] = None


class MoteurDictee(BaseModel):
    moteur: str = "navigateur"


class MarqueRappel(BaseModel):
    """Lot 632 : le contact d'un ticket d'attente a été rappelé."""
    rappele: bool = True


class ListeAcces(BaseModel):
    acces: List[Any] = Field(default_factory=list)


def setup_consignes_liluvine_routes(*, db, api, get_current_user) -> None:
    async def _autoriser(user: dict) -> None:
        """Administrateur toujours ; superviseur seulement si l'administrateur lui a partagé « Consignes à Liluvine »."""
        if est_admin(user):
            return
        if user.get("role") != "superviseur" and user.get("tracked_role") != "Superviseur":
            raise HTTPException(status_code=403, detail="Réservé à l'administrateur et au superviseur")
        await verifier_element(db, user, "consignes")

    async def _clients_valides(user: dict, demandes: List[str]) -> List[str]:
        """Lot 560 : clients (tenants) choisis pour une consigne. Administrateur seul (un superviseur garde le comportement d'avant : aucun client choisi) ;
        chaque code doit être celui d'un compte « admin » ou « superviseur » existant (jamais un code inventé) ; liste sans doublon."""
        ids = cl.tenants_de({"tenants": demandes})
        if not ids or not est_admin(user):
            return []
        trouves = {str(u.get("id")) async for u in db["users"].find({"id": {"$in": ids}, "role": {"$in": ["admin", "superviseur"]}}, {"_id": 0, "id": 1})}
        inconnus = [i for i in ids if i not in trouves]
        if inconnus:
            raise ValueError("Un des clients choisis n'existe plus : rouvrez la liste et recommencez.")
        return ids

    def _par(user: dict) -> str:
        return user.get("full_name") or user.get("email") or ""

    @api.get("/admin/liluvine-consignes", tags=["Liluvine — consignes"])
    async def liste(user: dict = Depends(get_current_user)):
        await _autoriser(user)
        consignes = await cl.charger(db)
        for c in consignes:
            c["active_maintenant"] = cl.est_active(c)
        consignes.sort(key=lambda c: c.get("creee_le") or "", reverse=True)
        return {"consignes": consignes[:100], "natures": cl.NATURES, "appliquees": list(cl.NATURES_APPLIQUEES), "maximum": cl.MAX_CONSIGNES, "est_admin": est_admin(user)}

    @api.post("/admin/liluvine-consignes/interpreter", tags=["Liluvine — consignes"])
    async def interpreter(payload: PhraseConsigne, user: dict = Depends(get_current_user)):
        """Comprend la phrase et la MONTRE. Rien n'est enregistré ni activé tant que la personne n'a pas validé."""
        await _autoriser(user)
        try:
            return await cl.interpreter(payload.texte)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))

    @api.post("/admin/liluvine-consignes", tags=["Liluvine — consignes"])
    async def valider(payload: ValidationConsigne, user: dict = Depends(get_current_user)):
        """La personne a lu la proposition (et pu changer les dates) et la valide : la consigne devient active."""
        await _autoriser(user)
        try:
            tenants = await _clients_valides(user, payload.tenants)
            fiche = await cl.creer(db, payload.model_dump(), payload.texte, _par(user), tenants=tenants)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))
        return {"ok": True, "consigne": fiche}

    @api.post("/admin/liluvine-consignes/{identifiant}/arreter", tags=["Liluvine — consignes"])
    async def arreter(identifiant: str, user: dict = Depends(get_current_user)):
        await _autoriser(user)
        if not await cl.arreter(db, identifiant, _par(user)):
            raise HTTPException(status_code=404, detail="Consigne introuvable ou déjà arrêtée")
        return {"ok": True}

    # ---- Lot 632 : tickets d'attente délivrés (mêmes droits que les consignes)
    @api.get("/admin/liluvine-tickets", tags=["Liluvine — consignes"])
    async def tickets(jours: int = 7, user: dict = Depends(get_current_user)):
        await _autoriser(user)
        depuis = (datetime.utcnow() - timedelta(days=max(1, min(365, jours)) - 1)).strftime("%Y-%m-%dT00:00:00")
        await db.tickets_attente.create_index([("donne_le", -1)])
        liste = await db.tickets_attente.find({"donne_le": {"$gte": depuis}}, {"_id": 0}).sort("donne_le", -1).to_list(500)
        for t in liste:
            t["tenant"] = t.get("client_id") or ""
        await ml.annoter_clients(db, liste)
        return {"tickets": liste, "en_attente": sum(1 for t in liste if not t.get("rappele"))}

    @api.post("/admin/liluvine-tickets/{identifiant}/rappele", tags=["Liluvine — consignes"])
    async def ticket_rappele(identifiant: str, payload: MarqueRappel, user: dict = Depends(get_current_user)):
        await _autoriser(user)
        maj = {"rappele": payload.rappele, "rappele_par": _par(user) if payload.rappele else "",
               "rappele_le": datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%S") if payload.rappele else ""}
        r = await db.tickets_attente.update_one({"id": identifiant}, {"$set": maj})
        if not r.matched_count:
            raise HTTPException(status_code=404, detail="Ticket introuvable")
        return {"ok": True, "ticket": maj}

    # ---- Lot 515 : SUSPENDRE, RELANCER, MODIFIER une consigne (même droits que « Arrêter »)
    def _reponse(c: dict) -> dict:
        c["active_maintenant"] = cl.est_active(c)
        return {"ok": True, "consigne": c}

    @api.post("/admin/liluvine-consignes/{identifiant}/suspendre", tags=["Liluvine — consignes"])
    async def suspendre(identifiant: str, user: dict = Depends(get_current_user)):
        await _autoriser(user)
        try:
            return _reponse(await cl.suspendre(db, identifiant, _par(user)))
        except LookupError:
            raise HTTPException(status_code=404, detail="Consigne introuvable")
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc))

    @api.post("/admin/liluvine-consignes/{identifiant}/relancer", tags=["Liluvine — consignes"])
    async def relancer(identifiant: str, payload: RelanceConsigne, user: dict = Depends(get_current_user)):
        await _autoriser(user)
        try:
            return _reponse(await cl.relancer(db, identifiant, _par(user), payload.debut, payload.fin))
        except LookupError:
            raise HTTPException(status_code=404, detail="Consigne introuvable")
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))

    @api.put("/admin/liluvine-consignes/{identifiant}", tags=["Liluvine — consignes"])
    async def modifier(identifiant: str, payload: ModificationConsigne, user: dict = Depends(get_current_user)):
        await _autoriser(user)
        try:
            return _reponse(await cl.modifier(db, identifiant, payload.model_dump(), _par(user)))
        except LookupError:
            raise HTTPException(status_code=404, detail="Consigne introuvable")
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))

    # ---- Lot 456 : envois en masse — APERÇU (rien ne part) puis CONFIRMATION (liée à l'aperçu vu) puis envoi en arrière-plan
    @api.post("/admin/liluvine-consignes/masse/apercu", tags=["Liluvine — consignes"])
    async def masse_apercu(payload: ApercuMasse, user: dict = Depends(get_current_user)):
        await _autoriser(user)
        try:
            ap = await cm.apercu(db, payload.message, payload.rdv_du, payload.rdv_au, _par(user))
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))
        return {"id": ap["id"], "empreinte": ap["empreinte"], "message": ap["message"], "du": ap["du"], "au": ap["au"], "total": len(ap["destinataires"]),
                "exclus": ap["exclus"], "expire_le": ap["expire_le"],
                "destinataires": [{"nom": d["nom"], "telephone": cm.masquer(d["telephone"]), "quand": d["quand"]} for d in ap["destinataires"]]}

    @api.post("/admin/liluvine-consignes/masse/confirmer", tags=["Liluvine — consignes"])
    async def masse_confirmer(payload: ConfirmationMasse, user: dict = Depends(get_current_user)):
        await _autoriser(user)

        envoyeur, fenetre, modeleur = cm.envoyeurs_serveur()

        try:
            lot = await cm.confirmer(db, payload.apercu_id, payload.empreinte, _par(user), envoyeur, fenetre, modeleur=modeleur)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))
        return {"ok": True, "lot": lot}

    @api.get("/admin/liluvine-consignes/masse/modele", tags=["Liluvine — consignes"])
    async def masse_modele(user: dict = Depends(get_current_user)):
        """Modèle Meta réglé + le texte à SOUMETTRE à Meta (nom, catégorie, corps, bouton « Bien reçu »)."""
        await _autoriser(user)
        return {"modele": await cm.lire_modele(db), "soumission": await cm.lire_soumission(db),
                "a_soumettre": {"nom": cm.MODELE_NOM, "categorie": "UTILITY", "langue": "fr", "corps": cm.MODELE_CORPS, "bouton": cm.MODELE_BOUTON, "exemples": cm.MODELE_EXEMPLES}}

    # ---- Lot 460 : soumettre le modèle à Meta depuis SAWALI et suivre son statut (administrateur SEUL ; Meta n'est interrogé que par ces deux boutons)
    @api.post("/admin/liluvine-consignes/masse/modele/soumettre", tags=["Liluvine — consignes"])
    async def masse_modele_soumettre(payload: SoumissionModele, user: dict = Depends(get_current_user)):
        if not est_admin(user):
            raise HTTPException(status_code=403, detail="Réservé à l'administrateur")
        try:
            return {"ok": True, "soumission": await cm.soumettre_modele(db, payload.nom or None)}
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))

    @api.get("/admin/liluvine-consignes/masse/modele/statut", tags=["Liluvine — consignes"])
    async def masse_modele_statut(nom: str = "", user: dict = Depends(get_current_user)):
        if not est_admin(user):
            raise HTTPException(status_code=403, detail="Réservé à l'administrateur")
        try:
            return {"ok": True, "soumission": await cm.statut_modele(db, nom or None)}
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))

    @api.put("/admin/liluvine-consignes/masse/modele", tags=["Liluvine — consignes"])
    async def masse_regler_modele(payload: ModeleMasse, user: dict = Depends(get_current_user)):
        if not est_admin(user):
            raise HTTPException(status_code=403, detail="Réservé à l'administrateur")
        try:
            return {"ok": True, "modele": await cm.regler_modele(db, payload.nom, payload.langue)}
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))

    @api.get("/admin/liluvine-consignes/masse/envois", tags=["Liluvine — consignes"])
    async def masse_envois(user: dict = Depends(get_current_user)):
        await _autoriser(user)
        return {"envois": await cm.lots(db)}

    # ---- Lot 458 : Commande HFSQL distante via Liluvine — numéros autorisés (ADMINISTRATEUR SEUL : touche des données réelles) et journal
    @api.get("/admin/liluvine-hfsql-acces", tags=["Liluvine — consignes"])
    async def hfsql_acces(user: dict = Depends(get_current_user)):
        if not est_admin(user):
            raise HTTPException(status_code=403, detail="Réservé à l'administrateur")
        return {"acces": await chw.lister_acces(db), "maximum": chw.MAX_ACCES, "journal": (await chw.journal(db))[:50]}

    @api.put("/admin/liluvine-hfsql-acces", tags=["Liluvine — consignes"])
    async def hfsql_regler_acces(payload: ListeAcces, user: dict = Depends(get_current_user)):
        if not est_admin(user):
            raise HTTPException(status_code=403, detail="Réservé à l'administrateur")
        return {"ok": True, "acces": await chw.enregistrer_acces(db, payload.acces)}

    # ---- Lot 459 : raccourcis de commandes HFSQL avec paramètres {nom} (administrateur SEUL)
    @api.get("/admin/liluvine-hfsql-raccourcis", tags=["Liluvine — consignes"])
    async def hfsql_raccourcis(user: dict = Depends(get_current_user)):
        if not est_admin(user):
            raise HTTPException(status_code=403, detail="Réservé à l'administrateur")
        return {"raccourcis": await rh.lister(db), "maximum": rh.MAX_RACCOURCIS}

    @api.post("/admin/liluvine-hfsql-raccourcis", tags=["Liluvine — consignes"], status_code=201)
    async def hfsql_raccourci_creer(payload: RaccourciHfsql, user: dict = Depends(get_current_user)):
        if not est_admin(user):
            raise HTTPException(status_code=403, detail="Réservé à l'administrateur")
        try:
            return {"raccourci": await rh.creer(db, payload.nom, payload.sql, payload.zone, payload.confirmer, _par(user))}
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))

    @api.put("/admin/liluvine-hfsql-raccourcis/{identifiant}", tags=["Liluvine — consignes"])
    async def hfsql_raccourci_modifier(identifiant: str, payload: RaccourciHfsql, user: dict = Depends(get_current_user)):
        if not est_admin(user):
            raise HTTPException(status_code=403, detail="Réservé à l'administrateur")
        try:
            return {"raccourci": await rh.modifier(db, identifiant, payload.nom, payload.sql, payload.zone, payload.confirmer)}
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))

    @api.delete("/admin/liluvine-hfsql-raccourcis/{identifiant}", tags=["Liluvine — consignes"])
    async def hfsql_raccourci_supprimer(identifiant: str, user: dict = Depends(get_current_user)):
        if not est_admin(user):
            raise HTTPException(status_code=403, detail="Réservé à l'administrateur")
        if not await rh.supprimer(db, identifiant):
            raise HTTPException(status_code=404, detail="Raccourci introuvable.")
        return {"ok": True}

    # ---- Lot 550 : bulles de la barre latérale (messages laissés à traiter + consignes actives), UNE route légère -------------
    @api.get("/admin/liluvine-consignes-compteurs", tags=["Liluvine — consignes"])
    async def compteurs_consignes(user: dict = Depends(get_current_user)):
        """Chiffres des bulles du menu ET des cartes de l'écran Consignes (lot 551) : une seule source (`consignes_stats.statistiques`).
        Mêmes droits que l'écran (administrateur, ou superviseur avec l'élément « Consignes » partagé)."""
        await _autoriser(user)
        import consignes_stats as cs
        return await cs.statistiques(db)

    # ---- Lot 555 : mode « Concentration » (bouton de la barre latérale, administrateur et superviseur autorisé) ----------------
    def _tenant_de(user: dict) -> str:
        return str(user.get("client_id") or user.get("id") or "")

    @api.get("/admin/liluvine-concentration", tags=["Liluvine — consignes"])
    async def concentration_etat(user: dict = Depends(get_current_user)):
        """État du mode Concentration : la consigne de concentration active qui concerne cette personne (la sienne ou une générale), et le texte par défaut."""
        await _autoriser(user)
        c = cl.concentration_active(await cl.charger(db), _tenant_de(user))
        return {"active": c, "texte_defaut": cl.TEXTE_CONCENTRATION_DEFAUT, "heures_max": cl.HEURES_CONCENTRATION_MAX, "est_admin": est_admin(user),
                "messages": await cmsg.lister(db, _tenant_de(user))}                       # lot 557 : messages enregistrés de ce compte

    @api.post("/admin/liluvine-concentration/messages", tags=["Liluvine — consignes"])
    async def concentration_message_enregistrer(payload: MessageConcentration, user: dict = Depends(get_current_user)):
        """Lot 557 : enregistre (ou met à jour) un message de concentration dans la bibliothèque de ce compte."""
        await _autoriser(user)
        try:
            m = await cmsg.enregistrer(db, _tenant_de(user), payload.texte, _par(user))
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))
        return {"ok": True, "message": m, "messages": await cmsg.lister(db, _tenant_de(user))}

    @api.delete("/admin/liluvine-concentration/messages/{identifiant}", tags=["Liluvine — consignes"])
    async def concentration_message_supprimer(identifiant: str, user: dict = Depends(get_current_user)):
        await _autoriser(user)
        if not await cmsg.supprimer(db, _tenant_de(user), identifiant):
            raise HTTPException(status_code=404, detail="Message introuvable.")
        return {"ok": True, "messages": await cmsg.lister(db, _tenant_de(user))}

    @api.post("/admin/liluvine-concentration/generer", tags=["Liluvine — consignes"])
    async def concentration_generer(payload: GenerationConcentration, user: dict = Depends(get_current_user)):
        """Lot 557 : l'IA rédige (ou améliore) le texte proposé ; rien n'est enregistré ni activé."""
        await _autoriser(user)
        return await cmsg.generer(payload.brouillon, payload.heures, cl.TEXTE_CONCENTRATION_DEFAUT)

    # ---- Lot 557 : moteur de dictée par défaut (lu par le bouton « Dicter », réglé par l'administrateur dans les Paramètres) ----
    @api.get("/admin/liluvine-dictee", tags=["Liluvine — consignes"])
    async def dictee_lire(user: dict = Depends(get_current_user)):
        await _autoriser(user)
        return {"moteur": await cmsg.lire_moteur_dictee(db), "peut_regler": est_admin(user)}

    @api.put("/admin/liluvine-dictee", tags=["Liluvine — consignes"])
    async def dictee_regler(payload: MoteurDictee, user: dict = Depends(get_current_user)):
        if not est_admin(user):
            raise HTTPException(status_code=403, detail="Réservé à l'administrateur")
        try:
            return {"moteur": await cmsg.ecrire_moteur_dictee(db, payload.moteur)}
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))

    @api.post("/admin/liluvine-concentration", tags=["Liluvine — consignes"])
    async def concentration_activer(payload: ConcentrationDemande, user: dict = Depends(get_current_user)):
        """Active la concentration TOUT DE SUITE (consigne de réponse), jusqu'à une date de fin ou pour N heures, pour le compte de la personne ou en général."""
        await _autoriser(user)
        if cl.concentration_active(await cl.charger(db), _tenant_de(user)):
            raise HTTPException(status_code=409, detail="Une concentration est déjà active : arrêtez-la d'abord.")
        try:
            prop = cl.proposition_concentration(payload.texte_reponse, payload.heures, payload.fin)
            if payload.portee == "clients":                       # lot 560 : sélection de clients (administrateur seul)
                if not est_admin(user):
                    raise HTTPException(status_code=403, detail="Choisir des clients est réservé à l'administrateur")
                tenants = await _clients_valides(user, payload.tenants)
                if not tenants:
                    raise ValueError("Cochez au moins un client, ou choisissez « Général (tous les clients) ».")
                tenant = ""
            else:
                tenants, tenant = [], "" if payload.portee == "general" else _tenant_de(user)
            fiche = await cl.creer(db, prop, f'Concentration — tu réponds : "{payload.texte_reponse.strip()}"', _par(user), tenant=tenant, tenants=tenants,
                                   extra={"concentration": True, "texte_reponse": payload.texte_reponse.strip()[:600]})
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))
        return {"ok": True, "consigne": fiche}

    # ---- Lot 546 : messages laissés par les contacts pendant une consigne -------------------------------------------------
    @api.get("/admin/liluvine-messages-laisses", tags=["Liluvine — consignes"])
    async def messages_laisses(consigne_id: str = "", user: dict = Depends(get_current_user)):
        """Administrateur et superviseur (élément « Consignes » partagé) : messages laissés, d'une consigne (`consigne_id`) ou de toutes."""
        await _autoriser(user)
        liste = await ml.annoter_clients(db, await ml.lister(db, consigne_id=consigne_id))     # lot 558 : client lié du contact
        return {"messages": liste, "reglages": await ml.lire_reglages(db), "a_traiter": sum(1 for m in liste if m.get("statut") != "traite"), "peut_regler": est_admin(user)}

    @api.put("/admin/liluvine-messages-laisses/reglages", tags=["Liluvine — consignes"])
    async def regler_messages_laisses(payload: ReglagesMessagesLaisses, user: dict = Depends(get_current_user)):
        if not est_admin(user):
            raise HTTPException(status_code=403, detail="Réservé à l'administrateur")
        try:
            return {"reglages": await ml.ecrire_reglages(db, payload.agenda_actif, payload.calendrier or ml.CALENDRIER_DEFAUT)}
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))

    @api.post("/admin/liluvine-messages-laisses/{identifiant}/traite", tags=["Liluvine — consignes"])
    async def marquer_message_laisse(identifiant: str, payload: MarqueTraite, user: dict = Depends(get_current_user)):
        await _autoriser(user)
        doc = await ml.marquer(db, identifiant, payload.traite, _par(user))
        if not doc:
            raise HTTPException(status_code=404, detail="Message introuvable")
        return {"message": doc}

    @api.post("/admin/liluvine-messages-laisses/{identifiant}/agenda", tags=["Liluvine — consignes"])
    async def renvoyer_vers_agenda(identifiant: str, user: dict = Depends(get_current_user)):
        """Réessaie l'inscription dans l'agenda (après un échec, ou après avoir changé le calendrier). Départ immédiat : une seule création, demandée par une personne."""
        await _autoriser(user)
        doc = await db[ml.COLLECTION].find_one({"id": identifiant}, {"_id": 0})
        if not doc:
            raise HTTPException(status_code=404, detail="Message introuvable")
        import google_calendar as gc

        async def _creer(titre, desc, debut, fin, calendar_id=None):
            return await gc.create_event(titre, desc, debut, fin, timezone_str="UTC", calendar_id=calendar_id)
        cons = next((c for c in await cl.charger(db) if c.get("id") == doc.get("consigne_id")), {})
        try:
            reprise = cl.lire_date(cons.get("fin"))
        except ValueError:
            reprise = None
        async def _modifier(ident, titre, desc, calendar_id=None):      # lot 553 : un seul événement par contact
            return await gc.update_event(ident, summary=titre, description=desc, timezone_str="UTC", calendar_id=calendar_id)
        etat = await ml.vers_agenda(db, doc, reprise, _creer, _modifier)
        return {"agenda": etat}

    @api.get("/admin/liluvine-consignes-acces", tags=["Liluvine — consignes"])
    async def acces(user: dict = Depends(get_current_user)):
        if not est_admin(user):
            raise HTTPException(status_code=403, detail="Réservé à l'administrateur")
        return {"acces": await cl.lister_acces(db), "maximum": cl.MAX_ACCES}

    @api.put("/admin/liluvine-consignes-acces", tags=["Liluvine — consignes"])
    async def regler_acces(payload: ListeAcces, user: dict = Depends(get_current_user)):
        if not est_admin(user):
            raise HTTPException(status_code=403, detail="Réservé à l'administrateur")
        return {"ok": True, "acces": await cl.enregistrer_acces(db, payload.acces)}
