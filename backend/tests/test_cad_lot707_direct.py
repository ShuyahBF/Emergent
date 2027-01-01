"""Lot 707 — fichiers en liaison directe : ce que le serveur relaie, refuse et note au journal."""
from routes import controle_distance as cd


def test_offre_seulement_en_mode_controler():
    assert cd.commande_autorisee("controler", {"type": "direct_offre", "sdp": "x"})
    assert not cd.commande_autorisee("voir", {"type": "direct_offre", "sdp": "x"})


def test_reponse_du_poste_relayee():
    assert cd.message_poste_autorise({"type": "direct_reponse", "sdp": "x"})


def test_declaration_du_poste_notee_comme_un_transfert():
    assert cd.action_fichier_direct({"sens": "recu", "nom": "a.txt", "taille": 12}) == {
        "type": "fichier_envoye", "detail": "a.txt (12 o, liaison directe)"}
    assert cd.action_fichier_direct({"sens": "envoye", "nom": "b", "taille": "zz"})["type"] == "fichier_recupere"
    assert cd.action_fichier_direct({"sens": "en_cours"}) is None


def test_serveurs_ice(monkeypatch):
    monkeypatch.delenv("CAD_ICE_SERVEURS", raising=False)
    assert cd.serveurs_ice()[0]["urls"].startswith("stun:")
    monkeypatch.setenv("CAD_ICE_SERVEURS", '[{"urls":"turn:exemple:3478"}]')
    assert cd.serveurs_ice() == [{"urls": "turn:exemple:3478"}]
