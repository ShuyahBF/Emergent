# android_loois.py — Lot 475 : API « Loois mobile » (logique pure : requêtes SQL préparées, lecture des résultats, droits, session). Aucun accès réseau.
#
# L'application Android ne parle JAMAIS SQL : elle appelle des fonctions précises (connexion, historique de caisse, détail d'un reçu, reçus à corriger) ; SAWALI fabrique
# lui-même la requête HFSQL (modèles ci-dessous, mêmes noms de tables et de colonnes que Loois : Config.cs, LecteurUtilisateurs.cs, RepositoryRecus.cs) et la fait exécuter par
# UNE machine du client (file de requêtes SQL à distance, lots 439 / 458). La clé « SQL à distance » reste sur SAWALI : elle n'est jamais dans l'APK.
#
# Règles reprises de Loois (CLAUDE.md du dépôt Loois) :
#   - mots de passe comparés tels quels dans la table des utilisateurs (UtilisateurBlg pour Biolog, Utilisateur pour Aizenta) — jamais relus, jamais renvoyés ;
#   - un reçu = ligne de VenteClinique dont la référence commence par « R- » et dont « Mag » n'est pas « SUP » (ou est vide) ;
#   - un caissier ne voit que SES reçus (colonne Machine = son login en MAJUSCULES) ; l'administrateur (SUPERVISEU pour Biolog, AIZ pour Aizenta) et le laboratoire (GroupeLogin = LABO) voient tous les reçus ;
#   - une ligne de reçu « nécessite correction » si la durée de validité PROPRE à sa prestation (Prestations.JoursValidité, via Domaine) est > 0 et DIFFÈRE de celle de la clinique (Clinique.Validité_recu) ;
#   - date d'expiration d'une ligne = date de vente (sans l'heure) + durée effective − 1 seconde.
from __future__ import annotations

import asyncio
import base64
import binascii
import re
import unicodedata
import time
from collections import defaultdict, deque
from datetime import date, datetime, timedelta, timezone
from typing import Any, Deque, Dict, List, Optional, Tuple

PREFIXE_RECU = "R-"
MAX_RECUS = 200                       # une réponse de la file porte 200 lignes au plus
MAX_REFERENCES_PAR_REQUETE = 120      # références dans un « IN (…) » : reste très en dessous des 4000 caractères d'une requête
SESSION_DUREE_S = 8 * 3600            # une session d'utilisateur dure 8 heures
ESSAIS_MAX = 5                        # mots de passe faux autorisés…
ESSAIS_FENETRE_S = 900                # … par appareil ET identifiant sur 15 minutes
_RE_LOGIN = re.compile(r"^[\w .@'-]{1,40}$", re.UNICODE)
_RE_REFERENCE = re.compile(r"^R-[A-Za-z0-9_.-]{1,40}$")
_RE_FACTURE = re.compile(r"^[0-9]{1,6}/[0-9]{4}$")                 # facture d'hospitalisation (Caisse « FCT ») : numéro séquentiel / année, ex. « 0461/2026 »
_RE_JOUR = re.compile(r"^\d{4}-\d{2}-\d{2}$")

# Espaces de travail connus : table des utilisateurs et colonnes (Loois : LecteurUtilisateurs.cs)
ESPACES = {
    "biolog": {"nom": "Biolog", "table": "UtilisateurBlg", "login": "Login", "mdp": "Mot_de_Passe", "autoriser": "AutoriserCorrectionReçu", "groupe": "GroupeLogin",
               "supprimer": "PeutSupprimerRecu", "admin": "SUPERVISEU", "caisse": True},
    "aizenta": {"nom": "Aizenta", "table": "Utilisateur", "login": "Code", "mdp": "Mot de Passe", "autoriser": None, "groupe": None, "supprimer": None, "admin": "AIZ", "caisse": False},
}


def espace_de_la_zone(zone: str) -> Optional[Dict[str, Any]]:
    """Espace de travail d'une zone de lancement : « docx=… » = Biolog, « doc=… » = Aizenta ; « ekol » et le reste : non pris en charge (None). docx est testé AVANT doc."""
    z = (zone or "").strip().lower()
    if z.startswith("docx="):
        return ESPACES["biolog"]
    if z.startswith("doc="):
        return ESPACES["aizenta"]
    return None


def application_de_la_zone(zone: str) -> str:
    """Lot 671 — application visée par une zone, pour la file « SQL à distance » : « biolog », « aizenta » ou vide."""
    espace = espace_de_la_zone(zone)
    return espace["nom"].lower() if espace else ""


# ------------------------------------------------------------------------------------------------------------------------ outils SQL
def echapper(texte: Any) -> str:
    """Texte placé entre apostrophes : les apostrophes sont doublées (jamais de paramètre « ? » avec le fournisseur HFSQL, comme dans Loois)."""
    return str(texte if texte is not None else "").replace("'", "''")


def login_valide(login: str) -> bool:
    return bool(_RE_LOGIN.match(login or ""))


def reference_valide(reference: str) -> bool:
    """Référence d'un reçu de caisse (« R-… ») OU d'une facture d'hospitalisation (« 0461/2026 »)."""
    return bool(_RE_REFERENCE.match(reference or "") or _RE_FACTURE.match(reference or ""))


def est_facture_hospi(reference: str) -> bool:
    """Facture d'hospitalisation : visible de tout caissier (le patient reçoit sa facture puis passe à la caisse — décision du propriétaire)."""
    return bool(_RE_FACTURE.match(reference or ""))


def jour_valide(jour: str) -> Optional[date]:
    if not _RE_JOUR.match(jour or ""):
        return None
    try:
        return datetime.strptime(jour, "%Y-%m-%d").date()
    except ValueError:
        return None


def vrai(valeur: Any) -> bool:
    """Booléen HFSQL lu comme texte : 1, vrai, true, oui…"""
    return str(valeur or "").strip().lower() in ("1", "-1", "true", "vrai", "oui", "o", "t", "yes", "y")


def nombre(valeur: Any) -> float:
    """Nombre lu comme texte HFSQL : espaces (même insécables) retirés, virgule décimale acceptée ; 0 si illisible."""
    t = re.sub(r"[\s  ]", "", str(valeur or "")).replace(",", ".")
    try:
        return float(t)
    except ValueError:
        return 0.0


def date_vente(valeur: Any) -> Optional[datetime]:
    """Date-heure d'un reçu : « AAAAMMJJHHMMSSCCC », « AAAAMMJJ », « AAAA-MM-JJ HH:MM:SS » ou « JJ/MM/AAAA HH:MM:SS » → datetime (None si illisible)."""
    t = str(valeur or "").strip()
    if not t:
        return None
    chiffres = re.sub(r"\D", "", t)
    if re.fullmatch(r"\d{8}(\d{6})?(\d{0,3})?", chiffres) and not re.search(r"[-/:]", t):
        try:
            return datetime.strptime(chiffres[:14].ljust(14, "0"), "%Y%m%d%H%M%S")
        except ValueError:
            return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%d/%m/%Y %H:%M:%S", "%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(t[:19], fmt)
        except ValueError:
            continue
    return None


# ------------------------------------------------------------------------------------------------------------------------ requêtes préparées
def sql_authentifier(espace: Dict[str, Any], login: str, mot_de_passe: str) -> str:
    """Connexion : la ligne de l'utilisateur SEULEMENT si identifiant ET mot de passe correspondent. Le mot de passe n'est jamais sélectionné."""
    colonnes = f"[{espace['login']}]" + (f", [{espace['autoriser']}]" if espace["autoriser"] else "")
    return f"SELECT {colonnes} FROM [{espace['table']}] WHERE [{espace['login']}] = '{echapper(login)}' AND [{espace['mdp']}] = '{echapper(mot_de_passe)}'"


def sql_utilisateur_connu(espace: Dict[str, Any], login: str) -> str:
    """Connexion rapide : la ligne de l'utilisateur (identifiant seul, SANS mot de passe) pour vérifier qu'il existe toujours chez le client."""
    colonnes = f"[{espace['login']}]" + (f", [{espace['autoriser']}]" if espace["autoriser"] else "")
    return f"SELECT {colonnes} FROM [{espace['table']}] WHERE [{espace['login']}] = '{echapper(login)}'"


def sql_colonne_utilisateur(espace: Dict[str, Any], cle: str, login: str) -> Optional[str]:
    """Lecture tolérante d'une colonne de droits (groupe, droit de suppression) pour un identifiant déjà authentifié (None si l'espace n'a pas cette colonne)."""
    colonne = espace.get(cle)
    return f"SELECT [{colonne}] FROM [{espace['table']}] WHERE [{espace['login']}] = '{echapper(login)}'" if colonne else None


def masquer_sql_connexion(espace: Dict[str, Any], login: str) -> str:
    """Texte gardé dans l'historique de la file à la place de la requête de connexion : sans le mot de passe."""
    return f"SELECT [{espace['login']}] FROM [{espace['table']}] WHERE [{espace['login']}] = '(identifiant)' AND [{espace['mdp']}] = '(mot de passe masqué)'"


# Lot 668 : Matricule (n° du patient, TEXTE) ajouté EN FIN de liste, comme dans la passerelle locale de Loois (PasserelleAndroidLogique.ColonnesRecu) : les positions 0 à 8 ne bougent pas.
COLONNES_RECU = "Référence, [Date Vente], [Code Client], Libellé, MontantRéglé, Machine, PPC, PArtAssuré, PArtAssureur, Matricule"


def sql_recus_du_jour(jour: date, caissier: Optional[str]) -> str:
    """Reçus d'une journée (non supprimés), du plus récent au plus ancien ; `caissier` = login en MAJUSCULES, ou None pour tous (Loois : RepositoryRecus.ObtenirRecusRecents)."""
    debut, fin = jour.strftime("%Y%m%d"), (jour + timedelta(days=1)).strftime("%Y%m%d")
    filtre_caissier = f"AND Machine = '{echapper(caissier.upper())}' " if caissier else ""
    return (f"SELECT TOP {MAX_RECUS + 1} {COLONNES_RECU} FROM VenteClinique WHERE Référence LIKE '{PREFIXE_RECU}%' AND (Mag <> 'SUP' OR Mag IS NULL) "
            f"{filtre_caissier}AND [Date Vente] >= '{debut}' AND [Date Vente] < '{fin}' ORDER BY [Date Vente] DESC, Référence DESC")


_FILTRE_RECUS = "Référence LIKE '" + PREFIXE_RECU + "%' AND (Mag <> 'SUP' OR Mag IS NULL)"


def sql_agregat_par_caissier(jour: date) -> str:
    """Tableau de bord : nombre de reçus et montant réglé PAR CAISSIER pour un jour (totaux calculés par la base, jamais 200 lignes à additionner)."""
    debut, fin = jour.strftime("%Y%m%d"), (jour + timedelta(days=1)).strftime("%Y%m%d")
    return f"SELECT Machine, COUNT(*), SUM(MontantRéglé) FROM VenteClinique WHERE {_FILTRE_RECUS} AND [Date Vente] >= '{debut}' AND [Date Vente] < '{fin}' GROUP BY Machine"


def sql_agregat_jour(jour: date) -> str:
    """Nombre de reçus et montant réglé d'un jour (courbe des 7 derniers jours)."""
    debut, fin = jour.strftime("%Y%m%d"), (jour + timedelta(days=1)).strftime("%Y%m%d")
    return f"SELECT COUNT(*), SUM(MontantRéglé) FROM VenteClinique WHERE {_FILTRE_RECUS} AND [Date Vente] >= '{debut}' AND [Date Vente] < '{fin}'"


def sql_entete_recu(reference: str) -> str:
    return f"SELECT {COLONNES_RECU} FROM VenteClinique WHERE Référence = '{echapper(reference)}'"


def sql_infos_recu(reference: str) -> str:
    """Informations d'un reçu en plus de son entête (lot 490) : VID (code du vendeur), Réglé, Visée, montant réglé. Lues À PART : si cette lecture échoue, le reste du reçu s'affiche quand même."""
    return f"SELECT [Code Vendeur], [Réglé], [Visée], MontantRéglé, Montant FROM VenteClinique WHERE Référence = '{echapper(reference)}'"


def lire_infos_recu(lignes: List[List[Any]]) -> Dict[str, Any]:
    """Résultat de `sql_infos_recu` → {vid, regle, vise, montant_regle} (lecture PAR POSITION). Aucune ligne : champs vides (None = « inconnu », jamais « non »)."""
    if not lignes:
        return {"vid": "", "regle": None, "vise": None, "montant_regle": None, "montant_total": None}
    l = lignes[0]
    return {"vid": _cellule(l, 0), "regle": vrai(_cellule(l, 1)) if _cellule(l, 1) != "" else None, "vise": vrai(_cellule(l, 2)) if _cellule(l, 2) != "" else None,
            "montant_regle": nombre(_cellule(l, 3)) if _cellule(l, 3) != "" else None,
            "montant_total": nombre(_cellule(l, 4)) if _cellule(l, 4) != "" else None}      # Montant = TOTAL du reçu = part assuré + part assureur


_RE_NUMERO = re.compile(r"^(?:R-?)?\s*([0-9]{3,20})$", re.IGNORECASE)
MAX_RESULTATS_RECHERCHE = 8


def numero_recherche(saisie: str) -> Optional[Dict[str, str]]:
    """Ce que l'utilisateur tape pour retrouver un reçu : « R-202630889 », « 202630889 » ou seulement la fin « 30889 » (3 chiffres au moins).
    Rend la référence EXACTE possible (« R-… ») et les chiffres pour une recherche par fin de numéro ; None si la saisie n'est pas un numéro de reçu."""
    t = re.sub(r"\s+", "", (saisie or "")).upper()
    f = _RE_FACTURE.match(t)
    if f:                                                                   # facture d'hospitalisation : « 0461/2026 » (ou « 461/2026 », complétée à 4 chiffres)
        numero, annee = t.split("/")
        return {"chiffres": "", "reference": f"{numero.zfill(4)}/{annee}", "facture": "1", "sans_zero": f"{int(numero)}/{annee}"}
    m = _RE_NUMERO.match(t)
    if not m:
        return None
    chiffres = m.group(1)
    return {"chiffres": chiffres, "reference": PREFIXE_RECU + chiffres}


def sql_recherche_facture(reference: str, sans_zero: str) -> str:
    """Facture d'hospitalisation par son numéro EXACT (« 0461/2026 », ou la même sans zéros de tête) ; deux valeurs contrôlées par `numero_recherche` (chiffres et « / » seulement)."""
    return (f"SELECT TOP {MAX_RESULTATS_RECHERCHE} {COLONNES_RECU} FROM VenteClinique WHERE Référence IN ('{echapper(reference)}', '{echapper(sans_zero)}') "
            f"AND (Mag <> 'SUP' OR Mag IS NULL) ORDER BY [Date Vente] DESC")


def sql_recherche_recu(chiffres: str) -> str:
    """Reçus (non supprimés) dont le numéro est exactement « R-<chiffres> » OU se termine par ces chiffres : du plus récent au plus ancien, 8 au plus. `chiffres` ne contient que des chiffres (contrôlé)."""
    return (f"SELECT TOP {MAX_RESULTATS_RECHERCHE} {COLONNES_RECU} FROM VenteClinique WHERE Référence LIKE '{PREFIXE_RECU}%{echapper(chiffres)}' AND (Mag <> 'SUP' OR Mag IS NULL) "
            f"ORDER BY [Date Vente] DESC, Référence DESC")


def _decimal_sql(v: float) -> str:
    """Nombre écrit pour HFSQL : point décimal, 2 décimales, jamais de notation scientifique (le nombre est contrôlé avant)."""
    return f"{round(float(v), 2):.2f}"


def parts_deduites(total: float, part_assure: Optional[float], part_assureur: Optional[float]) -> Tuple[float, float]:
    """Lots 493-495 — parts d'un reçu pris en charge : TOTAL = part assuré + part assureur. DEPUIS LE 27/11/2026 (décision du propriétaire : « ne jamais recalculer les parts pour le moment ») il n'y a
    AUCUNE déduction automatique : les DEUX parts doivent être données, chacune entre 0 et le total, et leur somme doit faire le total (à 1 centime près). Lève ValueError (message clair) sinon.
    (Le nom de la fonction est gardé pour ne pas casser les appelants.)"""
    if part_assure is None and part_assureur is None:
        raise ValueError("aucune part")
    if part_assure is None or part_assureur is None:
        raise ValueError("Donnez les deux parts (assuré ET assureur) : aucune part n'est recalculée automatiquement.")
    if total is None or total < 0:
        raise ValueError("Le montant total du reçu est inconnu : impossible de contrôler les parts.")
    for nom, v in (("part assuré", part_assure), ("part assureur", part_assureur)):
        if v != v or v < 0 or v > total + 0.005:
            raise ValueError(f"La {nom} doit être comprise entre 0 et le montant total ({total:g}).")
    if abs(part_assure + part_assureur - total) > 0.01:
        raise ValueError(f"Part assuré + part assureur doivent faire le montant total ({total:g}).")
    return round(part_assure, 2), round(part_assureur, 2)


def date_vente_valide(jour: str, aujourdhui: date) -> date:
    """Lot 494 — nouvelle date de vente d'un reçu : « AAAA-MM-JJ », jamais APRÈS la date système (la date du jour du serveur). Lève ValueError avec un message clair."""
    j = jour_valide(jour)
    if j is None:
        raise ValueError("Date invalide : AAAA-MM-JJ.")
    if j > aujourdhui:
        raise ValueError(f"La date de vente ne peut pas dépasser la date du jour ({aujourdhui.strftime('%d/%m/%Y')}).")
    return j


def sql_modifier_recu(reference: str, regle: Optional[bool], vise: Optional[bool], part_assure: Optional[float] = None, part_assureur: Optional[float] = None,
                      date_vente: Optional[datetime] = None) -> str:
    """Lots 492-494 — UNIQUEMENT « Réglé », « Visée », les deux parts (« PArtAssuré », « PArtAssureur ») et la date de vente (« Date Vente », jamais dans le futur) d'UN reçu (WHERE sur sa référence exacte, contrôlée) ; jamais le montant total ni une autre colonne.
    Au moins une valeur doit être donnée (sinon ValueError) ; les booléens HFSQL s'écrivent 1 / 0 ; les deux parts sont toujours écrites ENSEMBLE (déjà équilibrées par `parts_deduites`)."""
    morceaux = []
    if regle is not None:
        morceaux.append(f"[Réglé] = {1 if regle else 0}")
    if vise is not None:
        morceaux.append(f"[Visée] = {1 if vise else 0}")
    if (part_assure is None) != (part_assureur is None):
        raise ValueError("les deux parts doivent être données ensemble")
    if part_assure is not None:
        morceaux.append(f"[PArtAssuré] = {_decimal_sql(part_assure)}")
        morceaux.append(f"[PArtAssureur] = {_decimal_sql(part_assureur)}")
    if date_vente is not None:
        morceaux.append(f"[Date Vente] = '{date_vente.strftime('%Y%m%d%H%M%S')}000'")                      # même format que la lecture : AAAAMMJJHHMMSSmmm (l'HEURE de la vente est gardée)
    if not morceaux:
        raise ValueError("aucune modification")
    return f"UPDATE VenteClinique SET {', '.join(morceaux)} WHERE Référence = '{echapper(reference)}'"


def sql_lignes_recu(reference: str) -> str:
    return f"SELECT [Code Produit], Realisé_par, Domaine, [Qte Livrée], [Prix Cession] FROM A_Acheté WHERE Référence = '{echapper(reference)}'"


def sql_designations(codes: List[str]) -> Optional[str]:
    liste = ",".join(f"'{echapper(c)}'" for c in codes[:100])
    return f"SELECT [Code Produit], Libellé FROM ProduitClinique WHERE [Code Produit] IN ({liste})" if codes else None


def sql_medecins(ids: List[str]) -> Optional[str]:
    liste = ",".join(f"'{echapper(i)}'" for i in ids[:100])
    return f"SELECT IDMédecin, Nom, Prénoms FROM MédecinT WHERE IDMédecin IN ({liste})" if ids else None


# ------------------------------------------------------------------------------------------------------------------------ lot 510 : comptes des médecins (table MédecinT)
# Colonnes lues PAR POSITION : IDMédecin (« Appelation / Code / Matricule », 00009), Titre, Nom, Prénoms, Adresse, Téléphone, Cellulaire, E_Mail, Domaine (spécialité), EnActivité, Commission, Retenue.
# Écriture : seulement ces colonnes (jamais _Synchro, IdentitéChaine, durée de session ni agenda : gérés par le logiciel WinDev). Réservé au superviseur (voir routes).
COLONNES_MEDECIN = "IDMédecin, Titre, Nom, Prénoms, Adresse, Téléphone, Cellulaire, E_Mail, Domaine, EnActivité, Commission, Retenue"
LIMITES_MEDECIN = {"titre": 10, "nom": 30, "prenoms": 50, "adresse": 260, "telephone": 15, "cellulaire": 10, "email": 60, "domaine": 50}
MAX_MEDECINS = 400


def sql_liste_medecins() -> str:
    return f"SELECT {COLONNES_MEDECIN} FROM MédecinT"


def sql_recherche_medecins(texte: str) -> str:
    """Quand la liste complète dépasse ce que le client renvoie (200 lignes), la recherche est faite par HFSQL (texte : lettres et chiffres seulement)."""
    t = echapper("".join(c for c in str(texte or "") if c.isalnum() or c in " -")[:30])
    return f"SELECT {COLONNES_MEDECIN} FROM MédecinT WHERE Nom LIKE '%{t}%' OR [Prénoms] LIKE '%{t}%' OR IDMédecin LIKE '%{t}%' OR Domaine LIKE '%{t}%'"


def sql_medecins_nom_proche(nom: str) -> str:
    """Contrôle de doublon quand la liste est tronquée : médecins dont le nom commence comme celui donné (3 premières lettres), comparés ensuite sans accents."""
    t = echapper("".join(c for c in str(nom or "") if c.isalnum())[:3])
    return f"SELECT {COLONNES_MEDECIN} FROM MédecinT WHERE Nom LIKE '{t}%'"


def sql_dernier_identifiant_medecin() -> str:
    return "SELECT MAX(IDMédecin) FROM MédecinT WHERE IDMédecin LIKE '0%'"


def sql_domaines_medecin() -> str:
    """Spécialités (propriétaire, 30/11/2026) : table « Prestations ». MédecinT.Domaine enregistre le code (champ « Prestation ») ; l'écran affiche l'INTITULÉ."""
    return "SELECT Prestation, [Intitulé] FROM Prestations"


def sql_domaines_secours() -> str:
    """Secours si « Prestations » ne rend rien (base d'un autre client) : la table « Domaine » (le nom sert de code ET d'intitulé)."""
    return "SELECT Domaine, Domaine FROM Domaine"


def lire_domaines(lignes: List[List[Any]]) -> List[Dict[str, str]]:
    """Lignes (code, intitulé) → [{code, libelle}] sans doublon de code, triées par intitulé (sans tenir compte des accents ni de la casse) ; un intitulé vide reprend le code."""
    par_code: Dict[str, str] = {}
    for l in lignes:
        code = _cellule(l, 0)
        if code and code not in par_code:
            par_code[code] = _cellule(l, 1) or code
    return sorted(({"code": c, "libelle": t} for c, t in par_code.items()), key=lambda d: identite_normalisee(d["libelle"], ""))


def avec_libelles(medecins: List[Dict[str, Any]], domaines: List[Dict[str, str]]) -> List[Dict[str, Any]]:
    """Ajoute `domaine_libelle` (intitulé de la prestation) à chaque médecin ; un code inconnu s'affiche tel quel."""
    table = {d["code"]: d["libelle"] for d in domaines}
    for m in medecins:
        m["domaine_libelle"] = table.get(m["domaine"], m["domaine"])
    return medecins


def sql_un_medecin(identifiant: str) -> str:
    return f"SELECT {COLONNES_MEDECIN} FROM MédecinT WHERE IDMédecin = '{echapper(identifiant)}'"


def lire_medecins(lignes: List[List[Any]]) -> List[Dict[str, Any]]:
    """Lignes de `sql_liste_medecins` → médecins pour l'écran (lecture par position ; décimaux tolérants à la virgule)."""
    sortie = []
    for l in lignes:
        sortie.append({"id": _cellule(l, 0), "titre": _cellule(l, 1), "nom": _cellule(l, 2), "prenoms": _cellule(l, 3), "adresse": _cellule(l, 4), "telephone": _cellule(l, 5),
                       "cellulaire": _cellule(l, 6), "email": _cellule(l, 7), "domaine": _cellule(l, 8), "en_activite": vrai(_cellule(l, 9)),
                       "commission": nombre(_cellule(l, 10)), "retenue": nombre(_cellule(l, 11))})
    return sortie


def identite_normalisee(nom: Any, prenoms: Any) -> str:
    """« Zongo », « ZONGO » et « Zôngo » donnent la même identité ; espaces multiples et ponctuation ignorés (sert à refuser un doublon)."""
    import unicodedata
    texte = unicodedata.normalize("NFD", f"{nom or ''} {prenoms or ''}")
    texte = "".join(c for c in texte if unicodedata.category(c) != "Mn").upper()
    return " ".join("".join(c if c.isalnum() else " " for c in texte).split())


def medecin_doublon(nom: Any, prenoms: Any, medecins: List[Dict[str, Any]], sauf_id: str = "") -> Optional[Dict[str, Any]]:
    """Médecin existant de même nom ET prénoms (hors lui-même quand on le modifie), ou None."""
    cible = identite_normalisee(nom, prenoms)
    for m in medecins:
        if sauf_id and m["id"] == sauf_id:
            continue
        if identite_normalisee(m["nom"], m["prenoms"]) == cible:
            return m
    return None


def prochain_identifiant_medecin(medecins: List[Dict[str, Any]]) -> str:
    """Prochain code numérique sur 5 chiffres (00019 après 00018) ; les codes non numériques (« . ») sont ignorés."""
    numeros = [int(m["id"]) for m in medecins if m["id"].isdigit()]
    return f"{(max(numeros) + 1 if numeros else 1):05d}"


def medecin_valide(corps: Dict[str, Any]) -> Dict[str, Any]:
    """Champs d'un médecin contrôlés (ValueError avec un message clair) : nom obligatoire, longueurs des colonnes HFSQL, e-mail plausible, taux entre 0 et 100, aucun saut de ligne."""
    propre: Dict[str, Any] = {}
    for cle, maxi in LIMITES_MEDECIN.items():
        v = " ".join(str(corps.get(cle) or "").split()) if cle != "adresse" else str(corps.get(cle) or "").replace("\r", " ").replace("\n", " ").strip()
        if len(v) > maxi:
            raise ValueError(f"« {cle} » est trop long ({maxi} caractères au plus).")
        propre[cle] = v
    if not propre["nom"]:
        raise ValueError("Le nom du médecin est obligatoire.")
    if propre["email"] and not re.match(r"^[^@\s']+@[^@\s']+\.[^@\s']+$", propre["email"]):
        raise ValueError("Adresse e-mail invalide.")
    for cle in ("commission", "retenue"):
        v = corps.get(cle)
        v = 0.0 if v in (None, "") else float(v)
        if not (0 <= v <= 100) or v != v:
            raise ValueError(f"« {cle} » doit être un pourcentage entre 0 et 100.")
        propre[cle] = v
    propre["en_activite"] = bool(corps.get("en_activite", True))
    return propre


def sql_inserer_medecin(identifiant: str, m: Dict[str, Any]) -> str:
    return ("INSERT INTO MédecinT (IDMédecin, Titre, Nom, [Prénoms], Adresse, [Téléphone], Cellulaire, E_Mail, Domaine, [EnActivité], Commission, Retenue) VALUES ("
            f"'{echapper(identifiant)}', '{echapper(m['titre'])}', '{echapper(m['nom'])}', '{echapper(m['prenoms'])}', '{echapper(m['adresse'])}', '{echapper(m['telephone'])}', "
            f"'{echapper(m['cellulaire'])}', '{echapper(m['email'])}', '{echapper(m['domaine'])}', {1 if m['en_activite'] else 0}, {_decimal_sql(m['commission'])}, {_decimal_sql(m['retenue'])})")


def sql_modifier_medecin(identifiant: str, m: Dict[str, Any]) -> str:
    return (f"UPDATE MédecinT SET Titre = '{echapper(m['titre'])}', Nom = '{echapper(m['nom'])}', [Prénoms] = '{echapper(m['prenoms'])}', Adresse = '{echapper(m['adresse'])}', "
            f"[Téléphone] = '{echapper(m['telephone'])}', Cellulaire = '{echapper(m['cellulaire'])}', E_Mail = '{echapper(m['email'])}', Domaine = '{echapper(m['domaine'])}', "
            f"[EnActivité] = {1 if m['en_activite'] else 0}, Commission = {_decimal_sql(m['commission'])}, Retenue = {_decimal_sql(m['retenue'])} WHERE IDMédecin = '{echapper(identifiant)}'")


def sql_activite_medecin(identifiant: str, actif: bool) -> str:
    return f"UPDATE MédecinT SET [EnActivité] = {1 if actif else 0} WHERE IDMédecin = '{echapper(identifiant)}'"


def sql_supprimer_medecin(identifiant: str) -> str:
    return f"DELETE FROM MédecinT WHERE IDMédecin = '{echapper(identifiant)}'"


def sql_usage_medecin_lignes(identifiant: str) -> str:
    return f"SELECT COUNT(*) FROM A_Acheté WHERE Realisé_par = '{echapper(identifiant)}'"


def sql_usage_medecin_jour(identifiant: str) -> str:
    return f"SELECT COUNT(*) FROM MédecinsDuJour WHERE IDMédecin = '{echapper(identifiant)}'"


def identifiant_medecin_valide(identifiant: Any) -> bool:
    return bool(re.match(r"^[A-Za-z0-9_-]{1,20}$", str(identifiant or "")))


# ------------------------------------------------------------------------------------------------------------------------ lot 513 : menu « Tiers » = tables Assurance et PreneurC
# Écrans calqués sur les captures de Biolog (02/12/2026) : « FICHE d'un Preneur en charge/Souscripteur », « Liste des Preneurs en Charge/Souscripteurs », « FICHE ASSURANCE », « Liste des Compagnies d'Assurance ».
# Réservé au SUPERVISEUR de Biolog. Le CODE est ATTRIBUÉ AUTOMATIQUEMENT (champ grisé dans Biolog) : le nom SANS son pourcentage final (« AFDC 80% » → « AFDC »), puis avec le pourcentage
# (« AIR BURKINA100 ») si ce code existe déjà, puis avec un numéro. Jamais modifiable ensuite. Pas de suppression ; EstActif n'est pas touché (mis à 1 à la création).
# Chaque champ : (clé, colonne HFSQL, genre, limite, modifiable). Colonnes lues PAR POSITION, dans l'ordre de la liste. Les paramètres de facturation (frais de traitement des bons, part assuré fixe, plafond,
# limite de bons, type de prise en charge) sont LUS (colonnes des listes de Biolog) mais jamais écrits ici : ils ne sont pas dans la fiche de Biolog.
TIERS = {
    "assurance": {"table": "Assurance", "cle": "Assurance", "libelle": "assurance", "champs": [
        ("id", "Assurance", "txt", 19, False), ("nom", "Nom", "txt", 60, True), ("adresse", "Adresse", "txt", 260, True), ("telephone", "[Téléphone]", "txt", 15, True),
        ("fax", "Fax", "txt", 10, True), ("email", "EMail", "txt", 50, True), ("ppc", "PPC", "int", 100, True), ("rccm", "FN_RCCM", "txt", 50, True), ("ifu", "FN_IFU", "txt", 50, True),
        ("penalites", "[avecPénalitésRetardPaiement]", "bool", 0, True), ("date_effet", "[DateEffetCalculPénalités]", "date", 0, True), ("pct_penalite", "[pourcPénalitéRetard]", "num", 100, True)]},
    "preneur": {"table": "PreneurC", "cle": "Code_PreneurC", "libelle": "preneur en charge", "champs": [
        ("id", "Code_PreneurC", "txt", 19, False), ("nom", "Nom", "txt", 60, True), ("telephone", "[Téléphone]", "txt", 15, True), ("fax", "Fax", "txt", 10, True), ("email", "EMail", "txt", 50, True),
        ("ppc", "PPC", "int", 100, True), ("code_assurance", "Code_Assurance", "txt", 50, True), ("raison_sociale", "FN_Raison_Sociale", "txt", 260, True), ("forme_juridique", "FN_FormeJuridique", "txt", 50, True),
        ("adresse_geo", "FN_AdresseGeo", "txt", 500, True), ("rccm", "RCCM", "txt", 20, True), ("ifu", "IFU", "txt", 15, True), ("regime", "FN_RegimeImposition", "txt", 50, True),
        ("division", "FN_DivisionFiscale", "txt", 100, True), ("type_ppc", "TypePPC", "txt", 3, True),
        # lecture seule (colonnes des listes de Biolog)
        ("frais_bon", "Frais_Traitement_Bon", "num", 0, False), ("part_fixe", "Part_Assure_Fixe", "num", 0, False), ("plafond", "PlafondConsultation", "num", 0, False),
        ("limite_bons", "[LimiteBons_Relevé]", "int", 0, False)]},
}
# Type Prise en Charge (liste de la fiche d'un preneur dans Biolog, capture du propriétaire 05/12/2026) : code enregistré dans TypePPC → libellé affiché
TYPES_PPC = {"INT": "INTERNE", "BON": "BON NORMAL", "EXT": "EXTERNE"}
# Colonnes écrites EN PLUS (même valeur que le champ donné) : le fiscal « FN_ » doublonne RCCM / IFU chez le preneur (ceux de Biolog sont lus dans l'un ou l'autre selon l'écran)
DOUBLONS_PRENEUR = {"rccm": "FN_RCCM", "ifu": "FN_IFU"}
MAX_TIERS = 400


def tiers_type_valide(t: Any) -> bool:
    return t in TIERS


def _colonnes(t: str) -> List[str]:
    return [c[1] for c in TIERS[t]["champs"]]


PAGE_TIERS = 200        # le client SQL à distance ne renvoie que 200 lignes par requête : les listes se lisent PAR PAGES (LIMIT … OFFSET), comme l'historique des reçus de Loois


def sql_liste_tiers(t: str, decalage: int = 0, recherche: str = "") -> str:
    """Une PAGE de la liste, triée par nom (tri stable : indispensable à la pagination). `recherche` : lettres, chiffres, espace et tiret seulement, cherchés dans le nom ET le code par HFSQL (toute la table, pas seulement les pages lues)."""
    d = TIERS[t]
    filtre = ""
    x = echapper("".join(c for c in str(recherche or "") if c.isalnum() or c in " -")[:30])
    if x:
        filtre = f" WHERE Nom LIKE '%{x}%' OR {d['cle']} LIKE '%{x}%'"
    return f"SELECT {', '.join(_colonnes(t))} FROM {d['table']}{filtre} ORDER BY Nom LIMIT {PAGE_TIERS} OFFSET {max(0, int(decalage))}"


def sql_souscripteurs(decalage: int = 0) -> str:
    """Preneurs rattachés à une assurance (« Liste des Souscripteurs Affiliés »), par pages : code, nom, téléphone, PPC, plafond, code de l'assurance."""
    return (f"SELECT Code_PreneurC, Nom, [Téléphone], PPC, PlafondConsultation, Code_Assurance FROM PreneurC WHERE Code_Assurance <> '' ORDER BY Nom LIMIT {PAGE_TIERS} OFFSET {max(0, int(decalage))}")


def lire_souscripteurs(lignes: List[List[Any]]) -> List[Dict[str, Any]]:
    return [{"id": _cellule(l, 0), "nom": _cellule(l, 1), "telephone": _cellule(l, 2), "ppc": int(round(nombre(_cellule(l, 3)))), "plafond": nombre(_cellule(l, 4)), "code_assurance": _cellule(l, 5)} for l in lignes]


def sql_nom_proche_tiers(t: str, nom: str) -> str:
    """Contrôle de doublon quand la liste est tronquée : noms commençant comme celui donné (3 premières lettres), comparés ensuite sans accents."""
    d = TIERS[t]
    x = echapper("".join(c for c in str(nom or "") if c.isalnum())[:3])
    return f"SELECT {', '.join(_colonnes(t))} FROM {d['table']} WHERE Nom LIKE '{x}%'"


def sql_un_tiers(t: str, code: str) -> str:
    d = TIERS[t]
    return f"SELECT {', '.join(_colonnes(t))} FROM {d['table']} WHERE {d['cle']} = '{echapper(code)}'"


def date_hfsql(v: Any) -> str:
    """Date HFSQL lue (« 20260115 », « 2026-01-15 », avec heure éventuelle) → « 2026-01-15 » ; vide ou « 00000000 » → ""."""
    t = re.sub(r"\D", "", str(v or ""))[:8]
    if len(t) < 8 or t == "00000000":
        return ""
    return f"{t[:4]}-{t[4:6]}-{t[6:8]}"


def lire_tiers(t: str, lignes: List[List[Any]]) -> List[Dict[str, Any]]:
    """Lignes de `sql_liste_tiers` → fiches pour l'écran (lecture par position, décimaux tolérants à la virgule, booléens HFSQL, dates normalisées)."""
    sortie = []
    for l in lignes:
        f: Dict[str, Any] = {}
        for i, (cle, _col, genre, _lim, _mod) in enumerate(TIERS[t]["champs"]):
            v = _cellule(l, i)
            f[cle] = int(round(nombre(v))) if genre == "int" else nombre(v) if genre == "num" else vrai(v) if genre == "bool" else date_hfsql(v) if genre == "date" else v
        sortie.append(f)
    return sortie


def code_tiers_valide(code: Any) -> bool:
    """Code d'un tiers : 1 à 19 caractères imprimables (espaces permis à l'intérieur : « AIR BURKINA », « A C I »), sans espace au début ni à la fin."""
    c = str(code or "")
    return 1 <= len(c) <= 19 and c == c.strip() and c.isprintable()


def candidats_code(nom: str, ppc: int) -> List[str]:
    """Codes proposés dans l'ordre (le premier libre est retenu) : le nom sans son pourcentage final, puis avec le pourcentage collé (« AIR BURKINA100 »), puis avec un numéro. 19 caractères au plus."""
    base = re.sub(r"\s*\d{1,3}\s*%\s*$", "", " ".join(str(nom or "").upper().split())).strip()
    if not base:
        base = " ".join(str(nom or "").upper().split())
    def avec(suffixe: str) -> str:
        return (base[: 19 - len(suffixe)].rstrip() + suffixe)[:19]
    sortie, vus = [], set()
    for c in [avec(""), avec(str(int(ppc))), *[avec(f"{ppc}-{n}") for n in range(2, 9)]]:
        if c and c not in vus and code_tiers_valide(c):
            vus.add(c); sortie.append(c)
    return sortie


def tiers_doublon(nom: Any, fiches: List[Dict[str, Any]], sauf_id: str = "") -> Optional[Dict[str, Any]]:
    """Fiche existante de même nom (sans tenir compte des accents, majuscules, ponctuation), hors elle-même quand on la modifie, ou None."""
    cible = identite_normalisee(nom, "")
    for f in fiches:
        if sauf_id and f["id"] == sauf_id:
            continue
        if identite_normalisee(f["nom"], "") == cible:
            return f
    return None


def tiers_valide(t: str, corps: Dict[str, Any]) -> Dict[str, Any]:
    """Champs modifiables contrôlés (ValueError avec un message clair) : nom obligatoire, longueurs des colonnes HFSQL, e-mail plausible, PPC entier de 0 à 100, pénalités, aucun saut de ligne."""
    propre: Dict[str, Any] = {}
    for cle, _col, genre, limite, modifiable in TIERS[t]["champs"]:
        if not modifiable:
            continue
        v = corps.get(cle)
        if genre == "txt":
            v = str(v or "").replace("\r", " ").replace("\n", " ")
            v = v.strip() if cle in ("adresse", "adresse_geo") else " ".join(v.split())
            maxi = limite
            if t == "preneur" and cle in ("rccm", "ifu"):
                maxi = limite                                      # même limite que la colonne de la table (RCCM 20, IFU 15)
            if len(v) > maxi:
                raise ValueError(f"« {cle} » est trop long ({maxi} caractères au plus).")
            propre[cle] = v
        elif genre == "int":
            x = 0.0 if v in (None, "") else float(v)
            if not (0 <= x <= 100) or x != x or x != int(x):
                raise ValueError("Le pourcentage de prise en charge (PPC) est un nombre entier entre 0 et 100.")
            propre[cle] = int(x)
        elif genre == "num":
            x = 15.0 if v in (None, "") else float(v)
            if not (0 <= x <= 100) or x != x:
                raise ValueError("Le pourcentage de pénalité de retard est un nombre entre 0 et 100.")
            propre[cle] = x
        elif genre == "bool":
            propre[cle] = bool(v)
        elif genre == "date":
            d = str(v or "").strip()
            if d and not re.match(r"^\d{4}-\d{2}-\d{2}$", d):
                raise ValueError("Date d'effet : écrivez-la AAAA-MM-JJ (ex. 2026-01-31).")
            if d:
                try:
                    datetime.strptime(d, "%Y-%m-%d")
                except ValueError:
                    raise ValueError("Date d'effet invalide.")
            propre[cle] = d
    if t == "preneur" and propre.get("type_ppc") and propre["type_ppc"] not in TYPES_PPC:
        raise ValueError("Type Prise en Charge : choisissez INTERNE, BON NORMAL ou EXTERNE.")
    if not propre["nom"]:
        raise ValueError("Le nom est obligatoire.")
    if propre.get("email") and not re.match(r"^[^@\s']+@[^@\s']+\.[^@\s']+$", propre["email"]):
        raise ValueError("Adresse e-mail invalide.")
    return propre


def _valeur_sql(genre: str, v: Any) -> str:
    if genre == "bool":
        return "1" if v else "0"
    if genre == "int":
        return str(int(v))
    if genre == "num":
        return _decimal_sql(v)
    if genre == "date":
        return "'" + str(v).replace("-", "") + "'"
    return f"'{echapper(v)}'"


def _ecritures(t: str, d: Dict[str, Any]) -> List[Tuple[str, str]]:
    """(colonne, valeur SQL) à écrire : les champs modifiables (la date d'effet vide n'est PAS écrite : colonne laissée telle quelle), plus les doublons FN_ du preneur."""
    sortie: List[Tuple[str, str]] = []
    for cle, col, genre, _lim, modifiable in TIERS[t]["champs"]:
        if not modifiable or (genre == "date" and not d.get(cle)) or (cle == "type_ppc" and not d.get(cle)):
            continue                                         # date d'effet vide, ou type de prise en charge non précisé : colonne laissée telle quelle
        sortie.append((col, _valeur_sql(genre, d[cle])))
        if t == "preneur" and cle in DOUBLONS_PRENEUR:
            sortie.append((DOUBLONS_PRENEUR[cle], _valeur_sql(genre, d[cle])))
    return sortie


def sql_inserer_tiers(t: str, code: str, d: Dict[str, Any]) -> str:
    spec = TIERS[t]
    ecr = [(spec["cle"], f"'{echapper(code)}'")] + _ecritures(t, d) + [("EstActif", "1")]
    return f"INSERT INTO {spec['table']} ({', '.join(c for c, _ in ecr)}) VALUES ({', '.join(v for _, v in ecr)})"


def sql_modifier_tiers(t: str, code: str, d: Dict[str, Any]) -> str:
    spec = TIERS[t]
    return f"UPDATE {spec['table']} SET {', '.join(f'{c} = {v}' for c, v in _ecritures(t, d))} WHERE {spec['cle']} = '{echapper(code)}'"


def sql_validite_clinique() -> str:
    return "SELECT Validité_recu FROM Clinique"


def sql_prestations() -> str:
    return "SELECT Prestation, JoursValidité FROM Prestations WHERE JoursValidité > 0"


def sql_domaines(references: List[str]) -> Optional[str]:
    liste = ",".join(f"'{echapper(r)}'" for r in references[:MAX_REFERENCES_PAR_REQUETE])
    return f"SELECT Référence, Domaine FROM A_Acheté WHERE Référence IN ({liste})" if references else None


# ------------------------------------------------------------------------------------------------------------------------ lecture des résultats
def _cellule(ligne: List[Any], i: int) -> str:
    return str(ligne[i]).strip() if i < len(ligne) and ligne[i] is not None else ""


def lire_recus(lignes: List[List[Any]]) -> List[Dict[str, Any]]:
    """Lignes de la requête COLONNES_RECU → reçus pour l'écran (lecture PAR POSITION, jamais par nom de colonne)."""
    sortie = []
    for l in lignes:
        d = date_vente(_cellule(l, 1))
        sortie.append({"reference": _cellule(l, 0), "date_vente": d.strftime("%Y-%m-%d") if d else "", "heure": d.strftime("%H:%M") if d else "",
                       "date_heure_iso": d.strftime("%Y-%m-%dT%H:%M:%S") if d else "", "code_client": _cellule(l, 2), "patient": _cellule(l, 3),
                       "montant": nombre(_cellule(l, 4)), "caissier": _cellule(l, 5), "ppc": nombre(_cellule(l, 6)),
                       "part_assure": nombre(_cellule(l, 7)), "part_assureur": nombre(_cellule(l, 8)),
                       "matricule": _cellule(l, 9)})          # lot 668 : n° du patient ; vide si la ligne n'a que 9 cellules
    return sortie


# ------------------------------------------------------------------------------------------------------------------------ lot 582 : documents de caisse sur une période
# Historique des reçus ET des factures d'hospitalisation d'une période (Excel / PDF fabriqués sur le téléphone) et « jours sans facture » (même logique que Loois,
# HistoriqueRecusLogique.NatureDe / JoursSansPiece). Une facture d'hospitalisation a une référence « numéro/année » (Caisse FCT), un reçu de caisse « R-… ».
NATURES_PIECES = ("tous", "recus", "factures")
PERIODE_PIECES_JOURS_MAX = 7           # une lecture de pièces = 7 jours au plus (chaque jour = une requête de 200 lignes au plus) ; le téléphone enchaîne les tranches
PERIODE_COMPTES_JOURS_MAX = 15         # une lecture de comptes = 15 jours au plus (une requête « COUNT » par jour) ; le téléphone enchaîne les tranches
# Lot 667 : « Matricule » (n° du patient, TEXTE de 20 caractères) est ajouté EN FIN de liste : les positions lues plus bas (0 à 10) ne bougent pas.
COLONNES_PIECE = "[Référence], [Date Vente], [Libellé], [Dossier], [Réglé], [Montant], [Code Client], Machine, [PArtAssuré], [PArtAssureur], PPC, [Matricule], [HAppel]"      # lot 682 : « HAppel » = heure d'une facture (HHMMSS), en fin de liste


def _filtre_nature(nature: str) -> str:
    """Condition SQL de la nature des pièces : reçus « R-… », factures « …/… » (numéro/année), ou les deux ; jamais une pièce supprimée (Mag = SUP)."""
    if nature == "recus":
        base = f"Référence LIKE '{PREFIXE_RECU}%'"
    elif nature == "factures":
        base = "Référence LIKE '%/%'"
    else:
        base = f"(Référence LIKE '{PREFIXE_RECU}%' OR Référence LIKE '%/%')"
    return f"{base} AND (Mag <> 'SUP' OR Mag IS NULL)"


def sql_pieces_du_jour(jour: date, caissier: Optional[str], nature: str) -> str:
    """Pièces (reçus et/ou factures) d'une journée, `MAX_RECUS + 1` au plus (la ligne en trop signale un jour coupé), du plus ancien au plus récent."""
    debut, fin = jour.strftime("%Y%m%d"), (jour + timedelta(days=1)).strftime("%Y%m%d")
    filtre_caissier = f"AND Machine = '{echapper(caissier.upper())}' " if caissier else ""
    return (f"SELECT TOP {MAX_RECUS + 1} {COLONNES_PIECE} FROM VenteClinique WHERE {_filtre_nature(nature)} {filtre_caissier}"
            f"AND [Date Vente] >= '{debut}' AND [Date Vente] < '{fin}' ORDER BY [Date Vente], Référence")


PERIODE_DOCUMENT_JOURS_MAX = 366       # lot 583 : un document complet (travail en arrière-plan sur SAWALI) couvre un an au plus
DUREE_DOCUMENT_H = 24                  # le résultat d'un document reste téléchargeable 24 h puis est effacé
PIECES_PAR_PAGE = 1000                 # pièces renvoyées au téléphone par page de téléchargement


def filtre_critere_pieces(critere: str) -> str:
    """Lot 584 — filtre HFSQL d'un critère libre (n° de pièce, patient, dossier) : chaque MOT doit se retrouver dans l'un des trois champs ; texte nettoyé (lettres, chiffres, espace, tiret, point)."""
    mots = [m for m in _recherche_sql(critere, 60).split() if m][:4]
    return "".join(f"AND (Référence LIKE '%{m}%' OR [Libellé] LIKE '%{m}%' OR [Dossier] LIKE '%{m}%') " for m in mots)


def sql_pieces_plage(debut: datetime, fin: datetime, caissier: Optional[str], nature: str, critere: str = "") -> str:
    """Lot 583 — pièces d'une PLAGE horaire [début, fin[ (heures rondes), `MAX_RECUS + 1` au plus : un jour de plus de 200 pièces est relu par plages de plus en plus courtes.
    Lot 584 : `critere` (facultatif) filtre par HFSQL sur le n° de pièce, le patient ou le dossier : une recherche ciblée tient en UNE requête sur toute la période."""
    d, f = debut.strftime("%Y%m%d%H") + "0000000", fin.strftime("%Y%m%d%H") + "0000000"       # même format que la base : AAAAMMJJHHMMSSmmm
    filtre_caissier = f"AND Machine = '{echapper(caissier.upper())}' " if caissier else ""
    return (f"SELECT TOP {MAX_RECUS + 1} {COLONNES_PIECE} FROM VenteClinique WHERE {_filtre_nature(nature)} {filtre_caissier}{filtre_critere_pieces(critere)}"
            f"AND [Date Vente] >= '{d}' AND [Date Vente] < '{f}' ORDER BY [Date Vente], Référence")


# ------------------------------------------------------------------------------------------------------------------------ lot 665 : une valeur numérique illisible ne fait plus perdre un jour
# Constat du 29/12/2026 (Loois Mobile, zone PHL) : « NON LU : 27/04/2026 (The numerical value is too large to fit into a 96 bit decimal.) ».
# Une pièce de ce jour porte, dans une colonne numérique, une valeur si grande que le service Windows ne peut pas la lire : toute la requête échouait, donc tout le jour.
# Remède, sans rien changer chez le client : la plage en échec est coupée en deux jusqu'à l'heure ronde (les bonnes moitiés sont lues normalement) ; dans l'heure fautive,
# on lit d'abord les colonnes SANS nombre, puis chaque colonne numérique à part, puis, pour la colonne fautive, pièce par pièce. Seule la valeur réellement illisible
# reste vide (comptée 0) et elle est SIGNALÉE : jamais un zéro silencieux.
COLONNES_PIECE_SURES = "[Référence], [Date Vente], [Libellé], [Dossier], [Réglé], [Code Client], Machine, [Matricule], [HAppel]"      # lot 667 : le matricule est un texte, donc « sûr »
# (colonne HFSQL, position dans COLONNES_PIECE, nom lisible)
COLONNES_PIECE_NOMBRES = (("[Montant]", 5, "montant"), ("[PArtAssuré]", 8, "part assuré"), ("[PArtAssureur]", 9, "part assureur"), ("PPC", 10, "% de prise en charge"))


def est_depassement_numerique(message: Any) -> bool:
    """Le message d'erreur du client dit-il qu'un nombre de la base est trop grand pour être lu ? (texte du pilote, en anglais)"""
    t = str(message or "").lower()
    return "96 bit decimal" in t or "too large to fit" in t or "overflowexception" in t


def _filtre_plage(debut: datetime, fin: datetime, caissier: Optional[str], nature: str, critere: str) -> str:
    """Condition commune aux lectures d'une plage (mêmes pièces, même ordre que `sql_pieces_plage`)."""
    d, f = debut.strftime("%Y%m%d%H") + "0000000", fin.strftime("%Y%m%d%H") + "0000000"
    filtre_caissier = f"AND Machine = '{echapper(caissier.upper())}' " if caissier else ""
    return (f"FROM VenteClinique WHERE {_filtre_nature(nature)} {filtre_caissier}{filtre_critere_pieces(critere)}"
            f"AND [Date Vente] >= '{d}' AND [Date Vente] < '{f}' ORDER BY [Date Vente], Référence")


def sql_pieces_plage_sures(debut: datetime, fin: datetime, caissier: Optional[str], nature: str, critere: str = "") -> str:
    """Pièces d'une plage SANS aucune colonne numérique (lecture qui ne peut pas échouer sur un nombre trop grand)."""
    return f"SELECT TOP {MAX_RECUS + 1} {COLONNES_PIECE_SURES} {_filtre_plage(debut, fin, caissier, nature, critere)}"


def sql_nombre_plage(colonne: str, debut: datetime, fin: datetime, caissier: Optional[str], nature: str, critere: str = "") -> str:
    """UNE colonne numérique des pièces d'une plage, avec la référence pour la rattacher."""
    return f"SELECT TOP {MAX_RECUS + 1} [Référence], {colonne} {_filtre_plage(debut, fin, caissier, nature, critere)}"


def sql_nombre_piece(colonne: str, reference: str) -> str:
    """UNE colonne numérique d'UNE pièce (pour isoler la valeur illisible)."""
    return f"SELECT {colonne} FROM VenteClinique WHERE [Référence] = '{echapper(reference)}'"


async def lire_plage_sans_nombres_illisibles(lire, debut: datetime, fin: datetime, caissier: Optional[str], nature: str, critere: str,
                                             illisibles: List[str]) -> List[List[Any]]:
    """Relit une plage dont la lecture normale a échoué sur un nombre trop grand. `lire(sql)` rend les lignes ou lève une exception.
    Rend des lignes au format de COLONNES_PIECE (13 cellules) ; une valeur illisible est laissée vide et décrite dans `illisibles`.
    Si même les colonnes sans nombre ne se lisent pas, l'exception remonte : le jour reste « non lu », comme avant."""
    sures = await lire(sql_pieces_plage_sures(debut, fin, caissier, nature, critere))
    # ligne complète : référence, date, libellé, dossier, réglé, MONTANT, code client, caissier, PART ASSURÉ, PART ASSUREUR, PPC, matricule (lot 667)
    lignes = [[_cellule(l, 0), _cellule(l, 1), _cellule(l, 2), _cellule(l, 3), _cellule(l, 4), "", _cellule(l, 5), _cellule(l, 6), "", "", "", _cellule(l, 7), _cellule(l, 8)] for l in sures]
    par_reference = {l[0]: l for l in lignes}

    async def une_colonne(colonne: str, position: int, nom: str) -> None:
        try:
            for l in await lire(sql_nombre_plage(colonne, debut, fin, caissier, nature, critere)):
                if _cellule(l, 0) in par_reference:
                    par_reference[_cellule(l, 0)][position] = _cellule(l, 1)
            return
        except Exception as e:  # noqa: BLE001
            if not est_depassement_numerique(getattr(e, "detail", e)):
                raise
        # la colonne fautive est relue pièce par pièce (6 à la fois) : seule la pièce abîmée reste sans valeur

        async def une_piece(ligne: List[Any]) -> None:
            try:
                valeur = await lire(sql_nombre_piece(colonne, ligne[0]))
                ligne[position] = _cellule(valeur[0], 0) if valeur else ""
            except Exception as e:  # noqa: BLE001
                if not est_depassement_numerique(getattr(e, "detail", e)):
                    raise
                illisibles.append(f"{nom} de la pièce {ligne[0]} du {debut.strftime('%d/%m/%Y')} (valeur trop grande dans la base du client : comptée 0)")
        for i in range(0, len(lignes), 6):
            await asyncio.gather(*[une_piece(l) for l in lignes[i:i + 6]])
    # les colonnes numériques sont indépendantes : lues ensemble
    await asyncio.gather(*[une_colonne(c, p, n) for c, p, n in COLONNES_PIECE_NOMBRES])
    return lignes


def moitie_de_plage(debut: datetime, fin: datetime) -> Optional[datetime]:
    """Milieu (à l'heure ronde) d'une plage à couper en deux ; None quand la plage ne fait plus qu'UNE heure (on ne peut plus la couper)."""
    heures = int((fin - debut).total_seconds() // 3600)
    return None if heures <= 1 else debut + timedelta(hours=heures // 2)


# ------------------------------------------------------------------------------------------------------------------------ lot 585 : reçu imprimé au format Biolog (administrateur)
# Données en plus du détail du reçu, lues À PART et en lecture tolérante (une donnée absente laisse un champ vide, jamais une erreur) : en-tête de la clinique (le LOGO est un champ image :
# le service SQL à distance ne transmet pas les champs mémo / image, il n'est donc pas repris), patient (code et nom), dossier, mode de paiement, durée de validité.
def sql_entete_clinique() -> str:
    return "SELECT [Intitulé], [Adresse], [Téléphone], [EMail], [Ville] FROM [Clinique]"


def sql_autres_parametres_doc() -> str:
    """Lot 586 — table de configuration des documents de Biolog (AutresParamètresDOC) : Logo (mémo binaire : jamais transmis par le service), Ligne1 et Ligne2 (en-tête à droite du logo),
    SignLABO (signataire des résultats du laboratoire), SignDG (signature du DG sur les factures d'hospitalisation). « SELECT * » : on retrouve les colonnes PAR LEUR NOM (voir `lire_autres_parametres_doc`)."""
    return "SELECT * FROM [AutresParamètresDOC]"


def _nom_colonne(nom: Any) -> str:
    """Nom de colonne ramené à des minuscules sans accents, espaces ni signes : « Ligne 2 » et « ligne2 » se reconnaissent."""
    sans = unicodedata.normalize("NFD", str(nom or "")).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", sans.lower())


def lire_autres_parametres_doc(colonnes: List[Any], lignes: List[List[Any]]) -> Dict[str, str]:
    """Première ligne de AutresParamètresDOC → {ligne1, ligne2, sign_labo, sign_dg} (vides si la colonne ou la ligne manque ; le logo n'est jamais lu : champ mémo non transmis)."""
    cles = {"ligne1": "ligne1", "ligne2": "ligne2", "signlabo": "sign_labo", "signdg": "sign_dg"}
    sortie = {v: "" for v in cles.values()}
    if not lignes:
        return sortie
    for i, c in enumerate(colonnes or []):
        cle = cles.get(_nom_colonne(c))
        if cle and i < len(lignes[0]):
            valeur = _cellule(lignes[0], i)
            sortie[cle] = valeur[:200] if "mémo" not in valeur.lower() else ""
    return sortie


def sql_logo() -> str:
    """Lot 587 — logo de la clinique : LA requête exacte que le service Windows de Loois reconnaît (seule exception à « mémo non transmis ») ; il renvoie l'image en base64 découpée en lignes de 450 caractères."""
    return "SELECT [Logo] FROM [AutresParamètresDOC]"


LOGO_OCTETS_MAX = 200_000


def assembler_logo(lignes: List[List[Any]]) -> Optional[bytes]:
    """Recolle les lignes de base64 du logo ; None si rien, illisible, trop gros ou si ce n'est pas une image (BMP, PNG ou JPEG : l'image est affichée par un téléphone)."""
    morceaux = "".join(_cellule(l, 0) for l in lignes if l)
    if not morceaux:
        return None
    try:
        octets = base64.b64decode(morceaux, validate=True)
    except (ValueError, binascii.Error):
        return None
    if not octets or len(octets) > LOGO_OCTETS_MAX:
        return None
    if not (octets.startswith(b"BM") or octets.startswith(b"\x89PNG\r\n\x1a\n") or octets.startswith(b"\xff\xd8\xff")):
        return None
    return octets


def sql_dossier_et_regle(reference: str) -> str:
    return f"SELECT [Dossier], [Réglé], [Matricule], [Libellé] FROM VenteClinique WHERE Référence = '{echapper(reference)}'"


def sql_patient_du_dossier(dossier: str) -> Optional[str]:
    """Code du patient d'un dossier (DOSSIER EXAMEN.Dos_num → Numéro_Enreg) ; None si le dossier n'est pas un nombre."""
    t = (dossier or "").strip()
    return f"SELECT [Numéro_Enreg] FROM [DOSSIER EXAMEN] WHERE [Dos_num] = {int(t)}" if t.isdigit() and 0 < int(t) < 2_000_000_000 else None


def sql_patient(code: str) -> Optional[str]:
    t = (code or "").strip()
    return f"SELECT [Numéro_Enreg], [Nom], [Prénoms] FROM [Patient] WHERE [Numéro_Enreg] = {int(t)}" if t.isdigit() and 0 < int(t) < 2_000_000_000 else None


def sql_type_paiement(reference: str) -> str:
    return f"SELECT [Type_paiement] FROM [Règlements] WHERE [Référence] = '{echapper(reference)}' ORDER BY [IDRèglements]"


def sql_validite_recu(reference: str) -> str:
    return f"SELECT MAX([JoursValidité]) FROM [A_Acheté] WHERE [Référence] = '{echapper(reference)}'"


# ------------------------------------------------------------------------------------------------------------------------ lot 678 : noms des patients par ID Patient
NOM_NON_VERIFIE = "(non vérifié)"
PAQUET_PATIENTS = 150                                     # moins de 200 lignes par réponse


def _id_patient(valeur: Any) -> str:
    """ID Patient (Matricule, un TEXTE) sous forme de nombre comparable ; "" s'il est vide ou illisible."""
    t = str(valeur or "").strip()
    return str(int(t)) if t.isdigit() and 0 < int(t) < 2_000_000_000 else ""


def sql_noms_patients(matricules: List[Any]) -> List[str]:
    """Une requête par paquet d'ID Patient distincts : SELECT Numéro_Enreg, Nom, Prénoms FROM Patient."""
    ids = list(dict.fromkeys(i for i in map(_id_patient, matricules) if i))
    return [f"SELECT [Numéro_Enreg], [Nom], [Prénoms] FROM [Patient] WHERE [Numéro_Enreg] IN ({', '.join(ids[d:d + PAQUET_PATIENTS])})"
            for d in range(0, len(ids), PAQUET_PATIENTS)]


def lire_noms_patients(lignes: List[List[Any]]) -> Dict[str, str]:
    noms = {}
    for l in lignes:
        ident, nom = _id_patient(_cellule(l, 0)), " ".join(x for x in (_cellule(l, 1), _cellule(l, 2)) if x).upper()
        if ident and nom:
            noms[ident] = nom
    return noms


def avec_noms_patients(elements: List[Dict[str, Any]], noms: Dict[str, str]) -> List[Dict[str, Any]]:
    """Le nom montré (`patient`) est celui du fichier Patient pour l'ID Patient (`matricule`), jamais la copie « Libellé » de la vente.
    ID absent ou introuvable : le libellé reste, suivi de « (non vérifié) » (même règle que Loois Windows)."""
    for e in elements:
        nom = noms.get(_id_patient(e.get("matricule")))
        if nom:
            e["patient"] = nom
        elif e.get("patient") and not e["patient"].endswith(NOM_NON_VERIFIE):
            e["patient"] = f"{e['patient']} {NOM_NON_VERIFIE}"
    return elements


def lire_donnees_biolog(entete: List[List[Any]], dossier_regle: List[List[Any]], patient_dossier: List[List[Any]], patient: List[List[Any]],
                        paiement: List[List[Any]], validite: List[List[Any]], doc: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """Assemble les données du reçu au format Biolog à partir des lectures tolérantes (chacune peut être vide)."""
    e = entete[0] if entete else []
    p = patient[0] if patient else []
    dr = dossier_regle[0] if dossier_regle else []
    return {
        "entete": {"nom": _cellule(e, 0), "adresse": _cellule(e, 1), "telephone": _cellule(e, 2), "email": _cellule(e, 3), "pays": _cellule(e, 4)},
        "dossier": _cellule(dr, 0), "regle": vrai(_cellule(dr, 1)) if _cellule(dr, 1) != "" else None,
        "code_patient": _cellule(p, 0),
        # sans fiche Patient, le reçu imprimé porte le libellé de la vente (sans la mention « non vérifié », réservée à l'écran)
        "nom_patient": " ".join(x for x in (_cellule(p, 1), _cellule(p, 2)) if x) or _cellule(dr, 3).upper(),
        "type_paiement": _cellule(paiement[0], 0) if paiement else "",
        "validite_jours": int(nombre(_cellule(validite[0], 0))) if validite else 0,
        "doc": doc or {"ligne1": "", "ligne2": "", "sign_labo": "", "sign_dg": ""},     # lot 586 : en-tête et signature configurés dans AutresParamètresDOC
    }


def comptant(ppc: Any) -> bool:
    """Lot 685 — « % PEC = 0 » désigne un client comptant. Une valeur non lue (cellule vide) ne décide rien."""
    return str(ppc if ppc is not None else "").strip() != "" and nombre(str(ppc)) == 0


def montant_piece(reference: str, montant: Any, assure: Any, assureur: Any) -> Any:
    """Lot 682 — facture d'hospitalisation : « Montant » de VenteClinique ne porte que la part du patient ; le total est part assuré + part
    assureur. Parts toutes deux à zéro, ou reçu de caisse : le montant enregistré (même règle que Loois Windows)."""
    if est_facture_hospi(reference) and (assure or assureur):
        return (assure or 0) + (assureur or 0)
    return montant


def avec_heure(reference: str, d: Any, h_appel: str) -> Any:
    """Lot 682 — une facture a « Date Vente » à 00:00:00 : l'heure est dans « HAppel » (101734 = 10:17:34) ; hors format = inchangé."""
    texte = str(h_appel or "").strip().split(".")[0].split(",")[0]
    if not d or not est_facture_hospi(reference) or (d.hour, d.minute, d.second) != (0, 0, 0) or not texte.isdigit():
        return d
    n = int(texte)
    h, m, s = n // 10000, n // 100 % 100, n % 100
    return d.replace(hour=h, minute=m, second=s) if 0 < n and h < 24 and m < 60 and s < 60 else d


def lire_pieces(lignes: List[List[Any]]) -> List[Dict[str, Any]]:
    """Lignes de `sql_pieces_du_jour` → pièces (lecture PAR POSITION). `nature` vient de la référence : « recu » ou « facture »."""
    sortie = []
    for l in lignes:
        ref = _cellule(l, 0)
        d = avec_heure(ref, date_vente(_cellule(l, 1)), _cellule(l, 12))
        regle = _cellule(l, 4)
        assure, assureur = nombre(_cellule(l, 8)), nombre(_cellule(l, 9))
        total = montant_piece(ref, nombre(_cellule(l, 5)), assure, assureur)
        if comptant(_cellule(l, 10)):           # lot 685 : on reporte « Montant », les parts enregistrées ne sont pas utilisées
            total = nombre(_cellule(l, 5))
            assure, assureur = total, 0
        sortie.append({"reference": ref, "nature": "facture" if est_facture_hospi(ref) else "recu",
                       "date_heure": d.strftime("%Y-%m-%d %H:%M:%S") if d else "", "patient": _cellule(l, 2), "dossier": _cellule(l, 3),
                       "regle": vrai(regle) if regle != "" else False, "montant": total, "code_client": _cellule(l, 6), "caissier": _cellule(l, 7),
                       "part_assure": assure, "part_assureur": assureur, "ppc": nombre(_cellule(l, 10)),
                       # lot 667 : matricule = n° du patient (colonne « Matricule » de VenteClinique) ; vide si la ligne vient d'une ancienne lecture
                       "matricule": _cellule(l, 11)})
    return sortie


def sql_nombre_pieces_du_jour(jour: date) -> str:
    """Nombre de pièces (reçus et factures non supprimés) d'une journée : sert à repérer les jours SANS aucune pièce."""
    debut, fin = jour.strftime("%Y%m%d"), (jour + timedelta(days=1)).strftime("%Y%m%d")
    return f"SELECT COUNT(*) FROM VenteClinique WHERE {_filtre_nature('tous')} AND [Date Vente] >= '{debut}' AND [Date Vente] < '{fin}'"


def lire_nombre_pieces(lignes: List[List[Any]]) -> int:
    return int(nombre(_cellule(lignes[0], 0))) if lignes else 0


def periode_valide(debut: str, fin: str, jours_max: int) -> Tuple[date, date]:
    """Période « AAAA-MM-JJ » → (début, fin) ; ValueError avec un message clair si la date est fausse, inversée ou trop longue."""
    d, f = jour_valide(debut), jour_valide(fin)
    if d is None or f is None:
        raise ValueError("Dates invalides : AAAA-MM-JJ.")
    if f < d:
        raise ValueError("La date de fin précède la date de début.")
    if (f - d).days + 1 > jours_max:
        raise ValueError(f"Période trop longue : {jours_max} jours au plus par lecture.")
    return d, f


def lire_prestations(lignes: List[List[Any]]) -> Dict[str, int]:
    """Prestation → jours de validité PROPRES (entiers > 0 seulement)."""
    sortie: Dict[str, int] = {}
    for l in lignes:
        jours = int(nombre(_cellule(l, 1)))
        if _cellule(l, 0) and jours > 0:
            sortie[_cellule(l, 0)] = jours
    return sortie


def lire_validite_clinique(lignes: List[List[Any]]) -> Optional[int]:
    """Durée de validité d'un reçu pour toute la clinique (première ligne de Clinique) ; None si absente."""
    if not lignes:
        return None
    jours = int(nombre(_cellule(lignes[0], 0)))
    return jours if jours > 0 else None


def necessite_correction(jours_specifiques: Optional[int], validite_clinique: Optional[int]) -> bool:
    """Règle de Loois (RepositoryRecus.EstNecessiteCorrection) : durée propre > 0 ET (clinique inconnue OU différente)."""
    if not jours_specifiques or jours_specifiques <= 0:
        return False
    return validite_clinique is None or jours_specifiques != validite_clinique


def date_expiration(date_emission: Optional[datetime], jours: int) -> str:
    """Dernier instant valide : émission (sans l'heure) + durée − 1 seconde, « AAAA-MM-JJ HH:MM:SS » ; vide si la date de vente est inconnue."""
    if date_emission is None:
        return ""
    fin = datetime.combine(date_emission.date(), datetime.min.time()) + timedelta(days=jours) - timedelta(seconds=1)
    return fin.strftime("%Y-%m-%d %H:%M:%S")


def lire_lignes_recu(lignes: List[List[Any]], designations: Dict[str, str], medecins: Dict[str, str], prestations: Dict[str, int], validite_clinique: Optional[int],
                     date_emission: Optional[datetime]) -> List[Dict[str, Any]]:
    """Lignes d'un reçu (A_Acheté) enrichies : désignation, médecin, durée propre, besoin de correction, date d'expiration effective."""
    sortie = []
    for l in lignes:
        code, realise, domaine = _cellule(l, 0), _cellule(l, 1), _cellule(l, 2)
        qte, prix = nombre(_cellule(l, 3)), nombre(_cellule(l, 4))
        propres = prestations.get(domaine)
        effective = propres if propres else (validite_clinique or 0)
        sortie.append({"code_produit": code, "designation": designations.get(code, ""), "domaine": domaine, "medecin": medecins.get(realise, realise), "quantite": qte,
                       "prix_unitaire": prix, "montant": round(qte * prix, 2), "jours_validite_propre": propres, "jours_validite_effective": effective,
                       "necessite_correction": necessite_correction(propres, validite_clinique),
                       "date_expiration": date_expiration(date_emission, effective) if effective else ""})
    return sortie


def recus_a_corriger(recus: List[Dict[str, Any]], domaines: List[List[Any]], prestations: Dict[str, int], validite_clinique: Optional[int]) -> List[Dict[str, Any]]:
    """Ajoute à chaque reçu `a_corriger` et `lignes_a_corriger` (nombre de lignes dont la prestation a une durée propre différente de celle de la clinique)."""
    par_reference: Dict[str, int] = defaultdict(int)
    for l in domaines:
        if necessite_correction(prestations.get(_cellule(l, 1)), validite_clinique):
            par_reference[_cellule(l, 0)] += 1
    return [{**r, "lignes_a_corriger": par_reference.get(r["reference"], 0), "a_corriger": par_reference.get(r["reference"], 0) > 0} for r in recus]


def lire_par_caissier(lignes: List[List[Any]]) -> List[Dict[str, Any]]:
    """Lignes (Machine, COUNT, SUM) → [{caissier, nombre, montant}], les plus gros montants d'abord ; un caissier vide devient « (sans caissier) »."""
    sortie = [{"caissier": _cellule(l, 0) or "(sans caissier)", "nombre": int(nombre(_cellule(l, 1))), "montant": round(nombre(_cellule(l, 2)), 2)} for l in lignes]
    return sorted(sortie, key=lambda x: (-x["montant"], x["caissier"].lower()))


def lire_agregat_jour(lignes: List[List[Any]]) -> Tuple[int, float]:
    """Ligne (COUNT, SUM) → (nombre, montant) ; (0, 0) si la base ne rend rien."""
    if not lignes:
        return 0, 0.0
    return int(nombre(_cellule(lignes[0], 0))), round(nombre(_cellule(lignes[0], 1)), 2)


# ------------------------------------------------------------------------------------------------------------------------ droits
# ------------------------------------------------------------------------------------------------------------------------ lot 514 : Registre des prestations (Biolog)
# Même règle que Loois Windows (`RegistrePrestationsLogique.cs`) : la COMPTABILITÉ passe en revue les lignes des reçus (R-…) d'une période et CORRIGE le médecin associé à une prestation
# (la caisse met MA alors que MB a exercé), avant les états d'honoraires. Une requête par fichier (jamais de jointure SQL). Réponse du propriétaire (05/12/2026) :
# `A_Acheté.Realisé_par` = CODE du prestataire (IDMédecin de MédecinT) et `A_Acheté.IdentitéPrestataire` = « Nom Prénoms (Titre) » : une correction écrit LES DEUX.
PAGE_REGISTRE = 200                 # reçus lus par page (limite du client SQL à distance)
SANS_PRESTATAIRE = "__sans__"       # filtre « lignes sans prestataire »
_RE_CODE_MEDECIN = re.compile(r"^[^'\\;\x00-\x1f]{1,40}$")


def code_prestataire_valide(code: Any) -> bool:
    """Code d'un prestataire (IDMédecin) : 1 à 40 caractères imprimables, sans apostrophe ni point-virgule ; vide = aucun prestataire (permis par l'appelant)."""
    return bool(_RE_CODE_MEDECIN.match(str(code or "")))


def identite_prestataire(nom: Any, prenoms: Any, titre: Any) -> str:
    """« Nom Prénoms (Titre) » tel qu'écrit dans A_Acheté.IdentitéPrestataire ; titre déjà entre parenthèses non doublé ; « BARRAALI (DR) » sans prénom."""
    corps = " ".join(x for x in (str(nom or "").strip(), str(prenoms or "").strip()) if x)
    t = str(titre or "").strip()
    if t and not (t.startswith("(") and t.endswith(")")):
        t = f"({t})"
    return " ".join(x for x in (corps, t) if x)


def _recherche_sql(texte: Any, longueur: int = 30) -> str:
    """Texte de recherche sûr pour un LIKE : lettres, chiffres, espace, tiret, tiret bas, point."""
    return echapper("".join(c for c in str(texte or "") if c.isalnum() or c in " -_.")[:longueur].strip())


def sql_registre_recus(debut: date, fin: date, decalage: int = 0, patient: str = "", numero: str = "", client: str = "") -> str:
    """UNE page (200) de reçus de caisse de la période (R-…, non supprimés), triés par référence ; patient (Libellé) et numéro de reçu filtrés par HFSQL.
    `client` = souscripteur (VenteClinique.[Code Client]). Colonnes : Référence, [Date Vente], Libellé, Dossier, PArtAssuré, PArtAssureur, [Code Client]."""
    b1, b2 = debut.strftime("%Y%m%d"), (fin + timedelta(days=1)).strftime("%Y%m%d")
    filtre = ""
    p, n = _recherche_sql(patient), _recherche_sql(numero, 20)
    if p:
        filtre += f" AND Libellé LIKE '%{p}%'"
    if n:
        filtre += f" AND Référence LIKE '%{n}%'"
    if client.strip():
        filtre += f" AND [Code Client] LIKE '{echapper(client.strip())}%'"          # début du code (HFSQL garde parfois des espaces à la fin) ; l'égalité exacte est refaite par SAWALI
    return (f"SELECT Référence, [Date Vente], Libellé, Dossier, PArtAssuré, PArtAssureur, [Code Client], Matricule FROM VenteClinique WHERE {_FILTRE_RECUS} AND [Date Vente] >= '{b1}' AND [Date Vente] < '{b2}'{filtre} "
            f"ORDER BY Référence LIMIT {PAGE_REGISTRE} OFFSET {max(0, int(decalage))}")


def sql_registre_lignes(references: List[str]) -> Optional[str]:
    """Lignes d'achat des reçus donnés. Colonnes : Référence, [Code Produit], [Qte Livrée], [Prix Public], Domaine, Realisé_par, IdentitéPrestataire."""
    liste = ",".join(f"'{echapper(r)}'" for r in references[:MAX_REFERENCES_PAR_REQUETE])
    return (f"SELECT Référence, [Code Produit], [Qte Livrée], [Prix Public], Domaine, Realisé_par, IdentitéPrestataire FROM A_Acheté WHERE Référence IN ({liste}) ORDER BY Référence, [Code Produit]"
            if references else None)


def lire_registre_recus(lignes: List[List[Any]]) -> List[Dict[str, Any]]:
    sortie = []
    for l in lignes:
        d = date_vente(_cellule(l, 1))
        sortie.append({"reference": _cellule(l, 0), "date": d.strftime("%Y-%m-%d") if d else "", "patient": _cellule(l, 2).upper(), "dossier": _cellule(l, 3),
                       "part_assure": nombre(_cellule(l, 4)), "part_assureur": nombre(_cellule(l, 5)), "code_client": _cellule(l, 6), "matricule": _cellule(l, 7)})
    return [r for r in sortie if r["reference"]]


def assembler_registre(recus: List[Dict[str, Any]], lignes: List[List[Any]], produits: Dict[str, str]) -> List[Dict[str, Any]]:
    """Lignes du registre : chaque ligne d'achat reprend son reçu (date, patient, dossier, parts) et le libellé de son produit ; triées par référence puis produit."""
    par_recu = {r["reference"]: r for r in recus}
    sortie = []
    for l in lignes:
        r = par_recu.get(_cellule(l, 0))
        if r is None:
            continue
        code = _cellule(l, 1)
        qte, prix = nombre(_cellule(l, 2)), nombre(_cellule(l, 3))
        code_p, identite = _cellule(l, 5), _cellule(l, 6)
        sortie.append({"reference": r["reference"], "date": r["date"], "code_produit": code, "produit": produits.get(code) or code, "quantite": qte, "prix": prix, "montant": round(qte * prix, 2),
                       "domaine": _cellule(l, 4), "code_prestataire": code_p, "identite_prestataire": identite, "prestataire": identite or code_p,
                       "patient": r["patient"], "dossier": r["dossier"], "part_assure": r["part_assure"], "part_assureur": r["part_assureur"], "code_client": r.get("code_client", "")})
    return sorted(sortie, key=lambda x: (x["reference"], identite_normalisee(x["produit"], "")))


def filtrer_registre(lignes: List[Dict[str, Any]], code_medecin: str = "", domaine: str = "") -> List[Dict[str, Any]]:
    """Filtre médecin (code, ou SANS_PRESTATAIRE) et domaine ; les filtres patient et reçu sont déjà faits par HFSQL."""
    sortie = []
    for l in lignes:
        if code_medecin == SANS_PRESTATAIRE:
            if l["code_prestataire"] or l["identite_prestataire"]:
                continue
        elif code_medecin and l["code_prestataire"].lower() != code_medecin.lower():
            continue
        if domaine and l["domaine"].lower() != domaine.lower():
            continue
        sortie.append(l)
    return sortie


def _egal_sql(colonne: str, valeur: str) -> str:
    return f"({colonne} = '' OR {colonne} IS NULL)" if not valeur else f"{colonne} = '{echapper(valeur)}'"


def horodatage_hfsql(moment: datetime) -> str:
    """Date/heure au format d'écriture HFSQL (comme DateHeure_Modiffication des reçus supprimés) : « 20261205103045123 »."""
    return moment.strftime("%Y%m%d%H%M%S") + f"{moment.microsecond // 1000:03d}"


def sql_corriger_prestataire(reference: str, code_produit: str, ancien_code: str, ancienne_identite: str, nouveau_code: str, nouvelle_identite: str, moment: Optional[datetime] = None) -> str:
    """Corrige UNE ligne : écrit le code ET l'identité (et, si `moment` est donné, Dateheure_modification = date/heure de la correction) ; la ligne est retrouvée par reçu + produit + ANCIEN prestataire (A_Acheté n'a pas de numéro de ligne)."""
    date_modif = f", Dateheure_modification = '{horodatage_hfsql(moment)}'" if moment else ""
    return (f"UPDATE A_Acheté SET Realisé_par = '{echapper(nouveau_code)}', IdentitéPrestataire = '{echapper(nouvelle_identite)}'{date_modif} "
            f"WHERE Référence = '{echapper(reference)}' AND [Code Produit] = '{echapper(code_produit)}' AND {_egal_sql('Realisé_par', ancien_code)} AND {_egal_sql('IdentitéPrestataire', ancienne_identite)}")


def sql_rapprochement_lire(reference: str, ancien_code: str) -> str:
    """Lignes du rapprochement des honoraires (ComptaMédecinsRapprochementPrestations) du reçu pour l'ANCIEN prestataire : intitulé de la prestation de chacune."""
    return (f"SELECT Prestation FROM ComptaMédecinsRapprochementPrestations WHERE NumRecuPrestation = '{echapper(reference)}' AND CodeMédecin = '{echapper(ancien_code)}' LIMIT 50")


def choisir_rapprochement(prestations: List[Any], produit: str) -> Optional[str]:
    """Quelle ligne du rapprochement correspond à la prestation corrigée ? Une seule ligne pour ce médecin sur ce reçu = celle-là ; plusieurs = celle dont l'intitulé est celui du produit (sans accents ni casse, l'un contient l'autre) ;
    sinon None (ambigu : on ne touche à rien plutôt que de déplacer la mauvaise ligne)."""
    liste = sorted({str(p).strip() for p in prestations if str(p).strip()})
    if len(liste) == 1:
        return liste[0]
    cible = identite_normalisee(produit, "")
    if not cible:
        return None
    egales = [p for p in liste if identite_normalisee(p, "") == cible]
    if len(egales) == 1:
        return egales[0]
    proches = [p for p in liste if cible in identite_normalisee(p, "") or identite_normalisee(p, "") in cible]
    return proches[0] if len(proches) == 1 else None


def sql_rapprochement_maj(reference: str, ancien_code: str, prestation: str, nouveau_code: str, nouveau_nom: str) -> str:
    """Répercute la correction dans le rapprochement : nouveau code et nouveau « Nom Prénoms » du médecin sur LA ligne lue (reçu + ancien médecin + intitulé exact). Rapproché / date de rapprochement ne sont jamais touchés."""
    return (f"UPDATE ComptaMédecinsRapprochementPrestations SET CodeMédecin = '{echapper(nouveau_code)}', NomPrénomsMédecin = '{echapper(nouveau_nom)}' "
            f"WHERE NumRecuPrestation = '{echapper(reference)}' AND CodeMédecin = '{echapper(ancien_code)}' AND Prestation = '{echapper(prestation)}'")


def sql_relire_prestataire(reference: str, code_produit: str) -> str:
    return f"SELECT Realisé_par, IdentitéPrestataire FROM A_Acheté WHERE Référence = '{echapper(reference)}' AND [Code Produit] = '{echapper(code_produit)}'"


def correction_confirmee(lignes: List[List[Any]], nouveau_code: str, nouvelle_identite: str) -> bool:
    """La relecture montre-t-elle le nouveau prestataire sur au moins une ligne du produit ?"""
    return any(_cellule(l, 0) == nouveau_code and _cellule(l, 1) == nouvelle_identite for l in lignes)


def droits(espace: Dict[str, Any], login: str, groupe: str, autoriser_correction: bool, peut_supprimer: bool, profil: str = "agent") -> Dict[str, Any]:
    """Droits de l'utilisateur (règles de Loois) : administrateur = login attendu pour l'espace ; laboratoire = groupe LABO (consultation seule, tous les reçus)."""
    admin = (login or "").strip().upper() == espace["admin"]
    labo = (groupe or "").strip().upper() == "LABO"
    return {"administrateur": admin, "laboratoire": labo, "voir_tous_les_recus": admin or labo, "caisse": bool(espace.get("caisse")),
            # Lot 510 : comptes des médecins (MédecinT) = le SUPERVISEUR de BIOLOG seulement (zones docx=) ; Aizenta n'a pas de médecins ; jamais le laboratoire
            "medecins": bool(espace.get("caisse")) and admin and not labo,
            # Lot 513 : menu « Tiers » (tables Assurance et PreneurC) = même règle que les médecins : le SUPERVISEUR de Biolog seulement
            "tiers": bool(espace.get("caisse")) and admin and not labo,
            # Lot 514 : Registre des prestations (correction des prestataires des lignes de reçus) = le SUPERVISEUR de Biolog ; le profil « comptable » viendra quand le propriétaire dira comment le reconnaître
            "registre": bool(espace.get("caisse")) and admin and not labo,
            "corrections": bool(espace.get("caisse")) and (admin or labo or autoriser_correction), "consultation_seule": labo, "supprimer_recu": peut_supprimer and not labo,
            # Lot 483 : tableau de bord de suivi = l'administrateur, ou le téléphone d'un responsable d'établissement (profil « client » choisi par l'administrateur de SAWALI) ; jamais le laboratoire
            # Lot 502 : le téléphone du super-administrateur n'a aucune restriction liée à l'appareil (tableau de bord compris)
            "tableau_de_bord": bool(espace.get("caisse")) and not labo and (admin or profil in ("client", "super_admin")),
            # Lot 514.2 : journal de TOUTES les requêtes SQL exécutées chez le client (horodatées) = le téléphone du SUPER-ADMINISTRATEUR seulement
            "journal_sql": profil == "super_admin"}


# ------------------------------------------------------------------------------------------------------------------------ essais de connexion
_essais: Dict[str, Deque[float]] = defaultdict(deque)


def essais_restants(cle: str, maintenant: Optional[float] = None) -> int:
    """Mots de passe faux encore permis pour cette clé (appareil + identifiant) sur la fenêtre glissante."""
    t = maintenant if maintenant is not None else time.monotonic()
    f = _essais[cle]
    while f and t - f[0] > ESSAIS_FENETRE_S:
        f.popleft()
    return max(0, ESSAIS_MAX - len(f))


def noter_echec(cle: str, maintenant: Optional[float] = None) -> None:
    _essais[cle].append(maintenant if maintenant is not None else time.monotonic())


def effacer_echecs(cle: str) -> None:
    _essais.pop(cle, None)


def cle_essais(appareil_id: str, login: str) -> str:
    return f"{appareil_id}|{(login or '').strip().upper()}"
