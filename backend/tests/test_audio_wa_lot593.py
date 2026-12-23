"""Lot 593 — les notes vocales partent dans un format que WhatsApp sait lire. Vrais fichiers audio fabriqués puis RELUS."""
import io

import av
import numpy as np
import pytest

from audio_wa import AudioIllisible, _format_et_codec, preparer_audio


def _son(conteneur: str, codec: str, frequence: int = 48000, secondes: float = 1.0) -> bytes:
    """Petit fichier audio (une note de 440 Hz) dans le conteneur et le codec demandés."""
    tampon = io.BytesIO()
    with av.open(tampon, mode="w", format=conteneur) as sortie:
        piste = sortie.add_stream(codec, rate=frequence)
        piste.layout = "mono"
        reech = av.AudioResampler(format=piste.codec_context.codec.audio_formats[0].name, layout="mono", rate=frequence,
                                  frame_size=960 if codec == "libopus" else 1024)
        t = np.arange(int(frequence * secondes)) / frequence
        onde = (np.sin(2 * np.pi * 440 * t) * 8000).astype(np.int16).reshape(1, -1)
        trame = av.AudioFrame.from_ndarray(onde, format="s16", layout="mono")
        trame.sample_rate = frequence
        for morceau in reech.resample(trame) + reech.resample(None):
            for paquet in piste.encode(morceau):
                sortie.mux(paquet)
        for paquet in piste.encode(None):
            sortie.mux(paquet)
    return tampon.getvalue()


def _duree(donnees: bytes) -> float:
    with av.open(io.BytesIO(donnees)) as c:
        return sum(t.samples / t.sample_rate for t in c.decode(audio=0))


def test_la_note_webm_du_navigateur_devient_un_ogg_opus_complet():
    webm = _son("webm", "libopus", secondes=2.0)
    donnees, converti = preparer_audio(webm)
    assert converti and donnees[:4] == b"OggS"
    assert _format_et_codec(donnees) == ("ogg", "opus")
    assert _duree(donnees) == pytest.approx(2.0, abs=0.15)       # rien n'est perdu


@pytest.mark.parametrize("conteneur,codec", [("ogg", "libopus"), ("mp3", "libmp3lame"), ("mp4", "aac"), ("adts", "aac")])
def test_les_formats_deja_lisibles_partent_tels_quels(conteneur, codec):
    son = _son(conteneur, codec, frequence=44100 if codec != "libopus" else 48000)
    donnees, converti = preparer_audio(son)
    assert not converti and donnees == son


@pytest.mark.parametrize("conteneur,codec", [("mp4", "libopus"), ("wav", "pcm_s16le")])
def test_opus_dans_un_mp4_et_wav_sont_convertis(conteneur, codec):
    donnees, converti = preparer_audio(_son(conteneur, codec))
    assert converti and _format_et_codec(donnees) == ("ogg", "opus")


def test_un_fichier_abime_est_refuse_au_lieu_de_partir_muet():
    with pytest.raises(AudioIllisible):
        preparer_audio(b"ceci n'est pas un son" * 50)


def test_une_vraie_video_n_est_pas_prise_pour_une_note_vocale():
    from audio_wa import contient_une_video
    tampon = io.BytesIO()
    with av.open(tampon, mode="w", format="webm") as sortie:
        piste = sortie.add_stream("libvpx", rate=10)
        piste.width, piste.height = 64, 64
        for _ in range(5):
            for paquet in piste.encode(av.VideoFrame.from_ndarray(np.zeros((64, 64, 3), dtype=np.uint8), format="rgb24")):
                sortie.mux(paquet)
        for paquet in piste.encode(None):
            sortie.mux(paquet)
    assert contient_une_video(tampon.getvalue())
    assert not contient_une_video(_son("webm", "libopus"))
