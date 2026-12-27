# centre_formation.py — Lot 504 : CENTRE DE FORMATIONS, DÉMONSTRATIONS ET PRÉSENTATIONS des logiciels SAWALI (logique pure, sans base ni réseau).
#
# Demande du propriétaire (29/11/2026) : « avoir des salles : formations, démonstrations, présentations. Chaque salle est composée de tiroirs
# des noms de logiciels, sites ou autres produits numériques […] je peux y charger les contenus multimédias […] non téléchargeables ni capturables
# par les inscrits. Un inscrit peut interrompre à tout moment son parcours dans un tiroir. Depuis sa page d'accueil il peut voir ce qu'il a déjà
# consulté, là où il s'est arrêté […] À la fin des visualisations il y a des questions / réponses qui servent à évaluer […] Il peut décider de
# commencer par le parcours de contenus ou les évaluations ou les réponses […] L'IA analyse les contenus pour générer des explications, des
# questions, des évaluations, détecter les difficultés […] en marquer les points d'attention à retenir. »
#
# Vocabulaire :
#   SALLE   = formation, démonstration ou présentation ;
#   TIROIR  = un logiciel, un site ou un produit numérique rangé dans une salle (Aizenta, Biolog, e-Kol…) ;
#   CONTENU = une vidéo, un son, une image, un PDF ou un texte rangé dans un tiroir.
# Les comptes des inscrits sont des comptes SAWALI au rôle « apprenant » (mêmes sessions, mêmes connexions : code WhatsApp, clé d'accès /
# biométrie, compte Google, mot de passe) ; ce rôle n'accède à RIEN d'autre que le centre (roles_restreints.py).
# Routes : backend/routes/centre_formation.py. Tests : tests/test_centre_formation_lot504.py.
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import time
import unicodedata
from typing import Any, Dict, List, Optional, Tuple

# ---------------------------------------------------------------------------------------------------------------------------
# Collections MongoDB (nouvelles collections permises depuis le 28/11/2026)
# ---------------------------------------------------------------------------------------------------------------------------
COL_SALLES = "cf_salles"                # les salles
COL_TIROIRS = "cf_tiroirs"              # les tiroirs d'une salle
COL_CONTENUS = "cf_contenus"            # les contenus d'un tiroir
COL_QUESTIONS = "cf_questions"          # les questions d'évaluation d'un tiroir (brouillon de l'IA ou publiée)
COL_PROFILS = "cf_profils"              # la fiche d'apprenant d'un compte (secteur, logiciels, avatar)
COL_PROGRESSIONS = "cf_progressions"    # où chaque apprenant s'est arrêté dans chaque contenu
COL_TENTATIVES = "cf_tentatives"        # chaque évaluation passée
COL_CODES = "cf_codes"                  # codes WhatsApp à usage unique (jamais en clair)
COL_ECHANGES = "cf_echanges"            # questions posées à Liluvine (limite par heure, repérage des difficultés)
COL_PAIEMENTS = "cf_paiements"          # lot 505 : paiements d'une salle payante, par apprenant
COL_VISITES = "cf_visites"              # lot 506 : une fiche par apprenant et par jour (visites, contenus ouverts)
COL_SESSIONS = "cf_sessions"            # lot 506 : sessions de présence (début, fin) : qui est connecté, quand
COL_EXAMENS = "cf_examens"              # lot 506 : évaluations programmées (début, durée, tolérance), proposées par Liluvine, approuvées
COL_PASSAGES = "cf_examen_passages"     # lot 506 : heure d'entrée de chaque apprenant dans un examen (une entrée, une copie)
COL_JOURNAL_ACCES = "cf_acces_journal"  # lot 506 : prolongations, dates limites, révocations décidées par le super-administrateur
ID_VOIX = "cf_voix"                     # lot 506 : fiche `settings` de la voix clonée du super-administrateur

ROLE_APPRENANT = "apprenant"

# ---------------------------------------------------------------------------------------------------------------------------
# Listes finies (règle 10 : listes déroulantes)
# ---------------------------------------------------------------------------------------------------------------------------
TYPES_SALLE = {"formation": "Formations", "demonstration": "Démonstrations", "presentation": "Présentations"}
TYPES_CONTENU = {"video": "Vidéo", "audio": "Son", "image": "Image", "pdf": "Document PDF", "texte": "Texte"}

# Extensions admises par type de contenu, et taille maximale (octets)
EXTENSIONS = {
    "video": {"mp4": "video/mp4", "webm": "video/webm", "m4v": "video/mp4", "mov": "video/quicktime"},
    "audio": {"mp3": "audio/mpeg", "m4a": "audio/mp4", "ogg": "audio/ogg", "wav": "audio/wav"},
    "image": {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "webp": "image/webp"},
    "pdf": {"pdf": "application/pdf"},
}
TAILLE_MAX = {"video": 300 * 1024 * 1024, "audio": 60 * 1024 * 1024, "image": 12 * 1024 * 1024, "pdf": 40 * 1024 * 1024}
PAGES_PDF_MAX = 80                       # un PDF est montré page par page (images), jamais comme un fichier

SECTEURS = [
    "Pharmacie / Officine", "Clinique / Hôpital", "Laboratoire d'analyses", "Cabinet dentaire", "École / Enseignement", "Cabinet comptable",
    "Commerce / Distribution", "Industrie / Production", "Banque / Assurance / Microfinance", "Télécommunications", "Transport / Logistique",
    "Administration publique", "ONG / Association", "Informatique / Numérique", "Étudiant(e)", "Autre",
]

# Avatars proposés (dessinés par le site : une couleur + un pictogramme ; aucun fichier à charger)
AVATARS = [f"avatar-{n:02d}" for n in range(1, 17)]
AVATAR_DEFAUT = AVATARS[0]

# ---------------------------------------------------------------------------------------------------------------------------
# Codes WhatsApp (inscription et connexion) — règle 21 : limites, jamais de code en clair
# ---------------------------------------------------------------------------------------------------------------------------
CODE_DUREE = 5 * 60                      # validité d'un code (secondes)
CODE_ESSAIS = 5                          # essais par code
CODE_DELAI = 60                          # un code par minute et par numéro
CODE_PAR_HEURE = 5                       # codes par heure et par numéro
CODES_PAR_IP = 20                        # demandes par heure et par adresse IP

JETON_MEDIA_DUREE = 3 * 3600             # durée d'un jeton de lecture (une vidéo longue reste lisible jusqu'au bout)
LILUVINE_PAR_HEURE = 20                  # questions à Liluvine par heure et par apprenant
SEUIL_TERMINE = 0.9                      # une vidéo vue à 90 % est « terminée »
SEUIL_REUSSITE = 70                      # pourcentage à partir duquel une évaluation est réussie
SEUIL_DIFFICULTE = 50                    # une question ratée par plus de 50 % des apprenants est une « difficulté »


def maintenant() -> float:
    return time.time()


def sans_accents(texte: str) -> str:
    """Texte en minuscules sans accents (comparaisons et tris)."""
    t = unicodedata.normalize("NFD", str(texte or ""))
    return "".join(c for c in t if unicodedata.category(c) != "Mn").lower().strip()


def texte_propre(valeur: Any, maxi: int) -> str:
    """Texte saisi : espaces de bord retirés, caractères de contrôle supprimés, longueur bornée."""
    t = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", str(valeur or "")).strip()
    return t[:maxi]


# ---------------------------------------------------------------------------------------------------------------------------
# Numéro WhatsApp
# ---------------------------------------------------------------------------------------------------------------------------
def normaliser_whatsapp(saisie: Any, indicatif: str = "226") -> str:
    """Numéro au format international SANS « + » (chiffres seuls), ou "" s'il est invalide.

    - « +226 70 12 34 56 », « 0022670123456 », « 22670123456 » → « 22670123456 » ;
    - un numéro LOCAL (8 chiffres au Burkina Faso) reçoit l'indicatif choisi ;
    - règle ancienne du propriétaire : un « 0 » placé APRÈS l'indicatif est CONSERVÉ (« +226 07 33 23 13 » → « 22607332313 ») :
      on n'enlève jamais un zéro de tête, on ajoute seulement l'indicatif quand il manque.
    """
    brut = str(saisie or "").strip()
    international = brut.startswith("+") or brut.startswith("00")
    chiffres = re.sub(r"\D", "", brut)
    ind = re.sub(r"\D", "", str(indicatif or ""))
    if brut.startswith("00"):
        chiffres = chiffres[2:]
    if not international and ind and not (chiffres.startswith(ind) and len(chiffres) > 8 + len(ind) - 1):
        # Saisie locale : l'indicatif est ajouté devant, sans toucher au numéro
        if len(chiffres) <= 10:
            chiffres = ind + chiffres
    if not 10 <= len(chiffres) <= 15:
        return ""
    return chiffres


def masquer_numero(numero: str) -> str:
    """« 22670123456 » → « +226 •• •• •• 56 » (jamais le numéro complet dans une réponse publique)."""
    n = re.sub(r"\D", "", str(numero or ""))
    return f"+{n[:3]} •••• {n[-2:]}" if len(n) >= 8 else "••••"


# ---------------------------------------------------------------------------------------------------------------------------
# Codes à usage unique
# ---------------------------------------------------------------------------------------------------------------------------
def empreinte_code(secret: str, numero: str, usage: str, code: str) -> str:
    """Empreinte du code (HMAC-SHA256 avec le secret du serveur) : le code n'est JAMAIS gardé en clair ni journalisé."""
    return hmac.new(secret.encode(), f"{usage}:{numero}:{code}".encode(), hashlib.sha256).hexdigest()


def code_demandable(fiche: Optional[dict], instant: float) -> Tuple[bool, str]:
    """Un nouveau code peut-il partir vers ce numéro ? (1 par minute, 5 par heure)."""
    if not fiche:
        return True, ""
    envois = [t for t in (fiche.get("envois") or []) if instant - t < 3600]
    if envois and instant - max(envois) < CODE_DELAI:
        return False, "Un code vient d'être envoyé : patientez une minute avant d'en demander un autre."
    if len(envois) >= CODE_PAR_HEURE:
        return False, "Trop de codes demandés pour ce numéro : réessayez dans une heure."
    return True, ""


def verifier_code(fiche: Optional[dict], secret: str, numero: str, usage: str, code: str, instant: float) -> Tuple[bool, str]:
    """(juste, message). Le code est refusé s'il est absent, expiré, déjà utilisé ou après 5 essais faux."""
    if not fiche or not fiche.get("empreinte") or fiche.get("usage") != usage:
        return False, "Aucun code en attente pour ce numéro : demandez un code."
    if instant > float(fiche.get("expire") or 0):
        return False, "Code expiré : demandez un nouveau code."
    if int(fiche.get("essais") or 0) >= CODE_ESSAIS:
        return False, "Trop d'essais : demandez un nouveau code."
    attendu = str(fiche["empreinte"])
    recu = empreinte_code(secret, numero, usage, re.sub(r"\D", "", str(code or "")))
    if not hmac.compare_digest(attendu, recu):          # comparaison en temps constant
        return False, "Code incorrect."
    return True, ""


# ---------------------------------------------------------------------------------------------------------------------------
# Jeton de lecture d'un contenu (la balise <video> ne peut pas envoyer l'en-tête de session : le jeton voyage dans l'adresse)
# ---------------------------------------------------------------------------------------------------------------------------
def _b64(octets: bytes) -> str:
    return base64.urlsafe_b64encode(octets).decode().rstrip("=")


def _deb64(texte: str) -> bytes:
    return base64.urlsafe_b64decode(texte + "=" * (-len(texte) % 4))


def creer_jeton_media(secret: str, user_id: str, contenu_id: str, instant: float, duree: int = JETON_MEDIA_DUREE) -> str:
    """Jeton signé, court, lié à UN apprenant et UN contenu : une adresse copiée ne sert ni à un autre contenu ni après son expiration."""
    corps = _b64(json.dumps({"u": user_id, "c": contenu_id, "e": int(instant + duree)}, separators=(",", ":")).encode())
    signature = _b64(hmac.new(secret.encode(), f"media.{corps}".encode(), hashlib.sha256).digest())
    return f"{corps}.{signature}"


def lire_jeton_media(secret: str, jeton: str, contenu_id: str, instant: float) -> Optional[str]:
    """Identifiant de l'apprenant si le jeton est valable pour ce contenu, sinon None."""
    try:
        corps, signature = str(jeton or "").split(".", 1)
        attendu = _b64(hmac.new(secret.encode(), f"media.{corps}".encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(attendu, signature):
            return None
        donnees = json.loads(_deb64(corps))
        if donnees.get("c") != contenu_id or instant > float(donnees.get("e") or 0):
            return None
        return str(donnees.get("u") or "") or None
    except Exception:  # noqa: BLE001 — jeton abîmé = jeton refusé
        return None


def plage_demandee(entete: Optional[str], taille: int) -> Optional[Tuple[int, int]]:
    """En-tête HTTP « Range: bytes=a-b » → (début, fin incluse) ; None s'il est absent ou invalide.
    C'est ce qui permet d'avancer dans une vidéo et de REPRENDRE là où l'on s'était arrêté sans tout recharger."""
    m = re.fullmatch(r"\s*bytes=(\d*)-(\d*)\s*", entete or "")
    if not m or taille <= 0:
        return None
    a, b = m.group(1), m.group(2)
    if a == "" and b == "":
        return None
    if a == "":                                   # « -500 » : les 500 derniers octets
        longueur = min(int(b), taille)
        return taille - longueur, taille - 1
    debut = int(a)
    fin = min(int(b), taille - 1) if b else taille - 1
    if debut > fin or debut >= taille:
        return None
    return debut, fin


# ---------------------------------------------------------------------------------------------------------------------------
# Fichiers déposés
# ---------------------------------------------------------------------------------------------------------------------------
def controle_fichier(type_contenu: str, nom_fichier: str, taille: int) -> Tuple[str, str]:
    """(extension, type MIME) d'un fichier admis ; ValueError avec un message clair sinon."""
    if type_contenu not in EXTENSIONS:
        raise ValueError("Ce type de contenu n'attend pas de fichier.")
    ext = (nom_fichier or "").rsplit(".", 1)[-1].lower() if "." in (nom_fichier or "") else ""
    admis = EXTENSIONS[type_contenu]
    if ext not in admis:
        raise ValueError(f"Fichier refusé : pour « {TYPES_CONTENU[type_contenu]} », déposez un fichier {', '.join('.' + e for e in admis)}.")
    if taille <= 0:
        raise ValueError("Fichier vide.")
    if taille > TAILLE_MAX[type_contenu]:
        raise ValueError(f"Fichier trop lourd : {TAILLE_MAX[type_contenu] // (1024 * 1024)} Mo au plus pour « {TYPES_CONTENU[type_contenu]} ».")
    return ext, admis[ext]


# ---------------------------------------------------------------------------------------------------------------------------
# Progression
# ---------------------------------------------------------------------------------------------------------------------------
def progression_validee(type_contenu: str, position: Any, duree: Any, termine: Any, pages: int = 0) -> Dict[str, Any]:
    """Progression envoyée par le lecteur, bornée : position (secondes, ou numéro de page pour un PDF), durée, terminé.
    Une vidéo ou un son vu à 90 % est terminé ; un PDF l'est à sa dernière page ; une image ou un texte dès l'ouverture."""
    try:
        pos = max(0.0, float(position or 0))
    except (TypeError, ValueError):
        pos = 0.0
    try:
        dur = max(0.0, float(duree or 0))
    except (TypeError, ValueError):
        dur = 0.0
    fini = bool(termine)
    if type_contenu in ("video", "audio"):
        dur = min(dur, 12 * 3600.0)
        pos = min(pos, dur) if dur else min(pos, 12 * 3600.0)
        if dur and pos / dur >= SEUIL_TERMINE:
            fini = True
    elif type_contenu == "pdf":
        dur = float(max(1, pages))
        pos = float(min(max(1, int(pos or 1)), int(dur)))
        if pos >= dur:
            fini = True
    else:                                           # image, texte : vu = terminé
        pos, dur, fini = 1.0, 1.0, True
    return {"position": round(pos, 1), "duree": round(dur, 1), "termine": fini}


def avancement_contenu(type_contenu: str, prog: Optional[dict]) -> int:
    """Pourcentage (0 à 100) d'un contenu pour un apprenant."""
    if not prog:
        return 0
    if prog.get("termine"):
        return 100
    duree = float(prog.get("duree") or 0)
    if duree <= 0:
        return 0
    return max(1, min(99, int(round(100 * float(prog.get("position") or 0) / duree))))


def avancement_tiroir(contenus: List[dict], progressions: Dict[str, dict]) -> Dict[str, Any]:
    """Bilan d'un tiroir pour un apprenant : pourcentage, contenus terminés, contenu où REPRENDRE (premier non terminé déjà ouvert,
    sinon premier jamais ouvert), date de la dernière consultation."""
    total = len(contenus)
    termines, somme, dernier = 0, 0, ""
    reprendre, premier_neuf = None, None
    for c in contenus:
        p = progressions.get(c["id"])
        pct = avancement_contenu(c.get("type") or "", p)
        somme += pct
        if pct >= 100:
            termines += 1
        elif p and reprendre is None:
            reprendre = c["id"]
        elif not p and premier_neuf is None:
            premier_neuf = c["id"]
        if p and str(p.get("vu_le") or "") > dernier:
            dernier = str(p.get("vu_le"))
    etat = "non commencé" if not dernier else ("terminé" if total and termines == total else "en cours")
    return {"total": total, "termines": termines, "pourcentage": int(round(somme / total)) if total else 0, "etat": etat,
            "reprendre": reprendre or premier_neuf, "vu_le": dernier or None}


# ---------------------------------------------------------------------------------------------------------------------------
# Questions et évaluations
# ---------------------------------------------------------------------------------------------------------------------------
def question_validee(brut: Any) -> Optional[Dict[str, Any]]:
    """Question à choix unique bien formée (énoncé, 2 à 6 choix distincts, bonne réponse, explication), sinon None.
    Sert aux questions saisies par le super-administrateur comme à celles proposées par l'IA (jamais crues sur parole)."""
    if not isinstance(brut, dict):
        return None
    enonce = texte_propre(brut.get("enonce"), 500)
    choix = [texte_propre(c, 300) for c in (brut.get("choix") or []) if texte_propre(c, 300)]
    try:
        bonne = int(brut.get("bonne"))
    except (TypeError, ValueError):
        return None
    if len(enonce) < 5 or not 2 <= len(choix) <= 6 or not 0 <= bonne < len(choix):
        return None
    if len({sans_accents(c) for c in choix}) != len(choix):          # deux choix identiques : question ambiguë
        return None
    return {"enonce": enonce, "choix": choix, "bonne": bonne, "explication": texte_propre(brut.get("explication"), 1000),
            "contenu_id": texte_propre(brut.get("contenu_id"), 80) or None}


def question_pour_apprenant(q: dict, avec_reponse: bool) -> Dict[str, Any]:
    """Question montrée à l'apprenant : la bonne réponse et l'explication ne partent QUE dans le corrigé."""
    sortie = {"id": q["id"], "enonce": q["enonce"], "choix": list(q.get("choix") or []), "contenu_id": q.get("contenu_id")}
    if avec_reponse:
        sortie.update({"bonne": q.get("bonne"), "explication": q.get("explication") or ""})
    return sortie


def corriger(questions: List[dict], reponses: Dict[str, Any]) -> Dict[str, Any]:
    """Corrige une évaluation : note, pourcentage, détail par question, contenus À REVOIR (ceux des questions ratées)."""
    details, justes, a_revoir = [], 0, []
    for q in questions:
        choisi = reponses.get(q["id"])
        try:
            choisi = int(choisi) if choisi is not None and str(choisi) != "" else None
        except (TypeError, ValueError):
            choisi = None
        juste = choisi is not None and choisi == q.get("bonne")
        justes += 1 if juste else 0
        if not juste and q.get("contenu_id") and q["contenu_id"] not in a_revoir:
            a_revoir.append(q["contenu_id"])
        details.append({"question_id": q["id"], "choisi": choisi, "bonne": q.get("bonne"), "juste": juste})
    total = len(questions)
    pourcentage = int(round(100 * justes / total)) if total else 0
    return {"score": justes, "total": total, "pourcentage": pourcentage, "reussie": pourcentage >= SEUIL_REUSSITE, "details": details,
            "a_revoir": a_revoir}


def difficultes(questions: List[dict], tentatives: List[dict]) -> List[Dict[str, Any]]:
    """Repérage des difficultés d'un tiroir : pour chaque question, nombre de réponses, taux d'échec, drapeau « difficulté »
    (plus de la moitié des réponses fausses, sur au moins 3 réponses). Les plus ratées d'abord."""
    compte: Dict[str, List[int]] = {}
    for t in tentatives:
        for d in t.get("details") or []:
            c = compte.setdefault(d.get("question_id"), [0, 0])
            c[0] += 1
            c[1] += 0 if d.get("juste") else 1
    sortie = []
    for q in questions:
        reponses, fausses = compte.get(q["id"], [0, 0])
        taux = int(round(100 * fausses / reponses)) if reponses else 0
        sortie.append({"question_id": q["id"], "enonce": q["enonce"], "contenu_id": q.get("contenu_id"), "reponses": reponses, "fausses": fausses,
                       "taux_echec": taux, "difficulte": reponses >= 3 and taux > SEUIL_DIFFICULTE})
    sortie.sort(key=lambda x: (-x["taux_echec"], -x["reponses"]))
    return sortie


# ---------------------------------------------------------------------------------------------------------------------------
# Analyse par l'IA (Liluvine) : explications, points d'attention, questions
# ---------------------------------------------------------------------------------------------------------------------------
ANALYSE_SYSTEME = (
    "Tu es Liluvine, formatrice de SAWALI SMART SYSTEMS (Ouagadougou, Burkina Faso). On te remet les contenus d'un « tiroir » de formation "
    "consacré à un logiciel ou un produit numérique. Tu les lis et tu les comprends, puis tu prépares le travail de l'apprenant.\n"
    "Réponds UNIQUEMENT par un objet JSON, sans texte autour, de la forme :\n"
    '{"resume": "explication d\'ensemble du tiroir, 4 à 8 phrases simples",\n'
    ' "points": ["point d\'attention à retenir", "…"],\n'
    ' "contenus": [{"id": "identifiant du contenu", "resume": "ce que montre ce contenu, 2 à 4 phrases", "points": ["à retenir", "…"]}],\n'
    ' "questions": [{"enonce": "question", "choix": ["A", "B", "C", "D"], "bonne": 0, "explication": "pourquoi", "contenu_id": "identifiant du contenu concerné"}]}\n'
    "Règles : français clair, vocabulaire d'un utilisateur de logiciel de gestion ; 5 à 8 points d'attention pour le tiroir ; "
    "8 à 12 questions à choix unique, 3 ou 4 choix, UNE seule bonne réponse (« bonne » = position à partir de 0), réponses fausses plausibles ; "
    "chaque question s'appuie sur un fait PRÉSENT dans les contenus (n'invente rien : ni menu, ni bouton, ni chiffre) ; "
    "si les contenus sont trop pauvres pour une question, pose moins de questions."
)

LILUVINE_SYSTEME = (
    "Tu es Liluvine, formatrice de SAWALI SMART SYSTEMS. Tu accompagnes un apprenant dans un tiroir de formation. Réponds en français, en 2 à 6 "
    "phrases simples, UNIQUEMENT à partir des notes du tiroir fournies. Si la réponse n'y est pas, dis-le franchement et conseille de revoir le "
    "contenu le plus proche ou de contacter SAWALI. Ne donne jamais la réponse d'une question d'évaluation : explique la notion."
)


def extraire_json(texte: Any) -> Optional[dict]:
    """Premier objet JSON trouvé dans la réponse de l'IA (qui ajoute parfois du texte ou des balises autour)."""
    m = re.search(r"\{.*\}", str(texte or ""), re.S)
    if not m:
        return None
    try:
        objet = json.loads(m.group(0))
    except (ValueError, TypeError):
        return None
    return objet if isinstance(objet, dict) else None


def analyse_validee(brut: Any, ids_contenus: List[str]) -> Dict[str, Any]:
    """Réponse de l'IA NETTOYÉE : seuls les contenus connus, des textes bornés, des questions bien formées (les autres sont écartées).
    L'IA propose ; le code valide ; le super-administrateur publie."""
    brut = brut if isinstance(brut, dict) else {}
    connus = set(ids_contenus)
    contenus = {}
    for c in brut.get("contenus") or []:
        if isinstance(c, dict) and c.get("id") in connus:
            contenus[c["id"]] = {"resume": texte_propre(c.get("resume"), 1500),
                                 "points": [texte_propre(p, 400) for p in (c.get("points") or []) if texte_propre(p, 400)][:8]}
    questions = []
    for q in brut.get("questions") or []:
        v = question_validee(q)
        if v:
            if v["contenu_id"] not in connus:
                v["contenu_id"] = None
            questions.append(v)
    return {"resume": texte_propre(brut.get("resume"), 3000),
            "points": [texte_propre(p, 400) for p in (brut.get("points") or []) if texte_propre(p, 400)][:12],
            "contenus": contenus, "questions": questions[:20]}


def notes_du_tiroir(tiroir: dict, contenus: List[dict], maxi: int = 12000) -> str:
    """Notes remises à Liluvine pour répondre à un apprenant : explications et points d'attention déjà validés, textes des contenus."""
    lignes = [f"Tiroir : {tiroir.get('nom')}", str(tiroir.get("description") or "")]
    ia = tiroir.get("ia") or {}
    if ia.get("resume"):
        lignes.append(f"Explication d'ensemble : {ia['resume']}")
    for p in ia.get("points") or []:
        lignes.append(f"- À retenir : {p}")
    for c in contenus:
        lignes.append(f"\nContenu « {c.get('titre')} » ({TYPES_CONTENU.get(c.get('type'), c.get('type'))}) : {c.get('description') or ''}")
        cia = c.get("ia") or {}
        if cia.get("resume"):
            lignes.append(cia["resume"])
        for p in cia.get("points") or []:
            lignes.append(f"- À retenir : {p}")
        for champ in ("texte", "transcription"):
            if c.get(champ):
                lignes.append(str(c[champ])[:3000])
    return "\n".join(l for l in lignes if l)[:maxi]


# ---------------------------------------------------------------------------------------------------------------------------
# Lot 505 (propriétaire, 30/11/2026) : image de présentation des salles, client de l'apprenant et état de son contrat,
# durée d'accès accordée à chaque apprenant, salles gratuites ou payantes avec leurs paiements.
# ---------------------------------------------------------------------------------------------------------------------------
IMAGE_SALLE_MAX = 4 * 1024 * 1024        # image de présentation d'une salle : 4 Mo au plus
ACCES_JOURS_MAX = 3650                   # durée d'accès accordée : 10 ans au plus
DEVISE_DEFAUT = "FCFA"

# Moyens de paiement proposés au super-administrateur (liste finie : liste déroulante)
MOYENS_PAIEMENT = {"orange_money": "Orange Money", "moov_money": "Moov Money", "wave": "Wave", "sank_money": "Sank Money", "coris_money": "Coris Money",
                   "especes": "Espèces", "virement": "Virement bancaire", "cheque": "Chèque", "autre": "Autre"}


def acces_apprenant(profil: Optional[dict], instant: float) -> Dict[str, Any]:
    """Durée d'accès d'un apprenant au centre : illimitée (aucune durée fixée) ou limitée à N jours comptés depuis le jour où le
    super-administrateur l'a accordée. Rend le mode, la date de fin, les jours restants et si l'accès est expiré."""
    jours = (profil or {}).get("acces_jours")
    fin_fixee = (profil or {}).get("acces_fin_s")          # lot 506 : date limite fixée ou prolongée par le super-administrateur
    try:
        jours = int(jours) if jours is not None else None
    except (TypeError, ValueError):
        jours = None
    if not jours or jours <= 0:
        return {"mode": "illimite", "jours": None, "debut": None, "fin": None, "jours_restants": None, "expire": False}
    brut = (profil or {}).get("acces_debut_s")
    try:
        debut = float(brut) if brut is not None else instant
    except (TypeError, ValueError):
        debut = instant
    fin = debut + jours * 86400
    try:
        fin = float(fin_fixee) if fin_fixee is not None else fin
    except (TypeError, ValueError):
        pass
    reste = fin - instant
    return {"mode": "limite", "jours": jours, "debut": debut, "fin": fin, "expire": reste <= 0,
            "jours_restants": 0 if reste <= 0 else int((reste + 86399) // 86400)}


def cout_pour(salle: dict, client_id: Optional[str]) -> int:
    """Lot 634 — prix d'une salle pour un apprenant : le tarif de son client s'il y en a un, sinon le prix de la salle."""
    for t in salle.get("tarifs_clients") or []:
        if client_id and t.get("client_id") == client_id:
            return max(0, int(t.get("cout") or 0))
    return max(0, int(salle.get("cout") or 0))


def echeances_valides(brut: Any, cout: int) -> Optional[List[Dict[str, Any]]]:
    """Lot 634 — échéancier : 2 à 12 tranches datées, montants positifs dont la somme fait le prix. [] = pas d'échéancier ; None = invalide."""
    if not brut:
        return []
    sortie = []
    for x in brut:
        date, montant = str((x or {}).get("date") or ""), int((x or {}).get("montant") or 0)
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date) or montant <= 0:
            return None
        sortie.append({"date": date, "montant": montant})
    sortie.sort(key=lambda x: x["date"])
    if not 2 <= len(sortie) <= 12 or sum(x["montant"] for x in sortie) != cout:
        return None
    return sortie


def situation_salle(salle: dict, paiements: List[dict], client_id: Optional[str] = None, jour: Optional[str] = None) -> Dict[str, Any]:
    """Situation d'un apprenant devant une salle : gratuite, ou payante avec le coût, le total déjà payé, le reste à payer et
    l'ouverture de l'accès. Lot 634 : prix du client ; avec un échéancier, la salle reste ouverte tant que les tranches échues sont
    payées (la première est toujours exigée) ; un paiement déclaré « en attente » ou « refusé » ne compte pas."""
    cout = cout_pour(salle, client_id)
    devise = salle.get("devise") or DEVISE_DEFAUT
    if not salle.get("payant") or cout <= 0:
        return {"payant": False, "cout": 0, "devise": devise, "paye": 0, "reste": 0, "ouvert": True}
    paye = sum(max(0, int(p.get("montant") or 0)) for p in paiements if p.get("statut") not in ("attente", "refuse"))
    attente = sum(max(0, int(p.get("montant") or 0)) for p in paiements if p.get("statut") == "attente")
    sortie = {"payant": True, "cout": cout, "devise": devise, "paye": paye, "reste": max(0, cout - paye), "ouvert": paye >= cout}
    if attente:
        sortie["en_attente"] = attente
    tranches, base = salle.get("echeances") or [], max(0, int(salle.get("cout") or 0))
    if tranches and base:
        jour = jour or time.strftime("%Y-%m-%d", time.gmtime())
        cumul, exige, prochaine = 0, 0, None
        for i, tr in enumerate(tranches):
            avant = cumul * cout // base
            cumul += tr["montant"]
            du = cumul * cout // base                                       # tarif client : tranches proportionnelles
            if i == 0 or tr["date"] < jour:
                exige = du
            if prochaine is None and du > paye:
                prochaine = {"date": tr["date"], "montant": du - max(paye, avant)}
        sortie["ouvert"] = paye >= min(exige, cout)
        if prochaine:
            sortie["echeance"] = prochaine
    return sortie


def paiement_valide(brut: Any) -> Optional[Dict[str, Any]]:
    """Paiement saisi par le super-administrateur : date AAAA-MM-JJ, montant entier positif, moyen de la liste, référence facultative."""
    if not isinstance(brut, dict):
        return None
    date = texte_propre(brut.get("date"), 10)
    try:
        montant = int(brut.get("montant"))
    except (TypeError, ValueError):
        return None
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date) or not 0 < montant <= 100_000_000 or brut.get("moyen") not in MOYENS_PAIEMENT:
        return None
    try:
        time.strptime(date, "%Y-%m-%d")
    except ValueError:
        return None
    return {"date": date, "montant": montant, "moyen": brut["moyen"], "reference": texte_propre(brut.get("reference"), 60), "note": texte_propre(brut.get("note"), 300)}


def contrat_lisible(client: Optional[dict], etat: Optional[dict]) -> Dict[str, Any]:
    """État du contrat d'un client SAWALI, en clair : « actif », « en période de grâce », « expiré », « suspendu », « sans contrat ».
    `etat` = résultat de abonnement_acces.etat_client (None si le calcul n'a pas pu se faire)."""
    if not client:
        return {"statut": "inconnu", "libelle": "Client introuvable", "echeance": None, "numero": None}
    numero, echeance = client.get("contract_number") or None, (etat or {}).get("echeance")
    compte = (client.get("account_status") or "active").lower()
    statut_abonnement = (etat or {}).get("statut")
    if compte != "active":
        statut, libelle = "suspendu", "Compte suspendu" if compte == "suspended" else "Compte désactivé"
    elif statut_abonnement == "a_jour":
        statut, libelle = "actif", "Contrat actif"
    elif statut_abonnement == "grace":
        statut, libelle = "grace", "Contrat échu, en période de grâce"
    elif statut_abonnement == "expire":
        statut, libelle = "expire", "Contrat expiré"
    elif numero or client.get("contract_signed_at"):
        statut, libelle = "actif", "Contrat sans échéance"
    else:
        statut, libelle = "sans_contrat", "Sans contrat"
    return {"statut": statut, "libelle": libelle, "echeance": echeance, "numero": numero}


# ---------------------------------------------------------------------------------------------------------------------------
# Lot 506 (propriétaire, 30/11/2026) : contrat expiré = accès bloqué par défaut (le super-administrateur décide), statistiques,
# vocal d'accompagnement transcrit, lecture de la transcription par la voix clonée, illustration venue du Story Studio.
# ---------------------------------------------------------------------------------------------------------------------------
DECISIONS_ACCES = {"auto": "Automatique : bloqué si le contrat du client est expiré", "autorise": "Autorisé même si le contrat est expiré",
                   "bloque": "Bloqué par décision du super-administrateur"}
STATUTS_CONTRAT_BLOQUANTS = ("expire", "suspendu")
VOCAL_MAX = 25 * 1024 * 1024             # vocal d'accompagnement : 25 Mo (limite de la transcription automatique)
ECHANTILLON_VOIX_MAX = 10 * 1024 * 1024  # échantillon pour cloner une voix : 10 Mo
NARRATION_MAX = 20000                    # caractères lus par la voix clonée pour un contenu
TTS_MORCEAU = 4000                       # caractères envoyés par appel à la synthèse vocale
EXTENSIONS_ILLUSTRATION = {**EXTENSIONS["image"], **EXTENSIONS["video"]}
ILLUSTRATION_MAX = 120 * 1024 * 1024     # illustration (image ou courte vidéo générée par IA) : 120 Mo


def blocage_apprenant(profil: Optional[dict], contrat: Optional[dict], instant: float) -> Dict[str, Any]:
    """L'apprenant peut-il entrer dans les salles ? Dans l'ordre :
      1. décision « bloqué » du super-administrateur ;
      2. durée d'accès accordée dépassée ;
      3. contrat du client expiré ou compte du client suspendu → BLOQUÉ PAR DÉFAUT, sauf décision « autorisé ».
    Un contrat en période de grâce, sans échéance ou absent ne bloque pas."""
    decision = (profil or {}).get("acces_decision") or "auto"
    if decision == "bloque":
        return {"bloque": True, "motif": "decision", "message": "Votre accès au centre a été suspendu par SAWALI. Contactez SAWALI SMART SYSTEMS."}
    acces = acces_apprenant(profil, instant)
    if acces["expire"]:
        return {"bloque": True, "motif": "duree", "message": f"La durée d'accès accordée par SAWALI ({acces['jours']} jour(s)) est terminée. Contactez SAWALI pour la prolonger."}
    if contrat and contrat.get("statut") in STATUTS_CONTRAT_BLOQUANTS and decision != "autorise":
        return {"bloque": True, "motif": "contrat", "message": f"L'accès aux salles est suspendu : {contrat.get('libelle', 'contrat expiré').lower()} pour votre structure. Contactez SAWALI SMART SYSTEMS."}
    return {"bloque": False, "motif": None, "message": ""}


def decouper_texte(texte: str, maxi: int = TTS_MORCEAU) -> List[str]:
    """Découpe un texte en morceaux d'au plus `maxi` caractères, coupés de préférence en fin de phrase
    (la synthèse vocale accepte une longueur limitée par appel)."""
    reste, morceaux = texte_propre(texte, NARRATION_MAX), []
    while reste:
        if len(reste) <= maxi:
            morceaux.append(reste)
            break
        coupe = max(reste.rfind(". ", 0, maxi), reste.rfind("! ", 0, maxi), reste.rfind("? ", 0, maxi), reste.rfind("\n", 0, maxi))
        if coupe < maxi // 2:
            coupe = reste.rfind(" ", 0, maxi)
        if coupe <= 0:
            coupe = maxi - 1
        morceaux.append(reste[:coupe + 1].strip())
        reste = reste[coupe + 1:].strip()
    return [m for m in morceaux if m]


def jours_periode(fin: float, jours: int) -> List[str]:
    """Les `jours` derniers jours (AAAA-MM-JJ, heure du Burkina Faso = UTC), du plus ancien à aujourd'hui."""
    return [time.strftime("%Y-%m-%d", time.gmtime(fin - 86400 * n)) for n in range(max(1, jours) - 1, -1, -1)]


def statistiques(jours: List[str], visites: List[dict], progressions: List[dict], tentatives: List[dict], inscriptions: List[str],
                 tiroirs: List[dict], contenus: List[dict]) -> Dict[str, Any]:
    """Statistiques d'accès et d'utilisation du centre sur une période (toutes les listes sont déjà limitées à la période) :
    chiffres clés, série par jour (visiteurs, contenus ouverts, inscriptions), tableau par tiroir, contenus les plus consultés."""
    par_jour = {j: {"jour": j, "visiteurs": 0, "visites": 0, "contenus": 0, "inscriptions": 0} for j in jours}
    actifs = set()
    for v in visites:
        ligne = par_jour.get(v.get("jour"))
        if ligne:
            ligne["visiteurs"] += 1
            ligne["visites"] += int(v.get("visites") or 0)
            ligne["contenus"] += int(v.get("contenus") or 0)
            actifs.add(v.get("user_id"))
    for d in inscriptions:
        if str(d)[:10] in par_jour:
            par_jour[str(d)[:10]]["inscriptions"] += 1
    tiroir_de = {c["id"]: c["tiroir_id"] for c in contenus}
    lignes = {t["id"]: {"id": t["id"], "nom": t["nom"], "apprenants": set(), "ouvertures": 0, "termines": 0, "evaluations": 0, "somme": 0} for t in tiroirs}
    vues: Dict[str, int] = {}
    for p in progressions:
        ligne = lignes.get(p.get("tiroir_id") or tiroir_de.get(p.get("contenu_id")))
        if ligne:
            ligne["apprenants"].add(p.get("user_id"))
            ligne["ouvertures"] += 1
            ligne["termines"] += 1 if p.get("termine") else 0
        vues[p.get("contenu_id")] = vues.get(p.get("contenu_id"), 0) + 1
    for t in tentatives:
        ligne = lignes.get(t.get("tiroir_id"))
        if ligne:
            ligne["evaluations"] += 1
            ligne["somme"] += int(t.get("pourcentage") or 0)
    par_tiroir = [{"id": l["id"], "nom": l["nom"], "apprenants": len(l["apprenants"]), "ouvertures": l["ouvertures"], "termines": l["termines"],
                   "evaluations": l["evaluations"], "moyenne": int(round(l["somme"] / l["evaluations"])) if l["evaluations"] else None} for l in lignes.values()]
    par_tiroir.sort(key=lambda l: (-l["ouvertures"], sans_accents(l["nom"])))
    titres = {c["id"]: c.get("titre") for c in contenus}
    top = sorted(({"id": cid, "titre": titres.get(cid) or "(contenu supprimé)", "ouvertures": n} for cid, n in vues.items() if cid), key=lambda x: -x["ouvertures"])[:10]
    return {"cles": {"actifs": len(actifs), "visites": sum(l["visites"] for l in par_jour.values()), "contenus_ouverts": len(progressions),
                     "contenus_termines": sum(1 for p in progressions if p.get("termine")), "evaluations": len(tentatives),
                     "moyenne": int(round(sum(int(t.get("pourcentage") or 0) for t in tentatives) / len(tentatives))) if tentatives else None,
                     "reussies": sum(1 for t in tentatives if t.get("reussie")), "inscriptions": sum(l["inscriptions"] for l in par_jour.values())},
            "par_jour": list(par_jour.values()), "par_tiroir": par_tiroir, "top_contenus": top}


# ---------------------------------------------------------------------------------------------------------------------------------
# Lot 506 — présence des apprenants (sessions) et décisions d'accès du super-administrateur
# ---------------------------------------------------------------------------------------------------------------------------------
PRESENCE_INTERVALLE = 60       # le navigateur de l'apprenant signale sa présence toutes les 60 secondes
EN_LIGNE_S = 150               # connecté = signal reçu il y a moins de 2 min 30
SESSION_PAUSE_S = 300          # plus de 5 minutes sans signal : la session suivante est une NOUVELLE session
ACTIONS_ACCES = {"prolonger": "Prolongation", "date_limite": "Date limite fixée", "illimite": "Accès illimité",
                 "revoquer": "Accès révoqué", "retablir": "Accès rétabli"}


def en_ligne(fin_s: Any, instant: float) -> bool:
    """Un apprenant est « connecté » si son dernier signal de présence a moins de 2 min 30."""
    try:
        return instant - float(fin_s) < EN_LIGNE_S
    except (TypeError, ValueError):
        return False


def fin_de_journee(date: str) -> float:
    """« 2026-12-15 » → 15/12/2026 à 23:59:59 (heure du Burkina Faso = UTC). ValueError si la date est mal écrite."""
    from datetime import datetime, timezone
    jour = datetime.strptime(str(date)[:10], "%Y-%m-%d").replace(tzinfo=timezone.utc)
    return jour.timestamp() + 86399


def modifier_acces(profil: Optional[dict], action: str, instant: float, jours: Optional[int] = None, date: Optional[str] = None) -> Dict[str, Any]:
    """Décision du super-administrateur sur l'accès d'un apprenant (promesse de paiement, oubli, abus…). Rend les champs à écrire
    dans la fiche. « prolonger » ajoute N jours à la fin actuelle (ou à aujourd'hui si l'accès est déjà expiré) ; « date_limite »
    fixe le dernier jour ; « illimite » retire toute limite ; « revoquer » bloque tout de suite ; « retablir » lève le blocage.
    ValueError avec un message lisible si la demande ne tient pas."""
    profil = profil or {}
    if action not in ACTIONS_ACCES:
        raise ValueError("Action inconnue.")
    if action == "revoquer":
        return {"acces_decision": "bloque"}
    if action == "retablir":
        return {"acces_decision": "auto"}
    if action == "illimite":
        return {"acces_jours": None, "acces_debut_s": None, "acces_fin_s": None}
    actuel = acces_apprenant(profil, instant)
    debut = actuel["debut"] if actuel["mode"] == "limite" and actuel["debut"] is not None else instant
    if action == "prolonger":
        if not jours or not 1 <= int(jours) <= ACCES_JOURS_MAX:
            raise ValueError(f"Nombre de jours à ajouter : de 1 à {ACCES_JOURS_MAX}.")
        if actuel["mode"] != "limite":
            raise ValueError("L'accès est déjà illimité : rien à prolonger. Fixez plutôt une date limite.")
        fin = max(actuel["fin"], instant) + int(jours) * 86400
    else:
        try:
            fin = fin_de_journee(date or "")
        except ValueError:
            raise ValueError("Date limite invalide : choisissez un jour dans le calendrier.")
        if fin <= instant:
            raise ValueError("La date limite doit être aujourd'hui ou plus tard.")
        if fin - debut > ACCES_JOURS_MAX * 86400:
            raise ValueError("Date limite trop lointaine : 10 ans au plus.")
    return {"acces_debut_s": debut, "acces_fin_s": fin, "acces_jours": max(1, int(-(-(fin - debut) // 86400)))}


# ---------------------------------------------------------------------------------------------------------------------------------
# Lot 506 — évaluations programmées (examens) : Liluvine propose, le super-administrateur approuve
# ---------------------------------------------------------------------------------------------------------------------------------
EXAMEN_DUREE_DEFAUT = 60       # 1 heure par défaut
EXAMEN_TOLERANCE_DEFAUT = 15   # entrée permise jusqu'à 15 minutes après le début
EXAMEN_DUREE_MAX = 480         # 8 heures au plus
EXAMEN_TOLERANCE_MAX = 60
EXAMEN_GRACE_ENVOI_S = 120     # la copie envoyée dans les 2 minutes après la fin est acceptée (réseau lent)
ETATS_EXAMEN = {"propose": "Proposé par Liluvine (à approuver)", "approuve": "Approuvé", "annule": "Annulé"}

LILUVINE_EXAMEN_SYSTEME = (
    "Tu es Liluvine, l'assistante de SAWALI SMART SYSTEMS (Ouagadougou, heure du Burkina Faso = UTC). Tu PROPOSES la date d'une "
    "évaluation (examen) d'un tiroir du centre de formations ; le super-administrateur l'approuvera ou la corrigera. Respecte la "
    "consigne du super-administrateur si elle existe ; sinon choisis un jour ouvré, entre 8 h et 16 h, au moins 2 jours après "
    "aujourd'hui, sans chevaucher les examens déjà prévus. Durée 1 heure et tolérance de retard 15 minutes, sauf consigne contraire. "
    "Réponds UNIQUEMENT par un objet JSON : {\"titre\": \"…\", \"debut\": \"AAAA-MM-JJTHH:MM\", \"duree_heures\": 1, "
    "\"tolerance_minutes\": 15, \"raison\": \"une phrase qui explique ton choix\"}")


def debut_examen(texte: Any) -> float:
    """« 2026-12-07T09:00 » (heure du Burkina Faso = UTC) → instant. ValueError si mal écrit."""
    from datetime import datetime, timezone
    brut = str(texte or "").strip().replace(" ", "T")[:16]
    return datetime.strptime(brut, "%Y-%m-%dT%H:%M").replace(tzinfo=timezone.utc).timestamp()


def examen_valide(brut: Any, instant: float) -> Dict[str, Any]:
    """Examen saisi (ou proposé par Liluvine) : titre, début dans le futur (un an au plus), durée 15 min à 8 h (1 h par défaut),
    tolérance de retard 0 à 60 min (15 par défaut). ValueError avec un message lisible sinon."""
    if not isinstance(brut, dict):
        raise ValueError("Proposition illisible.")
    try:
        debut = debut_examen(brut.get("debut"))
    except ValueError:
        raise ValueError("Date et heure de début invalides (JJ/MM/AAAA HH:MM).")
    if debut < instant - 60:
        raise ValueError("Le début de l'examen est déjà passé : choisissez une date à venir.")
    if debut > instant + 366 * 86400:
        raise ValueError("Début trop lointain : un an au plus.")
    duree = brut.get("duree_min")
    if duree is None and brut.get("duree_heures") is not None:
        try:
            duree = round(float(brut["duree_heures"]) * 60)
        except (TypeError, ValueError):
            duree = None
    tolerance = brut.get("tolerance_min", brut.get("tolerance_minutes"))
    try:
        duree = int(duree) if duree is not None else EXAMEN_DUREE_DEFAUT
        tolerance = int(tolerance) if tolerance is not None else EXAMEN_TOLERANCE_DEFAUT
    except (TypeError, ValueError):
        raise ValueError("Durée ou tolérance invalide.")
    if not 15 <= duree <= EXAMEN_DUREE_MAX:
        raise ValueError("Durée de l'examen : de 15 minutes à 8 heures.")
    if not 0 <= tolerance <= min(EXAMEN_TOLERANCE_MAX, duree - 5):
        raise ValueError("Tolérance de retard : de 0 à 60 minutes, et plus courte que l'examen.")
    return {"titre": texte_propre(brut.get("titre"), 120) or "Évaluation", "debut_s": debut, "duree_min": duree, "tolerance_min": tolerance,
            "raison": texte_propre(brut.get("raison"), 400)}


def chevauche(ex: dict, autres: List[dict]) -> Optional[dict]:
    """Un autre examen APPROUVÉ du même tiroir dont la plage horaire recouvre celle-ci (deux examens en même temps : refusé)."""
    debut, fin = ex["debut_s"], ex["debut_s"] + ex["duree_min"] * 60
    for o in autres:
        if o.get("id") != ex.get("id") and o.get("etat") == "approuve" and debut < o["debut_s"] + o["duree_min"] * 60 and o["debut_s"] < fin:
            return o
    return None


def situation_examen(examens: List[dict], instant: float, passages: Dict[str, dict], copies: set) -> Dict[str, Any]:
    """Où en est l'apprenant devant les évaluations PROGRAMMÉES d'un tiroir ?
      - « libre »     : aucun examen approuvé, l'évaluation se passe librement (comme avant) ;
      - « ouvert »    : un examen a commencé et l'apprenant peut composer (entré à temps, ou encore dans la tolérance) ;
      - « trop_tard » : l'examen est en cours mais la tolérance de retard est dépassée ;
      - « rendu »     : sa copie de l'examen en cours est déjà rendue ;
      - « a_venir »   : prochain examen prévu ; « termine » : tous les examens sont passés.
    `passages` = entrées de l'apprenant par examen ; `copies` = examens dont il a rendu la copie."""
    approuves = sorted((e for e in examens if e.get("etat") == "approuve"), key=lambda e: e["debut_s"])
    if not approuves:
        return {"mode": "libre", "etat": "libre", "message": ""}

    def vu(e):
        return {"id": e["id"], "titre": e.get("titre"), "debut_s": e["debut_s"], "fin_s": e["debut_s"] + e["duree_min"] * 60,
                "entree_jusqu_s": e["debut_s"] + e["tolerance_min"] * 60, "duree_min": e["duree_min"], "tolerance_min": e["tolerance_min"]}
    for e in approuves:
        x = vu(e)
        if x["debut_s"] <= instant <= x["fin_s"] + EXAMEN_GRACE_ENVOI_S:
            if e["id"] in copies:
                return {"mode": "examen", "etat": "rendu", "examen": x, "message": "Votre copie est rendue. Le corrigé sera visible à la fin de l'examen."}
            if e["id"] in passages or instant <= x["entree_jusqu_s"]:
                if instant > x["fin_s"] + EXAMEN_GRACE_ENVOI_S:
                    break
                return {"mode": "examen", "etat": "ouvert", "examen": x, "message": ""}
            return {"mode": "examen", "etat": "trop_tard", "examen": x,
                    "message": f"L'examen a commencé il y a plus de {e['tolerance_min']} minutes : l'entrée est fermée. Contactez SAWALI."}
    a_venir = [vu(e) for e in approuves if e["debut_s"] > instant]
    if a_venir:
        return {"mode": "examen", "etat": "a_venir", "examen": a_venir[0], "message": "L'évaluation de ce tiroir est programmée."}
    return {"mode": "examen", "etat": "termine", "examen": vu(approuves[-1]), "message": "L'examen de ce tiroir est terminé."}


# ---------------------------------------------------------------------------------------------------------------------------------
# Lot 506 — annotations posées par le super-administrateur sur une vidéo ou une image (flèches, cadres, cercles, numéros, textes)
# Gardées comme des FORMES (jamais fusionnées dans le fichier) : coordonnées de 0 à 1 dans l'image ; pour une vidéo, chaque
# annotation a son moment d'apparition et de disparition (secondes), et l'apprenant la voit à ce moment-là.
# ---------------------------------------------------------------------------------------------------------------------------------
FORMES_ANNOTATION = ("fleche", "cadre", "cercle", "numero", "texte")
COULEURS_ANNOTATION = ("#ef4444", "#facc15", "#22c55e", "#3b82f6", "#111827", "#ffffff")
ANNOTATIONS_MAX = 300


def _entre_0_et_1(v: Any) -> float:
    f = float(v)
    if f != f:                                       # NaN
        raise ValueError
    return round(min(1.0, max(0.0, f)), 4)


def annotations_valides(liste: Any, type_contenu: str, duree: Optional[float] = None) -> List[Dict[str, Any]]:
    """Nettoie les annotations reçues du navigateur : forme connue, coordonnées ramenées entre 0 et 1, couleur de la palette,
    épaisseur 1 à 3, texte court ; pour une vidéo, début et fin en secondes (fin après le début : 5 s par défaut).
    Les annotations d'une vidéo sont rangées par moment d'apparition. ValueError si la liste est illisible ou trop longue."""
    if type_contenu not in ("video", "image"):
        raise ValueError("Seules les vidéos et les images s'annotent.")
    if not isinstance(liste, list) or len(liste) > ANNOTATIONS_MAX:
        raise ValueError(f"{ANNOTATIONS_MAX} annotations au plus.")
    propres = []
    for brut in liste:
        if not isinstance(brut, dict) or brut.get("forme") not in FORMES_ANNOTATION:
            raise ValueError("Annotation inconnue.")
        try:
            a = {"id": texte_propre(brut.get("id"), 40) or secrets_token(), "forme": brut["forme"],
                 "x1": _entre_0_et_1(brut.get("x1")), "y1": _entre_0_et_1(brut.get("y1")),
                 "x2": _entre_0_et_1(brut.get("x2", brut.get("x1"))), "y2": _entre_0_et_1(brut.get("y2", brut.get("y1"))),
                 "couleur": brut.get("couleur") if brut.get("couleur") in COULEURS_ANNOTATION else COULEURS_ANNOTATION[0],
                 "epaisseur": min(3, max(1, int(brut.get("epaisseur") or 2)))}
        except (TypeError, ValueError):
            raise ValueError("Position d'annotation invalide.")
        if a["forme"] == "numero":
            try:
                a["numero"] = min(99, max(1, int(brut.get("numero") or 1)))
            except (TypeError, ValueError):
                a["numero"] = 1
        if a["forme"] == "texte":
            a["texte"] = texte_propre(brut.get("texte"), 120)
            try:                                  # taille du texte : 1 petit … 4 très grand (2 par défaut)
                a["taille"] = min(4, max(1, int(brut.get("taille") or 2)))
            except (TypeError, ValueError):
                a["taille"] = 2
            if not a["texte"]:
                continue                              # un texte vide ne s'affiche pas
        if type_contenu == "video":
            try:
                debut = max(0.0, float(brut.get("debut") or 0))
                fin = float(brut.get("fin")) if brut.get("fin") is not None else debut + 5
            except (TypeError, ValueError):
                raise ValueError("Moment d'apparition invalide.")
            if duree:
                debut, fin = min(debut, duree), min(fin, duree + 1)
            a["debut"], a["fin"] = round(debut, 2), round(max(fin, debut + 0.5), 2)
        propres.append(a)
    if type_contenu == "video":
        propres.sort(key=lambda a: (a["debut"], a["fin"]))
    return propres


def secrets_token() -> str:
    import secrets as _s
    return _s.token_hex(6)
