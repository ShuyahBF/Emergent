"""Lot 524 — la note vocale d'une intervention se modifie après la création (ajout, remplacement, suppression)."""
from interventions_maj import operation_mise_a_jour
from models import InterventionUpdate


def _maj(**champs):
    # Même filtrage que la route PUT /admin/interventions/{id} : les None sont ignorés
    return operation_mise_a_jour({k: v for k, v in InterventionUpdate(**champs).model_dump().items() if v is not None})


def test_ajout_ou_remplacement_de_la_note():
    op = _maj(voice_note_url="https://r2/x.webm", voice_note_transcript="bonjour")
    assert op["$set"]["voice_note_url"] == "https://r2/x.webm"
    assert op["$set"]["voice_note_transcript"] == "bonjour"
    assert "$unset" not in op


def test_suppression_retire_note_et_transcription():
    op = _maj(title="T", voice_note_url="", voice_note_transcript="vieux texte")
    assert op["$unset"] == {"voice_note_url": "", "voice_note_transcript": ""}
    assert "voice_note_url" not in op["$set"] and "voice_note_transcript" not in op["$set"]
    assert op["$set"]["title"] == "T"


def test_transcription_seule_effacee():
    op = _maj(voice_note_url="https://r2/x.webm", voice_note_transcript="")
    assert op["$set"]["voice_note_url"] == "https://r2/x.webm"
    assert op["$unset"] == {"voice_note_transcript": ""}


def test_sans_champ_de_note_rien_ne_change():
    op = _maj(title="T", date_heure_debut="")
    assert op == {"$set": {"title": "T", "date_heure_debut": ""}}
