"""Lot 566 — « Importer un formulaire (fichier) » (page Formulaires).

  POST /api/me/form-imports-fichier     corps JSON = définition du formulaire (voir import_fichier_formulaire.py)
       → 201 {id, number, title, compte_rendu}

Le formulaire est créé en BROUILLON privé, exactement comme par « Nouveau formulaire » (même rattachement au client,
même numérotation FORM-<code>-NNNN, titre rendu unique), puis ouvert dans l'éditeur habituel. Aucune analyse IA :
le fichier est repris tel quel après contrôle. Accès : comme la création de formulaires (fonction « Formulaires et Sondages »).
"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any, Callable

from fastapi import Body, Depends, HTTPException

import import_fichier_formulaire as controle

TAG = "Formulaires"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def attach_import_fichier_formulaire_routes(*, api, db, get_current_user, uuid_fn: Callable[[], str],
                                            next_form_number, slugify_code) -> None:

    async def _titre_libre(client_id: str, titre: str) -> str:
        """Titre unique chez ce client (règle de POST /me/forms) : « … (import) », « … (import 3) » si déjà pris."""
        candidat, n = titre, 1
        while await db.forms.find_one({"client_id": client_id,
                                       "title": {"$regex": f"^\\s*{re.escape(candidat)}\\s*$", "$options": "i"}},
                                      {"_id": 1}):
            n += 1
            candidat = f"{titre} (import {n})" if n > 2 else f"{titre} (import)"
        return candidat

    @api.post("/me/form-imports-fichier", tags=[TAG], status_code=201)
    async def importer_fichier(definition: Any = Body(...), user: dict = Depends(get_current_user)):
        # 1. Contrôle complet AVANT toute écriture : un fichier refusé ne laisse aucune trace
        try:
            res = controle.controler(definition, uuid_fn)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        structure = res["structure"]
        # 2. Même rattachement et même numérotation que POST /me/forms
        client_scope = (user.get("client_id") or user.get("id")) if user.get("role") != "admin" else user["id"]
        client = await db.users.find_one({"id": client_scope}, {"_id": 0, "client_code": 1, "company": 1, "full_name": 1})
        code = (client or {}).get("client_code") or slugify_code((client or {}).get("company")
                                                                 or (client or {}).get("full_name") or "X")
        numero = await next_form_number(code)
        doc = {
            "id": uuid_fn(), "client_id": client_scope, "client_code": code, "number": f"FORM-{code}-{numero:04d}",
            "title": await _titre_libre(client_scope, structure["title"]),
            "description": structure["description"], "is_public": False, "category_id": None,
            "access_client_ids": [], "pages": structure["pages"],
            "created_by_id": user["id"], "created_by_label": user.get("full_name") or user.get("email"),
            "created_at": _now(), "updated_at": _now(), "uses_count": 0,
            "imported_from_file": {"le": _now(), **res["compte_rendu"]},   # provenance : import par fichier
        }
        await db.forms.insert_one(doc.copy())
        return {"id": doc["id"], "number": doc["number"], "title": doc["title"], "compte_rendu": res["compte_rendu"]}
