"""Lot 570 — CONFIGURATEUR DE COÛTS : scénarios de devis par client (demande du propriétaire, 15/12/2026 :
« implémenter exactement la même chose sur SAWALI. Sauf qu'en plus sur SAWALI, 3 scénarios de devis peuvent se faire par
client/tenant et numérotés … Lot de scénarios enregistrés et numérotés par le bouton "Valider Scénarios". Un nouvel
ensemble de scénarios est créé par le bouton "Nouvel Ensemble" qui créera toujours 3 scénarios vides »).

Même module que celui d'ALBARKA (lots 124 à 134), avec en plus les ENSEMBLES :
  - un ENSEMBLE = 3 scénarios de devis (A, B, C) pour UN client (ou « SAWALI (interne) » quand aucun client n'est choisi) ;
  - « Nouvel Ensemble » crée toujours 3 scénarios VIDES (brouillon, sans numéro) ;
  - « Valider Scénarios » enregistre l'ensemble pour de bon et le NUMÉROTE : <année>SCNR-<code de la société émettrice>-<n° sur 3 chiffres>
    suivi de la lettre du scénario, ex. 2026SCNR-SAWALI2S-001A, 2026SCNR-SAWALI2S-001B, 2026SCNR-SAWALI2S-001C.
    Le n° repart de 001 chaque année, par société émettrice. Un ensemble validé ne se modifie plus (c'est un devis numéroté) :
    pour changer quelque chose, on crée un nouvel ensemble.

RUBRIQUES d'une ligne : catégorie, intitulé, quantité, prix de revient (unitaire), coût.
FORMULE (donnée par le propriétaire) :  Coût = Prix de revient × (1 + marge / 100). Total d'une ligne = quantité × coût.
Une ligne est « unique » (investissement de départ) ou « mensuelle » (récurrent). Sa quantité est comptée telle quelle
(« fixe »), PAR agent, PAR client ou POUR 1 000 pièces par mois (hypothèses du scénario).

DROITS ET PÉRIMÈTRE (consignes du propriétaire, 15/12/2026) :
  - accès : ADMINISTRATEUR et SUPERVISEUR seulement (403 pour tout autre compte) ;
  - deux notions distinctes (lot 573) : la SOCIÉTÉ ÉMETTRICE du devis (l'entreprise du compte qui le crée) et le
    CLIENT DESTINATAIRE (choisi dans la liste, la même que « Client concerné » des Suivis) ;
  - le superviseur choisit n'importe quel client destinataire, mais ne voit que les ensembles, marges, prix de
    revient et catégories émis par SA société ; l'administrateur voit tout ;
  - le numéro porte le code de la société ÉMETTRICE (ex. SAWALI-2S → 2026SCNR-SAWALI2S-001A), compteur par code et par an.

ROUTES (toutes sous /api/admin/configurateur-couts) :
  GET    /clients                         clients DESTINATAIRES proposés dans la liste déroulante (+ SAWALI interne pour l'administrateur)
  GET    /ensembles?client_id=            ensembles destinés à un client (brouillons et validés), émis par la société du compte
  POST   /ensembles                       « Nouvel Ensemble » : 3 scénarios vides            {client_id}
  POST   /ensembles/{id}/valider          « Valider Scénarios » : numérote et verrouille
  DELETE /ensembles/{id}                  supprime un BROUILLON (jamais un ensemble validé)
  GET    ""?ensemble=&scenario=           un scénario et ses montants (?vue=consultation : sans prix de revient ni marge ;
                                          ?agents=&clients=&pieces=&mois= : simulation, jamais enregistrée)
  PUT    ""?ensemble=&scenario=           enregistrer le scénario (nom, marge, durée, hypothèses, lignes)
  PUT    /hypotheses?ensemble=&scenario=  enregistrer seulement durée, agents, clients, pièces
  POST   /copier?ensemble=&source=&cible= recopier un scénario dans un autre du même ensemble
  POST   /reinitialiser?ensemble=&scenario=  vider un scénario
  POST / PUT / DELETE /categories?societe=     catégories (une liste par société émettrice, commune à ses ensembles)
  GET    /graphique?ensemble=             coûts des 3 scénarios (onglet « Graphiques »)
  GET    /page?ensemble=&scenario=&version=   page HTML à imprimer (interne | client | total)

Pour un développeur WinDev : la collection `configurateur_couts_ensembles` est un fichier dont chaque enregistrement
porte les 3 scénarios d'un ensemble ; les montants ne sont JAMAIS stockés, ils sont recalculés à chaque lecture.
Le compteur des numéros est dans `counters` (incrément atomique, comme les numéros d'intervention).
"""
from __future__ import annotations

import asyncio
import html
import json
import re
import uuid
from datetime import datetime, timezone
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field

from auth import get_current_user
from db import db

router = APIRouter(prefix="/admin/configurateur-couts", tags=["Configurateur de coûts (lot 570)"])

PERIODICITES = ("unique", "mensuel")                   # investissement de départ / récurrent chaque mois
TITRES_PERIODICITE = {"unique": "Investissement initial", "mensuel": "Coûts récurrents, par mois"}
BASES = ("fixe", "agent", "client", "pieces")          # comment la quantité d'une ligne est comptée
SCENARIOS_MAX = 3                                      # trois scénarios par ensemble : A, B, C
LETTRES = "ABC"
LIGNES_MAX = 200
AGENTS_MAX, PIECES_MAX = 1000, 10_000_000              # bornes des hypothèses (saisie et simulation)
CLIENT_INTERNE = "interne"                             # aucun client choisi : devis de SAWALI lui-même
CODE_INTERNE = "SAWALI2S"                              # code de SAWALI Smart Systems dans les numéros
ENSEMBLES_MAX_PAR_CLIENT = 500


# ───────────────────────── Fonctions pures (testées) ─────────────────────────

def _nombre(valeur: Any) -> Decimal:
    """Nombre lu sans erreur d'arrondi binaire ; une valeur illisible vaut 0."""
    try:
        return Decimal(str(valeur if valeur is not None else 0))
    except Exception:  # noqa: BLE001
        return Decimal(0)


def _arrondi(valeur: Decimal) -> int:
    """Arrondi au franc (le FCFA n'a pas de centimes), 0,5 vers le haut."""
    return int(valeur.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def cout(prix_revient: Any, marge: Any) -> int:
    """FORMULE du propriétaire : Coût = Prix de revient × (1 + marge / 100), arrondi au franc."""
    return _arrondi(_nombre(prix_revient) * (Decimal(1) + _nombre(marge) / Decimal(100)))


def _fr(nombre: Any) -> str:
    """12345.5 → « 12 345,5 » ; un entier reste sans décimale."""
    d = _nombre(nombre)
    texte = f"{d:,.2f}".replace(",", " ").replace(".", ",")
    return texte[:-3] if texte.endswith(",00") else texte.rstrip("0")


def texte_hypotheses(agents: Any, clients: Any, pieces: Any) -> str:
    """Phrase d'hypothèses rappelée en tête de page, écrite à partir des nombres (jamais saisie à la main)."""
    morceaux = [f"{_fr(agents)} agent{'s' if _nombre(agents) > 1 else ''}"]
    if _nombre(clients) > 0:
        morceaux.append(f"{_fr(clients)} client{'s' if _nombre(clients) > 1 else ''}")
    morceaux.append(f"environ {_fr(pieces)} pièces par mois")
    return ", ".join(morceaux)


def scenario_vide(numero: int, titre: str = "") -> Dict[str, Any]:
    """Un scénario VIDE (« Nouvel Ensemble ») : aucune ligne, marge 0, 12 mois, 1 agent."""
    return {"titre": titre or "Scénarios de devis", "nom": f"Scénario {LETTRES[numero - 1]}", "marge": 0.0, "mois": 12,
            "agents": 1, "clients": 0, "pieces": 0, "hypotheses": texte_hypotheses(1, 0, 0), "lignes": []}


def calculer(config: Dict[str, Any]) -> Dict[str, Any]:
    """Montants d'un scénario : chaque ligne reçoit son coût et son total (quantité retenue × coût) ; totaux par
    section et coût global. Quantité retenue = quantité × 1, × agents, × clients ou × pièces / 1 000 selon la base.
    Les lignes sont rangées par section (unique puis mensuel), puis par catégorie et intitulé."""
    marge = float(_nombre(config.get("marge")))
    mois = max(1, int(_nombre(config.get("mois") or 12)))
    agents = _nombre(config.get("agents") if config.get("agents") is not None else 1)
    pieces = _nombre(config.get("pieces"))
    clients = _nombre(config.get("clients"))
    facteurs = {"fixe": Decimal(1), "agent": agents, "client": clients, "pieces": pieces / Decimal(1000)}
    sections = []
    for periodicite in PERIODICITES:
        lignes = []
        for brut in config.get("lignes") or []:
            if (brut.get("periodicite") or "unique") != periodicite:
                continue
            c = cout(brut.get("prix_revient"), marge)
            base = brut.get("base") if brut.get("base") in BASES else "fixe"
            quantite = _nombre(brut.get("quantite")) * facteurs[base]          # quantité RETENUE
            lignes.append({**brut, "base": base, "quantite_retenue": float(quantite.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)),
                           "cout": c, "total": _arrondi(quantite * c),
                           "total_revient": _arrondi(quantite * _nombre(brut.get("prix_revient")))})
        lignes.sort(key=lambda x: (str(x.get("categorie") or "").lower(), str(x.get("intitule") or "").lower()))
        sections.append({"periodicite": periodicite, "titre": TITRES_PERIODICITE[periodicite], "lignes": lignes,
                         "total": sum(x["total"] for x in lignes), "total_revient": sum(x["total_revient"] for x in lignes)})
    initial, mensuel = sections[0], sections[1]
    return {
        "marge": marge, "mois": mois, "agents": float(agents), "clients": float(clients), "pieces": float(pieces), "sections": sections,
        "global": {
            "initial": initial["total"], "mensuel": mensuel["total"], "recurrent": mensuel["total"] * mois,
            "total": initial["total"] + mensuel["total"] * mois,
            # mêmes sommes au prix de revient, pour connaître la marge dégagée (jamais montrées au client)
            "total_revient": initial["total_revient"] + mensuel["total_revient"] * mois,
        },
    }


def simuler(config: Dict[str, Any], agents: Optional[int], pieces: Optional[int], mois: Optional[int],
            clients: Optional[int] = None) -> Dict[str, Any]:
    """Copie du scénario avec les hypothèses essayées à l'écran. Rien n'est enregistré."""
    essai = dict(config)
    for cle, valeur in (("agents", agents), ("pieces", pieces), ("mois", mois), ("clients", clients)):
        if valeur is not None:
            essai[cle] = valeur
    return essai


def code_du_client(client: Optional[Dict[str, Any]]) -> str:
    """Code court du client dans les numéros : son `client_code`, sinon sa raison sociale réduite aux lettres et
    chiffres (12 au plus, en majuscules). Sans client (devis interne) : le code de SAWALI."""
    if not client:
        return CODE_INTERNE
    brut = client.get("client_code") or client.get("company") or client.get("full_name") or ""
    code = re.sub(r"[^A-Za-z0-9]", "", str(brut)).upper()[:12]
    return code or "CLIENT"


def numero_ensemble(annee: int, code: str, sequence: int) -> str:
    """Numéro d'un ensemble validé, SANS la lettre du scénario : 2026SCNR-SAWALI2S-001."""
    return f"{annee}SCNR-{code}-{sequence:03d}"


def numero_scenario(ensemble: Dict[str, Any], scenario: int) -> str:
    """Numéro d'un scénario d'un ensemble validé (2026SCNR-SAWALI2S-001A) ; chaîne vide pour un brouillon."""
    return f"{ensemble['numero']}{LETTRES[scenario - 1]}" if ensemble.get("numero") else ""


def page_html(config: Dict[str, Any], version: str = "interne", maintenant: Optional[datetime] = None, numero: str = "") -> str:
    """Page autonome à imprimer. « interne » : prix de revient et marge visibles ; « client » : coût et total ;
    « total » : seulement le prix total de chaque ligne. `numero` : numéro du scénario s'il est validé."""
    interne = version == "interne"
    avec_cout = version != "total"
    colonnes = 4 + int(interne) + int(avec_cout)
    r = calculer(config)
    e = html.escape
    quand = (maintenant or datetime.now(timezone.utc)).strftime("%d/%m/%Y %H:%M")
    blocs = []
    for s in r["sections"]:
        corps = "".join(
            f"<tr><td>{e(str(x.get('categorie') or ''))}</td><td>{e(str(x.get('intitule') or ''))}</td>"
            f"<td class='n'>{_fr(x['quantite_retenue'])}</td>"
            + (f"<td class='n'>{_fr(x.get('prix_revient'))}</td>" if interne else "")
            + (f"<td class='n'>{_fr(x['cout'])}</td>" if avec_cout else "")
            + f"<td class='n'>{_fr(x['total'])}</td></tr>"
            for x in s["lignes"]) or f"<tr><td colspan='{colonnes}' class='vide'>Aucune ligne</td></tr>"
        blocs.append(
            f"<h2>{e(s['titre'])}</h2><table><thead><tr><th>Catégorie</th><th>Intitulé</th><th class='n'>Quantité</th>"
            + ("<th class='n'>Prix de revient</th>" if interne else "")
            + ("<th class='n'>Coût</th>" if avec_cout else "")
            + "<th class='n'>Prix total</th></tr></thead>"
            f"<tbody>{corps}</tbody><tfoot><tr><td colspan='{colonnes - 1}'>Total — {e(s['titre'].lower())}</td>"
            f"<td class='n'>{_fr(s['total'])}</td></tr></tfoot></table>")
    g = r["global"]
    blocs.append(
        "<h2>Coût global</h2><table><tbody>"
        f"<tr><td>Investissement initial</td><td class='n'>{_fr(g['initial'])}</td></tr>"
        f"<tr><td>Récurrent sur {r['mois']} mois ({_fr(g['mensuel'])} par mois)</td><td class='n'>{_fr(g['recurrent'])}</td></tr>"
        f"</tbody><tfoot><tr><td>Coût global sur {r['mois']} mois</td><td class='n'>{_fr(g['total'])}</td></tr></tfoot></table>")
    marge = (f"<p class='note'>Version interne — marge appliquée : {_fr(r['marge'])} % · Coût = Prix de revient × (1 + marge / 100) · "
             f"total au prix de revient : {_fr(g['total_revient'])} FCFA</p>") if interne else ""
    titre = str(config.get("titre") or "Configurateur de coûts")
    sous_titre = " — ".join(x for x in (numero or "Brouillon (non numéroté)", str(config.get("nom") or "")) if x)
    return f"""<!DOCTYPE html>
<html lang="fr"><head><meta charset="utf-8"><title>{e(numero or titre)}</title>
<style>
  body {{ font-family: "Segoe UI", Arial, sans-serif; color: #0f172a; margin: 24px; font-size: 13px; }}
  h1 {{ font-size: 19px; color: #0E1F3D; margin: 0 0 4px; }}
  h2 {{ font-size: 15px; color: #0E1F3D; margin: 22px 0 6px; }}
  p {{ margin: 2px 0; }} .note {{ color: #475569; }}
  table {{ border-collapse: collapse; width: 100%; }}
  th, td {{ border: 1px solid #cbd5e1; padding: 6px 8px; text-align: left; }}
  thead th {{ background: #e0f2fe; color: #0E1F3D; }}
  tfoot td {{ background: #fff7ed; font-weight: 700; }}
  .n {{ text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }}
  .vide {{ text-align: center; color: #64748b; }}
  button {{ margin: 14px 0; padding: 8px 14px; border: 1px solid #1E90FF; background: #1E90FF; color: #fff; border-radius: 6px; cursor: pointer; }}
  @media print {{ button {{ display: none; }} body {{ margin: 0; }} tr {{ page-break-inside: avoid; }} }}
</style></head><body>
<h1>{e(titre)}</h1>
<p><b>{e(sous_titre)}</b></p>
<p class="note">Hypothèses : {e(texte_hypotheses(r['agents'], r['clients'], r['pieces']))} · durée : {r['mois']} mois · montants en FCFA · édité le {quand} (UTC)</p>
{marge}
<button onclick="window.print()">Imprimer</button>
{''.join(blocs)}
</body></html>"""


# ───────────────────────── Droits et périmètre ─────────────────────────

async def acces(user: dict = Depends(get_current_user)) -> dict:
    """Administrateur ou superviseur seulement ; tout autre compte est refusé."""
    if user.get("role") not in ("admin", "superviseur"):
        raise HTTPException(status_code=403, detail="Accès réservé à l'administrateur et au superviseur")
    return user


def societe_de(user: dict, demandee: Optional[str] = None) -> str:
    """Société ÉMETTRICE pour ce compte. Superviseur : TOUJOURS sa propre entreprise, quoi qu'il demande.
    Administrateur : celle demandée (pour gérer les catégories d'un ensemble ouvert), sinon « interne » (SAWALI)."""
    if user.get("role") == "admin":
        return demandee or CLIENT_INTERNE
    return user.get("parent_client_id") or user.get("id") or ""


def societe_du_doc(doc: Dict[str, Any]) -> str:
    """Société émettrice d'un ensemble (les ensembles d'avant le lot 573 n'avaient que le client)."""
    return doc.get("societe_id") or doc.get("client_id") or CLIENT_INTERNE


# ───────────────────────── Accès aux données ─────────────────────────

_index_prets = False


async def _index() -> None:
    """Index de la collection, posés une fois par démarrage (recherche des ensembles d'un client, numéro unique)."""
    global _index_prets
    if _index_prets:
        return
    _index_prets = True
    try:
        await db.configurateur_couts_ensembles.create_index("id", unique=True)
        await db.configurateur_couts_ensembles.create_index([("client_id", 1), ("cree_le", -1)])
    except Exception:  # noqa: BLE001 — un index déjà là ou une base de test ne doit jamais bloquer la page
        pass


def _maintenant() -> str:
    return datetime.now(timezone.utc).isoformat()


async def _client(client_id: str) -> Optional[Dict[str, Any]]:
    """Fiche du client (compte principal) ; None pour le devis interne ; 404 si l'identifiant est inconnu."""
    if not client_id or client_id == CLIENT_INTERNE:
        return None
    fiche = await db.users.find_one({"id": client_id}, {"_id": 0, "id": 1, "company": 1, "full_name": 1, "client_code": 1})
    if not fiche:
        raise HTTPException(status_code=404, detail="Client introuvable")
    return fiche


def _nom_client(fiche: Optional[Dict[str, Any]]) -> str:
    return (fiche.get("company") or fiche.get("full_name") or "Client") if fiche else "SAWALI (interne)"


async def lire_ensemble(ensemble: str, user: dict) -> Dict[str, Any]:
    """Un ensemble par son identifiant ; 404 s'il n'existe pas OU s'il a été émis par une autre société que celle du
    superviseur (même réponse : on ne révèle pas qu'il existe)."""
    doc = await db.configurateur_couts_ensembles.find_one({"id": ensemble}, {"_id": 0})
    if doc and user.get("role") != "admin" and societe_du_doc(doc) != societe_de(user):
        doc = None
    if not doc:
        raise HTTPException(status_code=404, detail="Ensemble de scénarios introuvable")
    return doc


def _modifiable(ensemble: Dict[str, Any]) -> None:
    """Un ensemble validé est un devis numéroté : il ne se modifie plus."""
    if ensemble.get("statut") == "valide":
        raise HTTPException(status_code=409, detail="Cet ensemble est validé et numéroté : il ne se modifie plus. Créez un nouvel ensemble.")


async def ecrire_scenario(ensemble: Dict[str, Any], scenario: int, config: Dict[str, Any]) -> Dict[str, Any]:
    """Remplace UN scénario de l'ensemble, sans toucher aux deux autres. Renvoie l'ensemble à jour."""
    ensemble["scenarios"][scenario - 1] = config
    await db.configurateur_couts_ensembles.update_one(
        {"id": ensemble["id"]}, {"$set": {f"scenarios.{scenario - 1}": config, "modifie_le": _maintenant()}})
    return ensemble


def _resume(ensemble: Dict[str, Any]) -> Dict[str, Any]:
    """Ce que la page sait d'un ensemble : statut, numéro, dates, client destinataire, société émettrice."""
    return {"id": ensemble["id"], "societe_id": societe_du_doc(ensemble), "client_id": ensemble.get("client_id") or CLIENT_INTERNE, "client_nom": ensemble.get("client_nom") or "",
            "statut": ensemble.get("statut") or "brouillon", "numero": ensemble.get("numero") or "",
            "cree_le": ensemble.get("cree_le"), "valide_le": ensemble.get("valide_le")}


def _onglets(ensemble: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Onglets de la page : numéro d'ordre, nom et numéro de devis (s'il est validé) de chaque scénario."""
    return [{"numero": n, "nom": x.get("nom") or f"Scénario {LETTRES[n - 1]}", "numero_devis": numero_scenario(ensemble, n)}
            for n, x in enumerate(ensemble["scenarios"], start=1)]


def _vue(config: Dict[str, Any]) -> Dict[str, Any]:
    """Vue complète : la configuration et ses montants calculés."""
    return {"acces": "complet", "configuration": config, "calcul": calculer(config)}


def _vue_consultation(config: Dict[str, Any]) -> Dict[str, Any]:
    """Vue de consultation : prix total de chaque ligne et totaux ; ni prix de revient, ni marge, ni coût unitaire
    (retirés de la réponse, pas seulement masqués à l'écran)."""
    r = calculer(config)
    sections = [{"periodicite": s["periodicite"], "titre": s["titre"], "total": s["total"],
                 "lignes": [{"id": x.get("id"), "categorie": x.get("categorie"), "intitule": x.get("intitule"),
                             "quantite": x["quantite_retenue"], "total": x["total"]} for x in s["lignes"]]} for s in r["sections"]]
    g = r["global"]
    return {"acces": "consultation",
            "configuration": {"titre": config.get("titre"), "nom": config.get("nom"), "mois": r["mois"],
                              "agents": int(r["agents"]), "clients": int(r["clients"]), "pieces": int(r["pieces"])},
            "calcul": {"mois": r["mois"], "sections": sections,
                       "global": {"initial": g["initial"], "mensuel": g["mensuel"], "recurrent": g["recurrent"], "total": g["total"]}}}


# ───────────────────────── Catégories (une liste par société émettrice, commune à ses ensembles) ─────────────────────────

def _cle(nom: Any) -> str:
    """Clé de comparaison d'une catégorie : sans espaces autour, sans tenir compte des majuscules."""
    return str(nom or "").strip().lower()


def _id_categories(client_id: str) -> str:
    """Identifiant de la fiche des catégories d'une société émettrice."""
    return f"categories:{client_id}"


async def _categories_enregistrees(client_id: str) -> List[str]:
    doc = await db.configurateur_couts.find_one({"id": _id_categories(client_id)}, {"_id": 0})
    return list((doc or {}).get("categories") or [])


async def _comptes_par_categorie(client_id: str) -> Dict[str, Dict[str, Any]]:
    """Nombre de lignes par catégorie, dans tous les ensembles émis par la société (une seule lecture, regroupée en mémoire)."""
    comptes: Dict[str, Dict[str, Any]] = {}
    async for doc in db.configurateur_couts_ensembles.find({"societe_id": client_id}, {"_id": 0, "scenarios.lignes.categorie": 1}):
        for s in doc.get("scenarios") or []:
            for x in s.get("lignes") or []:
                nom = str(x.get("categorie") or "").strip()
                if nom:
                    comptes.setdefault(_cle(nom), {"nom": nom, "lignes": 0})["lignes"] += 1
    return comptes


async def lire_categories(client_id: str) -> List[Dict[str, Any]]:
    """Catégories d'une société émettrice = enregistrées ∪ portées par une ligne, avec le nombre de lignes qui les portent."""
    enregistrees, comptes = await asyncio.gather(_categories_enregistrees(client_id), _comptes_par_categorie(client_id))
    for nom in enregistrees:
        comptes.setdefault(_cle(nom), {"nom": nom, "lignes": 0})
    return sorted(comptes.values(), key=lambda c: _cle(c["nom"]))


# ───────────────────────── Modèles (au niveau du module : règle FastAPI du dépôt) ─────────────────────────

class LigneCorps(BaseModel):
    id: Optional[str] = None
    categorie: str = Field(min_length=1, max_length=60)
    intitule: str = Field(min_length=1, max_length=160)
    quantite: float = Field(ge=0, le=1_000_000)
    prix_revient: float = Field(ge=0, le=1_000_000_000)
    periodicite: str = "unique"
    base: str = "fixe"


class ConfigurationCorps(BaseModel):
    titre: Optional[str] = Field(default=None, max_length=200)
    nom: Optional[str] = Field(default=None, max_length=40)
    agents: int = Field(default=1, ge=1, le=AGENTS_MAX)
    clients: int = Field(default=0, ge=0, le=1_000_000)
    pieces: int = Field(default=0, ge=0, le=PIECES_MAX)
    marge: float = Field(ge=0, le=1000)
    mois: int = Field(ge=1, le=120)
    lignes: List[LigneCorps] = Field(max_length=LIGNES_MAX)


class HypothesesCorps(BaseModel):
    mois: int = Field(ge=1, le=120)
    agents: int = Field(ge=1, le=AGENTS_MAX)
    clients: int = Field(ge=0, le=1_000_000)
    pieces: int = Field(ge=0, le=PIECES_MAX)


class CategorieCorps(BaseModel):
    nom: str = Field(min_length=1, max_length=60)
    ancien: Optional[str] = Field(default=None, max_length=60)      # renommage : nom actuel


class EnsembleCorps(BaseModel):
    client_id: str = Field(default=CLIENT_INTERNE, max_length=80)


NumeroScenario = Query(default=1, ge=1, le=SCENARIOS_MAX)
IdEnsemble = Query(min_length=1, max_length=80)
IdSociete = Query(default=None, max_length=80)


# ───────────────────────── Clients et ensembles ─────────────────────────

@router.get("/clients")
async def clients(user: dict = Depends(acces)):
    """Clients DESTINATAIRES proposés dans la liste déroulante : comptes PRINCIPAUX (pas les comptes rattachés), triés
    par nom — la même liste que « Client concerné » des Suivis. L'administrateur a en plus « SAWALI (interne) »."""
    fiches = await db.users.find({"role": {"$in": ["client", "superviseur"]}},
                                 {"_id": 0, "id": 1, "email": 1, "company": 1, "full_name": 1, "client_code": 1, "parent_client_id": 1}).to_list(5000)
    liste = [{"id": u["id"], "nom": _nom_client(u), "code": code_du_client(u)} for u in fiches
             if u.get("id") and (not u.get("parent_client_id") or u.get("parent_client_id") == u.get("id"))]
    liste.sort(key=lambda c: c["nom"].lower())
    if user.get("role") == "admin":
        liste = [{"id": CLIENT_INTERNE, "nom": "SAWALI (interne)", "code": CODE_INTERNE}] + liste
    return {"clients": liste}


@router.get("/ensembles")
async def ensembles(client_id: str = Query(default=CLIENT_INTERNE, max_length=80), user: dict = Depends(acces)):
    """Ensembles destinés à un client, le plus récent d'abord (brouillons et validés). Le superviseur ne reçoit que
    ceux émis par sa société ; l'administrateur les reçoit tous."""
    await _index()
    docs = await db.configurateur_couts_ensembles.find(
        {"client_id": client_id or CLIENT_INTERNE}, {"_id": 0, "scenarios": 0}).sort("cree_le", -1).to_list(ENSEMBLES_MAX_PAR_CLIENT)
    if user.get("role") != "admin":
        docs = [d for d in docs if societe_du_doc(d) == societe_de(user)]
    return {"ensembles": [_resume(d) for d in docs]}


@router.post("/ensembles")
async def nouvel_ensemble(payload: EnsembleCorps, user: dict = Depends(acces)):
    """« Nouvel Ensemble » : crée TOUJOURS 3 scénarios vides (A, B, C) destinés au client choisi, en brouillon, sans
    numéro. L'ensemble est émis par la société du compte (son code servira au numéro)."""
    await _index()
    societe = societe_de(user)
    # Fiche du destinataire et fiche de la société émettrice : deux lectures indépendantes, lancées ensemble
    fiche, emettrice = await asyncio.gather(_client(payload.client_id), _client(societe))
    if not fiche and user.get("role") != "admin":
        raise HTTPException(status_code=400, detail="Choisissez le client à qui s'adresse le devis")
    client_id = fiche["id"] if fiche else CLIENT_INTERNE
    nom = _nom_client(fiche)
    doc = {"id": uuid.uuid4().hex, "client_id": client_id, "client_nom": nom, "societe_id": societe,
           "societe_code": code_du_client(emettrice), "statut": "brouillon", "numero": "",
           "cree_le": _maintenant(), "cree_par": user.get("email") or "",
           "scenarios": [scenario_vide(n, f"Devis — {nom}") for n in range(1, SCENARIOS_MAX + 1)]}
    await db.configurateur_couts_ensembles.insert_one(dict(doc))
    return {"ensemble": _resume(doc), "scenarios": _onglets(doc)}


@router.post("/ensembles/{ensemble}/valider")
async def valider(ensemble: str, user: dict = Depends(acces)):
    """« Valider Scénarios » : numérote l'ensemble (<année>SCNR-<code de la société émettrice>-<n°>) et le verrouille.
    Les scénarios portent ce numéro suivi de A, B, C. Le n° vient d'un compteur atomique par code et par année."""
    doc = await lire_ensemble(ensemble, user)
    if doc.get("statut") == "valide":
        raise HTTPException(status_code=409, detail=f"Ensemble déjà validé sous le numéro {doc.get('numero')}")
    if not any(s.get("lignes") for s in doc["scenarios"]):
        raise HTTPException(status_code=400, detail="Les trois scénarios sont vides : ajoutez au moins une ligne avant de valider")
    # Code de la société émettrice, noté à la création (ensemble d'avant le lot 573 : on le relit sur sa fiche)
    code = doc.get("societe_code") or code_du_client(await _client(societe_du_doc(doc)))
    annee = datetime.now(timezone.utc).year
    # Compteur PAR CODE : deux sociétés qui porteraient le même code ne peuvent pas produire deux fois le même numéro
    compteur = await db.counters.find_one_and_update(
        {"_id": f"scnr:{code}:{annee}"}, {"$inc": {"seq": 1}}, upsert=True, return_document=True)
    sequence = int((compteur or {}).get("seq") or 1)
    numero = numero_ensemble(annee, code, sequence)
    # Le filtre sur le statut évite qu'un double clic numérote deux fois le même ensemble
    ecrit = await db.configurateur_couts_ensembles.update_one(
        {"id": ensemble, "statut": {"$ne": "valide"}},
        {"$set": {"statut": "valide", "numero": numero, "annee": annee, "sequence": sequence,
                  "valide_le": _maintenant(), "valide_par": user.get("email") or ""}})
    if not ecrit.modified_count:
        raise HTTPException(status_code=409, detail="Ensemble déjà validé")
    doc = await lire_ensemble(ensemble, user)
    return {"ensemble": _resume(doc), "scenarios": _onglets(doc)}


@router.delete("/ensembles/{ensemble}")
async def supprimer_ensemble(ensemble: str, user: dict = Depends(acces)):
    """Supprime un BROUILLON. Un ensemble validé (numéroté) n'est jamais supprimé : son numéro ne doit pas disparaître."""
    doc = await lire_ensemble(ensemble, user)
    _modifiable(doc)
    await db.configurateur_couts_ensembles.delete_one({"id": ensemble, "statut": {"$ne": "valide"}})
    return {"ok": True}


# ───────────────────────── Scénarios ─────────────────────────

@router.get("")
async def obtenir(ensemble: str = IdEnsemble, vue: str = "", scenario: int = NumeroScenario,
                  agents: Optional[int] = Query(default=None, ge=1, le=AGENTS_MAX),
                  clients: Optional[int] = Query(default=None, ge=0, le=1_000_000),
                  pieces: Optional[int] = Query(default=None, ge=0, le=PIECES_MAX),
                  mois: Optional[int] = Query(default=None, ge=1, le=120), user: dict = Depends(acces)):
    """Un scénario de l'ensemble. `?vue=consultation` : ce que verrait le client (ni prix de revient ni marge).
    `?agents=&clients=&pieces=&mois=` : simulation de la consultation, jamais enregistrée."""
    doc = await lire_ensemble(ensemble, user)
    config = doc["scenarios"][scenario - 1]
    commun = {"scenario": scenario, "scenarios": _onglets(doc), "ensemble": _resume(doc)}
    if vue == "consultation":
        return {**_vue_consultation(simuler(config, agents, pieces, mois, clients)), **commun}
    return {**_vue(config), "categories": await lire_categories(societe_du_doc(doc)), **commun}


@router.put("")
async def enregistrer(payload: ConfigurationCorps, ensemble: str = IdEnsemble, scenario: int = NumeroScenario,
                      user: dict = Depends(acces)):
    """Enregistre UN scénario d'un ensemble en brouillon (nom, marge, durée, hypothèses, lignes)."""
    for ligne in payload.lignes:
        if ligne.periodicite not in PERIODICITES:
            raise HTTPException(status_code=400, detail="Périodicité inconnue (unique ou mensuel)")
        if ligne.base not in BASES:
            raise HTTPException(status_code=400, detail="Base de quantité inconnue (fixe, agent, client ou pieces)")
    doc = await lire_ensemble(ensemble, user)
    _modifiable(doc)
    actuel = doc["scenarios"][scenario - 1]
    config = {
        "titre": (payload.titre or actuel.get("titre") or "").strip() or f"Devis — {doc.get('client_nom') or ''}",
        "nom": (payload.nom or "").strip() or f"Scénario {LETTRES[scenario - 1]}",
        "agents": payload.agents, "clients": payload.clients, "pieces": payload.pieces,
        "hypotheses": texte_hypotheses(payload.agents, payload.clients, payload.pieces),
        "marge": payload.marge, "mois": payload.mois,
        "lignes": [{"id": x.id or uuid.uuid4().hex[:12], "categorie": x.categorie.strip(), "intitule": x.intitule.strip(),
                    "quantite": x.quantite, "prix_revient": x.prix_revient, "periodicite": x.periodicite, "base": x.base} for x in payload.lignes],
    }
    doc = await ecrire_scenario(doc, scenario, config)
    return {**_vue(config), "categories": await lire_categories(societe_du_doc(doc)), "scenario": scenario, "scenarios": _onglets(doc), "ensemble": _resume(doc)}


@router.put("/hypotheses")
async def enregistrer_hypotheses(payload: HypothesesCorps, ensemble: str = IdEnsemble, scenario: int = NumeroScenario,
                                 user: dict = Depends(acces)):
    """Enregistre seulement durée, agents, clients et pièces d'un scénario (vue de consultation) ; lignes et marge intactes."""
    doc = await lire_ensemble(ensemble, user)
    _modifiable(doc)
    config = dict(doc["scenarios"][scenario - 1])
    config.update({"mois": payload.mois, "agents": payload.agents, "clients": payload.clients, "pieces": payload.pieces,
                   "hypotheses": texte_hypotheses(payload.agents, payload.clients, payload.pieces)})
    doc = await ecrire_scenario(doc, scenario, config)
    return {**_vue_consultation(config), "scenario": scenario, "scenarios": _onglets(doc), "ensemble": _resume(doc)}


@router.post("/copier")
async def copier(ensemble: str = IdEnsemble, source: int = Query(ge=1, le=SCENARIOS_MAX), cible: int = Query(ge=1, le=SCENARIOS_MAX),
                 user: dict = Depends(acces)):
    """Recopie le scénario `source` ENREGISTRÉ dans le scénario `cible` du même ensemble (A vers B, C vers A…) : marge,
    durée, hypothèses et lignes de la cible sont remplacées ; la cible garde son NOM ; la source ne bouge pas."""
    if source == cible:
        raise HTTPException(status_code=400, detail="Choisissez un scénario de destination différent du scénario copié")
    doc = await lire_ensemble(ensemble, user)
    _modifiable(doc)
    origine = doc["scenarios"][source - 1]
    copie = {**origine, "lignes": [dict(x) for x in origine.get("lignes") or []],
             "nom": doc["scenarios"][cible - 1].get("nom") or f"Scénario {LETTRES[cible - 1]}"}
    doc = await ecrire_scenario(doc, cible, copie)
    return {"source": source, "cible": cible, "scenarios": _onglets(doc), "categories": await lire_categories(societe_du_doc(doc))}


@router.post("/reinitialiser")
async def reinitialiser(ensemble: str = IdEnsemble, scenario: int = NumeroScenario, user: dict = Depends(acces)):
    """VIDE ce scénario (lignes, marge et hypothèses remises à zéro ; son nom est gardé ; les deux autres ne bougent pas)."""
    doc = await lire_ensemble(ensemble, user)
    _modifiable(doc)
    actuel = doc["scenarios"][scenario - 1]
    config = {**scenario_vide(scenario, actuel.get("titre") or ""), "nom": actuel.get("nom") or f"Scénario {LETTRES[scenario - 1]}"}
    doc = await ecrire_scenario(doc, scenario, config)
    return {**_vue(config), "categories": await lire_categories(societe_du_doc(doc)), "scenario": scenario, "scenarios": _onglets(doc), "ensemble": _resume(doc)}


# ───────────────────────── Catégories ─────────────────────────

@router.post("/categories")
async def creer_categorie(payload: CategorieCorps, societe: Optional[str] = IdSociete, user: dict = Depends(acces)):
    """Ajoute une catégorie à la liste de la société émettrice (409 si elle existe déjà)."""
    client = societe_de(user, societe)
    nom = payload.nom.strip()
    if not nom:
        raise HTTPException(status_code=400, detail="Le nom de la catégorie est obligatoire")
    if any(_cle(c["nom"]) == _cle(nom) for c in await lire_categories(client)):
        raise HTTPException(status_code=409, detail="Cette catégorie existe déjà")
    await db.configurateur_couts.update_one({"id": _id_categories(client)}, {"$addToSet": {"categories": nom}}, upsert=True)
    return {"categories": await lire_categories(client)}


@router.put("/categories")
async def renommer_categorie(payload: CategorieCorps, societe: Optional[str] = IdSociete, user: dict = Depends(acces)):
    """Renomme une catégorie : les lignes des ensembles en BROUILLON suivent ; les devis validés gardent l'ancien nom."""
    client = societe_de(user, societe)
    ancien, nom = (payload.ancien or "").strip(), payload.nom.strip()
    existantes = await lire_categories(client)
    if not ancien or not any(_cle(c["nom"]) == _cle(ancien) for c in existantes):
        raise HTTPException(status_code=404, detail="Catégorie introuvable")
    if not nom:
        raise HTTPException(status_code=400, detail="Le nom de la catégorie est obligatoire")
    if _cle(nom) != _cle(ancien) and any(_cle(c["nom"]) == _cle(nom) for c in existantes):
        raise HTTPException(status_code=409, detail="Une autre catégorie porte déjà ce nom")
    # Lignes des brouillons : lecture en bloc, puis une écriture par ensemble réellement touché
    async for doc in db.configurateur_couts_ensembles.find({"societe_id": client, "statut": {"$ne": "valide"}}, {"_id": 0, "id": 1, "scenarios": 1}):
        touche = False
        for s in doc.get("scenarios") or []:
            for x in s.get("lignes") or []:
                if _cle(x.get("categorie")) == _cle(ancien):
                    x["categorie"], touche = nom, True
        if touche:
            await db.configurateur_couts_ensembles.update_one({"id": doc["id"]}, {"$set": {"scenarios": doc["scenarios"]}})
    gardees = [c for c in await _categories_enregistrees(client) if _cle(c) != _cle(ancien)] + [nom]
    await db.configurateur_couts.update_one({"id": _id_categories(client)}, {"$set": {"categories": gardees}}, upsert=True)
    return {"categories": await lire_categories(client)}


@router.delete("/categories")
async def supprimer_categorie(nom: str = Query(min_length=1, max_length=60), societe: Optional[str] = IdSociete, user: dict = Depends(acces)):
    """Supprime une catégorie LIBRE (409 tant qu'une ligne d'un ensemble de la société la porte)."""
    client = societe_de(user, societe)
    trouvee = next((c for c in await lire_categories(client) if _cle(c["nom"]) == _cle(nom)), None)
    if not trouvee:
        raise HTTPException(status_code=404, detail="Catégorie introuvable")
    if trouvee["lignes"]:
        raise HTTPException(status_code=409, detail=f"Catégorie utilisée par {trouvee['lignes']} ligne(s) : changez d'abord leur catégorie")
    gardees = [c for c in await _categories_enregistrees(client) if _cle(c) != _cle(nom)]
    await db.configurateur_couts.update_one({"id": _id_categories(client)}, {"$set": {"categories": gardees}}, upsert=True)
    return {"categories": await lire_categories(client)}


# ───────────────────────── Graphiques et impression ─────────────────────────

def resume_graphique(ensemble: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Montants que l'onglet « Graphiques » dessine, pour chacun des 3 scénarios : coût initial, récurrent par mois,
    récurrent sur la durée et coût global. Aucun prix de revient ni marge."""
    resume = []
    for n, config in enumerate(ensemble["scenarios"], start=1):
        calcul = calculer(config)
        g = calcul["global"]
        resume.append({"numero": n, "nom": config.get("nom") or f"Scénario {LETTRES[n - 1]}", "numero_devis": numero_scenario(ensemble, n),
                       "mois": calcul["mois"], "initial": g["initial"], "mensuel": g["mensuel"], "recurrent": g["recurrent"], "total": g["total"]})
    return resume


@router.get("/graphique")
async def graphique(ensemble: str = IdEnsemble, user: dict = Depends(acces)):
    """Coûts ENREGISTRÉS des 3 scénarios de l'ensemble. La page relit cette route toutes les 5 secondes : une seule
    lecture de la base, calcul en mémoire."""
    doc = await lire_ensemble(ensemble, user)
    return {"scenarios": resume_graphique(doc), "ensemble": _resume(doc)}


@router.get("/page")
async def page(ensemble: str = IdEnsemble, version: str = "interne", scenario: int = NumeroScenario,
               agents: Optional[int] = Query(default=None, ge=1, le=AGENTS_MAX),
               clients: Optional[int] = Query(default=None, ge=0, le=1_000_000),
               pieces: Optional[int] = Query(default=None, ge=0, le=PIECES_MAX),
               mois: Optional[int] = Query(default=None, ge=1, le=120), user: dict = Depends(acces)):
    """Page HTML à imprimer d'un scénario : « interne » (prix de revient et marge), « client » (coût et total) ou
    « total » (prix total seulement, avec la simulation éventuelle)."""
    if version not in ("interne", "client", "total"):
        raise HTTPException(status_code=400, detail="Version inconnue (interne, client ou total)")
    doc = await lire_ensemble(ensemble, user)
    config = doc["scenarios"][scenario - 1]
    if version == "total":
        config = simuler(config, agents, pieces, mois, clients)
    return Response(content=page_html(config, version, numero=numero_scenario(doc, scenario)), media_type="text/html; charset=utf-8")


# ───────────────────────── Lot 574 — export et import (fichier commun SAWALI / ALBARKA) ─────────────────────────
# Le fichier exporté est un JSON lisible par les DEUX plateformes : catégories, puis les 3 scénarios avec leurs
# éléments (catégorie, intitulé, quantité, prix de revient, périodicité, base de comptage), marge, durée et hypothèses.
# Il porte les prix de revient et la marge : il suit donc les mêmes droits que l'écran (administrateur, ou superviseur
# pour les seuls ensembles émis par son entreprise).

FORMAT_FICHIER = "configurateur-couts"
VERSION_FICHIER = 1


class LigneImport(BaseModel):
    """Un élément du fichier importé (mêmes bornes que la saisie à l'écran)."""
    categorie: str = Field(min_length=1, max_length=60)
    intitule: str = Field(min_length=1, max_length=160)
    quantite: float = Field(default=1, ge=0, le=1_000_000)
    prix_revient: float = Field(default=0, ge=0, le=10_000_000_000)
    periodicite: str = "unique"
    base: str = "fixe"


class ScenarioImport(BaseModel):
    """Un scénario du fichier : son numéro (1 à 3) dit dans quel scénario ses éléments sont importés."""
    numero: int = Field(ge=1, le=SCENARIOS_MAX)
    nom: str = Field(default="", max_length=40)
    marge: Optional[float] = Field(default=None, ge=0, le=1000)
    mois: Optional[int] = Field(default=None, ge=1, le=120)
    agents: Optional[int] = Field(default=None, ge=1, le=AGENTS_MAX)
    clients: Optional[int] = Field(default=None, ge=0, le=1_000_000)
    pieces: Optional[int] = Field(default=None, ge=0, le=PIECES_MAX)
    lignes: List[LigneImport] = Field(default_factory=list, max_length=LIGNES_MAX)


class FichierImport(BaseModel):
    """Le fichier complet, tel que produit par « Exporter » sur ALBARKA ou sur SAWALI."""
    format: str = ""
    version: int = 1
    origine: str = Field(default="", max_length=40)
    categories: List[str] = Field(default_factory=list, max_length=LIGNES_MAX)
    scenarios: List[ScenarioImport] = Field(default_factory=list, max_length=SCENARIOS_MAX)


def fichier_export(origine: str, scenarios: List[Dict[str, Any]], categories: List[str]) -> Dict[str, Any]:
    """Contenu du fichier exporté : rien d'autre que les catégories, les éléments et leurs coûts (aucun identifiant
    interne, aucun nom de compte), pour qu'il se relise tel quel sur l'autre plateforme."""
    return {"format": FORMAT_FICHIER, "version": VERSION_FICHIER, "origine": origine,
            "exporte_le": datetime.now(timezone.utc).isoformat(), "categories": categories,
            "scenarios": [{"numero": n, "nom": s.get("nom") or f"Scénario {LETTRES[n - 1]}", "marge": s.get("marge") or 0,
                           "mois": s.get("mois") or 12, "agents": s.get("agents"), "clients": s.get("clients"), "pieces": s.get("pieces"),
                           "lignes": [{"categorie": x.get("categorie") or "", "intitule": x.get("intitule") or "",
                                       "quantite": x.get("quantite") or 0, "prix_revient": x.get("prix_revient") or 0,
                                       "periodicite": x.get("periodicite") or "unique", "base": x.get("base") or "fixe"}
                                      for x in s.get("lignes") or []]}
                          for n, s in enumerate(scenarios, start=1)]}


def fusionner_import(cible: Dict[str, Any], source: ScenarioImport) -> Dict[str, int]:
    """Fusionne dans le scénario `cible` (modifié sur place) les éléments du scénario importé.
    Règle du propriétaire (15/12/2026) : un élément dont l'INTITULÉ existe déjà dans le scénario est MIS À JOUR — son
    intitulé (et son identifiant) sont conservés, ses autres champs (catégorie, quantité, prix de revient, périodicité,
    base de comptage) prennent les valeurs du fichier ; il n'est jamais doublé. Les autres éléments sont ajoutés.
    Marge, durée et hypothèses du scénario sont conservées, sauf s'il était vide : il reprend alors celles du fichier."""
    lignes = cible.setdefault("lignes", [])
    etait_vide = not lignes
    connus = {_cle(x.get("intitule")): x for x in lignes}   # intitulé (sans majuscules ni espaces) → ligne en place
    bilan = {"ajoutees": 0, "mises_a_jour": 0, "inchangees": 0}
    for ligne in source.lignes:
        if ligne.periodicite not in PERIODICITES:
            raise HTTPException(status_code=422, detail=f"« {ligne.intitule} » : périodicité attendue unique ou mensuel")
        if ligne.base not in BASES:
            raise HTTPException(status_code=422, detail=f"« {ligne.intitule} » : quantité comptée fixe, agent, client ou pieces")
        cle = _cle(ligne.intitule)
        valeurs = {"categorie": ligne.categorie.strip(), "quantite": ligne.quantite, "prix_revient": ligne.prix_revient,
                   "periodicite": ligne.periodicite, "base": ligne.base}
        en_place = connus.get(cle)
        if en_place is not None:                            # intitulé déjà présent : on met à jour ses autres champs
            change = any(en_place.get(k) != v for k, v in valeurs.items())
            en_place.update(valeurs)
            bilan["mises_a_jour" if change else "inchangees"] += 1
            continue
        lignes.append({"id": uuid.uuid4().hex[:12], "categorie": ligne.categorie.strip(), "intitule": ligne.intitule.strip(),
                       "quantite": ligne.quantite, "prix_revient": ligne.prix_revient, "periodicite": ligne.periodicite, "base": ligne.base})
        connus[cle] = lignes[-1]
        bilan["ajoutees"] += 1
    if len(lignes) > LIGNES_MAX:
        raise HTTPException(status_code=422, detail=f"Scénario {source.numero} : plus de {LIGNES_MAX} lignes après l'import")
    if etait_vide:                                          # scénario vide : il reprend les réglages du fichier
        for champ in ("marge", "mois", "agents", "clients", "pieces"):
            if getattr(source, champ) is not None:
                cible[champ] = getattr(source, champ)
        cible["hypotheses"] = texte_hypotheses(cible.get("agents"), cible.get("clients"), cible.get("pieces"))
    return bilan


def controler_fichier(fichier: FichierImport) -> None:
    """Refuse un fichier qui n'est pas un export du configurateur, ou qui nomme deux fois le même scénario."""
    if fichier.format != FORMAT_FICHIER or fichier.version != VERSION_FICHIER:
        raise HTTPException(status_code=422, detail="Ce fichier n'est pas un export du configurateur de coûts")
    numeros = [s.numero for s in fichier.scenarios]
    if len(numeros) != len(set(numeros)):
        raise HTTPException(status_code=422, detail="Le fichier contient deux fois le même scénario")


@router.get("/export")
async def exporter(ensemble: str = IdEnsemble, user: dict = Depends(acces)):
    """Fichier d'export de l'ensemble ouvert : catégories de la société émettrice, éléments et coûts des 3 scénarios.
    Un ensemble validé s'exporte aussi (lecture seule). Lectures indépendantes : l'ensemble, puis ses catégories."""
    doc = await lire_ensemble(ensemble, user)              # 404 si émis par une autre société que celle du superviseur
    categories = [c["nom"] for c in await lire_categories(societe_du_doc(doc))]
    return Response(content=json.dumps(fichier_export("SAWALI", doc["scenarios"], categories), ensure_ascii=False, indent=2),
                    media_type="application/json; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="configurateur-couts-sawali.json"',
                             "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


@router.post("/import")
async def importer(fichier: FichierImport, ensemble: str = IdEnsemble, scenario: int = NumeroScenario, user: dict = Depends(acces)):
    """Importe dans l'ensemble ouvert (en brouillon) un fichier exporté de SAWALI ou d'ALBARKA : scénario 1 du fichier
    vers le scénario A, 2 vers B, 3 vers C. Un intitulé déjà présent est mis à jour (ses autres champs prennent les valeurs du fichier) ; les éléments nouveaux et
    les catégories nouvelles (liste de la société émettrice) sont ajoutés."""
    controler_fichier(fichier)
    doc = await lire_ensemble(ensemble, user)
    _modifiable(doc)                                       # 409 : un devis validé ne reçoit plus rien
    societe = societe_du_doc(doc)
    # Catégories connues AVANT l'import (comparaison sans majuscules ni espaces), pour compter les nouvelles
    connues = {_cle(c["nom"]) for c in await lire_categories(societe)}
    bilan = {"ajoutees": 0, "mises_a_jour": 0, "inchangees": 0, "categories": 0}
    for source in fichier.scenarios:
        resultat = fusionner_import(doc["scenarios"][source.numero - 1], source)
        for compteur, nombre in resultat.items():
            bilan[compteur] += nombre
    nouvelles: List[str] = []
    for nom in fichier.categories:
        nom = str(nom).strip()[:60]
        if nom and _cle(nom) not in connues:
            connues.add(_cle(nom))
            nouvelles.append(nom)
    bilan["categories"] = len(nouvelles)
    # Deux écritures indépendantes (l'ensemble, la liste des catégories) lancées ensemble
    ecritures = [db.configurateur_couts_ensembles.update_one({"id": doc["id"]}, {"$set": {"scenarios": doc["scenarios"], "modifie_le": _maintenant()}})]
    if nouvelles:
        ecritures.append(db.configurateur_couts.update_one({"id": _id_categories(societe)}, {"$addToSet": {"categories": {"$each": nouvelles}}}, upsert=True))
    await asyncio.gather(*ecritures)
    config = doc["scenarios"][scenario - 1]
    return {**_vue(config), "categories": await lire_categories(societe), "scenario": scenario,
            "scenarios": _onglets(doc), "ensemble": _resume(doc), "import": bilan}
