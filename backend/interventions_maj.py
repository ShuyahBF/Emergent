# interventions_maj.py — Lot 524 : opération MongoDB de mise à jour d'une intervention (« Modifier »).
# Règle : une valeur vide ("") pour la note vocale la RETIRE de l'intervention (avec sa transcription) ;
# les autres champs vides (dates début/fin du lot 286, etc.) gardent leur comportement habituel ($set).
from typing import Any, Dict

CHAMPS_NOTE_VOCALE = ("voice_note_url", "voice_note_transcript")


def operation_mise_a_jour(update: Dict[str, Any]) -> Dict[str, Any]:
    """Construit {"$set": …, "$unset": …} à partir des champs fournis (déjà débarrassés des None)."""
    champs = dict(update)
    retirer = {k: "" for k in CHAMPS_NOTE_VOCALE if champs.get(k) == ""}
    if champs.get("voice_note_url") == "":
        retirer["voice_note_transcript"] = ""      # plus de note : plus de transcription
    for k in retirer:
        champs.pop(k, None)
    operation: Dict[str, Any] = {"$set": champs}
    if retirer:
        operation["$unset"] = retirer
    return operation
