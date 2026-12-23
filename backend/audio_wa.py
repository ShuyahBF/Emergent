"""Lot 593 — Notes vocales lisibles sur WhatsApp.

Chrome et Edge enregistrent la voix en WebM, que WhatsApp ne sait pas lire : le correspondant recevait un message muet.
Avant l'envoi, tout audio que WhatsApp ne lit pas est converti en OGG / Opus mono (format des messages vocaux WhatsApp).
La bibliothèque « av » (FFmpeg embarqué) est déjà utilisée pour les appels de Liluvine.
"""
from __future__ import annotations

import io

# Codec accepté par WhatsApp pour chaque conteneur (tout autre couple est converti)
_LISIBLES = {
    "mp3": {"mp3", "mp3float"},
    "mov": {"aac"},              # MP4 / M4A (Safari) : AAC seulement, l'Opus dans un MP4 n'est pas lu
    "aac": {"aac"},
    "amr": {"amrnb"},
    "ogg": {"opus", "libopus"},
}


class AudioIllisible(Exception):
    """Fichier qui ne contient pas de son exploitable."""


def _format_et_codec(donnees: bytes) -> tuple[str, str]:
    """Conteneur et codec réels, lus DANS le fichier (ni l'extension ni le type annoncé ne sont crus)."""
    import av

    with av.open(io.BytesIO(donnees)) as conteneur:
        if not conteneur.streams.audio:
            raise AudioIllisible("aucune piste audio")
        # « mov,mp4,m4a,3gp,3g2,mj2 » → « mov » ; « matroska,webm » → « matroska »
        return conteneur.format.name.split(",")[0], conteneur.streams.audio[0].codec_context.name


def contient_une_video(donnees: bytes) -> bool:
    """Vrai si le fichier porte une image animée : une vidéo n'est jamais réduite à son seul son."""
    import av

    try:
        with av.open(io.BytesIO(donnees)) as conteneur:
            return bool(conteneur.streams.video)
    except Exception:  # noqa: BLE001 — illisible : la suite du traitement dira pourquoi
        return False


def lisible_par_whatsapp(donnees: bytes) -> bool:
    """Vrai si WhatsApp sait lire ce fichier tel quel."""
    format_, codec = _format_et_codec(donnees)
    return codec in _LISIBLES.get(format_, set())


def convertir_en_ogg_opus(donnees: bytes) -> bytes:
    """Ré-encode la piste audio en OGG / Opus mono 48 kHz (32 kbit/s, suffisant pour la voix)."""
    import av

    sortie = io.BytesIO()
    with av.open(io.BytesIO(donnees)) as entree:
        if not entree.streams.audio:
            raise AudioIllisible("aucune piste audio")
        with av.open(sortie, mode="w", format="ogg") as cible:
            piste = cible.add_stream("libopus", rate=48000)
            piste.layout = "mono"
            piste.bit_rate = 32000
            # Le ré-échantillonneur ramène toute source (44,1 kHz, stéréo…) au format attendu par Opus
            reechantillonneur = av.AudioResampler(format="s16", layout="mono", rate=48000, frame_size=960)
            echantillons = 0

            def encoder(trames):
                nonlocal echantillons
                for trame in trames:
                    trame.pts = echantillons          # horodatage continu : les WebM du navigateur ont des trous
                    echantillons += trame.samples
                    for paquet in piste.encode(trame):
                        cible.mux(paquet)

            for trame in entree.decode(audio=0):
                trame.pts = None
                encoder(reechantillonneur.resample(trame))
            encoder(reechantillonneur.resample(None))  # fin de flux : vide les réserves
            for paquet in piste.encode(None):
                cible.mux(paquet)
            if not echantillons:
                raise AudioIllisible("enregistrement vide")
    return sortie.getvalue()


def preparer_audio(donnees: bytes) -> tuple[bytes, bool]:
    """Rend (fichier à envoyer, converti ?). Lève AudioIllisible si le fichier est inexploitable."""
    try:
        if lisible_par_whatsapp(donnees):
            return donnees, False
        return convertir_en_ogg_opus(donnees), True
    except AudioIllisible:
        raise
    except Exception as exc:  # noqa: BLE001 — fichier abîmé : erreur FFmpeg
        raise AudioIllisible(str(exc)[:200]) from exc
