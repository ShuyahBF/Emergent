# pastille_liluvine.py — Lot 663 : PASTILLE DE LILUVINE = logo de SAWALI SMART SYSTEMS fusionné avec l'avatar de Liluvine.
#
# Demande du propriétaire (29/12/2026) : « Si avatar absent ou invalide on utilisera juste le logo SAWALI lors de la fusion, sinon les 2 :
# avatar par-dessus le logo mais légèrement décalé pour que le logo soit bien visible » (image préparée côté SAWALI pour réutilisation :
# bulles de notification des applications Android, bulles du site, etc.).
#
# En résumé (pour un développeur WinDev) :
#   - `lire_avatar(octets)` : vérifie que le fichier est une VRAIE image, la réduit et la rend en PNG carré ; sinon None ;
#   - `fusionner(logo, avatar, taille)` : dessine le logo, puis l'avatar en rond, en bas à droite, avec un liseré blanc ;
#     sans avatar, le logo seul.
# Règles PURES (aucune base, aucun réseau) : testées sans rien lancer.
from __future__ import annotations

import io
import re
from typing import Optional

from PIL import Image, ImageDraw, ImageOps

TAILLES = (48, 96, 192, 512)          # tailles servies (liste finie : rien d'autre n'est calculé)
TAILLE_DEFAUT = 192
AVATAR_MAX_OCTETS = 5 * 1024 * 1024   # un avatar plus lourd est refusé
AVATAR_COTE = 512                     # l'avatar gardé en base est réduit à ce côté
PART_LOGO = 0.84                      # le logo occupe 84 % du côté, en haut à gauche
PART_AVATAR = 0.40                    # l'avatar occupe 40 % du côté, en bas à droite : il ne mord que le coin du logo, dont le nom reste lisible
ARRONDI = 0.14                        # coins arrondis du logo (part de son côté)
FORMATS = ("PNG", "JPEG", "WEBP", "BMP", "GIF")

# États de l'avatar, montrés à l'administrateur (jamais la couleur seule : un texte)
ETATS = {
    "valide": "Avatar utilisé : il est posé par-dessus le logo.",
    "aucun": "Aucun avatar réglé : la pastille montre le logo seul.",
    "absent": "Le fichier de l'avatar est introuvable sur le serveur : la pastille montre le logo seul. Générez ou chargez de nouveau l'avatar.",
    "invalide": "Le fichier de l'avatar n'est pas une image lisible : la pastille montre le logo seul.",
    "externe": "L'avatar est à une adresse extérieure à SAWALI, qui n'est pas lue : la pastille montre le logo seul. Chargez l'image avec « Uploader une image ».",
}


def taille_permise(demande: object) -> int:
    """La taille servie : celle demandée si elle est dans la liste, sinon la taille par défaut."""
    try:
        n = int(demande)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return TAILLE_DEFAUT
    return n if n in TAILLES else TAILLE_DEFAUT


def identifiant_fichier(adresse: str) -> Optional[str]:
    """Identifiant d'un fichier de SAWALI dans une adresse d'avatar : « https://…/api/files/<id>.png » ou « /api/files/<id> » → « <id> ».
    Toute autre adresse (site extérieur) rend None : elle n'est jamais téléchargée par le serveur."""
    m = re.search(r"/api/files/([A-Za-z0-9-]{8,64})(?:\.[A-Za-z0-9]{1,5})?(?:[?#].*)?$", str(adresse or "").strip())
    return m.group(1) if m else None


def lire_avatar(octets: Optional[bytes]) -> Optional[bytes]:
    """Vérifie et normalise un avatar : vraie image d'un format connu, redressée, rognée en carré, réduite à 512 px, rendue en PNG.
    Fichier absent, trop lourd, illisible ou d'un autre format : None (la pastille montrera le logo seul)."""
    if not octets or len(octets) > AVATAR_MAX_OCTETS:
        return None
    try:
        image = Image.open(io.BytesIO(octets))
        if image.format not in FORMATS:
            return None
        image.load()
        image = ImageOps.exif_transpose(image).convert("RGBA")
        image = ImageOps.fit(image, (AVATAR_COTE, AVATAR_COTE), Image.LANCZOS)
        sortie = io.BytesIO()
        image.save(sortie, "PNG", optimize=True)
        return sortie.getvalue()
    except Exception:  # noqa: BLE001 — un fichier abîmé ne doit jamais faire échouer la pastille
        return None


def _arrondir(image: Image.Image) -> Image.Image:
    """Arrondit les coins du logo (masque dessiné 4 fois plus grand puis réduit : bord lisse)."""
    l, h = image.size
    masque = Image.new("L", (l * 4, h * 4), 0)
    ImageDraw.Draw(masque).rounded_rectangle([0, 0, l * 4 - 1, h * 4 - 1], radius=round(min(l, h) * 4 * ARRONDI), fill=255)
    masque = masque.resize((l, h), Image.LANCZOS)
    alpha = image.getchannel("A")
    image.putalpha(Image.composite(alpha, Image.new("L", (l, h), 0), masque))
    return image


def fusionner(logo: bytes, avatar: Optional[bytes], taille: int = TAILLE_DEFAUT) -> bytes:
    """Rend la pastille en PNG carré (fond transparent).
    - sans avatar : le logo, centré, sur tout le côté ;
    - avec avatar : le logo en haut à gauche (84 % du côté) ; l'avatar en ROND en bas à droite (40 %), entouré d'un liseré blanc,
      « légèrement décalé pour que le logo soit bien visible »."""
    taille = taille_permise(taille)
    fond = Image.new("RGBA", (taille, taille), (0, 0, 0, 0))
    dessin_logo = Image.open(io.BytesIO(logo)).convert("RGBA")
    portrait = None
    if avatar:
        try:
            portrait = Image.open(io.BytesIO(avatar)).convert("RGBA")
        except Exception:  # noqa: BLE001
            portrait = None
    if portrait is None:
        fond.alpha_composite(_arrondir(ImageOps.contain(dessin_logo, (taille, taille), Image.LANCZOS)))
    else:
        cote_logo = round(taille * PART_LOGO)
        fond.alpha_composite(_arrondir(ImageOps.contain(dessin_logo, (cote_logo, cote_logo), Image.LANCZOS)), (0, 0))
        cote = round(taille * PART_AVATAR)
        lisere = max(1, round(taille * 0.025))
        # Le rond est dessiné 4 fois plus grand puis réduit : bord lisse
        masque = Image.new("L", (cote * 4, cote * 4), 0)
        ImageDraw.Draw(masque).ellipse([0, 0, cote * 4 - 1, cote * 4 - 1], fill=255)
        masque = masque.resize((cote, cote), Image.LANCZOS)
        disque = Image.new("RGBA", (cote, cote), (255, 255, 255, 255))
        disque.putalpha(masque)
        position = (taille - cote, taille - cote)
        fond.alpha_composite(disque, position)                              # liseré blanc
        interieur = cote - 2 * lisere
        rond = ImageOps.fit(portrait, (interieur, interieur), Image.LANCZOS)
        rond.putalpha(masque.resize((interieur, interieur), Image.LANCZOS))
        fond.alpha_composite(rond, (position[0] + lisere, position[1] + lisere))
    sortie = io.BytesIO()
    fond.save(sortie, "PNG", optimize=True)
    return sortie.getvalue()
