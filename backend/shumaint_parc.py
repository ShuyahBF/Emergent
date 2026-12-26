# shumaint_parc.py — Lot 622 : les maintenances de ShuMaint sont reportées dans le PARC INFORMATIQUE du client.
#
# Demande du propriétaire (26/12/2026) : « ShuMaint étant lié dans SAWALI à un client, qu'il reporte toutes les maintenances
# dans ce registre avec tous les détails par machine ».
#
# En résumé (pour un développeur WinDev) :
#   - machine rattachée à un client -> une fiche d'ÉQUIPEMENT (retrouvée par son lien ShuMaint, son n° de série ou son adresse MAC) ;
#   - chaque opération reçue -> ajoutée à l'INTERVENTION du jour de cette machine (une par jour ; une intervention déjà
#     partagée pour signature n'est plus jamais modifiée : on en ouvre une autre).
from __future__ import annotations

import re
import secrets
from datetime import datetime
from typing import Any, Dict, List, Optional

from routes.parc_informatique import cle_serie, instantane_equipement, normaliser_ip, normaliser_mac

ACTIONS_MAX = 6000
AUTEUR = {"id": "shumaint", "nom": "ShuMaint"}
# Numéros de série « de remplissage » des cartes mères : les garder confondrait des PC différents
SERIES_SANS_VALEUR = {"", "0", "NONE", "DEFAULTSTRING", "SYSTEMSERIALNUMBER", "TOBEFILLEDBYOEM", "NOTSPECIFIED", "NOTAPPLICABLE", "123456789", "INVALID", "OEM"}


def _texte(v: Any, maxi: int) -> str:
    return re.sub(r"[\x00-\x1f\x7f]+", " ", v).strip()[:maxi] if isinstance(v, str) else ""


def nettoyer_materiel(m: Any) -> Dict[str, Any]:
    """Ce que le poste DÉCLARE de son matériel : borné ; une valeur absurde reste absente."""
    if not isinstance(m, dict):
        return {}
    propre: Dict[str, Any] = {}
    for cle, maxi in (("fabricant", 120), ("modele", 160), ("serie", 120)):
        t = _texte(m.get(cle), maxi)
        if t and re.sub(r"[^A-Z0-9]", "", t.upper()) not in SERIES_SANS_VALEUR:
            propre[cle] = t
    for cle, verifier in (("mac", normaliser_mac), ("ip", normaliser_ip)):
        try:
            v = verifier(_texte(m.get(cle), 64))
        except ValueError:
            v = None
        if v:
            propre[cle] = v
    if isinstance(m.get("portable"), bool):
        propre["portable"] = m["portable"]
    return propre


async def _code(db, tenant_id: str) -> tuple:
    c = await db.users.find_one({"id": tenant_id}, {"_id": 0, "company": 1, "full_name": 1, "email": 1, "client_code": 1}) or {}
    nom = c.get("company") or c.get("full_name") or c.get("email") or ""
    code = c.get("client_code") or re.sub(r"[^A-Za-z0-9]+", "", nom or "CLI").upper()[:8] or "X"
    return code, nom


async def _compteur(db, cle: str) -> int:
    c = await db.compteurs.find_one_and_update({"_id": cle}, {"$inc": {"n": 1}}, upsert=True, return_document=True)
    return (c or {}).get("n") or 1


async def equipement(db, fiche: Dict[str, Any], maintenant: datetime) -> Dict[str, Any]:
    """La fiche d'inventaire de la machine chez son client : retrouvée, complétée (jamais écrasée) ou créée."""
    tenant, mat = fiche["client_id"], fiche.get("materiel") or {}
    serie = cle_serie(mat.get("serie"))
    pistes: List[Dict[str, Any]] = [{"shumaint_machine_id": fiche["id"]}]
    if serie:
        pistes.append({"numero_serie_cle": serie})
    if mat.get("mac"):
        pistes.append({"adresse_mac": mat["mac"]})
    connu = None
    for piste in pistes:                                        # dans l'ordre de confiance
        connu = await db.parc_equipements.find_one({"tenant_id": tenant, **piste}, {"_id": 0})
        if connu:
            break
    declare = {"fabricant": mat.get("fabricant"), "modele": mat.get("modele"), "numero_serie": mat.get("serie"),
               "numero_serie_cle": serie, "adresse_mac": mat.get("mac"), "adresse_ip": mat.get("ip"),
               "nom_hote": fiche.get("machine") or None, "systeme_exploitation": fiche.get("systeme") or None}
    heure = maintenant.isoformat()
    if connu:
        maj = {k: v for k, v in declare.items() if v and not connu.get(k)}     # la saisie humaine reste
        if connu.get("shumaint_machine_id") != fiche["id"]:
            maj["shumaint_machine_id"] = fiche["id"]
        if maj:
            await db.parc_equipements.update_one({"id": connu["id"]}, {"$set": {**maj, "maj_le": heure}})
        return {**connu, **maj}
    code, nom_client = await _code(db, tenant)
    doc = {"id": secrets.token_hex(8), "tenant_id": tenant, "client_nom": nom_client,
           "numero_inventaire": f"PARC-{code}-{await _compteur(db, f'parc:{tenant}'):04d}",
           "categorie": "PC portable" if mat.get("portable") else "PC de bureau", **declare,
           "utilisateur_affecte": None, "site": None, "service": None, "bureau": None, "date_achat": None, "fin_garantie": None,
           "fournisseur": None, "etat": "en_service", "notes": "Fiche créée par ShuMaint.", "photos": [],
           "shumaint_machine_id": fiche["id"], "source": "shumaint", "cree_par": "ShuMaint", "cree_le": heure, "maj_le": heure}
    await db.parc_equipements.insert_one(dict(doc))
    return doc


def recommandations(etat: Optional[Dict[str, Any]]) -> Optional[str]:
    """Ce que la dernière santé des disques impose d'écrire dans le rapport."""
    lignes = []
    for d in (etat or {}).get("disques") or []:
        verdict = str(d.get("verdict") or "").lower()
        if verdict in ("critique", "surveiller", "a_surveiller"):
            nom = d.get("modele") or "disque"
            lignes.append(f"{nom} : " + ("CRITIQUE, sauvegarder et remplacer." if verdict == "critique" else "à surveiller, sauvegarder."))
    return "\n".join(lignes)[:4000] or None


async def reporter_operation(db, fiche: Dict[str, Any], operation: Dict[str, Any], maintenant: datetime) -> Dict[str, Any]:
    """Ajoute l'opération à l'intervention du jour de la machine. Heure du serveur (UTC = heure du Burkina Faso)."""
    eq = await equipement(db, fiche, maintenant)
    tenant, heure, jour = fiche["client_id"], maintenant.isoformat(), maintenant.strftime("%Y-%m-%d")
    ligne = f"{maintenant.strftime('%H:%M')} — {operation.get('nom', '')} : {operation.get('resultat', '')}".strip()
    cle = f"{fiche['id']}:{jour}"
    du_jour = await db.parc_interventions.find({"tenant_id": tenant, "shumaint_cle": cle}, {"_id": 0}).sort("cree_le", -1).to_list(20)
    iv = du_jour[0] if du_jour else None
    # Partagée ou signée : on n'y touche plus (le responsable doit signer exactement ce qu'il a lu)
    if iv and (iv.get("signature") or iv.get("rapport") or len(iv.get("actions") or "") + len(ligne) + 1 > ACTIONS_MAX):
        iv = None
    if iv and ligne in (iv.get("actions") or "").split("\n"):
        return iv                                              # le même envoi reçu deux fois
    actions = ((iv.get("actions") + "\n") if iv and iv.get("actions") else "") + ligne
    lignes = actions.split("\n")
    echecs = sum(1 for x in lignes if "ÉCHEC" in x)
    etat = await db.shumaint_mesures.find({"machine_id": fiche["id"], "client_id": tenant, "categorie": "etat"},
                                          {"_id": 0, "donnees": 1}).sort("le", -1).to_list(1)
    debut = (iv or {}).get("debut") or heure
    champs = {"actions": actions, "fin": heure, "maj_le": heure,
              "duree_minutes": round((maintenant - datetime.fromisoformat(debut)).total_seconds() / 60),
              "resultat": f"{len(lignes)} opération(s), dont {echecs} en échec.",
              "recommandations": recommandations(etat[0]["donnees"] if etat else None)}
    if iv:
        await db.parc_interventions.update_one({"id": iv["id"], "signature": None, "rapport": None}, {"$set": champs})
        iv = {**iv, **champs}
    else:
        code, nom_client = await _code(db, tenant)
        responsable = await db.parc_responsables.find_one({"tenant_id": tenant}, {"_id": 0}) or {}
        iv = {"id": secrets.token_hex(8), "shumaint_cle": cle,
              "numero": f"INT-{code}-{maintenant.year}-{await _compteur(db, f'parc-int:{tenant}:{maintenant.year}'):04d}",
              "client_nom": nom_client, "tenant_id": tenant, "equipement_ids": [eq["id"]], "equipements": [instantane_equipement(eq)],
              "type_intervention": "preventive", "debut": debut, "equipe": [{"nom": "ShuMaint (automatique)", "user_id": None}],
              "probleme": None, "pieces": [], "etat_apres": None,
              "responsable": {k: responsable.get(k) or "" for k in ("nom", "fonction", "telephone", "email")},
              "photos": [], "rapport": None, "signature": None, "envois": [], "auteur": AUTEUR, "cree_le": heure, **champs}
        await db.parc_interventions.insert_one(dict(iv))
    await db.parc_equipements.update_one({"id": eq["id"]}, {"$set": {
        "derniere_intervention": {"id": iv["id"], "numero": iv["numero"], "date": heure}, "maj_le": heure}})
    return iv
