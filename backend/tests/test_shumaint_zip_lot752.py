# Lot 752 — archive ShuMaint : empreintes vérifiées (aucun réseau).
import hashlib
import io
import os
import sys
import zipfile

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from routes import shumaint_relais_maj as R  # noqa: E402


def test_zip_verifie_les_empreintes():
    fichiers = {nom: nom.encode() for nom in R.FICHIERS_PERMIS}
    fiche = "version=1.2.3\n" + "".join(f"fichier={n}|{len(c)}|{hashlib.sha256(c).hexdigest()}\n" for n, c in fichiers.items())
    version, empreintes = R.lire_fiche(fiche)
    assert version == "1.2.3"
    assert sorted(zipfile.ZipFile(io.BytesIO(R.fabriquer_zip(fichiers, empreintes))).namelist()) == sorted(R.FICHIERS_PERMIS)
    with pytest.raises(ValueError):
        R.fabriquer_zip({"ShuMaint.exe": b"autre"}, empreintes)
