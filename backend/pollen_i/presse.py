"""Actualités de Pollen-i : mêmes règles que sur auRor (copie adaptée de mobile-payments-web/backend/routes/presse.py).

Une fois par jour (6 h, heure du Burkina Faso), le serveur lit les médias PRÉDÉFINIS, demande à l'IA de SAWALI un résumé
court en français (article en anglais : « traduit ») et cherche l'illustration de chaque article. Le téléphone lit les flux
lui-même et pose ces résumés sur les articles correspondants : sans le serveur, les actualités restent lisibles.
Le passage est lancé EN ARRIÈRE-PLAN par la première lecture du jour (le serveur gratuit dort la nuit).
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import html as html_lib
import ipaddress
import json
import logging
import os
import re
import socket
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from html.parser import HTMLParser
from typing import Any, Dict, List, Optional
from urllib.parse import urldefrag, urljoin, urlparse

import httpx
from fastapi import FastAPI

logger = logging.getLogger("polleni.presse")

HEURE_PASSAGE = "06:00"
ARTICLES_PAR_MEDIA = 6
TEXTE_MAX = 2500
PAGE_MAX_OCTETS = 1_500_000
DELAI_PAGE = 15.0
AGENT = "Mozilla/5.0 (compatible; PolleniRevuePresse/1.0)"
_transport: Optional[httpx.AsyncBaseTransport] = None       # remplacé par les tests
_controle_hote = True                                        # désactivé par les tests


def hote_public(hote: str) -> bool:
    """Vrai si TOUTES les adresses de l'hôte sont publiques (refuse localhost, réseaux privés, adresses locales : protection contre
    l'accès au réseau interne du serveur par une adresse saisie ou trouvée dans une page)."""
    if not _controle_hote:
        return True
    try:
        adresses = {i[4][0] for i in socket.getaddrinfo(hote, None)}
    except OSError:
        return False
    try:
        return bool(adresses) and all(ipaddress.ip_address(a).is_global for a in adresses)
    except ValueError:
        return False


def adresse_valide(url: str) -> bool:
    p = urlparse(url or "")
    return p.scheme in ("http", "https") and bool(p.hostname) and not p.username and (p.port in (None, 80, 443))


def meme_site(a: str, b: str) -> bool:
    """Même site (www. ignoré) : un lien vers un autre domaine n'est pas un article du média."""
    h = lambda u: (urlparse(u).hostname or "").lower().removeprefix("www.")  # noqa: E731
    return h(a) == h(b) and bool(h(a))


class _Liens(HTMLParser):
    """Récupère les liens (adresse, texte visible) d'une page, hors menus (nav, en-tête, pied de page, colonne latérale)."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.liens: List[tuple] = []
        self._href: Optional[str] = None
        self._texte: List[str] = []
        self._menu = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("nav", "header", "footer", "aside"):
            self._menu += 1
        elif tag == "a" and not self._menu:
            self._href, self._texte = dict(attrs).get("href"), []

    def handle_data(self, data):
        if self._href is not None:
            self._texte.append(data)

    def handle_endtag(self, tag):
        if tag in ("nav", "header", "footer", "aside"):
            self._menu = max(0, self._menu - 1)
        elif tag == "a" and self._href is not None:
            self.liens.append((self._href, re.sub(r"\s+", " ", "".join(self._texte)).strip()))
            self._href = None


def extraire_articles(html: str, base: str, maxi: int = ARTICLES_PAR_MEDIA) -> List[Dict[str, str]]:
    """Titres d'articles d'une page d'accueil : liens du même site dont le texte ressemble à un titre (25 caractères au moins),
    sans doublon, dans l'ordre de la page."""
    p = _Liens()
    try:
        p.feed(html)
    except Exception:  # noqa: BLE001 — page mal formée : on garde ce qui a été lu
        pass
    vus, out = set(), []
    for href, texte in p.liens:
        if not href or href.startswith(("#", "mailto:", "tel:", "javascript:")):
            continue
        url = urldefrag(urljoin(base, href))[0]
        chemin = urlparse(url).path.strip("/")
        if len(texte) < 25 or not chemin or url in vus or url.rstrip("/") == base.rstrip("/") or not adresse_valide(url) or not meme_site(url, base):
            continue
        vus.add(url)
        out.append({"lien": url, "titre": texte[:300]})
        if len(out) >= maxi:
            break
    return out


class _Texte(HTMLParser):
    """Texte des paragraphes <p> d'une page (scripts, styles et menus ignorés)."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.paragraphes: List[str] = []
        self._dans_p = 0
        self._ignore = 0
        self._cour: List[str] = []

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "nav", "footer", "header", "aside", "form"):
            self._ignore += 1
        elif tag == "p" and not self._ignore:
            self._dans_p, self._cour = 1, []

    def handle_endtag(self, tag):
        if tag in ("script", "style", "nav", "footer", "header", "aside", "form"):
            self._ignore = max(0, self._ignore - 1)
        elif tag == "p" and self._dans_p:
            t = re.sub(r"\s+", " ", "".join(self._cour)).strip()
            if len(t) >= 40:
                self.paragraphes.append(t)
            self._dans_p = 0

    def handle_data(self, data):
        if self._dans_p and not self._ignore:
            self._cour.append(data)


def extraire_texte(html: str, maxi: int = TEXTE_MAX) -> str:
    p = _Texte()
    try:
        p.feed(html)
    except Exception:  # noqa: BLE001
        pass
    return " ".join(p.paragraphes)[:maxi]


EXT_VIDEO = (".mp4", ".webm", ".mov", ".m4v", ".avi", ".mkv", ".m3u8", ".mpd", ".gif")      # gif exclu : souvent animé


def image_valide(url: str, type_mime: str = "", medium: str = "") -> bool:
    """Adresse d'une PHOTO ou d'un DESSIN (jamais d'une vidéo) : http(s) uniquement, pas de vidéo ni d'animation, pas trop longue.
    L'image n'est jamais téléchargée ici : seule son adresse est gardée."""
    u = (url or "").strip()
    if not u or len(u) > 600 or not adresse_valide(u):
        return False
    if (type_mime or "").lower().startswith(("video/", "audio/")) or (medium or "").lower() in ("video", "audio"):
        return False
    return not urlparse(u).path.lower().endswith(EXT_VIDEO)


class _Images(HTMLParser):
    """Balises <img> d'un fragment HTML (largeur et hauteur lues pour écarter les pastilles de suivi de 1 pixel)."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.images: List[str] = []

    def handle_starttag(self, tag, attrs):
        if tag != "img":
            return
        a = dict(attrs)
        src = (a.get("src") or a.get("data-src") or "").strip()
        try:
            petit = any(int(re.sub(r"\D", "", a.get(k) or "") or 999) < 50 for k in ("width", "height"))
        except ValueError:
            petit = False
        if src and not petit:
            self.images.append(src)


def images_du_html(fragment: str) -> List[str]:
    p = _Images()
    try:
        p.feed(fragment or "")
    except Exception:  # noqa: BLE001
        pass
    return p.images


def image_og(html: str, base: str) -> str:
    """Image de partage d'une page d'article (balise <meta property="og:image">), ou chaîne vide."""
    for m in re.finditer(r"<meta[^>]+>", html or "", re.I):
        t = m.group(0)
        if re.search(r"""(property|name)\s*=\s*["']?(og:image|twitter:image)""", t, re.I):
            c = re.search(r"""content\s*=\s*["']([^"']+)["']""", t, re.I)
            if c:
                u = urljoin(base, html_lib.unescape(c.group(1)).strip())
                if image_valide(u):
                    return u
    return ""


def image_insuffisante(url: str) -> bool:
    """Vrai si le flux n'a donné AUCUNE image ou seulement une miniature (ex. Lefaso.net : .../cache-vignettes/L150xH101/...).
    Dans ce cas on cherche l'image de partage (og:image) dans la page de l'article."""
    if not url:
        return True
    m = re.search(r"/L(\d+)xH(\d+)/", url)
    if m:
        return int(m.group(1)) < 400  # taille annoncée dans l'adresse : en dessous de 400 px de large = miniature
    return "vignette" in url.lower() and not re.search(r"\d{3,4}x\d{3,4}", url)


def texte_depuis_html(fragment: str, maxi: int = TEXTE_MAX) -> str:
    """Texte brut d'un extrait de flux (HTML parfois échappé deux fois) : balises retirées, espaces réduits."""
    t = html_lib.unescape(fragment or "")
    t = re.sub(r"<[^>]+>", " ", html_lib.unescape(t) if "<" not in t else t)
    return re.sub(r"\s+", " ", t).strip()[:maxi]


def est_un_flux(texte: str) -> bool:
    """Le contenu lu est-il un flux RSS ou Atom (et non une page web) ?"""
    debut = (texte or "")[:800].lower()
    return "<rss" in debut or "<feed" in debut or "<rdf:rdf" in debut or ("<?xml" in debut and ("<channel" in (texte or "")[:3000].lower()))


def _local(tag: Any) -> str:
    return str(tag).rsplit("}", 1)[-1].lower()


def lire_flux(texte: str, maxi: int = ARTICLES_PAR_MEDIA) -> List[Dict[str, str]]:
    """Articles d'un flux RSS / Atom : [{titre, lien, texte, image}]. L'image est l'image jointe (media:content, media:thumbnail,
    enclosure) ou, à défaut, la première image du texte ; jamais une vidéo. ValueError si le flux est illisible."""
    try:
        racine = ET.fromstring(texte.strip().encode("utf-8", errors="replace"))
    except ET.ParseError as exc:
        raise ValueError("flux illisible") from exc
    out: List[Dict[str, str]] = []
    for it in racine.iter():
        if _local(it.tag) not in ("item", "entry"):
            continue
        titre, lien, corps, candidats = "", "", "", []
        for e in it:
            n = _local(e.tag)
            contenu = "".join(e.itertext())
            if n == "title" and not titre:
                titre = texte_depuis_html(contenu, 300)
            elif n == "link" and not lien and e.get("rel") in (None, "alternate"):
                lien = (e.get("href") or contenu).strip()
            elif n in ("encoded", "description", "summary") or (n == "content" and not e.get("url")):
                # Le texte le plus long est gardé (content:encoded en général) ; il sert aussi à trouver une image
                if n == "encoded" or len(html_lib.unescape(contenu)) > len(corps):
                    corps = html_lib.unescape(contenu)
            if n in ("content", "thumbnail") and e.get("url"):
                candidats.append((e.get("url") or "", e.get("type") or "", e.get("medium") or ""))    # media:content / media:thumbnail
            elif n == "enclosure":
                candidats.append((e.get("url") or "", e.get("type") or "", ""))                      # pièce jointe (image ou, à écarter, vidéo)
        image = next((u.strip() for u, t, m in candidats if image_valide(u, t, m)), "")
        if not image:
            image = next((u for u in images_du_html(corps) if image_valide(u)), "")
        if titre and lien and adresse_valide(lien):
            out.append({"titre": titre, "lien": lien, "texte": texte_depuis_html(corps), "image": image})
        if len(out) >= maxi:
            break
    return out


# Mots très courants servant à reconnaître la langue d'un texte (sans bibliothèque externe)
_MOTS_EN = {"the", "and", "of", "to", "in", "is", "for", "with", "that", "on", "you", "your", "are", "this", "it", "how", "why", "what", "from", "can", "be", "as", "at", "by"}
_MOTS_FR = {"le", "la", "les", "des", "du", "de", "et", "un", "une", "est", "pour", "dans", "que", "qui", "sur", "avec", "au", "aux", "en", "se", "ce", "pas", "par", "sont"}


def langue_probable(texte: str) -> str:
    """« en » si le texte est plutôt anglais, sinon « fr » (le français est la valeur par défaut en cas de doute)."""
    mots = re.findall(r"[a-zà-ÿ']+", (texte or "").lower())
    en, fr = sum(1 for m in mots if m in _MOTS_EN), sum(1 for m in mots if m in _MOTS_FR)
    return "en" if en > fr and en >= 2 else "fr"


def resume_de_repli(texte: str) -> str:
    """Sans IA : les deux premières phrases de l'article (300 caractères au plus)."""
    phrases = re.split(r"(?<=[.!?])\s+", texte.strip())
    return " ".join(phrases[:2])[:300].strip()



# ----- Catégories et médias prédéfinis (les mêmes que sur auRor) -----
CATEGORIES_DEFAUT = [
    ("Presse locale", "📰", [
        ("Burkina24", "https://burkina24.com/feed/"), ("Lefaso.net", "https://lefaso.net/spip.php?page=backend"),
        ("Sidwaya", "https://www.sidwaya.info/feed/"), ("Wakat Séra", "https://wakatsera.com/feed/")]),
    ("Tech", "💻", [
        ("Numerama", "https://www.numerama.com/feed/"), ("Frandroid", "https://www.frandroid.com/feed"),
        ("Le Monde Pixels", "https://www.lemonde.fr/pixels/rss_full.xml"), ("Siècle Digital", "https://siecledigital.fr/feed/"),
        ("Clubic", "https://www.clubic.com/feed/news.rss"), ("Journal du Geek", "https://www.journaldugeek.com/feed/")]),
    ("Mode", "👗", [
        ("Vogue France", "https://www.vogue.fr/feed/rss"), ("Le Monde M Mode", "https://www.lemonde.fr/m-mode/rss_full.xml"),
        ("Harper's Bazaar", "https://www.harpersbazaar.com/rss/all.xml/"), ("Who What Wear", "https://www.whowhatwear.com/rss")]),
    ("Coaching personnel", "🧠", [
        ("Psychologies", "https://www.psychologies.com/rss/"), ("Le Monde Psychologie", "https://www.lemonde.fr/psychologie/rss_full.xml"),
        ("Le Monde M perso", "https://www.lemonde.fr/m-perso/rss_full.xml"), ("Tiny Buddha", "https://tinybuddha.com/feed/"),
        ("Lifehack", "https://www.lifehack.org/feed")]),
]

# ----- Collecte -----
async def lire_page(client: httpx.AsyncClient, url: str) -> str:
    """Page HTML (texte) ; chaîne vide si illisible, trop lourde, non HTML ou hôte non public (y compris après redirection)."""
    u = url
    for _ in range(4):                                                     # redirections suivies à la main, chacune contrôlée
        if not adresse_valide(u) or not await asyncio.to_thread(hote_public, urlparse(u).hostname):
            return ""
        async with client.stream("GET", u, headers={"User-Agent": AGENT, "Accept": "text/html"}, follow_redirects=False) as r:
            if r.status_code in (301, 302, 303, 307, 308) and r.headers.get("location"):
                u = urljoin(u, r.headers["location"])
                continue
            ct = r.headers.get("content-type", "html").lower()
            if r.status_code != 200 or not any(k in ct for k in ("html", "xml", "text")):
                return ""
            morceaux, total = [], 0
            async for m in r.aiter_bytes():
                total += len(m)
                if total > PAGE_MAX_OCTETS:
                    break
                morceaux.append(m)
            return b"".join(morceaux).decode(r.encoding or "utf-8", errors="replace")
    return ""


async def collecter(source: Dict[str, Any]) -> List[Dict[str, str]]:
    """Articles d'un média : [{titre, lien, texte, image}].
    - flux RSS / Atom : UNE seule lecture (titres, extraits et images viennent du flux) ;
    - page web : UNE lecture de la page, puis UNE par article (texte + image de partage)."""
    async with httpx.AsyncClient(timeout=DELAI_PAGE, transport=_transport) as client:
        accueil = await lire_page(client, source["url"])
        if est_un_flux(accueil):
            try:
                articles = lire_flux(accueil)
            except ValueError:
                return []
            # Image manquante ou miniature dans le flux (ex. Burkina24, Lefaso.net) : une lecture de la page de l'article pour son image de partage
            sem_flux = asyncio.Semaphore(3)

            async def completer(a):
                if image_insuffisante(a.get("image", "")) and a.get("lien"):
                    async with sem_flux:
                        try:
                            img = image_og(await lire_page(client, a["lien"]), a["lien"])
                            if img:
                                a["image"] = img
                        except Exception:  # noqa: BLE001 — un article illisible garde l'image du flux, ou aucune
                            pass
                return a
            return list(await asyncio.gather(*[completer(a) for a in articles]))
        articles = extraire_articles(accueil, source["url"])
        sem = asyncio.Semaphore(3)

        async def un(a):
            async with sem:
                try:
                    page = await lire_page(client, a["lien"])
                    a["texte"], a["image"] = extraire_texte(page), image_og(page, a["lien"])
                except Exception:  # noqa: BLE001 — un article illisible n'arrête pas le média
                    a["texte"], a["image"] = "", ""
            return a
        return list(await asyncio.gather(*[un(a) for a in articles]))


async def resumer(nom: str, articles: List[Dict[str, str]]) -> Dict[str, str]:
    """Résumés par l'IA de SAWALI ({lien: résumé}) ; vide si indisponible (le début de l'article sert alors de repli)."""
    cle = os.environ.get("LILUVINE_WA_HMAC", "").strip()
    if not cle:
        return {}
    brut = json.dumps({"media": nom, "articles": [{"lien": a["lien"], "titre": a["titre"], "texte": a.get("texte", "")}
                                                  for a in articles]}, ensure_ascii=False)
    ts = str(int(time.time()))
    entetes = {"Content-Type": "application/json", "X-Emetteur": "polleni", "X-Timestamp": ts,
               "X-Signature": hmac.new(cle.encode(), f"{ts}.{brut}".encode(), hashlib.sha256).hexdigest()}
    sawali = os.environ.get("SAWALI_URL", "https://api.sawalismartsystems.com").rstrip("/")
    try:
        async with httpx.AsyncClient(timeout=90, transport=_transport) as client:
            r = await client.post(f"{sawali}/api/presse-plateformes/resumer", content=brut.encode(), headers=entetes)
        r.raise_for_status()
        return {x["lien"]: x["resume"] for x in r.json().get("resumes", []) if x.get("lien") and x.get("resume")}
    except Exception as exc:  # noqa: BLE001
        logger.warning("Résumé indisponible pour %s (%s)", nom, type(exc).__name__)
        return {}


async def passage_media(nom: str, url: str) -> List[Dict[str, Any]]:
    """Articles d'un média : collecte puis résumé. Liste vide si le média est illisible."""
    try:
        brut = await collecter({"url": url})
        ia = await resumer(nom, brut) if brut else {}
    except Exception as exc:  # noqa: BLE001
        logger.warning("Collecte en échec pour %s (%s)", nom, type(exc).__name__)
        return []
    return [{"titre": a["titre"], "lien": a["lien"], "resume": ia.get(a["lien"]) or resume_de_repli(a.get("texte", "")),
             "ia": a["lien"] in ia, "image": a.get("image") or "",
             "traduit": a["lien"] in ia and langue_probable(f"{a['titre']} {a.get('texte', '')}") == "en"} for a in brut]


async def passage() -> Dict[str, Any]:
    """Passage complet : les médias sont lus EN PARALLÈLE, quatre à la fois."""
    medias = [(n, u) for _, _, liste in CATEGORIES_DEFAUT for n, u in liste]
    file = asyncio.Semaphore(4)

    async def un(n, u):
        async with file:
            return await passage_media(n, u)

    lus = await asyncio.gather(*[un(n, u) for n, u in medias])
    return {"maj_le": datetime.now(timezone.utc).isoformat(), "articles": [a for liste in lus for a in liste]}


def est_du(donnees: Optional[Dict[str, Any]], maintenant: datetime) -> bool:
    """Passage dû : aucun passage, ou le dernier date d'avant 6 h aujourd'hui (et il est au moins 6 h)."""
    if not donnees:
        return True
    heure, minute = map(int, HEURE_PASSAGE.split(":"))
    seuil = maintenant.replace(hour=heure, minute=minute, second=0, microsecond=0)
    return maintenant >= seuil and datetime.fromisoformat(donnees["maj_le"]) < seuil


def monter_presse(app: FastAPI, base):
    """Route publique /api/presse : rend le dernier passage et lance le suivant en arrière-plan s'il est dû."""
    etat: Dict[str, Any] = {"tache": None, "essai": float("-inf")}     # -inf : aucun essai (machine juste démarrée comprise)

    async def refaire():
        nouveau = await passage()
        if nouveau["articles"]:                              # tout en échec : on garde le passage précédent
            await (await base()).ecrire_presse(nouveau)

    @app.get("/api/presse")
    async def lire():
        donnees = await (await base()).lire_presse()
        libre = etat["tache"] is None or etat["tache"].done()
        if libre and est_du(donnees, datetime.now(timezone.utc)) and time.monotonic() - etat["essai"] > 1800:
            etat["essai"] = time.monotonic()                 # un essai par demi-heure au plus
            etat["tache"] = asyncio.get_running_loop().create_task(refaire())
        return donnees or {"maj_le": None, "articles": []}
