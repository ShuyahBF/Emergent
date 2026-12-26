"""Lot 627 — INVITATION À UN SUIVI avec 2 boutons (« Accepter » / « Plus tard »), pour les plateformes émettrices
(premier usage : Pollen-i, le parent d'un apprenant).

Envoi : la plateforme ajoute `invitation: {nom, lien}` à son appel /api/webhook/liluvine-send ; le message part par un
modèle WhatsApp UTILITAIRE à 2 réponses rapides. Réponse : le clic est rattaché à l'envoi d'origine (émetteur +
identifiant + numéro du destinataire), transmis en retour signé à la plateforme, puis confirmé à la personne.
"""
from __future__ import annotations

import asyncio
import logging
import re
from datetime import datetime, timezone

logger = logging.getLogger("sawali.invitation_suivi")

NOM_MODELE_INVITATION = "invitation_suivi"
BOUTON_ACCEPTER, BOUTON_PLUS_TARD = "Accepter", "Plus tard"
PREFIXE = "pfinv:"
CHOIX = {"oui": "accepter", "plus": "plus_tard"}
# Le corps ne commence ni ne finit par une variable (règle Meta)
CORPS_INVITATION = ("Bonjour, {{1}} vous propose de suivre ses trajets, pour sa sécurité.\n\n"
                    "Si vous acceptez, vous les verrez avec ce lien (ne le partagez pas) : {{2}}\n\n"
                    "Touchez un bouton ci-dessous pour répondre.")


def corps_modele_invitation(nom: str, langue: str = "fr") -> dict:
    """Corps POST /{waba}/message_templates du modèle d'invitation."""
    return {"name": nom, "language": langue, "category": "UTILITY", "components": [
        {"type": "BODY", "text": CORPS_INVITATION,
         "example": {"body_text": [["BADINI Awa", "https://polleni-api.onrender.com/suivre#exemple"]]}},
        {"type": "BUTTONS", "buttons": [{"type": "QUICK_REPLY", "text": BOUTON_ACCEPTER},
                                        {"type": "QUICK_REPLY", "text": BOUTON_PLUS_TARD}]},
    ]}


def lire_invitation(invitation: dict) -> tuple:
    """(nom, lien) contrôlés ; ValueError avec un message en français sinon."""
    nom = " ".join(str((invitation or {}).get("nom") or "").split())
    lien = str((invitation or {}).get("lien") or "").strip()
    if not 2 <= len(nom) <= 60:
        raise ValueError("invitation.nom : 2 à 60 caractères attendus")
    if not re.fullmatch(r"https://[^\s]{4,800}", lien):
        raise ValueError("invitation.lien : adresse https attendue")
    return nom, lien


def message_libre_invitation(nom: str, lien: str, emetteur: str, id_externe: str) -> tuple:
    """Lot 628 : (texte, [(identifiant, titre)]) pour un message libre à boutons, utilisable quand la fenêtre de 24 h est
    ouverte. Aucun modèle, donc pas de refus « Marketing » de Meta. Les identifiants sont ceux des boutons du modèle."""
    # Lot 629 (propriétaire) : l'identité de l'apprenant est rappelée en GRAS juste au-dessus du lien
    gras = nom.replace("*", "")
    texte = CORPS_INVITATION.replace("{{1}}", f"*{gras}*").replace("{{2}}", f"\n\n👤 *{gras}*\n{lien}")
    boutons = [(f"{PREFIXE}{choix}:{emetteur}:{id_externe}", titre)
               for choix, titre in zip(CHOIX, (BOUTON_ACCEPTER, BOUTON_PLUS_TARD))]
    return texte, boutons


def composants_invitation(nom: str, lien: str, emetteur: str, id_externe: str) -> list:
    """Variables du corps et « payload » de chaque bouton (il revient tel quel quand la personne touche le bouton)."""
    boutons = [{"type": "button", "sub_type": "quick_reply", "index": str(i),
                "parameters": [{"type": "payload", "payload": f"{PREFIXE}{choix}:{emetteur}:{id_externe}"}]}
               for i, choix in enumerate(CHOIX)]
    # Lot 629 : dans le modèle approuvé, le nom (placé avant le lien) est envoyé en gras ; une variable n'admet pas de saut de ligne
    gras = "*" + nom.replace("*", "") + "*"
    return [{"type": "body", "parameters": [{"type": "text", "text": gras}, {"type": "text", "text": lien}]}] + boutons


async def traiter_bouton(db, chiffres: str, payload: str, send_text) -> bool:
    """Clic sur un bouton d'invitation. False si ce n'est pas un tel bouton.
    Le clic n'est pris en compte que s'il vient du NUMÉRO auquel l'invitation a été envoyée."""
    morceaux = (payload or "").split(":", 3)
    if len(morceaux) != 4 or morceaux[0] + ":" != PREFIXE or morceaux[1] not in CHOIX:
        return False
    _, choix, code, id_externe = morceaux
    numero = re.sub(r"\D", "", chiffres or "")
    trans = await db.liluvine_transmissions.find_one(
        {"emetteur": code, "id_externe": id_externe, "ok": True, "to": {"$in": ["+" + numero, numero]}}, {"_id": 0})
    emetteur = await db.liluvine_emetteurs.find_one({"code": code}, {"_id": 0})
    if not trans or not emetteur or not emetteur.get("actif", True):
        return True                                      # bouton inconnu : ignoré, sans réponse

    async def suite():
        """Prévient la plateforme (elle peut mettre ~1 min à se réveiller), puis répond à la personne."""
        from routes.liluvine_relais import _poster_retour
        ok = await _poster_retour(db, emetteur, {
            "type": "invitation", "id": id_externe, "de": "+" + numero, "choix": CHOIX[choix],
            "date": datetime.now(timezone.utc).isoformat()}, delai=75)
        if choix == "plus":
            texte = ("C'est noté. Rien n'est activé. Vous pourrez accepter plus tard avec le bouton « Accepter » "
                     "ou en ouvrant le lien du message.")
        elif ok:
            texte = "✅ C'est accepté, merci. Ouvrez le lien du message ci-dessus pour voir les trajets."
        else:
            texte = "Votre réponse n'a pas pu être enregistrée. Ouvrez le lien du message ci-dessus pour accepter."
        await send_text("+" + numero, texte)

    async def en_tache():
        try:
            await suite()
        except Exception:  # noqa: BLE001 — ne bloque jamais la réception WhatsApp
            logger.warning("[invitation_suivi] réponse au bouton non traitée", exc_info=True)

    asyncio.get_running_loop().create_task(en_tache())   # le webhook de Meta est libéré tout de suite
    return True
