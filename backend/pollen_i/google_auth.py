"""Connexion par compte Google — logique PURE, reprise du module de ShuyahStore (flux OpenID Connect « à code »).

  1. /api/google/demarrer envoie la personne chez Google avec un « état » SIGNÉ (valable 10 minutes) ;
  2. Google rappelle /api/auth/google/retour ; le serveur échange le code (le secret du client reste sur le serveur) ;
  3. le serveur remet à l'application un CODE À USAGE UNIQUE (2 minutes), échangé contre la session.
Aucun compte n'est créé ni rapproché par e-mail : seul un compte DÉJÀ LIÉ peut s'ouvrir par Google.
"""
import base64
import hashlib
import hmac
import json
import secrets
import time
from urllib.parse import urlencode

URL_AUTORISATION = "https://accounts.google.com/o/oauth2/v2/auth"
URL_JETON = "https://oauth2.googleapis.com/token"
EMETTEURS = ("accounts.google.com", "https://accounts.google.com")
VALIDITE_ETAT_S = 600
VALIDITE_CODE_S = 120


def _b64(octets: bytes) -> str:
    return base64.urlsafe_b64encode(octets).decode().rstrip("=")


def _b64_inverse(texte: str) -> bytes:
    return base64.urlsafe_b64decode(texte + "=" * (-len(texte) % 4))


def signer_etat(compte_a_lier, secret: str, maintenant=None) -> str:
    """État signé : compte à lier (ou None pour une connexion), échéance, nonce."""
    corps = {"l": compte_a_lier, "e": int((maintenant or time.time()) + VALIDITE_ETAT_S), "n": secrets.token_hex(8)}
    brut = _b64(json.dumps(corps, separators=(",", ":")).encode())
    return f"{brut}.{_b64(hmac.new(secret.encode(), brut.encode(), hashlib.sha256).digest())}"


def lire_etat(etat: str, secret: str, maintenant=None):
    """None si l'état est faux, modifié ou périmé."""
    try:
        brut, signature = str(etat).split(".", 1)
        if not hmac.compare_digest(signature, _b64(hmac.new(secret.encode(), brut.encode(), hashlib.sha256).digest())):
            return None
        corps = json.loads(_b64_inverse(brut))
        return None if int(corps.get("e", 0)) < (maintenant or time.time()) else corps
    except (ValueError, TypeError):
        return None


def url_demarrage(client_id: str, redirect_uri: str, etat: str, indice: str = "") -> str:
    """« indice » = e-mail déjà lié : Google le reprend sans redemander le choix du compte."""
    parametres = {"client_id": client_id, "redirect_uri": redirect_uri, "response_type": "code",
                  "scope": "openid email profile", "state": etat, "access_type": "online"}
    parametres.update({"login_hint": indice} if indice else {"prompt": "select_account"})
    return f"{URL_AUTORISATION}?" + urlencode(parametres)


def identite_depuis_jeton(id_token: str, client_id: str, maintenant=None):
    """Identité de l'id_token reçu DIRECTEMENT de Google (HTTPS + secret) : émetteur, destinataire, échéance, e-mail vérifié."""
    try:
        corps = json.loads(_b64_inverse(str(id_token).split(".")[1]))
    except (ValueError, IndexError):
        return None
    if corps.get("iss") not in EMETTEURS or corps.get("aud") != client_id or int(corps.get("exp", 0)) < (maintenant or time.time()):
        return None
    sub, email = str(corps.get("sub") or ""), str(corps.get("email") or "").strip().lower()
    if not sub or not email or corps.get("email_verified") not in (True, "true"):
        return None
    return {"sub": sub, "email": email}
