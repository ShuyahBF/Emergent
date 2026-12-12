"""Lot 560 : consignes et Concentration visant une sélection de clients (tenants)."""
from datetime import datetime

import consignes_liluvine as cl


def _c(tenants):
    return {"id": "x", "nature": "reponse", "statut": "active", "instruction": "Réponds poliment", "debut": "2000-01-01T00:00", "fin": "2999-01-01T00:00", "tenants": tenants}


def test_consigne_sans_client_vaut_pour_tous():
    assert cl.concerne(_c([]), "A") and cl.concerne(_c([]), "B")


def test_consigne_selection_de_clients():
    c = _c(["A", "B"])
    assert cl.concerne(c, "A") and cl.concerne(c, "B") and not cl.concerne(c, "C")
    assert "Réponds poliment" in cl.bloc_prompt([c], "A") and cl.bloc_prompt([c], "C") == ""


def test_concentration_selection_de_clients():
    c = {**_c(["A", "B"]), "concentration": True}
    assert cl.concentration_active([c], "B") is c and cl.concentration_active([c], "C") is None


def test_tenants_sans_doublon_et_plafonnes():
    assert cl.tenants_de({"tenants": ["A", "A", " B ", ""]}) == ["A", "B"]
    assert len(cl.tenants_de({"tenants": [str(i) for i in range(200)]})) == cl.MAX_TENANTS
