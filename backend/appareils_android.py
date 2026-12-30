# appareils_android.py — Lot 468 : REGISTRE DES APPAREILS ANDROID de « Loois mobile » (logique pure + stockage, sans accès réseau).
#
# Demande du propriétaire (26/11/2026) : un APK « Loois » publié sur ShuyahStore ; chaque téléphone / tablette est référencé dans SAWALI avec : l'identifiant de l'appareil,
# le nom de l'utilisateur, son adresse IP à la connexion, l'ÉTAT de son accès (Interdit ou Autorisé), la zone de lancement et le nom de la base de données utilisée
# (myAizenta-CMC, myAurora, myAizenta-PMT…). L'administrateur édite et maintient ces informations (Paramètres → « 📱 Appareils Android »).
#
# En résumé (pour un développeur WinDev) :
#   1. Au premier lancement, l'APK s'ENREGISTRE (POST /api/android/appareil/enregistrer) : SAWALI crée la fiche en état « Interdit » et rend UN JETON secret, montré une seule fois
#      à l'appareil (SAWALI ne garde que son empreinte SHA-256). Un appareil déjà connu ne reçoit JAMAIS un second jeton (sinon n'importe qui pourrait se faire passer pour lui) :
#      l'administrateur doit d'abord « Réinitialiser le jeton » (réinstallation, téléphone réinitialisé…).
#   2. À chaque ouverture, l'APK demande son STATUT (POST /api/android/appareil/statut, jeton en en-tête) : SAWALI note l'adresse IP VUE PAR LE SERVEUR (règle 21 : on ancre la
#      confiance sur ce que le serveur voit, pas sur ce que le téléphone déclare), la version de l'APK et l'heure, puis répond : état, zone, base, client, nom d'utilisateur.
#   3. L'administrateur autorise / interdit, choisit la zone et la base, nomme l'utilisateur : tout se fait dans les Paramètres (interface graphique).
#   4. Les étapes suivantes (lecture de l'Historique de Caisse, Corrections de Reçus…) vérifieront ce même jeton et cet état à CHAQUE appel : un appareil « Interdit » n'obtient rien.
# Stockage : UNE seule fiche de `settings` (`_id = "android_appareils"`, champ `appareils` = dictionnaire id → fiche) — aucune nouvelle collection (cluster MongoDB plein).
# Chaque champ est écrit séparément (`$set` sur « appareils.<id>.<champ> ») : deux modifications simultanées ne s'écrasent pas.
from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

ID_FICHE = "android_appareils"
MAX_APPAREILS = 500
MAX_JOURNAL = 20                      # dernières connexions gardées par appareil
ETATS = ("interdit", "autorise")
PROFILS = ("agent", "client", "super_admin")   # « client » : responsable d'établissement (TABLEAU DE BORD, lot 483) ; « super_admin » (lot 502) : aucune restriction
                                                # liée à l'appareil (toutes les fonctions, choix de la zone au lancement)
MODES = ("auto", "internet", "local")           # lot 502 : mode de connexion réglé dans SAWALI (jamais sur le téléphone)

# Zones de lancement connues (règle d'accès HFSQL de Loois : /docx= → Biolog, /doc= → Aizenta, /ekol → e-Kol) et la base qu'elles ouvrent. Liste FINIE → liste déroulante
# dans l'écran, avec « Autre… » en fin de liste (règle 10) : une zone ou une base hors liste reste possible.
ZONES: List[Dict[str, str]] = [
    {"cle": "docx=CMC", "libelle": "Biolog — CMC", "base": "myAurora-CMC"},
    {"cle": "docx=IPM", "libelle": "Biolog — IPM", "base": "myAurora-IPM"},
    {"cle": "docx=PHL", "libelle": "Biolog — PHL (sans suffixe)", "base": "myAurora"},
    {"cle": "doc=CMC", "libelle": "Aizenta — CMC", "base": "myAizenta-CMC"},
    {"cle": "doc=PMT", "libelle": "Aizenta — PMT", "base": "myAizenta-PMT"},
    {"cle": "ekol", "libelle": "e-Kol", "base": "e-KOL"},
]
_RE_ZONE = re.compile(r"^(docx=[A-Za-z0-9_-]{1,20}|doc=[A-Za-z0-9_-]{1,20}|ekol)$")

# Lot 502 (propriétaire, 28/11/2026) : la zone se choisit par APPLICATION (Biolog, Aizenta, eKol — liste appelée à évoluer) ; la zone se DÉDUIT de
# l'application et du code client (Biolog + IPM → « docx=IPM », Aizenta + CMC → « doc=CMC », eKol → « ekol ») : plus d'incohérence possible entre la
# zone et le code client. La base et le code client restent saisis librement.
APPLICATIONS: List[Dict[str, str]] = [
    {"cle": "biolog", "libelle": "Biolog", "prefixe": "docx="},
    {"cle": "aizenta", "libelle": "Aizenta", "prefixe": "doc="},
    {"cle": "ekol", "libelle": "eKol", "prefixe": ""},          # e-Kol : zone sans suffixe (« /ekol »)
]


def zone_depuis(application: str, client_code: str) -> str:
    """Zone de lancement déduite de l'application et du code client ; vide si l'application est inconnue ou le code manquant."""
    app = next((a for a in APPLICATIONS if a["cle"] == (application or "").strip().lower()), None)
    if app is None:
        return ""
    if app["cle"] == "ekol":
        return "ekol"
    code = (client_code or "").strip().upper()
    return f"{app['prefixe']}{code}" if code and _RE_CLIENT.match(code) else ""


def application_de_la_zone(zone: str) -> str:
    """Application d'une zone enregistrée (« docx=IPM » → biolog) ; vide si inconnue."""
    z = (zone or "").strip()
    if z == "ekol":
        return "ekol"
    return "biolog" if z.startswith("docx=") else "aizenta" if z.startswith("doc=") else ""


# Lot 503.2 : en plus de https://… et de http://<IP du réseau local>, un NOM COURT de machine du réseau local (« SERVEUR », « WENDSERVEUR ») est accepté, car l'IP d'un serveur
# en DHCP peut changer. Nom court = UN SEUL mot (lettres, chiffres, tiret, souligné ; au moins une lettre : pas de « 3232235777 », forme numérique d'une IP), sans point :
# il ne peut donc pas désigner une machine d'Internet. http:// reste réservé à ces noms et aux IP 10.x / 172.x / 192.x.
_NOM_COURT = r"(?=[A-Za-z0-9_-]*[A-Za-z])[A-Za-z0-9_-]{1,63}"
_RE_URL_LOCALE = re.compile(r"^(https://[A-Za-z0-9.-]+(:\d{1,5})?(/.*)?|http://(10|172|192)\.[0-9.]+(:\d{1,5})?(/.*)?|http://" + _NOM_COURT + r"(:\d{1,5})?(/.*)?)$")
_RE_NOM_SEUL = re.compile(r"^" + _NOM_COURT + r"(:\d{1,5})?(/.*)?$")            # « WENDSERVEUR », « WENDSERVEUR:8750 » saisis sans « http:// »
_RE_BASE = re.compile(r"^[A-Za-z0-9_.-]{1,60}$")
_RE_CLIENT = re.compile(r"^[A-Za-z0-9_-]{1,30}$")


# ---------------------------------------------------------------------------------------------------------------------------- outils
def maintenant_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def hash_secret(valeur: str) -> str:
    """Empreinte SHA-256 (le jeton et l'identifiant Android sont des valeurs longues et aléatoires : une empreinte simple suffit ; rien de lisible n'est gardé)."""
    return hashlib.sha256(str(valeur or "").encode("utf-8")).hexdigest()


def jetons_egaux(jeton_recu: str, empreinte_enregistree: str) -> bool:
    """Comparaison à temps constant du jeton présenté avec l'empreinte gardée."""
    return bool(jeton_recu) and bool(empreinte_enregistree) and hmac.compare_digest(hash_secret(jeton_recu), empreinte_enregistree)


def nettoyer(texte: Any, longueur: int) -> str:
    """Texte saisi : espaces superflus retirés, caractères de contrôle supprimés, longueur bornée."""
    return re.sub(r"[\x00-\x1f\x7f]", "", str(texte or "")).strip()[:longueur]


def base_de_la_zone(zone: str) -> str:
    """Base que la zone ouvre (vide si la zone n'est pas dans la liste connue)."""
    return next((z["base"] for z in ZONES if z["cle"] == zone), "")


# ---------------------------------------------------------------------------------------------------------------------------- fiche
def nouvelle_fiche(android_id: str, modele: str, version_app: str, ip: str, maintenant: Optional[str] = None) -> Tuple[Dict[str, Any], str]:
    """(fiche, jeton en clair) d'un appareil qui s'enregistre : état INTERDIT par défaut, jamais autorisé tout seul. Le jeton n'est rendu qu'ici."""
    quand = maintenant or maintenant_iso()
    jeton = secrets.token_urlsafe(32)
    fiche = {"id": uuid.uuid4().hex[:16], "android_id_hash": hash_secret(android_id), "jeton_hash": hash_secret(jeton), "modele": nettoyer(modele, 80),
             "version_app": nettoyer(version_app, 30), "nom_utilisateur": "", "zone": "", "base": "", "client_code": "", "zones_choix": [], "etat": "interdit", "profil": "agent", "notes": "",
             "cree_le": quand, "derniere_connexion": None, "ip_derniere": nettoyer(ip, 64), "ip_premiere": nettoyer(ip, 64), "journal": []}
    return fiche, jeton


def vue_admin(fiche: Dict[str, Any]) -> Dict[str, Any]:
    """Fiche telle qu'elle est montrée à l'administrateur : jamais le jeton ni les empreintes ; `jeton_actif` dit si un jeton existe."""
    return {**{k: v for k, v in fiche.items() if k not in ("jeton_hash", "android_id_hash")}, "jeton_actif": bool(fiche.get("jeton_hash")),
            "nouveau": fiche.get("etat") == "interdit" and not (fiche.get("zone") or fiche.get("nom_utilisateur"))}


def valider_modifications(donnees: Dict[str, Any]) -> Tuple[Dict[str, Any], str]:
    """(champs à écrire, message d'erreur) : seuls les champs modifiables par l'administrateur, tous contrôlés. Une valeur vide est permise (efface le champ)."""
    sortie: Dict[str, Any] = {}
    if "nom_utilisateur" in donnees:
        sortie["nom_utilisateur"] = nettoyer(donnees["nom_utilisateur"], 120)
    if "notes" in donnees:
        sortie["notes"] = nettoyer(donnees["notes"], 500)
    if "numero_historique" in donnees:
        # Lot 684 : numéro autorisé de « Historique à distance » au nom duquel ce téléphone demande ses fichiers Excel / PDF
        sortie["numero_historique"] = re.sub(r"[^\d+ ]", "", str(donnees["numero_historique"] or ""))[:30]
    if "profil" in donnees:
        if donnees["profil"] not in PROFILS:
            return {}, "Profil invalide : « agent » ou « client »."
        sortie["profil"] = donnees["profil"]
    if "etat" in donnees:
        if donnees["etat"] not in ETATS:
            return {}, "État invalide : « autorise » ou « interdit »."
        sortie["etat"] = donnees["etat"]
    if "application" in donnees:
        # Lot 502 : zone principale = application + code client (la zone n'est plus saisie)
        app = nettoyer(donnees["application"], 20).lower()
        if app and not any(a["cle"] == app for a in APPLICATIONS):
            return {}, "Application inconnue : Biolog, Aizenta ou eKol."
        code = nettoyer(donnees.get("client_code"), 30).upper()
        zone = zone_depuis(app, code) if app else ""
        if app and not zone:
            return {}, "Code client manquant ou invalide : il sert à former la zone de lancement."
        sortie["zone"] = zone
    elif "zone" in donnees:
        zone = nettoyer(donnees["zone"], 40)
        if zone and not _RE_ZONE.match(zone):
            return {}, "Zone invalide : « docx=CMC », « doc=PMT », « ekol »… (lettres, chiffres, tiret)."
        sortie["zone"] = zone
    if "mode" in donnees:
        if donnees["mode"] not in MODES:
            return {}, "Mode de connexion invalide : automatique, Internet ou serveur local."
        sortie["mode"] = donnees["mode"]
    if "urls_locales" in donnees or "url_locale" in donnees:
        # Lot 503 : jusqu'à 5 adresses du serveur local (l'IP d'un serveur peut changer, ou le DNS ne pas retrouver le nom de la machine) ;
        # le téléphone les essaie dans l'ordre. « url_locale » (une seule adresse, lot 502) reste accepté.
        brutes = donnees.get("urls_locales") if "urls_locales" in donnees else [donnees.get("url_locale")]
        if not isinstance(brutes, list):
            return {}, "Adresses du serveur local : une liste est attendue."
        urls: List[str] = []
        for u in brutes:
            url = nettoyer(u, 120).rstrip("/")
            if url and _RE_NOM_SEUL.match(url):
                url = "http://" + url                      # lot 503.2 : un nom court saisi sans « http:// » est complété (« SERVEUR » → « http://SERVEUR »)
            if not url or url in urls:
                continue                                   # ligne vide ou adresse répétée : ignorée
            if not _RE_URL_LOCALE.match(url):
                return {}, f"Adresse du serveur local invalide : « {url} » (https://…, ou http:// seulement pour un nom court du réseau local comme SERVEUR, ou une adresse 10.x, 172.x, 192.168.x)."
            urls.append(url)
        if len(urls) > MAX_URLS_LOCALES:
            return {}, f"Adresses du serveur local : {MAX_URLS_LOCALES} au maximum."
        sortie["urls_locales"] = urls
        sortie["url_locale"] = urls[0] if urls else ""
    if "base" in donnees:
        base = nettoyer(donnees["base"], 60)
        if base and not _RE_BASE.match(base):
            return {}, "Nom de base invalide : lettres, chiffres, point, tiret, souligné."
        sortie["base"] = base
    if "client_code" in donnees:
        code = nettoyer(donnees["client_code"], 30).upper()
        if code and not _RE_CLIENT.match(code):
            return {}, "Code client invalide : lettres, chiffres, tiret, souligné."
        sortie["client_code"] = code
    if "zones_choix" in donnees:
        zones, erreur = valider_zones_choix(donnees["zones_choix"])
        if erreur:
            return {}, erreur
        sortie["zones_choix"] = zones
    return sortie, ""


# ---------------------------------------------------------------------------------------------------------------------------- lot 501 : choix de la zone au lancement
# Demande du propriétaire (28/11/2026) : « pour moi, super-admin, je veux pouvoir choisir la zone sur laquelle je me connecte dès le lancement de Loois Mobile ».
# Le choix se fait AVANT la connexion de l'utilisateur : il est donc attaché au TÉLÉPHONE. L'administrateur liste, dans la fiche de l'appareil, les zones
# supplémentaires permises (zone + base + code client) ; l'APK envoie la zone choisie dans l'en-tête « X-Zone » et SAWALI la vérifie à CHAQUE appel.
# Un appareil sans zones au choix fonctionne exactement comme avant (zone unique imposée).
MAX_ZONES_CHOIX = 50          # lot 503 : la liste du propriétaire compte déjà plus de 10 zones
MAX_URLS_LOCALES = 5          # lot 503 : adresses du serveur local par téléphone


def valider_zones_choix(valeur: Any) -> Tuple[List[Dict[str, str]], str]:
    """(zones nettoyées, message d'erreur) : liste de {zone, base, client_code} ; une zone n'apparaît qu'une fois ; base par défaut = celle de la zone connue."""
    if valeur in (None, ""):
        return [], ""
    if not isinstance(valeur, list):
        return [], "Zones au choix : une liste est attendue."
    if len(valeur) > MAX_ZONES_CHOIX:
        return [], f"Zones au choix : {MAX_ZONES_CHOIX} au maximum."
    sortie: List[Dict[str, str]] = []
    lignes: Dict[str, int] = {}                          # zone -> numéro de la ligne (1, 2…) où elle apparaît d'abord
    for numero, z in enumerate(valeur, start=1):
        if not isinstance(z, dict):
            return [], "Zones au choix : chaque ligne doit indiquer l'application, la base et le code client."
        if z.get("application"):
            # Lot 502 : la zone se déduit de l'application et du code client
            app = nettoyer(z.get("application"), 20).lower()
            if not any(a["cle"] == app for a in APPLICATIONS):
                return [], f"Application inconnue : « {app} » (Biolog, Aizenta ou eKol)."
            zone = zone_depuis(app, z.get("client_code"))
            if not zone:
                return [], f"Code client manquant ou invalide pour l'application « {app} »."
        else:
            zone = nettoyer(z.get("zone"), 40)
        if not zone:
            continue                                     # ligne vide de l'écran : ignorée
        if not _RE_ZONE.match(zone):
            return [], f"Zone au choix invalide : « {zone} » (docx=CMC, doc=PMT, ekol…)."
        base = nettoyer(z.get("base"), 60) or base_de_la_zone(zone)
        if not base or not _RE_BASE.match(base):
            return [], f"Base invalide ou manquante pour la zone « {zone} »."
        code = nettoyer(z.get("client_code"), 30).upper()
        if not code or not _RE_CLIENT.match(code):
            return [], f"Code client invalide ou manquant pour la zone « {zone} »."
        deja = next((x for x in sortie if x["zone"] == zone), None)
        if deja is not None:
            # Lot 503 : même application, même base, même code client = ligne répétée, ignorée sans erreur ;
            # même zone avec une AUTRE base = conflit (SAWALI ne saurait pas quelle base ouvrir)
            if deja["base"] == base and deja["client_code"] == code:
                continue
            return [], (f"La zone « /{zone} » est listée deux fois avec des bases différentes (lignes {lignes[zone]} et {numero} : "
                        f"« {deja['base']} » et « {base} ») : gardez une seule ligne.")
        lignes[zone] = numero
        sortie.append({"zone": zone, "base": base, "client_code": code})
    return sortie, ""


def libelle_zone(zone: str) -> str:
    connue = next((z["libelle"] for z in ZONES if z["cle"] == zone), "")
    if connue:
        return connue
    app = next((a["libelle"] for a in APPLICATIONS if a["cle"] == application_de_la_zone(zone)), "")
    return f"{app} — {zone.split('=', 1)[1]}" if app and "=" in zone else (app or zone)


def zones_permises(fiche: Dict[str, Any]) -> List[Dict[str, str]]:
    """Zones que l'appareil peut choisir : sa zone principale d'abord, puis les zones au choix (sans doublon). Vide = pas de choix (zone unique)."""
    # Lot 503 : la liste PARTAGÉE de SAWALI (la même pour tous les téléphones de super-administrateur) d'abord, puis les zones propres à la fiche
    extra = [z for z in list(fiche.get("_partagees") or []) + list(fiche.get("zones_choix") or []) if isinstance(z, dict) and z.get("zone")]
    if not extra or (fiche.get("profil") or "agent") != "super_admin":     # lot 502 : choix de la zone = téléphone du super-administrateur seulement
        return []
    liste: List[Dict[str, str]] = []
    if fiche.get("zone"):
        liste.append({"zone": fiche["zone"], "base": fiche.get("base") or "", "client_code": fiche.get("client_code") or ""})
    for z in extra:
        if not any(x["zone"] == z["zone"] for x in liste):
            liste.append({"zone": z["zone"], "base": z.get("base") or "", "client_code": z.get("client_code") or ""})
    return [{**z, "libelle": libelle_zone(z["zone"])} for z in liste]


def zone_effective(fiche: Dict[str, Any], demandee: Optional[str]) -> Tuple[Dict[str, Any], bool]:
    """(fiche à utiliser, zone acceptée) : sans demande → fiche telle quelle ; demande permise → copie avec zone, base et client de cette zone ;
    demande non permise → (fiche telle quelle, False). La fiche enregistrée n'est jamais modifiée."""
    demandee = nettoyer(demandee, 40)
    if not demandee or demandee == fiche.get("zone"):
        return fiche, True
    z = next((x for x in zones_permises(fiche) if x["zone"] == demandee), None)
    if z is None:
        return fiche, False
    return {**fiche, "zone": z["zone"], "base": z["base"], "client_code": z["client_code"]}, True


def reponse_statut(fiche: Dict[str, Any]) -> Dict[str, Any]:
    """Ce que l'APK reçoit de son statut : de quoi se lancer (zone, base, utilisateur) ou le motif du refus. Jamais d'empreinte ni d'IP."""
    autorise = fiche.get("etat") == "autorise"
    return {"etat": fiche.get("etat"), "autorise": autorise, "profil": fiche.get("profil") or "agent", "nom_utilisateur": fiche.get("nom_utilisateur") or "",
            "zone": fiche.get("zone") if autorise else "", "base": fiche.get("base") if autorise else "", "client_code": fiche.get("client_code") if autorise else "",
            "zones": [{"zone": z["zone"], "libelle": z["libelle"], "base": z["base"]} for z in zones_permises(fiche)] if autorise else [],
            # Lot 502 : réglages réseau décidés par le super-administrateur dans SAWALI (le téléphone ne les modifie plus)
            "reglages": {"mode": fiche.get("mode") or "auto", "url_locale": fiche.get("url_locale") or "",
                         "urls_locales": fiche.get("urls_locales") or ([fiche["url_locale"]] if fiche.get("url_locale") else [])} if autorise else {},
            "message": "" if autorise else "Accès interdit : cet appareil n'est pas encore autorisé par l'administrateur SAWALI."}


# ---------------------------------------------------------------------------------------------------------------------------- stockage
async def lire_tous(db) -> Dict[str, Dict[str, Any]]:
    fiche = await db.settings.find_one({"_id": ID_FICHE}) or {}
    return {k: v for k, v in (fiche.get("appareils") or {}).items() if isinstance(v, dict)}


async def lire_un(db, appareil_id: str) -> Optional[Dict[str, Any]]:
    return (await lire_tous(db)).get(appareil_id)


async def trouver_par_android_id(db, android_id: str) -> Optional[Dict[str, Any]]:
    h = hash_secret(android_id)
    return next((f for f in (await lire_tous(db)).values() if f.get("android_id_hash") == h), None)


async def trouver_par_jeton(db, jeton: str) -> Optional[Dict[str, Any]]:
    """Fiche dont l'empreinte correspond au jeton présenté (None si inconnu). Lot 503 : la copie rendue porte aussi la liste PARTAGÉE des zones au choix
    (clé « _partagees », jamais enregistrée) : une seule lecture de la base par appel."""
    if not jeton:
        return None
    h = hash_secret(jeton)
    doc = await db.settings.find_one({"_id": ID_FICHE}) or {}
    fiche = next((f for f in (doc.get("appareils") or {}).values() if isinstance(f, dict) and hmac.compare_digest(f.get("jeton_hash") or "", h)), None)
    return None if fiche is None else {**fiche, "_partagees": doc.get("zones_partagees") or []}


async def lire_zones_partagees(db) -> Tuple[List[Dict[str, str]], bool]:
    """(liste partagée des zones au choix, déjà enregistrée ?). Lot 503 : au premier affichage, la liste est proposée à partir des zones déjà saisies
    dans les fiches des téléphones (lots 501-502), sans doublon."""
    doc = await db.settings.find_one({"_id": ID_FICHE}) or {}
    if "zones_partagees" in doc:
        return list(doc.get("zones_partagees") or []), True
    union: List[Dict[str, str]] = []
    for f in (doc.get("appareils") or {}).values():
        for z in (f.get("zones_choix") or []) if isinstance(f, dict) else []:
            if isinstance(z, dict) and z.get("zone") and not any(x["zone"] == z["zone"] for x in union):
                union.append({"zone": z["zone"], "base": z.get("base") or "", "client_code": z.get("client_code") or ""})
    return union, False


async def ecrire_zones_partagees(db, zones: List[Dict[str, str]]) -> None:
    """Enregistre la liste partagée et vide les zones propres à chaque fiche (lots 501-502) : elles ont été reprises dans la liste partagée,
    et une zone retirée de la liste ne doit plus réapparaître par une fiche."""
    fiches = await lire_tous(db)
    vider = {f"appareils.{i}.zones_choix": [] for i, f in fiches.items() if f.get("zones_choix")}
    await db.settings.update_one({"_id": ID_FICHE}, {"$set": {"zones_partagees": zones, **vider}}, upsert=True)


async def creer(db, fiche: Dict[str, Any]) -> None:
    await db.settings.update_one({"_id": ID_FICHE}, {"$set": {f"appareils.{fiche['id']}": fiche}}, upsert=True)


async def modifier(db, appareil_id: str, champs: Dict[str, Any]) -> None:
    await db.settings.update_one({"_id": ID_FICHE}, {"$set": {f"appareils.{appareil_id}.{k}": v for k, v in champs.items()}})


async def noter_connexion(db, appareil_id: str, ip: str, version_app: str, resultat: str, maintenant: Optional[str] = None) -> None:
    """Dernière connexion : heure, IP VUE PAR LE SERVEUR, version de l'APK ; ajoute une ligne au journal de l'appareil (les 20 dernières seulement)."""
    quand = maintenant or maintenant_iso()
    await db.settings.update_one({"_id": ID_FICHE}, {
        "$set": {f"appareils.{appareil_id}.derniere_connexion": quand, f"appareils.{appareil_id}.ip_derniere": nettoyer(ip, 64),
                 f"appareils.{appareil_id}.version_app": nettoyer(version_app, 30)},
        "$push": {f"appareils.{appareil_id}.journal": {"$each": [{"quand": quand, "ip": nettoyer(ip, 64), "resultat": resultat}], "$slice": -MAX_JOURNAL}}})


async def supprimer(db, appareil_id: str) -> bool:
    existe = await lire_un(db, appareil_id)
    if not existe:
        return False
    await db.settings.update_one({"_id": ID_FICHE}, {"$unset": {f"appareils.{appareil_id}": ""}})
    return True


def candidats_nettoyage(fiches: Dict[str, Dict[str, Any]], modele: str = "") -> List[Dict[str, Any]]:
    """Appareils à nettoyer : INTERDITS et jamais renseignés (badge « Nouveau » : ni utilisateur ni zone), éventuellement d'un modèle donné (« robolectric » = tests). Un appareil autorisé ou déjà renseigné n'est JAMAIS candidat."""
    m = (modele or "").strip().lower()
    return [vue_admin(f) for f in fiches.values() if vue_admin(f)["nouveau"] and (not m or m in str(f.get("modele") or "").lower())]


async def supprimer_plusieurs(db, ids: List[str]) -> int:
    """Supprime plusieurs fiches en une seule écriture ; rend le nombre de fiches réellement présentes."""
    existants = [i for i in ids if await lire_un(db, i)]
    if existants:
        await db.settings.update_one({"_id": ID_FICHE}, {"$unset": {f"appareils.{i}": "" for i in existants}})
    return len(existants)
