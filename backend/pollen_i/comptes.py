"""Compte en ligne de l'apprenant : sauvegarde et synchronisation CHIFFRÉES, et connexion par Google.

Le mot de passe ne quitte jamais le téléphone : l'application en tire une « preuve » (pour se connecter) et une clé
de chiffrement (qui reste sur le téléphone). Le serveur ne garde qu'une empreinte de la preuve et des blocs illisibles.
(Équivalent WinDev : une fiche « Compte » et ses fichiers joints, que seul le propriétaire sait ouvrir.)
"""
import hashlib
import hmac
import os
import re
import secrets
import time
from datetime import datetime, timezone
from html import escape
from typing import List, Optional
from urllib.parse import urlencode

import httpx
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import BaseModel, Field

from . import google_auth

SESSIONS_MAX = 5
PHOTO_STANDARD = 2_800_000         # caractères base64, environ 2 Mo d'image
ESPACE_MAX = 60_000_000             # par compte (données et photos, en caractères base64)
ECHECS_MAX, BLOCAGE_S = 5, 900


class Identifiants(BaseModel):
    identifiant: str = Field(min_length=5, max_length=80)
    preuve: str = Field(pattern=r"^[a-f0-9]{64}$")


class Connexion(Identifiants):
    totp: str = Field("", max_length=20)     # second facteur, si le compte l'a activé


class Creation(Identifiants):
    accord_parent: bool             # déclaré par l'apprenant : non vérifiable


class Preuve(BaseModel):
    preuve: str = Field(pattern=r"^[a-f0-9]{64}$")


class Code(BaseModel):
    code: str = Field(min_length=10, max_length=100)


class Donnees(BaseModel):
    contenu: str = Field(min_length=20, max_length=6_000_000)
    base_version: int = Field(ge=0)          # version connue du téléphone : évite d'écraser le travail d'un autre
    photos: List[str] = Field(max_length=600)


class Photo(BaseModel):
    # Plafond absolu (environ 6 Mo d'image), réservé à PLATINIUM et LIBRE ; les autres formules s'arrêtent à PHOTO_STANDARD (lot 647)
    contenu: str = Field(min_length=20, max_length=8_000_000)


def normaliser(identifiant: str) -> str:
    """E-mail en minuscules, ou numéro de téléphone réduit à ses chiffres (8 chiffres = Burkina)."""
    t = identifiant.strip().lower()
    if re.fullmatch(r"[^@\s]+@[^@\s]+\.[a-z]{2,}", t):
        return t
    n = re.sub(r"[\s.\-()+]", "", t)
    if re.fullmatch(r"\d{8}", n):
        n = "226" + n
    if re.fullmatch(r"\d{10,15}", n):
        return n
    raise HTTPException(422, "Saisissez un e-mail ou un numéro de téléphone.")


def _scrypt(preuve: str, sel: str) -> str:
    return hashlib.scrypt(preuve.encode(), salt=bytes.fromhex(sel), n=2**14, r=8, p=1).hex()


def _empreinte(jeton: str) -> str:
    return hashlib.sha256(jeton.encode()).hexdigest()


def monter_comptes(app: FastAPI, base, transport=None):
    creations, echecs = {}, {}

    async def ouvrir_session(compte):
        jeton = secrets.token_urlsafe(32)
        compte["sessions"] = (compte.get("sessions", []) + [_empreinte(jeton)])[-SESSIONS_MAX:]
        await (await base()).ecrire_compte(compte)
        return {"jeton": f"{compte['_id']}.{jeton}", "identifiant": compte["identifiant"]}

    async def compte_de(x_jeton):
        id_, _, jeton = (x_jeton or "").partition(".")
        compte = await (await base()).lire_compte(id_) if id_ else None
        if not compte or _empreinte(jeton) not in compte.get("sessions", []):
            raise HTTPException(401, "Session expirée : reconnectez-vous.")
        return compte

    def verifier(compte, preuve, cle):
        """Cinq erreurs : quinze minutes d'attente."""
        essais = [t for t in echecs.get(cle, []) if time.time() - t < BLOCAGE_S]
        if len(essais) >= ECHECS_MAX:
            raise HTTPException(429, "Trop d'essais : réessayez dans 15 minutes.")
        if not compte or not hmac.compare_digest(compte["preuve"], _scrypt(preuve, compte["sel"])):
            echecs[cle] = essais + [time.time()]
            raise HTTPException(401, "Identifiant ou mot de passe incorrect.")
        echecs.pop(cle, None)

    app.state.compte_de = compte_de                 # sert aussi aux abonnements (abonnement.py)

    @app.post("/api/comptes", status_code=201)
    async def creer(d: Creation, requete: Request):
        if not d.accord_parent:
            raise HTTPException(422, "L'accord d'un parent ou tuteur est nécessaire.")
        ip = (requete.headers.get("x-forwarded-for") or (requete.client.host if requete.client else "?")).split(",")[-1].strip()
        recentes = [t for t in creations.get(ip, []) if time.time() - t < 3600]
        if len(recentes) >= 10:
            raise HTTPException(429, "Trop de créations de comptes, réessayez plus tard.")
        identifiant = normaliser(d.identifiant)
        if await (await base()).chercher_compte("identifiant", identifiant):
            raise HTTPException(409, "Un compte existe déjà : utilisez « Me Connecter ».")
        creations[ip] = recentes + [time.time()]
        sel = secrets.token_hex(16)
        return await ouvrir_session({"_id": secrets.token_hex(12), "identifiant": identifiant, "sel": sel, "preuve": _scrypt(d.preuve, sel),
                                     "cree_le": datetime.now(timezone.utc).isoformat(), "version": 0, "sessions": []})

    @app.post("/api/comptes/connexion")
    async def connexion(d: Connexion):
        identifiant = normaliser(d.identifiant)
        compte = await (await base()).chercher_compte("identifiant", identifiant)
        cle_secours = identifiant + "|2fa"                           # essais du second facteur comptés à part
        verifier(compte, d.preuve, identifiant)
        if (compte.get("totp") or {}).get("secret"):
            if not d.totp:
                return {"second_facteur": True}
            essais = [t for t in echecs.get(cle_secours, []) if time.time() - t < BLOCAGE_S]
            if len(essais) >= ECHECS_MAX:
                raise HTTPException(429, "Trop d'essais : réessayez dans 15 minutes.")
            if not await app.state.second_facteur_compte(compte, d.totp):
                echecs[cle_secours] = essais + [time.time()]
                raise HTTPException(401, "Code de l'application d'authentification incorrect.")
            echecs.pop(cle_secours, None)
        return await ouvrir_session(compte)

    @app.get("/api/comptes/moi")
    async def moi(x_jeton: Optional[str] = Header(None)):
        c = await compte_de(x_jeton)
        return {"identifiant": c["identifiant"], "version": c.get("version", 0), "maj": c.get("maj", ""),
                "google": (c.get("google") or {}).get("email", ""), "google_disponible": bool(google_config())}

    @app.post("/api/comptes/supprimer")
    async def supprimer(d: Preuve, x_jeton: Optional[str] = Header(None)):
        c = await compte_de(x_jeton)
        verifier(c, d.preuve, c["identifiant"])
        await (await base()).supprimer_compte(c["_id"])
        return {"supprime": True}

    # ----- Données chiffrées -----
    @app.get("/api/comptes/donnees")
    async def lire_donnees(x_jeton: Optional[str] = Header(None)):
        c = await compte_de(x_jeton)
        bloc = await (await base()).lire_bloc(c["_id"], "donnees")
        return {"version": c.get("version", 0), "contenu": (bloc or {}).get("contenu", "")}

    @app.put("/api/comptes/donnees")
    async def ecrire_donnees(d: Donnees, x_jeton: Optional[str] = Header(None)):
        c = await compte_de(x_jeton)
        depot = await base()
        # La version n'avance que si le téléphone connaît la précédente (opération atomique)
        version = await depot.avancer_version(c["_id"], d.base_version, datetime.now(timezone.utc).isoformat())
        if not version:
            raise HTTPException(409, "Un autre téléphone a enregistré une version plus récente.")
        await depot.ecrire_bloc(c["_id"], "donnees", d.contenu)
        await depot.garder_blocs(c["_id"], {"donnees", "identite"} | {f"photo:{n}" for n in d.photos})
        return {"version": version}

    def nom_photo(nom: str) -> str:
        if not re.fullmatch(r"[A-Za-z0-9._-]{1,80}", nom):
            raise HTTPException(422, "Nom de photo invalide.")
        return f"photo:{nom}"

    @app.get("/api/comptes/photos")
    async def liste_photos(x_jeton: Optional[str] = Header(None)):
        c = await compte_de(x_jeton)
        return {"photos": [n[6:] for n in await (await base()).tailles(c["_id"]) if n.startswith("photo:")]}

    @app.put("/api/comptes/photos/{nom}")
    async def ecrire_photo(nom: str, p: Photo, x_jeton: Optional[str] = Header(None)):
        c = await compte_de(x_jeton)
        # Lot 647 : la formule n'est demandée que pour une grande photo (les photos courantes ne coûtent aucun appel)
        if len(p.contenu) > PHOTO_STANDARD and not await app.state.grande_photo(c):
            raise HTTPException(413, "Photo trop lourde pour votre formule : les grandes photos sont réservées à PLATINIUM.")
        cle, depot = nom_photo(nom), await base()
        tailles = await depot.tailles(c["_id"])
        if sum(t for n, t in tailles.items() if n != cle) + len(p.contenu) > ESPACE_MAX:
            raise HTTPException(413, "Espace du compte plein : supprimez des pages anciennes.")
        await depot.ecrire_bloc(c["_id"], cle, p.contenu)
        return {"ok": True}

    @app.get("/api/comptes/photos/{nom}")
    async def lire_photo(nom: str, x_jeton: Optional[str] = Header(None)):
        c = await compte_de(x_jeton)
        bloc = await (await base()).lire_bloc(c["_id"], nom_photo(nom))
        if not bloc:
            raise HTTPException(404, "Photo introuvable")
        return {"contenu": bloc["contenu"]}

    # ----- Connexion par Google (inactive tant que les deux variables ne sont pas saisies dans Render) -----
    def google_config():
        i, s = (os.environ.get("POLLENI_GOOGLE_CLIENT_ID") or os.environ.get("GOOGLE_CLIENT_ID", "")).strip(), (os.environ.get("POLLENI_GOOGLE_CLIENT_SECRET") or os.environ.get("GOOGLE_CLIENT_SECRET", "")).strip()
        return (i, s) if i and s else None

    def redirection():
        return os.environ.get("POLLENI_ADRESSE_PUBLIQUE", "https://api.sawalismartsystems.com/pollen-i").rstrip("/") + "/api/auth/google/retour"

    def exiger_google():
        conf = google_config()
        if not conf:
            raise HTTPException(503, "La connexion par Google n'est pas encore activée.")
        return conf

    def vers_application(**params):
        lien = "polleni://google?" + urlencode({k: v for k, v in params.items() if v})
        return HTMLResponse("<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'><title>Pollen-i</title>"
                            "<body style='font-family:sans-serif;text-align:center;padding:2rem'><p>Retour dans l'application Pollen-i…</p>"
                            f"<p><a href=\"{escape(lien)}\" style='display:inline-block;padding:1rem 2rem;background:#12203f;color:#fff;border-radius:2rem;text-decoration:none'>"
                            f"Retourner dans l'application</a></p><script>location.href={lien!r}</script></body>")

    # L'administration (identite.py) réutilise la même connexion Google, avec la même adresse de retour
    app.state.google_disponible = lambda: bool(google_config())

    def url_admin() -> str:
        i, s = exiger_google()
        return google_auth.url_demarrage(i, redirection(), google_auth.signer_etat("@admin", s))

    app.state.google_url_admin = url_admin

    @app.get("/api/google/config")
    async def config():
        return {"disponible": bool(google_config())}

    @app.get("/api/google/demarrer")
    async def demarrer(indice: str = ""):
        i, s = exiger_google()
        if not re.fullmatch(r"[^@\s]{1,64}@[^@\s]{1,120}", indice):
            indice = ""
        return RedirectResponse(google_auth.url_demarrage(i, redirection(), google_auth.signer_etat(None, s), indice), status_code=302)

    @app.post("/api/google/lier-url")
    async def lier_url(x_jeton: Optional[str] = Header(None)):
        c = await compte_de(x_jeton)
        i, s = exiger_google()
        return {"url": google_auth.url_demarrage(i, redirection(), google_auth.signer_etat(c["_id"], s))}

    @app.get("/api/auth/google/retour")
    async def retour(code: str = "", state: str = "", error: str = ""):
        conf = google_config()
        etat = google_auth.lire_etat(state, conf[1]) if conf else None
        if not etat:
            return vers_application(erreur="etat")
        if error or not code:
            return vers_application(erreur="refuse")
        try:
            async with httpx.AsyncClient(timeout=10, transport=transport) as http:
                r = await http.post(google_auth.URL_JETON, data={"code": code, "client_id": conf[0], "client_secret": conf[1],
                                                                 "redirect_uri": redirection(), "grant_type": "authorization_code"})
            identite = google_auth.identite_depuis_jeton(r.json().get("id_token", ""), conf[0]) if r.status_code == 200 else None
        except (httpx.HTTPError, ValueError):
            identite = None
        if not identite:
            return vers_application(erreur="google")
        if etat.get("l") == "@admin":                           # entrée dans l'administration
            billet = await app.state.admin_google(identite)
            return RedirectResponse("../../../admin#" + ("g=" + billet if billet else "refus=google"), status_code=302)
        depot = await base()
        existant = await depot.chercher_compte("google.sub", identite["sub"])
        if etat.get("l"):                                       # liaison demandée depuis un compte connecté
            if existant and existant["_id"] != etat["l"]:
                return vers_application(erreur="deja_lie")
            compte = await depot.lire_compte(etat["l"])
            if not compte:
                return vers_application(erreur="etat")
            compte["google"] = identite
            await depot.ecrire_compte(compte)
            return vers_application(lie="1")
        if not existant:
            return vers_application(erreur="aucun_compte")
        clair = secrets.token_urlsafe(24)
        await depot.ecrire_code(_empreinte(clair), existant["_id"], time.time() + google_auth.VALIDITE_CODE_S)
        return vers_application(code=clair)

    @app.post("/api/google/echange")
    async def echange(d: Code):
        depot = await base()
        ligne = await depot.prendre_code(_empreinte(d.code))              # lu ET effacé : une seule utilisation
        compte = await depot.lire_compte(ligne["compte"]) if ligne and ligne["expire"] >= time.time() else None
        if not compte:
            raise HTTPException(401, "Connexion Google expirée : recommencez.")
        return await ouvrir_session(compte)

    @app.post("/api/google/delier")
    async def delier(d: Preuve, x_jeton: Optional[str] = Header(None)):
        c = await compte_de(x_jeton)
        verifier(c, d.preuve, c["identifiant"])
        c.pop("google", None)
        await (await base()).ecrire_compte(c)
        return {"ok": True}
