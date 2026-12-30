"""Lot 676 — version des postes Loois : sources, homonymes de clients différents, comparaison numérique."""
from versions_postes_loois import completer


def test_versions_et_homonymes():
    postes = [
        {"poste": "XERVEUR", "cle_client_code": "PHL", "cle_client_libelle": "Clinique PHL", "agent_service": True},
        {"poste": "XERVEUR", "cle_client_code": "CMC", "cle_client_libelle": "CMC", "agent_service": True},
        {"poste": "CAISSE", "cle_client_code": "CMC", "cle_client_libelle": "CMC", "version_poste": "1.2612.3012.51"},
        {"poste": "VIEUX", "cle_client_code": "CMC", "version_loois": "1.2612.901.5"},
    ]
    presences = [
        {"application": "LooisSyncService", "machine": "xerveur", "version": "1.2612.1901.19", "verifie_client": "Clinique PHL", "vu_le": "2"},
        {"application": "LooisSyncService", "machine": "XERVEUR", "version": "1.2612.101.1", "verifie_client": None, "vu_le": "3"},
    ]
    completer(postes, presences, "1.2612.3012.51")
    assert [(p["version"], p["ancienne"]) for p in postes] == [
        ("1.2612.1901.19", True),    # signal signé par la clé du même client
        (None, False),               # homonyme d'un autre client : jamais deviné
        ("1.2612.3012.51", False),
        ("1.2612.901.5", True),      # 901 < 3012 : comparaison numérique
    ]
