# sauvegarde_processus.py — Lot 521 : la SAUVEGARDE DE 03:00 tourne dans un PROCESSUS SÉPARÉ.
#
# Pourquoi (constat du 10/12/2026) : depuis le lot 518, la sauvegarde ne fait plus tuer le serveur, mais elle laisse ~120 Mo occupés dans le
# processus de SAWALI (330 Mo → 454 Mo, jamais rendus malgré gc.collect + malloc_trim) ; avec la montée de la journée, le serveur atteignait 87 %
# de ses 512 Mo dès 05:00. Un processus séparé rend TOUTE sa mémoire au système en s'arrêtant : le serveur web ne garde plus rien de la sauvegarde.
#
# Ce module est volontairement LÉGER (≈ 75 Mo une fois lancé) : il n'importe ni FastAPI, ni le serveur, ni Motor — seulement pymongo (base en
# synchrone), le format chiffré des sauvegardes (sauvegarde_format) et boto3 (envoi vers Cloudflare R2).
#
# Échange avec le serveur (routes/sauvegarde_complete.py, `_exporter_envoyer_isole`) :
#   - ENTRÉE standard : un objet JSON {chemin, phrase, signature (base64 ou null), cfg (identifiants R2), cle, exclues}. Rien de secret ne passe
#     par la ligne de commande ni par les journaux ; la base est lue avec MONGO_URL / DB_NAME hérités du serveur.
#   - SORTIE standard : une ligne « @@{json} » par nouvelle : {"progression": {...}, "ligne": "..."} pendant l'export, puis {"fin": {...}} ou
#     {"erreur": "..."} (code de sortie 1). Les autres lignes (avertissements des bibliothèques) sont ignorées par le serveur.
#
# Le FORMAT du fichier est exactement celui de l'export du serveur (même manifeste, mêmes lignes JSON canoniques, même chiffrement) : une sauvegarde
# faite ici se restaure comme avant. Test : tests/test_lot521_sauvegarde_processus.py (aller-retour comparé à l'export du serveur).
from __future__ import annotations

import base64
import gc
import json
import os
import sys
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from bson import json_util

import sauvegarde_format as sf

# Mêmes réglages que routes/sauvegarde_complete.py (lot 518) — un test vérifie qu'ils restent identiques
LOT_LECTURE = 500
LOT_OCTETS = 1024 * 1024
LOT_CURSEUR = 100
R2_ENVOIS_PARALLELES = 2
R2_TAILLE_MORCEAU = 8 * 1024 * 1024
CANONIQUE = json_util.CANONICAL_JSON_OPTIONS
PREFIXE = "@@"            # début des lignes destinées au serveur


def _iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def ligne(doc: dict) -> bytes:
    """Un document → une ligne JSON canonique (types MongoDB conservés), comme l'export du serveur."""
    return (json_util.dumps(doc, json_options=CANONIQUE, ensure_ascii=False) + "\n").encode("utf-8")


def lot_plein(nombre: int, octets: int) -> bool:
    """Un lot part dès LOT_LECTURE documents OU LOT_OCTETS octets (gros documents)."""
    return nombre >= LOT_LECTURE or octets >= LOT_OCTETS


def liberer_memoire() -> None:
    """Rend au système la mémoire inutilisée (sans effet hors Linux)."""
    gc.collect()
    try:
        import ctypes
        ctypes.CDLL("libc.so.6").malloc_trim(0)
    except Exception:  # noqa: BLE001
        pass


def collections(base, exclues) -> List[str]:
    """Collections réelles de la base (sans vues ni system.*), hors exclues — même règle que le serveur."""
    try:
        noms = base.list_collection_names(filter={"type": "collection"})
    except Exception:  # noqa: BLE001 — filtre non pris en charge (base simulée)
        noms = base.list_collection_names()
    return sorted(n for n in noms if not n.startswith("system.") and n not in set(exclues))


def lister_index(collection) -> List[Dict[str, Any]]:
    try:
        return [dict(i) for i in collection.list_indexes()]
    except Exception:  # noqa: BLE001 — repli : index_information()
        infos = collection.index_information()
        return [{"name": nom, **{k: v for k, v in info.items() if k != "key"}, "key": dict(info["key"])}
                for nom, info in infos.items()]


def exporter(base, chemin: Path, phrase: str, signature: Optional[bytes], exclues,
             rapporter: Callable[[Dict[str, Any]], None] = lambda _m: None) -> Dict[str, Any]:
    """Écrit l'export complet chiffré dans `chemin` (même format que routes/sauvegarde_complete.exporter). Renvoie le manifeste."""
    noms = collections(base, exclues)
    totaux = {}
    for nom in noms:
        try:
            totaux[nom] = base[nom].estimated_document_count()
        except Exception:  # noqa: BLE001
            totaux[nom] = base[nom].count_documents({})
    documents_total = sum(totaux.values())
    rapporter({"ligne": f"Export : {len(noms)} collections, environ {documents_total} documents",
               "etape": "Export des collections",
               "progression": {"collections_faites": 0, "collections_total": len(noms), "documents": 0, "documents_total": documents_total}})
    manifeste: Dict[str, Any] = {
        "format": "sawali-export-complet", "version": 1, "cree_le": _iso(),
        "base": os.environ.get("DB_NAME", ""), "application": os.environ.get("APP_VERSION", ""),
        "secrets_inclus": True, "signe": signature is not None, "exclues": sorted(exclues),
        "collections": {},
    }
    sortie = open(chemin, "wb")  # noqa: SIM115 — fermé plus bas
    try:
        try:
            os.chmod(chemin, 0o600)                     # lisible par le seul compte du serveur
        except OSError:
            pass
        ecrivain = sf.EcrivainChiffre(sortie, phrase, signature=signature)
        archive = zipfile.ZipFile(ecrivain, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6)
        faits, documents, dernier = 0, 0, 0.0
        for nom in noms:
            n = 0
            with archive.open(f"collections/{nom}.jsonl", "w", force_zip64=True) as entree:
                lignes, octets = [], 0
                for doc in base[nom].find({}, batch_size=LOT_CURSEUR):
                    morceau = ligne(doc)
                    lignes.append(morceau)
                    octets += len(morceau)
                    n += 1
                    if lot_plein(len(lignes), octets):
                        entree.write(b"".join(lignes))
                        lignes, octets = [], 0
                        if time.monotonic() - dernier > 2:          # une nouvelle toutes les 2 s au plus
                            dernier = time.monotonic()
                            rapporter({"progression": {"collection": nom, "collections_faites": faits, "collections_total": len(noms),
                                                       "documents": documents + n, "documents_total": documents_total}})
                if lignes:
                    entree.write(b"".join(lignes))
            index = lister_index(base[nom])
            archive.writestr(f"index/{nom}.json", json_util.dumps(index, json_options=CANONIQUE))
            manifeste["collections"][nom] = {"documents": n, "index": len(index)}
            faits += 1
            documents += n
            liberer_memoire()
        manifeste["total_documents"] = documents
        archive.writestr("manifeste.json", json.dumps(manifeste, ensure_ascii=False, indent=1))
        archive.close()
        ecrivain.close()
        sortie.close()
    except BaseException:
        sortie.close()
        try:
            Path(chemin).unlink()                       # jamais de fichier à moitié écrit
        except OSError:
            pass
        raise
    rapporter({"ligne": f"Export terminé : {faits} collections, {documents} documents",
               "progression": {"collections_faites": faits, "collections_total": len(noms),
                               "documents": documents, "documents_total": documents_total}})
    return manifeste


def client_r2(cfg: Dict[str, str]):
    """Client S3 de Cloudflare R2 (mêmes réglages que le serveur : 5 essais, délais longs)."""
    import boto3
    from botocore.config import Config as BotoConfig
    return boto3.client("s3", endpoint_url=f"https://{cfg['compte']}.r2.cloudflarestorage.com",
                        aws_access_key_id=cfg["cle"], aws_secret_access_key=cfg["secret"], region_name="auto",
                        config=BotoConfig(signature_version="s3v4", connect_timeout=30, read_timeout=120,
                                          retries={"max_attempts": 5}))


def envoyer_r2(client, chemin: Path, bucket: str, cle: str) -> int:
    """Envoie le fichier dans R2 (2 morceaux de 8 Mo à la fois) puis vérifie sa taille. Renvoie la taille."""
    from boto3.s3.transfer import TransferConfig
    taille = Path(chemin).stat().st_size
    client.upload_file(str(chemin), bucket, cle, ExtraArgs={"ContentType": "application/octet-stream"},
                       Config=TransferConfig(multipart_threshold=R2_TAILLE_MORCEAU, multipart_chunksize=R2_TAILLE_MORCEAU,
                                             max_concurrency=R2_ENVOIS_PARALLELES, use_threads=True))
    tete = client.head_object(Bucket=bucket, Key=cle)
    if int(tete.get("ContentLength", -1)) != taille:
        raise sf.ErreurSauvegarde("La taille du fichier dans R2 ne correspond pas : envoi incomplet")
    return taille


def _dire(message: Dict[str, Any]) -> None:
    """Une nouvelle pour le serveur, sur une ligne à part (jamais de secret dedans)."""
    sys.stdout.write(PREFIXE + json.dumps(message, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def executer(params: Dict[str, Any], base, fabrique_r2: Callable = client_r2) -> Dict[str, Any]:
    """Export + envoi vers R2. Renvoie le résumé {collections, total_documents, taille}."""
    signature = base64.b64decode(params["signature"]) if params.get("signature") else None
    chemin = Path(params["chemin"])
    manifeste = exporter(base, chemin, params["phrase"], signature, params.get("exclues") or [], _dire)
    cfg = params["cfg"]
    _dire({"ligne": f"Envoi vers R2 : {cfg['bucket']}/{params['cle']}", "etape": "Envoi vers R2"})
    taille = envoyer_r2(fabrique_r2(cfg), chemin, cfg["bucket"], params["cle"])
    return {"collections": len(manifeste["collections"]), "total_documents": manifeste["total_documents"], "taille": taille}


def main() -> int:
    try:
        params = json.loads(sys.stdin.read() or "{}")
        from pymongo import MongoClient
        client = MongoClient(os.environ["MONGO_URL"])
        try:
            _dire({"fin": executer(params, client[os.environ["DB_NAME"]])})
        finally:
            client.close()
        return 0
    except BaseException as exc:  # noqa: BLE001 — toute erreur est rendue au serveur, sans trace (pas de secret dans les journaux)
        try:
            from masque_jetons import masquer
            motif = masquer(str(exc))[:300]
        except Exception:  # noqa: BLE001
            motif = type(exc).__name__
        _dire({"erreur": motif or type(exc).__name__})
        return 1


if __name__ == "__main__":
    sys.exit(main())
