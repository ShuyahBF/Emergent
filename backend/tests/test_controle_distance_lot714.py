"""Lot 714 — les réponses de l'appareil distinguent les jalons de fichier des mesures de latence de la console."""
from routes.controle_distance_outils import Jalons


def test_les_reponses_sont_rendues_dans_l_ordre_des_demandes():
    j = Jalons()
    j.morceau(100)
    j.ping_console()
    j.morceau(50)
    assert j.pong() == 100        # premier morceau arrivé
    assert j.pong() is None       # réponse à la console : relayée
    assert j.pong() == 150        # total cumulé
    assert j.pong() is None       # réponse imprévue : relayée
