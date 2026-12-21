# shumaint_licences.py — Lot 589 : LICENCES de ShuMaint (logiciel Windows de maintenance des disques) — logique PURE, sans base ni réseau.
#
# Demande du propriétaire (21/12/2026) : « l'application aura des fonctions limitées, débloquées selon un abonnement géré par SAWALI
# (basic, pro, entreprise) » ; « la connexion Internet est nécessaire pour vérifier l'abonnement, permettre une mise à niveau suivant le
# code d'activation reçu par Liluvine ». Décisions du 21/12/2026 : une licence est liée AU POSTE ou À LA CLÉ USB (choisi licence par licence),
# 7 jours de fonctionnement sans joindre SAWALI, clé de signature fabriquée par SAWALI.
#
# En résumé (pour un développeur WinDev) :
#   1. L'administrateur crée une licence (client, formule, mode, nombre de postes, échéance) : SAWALI tire un CODE D'ACTIVATION,
#      montré UNE fois et envoyé au client par WhatsApp (Liluvine). Seule l'EMPREINTE du code est gardée.
#   2. ShuMaint envoie le code + l'empreinte du poste (ou de la clé USB). SAWALI contrôle (licence active, non échue, place libre)
#      et rend une PREUVE : un petit texte « clé=valeur » SIGNÉ (RSA, SHA-256). ShuMaint vérifie la signature avec la clé PUBLIQUE
#      qu'il embarque : une preuve fabriquée ou modifiée à la main est refusée.
#   3. La preuve porte sa date d'émission : au-delà de 7 jours sans la renouveler, ShuMaint revient au socle (règle appliquée par ShuMaint).
#   4. Une licence ne se supprime pas : elle se RÉVOQUE (le renouvellement est alors refusé).
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import re
import secrets
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

FORMULES = ("basic", "pro", "entreprise")
MODES = ("poste", "cle")                       # licence liée au poste, ou à la clé USB
DUREES_JOURS = {"mois": 30, "trimestre": 91, "semestre": 182, "an": 365}
POSTES_MAX = 500                               # plafond de postes d'une même licence
ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"   # sans 0 / O / 1 / I / L : un code dicté ou recopié ne se trompe pas
ESSAIS_MAX, FENETRE_ESSAIS_MIN = 10, 15        # 10 codes faux par adresse IP en 15 minutes → refus (429)


# ------------------------------------------------------------------------------------------------ code d'activation
def generer_code() -> str:
    """Code d'activation « XXXX-XXXX-XXXX » (12 caractères tirés au hasard, ≈ 59 bits)."""
    brut = "".join(secrets.choice(ALPHABET) for _ in range(12))
    return f"{brut[:4]}-{brut[4:8]}-{brut[8:]}"


def normaliser_code(saisie: Any) -> str:
    """Code tel que saisi (minuscules, espaces, tirets oubliés) → forme « XXXX-XXXX-XXXX », ou "" s'il n'en a pas la forme."""
    brut = re.sub(r"[\s\-]", "", str(saisie or "")).upper()
    if len(brut) != 12 or any(c not in ALPHABET for c in brut):
        return ""
    return f"{brut[:4]}-{brut[4:8]}-{brut[8:]}"


def _secret() -> bytes:
    return (os.environ.get("JWT_SECRET") or "fallback-insecure-jwt").encode()


def empreinte_code(code: str) -> str:
    """Empreinte gardée en base à la place du code (HMAC-SHA256 avec un secret du serveur)."""
    return hmac.new(hashlib.sha256(b"sawali-shumaint-code::" + _secret()).digest(), code.encode(), hashlib.sha256).hexdigest()


def code_masque(code: str) -> str:
    """Ce que l'écran peut remontrer plus tard : les 4 premiers caractères seulement."""
    return f"{code[:4]}-••••-••••"


def empreinte_valide(valeur: Any) -> bool:
    """Empreinte d'un poste ou d'une clé USB : 64 caractères hexadécimaux (SHA-256 calculé par ShuMaint)."""
    return isinstance(valeur, str) and re.fullmatch(r"[0-9a-f]{64}", valeur) is not None


# ------------------------------------------------------------------------------------------------ clé de signature (fabriquée par SAWALI)
def _fernet() -> Fernet:
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(b"sawali-shumaint-cle::" + _secret()).digest()))


def generer_cle_chiffree() -> str:
    """Fabrique la clé RSA 2048 de signature et la rend CHIFFRÉE (jamais en clair en base, jamais dans le dépôt)."""
    cle = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = cle.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    return _fernet().encrypt(pem).decode()


def lire_cle(chiffree: Optional[str]):
    """Clé privée relue, ou None si absente / illisible (JWT_SECRET changé)."""
    if not chiffree:
        return None
    try:
        return serialization.load_pem_private_key(_fernet().decrypt(chiffree.encode()), password=None)
    except (InvalidToken, ValueError, TypeError):
        return None


def cle_publique(cle) -> Dict[str, Any]:
    """Partie PUBLIQUE de la clé (module en hexadécimal, exposant) : c'est elle que ShuMaint embarque."""
    nombres = cle.public_key().public_numbers()
    return {"n": format(nombres.n, "x"), "e": nombres.e, "bits": cle.key_size}


# ------------------------------------------------------------------------------------------------ preuve signée
def texte_preuve(*, licence: str, formule: str, mode: str, empreinte: str, echeance: str, emise: datetime) -> str:
    """Texte EXACT qui est signé (lignes « clé=valeur », fins de ligne « \\n ») : ShuMaint le relit tel quel, sans JSON."""
    return "\n".join([
        f"licence={licence}", f"formule={formule}", f"mode={mode}", f"empreinte={empreinte}",
        f"echeance={echeance}", f"emise={emise.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}",
    ]) + "\n"


def signer(texte: str, cle) -> str:
    """Signature RSA (PKCS#1 v1.5, SHA-256) du texte, en base64."""
    return base64.b64encode(cle.sign(texte.encode("utf-8"), padding.PKCS1v15(), hashes.SHA256())).decode()


def signature_valide(texte: str, signature: str, cle) -> bool:
    """Vrai si la signature est bien la nôtre (sert au renouvellement : ShuMaint présente sa preuve précédente)."""
    try:
        cle.public_key().verify(base64.b64decode(signature, validate=True), texte.encode("utf-8"), padding.PKCS1v15(), hashes.SHA256())
        return True
    except Exception:  # noqa: BLE001 — signature fausse, base64 abîmé…
        return False


def lire_preuve(texte: Any) -> Optional[Dict[str, str]]:
    """Champs d'une preuve, ou None si elle n'a pas la forme attendue."""
    if not isinstance(texte, str) or len(texte) > 2000:
        return None
    champs: Dict[str, str] = {}
    for ligne in texte.split("\n"):
        if not ligne:
            continue
        if "=" not in ligne:
            return None
        cle, valeur = ligne.split("=", 1)
        champs[cle] = valeur
    return champs if {"licence", "formule", "mode", "empreinte", "echeance", "emise"} <= set(champs) else None


# ------------------------------------------------------------------------------------------------ règles d'une licence
def echeance_depuis(duree: str, aujourdhui: date) -> str:
    """Date d'échéance (AAAA-MM-JJ) pour une durée de la liste, comptée depuis aujourd'hui."""
    return (aujourdhui + timedelta(days=DUREES_JOURS[duree])).isoformat()


def date_valide(texte: Any) -> bool:
    try:
        return isinstance(texte, str) and date.fromisoformat(texte).isoformat() == texte
    except ValueError:
        return False


def etat_licence(licence: Dict[str, Any], aujourdhui: date) -> str:
    """« revoquee », « echue » ou « active » (une licence valable le jour de son échéance, plus le lendemain)."""
    if licence.get("statut") != "active":
        return "revoquee"
    return "echue" if str(licence.get("echeance") or "") < aujourdhui.isoformat() else "active"


def decider_activation(licence: Dict[str, Any], *, empreinte_poste: Any, empreinte_cle: Any,
                       aujourdhui: date) -> Tuple[Optional[str], str, str]:
    """Décide une activation. Rend (empreinte retenue, code d'erreur, message). Empreinte None = refus.
       - licence « poste » : c'est l'empreinte du POSTE qui est retenue ;
       - licence « clé USB » : celle de la CLÉ ; si ShuMaint n'est pas lancé depuis une clé USB, refus expliqué ;
       - une empreinte déjà activée est toujours acceptée de nouveau (réinstallation, nouveau code de preuve) ;
       - sinon il faut une place libre (postes_max)."""
    etat = etat_licence(licence, aujourdhui)
    if etat == "revoquee":
        return None, "revoquee", "Cette licence a été désactivée. Contactez votre fournisseur."
    if etat == "echue":
        return None, "echue", f"Cette licence est arrivée à échéance le {licence.get('echeance')}. Renouvelez l'abonnement."
    if licence.get("mode") == "cle":
        if not empreinte_valide(empreinte_cle):
            return None, "cle_requise", "Cette licence est liée à une clé USB : lancez ShuMaint depuis la clé USB à activer, puis saisissez le code."
        empreinte = empreinte_cle
    else:
        if not empreinte_valide(empreinte_poste):
            return None, "poste_illisible", "ShuMaint n'a pas pu identifier ce poste."
        empreinte = empreinte_poste
    deja = [a for a in (licence.get("activations") or []) if a.get("empreinte") == empreinte]
    if not deja and len(licence.get("activations") or []) >= int(licence.get("postes_max") or 1):
        quoi = "clés USB" if licence.get("mode") == "cle" else "postes"
        return None, "plus_de_place", f"Cette licence est déjà utilisée sur le nombre de {quoi} prévu ({licence.get('postes_max')}). Demandez à votre fournisseur d'en libérer."
    return empreinte, "", ""


def activation_maj(activations: List[Dict[str, Any]], *, empreinte: str, machine: str, version: str, ip: str,
                   maintenant: datetime) -> List[Dict[str, Any]]:
    """Liste des activations après celle-ci : la fiche du poste est créée, ou sa date de dernier contact mise à jour."""
    instant = maintenant.astimezone(timezone.utc).isoformat()
    sortie, trouve = [], False
    for a in activations or []:
        if a.get("empreinte") == empreinte:
            a = {**a, "derniere": instant, "machine": machine or a.get("machine", ""), "version": version or a.get("version", ""), "ip": ip}
            trouve = True
        sortie.append(a)
    if not trouve:
        sortie.append({"empreinte": empreinte, "machine": machine, "version": version, "ip": ip, "premiere": instant, "derniere": instant})
    return sortie


def fiche_publique(licence: Dict[str, Any], aujourdhui: date) -> Dict[str, Any]:
    """Ce que l'écran d'administration reçoit : jamais l'empreinte du code ; empreintes des postes raccourcies."""
    return {
        "id": licence.get("id"), "client": licence.get("client", ""), "telephone": licence.get("telephone", ""),
        "formule": licence.get("formule"), "mode": licence.get("mode"), "postes_max": licence.get("postes_max", 1),
        "echeance": licence.get("echeance"), "statut": licence.get("statut"), "etat": etat_licence(licence, aujourdhui),
        "code_masque": licence.get("code_masque", ""), "envoi": licence.get("envoi", ""), "note": licence.get("note", ""),
        "cree_le": licence.get("cree_le"), "cree_par": licence.get("cree_par"),
        "activations": [{"empreinte": a.get("empreinte"), "repere": str(a.get("empreinte") or "")[:8], "machine": a.get("machine", ""),
                         "version": a.get("version", ""), "ip": a.get("ip", ""), "premiere": a.get("premiere"), "derniere": a.get("derniere")}
                        for a in (licence.get("activations") or [])],
    }


def nettoyer_texte(valeur: Any, longueur: int) -> str:
    """Texte libre ramené à une ligne courte, sans caractère de contrôle."""
    return re.sub(r"[\x00-\x1f\x7f]", " ", str(valeur or "")).strip()[:longueur]
