"""
Iter38h — Meta Graph API integration (Pages + Messenger + Ads).

Endpoints:
  - Admin config:
      GET/PUT /api/admin/meta/config
  - Tenant OAuth:
      GET     /api/me/meta/oauth/url
      GET     /api/me/meta/oauth/callback      (browser redirect, no auth)
  - Tenant integration status:
      GET     /api/me/meta/status
      POST    /api/me/meta/disconnect
  - Pages (feature-gated: meta_pages):
      GET     /api/me/meta/pages
      GET     /api/me/meta/pages/{page_id}/posts
      POST    /api/me/meta/pages/{page_id}/posts
      POST    /api/me/meta/pages/{page_id}/photos
      GET     /api/me/meta/pages/{page_id}/posts/{post_id}/comments
      POST    /api/me/meta/pages/{page_id}/comments/{comment_id}/reply
  - Messenger (feature-gated: meta_messenger):
      GET     /api/me/meta/messenger/conversations
      POST    /api/me/meta/messenger/send
  - Ads (feature-gated: meta_ads):
      GET     /api/me/meta/ads/accounts
      GET     /api/me/meta/ads/accounts/{ad_account_id}/insights
      POST    /api/me/meta/ads/campaigns
      POST    /api/me/meta/ads/campaigns/{campaign_id}/status
  - Webhook (public, HMAC-validated):
      GET     /api/meta/webhook
      POST    /api/meta/webhook

Tenant integration documents live in `db.meta_integrations` keyed by `tenant_id`.

References: integration_playbook_expert_v2 (cached in CHANGELOG iter38g).
"""
from __future__ import annotations
import asyncio
import hashlib
import hmac
import json
import logging
import secrets
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse, RedirectResponse, JSONResponse
from pydantic import BaseModel, Field

from meta_compteurs import (  # lot 532 : bulles Pages / Messenger / Ads de la barre latérale
    _date_meta, comptes_en_incident, compter_conversations_non_lues, compter_nouveaux_commentaires,
    resume_compteurs,
)

logger = logging.getLogger("sawali.meta")

# Lot 532 — compteurs des bulles gardés en mémoire par client : {tenant_id: (horodatage, résultat)}
_COMPTEURS_CACHE: Dict[str, tuple] = {}
DUREE_CACHE_COMPTEURS = 120          # secondes
MAX_CAMPAGNES = 500                  # lot 533 : plafond de campagnes chargées par compte publicitaire

router = APIRouter()

DEFAULT_GRAPH_VERSION = "v20.0"
GRAPH_BASE = "https://graph.facebook.com"
# Lot 531 — évènements reçus pour chaque Page : messages, boutons, publications, et les accusés Messenger
# de distribution / lecture (comme les coches de WhatsApp).
CHAMPS_ABONNEMENT_PAGE = "messages,messaging_postbacks,feed,message_deliveries,message_reads"


def accuses_depuis_evenement(event: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Lot 531 — Évènement Messenger « delivery » / « read » -> {psid, champ, filigrane} ; None sinon. Fonction pure.

    Le filigrane (watermark, en millisecondes) signifie : tous les messages envoyés par la Page AVANT cet instant
    ont été distribués (delivery) ou lus (read) par la personne (sender = la personne, recipient = la Page)."""
    psid = (event.get("sender") or {}).get("id")
    for cle, champ in (("read", "lu_jusqu"), ("delivery", "livre_jusqu")):
        bloc = event.get(cle)
        if isinstance(bloc, dict) and psid:
            try:
                filigrane = int(bloc.get("watermark") or 0)
            except (TypeError, ValueError):
                filigrane = 0
            if filigrane > 0:
                return {"psid": psid, "champ": champ, "filigrane": filigrane}
    return None


# ---- Pydantic payload models (must be module-level so FastAPI introspection works) ----

class MetaConfigUpdate(BaseModel):
    meta_app_id: Optional[str] = None
    meta_app_secret: Optional[str] = None
    meta_webhook_verify_token: Optional[str] = None
    meta_graph_version: Optional[str] = None
    meta_redirect_uri: Optional[str] = None


class CreatePostPayload(BaseModel):
    message: str = Field(..., min_length=1, max_length=63000)
    link: Optional[str] = None
    published: bool = True


class UploadPhotoPayload(BaseModel):
    image_url: str
    caption: Optional[str] = None
    published: bool = True


class CommentReplyPayload(BaseModel):
    message: str = Field(..., min_length=1, max_length=8000)


class MessengerSendPayload(BaseModel):
    page_id: str
    recipient_id: str
    text: str = Field(..., min_length=1, max_length=2000)
    quick_replies: Optional[List[Dict[str, Any]]] = None


class CampaignCreatePayload(BaseModel):
    ad_account_id: str
    name: str = Field(..., min_length=1, max_length=200)
    objective: str = Field(..., description="ex: OUTCOME_TRAFFIC, OUTCOME_LEADS")
    status: str = Field("PAUSED", pattern="^(ACTIVE|PAUSED)$")
    special_ad_categories: List[str] = Field(default_factory=list)


class CampaignStatusPayload(BaseModel):
    status: str = Field(..., pattern="^(ACTIVE|PAUSED|ARCHIVED|DELETED)$")


class StatutGroupePayload(BaseModel):
    """Lot 532 — Activer / mettre en pause plusieurs campagnes (ou ensembles, publicités) cochées d'un coup."""
    ids: List[str] = Field(..., min_length=1, max_length=100)
    status: str = Field(..., pattern="^(ACTIVE|PAUSED)$")


class MessengerVuPayload(BaseModel):
    """Lot 532 — Conversation ouverte dans SAWALI : on la marque « vue » chez Facebook."""
    page_id: str
    psid: str


class MetaVuPayload(BaseModel):
    """Lot 532 — Onglet de la page Meta ouvert : sa bulle de la barre latérale repart de zéro."""
    module: str = Field(..., pattern="^(pages)$")


# Lot 530 — création d'un ensemble de publicités (budget quotidien, public, dates)
class AdSetCreatePayload(BaseModel):
    ad_account_id: str
    campaign_id: str
    name: str = Field(..., min_length=1, max_length=200)
    objective: str = "OUTCOME_TRAFFIC"                         # objectif de la campagne parente
    daily_budget: float = Field(..., gt=0)                     # en unités de la devise du compte (ex. 5.50 USD)
    currency: str = "USD"
    countries: List[str] = Field(default_factory=lambda: ["BF"])
    age_min: int = Field(18, ge=13, le=65)
    age_max: int = Field(65, ge=13, le=65)
    start_time: Optional[str] = None                           # ISO 8601 ; vide = tout de suite
    end_time: Optional[str] = None
    status: str = Field("PAUSED", pattern="^(ACTIVE|PAUSED)$")


# Lot 530 — création d'une publicité (visuel + texte + lien) dans un ensemble de publicités
class AdCreatePayload(BaseModel):
    ad_account_id: str
    adset_id: str
    page_id: str
    name: str = Field(..., min_length=1, max_length=200)
    message: str = Field(..., min_length=1, max_length=2000)
    link: str = Field(..., min_length=8, max_length=1000)
    image_url: Optional[str] = None
    call_to_action: str = Field("LEARN_MORE", pattern="^[A-Z_]{2,40}$")
    status: str = Field("PAUSED", pattern="^(ACTIVE|PAUSED)$")


def setup_meta_routes(
    *,
    db,
    api,
    get_current_user,
    get_current_admin,
    get_settings_doc,
    save_settings,
    public_base_url_fn,
    _normalize_features,
    _tenant_id_of=None,
):
    """Attach all Meta integration routes to the provided FastAPI router/app."""

    # ----- helpers ------------------------------------------------------------

    async def _get_meta_settings() -> Dict[str, Any]:
        s = await get_settings_doc()
        return {
            "meta_app_id": (s.get("meta_app_id") or "").strip(),
            "meta_app_secret": (s.get("meta_app_secret") or "").strip(),
            "meta_webhook_verify_token": (s.get("meta_webhook_verify_token") or "").strip(),
            "meta_graph_version": (s.get("meta_graph_version") or DEFAULT_GRAPH_VERSION).strip(),
            "meta_redirect_uri": (s.get("meta_redirect_uri") or "").strip(),
        }

    async def _tenant_id(user: dict) -> str:
        if _tenant_id_of is not None:
            try:
                return await _tenant_id_of(user)
            except Exception:
                pass
        # Fallback: client_id or self
        return user.get("client_id") or user.get("id")

    async def _tenant_features(tid: str, user: Optional[dict] = None) -> Dict[str, bool]:
        """Modules Meta du client (tenant). Lot 528 : un administrateur ou un superviseur a les trois modules,
        comme dans /me/features (« Admin & superviseur always have everything enabled ») ; sans cela le lien
        de la barre latérale menait à une page « désactivée » pour eux."""
        u = await db.users.find_one({"id": tid}, {"_id": 0, "features": 1})
        feats = _normalize_features((u or {}).get("features") or {})
        if (user or {}).get("role") in ("admin", "superviseur"):
            feats = dict(feats, meta_pages=True, meta_messenger=True, meta_ads=True)
        return feats

    def _require_feature(feats: Dict[str, bool], key: str):
        if not feats.get(key):
            raise HTTPException(status_code=403, detail=f"Module Meta '{key}' désactivé pour ce tenant.")

    async def _get_integration(tid: str) -> Optional[Dict[str, Any]]:
        return await db.meta_integrations.find_one({"tenant_id": tid}, {"_id": 0})

    async def _save_integration(tid: str, patch: Dict[str, Any]) -> None:
        patch.setdefault("updated_at", datetime.now(timezone.utc).isoformat())
        await db.meta_integrations.update_one(
            {"tenant_id": tid}, {"$set": patch, "$setOnInsert": {"tenant_id": tid}}, upsert=True
        )

    async def _get_page_token(tid: str, page_id: str) -> str:
        doc = await _get_integration(tid)
        if not doc:
            raise HTTPException(status_code=404, detail="Aucune connexion Meta pour ce tenant.")
        for p in doc.get("pages") or []:
            if p.get("page_id") == page_id:
                token = p.get("page_access_token")
                if not token:
                    raise HTTPException(status_code=400, detail="Token de Page manquant.")
                return token
        raise HTTPException(status_code=404, detail="Page non connectée.")

    async def _get_user_token(tid: str) -> str:
        doc = await _get_integration(tid)
        if not doc or not (doc.get("meta_user") or {}).get("long_lived_user_access_token"):
            raise HTTPException(status_code=400, detail="Aucun token utilisateur Meta enregistré.")
        return doc["meta_user"]["long_lived_user_access_token"]

    def _build_scopes(features: Dict[str, bool]) -> List[str]:
        scopes: List[str] = []
        if features.get("meta_pages") or features.get("meta_messenger"):
            scopes += [
                "pages_show_list", "pages_read_engagement",
                "pages_manage_posts", "pages_manage_engagement",
                "pages_read_user_content",
            ]
        if features.get("meta_messenger"):
            scopes += ["pages_messaging", "pages_manage_metadata"]
        if features.get("meta_ads"):
            scopes += ["ads_read", "ads_management"]
        return sorted(set(scopes))

    def _erreur_graph(path: str, r: Any) -> HTTPException:
        """Lot 529 — Erreur de l'API Graph : journalisée (sans jeton) et traduite en un message clair.

        Code 190 = jeton expiré ou révoqué (mot de passe changé, accès retiré…) : il faut se reconnecter.
        Codes 10 / 200-299 = permission manquante (souvent : App Review Meta pas encore validée)."""
        try:
            err = (r.json() or {}).get("error") or {}
        except Exception:  # noqa: BLE001 — corps non JSON
            err = {}
        code, message = err.get("code"), str(err.get("message") or r.text[:300])
        logger.warning("[meta] Graph %s -> %s code=%s sous-code=%s : %s", path.split("?")[0], r.status_code,
                       code, err.get("error_subcode"), message[:300])
        if err.get("error_subcode") == 2018278:
            # Messenger : réponse standard permise seulement dans les 24 h suivant le dernier message du client
            detail = ("Facebook n'autorise la réponse Messenger que dans les 24 h qui suivent le dernier message "
                      "de la personne. Répondez depuis Meta Business Suite ou attendez son prochain message.")
        elif err.get("error_subcode") == 4841021:
            # Lot 531 — modification refusée par Facebook pour CET objet publicitaire
            detail = ("Facebook refuse de modifier cette campagne depuis SAWALI. Causes habituelles : campagne créée par "
                      "« Booster la publication » (Page ou Instagram) ou par une autre application, ou rôle insuffisant "
                      "sur ce compte publicitaire (il faut être Annonceur ou Administrateur). Modifiez-la dans "
                      "Meta Ads Manager. (Meta : " + message[:150] + ")")
        elif code == 190:
            detail = ("Connexion Facebook expirée ou révoquée : cliquez sur « Déconnecter » puis reconnectez-vous. "
                      f"(Meta : {message[:200]})")
        elif code == 10 or (isinstance(code, int) and 200 <= code < 300):
            detail = f"Permission Facebook manquante pour cette action (Meta : {message[:200]})"
        else:
            detail = f"Meta Graph error {r.status_code}: {message[:300]}"
        return HTTPException(status_code=502, detail=detail)

    async def _graph_get(path: str, params: Dict[str, Any]) -> Dict[str, Any]:
        ms = await _get_meta_settings()
        url = f"{GRAPH_BASE}/{ms['meta_graph_version']}/{path.lstrip('/')}"
        async with httpx.AsyncClient(timeout=30.0) as c:
            r = await c.get(url, params=params)
        if r.status_code >= 400:
            raise _erreur_graph(path, r)   # lot 529 : message clair + journal
        return r.json()

    async def _graph_post(path: str, params: Dict[str, Any], data: Dict[str, Any] = None, json_body: Dict[str, Any] = None) -> Dict[str, Any]:
        ms = await _get_meta_settings()
        url = f"{GRAPH_BASE}/{ms['meta_graph_version']}/{path.lstrip('/')}"
        async with httpx.AsyncClient(timeout=30.0) as c:
            kwargs = {"params": params}
            if json_body is not None:
                kwargs["json"] = json_body
            elif data is not None:
                kwargs["data"] = data
            r = await c.post(url, **kwargs)
        if r.status_code >= 400:
            raise _erreur_graph(path, r)   # lot 529 : message clair + journal
        return r.json()

    # =========================================================================
    # Admin config: App ID / Secret / Verify Token / Redirect URI / Graph version
    # =========================================================================

    @api.get("/admin/meta/config", tags=["Admin"])
    async def admin_get_meta_config(request: Request, _: dict = Depends(get_current_admin)):
        ms = await _get_meta_settings()
        # Mask secrets — only show last 4 chars
        return {
            "meta_app_id": ms["meta_app_id"],
            "meta_app_secret_preview": ("…" + ms["meta_app_secret"][-4:]) if ms["meta_app_secret"] else "",
            "meta_webhook_verify_token_preview": ("…" + ms["meta_webhook_verify_token"][-4:]) if ms["meta_webhook_verify_token"] else "",
            "meta_graph_version": ms["meta_graph_version"],
            "meta_redirect_uri": ms["meta_redirect_uri"] or f"{public_base_url_fn(request) or ''}/api/me/meta/oauth/callback",
            "default_redirect_uri": f"{public_base_url_fn(request) or ''}/api/me/meta/oauth/callback",
            "webhook_callback_url": f"{public_base_url_fn(request) or ''}/api/meta/webhook",
        }

    @api.put("/admin/meta/config", tags=["Admin"])
    async def admin_set_meta_config(payload: MetaConfigUpdate, _: dict = Depends(get_current_admin)):
        update: Dict[str, Any] = {}
        for k in ("meta_app_id", "meta_app_secret", "meta_webhook_verify_token", "meta_graph_version", "meta_redirect_uri"):
            v = getattr(payload, k, None)
            if v is not None:
                update[k] = v.strip()
        if not update:
            raise HTTPException(status_code=400, detail="Aucun champ à mettre à jour.")
        await save_settings(update)
        return {"ok": True, "updated_keys": list(update.keys())}

    # =========================================================================
    # Tenant OAuth (browser flow)
    # =========================================================================

    @api.get("/me/meta/oauth/url", tags=["Portail Client — Meta"])
    async def meta_oauth_url(request: Request, user: dict = Depends(get_current_user)):
        tid = await _tenant_id(user)
        feats = await _tenant_features(tid, user)
        if not any(feats.get(k) for k in ("meta_pages", "meta_messenger", "meta_ads")):
            raise HTTPException(status_code=403, detail="Aucune feature Meta activée pour ce tenant.")
        ms = await _get_meta_settings()
        if not ms["meta_app_id"]:
            raise HTTPException(status_code=400, detail="App Meta non configurée (Admin → Paramètres → Meta).")
        scopes = _build_scopes(feats)
        redirect_uri = ms["meta_redirect_uri"] or f"{public_base_url_fn(request) or ''}/api/me/meta/oauth/callback"
        state_payload = {"tid": tid, "uid": user["id"], "nonce": secrets.token_urlsafe(16), "ts": int(time.time())}
        state = json.dumps(state_payload, separators=(",", ":"))
        # Sign the state with the app secret to detect tampering
        sig = hmac.new(ms["meta_app_secret"].encode(), state.encode(), hashlib.sha256).hexdigest() if ms["meta_app_secret"] else ""
        params = {
            "client_id": ms["meta_app_id"],
            "redirect_uri": redirect_uri,
            "state": f"{state}.{sig}",
            "scope": ",".join(scopes),
            "response_type": "code",
        }
        return {
            "auth_url": f"https://www.facebook.com/{ms['meta_graph_version']}/dialog/oauth?{urlencode(params)}",
            "scopes": scopes,
            "redirect_uri": redirect_uri,
        }

    @api.get("/me/meta/oauth/callback", tags=["Portail Client — Meta"])
    async def meta_oauth_callback(
        request: Request,
        code: Optional[str] = Query(None),
        state: Optional[str] = Query(None),
        error: Optional[str] = Query(None),
        error_description: Optional[str] = Query(None),
    ):
        # Front-end redirect target
        base = public_base_url_fn(request) or ""
        portal = f"{base}/portal/meta?cb=1"
        if error or not code or not state:
            return RedirectResponse(url=f"{portal}&status=error&reason={error or 'missing_code'}")
        try:
            raw_state, raw_sig = state.rsplit(".", 1)
            payload = json.loads(raw_state)
        except Exception:
            return RedirectResponse(url=f"{portal}&status=error&reason=bad_state")
        ms = await _get_meta_settings()
        if ms["meta_app_secret"]:
            expected = hmac.new(ms["meta_app_secret"].encode(), raw_state.encode(), hashlib.sha256).hexdigest()
            if not hmac.compare_digest(expected, raw_sig):
                return RedirectResponse(url=f"{portal}&status=error&reason=bad_signature")
        if int(time.time()) - int(payload.get("ts", 0)) > 600:
            return RedirectResponse(url=f"{portal}&status=error&reason=state_expired")
        tid = payload.get("tid")
        if not tid:
            return RedirectResponse(url=f"{portal}&status=error&reason=missing_tid")

        redirect_uri = ms["meta_redirect_uri"] or f"{base}/api/me/meta/oauth/callback"
        try:
            # Exchange code → short-lived token
            short_data = await _graph_get("oauth/access_token", {
                "client_id": ms["meta_app_id"], "client_secret": ms["meta_app_secret"],
                "redirect_uri": redirect_uri, "code": code,
            })
            short_token = short_data["access_token"]
            # Exchange → long-lived user token
            long_data = await _graph_get("oauth/access_token", {
                "grant_type": "fb_exchange_token",
                "client_id": ms["meta_app_id"], "client_secret": ms["meta_app_secret"],
                "fb_exchange_token": short_token,
            })
            long_token = long_data["access_token"]
            expires_in = int(long_data.get("expires_in") or 0)
            expires_at = (datetime.now(timezone.utc) + timedelta(seconds=expires_in)).isoformat() if expires_in else None
            # Fetch user + pages + ad accounts
            me = await _graph_get("me", {"access_token": long_token, "fields": "id,name"})
            pages_resp = await _graph_get("me/accounts", {"access_token": long_token, "fields": "id,name,access_token,category"})
            ads_resp = await _graph_get("me/adaccounts", {"access_token": long_token, "fields": "id,name,account_status,currency"})
        except HTTPException as exc:
            logger.warning("[meta-oauth] exchange failed: %s", exc.detail)
            return RedirectResponse(url=f"{portal}&status=error&reason=token_exchange&detail={exc.detail[:80]}")
        except Exception:
            logger.exception("[meta-oauth] unexpected error")
            return RedirectResponse(url=f"{portal}&status=error&reason=unexpected")

        pages_docs = [{
            "page_id": p["id"], "name": p.get("name"),
            "page_access_token": p.get("access_token"),
            "category": p.get("category"),
            "subscribed_messenger": False,
        } for p in (pages_resp.get("data") or []) if p.get("access_token")]

        # Iter38k — Auto-subscribe each Page to Messenger + feed webhooks.
        # Best-effort: errors are logged but never break the OAuth flow.
        async with httpx.AsyncClient(timeout=20.0) as c:
            ms = await _get_meta_settings()
            for page in pages_docs:
                try:
                    sub = await c.post(
                        f"{GRAPH_BASE}/{ms['meta_graph_version']}/{page['page_id']}/subscribed_apps",
                        params={
                            "access_token": page["page_access_token"],
                            "subscribed_fields": CHAMPS_ABONNEMENT_PAGE,   # lot 531 : + distribution / lecture
                        },
                    )
                    if sub.status_code < 400:
                        page["subscribed_messenger"] = True
                    else:
                        logger.warning("[meta-oauth] subscribe failed for %s: %s", page["page_id"], sub.text[:200])
                except Exception as exc:
                    logger.warning("[meta-oauth] subscribe error for %s: %s", page["page_id"], exc)

        ads_docs = [{
            "id": a["id"], "name": a.get("name"),
            "status": a.get("account_status"), "currency": a.get("currency"),
        } for a in (ads_resp.get("data") or [])]

        await _save_integration(tid, {
            "meta_user": {
                "facebook_user_id": me["id"], "name": me.get("name"),
                "long_lived_user_access_token": long_token, "expires_at": expires_at,
            },
            "pages": pages_docs,
            "ads_accounts": ads_docs,
            "connected_at": datetime.now(timezone.utc).isoformat(),
        })
        return RedirectResponse(url=f"{portal}&status=success&pages={len(pages_docs)}&ads={len(ads_docs)}")

    # =========================================================================
    # Tenant status + disconnect
    # =========================================================================

    @api.get("/me/meta/status", tags=["Portail Client — Meta"])
    async def meta_status(user: dict = Depends(get_current_user)):
        tid = await _tenant_id(user)
        feats = await _tenant_features(tid, user)
        doc = await _get_integration(tid)
        connected = bool(doc and (doc.get("meta_user") or {}).get("long_lived_user_access_token"))
        return {
            "features": {
                "meta_pages": bool(feats.get("meta_pages")),
                "meta_messenger": bool(feats.get("meta_messenger")),
                "meta_ads": bool(feats.get("meta_ads")),
            },
            "connected": connected,
            "user_name": (doc or {}).get("meta_user", {}).get("name") if connected else None,
            "expires_at": (doc or {}).get("meta_user", {}).get("expires_at") if connected else None,
            "pages": [{"page_id": p["page_id"], "name": p.get("name"), "category": p.get("category"), "subscribed_messenger": p.get("subscribed_messenger", False)} for p in (doc or {}).get("pages") or []],
            "ads_accounts": (doc or {}).get("ads_accounts") or [],
            "connected_at": (doc or {}).get("connected_at"),
        }

    @api.post("/me/meta/disconnect", tags=["Portail Client — Meta"])
    async def meta_disconnect(user: dict = Depends(get_current_user)):
        tid = await _tenant_id(user)
        await db.meta_integrations.delete_one({"tenant_id": tid})
        return {"ok": True}

    # =========================================================================
    # Pages module
    # =========================================================================

    @api.get("/me/meta/pages", tags=["Portail Client — Meta"])
    async def list_pages(user: dict = Depends(get_current_user)):
        tid = await _tenant_id(user)
        feats = await _tenant_features(tid, user)
        _require_feature(feats, "meta_pages")
        doc = await _get_integration(tid)
        return {"pages": (doc or {}).get("pages") or []}

    @api.get("/me/meta/pages/{page_id}/posts", tags=["Portail Client — Meta"])
    async def page_posts(page_id: str, limit: int = 10, user: dict = Depends(get_current_user)):
        tid = await _tenant_id(user)
        feats = await _tenant_features(tid, user)
        _require_feature(feats, "meta_pages")
        token = await _get_page_token(tid, page_id)
        return await _graph_get(f"{page_id}/feed", {
            "access_token": token, "limit": limit,
            "fields": "id,message,created_time,permalink_url,is_published,reactions.summary(true),comments.summary(true)",
        })

    @api.post("/me/meta/pages/{page_id}/posts", tags=["Portail Client — Meta"])
    async def create_post(page_id: str, payload: CreatePostPayload, user: dict = Depends(get_current_user)):
        tid = await _tenant_id(user)
        feats = await _tenant_features(tid, user)
        _require_feature(feats, "meta_pages")
        token = await _get_page_token(tid, page_id)
        data = {"message": payload.message, "published": "true" if payload.published else "false"}
        if payload.link:
            data["link"] = payload.link
        return await _graph_post(f"{page_id}/feed", {"access_token": token}, data=data)

    @api.post("/me/meta/pages/{page_id}/photos", tags=["Portail Client — Meta"])
    async def upload_photo(page_id: str, payload: UploadPhotoPayload, user: dict = Depends(get_current_user)):
        tid = await _tenant_id(user)
        feats = await _tenant_features(tid, user)
        _require_feature(feats, "meta_pages")
        token = await _get_page_token(tid, page_id)
        data = {"url": payload.image_url, "published": "true" if payload.published else "false"}
        if payload.caption:
            data["caption"] = payload.caption
        return await _graph_post(f"{page_id}/photos", {"access_token": token}, data=data)

    @api.get("/me/meta/pages/{page_id}/posts/{post_id}/comments", tags=["Portail Client — Meta"])
    async def post_comments(page_id: str, post_id: str, limit: int = 25, user: dict = Depends(get_current_user)):
        tid = await _tenant_id(user)
        feats = await _tenant_features(tid, user)
        _require_feature(feats, "meta_pages")
        token = await _get_page_token(tid, page_id)
        return await _graph_get(f"{post_id}/comments", {
            "access_token": token, "limit": limit,
            "fields": "id,message,from,created_time,like_count,comment_count",
        })

    @api.post("/me/meta/pages/{page_id}/comments/{comment_id}/reply", tags=["Portail Client — Meta"])
    async def reply_comment(page_id: str, comment_id: str, payload: CommentReplyPayload, user: dict = Depends(get_current_user)):
        tid = await _tenant_id(user)
        feats = await _tenant_features(tid, user)
        _require_feature(feats, "meta_pages")
        token = await _get_page_token(tid, page_id)
        return await _graph_post(f"{comment_id}/comments", {"access_token": token}, data={"message": payload.message})

    # =========================================================================
    # Messenger module
    # =========================================================================

    @api.get("/me/meta/messenger/conversations", tags=["Portail Client — Meta"])
    async def messenger_conversations(page_id: str, limit: int = 20, user: dict = Depends(get_current_user)):
        tid = await _tenant_id(user)
        feats = await _tenant_features(tid, user)
        _require_feature(feats, "meta_messenger")
        token = await _get_page_token(tid, page_id)
        await _reabonner_pages_si_besoin(tid)
        rep = await _graph_get(f"{page_id}/conversations", {
            "access_token": token, "limit": limit,
            "fields": "id,updated_time,message_count,unread_count,participants,"
                      "messages.limit(5){id,from,to,message,created_time}",
        })
        # Lot 531 — accusés de distribution / lecture connus pour chaque interlocuteur (reçus par le webhook)
        for conv in rep.get("data") or []:
            autre = next((p for p in (conv.get("participants") or {}).get("data") or [] if p.get("id") != page_id), None)
            acc = await db.meta_messenger_accuses.find_one(
                {"tenant_id": tid, "page_id": page_id, "psid": (autre or {}).get("id")},
                {"_id": 0, "livre_jusqu": 1, "lu_jusqu": 1}) if autre else None
            conv["accuses"] = acc or {}
        return rep

    async def _reabonner_pages_si_besoin(tid: str) -> None:
        """Lot 531 — Les Pages connectées avant ce lot ne recevaient pas les accusés : nouvel abonnement, une fois."""
        doc = await _get_integration(tid)
        if not doc or doc.get("abonnement_pages") == CHAMPS_ABONNEMENT_PAGE:
            return
        for page in doc.get("pages") or []:
            if not page.get("page_access_token"):
                continue
            try:
                await _graph_post(f"{page['page_id']}/subscribed_apps",
                                  {"access_token": page["page_access_token"], "subscribed_fields": CHAMPS_ABONNEMENT_PAGE})
            except HTTPException:
                pass                                   # erreur déjà journalisée ; les autres Pages continuent
        await db.meta_integrations.update_one({"tenant_id": tid}, {"$set": {"abonnement_pages": CHAMPS_ABONNEMENT_PAGE}})

    @api.get("/me/meta/messenger/conversations/{conversation_id}/messages", tags=["Portail Client — Meta"])
    async def messenger_messages(conversation_id: str, page_id: str, limit: int = 30,
                                 user: dict = Depends(get_current_user)):
        """Lot 530 — Messages d'une conversation Messenger (les plus récents d'abord), pour y répondre."""
        tid = await _tenant_id(user)
        feats = await _tenant_features(tid, user)
        _require_feature(feats, "meta_messenger")
        token = await _get_page_token(tid, page_id)
        return await _graph_get(f"{conversation_id}/messages", {
            "access_token": token, "limit": max(1, min(limit, 100)),
            "fields": "id,message,from,to,created_time,attachments{mime_type,name,image_data{url}}",
        })

    @api.post("/me/meta/messenger/send", tags=["Portail Client — Meta"])
    async def messenger_send(payload: MessengerSendPayload, user: dict = Depends(get_current_user)):
        tid = await _tenant_id(user)
        feats = await _tenant_features(tid, user)
        _require_feature(feats, "meta_messenger")
        token = await _get_page_token(tid, payload.page_id)
        body: Dict[str, Any] = {
            "recipient": {"id": payload.recipient_id},
            "message": {"text": payload.text},
            "messaging_type": "RESPONSE",
        }
        if payload.quick_replies:
            body["message"]["quick_replies"] = payload.quick_replies
        return await _graph_post(f"{payload.page_id}/messages", {"access_token": token}, json_body=body)

    # =========================================================================
    # Ads module
    # =========================================================================

    @api.get("/me/meta/ads/accounts", tags=["Portail Client — Meta"])
    async def ads_accounts(user: dict = Depends(get_current_user)):
        tid = await _tenant_id(user)
        feats = await _tenant_features(tid, user)
        _require_feature(feats, "meta_ads")
        doc = await _get_integration(tid)
        return {"accounts": (doc or {}).get("ads_accounts") or []}

    @api.get("/me/meta/ads/accounts/{ad_account_id}/insights", tags=["Portail Client — Meta"])
    async def ads_insights(ad_account_id: str, date_preset: str = "last_7d", user: dict = Depends(get_current_user)):
        tid = await _tenant_id(user)
        feats = await _tenant_features(tid, user)
        _require_feature(feats, "meta_ads")
        token = await _get_user_token(tid)
        return await _graph_get(f"{ad_account_id}/insights", {
            "access_token": token, "fields": "impressions,clicks,spend,reach,ctr,cpc",
            "date_preset": date_preset,
        })

    @api.post("/me/meta/ads/campaigns", tags=["Portail Client — Meta"])
    async def ads_create_campaign(payload: CampaignCreatePayload, user: dict = Depends(get_current_user)):
        tid = await _tenant_id(user)
        feats = await _tenant_features(tid, user)
        _require_feature(feats, "meta_ads")
        token = await _get_user_token(tid)
        return await _graph_post(payload.ad_account_id + "/campaigns", {"access_token": token}, data={
            "name": payload.name, "objective": payload.objective, "status": payload.status,
            "special_ad_categories": json.dumps(payload.special_ad_categories),
            # Lot 530 — budget défini au niveau de chaque ensemble de publicités (exigé par l'API récente)
            "is_adset_budget_sharing_enabled": "false",
        })

    @api.post("/me/meta/ads/campaigns/{campaign_id}/status", tags=["Portail Client — Meta"])
    async def ads_set_status(campaign_id: str, payload: CampaignStatusPayload, user: dict = Depends(get_current_user)):
        tid = await _tenant_id(user)
        feats = await _tenant_features(tid, user)
        _require_feature(feats, "meta_ads")
        token = await _get_user_token(tid)
        return await _graph_post(campaign_id, {"access_token": token}, data={"status": payload.status})

    # -------------------------------------------------------------------------
    # Lot 530 — Compte publicitaire : solde, dépenses, incidents de paiement (montants aussi en FCFA)
    # -------------------------------------------------------------------------
    async def _taux_fcfa() -> Dict[str, float]:
        """Taux de conversion en FCFA de la rubrique « Services à renouveler » (EUR fixe, USD saisi)."""
        from routes.services_renouveler import DOC_ID, normaliser_taux
        doc = await db.settings.find_one({"_id": DOC_ID}, {"_id": 0, "taux": 1}) or {}
        return normaliser_taux(doc.get("taux"))

    @api.get("/me/meta/ads/accounts/{ad_account_id}/resume", tags=["Portail Client — Meta"])
    async def ads_resume_compte(ad_account_id: str, user: dict = Depends(get_current_user)):
        from meta_ads_outils import resume_compte
        tid = await _tenant_id(user)
        feats = await _tenant_features(tid, user)
        _require_feature(feats, "meta_ads")
        token = await _get_user_token(tid)
        brut = await _graph_get(ad_account_id, {
            "access_token": token,
            "fields": "id,name,currency,account_status,disable_reason,balance,amount_spent,spend_cap,is_prepay_account",
        })
        # Moyen de paiement : champ soumis à une permission plus large ; son absence n'est pas bloquante
        try:
            fin = await _graph_get(ad_account_id, {"access_token": token, "fields": "funding_source_details"})
            brut["funding_source_details"] = fin.get("funding_source_details")
        except HTTPException:
            pass
        # Lot 534 — droits du compte connecté (user_tasks) et entreprise propriétaire ; absents = non bloquant
        try:
            droits = await _graph_get(ad_account_id, {"access_token": token, "fields": "user_tasks,business{id,name}"})
            brut["user_tasks"] = droits.get("user_tasks")
            brut["business"] = droits.get("business")
        except HTTPException:
            pass
        return resume_compte(brut, await _taux_fcfa())

    _CHAMPS_STATS = "spend,impressions,clicks,reach,ctr,cpc"

    @api.get("/me/meta/ads/accounts/{ad_account_id}/campaigns", tags=["Portail Client — Meta"])
    async def ads_campagnes(ad_account_id: str, date_preset: str = "last_30d", user: dict = Depends(get_current_user)):
        """Lot 530 — Campagnes du compte avec leurs statistiques sur la période."""
        tid = await _tenant_id(user)
        feats = await _tenant_features(tid, user)
        _require_feature(feats, "meta_ads")
        token = await _get_user_token(tid)
        params = {
            "access_token": token, "limit": 100,
            "fields": f"id,name,objective,status,effective_status,daily_budget,lifetime_budget,created_time,stop_time,"
                      f"insights.date_preset({date_preset}){{{_CHAMPS_STATS}}}",
        }
        # Lot 533 — toutes les campagnes (pages de 100 suivies jusqu'à MAX_CAMPAGNES), pour que la recherche
        # par numéro ou par nom porte sur l'ensemble du compte et pas seulement sur les 50 premières.
        campagnes: List[Dict[str, Any]] = []
        while True:
            rep = await _graph_get(f"{ad_account_id}/campaigns", params)
            campagnes.extend(rep.get("data") or [])
            suivant = ((rep.get("paging") or {}).get("cursors") or {}).get("after")
            if not suivant or not (rep.get("paging") or {}).get("next") or len(campagnes) >= MAX_CAMPAGNES:
                break
            params = {**params, "after": suivant}
        return {"data": campagnes[:MAX_CAMPAGNES], "tronque": len(campagnes) >= MAX_CAMPAGNES}

    @api.get("/me/meta/ads/campaigns/{campaign_id}/adsets", tags=["Portail Client — Meta"])
    async def ads_ensembles(campaign_id: str, date_preset: str = "last_30d", user: dict = Depends(get_current_user)):
        """Lot 530 — Ensembles de publicités d'une campagne, avec statistiques."""
        tid = await _tenant_id(user)
        feats = await _tenant_features(tid, user)
        _require_feature(feats, "meta_ads")
        token = await _get_user_token(tid)
        return await _graph_get(f"{campaign_id}/adsets", {
            "access_token": token, "limit": 50,
            "fields": f"id,name,status,effective_status,daily_budget,optimization_goal,start_time,end_time,"
                      f"insights.date_preset({date_preset}){{{_CHAMPS_STATS}}}",
        })

    @api.get("/me/meta/ads/adsets/{adset_id}/ads", tags=["Portail Client — Meta"])
    async def ads_publicites(adset_id: str, date_preset: str = "last_30d", user: dict = Depends(get_current_user)):
        """Lot 530 — Publicités d'un ensemble, avec statistiques."""
        tid = await _tenant_id(user)
        feats = await _tenant_features(tid, user)
        _require_feature(feats, "meta_ads")
        token = await _get_user_token(tid)
        return await _graph_get(f"{adset_id}/ads", {
            "access_token": token, "limit": 50,
            "fields": f"id,name,status,effective_status,created_time,"
                      f"insights.date_preset({date_preset}){{{_CHAMPS_STATS}}}",
        })

    @api.post("/me/meta/ads/adsets", tags=["Portail Client — Meta"])
    async def ads_creer_ensemble(payload: AdSetCreatePayload, user: dict = Depends(get_current_user)):
        """Lot 530 — Ensemble de publicités : budget quotidien, pays, âges, dates (créé en pause par défaut)."""
        from meta_ads_outils import OPTIMISATION_PAR_OBJECTIF, en_unites_meta
        tid = await _tenant_id(user)
        feats = await _tenant_features(tid, user)
        _require_feature(feats, "meta_ads")
        token = await _get_user_token(tid)
        if payload.age_min > payload.age_max:
            raise HTTPException(status_code=400, detail="L'âge minimum dépasse l'âge maximum.")
        pays = [c.strip().upper() for c in payload.countries if c and c.strip()][:25] or ["BF"]
        ciblage = {"geo_locations": {"countries": pays}, "age_min": payload.age_min, "age_max": payload.age_max,
                   "targeting_automation": {"advantage_audience": 0}}
        donnees: Dict[str, Any] = {
            "name": payload.name, "campaign_id": payload.campaign_id, "status": payload.status,
            "daily_budget": str(en_unites_meta(payload.daily_budget, payload.currency)),
            "billing_event": "IMPRESSIONS", "bid_strategy": "LOWEST_COST_WITHOUT_CAP",
            "optimization_goal": OPTIMISATION_PAR_OBJECTIF.get(payload.objective, "LINK_CLICKS"),
            "targeting": json.dumps(ciblage),
        }
        if payload.start_time:
            donnees["start_time"] = payload.start_time
        if payload.end_time:
            donnees["end_time"] = payload.end_time
        return await _graph_post(f"{payload.ad_account_id}/adsets", {"access_token": token}, data=donnees)

    @api.post("/me/meta/ads/ads", tags=["Portail Client — Meta"])
    async def ads_creer_publicite(payload: AdCreatePayload, user: dict = Depends(get_current_user)):
        """Lot 530 — Publicité : création du visuel (texte, lien, image, bouton) puis de la pub (en pause par défaut)."""
        tid = await _tenant_id(user)
        feats = await _tenant_features(tid, user)
        _require_feature(feats, "meta_ads")
        token = await _get_user_token(tid)
        lien: Dict[str, Any] = {"message": payload.message, "link": payload.link,
                                "call_to_action": {"type": payload.call_to_action, "value": {"link": payload.link}}}
        if payload.image_url:
            lien["picture"] = payload.image_url
        visuel = await _graph_post(f"{payload.ad_account_id}/adcreatives", {"access_token": token}, data={
            "name": f"{payload.name} — visuel",
            "object_story_spec": json.dumps({"page_id": payload.page_id, "link_data": lien}),
        })
        pub = await _graph_post(f"{payload.ad_account_id}/ads", {"access_token": token}, data={
            "name": payload.name, "adset_id": payload.adset_id, "status": payload.status,
            "creative": json.dumps({"creative_id": visuel.get("id")}),
        })
        return {"id": pub.get("id"), "creative_id": visuel.get("id")}

    @api.post("/me/meta/ads/objets/{object_id}/status", tags=["Portail Client — Meta"])
    async def ads_statut_objet(object_id: str, payload: CampaignStatusPayload, user: dict = Depends(get_current_user)):
        """Lot 530 — Activer / mettre en pause une campagne, un ensemble ou une publicité."""
        tid = await _tenant_id(user)
        feats = await _tenant_features(tid, user)
        _require_feature(feats, "meta_ads")
        token = await _get_user_token(tid)
        try:
            return await _graph_post(object_id, {"access_token": token}, data={"status": payload.status})
        except HTTPException as exc:
            raise HTTPException(status_code=exc.status_code, detail=await _expliquer_refus(object_id, token, exc.detail))

    async def _expliquer_refus(object_id: str, token: str, detail: Any) -> str:
        """Lot 534 — Refus de Facebook : on lit l'objet (boost ?) et le compte (droits, incident) pour dire la VRAIE cause."""
        from meta_ads_outils import diagnostic_modification
        objet: Dict[str, Any] = {}
        compte: Dict[str, Any] = {}
        try:
            objet = await _graph_get(object_id, {"access_token": token, "fields": "name,account_id"})
            try:                                     # champ propre aux campagnes : absent pour un ensemble ou une pub
                objet.update(await _graph_get(object_id, {"access_token": token, "fields": "boosted_object_id"}))
            except HTTPException:
                pass
            if objet.get("account_id"):
                compte = await _graph_get(f"act_{objet['account_id']}", {
                    "access_token": token, "fields": "name,account_status,disable_reason,user_tasks"})
        except HTTPException:
            pass                                     # diagnostic impossible : on garde le message de Facebook seul
        causes = diagnostic_modification(objet, compte)
        if not causes:
            return str(detail)
        return str(detail) + " — Diagnostic SAWALI : " + " ".join(causes)

    @api.post("/me/meta/ads/objets/statut-groupe", tags=["Portail Client — Meta"])
    async def ads_statut_groupe(payload: StatutGroupePayload, user: dict = Depends(get_current_user)):
        """Lot 532 — Même chose que /objets/{id}/status pour une sélection : chaque objet est traité à part,
        les refus de Facebook (ex. campagne boostée) sont renvoyés un par un sans bloquer les autres."""
        tid = await _tenant_id(user)
        feats = await _tenant_features(tid, user)
        _require_feature(feats, "meta_ads")
        token = await _get_user_token(tid)
        reussis: List[str] = []
        erreurs: List[Dict[str, str]] = []
        for object_id in payload.ids:
            try:
                await _graph_post(object_id, {"access_token": token}, data={"status": payload.status})
                reussis.append(object_id)
            except HTTPException as exc:                 # refus de Facebook : on note (avec diagnostic) et on continue
                erreurs.append({"id": object_id, "detail": await _expliquer_refus(object_id, token, exc.detail)})
        _COMPTEURS_CACHE.pop(tid, None)                  # la bulle Ads sera recalculée
        return {"reussis": reussis, "erreurs": erreurs}

    # =========================================================================
    # Lot 532 — Bulles de la barre latérale (Pages, Messenger, Ads)
    # =========================================================================

    async def _graph_silencieux(path: str, params: Dict[str, Any]) -> Dict[str, Any]:
        """Appel Graph pour un compteur : une erreur (déjà journalisée) donne une réponse vide, jamais une 502."""
        try:
            return await _graph_get(path, params)
        except HTTPException:
            return {}

    async def _calculer_compteurs(tid: str, feats: Dict[str, bool]) -> Dict[str, int]:
        doc = await _get_integration(tid)
        if not doc:                                      # Facebook non connecté : aucune bulle
            return resume_compteurs()
        pages = [p for p in doc.get("pages") or [] if p.get("page_access_token")]
        vus = doc.get("vus") or {}
        # Onglet Pages jamais ouvert : on compte les 7 derniers jours (pas tout l'historique)
        depuis_pages = _date_meta(vus.get("pages")) or (datetime.now(timezone.utc) - timedelta(days=7))

        async def nb_pages() -> int:
            if not feats.get("meta_pages"):
                return 0
            reps = await asyncio.gather(*[_graph_silencieux(f"{p['page_id']}/feed", {
                "access_token": p["page_access_token"], "limit": 10,
                "fields": "comments.limit(50){created_time,from}"}) for p in pages])
            return sum(compter_nouveaux_commentaires(r, p["page_id"], depuis_pages) for r, p in zip(reps, pages))

        async def nb_messenger() -> int:
            if not feats.get("meta_messenger"):
                return 0
            reps = await asyncio.gather(*[_graph_silencieux(f"{p['page_id']}/conversations", {
                "access_token": p["page_access_token"], "limit": 50, "fields": "unread_count"}) for p in pages])
            return sum(compter_conversations_non_lues(r) for r in reps)

        async def nb_ads() -> int:
            jeton = (doc.get("meta_user") or {}).get("long_lived_user_access_token")
            if not feats.get("meta_ads") or not jeton:
                return 0
            comptes = (await _graph_silencieux("me/adaccounts", {
                "access_token": jeton, "limit": 100, "fields": "id,account_status"})).get("data") or []
            actifs = [c for c in comptes if int(c.get("account_status") or 0) == 1]
            reps = await asyncio.gather(*[_graph_silencieux(f"{c['id']}/campaigns", {
                "access_token": jeton, "limit": 50, "fields": "id",
                "effective_status": json.dumps(["WITH_ISSUES"])}) for c in actifs])
            return comptes_en_incident(comptes) + sum(len(r.get("data") or []) for r in reps)

        p, m, a = await asyncio.gather(nb_pages(), nb_messenger(), nb_ads())
        return resume_compteurs(pages=p, messenger=m, ads=a)

    @api.get("/me/meta/compteurs", tags=["Portail Client — Meta"])
    async def meta_compteurs(user: dict = Depends(get_current_user)):
        """Lot 532 — Les trois bulles du lien Meta de la barre latérale. Résultat gardé 2 minutes par client
        (la barre se rafraîchit toutes les 90 s : Facebook n'est pas interrogé à chaque fois)."""
        tid = await _tenant_id(user)
        feats = await _tenant_features(tid, user)
        en_cache = _COMPTEURS_CACHE.get(tid)
        if en_cache and time.time() - en_cache[0] < DUREE_CACHE_COMPTEURS:
            return en_cache[1]
        resultat = await _calculer_compteurs(tid, feats)
        _COMPTEURS_CACHE[tid] = (time.time(), resultat)
        return resultat

    @api.post("/me/meta/compteurs/vu", tags=["Portail Client — Meta"])
    async def meta_compteurs_vu(payload: MetaVuPayload, user: dict = Depends(get_current_user)):
        """Lot 532 — L'onglet Pages a été ouvert : les commentaires déjà présents ne sont plus « nouveaux »."""
        tid = await _tenant_id(user)
        await db.meta_integrations.update_one(
            {"tenant_id": tid}, {"$set": {f"vus.{payload.module}": datetime.now(timezone.utc).isoformat()}})
        _COMPTEURS_CACHE.pop(tid, None)
        return {"ok": True}

    @api.post("/me/meta/messenger/vu", tags=["Portail Client — Meta"])
    async def messenger_vu(payload: MessengerVuPayload, user: dict = Depends(get_current_user)):
        """Lot 532 — Conversation ouverte : « vu » envoyé à Facebook (sender_action mark_seen), ce qui remet à
        zéro ses messages reçus non lus. Un refus de Facebook n'est pas bloquant (simple affichage)."""
        tid = await _tenant_id(user)
        feats = await _tenant_features(tid, user)
        _require_feature(feats, "meta_messenger")
        token = await _get_page_token(tid, payload.page_id)
        try:
            await _graph_post(f"{payload.page_id}/messages", {"access_token": token},
                              json_body={"recipient": {"id": payload.psid}, "sender_action": "mark_seen"})
            ok = True
        except HTTPException:
            ok = False
        _COMPTEURS_CACHE.pop(tid, None)
        return {"ok": ok}

    # =========================================================================
    # Webhook (public, verified via HMAC)
    # =========================================================================

    @api.get("/meta/webhook", tags=["Meta Webhook"])
    async def meta_webhook_verify(
        hub_mode: str = Query(None, alias="hub.mode"),
        hub_challenge: str = Query(None, alias="hub.challenge"),
        hub_verify_token: str = Query(None, alias="hub.verify_token"),
    ):
        """Iter38r-fix3 — Accepts either `meta_webhook_verify_token`
        (Messenger/Pages/Ads) OR `wa_verify_token` (WhatsApp Cloud) so the
        same URL can be used for both subscriptions in a single Meta App."""
        ms = await _get_meta_settings()
        s_global = await db.settings.find_one({"_id": "global"}) or {}
        wa_token = (s_global.get("wa_verify_token") or "").strip()
        meta_token = (ms.get("meta_webhook_verify_token") or "").strip()
        if hub_mode == "subscribe" and hub_verify_token and (
            (meta_token and hub_verify_token == meta_token)
            or (wa_token and hub_verify_token == wa_token)
        ):
            return PlainTextResponse(content=hub_challenge or "")
        raise HTTPException(status_code=403, detail="Verification failed")

    @api.post("/meta/webhook", tags=["Meta Webhook"])
    async def meta_webhook_receive(request: Request):
        """Iter38r-fix3 — Detects WhatsApp Cloud payloads
        (`object='whatsapp_business_account'`) and forwards them to the
        existing WhatsApp webhook handler. Pure Messenger/Pages payloads
        keep the HMAC-verified flow."""
        ms = await _get_meta_settings()
        body_bytes = await request.body()
        # Pre-parse to detect object type before deciding signature policy
        try:
            payload = json.loads(body_bytes)
        except Exception:
            payload = {}
        if (payload.get("object") or "").lower() == "whatsapp_business_account":
            # Delegate to the WhatsApp Cloud handler. We import lazily to avoid
            # a circular dependency between server.py and routes/meta.py.
            try:
                # Lot 72 — même accusé de réception immédiat que /whatsapp/webhook (traitement en arrière-plan)
                from server import traiter_webhook_wa_en_arriere_plan as whatsapp_webhook_incoming  # type: ignore
            except Exception:
                whatsapp_webhook_incoming = None  # noqa: N816
            if whatsapp_webhook_incoming is not None:
                # The handler reads request.body() — body is already consumed,
                # so we need to inject the bytes back. Wrap the request in a
                # minimal proxy that returns our cached bytes.
                async def _body():
                    return body_bytes
                request._body = body_bytes  # Starlette caches body internally
                return await whatsapp_webhook_incoming(request)
            return JSONResponse({"received": False, "reason": "wa_handler_missing"}, status_code=200)
        # Non-WhatsApp (Messenger / Pages / Ads / Instagram) — keep HMAC check
        signature = request.headers.get("X-Hub-Signature-256", "")
        if not ms["meta_app_secret"]:
            return JSONResponse({"received": False, "reason": "no_secret_configured"}, status_code=200)
        expected = "sha256=" + hmac.new(ms["meta_app_secret"].encode(), body_bytes, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, signature):
            return JSONResponse({"received": False, "reason": "bad_signature"}, status_code=200)
        # Iterate entries, route to tenant by page_id, persist message
        for entry in payload.get("entry", []):
            page_id = entry.get("id")
            tenant = await db.meta_integrations.find_one({"pages.page_id": page_id}, {"_id": 0, "tenant_id": 1})
            if not tenant:
                continue
            tid = tenant["tenant_id"]
            for event in entry.get("messaging", []) or []:
                accuse = accuses_depuis_evenement(event)   # lot 531 : distribution / lecture
                if accuse:
                    await db.meta_messenger_accuses.update_one(
                        {"tenant_id": tid, "page_id": page_id, "psid": accuse["psid"]},
                        {"$max": {accuse["champ"]: accuse["filigrane"]},
                         "$setOnInsert": {"tenant_id": tid, "page_id": page_id, "psid": accuse["psid"]}},
                        upsert=True)
                    continue
                sender = (event.get("sender") or {}).get("id")
                recipient = (event.get("recipient") or {}).get("id")
                msg = event.get("message") or {}
                text = msg.get("text") or ""
                doc = {
                    "id": secrets.token_urlsafe(12), "tenant_id": tid, "page_id": page_id,
                    "sender_id": sender, "recipient_id": recipient,
                    "text": text, "timestamp_ms": event.get("timestamp"),
                    "raw": event,
                    "created_at": datetime.now(timezone.utc).isoformat(),
                }
                await db.meta_messenger_messages.insert_one(doc)
            for event in entry.get("changes", []) or []:
                doc = {
                    "id": secrets.token_urlsafe(12), "tenant_id": tid, "page_id": page_id,
                    "field": event.get("field"), "value": event.get("value"),
                    "created_at": datetime.now(timezone.utc).isoformat(),
                }
                await db.meta_webhook_events.insert_one(doc)
        return JSONResponse({"received": True}, status_code=200)
