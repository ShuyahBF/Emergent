# openapi_fichier.py — Lot 522 : la DESCRIPTION DE L'API (openapi.json) est calculée AVANT le démarrage du serveur et servie depuis un fichier.
#
# Pourquoi (contrôle du 11/12/2026, journaux « [memoire] » du lot 521) : le premier appel à /api/openapi.json faisait calculer par le serveur
# la description de ses ~1 900 adresses : +43 Mo d'un coup, dont plus de 20 Mo jamais rendus (caches internes de pydantic), alors que le
# serveur occupe déjà 87 % de ses 512 Mo au repos.
#
# Fonctionnement :
#   1. Commande de démarrage Render : « python openapi_fichier.py; exec uvicorn server:app … ».
#      Ce petit processus importe le serveur, écrit openapi_genere.json (≈ 1,8 Mo), puis S'ARRÊTE : toute sa mémoire est rendue au système
#      AVANT que le serveur web ne démarre. Il ne fait jamais échouer le démarrage (code de sortie 0 même en cas d'erreur, le « ; » enchaîne).
#   2. Le serveur (installer(app)) sert ce fichier tel quel sur /api/openapi.json, et Swagger (/api/docs) et ReDoc (/api/redoc) le lisent.
#      Le fichier n'est jamais chargé en mémoire : il est envoyé directement depuis le disque.
#   3. Repli : si le fichier n'existe pas (génération impossible), le serveur calcule la description comme avant (ancien comportement).
#
# Le fichier est régénéré à CHAQUE démarrage, donc toujours fidèle au code déployé. Il n'est pas versionné (.gitignore).
from __future__ import annotations

import asyncio
import json
import logging
import os
import sys
import time
from pathlib import Path

logger = logging.getLogger("sawali.openapi")

# Emplacement du fichier : à côté de ce module (dossier backend), modifiable par variable d'environnement (tests)
CHEMIN = Path(os.environ.get("OPENAPI_FICHIER", str(Path(__file__).with_name("openapi_genere.json"))))

# Adresses publiques (inchangées depuis Iter43 : tout passe sous /api/* pour l'entrée du site)
ADRESSE_JSON = "/api/openapi.json"
ADRESSE_SWAGGER = "/api/docs"
ADRESSE_REDOC = "/api/redoc"


def generer(app, chemin: Path = None) -> int:
    """Calcule la description de l'API et l'écrit dans `chemin` (écriture atomique : jamais de fichier à moitié écrit). Renvoie la taille."""
    chemin = Path(chemin or CHEMIN)
    contenu = json.dumps(app.openapi(), ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    provisoire = chemin.with_suffix(".tmp")
    provisoire.write_bytes(contenu)
    os.replace(provisoire, chemin)          # remplacement instantané de l'ancien fichier
    return len(contenu)


def installer(app, chemin: Path = None) -> None:
    """Ajoute à `app` les trois adresses de documentation, servies depuis le fichier généré.
    À utiliser avec FastAPI(openapi_url=None, docs_url=None, redoc_url=None) : FastAPI ne calcule plus rien de lui-même."""
    from fastapi.openapi.docs import get_redoc_html, get_swagger_ui_html
    from fastapi.responses import FileResponse, JSONResponse

    chemin_fixe = Path(chemin) if chemin else None

    @app.get(ADRESSE_JSON, include_in_schema=False)
    async def openapi_json():
        fichier = chemin_fixe or CHEMIN
        if fichier.is_file():
            # Cas normal : le fichier préparé au démarrage est envoyé depuis le disque (aucune mémoire retenue)
            return FileResponse(fichier, media_type="application/json")
        # Repli : pas de fichier → calcul par le serveur, comme avant le lot 522 (signalé dans les journaux)
        logger.warning("[openapi] fichier %s absent : description calculée par le serveur (repli)", fichier)
        return JSONResponse(app.openapi())

    @app.get(ADRESSE_SWAGGER, include_in_schema=False)
    async def swagger():
        # Page Swagger : elle lit la description à l'adresse ci-dessus
        return get_swagger_ui_html(openapi_url=ADRESSE_JSON, title=f"{app.title} — Swagger")

    @app.get(ADRESSE_REDOC, include_in_schema=False)
    async def redoc():
        # Page ReDoc : même source
        return get_redoc_html(openapi_url=ADRESSE_JSON, title=f"{app.title} — ReDoc")


def main() -> int:
    """Lancé par la commande de démarrage : importe le serveur, écrit le fichier, s'arrête. Ne renvoie JAMAIS d'erreur bloquante."""
    debut = time.monotonic()
    try:
        sys.path.insert(0, str(Path(__file__).parent))

        async def _importer():
            # Certains modules créent des tâches asyncio à l'import : il leur faut une boucle en cours.
            # Les tâches créées ici sont annulées à la fin de asyncio.run, avant d'avoir démarré (aucun accès à la base).
            import server
            return server

        serveur = asyncio.run(_importer())
        taille = generer(serveur.app)
        print(f"[openapi] description de l'API écrite : {CHEMIN.name}, {taille / 1e6:.2f} Mo, {time.monotonic() - debut:.1f} s", flush=True)
    except Exception as erreur:  # noqa: BLE001 — le serveur doit démarrer quoi qu'il arrive (repli : calcul à la demande)
        print(f"[openapi] génération impossible ({type(erreur).__name__} : {erreur}) — repli : calcul par le serveur", flush=True)
    return 0


if __name__ == "__main__":
    code = main()
    # Sortie IMMÉDIATE : l'import du serveur a ouvert des connexions (base, clients HTTP) dont l'arrêt « poli » attendait 30 s,
    # ce qui retardait d'autant le démarrage du serveur web. Le fichier est déjà écrit et les messages envoyés (flush) : rien n'est perdu.
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(code)
