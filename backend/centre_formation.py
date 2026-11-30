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
    reste = fin - instant
    return {"mode": "limite", "jours": jours, "debut": debut, "fin": fin, "expire": reste <= 0,
            "jours_restants": 0 if reste <= 0 else int((reste + 86399) // 86400)}


def situation_salle(salle: dict, paiements: List[dict]) -> Dict[str, Any]:
    """Situation d'un apprenant devant une salle : gratuite, ou payante avec le coût, le total déjà payé, le reste à payer
    et l'ouverture de l'accès (ouvert quand le coût est entièrement payé)."""
    cout = max(0, int(salle.get("cout") or 0))
    if not salle.get("payant") or cout <= 0:
        return {"payant": False, "cout": 0, "devise": salle.get("devise") or DEVISE_DEFAUT, "paye": 0, "reste": 0, "ouvert": True}
    paye = sum(max(0, int(p.get("montant") or 0)) for p in paiements)
    return {"payant": True, "cout": cout, "devise": salle.get("devise") or DEVISE_DEFAUT, "paye": paye, "reste": max(0, cout - paye), "ouvert": paye >= cout}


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
