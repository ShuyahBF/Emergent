# Lot 523 — fastembed/onnxruntime ne sont plus chargés par qdrant_client quand le modèle local ne peut pas servir (serveur < 1 Go).
import subprocess
import sys
from pathlib import Path

import pytest

from routes import qdrant_rag

BACKEND = Path(__file__).resolve().parent.parent


def test_bloque_si_modele_local_interdit(monkeypatch):
    # Serveur de 512 Mo : le modèle local est interdit -> fastembed déclaré absent
    monkeypatch.delenv("QDRANT_FASTEMBED", raising=False)
    monkeypatch.setattr(qdrant_rag, "embeddings_autorises", lambda: False)
    modules = {}
    assert qdrant_rag.bloquer_fastembed_si_inutile(modules) is True
    assert "fastembed" in modules and modules["fastembed"] is None


def test_ne_bloque_pas_si_modele_local_autorise(monkeypatch):
    # Serveur d'1 Go ou plus (ou poste de développement) : rien ne change
    monkeypatch.delenv("QDRANT_FASTEMBED", raising=False)
    monkeypatch.setattr(qdrant_rag, "embeddings_autorises", lambda: True)
    modules = {}
    assert qdrant_rag.bloquer_fastembed_si_inutile(modules) is False
    assert modules == {}


def test_variable_de_repli(monkeypatch):
    # QDRANT_FASTEMBED=1 : comportement d'avant
    monkeypatch.setenv("QDRANT_FASTEMBED", "1")
    monkeypatch.setattr(qdrant_rag, "embeddings_autorises", lambda: False)
    modules = {}
    assert qdrant_rag.bloquer_fastembed_si_inutile(modules) is False
    assert modules == {}


@pytest.mark.parametrize("deja", ["fastembed", "qdrant_client"])
def test_rien_si_deja_charge(monkeypatch, deja):
    # Module déjà chargé : on ne touche à rien (trop tard, et pas de demi-état)
    monkeypatch.delenv("QDRANT_FASTEMBED", raising=False)
    monkeypatch.setattr(qdrant_rag, "embeddings_autorises", lambda: False)
    modules = {deja: object()}
    assert qdrant_rag.bloquer_fastembed_si_inutile(modules) is False
    assert modules.get("fastembed", "absent") is not None   # jamais remplacé par None


def test_qdrant_client_fonctionne_sans_fastembed():
    # Dans un processus neuf : fastembed bloqué, qdrant_client s'importe et construit les objets utilisés par la mémoire WhatsApp
    pytest.importorskip("qdrant_client")
    code = (
        "import sys; sys.modules['fastembed'] = None\n"
        "from qdrant_client import QdrantClient\n"
        "from qdrant_client.models import PointStruct, Document\n"
        "p = PointStruct(id=1, vector=Document(text='passage: x', model='m'), payload={'a': 1})\n"
        "assert 'onnxruntime' not in sys.modules\n"
        "print('ok')\n"
    )
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120, cwd=BACKEND)
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip().endswith("ok")
