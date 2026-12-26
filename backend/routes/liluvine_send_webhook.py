"""« Transmission WA Universelle Liluvine » — webhook entrant HMAC-signé qui
permet aux autres plateformes (Ster, adLyn, ALBARKA, beAuthentik…) d'envoyer un
message WhatsApp par la ligne de SAWALI / Liluvine, sans compte utilisateur.

Lot 57.3 : destinataire « to » dans le corps signé, journal des envois.
Lot 57.4 (protocole v2) :
  - une CLÉ PROPRE À CHAQUE PLATEFORME (« émetteur ») : en-tête X-Emetteur ;
    une clé volée ne compromet qu'une plateforme, qu'on peut désactiver ou
    dont on régénère la clé sans toucher aux autres ; le nom affiché au
    destinataire vient de la fiche émetteur (pas falsifiable) ;
  - IDEMPOTENCE : champ « id » du corps ; le même id renvoyé (nouvel essai
    réseau) ne repart pas une deuxième fois ;
  - QUOTAS : par émetteur et par jour, et par destinataire et par heure ;
  - MODÈLE WhatsApp à 3 variables (Date/Heure, Émetteur, Message) s'il est
    paramétré : le message arrive même hors de la fenêtre de 24 h ; sinon
    message texte libre.

Requête :
    POST /api/webhook/liluvine-send
    X-Emetteur:  code de la plateforme (ster, adlyn, albarka, beauthentik…)
                 — absent : ancien mode, clé unique des Paramètres
    X-Timestamp: secondes epoch (±5 min)
    X-Signature: hex HMAC-SHA256(clé, f"{timestamp}.{corps brut}")
    {"id": "uuid", "to": "+22670000000", "message": "texte", "source": "Ster — Cabinet X"}

Lot 57.5 (protocole v3, voir routes/liluvine_relais.py) :
  - MÉDIAS et DOCUMENTS : champ « media » {type, url | contenu_base64, nom_fichier,
    mime, legende} ; envoi direct, sinon par le modèle média, sinon lien de
    téléchargement temporaire (7 jours) dans le message ;
  - DÉSINSCRIPTION : un numéro qui a répondu STOP n'est plus joignable par cette
    plateforme (409) ;
  - INCIDENTS (signature refusée, envoi en échec) notés -> alerte e-mail.

Le texte des messages n'est jamais conservé : le journal
`liluvine_transmissions` ne garde que date, émetteur, destinataire, mode,
résultat et longueur.
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import re
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import Body, Header, HTTPException, Request
from pydantic import BaseModel

from routes.liluvine_relais import (est_desinscrit, lien_fichier, noter_incident, recuperer_media,
                                    stocker_fichier)

logger = logging.getLogger("sawali.liluvine_send_webhook")

QUOTA_JOUR_DEFAUT = 500          # envois par jour et par émetteur (modifiable par émetteur)
QUOTA_HEURE_DESTINATAIRE = 20    # envois par heure vers un même numéro (anti-boucle / anti-spam)
LONGUEUR_MAX_TEXTE = 4096        # message texte libre
LONGUEUR_MAX_MODELE = 900        # message passé en variable du modèle (limite Meta ~1 024 avec le gabarit)



def _aide_reponse(source: str, transmises: bool = True, ligne_dediee: bool = False) -> str:
    """Lot 83 : rappel ajouté sous les messages des plateformes — seule une réponse faite avec
    « Répondre » sur CE message est transmise à la plateforme (les autres messages restent à SAWALI).
    Lot 84 : plateforme réglée sur « réponses non transmises » → message automatique, ne pas répondre."""
    if not transmises:
        return f"\n\nℹ️ Message automatique de {source} : merci de ne pas y répondre."
    if ligne_dediee:
        return ""        # lot 248 : sur la ligne propre à la plateforme, une simple réponse suffit (rien à expliquer)
    return f"\n\n↩️ Pour répondre à {source}, faites « Répondre » sur ce message."

class LiluvineSendPayload(BaseModel):
    message: str
    to: Optional[str] = None       # numéro WhatsApp du destinataire (facultatif en ancien mode)
    source: Optional[str] = None   # libellé lisible de l'émetteur (facultatif)
    id: Optional[str] = None       # identifiant unique du message (idempotence)
    media: Optional[dict] = None   # média / document joint (protocole v3)
    # Lot 104 : CODE DE CONNEXION (4 à 8 chiffres). S'il est fourni et qu'un modèle WhatsApp
    # d'AUTHENTIFICATION est paramétré, le code part par ce modèle (bouton « Copier le code ») :
    # il arrive même si la personne n'a jamais écrit (hors fenêtre de 24 h).
    code_otp: Optional[str] = None
    # Lot 250 : identifiant WhatsApp (wamid) du message auquel on RÉPOND (citation « Répondre »). Pris en compte seulement
    # pour un texte libre (fenêtre de 24 h ouverte) ; ignoré pour un modèle, un média ou un code de connexion.
    reply_to: Optional[str] = None
    # Lot 627 : invitation à un suivi {nom, lien} : modèle à 2 boutons « Accepter » / « Plus tard »
    invitation: Optional[dict] = None


def texte_variable(texte: str) -> str:
    """Lot 104.2 — texte placé dans une VARIABLE de modèle WhatsApp : Meta refuse les retours à la ligne,
    les tabulations et plus de 4 espaces consécutifs (erreur 132018). Les sauts de ligne deviennent « · »."""
    texte = re.sub(r"\s*[\r\n]+\s*", " · ", str(texte or "").strip())
    return re.sub(r" {2,}", " ", texte.replace("\t", " "))      # tabulations interdites, espaces multiples réduits


def decouper_message(texte: str, limite: int) -> list:
    """Lot 520 — découpe un message trop long pour UNE variable de modèle WhatsApp (900 caractères) en morceaux de
    `limite` caractères au plus, en coupant de préférence entre deux paragraphes (ligne vide), sinon à une fin de ligne,
    sinon à un espace ; un morceau n'est jamais vide. Les morceaux portent « (k/n) » quand il y en a plusieurs."""
    texte = str(texte or "").strip()
    if len(texte) <= limite:
        return [texte]
    place = limite - 8                                   # réserve pour « (k/n) » ajouté ensuite
    morceaux, reste = [], texte
    while len(reste) > place:
        coupe = -1
        for sep in ("\n\n", "\n", " "):
            coupe = reste.rfind(sep, 0, place)
            if coupe > place // 3:                       # pas de morceau ridiculement court
                break
            coupe = -1
        if coupe <= 0:
            coupe = place                                # aucun séparateur : coupe nette
        morceaux.append(reste[:coupe].strip())
        reste = reste[coupe:].strip()
    if reste:
        morceaux.append(reste)
    n = len(morceaux)
    return [f"({k}/{n}) {m}" for k, m in enumerate(morceaux, 1)]


def composants_otp(code: str) -> list:
    """Lot 104 — paramètres d'un modèle WhatsApp d'AUTHENTIFICATION : le code dans le corps
    et dans le bouton « Copier le code » (index 0), comme l'exige Meta."""
    return [{"type": "body", "parameters": [{"type": "text", "text": code}]},
            {"type": "button", "sub_type": "url", "index": "0", "parameters": [{"type": "text", "text": code}]}]


def normaliser_numero(brut: str) -> Optional[str]:
    """« +226 70 00 00 00 » -> « +22670000000 » ; None si ce n'est pas un numéro
    international plausible (8 à 15 chiffres, préfixe + ou 00 accepté)."""
    chiffres = re.sub(r"[\s.\-()]", "", brut or "")
    if chiffres.startswith("00"):
        chiffres = "+" + chiffres[2:]
    if not re.fullmatch(r"\+?\d{8,15}", chiffres):
        return None
    return chiffres if chiffres.startswith("+") else "+" + chiffres


def date_heure_affichee(maintenant: datetime) -> str:
    """Date/heure lisible pour le destinataire, heure de Ouagadougou (UTC) : « 04/10/2026 21:10 »."""
    return maintenant.astimezone(timezone.utc).strftime("%d/%m/%Y %H:%M")


async def fenetre_ouverte(db, destinataire: str, maintenant: datetime, numero_id: Optional[str] = None) -> bool:
    """Lot 112.1 — le destinataire a-t-il écrit à SAWALI (WhatsApp) depuis moins de 24 h ?
    Comparaison sur les 8 derniers chiffres du numéro (comme le reste de SAWALI). Jamais d'exception.
    Lot 223 : la fenêtre de 24 h de Meta est propre à CHAQUE numéro ; `numero_id` (Phone Number ID de la ligne utilisée)
    ne retient que les messages reçus sur ce numéro."""
    try:
        chiffres = re.sub(r"\D", "", destinataire or "")
        if len(chiffres) < 8:
            return False
        depuis = (maintenant - timedelta(hours=24)).isoformat()
        filtre = {"direction": "inbound", "created_at": {"$gte": depuis},
                  "phone_digits": {"$regex": re.escape(chiffres[-8:]) + "$"}}
        if numero_id:
            filtre["wa_numero_id"] = numero_id
        return bool(await db.whatsapp_messages.find_one(filtre, {"_id": 1}))
    except Exception:  # noqa: BLE001 — en cas de doute : modèle (comportement d'avant)
        return False


# Lot 519 (propriétaire, 09/12/2026) — un partage auRor envoyé VERS le numéro WhatsApp de Liluvine lui-même : Meta refuse
# (« (#100) Invalid parameter ») car un numéro WhatsApp Business ne peut pas s'écrire à lui-même. On le dit clairement, en français.
MESSAGE_PROPRE_NUMERO = ("Impossible d'envoyer au numéro WhatsApp de Liluvine lui-même ({ligne}) : "
                         "un numéro WhatsApp ne peut pas s'écrire à lui-même. Choisis un autre destinataire.")
# Modèles média dont l'en-tête ne correspond pas au type envoyé (ex. modèle à en-tête DOCUMENT et image PNG) : appris au premier
# refus de Meta (erreur 132012) et gardés en mémoire jusqu'au prochain redémarrage, pour ne plus essayer inutilement.
_MODELES_MEDIA_INCOMPATIBLES: set = set()


def ligne_de_la_plateforme(destinataire: str, reglages: dict) -> Optional[str]:
    """Lot 519 — si le destinataire est l'un des numéros WhatsApp de la plateforme (ligne principale ou ligne ajoutée),
    rend le libellé de cette ligne ; sinon None. Comparaison sur les 8 derniers chiffres, comme le reste de SAWALI.
    Une ligne dont le numéro affiché n'est pas renseigné dans les Paramètres ne peut pas être reconnue."""
    from routes.numeros_wa import lignes_configurees
    chiffres = re.sub(r"\D", "", destinataire or "")
    if len(chiffres) < 8:
        return None
    for ligne in lignes_configurees(reglages or {}):
        tel = re.sub(r"\D", "", ligne.get("telephone") or "")
        if len(tel) >= 8 and tel[-8:] == chiffres[-8:]:
            return f"{ligne.get('libelle') or 'ligne WhatsApp'} · +{tel}"
    return None


def erreur_en_francais(result: dict, destinataire: str) -> str:
    """Lot 519 — motif d'échec lisible pour la plateforme qui a demandé l'envoi (il remonte dans son historique)."""
    brut = str((result or {}).get("error") or "inconnu")
    if (result or {}).get("error_code") == 100 or brut.startswith("(#100)"):
        return (f"WhatsApp refuse le destinataire {destinataire} : vérifie qu'il a bien WhatsApp et que ce n'est pas "
                f"le numéro d'envoi de Liluvine lui-même. (Meta : {brut[:120]})")
    return brut


def modele_media_compatible(modele: str, type_media: str) -> bool:
    """Lot 519 — faux si Meta a déjà refusé ce modèle pour ce type de média (en-tête différent)."""
    return (modele, type_media) not in _MODELES_MEDIA_INCOMPATIBLES


def noter_modele_incompatible(modele: str, type_media: str, result: dict) -> None:
    """Lot 519 — erreur Meta 132012 « Format mismatch » sur l'en-tête : ce modèle n'accepte pas ce type de média."""
    detail = str((result or {}).get("error_details") or (result or {}).get("error") or "")
    if (result or {}).get("error_code") == 132012 or "Format mismatch" in detail:
        _MODELES_MEDIA_INCOMPATIBLES.add((modele, type_media))
        logger.info("[liluvine_send_webhook] modèle média %s écarté pour le type %s (en-tête différent)", modele, type_media)


def attach_liluvine_send_webhook_routes(*, api, db, wa_send_text, wa_send_template=None, wa_send_media=None,
                                        wa_send_interactive_button=None):

    @api.post("/webhook/liluvine-send", tags=["Liluvine — Webhook"])
    async def liluvine_send(
        request: Request,
        payload: LiluvineSendPayload = Body(...),
        x_signature: str = Header(..., alias="X-Signature"),
        x_timestamp: str = Header(..., alias="X-Timestamp"),
        x_emetteur: Optional[str] = Header(None, alias="X-Emetteur"),
    ):
        reglages = await db.settings.find_one(
            {"_id": "global"},
            {"_id": 0, "liluvine_send_webhook_hmac_secret": 1, "liluvine_send_webhook_target_number": 1,
             "liluvine_transmission_modele": 1, "liluvine_transmission_langue": 1,
             "liluvine_transmission_modele_media": 1,
             "liluvine_transmission_modele_ligne": 1, "liluvine_transmission_modele_ligne_langue": 1,
             "liluvine_modele_otp": 1, "liluvine_modele_otp_langue": 1,
             "liluvine_modele_invitation": 1, "liluvine_modele_invitation_langue": 1},
        ) or {}

        # 1) Qui envoie ? Émetteur déclaré (clé propre) ou ancien mode (clé unique des Paramètres)
        code = (x_emetteur or "").strip().lower()
        emetteur = None
        if code:
            emetteur = await db.liluvine_emetteurs.find_one({"code": code}, {"_id": 0})
            if not emetteur or not emetteur.get("secret"):
                raise HTTPException(status_code=401, detail="Émetteur inconnu")
            if not emetteur.get("actif", True):
                raise HTTPException(status_code=401, detail="Émetteur désactivé")
            secret = emetteur["secret"].encode()
        else:
            secret = (reglages.get("liluvine_send_webhook_hmac_secret") or "").encode()
            if not secret:
                raise HTTPException(status_code=503, detail="Webhook Liluvine désactivé (secret HMAC non configuré).")

        # 2) Fenêtre anti-rejeu (±300 s) puis signature sur le corps brut
        try:
            ts = int(x_timestamp)
        except ValueError:
            raise HTTPException(status_code=400, detail="X-Timestamp invalide")
        maintenant = datetime.now(timezone.utc)
        if abs(int(maintenant.timestamp()) - ts) > 300:
            raise HTTPException(status_code=401, detail="Timestamp expiré (±5 min)")
        raw_body = await request.body()
        msg = f"{ts}.{raw_body.decode('utf-8', errors='replace')}".encode()
        expected = hmac.new(secret, msg, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, x_signature or ""):
            if code:
                await noter_incident(db, code, "signature_refusee")
            raise HTTPException(status_code=401, detail="Signature HMAC invalide")

        nom_emetteur = (emetteur or {}).get("nom") or code or "liluvine"
        source = (payload.source or "").strip()[:60] or nom_emetteur
        transmises = (emetteur or {}).get("reponses_transmises") is not False   # lot 84 : ligne d'aide adaptée
        id_externe = (payload.id or "").strip()[:80] or None

        # 3) Idempotence : même émetteur + même id déjà envoyé avec succès -> pas de nouvel envoi
        if id_externe:
            deja = await db.liluvine_transmissions.find_one(
                {"emetteur": code or "liluvine", "id_externe": id_externe, "ok": True}, {"_id": 0})
            if deja:
                return {"ok": True, "id": id_externe, "to": deja.get("to"), "mode": deja.get("mode"),
                        "message_id": deja.get("message_id"), "doublon": True}

        # 4) Destinataire : « to » du corps signé, sinon (ancien mode) le numéro par défaut
        if payload.to:
            destinataire = normaliser_numero(payload.to)
            if not destinataire:
                raise HTTPException(status_code=422, detail="Numéro « to » invalide (format international attendu, ex. +22670000000)")
        elif not code:
            destinataire = normaliser_numero(reglages.get("liluvine_send_webhook_target_number") or "")
            if not destinataire:
                raise HTTPException(status_code=422, detail="Aucun destinataire : champ « to » absent et pas de numéro par défaut configuré.")
        else:
            raise HTTPException(status_code=422, detail="Champ « to » obligatoire")

        # 4 bis) Lot 519 : le destinataire est un numéro de la plateforme elle-même → refus immédiat et clair (Meta refuserait)
        reglages_complets = await db.settings.find_one({"_id": "global"}) or {}
        ligne_meme = ligne_de_la_plateforme(destinataire, reglages_complets)
        if ligne_meme:
            raise HTTPException(status_code=422, detail=MESSAGE_PROPRE_NUMERO.format(ligne=ligne_meme))

        # 5) Message et mode d'envoi (modèle à 3 variables s'il est paramétré, sinon texte libre)
        message = (payload.message or "").strip()
        if not message:
            raise HTTPException(status_code=422, detail="Message vide")
        modele = (reglages.get("liluvine_transmission_modele") or "").strip()
        langue = (reglages.get("liluvine_transmission_langue") or "fr").strip() or "fr"
        mode = "modele" if (modele and wa_send_template) else "texte"
        # Lot 112.1 — fenêtre de 24 h OUVERTE (le destinataire a écrit à SAWALI il y a moins de 24 h) : texte libre
        # plutôt que le modèle. Constat du 12/10/2026 : un modèle classé « Marketing » par Meta peut être bloqué
        # pour un numéro (limite de messages marketing, promotions refusées…) alors qu'un texte libre passe toujours
        # dans la fenêtre ; il est aussi gratuit.
        # Lot 223 : plateforme à ligne dédiée → fenêtre de 24 h de CE numéro (et non d'un autre numéro de SAWALI)
        numero_ligne = None
        ligne_dediee = str((emetteur or {}).get("ligne") or "").strip()
        if ligne_dediee:
            from routes.numeros_wa import ligne_par_cle
            reglages_lignes = reglages_complets              # lot 519 : déjà lus plus haut
            numero_ligne = ((ligne_par_cle(reglages_lignes, ligne_dediee) or {}).get("phone_number_id") or None)
        # Lot 251 : MODÈLE DES LIGNES DÉDIÉES (ex. ALBARKA) à UNE seule variable (le message) : sans en-tête ni date, il remplace
        # le modèle à 3 variables pour cette ligne quand la fenêtre de 24 h est fermée.
        modele_une_variable = False
        modele_ligne = (reglages.get("liluvine_transmission_modele_ligne") or "").strip()
        if ligne_dediee and modele_ligne and wa_send_template:
            modele = modele_ligne
            langue = (reglages.get("liluvine_transmission_modele_ligne_langue") or "fr").strip() or "fr"
            mode, modele_une_variable = "modele", True
        if mode == "modele" and await fenetre_ouverte(db, destinataire, maintenant, numero_ligne):
            mode = "texte"
        # Lot 104 : code de connexion + modèle d'authentification paramétré → mode « otp » (prioritaire)
        code_otp = re.sub(r"\D", "", payload.code_otp or "")
        if payload.code_otp is not None and not 4 <= len(code_otp) <= 8:
            raise HTTPException(status_code=422, detail="code_otp : 4 à 8 chiffres attendus")
        modele_otp = (reglages.get("liluvine_modele_otp") or "").strip()
        if code_otp and modele_otp and wa_send_template and not payload.media:
            mode = "otp"
        # Lot 627 : invitation à 2 boutons (prioritaire) : toujours par son modèle, seul capable de porter les boutons
        invitation = None
        if payload.invitation is not None:
            from routes.invitation_suivi import lire_invitation
            if not code or not id_externe:
                raise HTTPException(status_code=422, detail="Invitation : émetteur et champ « id » obligatoires")
            try:
                invitation = lire_invitation(payload.invitation)
            except ValueError as exc:
                raise HTTPException(status_code=422, detail=str(exc))
            if not (reglages.get("liluvine_modele_invitation") or "").strip() or not wa_send_template:
                raise HTTPException(status_code=503, detail="Modèle d'invitation non configuré dans SAWALI")
            mode = "invitation"
        # Lot 520 : en mode modèle, un message long n'est plus refusé : il part en plusieurs modèles de 900 caractères au plus
        limite = LONGUEUR_MAX_TEXTE
        if len(message) > limite:
            raise HTTPException(status_code=422, detail=f"Message trop long ({limite} caractères au plus)")

        # 6) Quotas : par émetteur et par jour, par destinataire et par heure
        debut_jour = maintenant.replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
        quota_jour = int((emetteur or {}).get("quota_jour") or QUOTA_JOUR_DEFAUT)
        if await db.liluvine_transmissions.count_documents(
                {"emetteur": code or "liluvine", "ok": True, "date": {"$gte": debut_jour}}) >= quota_jour:
            raise HTTPException(status_code=429, detail=f"Quota du jour atteint ({quota_jour} envois)")
        il_y_a_une_heure = (maintenant - timedelta(hours=1)).isoformat()
        if await db.liluvine_transmissions.count_documents(
                {"to": destinataire, "ok": True, "date": {"$gte": il_y_a_une_heure}}) >= QUOTA_HEURE_DESTINATAIRE:
            raise HTTPException(status_code=429, detail="Trop d'envois vers ce numéro dans l'heure")

        # 6 bis) Désinscription : le destinataire a répondu STOP à cette plateforme
        if code and await est_desinscrit(db, code, destinataire):
            raise HTTPException(status_code=409, detail="Destinataire désinscrit")

        # 7) Envoi WhatsApp (avec média éventuel)
        # Lot 223 — ligne WhatsApp dédiée à cette plateforme (ex. ALBARKA) : tous les envois de la requête partent de ce numéro.
        # Ligne vide ou inconnue : règles habituelles de choix du numéro (numero_envoi).
        ligne_emetteur = str((emetteur or {}).get("ligne") or "").strip()
        jeton_ligne = None
        if ligne_emetteur:
            from routes.numeros_wa import definir_ligne_forcee
            jeton_ligne = definir_ligne_forcee(ligne_emetteur)
        try:
            quand = date_heure_affichee(maintenant)
            media_mode = None
            result = None
            if payload.media and not invitation:
                octets, mime, nom_fichier = await recuperer_media(payload.media)
                lien = await lien_fichier(db, await stocker_fichier(db, octets, mime, nom_fichier, code or "liluvine"))
                if not lien.startswith("https://"):
                    raise HTTPException(status_code=503, detail="Adresse publique de SAWALI non configurée (public_base_url)")
                type_media = payload.media.get("type")
                legende = (payload.media.get("legende") or message)[:1024]
                # a) média direct, SEULEMENT si la fenêtre de 24 h est ouverte. Lot 246.1 (constat du 18/10/2026) : hors fenêtre,
                #    Meta accepte la requête (réponse « ok » avec un identifiant) puis refuse la livraison plus tard : l'envoi
                #    paraissait réussi alors que la carte n'arrivait jamais. Fenêtre fermée → modèle média, sinon lien.
                if wa_send_media and await fenetre_ouverte(db, destinataire, maintenant, numero_ligne):
                    result = await wa_send_media(destinataire, type_media, public_url=lien,
                                                 caption=(f"📨 {source} — {quand}\n{legende}{_aide_reponse(source, transmises, bool(ligne_emetteur))}"
                                          if code and not ligne_emetteur else legende),   # lot 248 : ligne dédiée = légende seule
                                                 filename=nom_fichier if type_media == "document" else None)
                    if result.get("ok"):
                        media_mode = "direct"
                # b) modèle média (en-tête document/image/vidéo + 3 variables), valable hors fenêtre
                modele_media = (reglages.get("liluvine_transmission_modele_media") or "").strip()
                if (media_mode is None and modele_media and wa_send_template and type_media in ("document", "image", "video")
                        and modele_media_compatible(modele_media, type_media)):        # lot 519 : en-tête déjà refusé → sauté
                    objet = {"link": lien, **({"filename": nom_fichier} if type_media == "document" else {})}
                    composants = [
                        {"type": "header", "parameters": [{"type": type_media, type_media: objet}]},
                        {"type": "body", "parameters": [{"type": "text", "text": quand}, {"type": "text", "text": texte_variable(source)},
                                                        {"type": "text", "text": texte_variable(message)[:LONGUEUR_MAX_MODELE]}]},
                    ]
                    result = await wa_send_template(destinataire, modele_media, langue, composants)
                    if result.get("ok"):
                        media_mode = "modele"
                    else:
                        noter_modele_incompatible(modele_media, type_media, result)      # lot 519 : retenu pour les envois suivants
                # c) sinon : message avec lien de téléchargement temporaire (7 jours)
                if media_mode is None:
                    media_mode = "lien"
                    suffixe = f"\n📎 {nom_fichier} : {lien}"
                    place = (LONGUEUR_MAX_MODELE if mode == "modele" else LONGUEUR_MAX_TEXTE) - len(suffixe)
                    # Le texte est raccourci si besoin pour que le lien tienne toujours en entier
                    message = (message if len(message) <= place else message[:max(0, place - 1)] + "…") + suffixe
                    result = None
            if result is not None and media_mode in ("direct", "modele"):
                pass  # déjà envoyé avec le média
            elif mode == "invitation":
                from routes.invitation_suivi import composants_invitation, message_libre_invitation
                # Lot 628 : fenêtre de 24 h ouverte → message libre à 2 boutons (Meta ne le limite pas comme un « Marketing »).
                # Sinon, ou si ce message libre échoue, le modèle approuvé est utilisé comme avant.
                result = None
                if wa_send_interactive_button and await fenetre_ouverte(db, destinataire, maintenant, numero_ligne):
                    texte, boutons = message_libre_invitation(*invitation, code, id_externe)
                    result = await wa_send_interactive_button(destinataire, texte, boutons[0][0], boutons[0][1],
                                                              extra_buttons=boutons[1:])
                    if result.get("ok"):
                        media_mode = "direct"
                if not (result or {}).get("ok"):
                    result = await wa_send_template(
                        destinataire, reglages["liluvine_modele_invitation"].strip(),
                        (reglages.get("liluvine_modele_invitation_langue") or "fr").strip() or "fr",
                        composants_invitation(*invitation, code, id_externe))
            elif mode == "otp":
                # Modèle d'authentification Meta : {{1}} = code dans le corps, même code pour le bouton « Copier le code »
                langue_otp = (reglages.get("liluvine_modele_otp_langue") or "fr").strip() or "fr"
                result = await wa_send_template(destinataire, modele_otp, langue_otp, composants_otp(code_otp))
            elif mode == "modele":
                # Lot 520 : message plus long que la variable du modèle → plusieurs envois « (1/3) », « (2/3) »… dans l'ordre.
                # Le premier identifiant WhatsApp est gardé (suivi de réception) ; un échec arrête la suite.
                premier_id = None
                for morceau in decouper_message(message, LONGUEUR_MAX_MODELE):
                    composants = [{"type": "body", "parameters": (
                        [{"type": "text", "text": texte_variable(morceau)}] if modele_une_variable else [   # lot 251 : ligne dédiée
                            {"type": "text", "text": quand},
                            {"type": "text", "text": texte_variable(source)},          # lot 104.2 : sans retour à la ligne
                            {"type": "text", "text": texte_variable(morceau)},
                        ])}]
                    result = await wa_send_template(destinataire, modele, langue, composants)
                    if not result.get("ok"):
                        break
                    premier_id = premier_id or result.get("message_id")
                if result.get("ok") and premier_id:
                    result = {**result, "message_id": premier_id}
            else:
                # Lot 248 : sur la ligne dédiée d'une plateforme, le message part tel quel (le fil de discussion suffit, pas d'en-tête)
                texte_a_envoyer = (f"📨 {source} — {quand}\n\n{message}{_aide_reponse(source, transmises, bool(ligne_emetteur))}"
                                   if code and not ligne_emetteur else message)
                if (payload.reply_to or "").strip():          # lot 250 : réponse citée (« Répondre » sur un message du destinataire)
                    result = await wa_send_text(destinataire, texte_a_envoyer, reply_to_message_id=payload.reply_to.strip()[:200])
                else:
                    result = await wa_send_text(destinataire, texte_a_envoyer)
        finally:
            if jeton_ligne is not None:
                from routes.numeros_wa import retablir_ligne_forcee
                retablir_ligne_forcee(jeton_ligne)

        # 8) Journal (sans le texte du message)
        try:
            await db.liluvine_transmissions.insert_one({
                "date": maintenant.isoformat(), "emetteur": code or "liluvine", "source": source,
                "id_externe": id_externe, "to": destinataire, "mode": mode,
                "ok": bool(result.get("ok")), "message_id": result.get("message_id"),
                "erreur": None if result.get("ok") else str(result.get("error") or "inconnu")[:300],
                "longueur": len(message), "media_mode": media_mode,
                "ligne": ligne_emetteur or None,        # lot 223
            })
            if code:
                await db.liluvine_emetteurs.update_one({"code": code}, {"$set": {"dernier_envoi": maintenant.isoformat()}})
                if not result.get("ok"):
                    await noter_incident(db, code, "envoi_echoue")
        except Exception:  # noqa: BLE001 — le journal ne bloque jamais l'envoi
            logger.exception("[liluvine_send_webhook] journal indisponible")
        if not result.get("ok"):
            logger.warning("[liluvine_send_webhook] échec envoi WA (émetteur %s) vers %s: %s",
                           code or "liluvine", destinataire, result.get("error"))
            raise HTTPException(status_code=502, detail=f"Échec envoi WhatsApp : {erreur_en_francais(result, destinataire)}")
        return {"ok": True, "id": id_externe, "to": destinataire, "source": source, "mode": mode,
                "media_mode": media_mode, "message_id": result.get("message_id"), "doublon": False}

    logger.info("[liluvine_send_webhook] route mounted at POST /api/webhook/liluvine-send")


__all__ = ["attach_liluvine_send_webhook_routes", "LiluvineSendPayload", "normaliser_numero", "composants_otp", "texte_variable",
           "date_heure_affichee", "decouper_message", "ligne_de_la_plateforme", "erreur_en_francais", "modele_media_compatible"]
