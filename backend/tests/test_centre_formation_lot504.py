# Lot 504 — centre de formations : logique pure et parcours complet des routes (base MongoDB simulée, stockage en mémoire, aucun réseau).
import asyncio
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("JWT_SECRET", "secret-de-test")

import pytest  # noqa: E402
from fastapi import APIRouter, FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from mongomock_motor import AsyncMongoMockClient  # noqa: E402

import centre_formation as cf  # noqa: E402
import roles_restreints  # noqa: E402
from routes.centre_formation import setup_centre_formation_routes  # noqa: E402


# ---------------------------------------------------------------------------------------------------------------------------
# Logique pure
# ---------------------------------------------------------------------------------------------------------------------------
def test_numero_whatsapp_normalise():
    assert cf.normaliser_whatsapp("+226 70 12 34 56") == "22670123456"
    assert cf.normaliser_whatsapp("0022670123456") == "22670123456"
    assert cf.normaliser_whatsapp("70 12 34 56", "226") == "22670123456"
    assert cf.normaliser_whatsapp("22670123456", "226") == "22670123456"
    # Règle du propriétaire : le « 0 » placé après l'indicatif est CONSERVÉ
    assert cf.normaliser_whatsapp("+226 07 33 23 13") == "22607332313"
    assert cf.normaliser_whatsapp("07 33 23 13", "226") == "22607332313"
    assert cf.normaliser_whatsapp("0707070707", "225") == "2250707070707"
    assert cf.normaliser_whatsapp("12") == "" and cf.normaliser_whatsapp("abc") == ""
    assert "70123456" not in cf.masquer_numero("22670123456")


def test_code_usage_unique_et_limites():
    secret, numero, t0 = "s", "22670123456", 1000.0
    fiche = {"usage": "connexion", "empreinte": cf.empreinte_code(secret, numero, "connexion", "123456"), "expire": t0 + 300, "essais": 0, "envois": [t0]}
    assert "123456" not in str(fiche)                                                   # jamais de code en clair
    assert cf.verifier_code(fiche, secret, numero, "connexion", "123456", t0 + 10) == (True, "")
    assert cf.verifier_code(fiche, secret, numero, "connexion", "000000", t0 + 10)[0] is False
    assert cf.verifier_code(fiche, secret, numero, "inscription", "123456", t0 + 10)[0] is False     # un code ne sert qu'à son usage
    assert cf.verifier_code(fiche, secret, "22670000000", "connexion", "123456", t0 + 10)[0] is False
    assert "expiré" in cf.verifier_code(fiche, secret, numero, "connexion", "123456", t0 + 301)[1]
    assert "Trop d'essais" in cf.verifier_code({**fiche, "essais": 5}, secret, numero, "connexion", "123456", t0 + 10)[1]
    assert cf.code_demandable(fiche, t0 + 30)[0] is False                               # un code par minute
    assert cf.code_demandable(fiche, t0 + 61)[0] is True
    assert cf.code_demandable({"envois": [t0 + 70 * n for n in range(5)]}, t0 + 500)[0] is False     # cinq par heure


def test_jeton_media_lie_au_contenu_et_a_la_duree():
    j = cf.creer_jeton_media("s", "u1", "c1", 1000.0, duree=60)
    assert cf.lire_jeton_media("s", j, "c1", 1010.0) == "u1"
    assert cf.lire_jeton_media("s", j, "c2", 1010.0) is None            # un autre contenu
    assert cf.lire_jeton_media("s", j, "c1", 1061.0) is None            # expiré
    assert cf.lire_jeton_media("autre", j, "c1", 1010.0) is None        # autre secret
    assert cf.lire_jeton_media("s", j[:-2] + "xx", "c1", 1010.0) is None and cf.lire_jeton_media("s", "", "c1", 1010.0) is None


def test_plage_demandee():
    assert cf.plage_demandee("bytes=0-", 1000) == (0, 999)
    assert cf.plage_demandee("bytes=200-299", 1000) == (200, 299)
    assert cf.plage_demandee("bytes=900-5000", 1000) == (900, 999)
    assert cf.plage_demandee("bytes=-100", 1000) == (900, 999)
    assert cf.plage_demandee("bytes=1000-", 1000) is None and cf.plage_demandee(None, 1000) is None and cf.plage_demandee("octets=1-2", 1000) is None


def test_controle_fichier():
    assert cf.controle_fichier("video", "Demo Aizenta.MP4", 1000) == ("mp4", "video/mp4")
    with pytest.raises(ValueError):
        cf.controle_fichier("video", "virus.exe", 1000)
    with pytest.raises(ValueError):
        cf.controle_fichier("image", "photo.png", cf.TAILLE_MAX["image"] + 1)
    with pytest.raises(ValueError):
        cf.controle_fichier("pdf", "vide.pdf", 0)


def test_progression_et_reprise():
    assert cf.progression_validee("video", 30, 100, False) == {"position": 30.0, "duree": 100.0, "termine": False}
    assert cf.progression_validee("video", 95, 100, False)["termine"] is True           # vu à 90 % = terminé
    assert cf.progression_validee("video", 500, 100, False)["position"] == 100.0        # position bornée à la durée
    assert cf.progression_validee("pdf", 3, 0, False, pages=5) == {"position": 3.0, "duree": 5.0, "termine": False}
    assert cf.progression_validee("pdf", 5, 0, False, pages=5)["termine"] is True
    assert cf.progression_validee("texte", 0, 0, False)["termine"] is True
    contenus = [{"id": "a", "type": "video"}, {"id": "b", "type": "video"}, {"id": "c", "type": "pdf"}]
    prog = {"a": {"termine": True, "position": 100, "duree": 100, "vu_le": "2026-11-29T10:00"},
            "b": {"termine": False, "position": 40, "duree": 100, "vu_le": "2026-11-29T11:00"}}
    bilan = cf.avancement_tiroir(contenus, prog)
    assert bilan["termines"] == 1 and bilan["pourcentage"] == 47 and bilan["etat"] == "en cours"
    assert bilan["reprendre"] == "b" and bilan["vu_le"] == "2026-11-29T11:00"           # on reprend le contenu commencé
    assert cf.avancement_tiroir(contenus, {})["etat"] == "non commencé" and cf.avancement_tiroir(contenus, {})["reprendre"] == "a"


def test_questions_correction_et_difficultes():
    assert cf.question_validee({"enonce": "Où saisir une vente ?", "choix": ["Caisse", "caisse"], "bonne": 0}) is None      # choix identiques
    assert cf.question_validee({"enonce": "Où saisir une vente ?", "choix": ["Caisse", "Stock"], "bonne": 2}) is None       # bonne réponse hors liste
    q1 = {"id": "q1", **cf.question_validee({"enonce": "Où saisir une vente ?", "choix": ["Caisse", "Stock", "Paramètres"], "bonne": 0, "contenu_id": "c1"})}
    q2 = {"id": "q2", **cf.question_validee({"enonce": "Qui valide un inventaire ?", "choix": ["Le responsable", "Le client"], "bonne": 0, "contenu_id": "c2"})}
    assert "bonne" not in cf.question_pour_apprenant(q1, False) and cf.question_pour_apprenant(q1, True)["bonne"] == 0
    r = cf.corriger([q1, q2], {"q1": 0, "q2": 1})
    assert (r["score"], r["total"], r["pourcentage"], r["reussie"], r["a_revoir"]) == (1, 2, 50, False, ["c2"])
    assert cf.corriger([q1, q2], {"q1": 0, "q2": 0})["reussie"] is True
    assert cf.corriger([q1], {})["details"][0]["choisi"] is None                        # question sans réponse = fausse
    tentatives = [{"details": [{"question_id": "q1", "juste": True}, {"question_id": "q2", "juste": False}]}] * 3
    d = cf.difficultes([q1, q2], tentatives)
    assert d[0]["question_id"] == "q2" and d[0]["difficulte"] is True and d[0]["taux_echec"] == 100 and d[1]["difficulte"] is False


def test_analyse_de_l_ia_jamais_crue_sur_parole():
    brut = cf.extraire_json('Voici : {"resume": "R", "points": ["P1", ""], "contenus": [{"id": "c1", "resume": "X", "points": ["a"]}, {"id": "inconnu", "resume": "Y"}],'
                            ' "questions": [{"enonce": "Question valable ?", "choix": ["A", "B"], "bonne": 1, "contenu_id": "inconnu"}, {"enonce": "?", "choix": ["A"], "bonne": 0}]} merci')
    v = cf.analyse_validee(brut, ["c1"])
    assert v["resume"] == "R" and v["points"] == ["P1"] and list(v["contenus"]) == ["c1"]
    assert len(v["questions"]) == 1 and v["questions"][0]["contenu_id"] is None         # contenu inconnu détaché, question abîmée écartée
    assert cf.extraire_json("pas de json") is None and cf.analyse_validee(None, [])["questions"] == []


def test_role_apprenant_limite_au_centre():
    apprenant = {"role": "apprenant"}
    assert roles_restreints.chemin_permis_apprenant("GET", "/api/centre/accueil")
    assert roles_restreints.chemin_permis_apprenant("POST", "/api/auth/passkeys/register/options")
    assert not roles_restreints.chemin_permis_apprenant("GET", "/api/admin/clients")
    assert not roles_restreints.chemin_permis_apprenant("GET", "/api/me/contacts")
    asyncio.run(roles_restreints.controler(apprenant, "GET", "/api/centre/moi"))
    for chemin in ("/api/me/contacts", "/api/vidal/search", "/api/admin/settings", ""):
        with pytest.raises(Exception) as refus:
            asyncio.run(roles_restreints.controler(apprenant, "GET", chemin))
        assert refus.value.status_code == 403
    asyncio.run(roles_restreints.controler({"role": "client"}, "GET", "/api/me/contacts"))          # les autres rôles ne changent pas


# ---------------------------------------------------------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------------------------------------------------------
class StockageMemoire:
    def __init__(self):
        self.fichiers = {}

    def disponible(self):
        return True

    async def deposer(self, chemin, fileobj, mime, taille):
        self.fichiers[chemin] = fileobj.read()

    async def deposer_octets(self, chemin, octets, mime):
        self.fichiers[chemin] = octets

    async def lire(self, chemin):
        if chemin not in self.fichiers:
            raise FileNotFoundError(chemin)
        return self.fichiers[chemin]

    async def lire_plage(self, chemin, debut, fin):
        return (await self.lire(chemin))[debut:fin + 1]

    async def supprimer(self, chemin):
        self.fichiers.pop(chemin, None)


SUPER = {"id": "admin-1", "role": "admin", "email": "admin@sawalismartsystems.com", "full_name": "OUOBA Admin"}
ETAT = {}

REPONSE_IA = ('{"resume": "Aizenta gère le stock.", "points": ["Toujours valider l\'inventaire"], "contenus": [{"id": "ID_TEXTE", "resume": "Le texte explique la caisse.", '
              '"points": ["La caisse enregistre les ventes"]}], "questions": [{"enonce": "Où enregistre-t-on une vente ?", "choix": ["À la caisse", "Dans le stock", '
              '"Dans les paramètres"], "bonne": 0, "explication": "La vente se saisit à la caisse.", "contenu_id": "ID_TEXTE"}, {"enonce": "Que valide-t-on en fin de '
              'comptage ?", "choix": ["L\'inventaire", "La facture"], "bonne": 0, "explication": "On valide l\'inventaire.", "contenu_id": null}]}')


@pytest.fixture
def client():
    db = AsyncMongoMockClient()["test"]
    ETAT.clear()
    ETAT.update({"db": db, "codes": [], "utilisateur": SUPER, "stockage": StockageMemoire(), "ia": []})
    app, api = FastAPI(), APIRouter(prefix="/api")

    async def utilisateur():
        return ETAT["utilisateur"]

    async def envoyer_code(numero, code):
        ETAT["codes"].append((numero, code))
        return True

    async def creer_jeton(user, request, methode):
        return f"jeton-{user['id']}"

    async def appeler_ia(systeme, texte, fichiers, max_tokens=8000):
        ETAT["ia"].append((systeme, texte, fichiers))
        if systeme == cf.LILUVINE_SYSTEME:
            return "La vente se saisit à la caisse."
        if systeme == cf.LILUVINE_EXAMEN_SYSTEME:
            return ETAT.get("examen_ia", "pas de JSON")
        return REPONSE_IA.replace("ID_TEXTE", ETAT.get("id_texte", "x"))

    async def transcrire(octets, nom):
        return "Bonjour, cette vidéo montre la caisse d'Aizenta."

    async def avant_connexion(user, request):
        return None

    class VoixFactice:
        """Remplace ElevenLabs : note les appels, rend un faux MP3."""
        def disponible(self):
            return ETAT.get("voix_service", True)

        async def cloner(self, nom, octets, nom_fichier, mime):
            ETAT.setdefault("voix", []).append(("cloner", nom, len(octets)))
            return f"voix-{len(ETAT['voix'])}"

        async def lire(self, voice_id, texte):
            ETAT.setdefault("voix", []).append(("lire", voice_id, texte))
            return b"MP3:" + texte.encode()[:20]

        async def supprimer(self, voice_id):
            ETAT.setdefault("voix", []).append(("supprimer", voice_id))

    async def lire_story(asset):
        return b"\x89PNG-story-" + asset["id"].encode(), "image/png"

    async def envoi_texte(numero, texte):
        ETAT.setdefault("textes", []).append((numero, texte))
        return {"ok": True}

    async def fenetre_ouverte(numero):
        return True

    setup_centre_formation_routes(db=db, api=api, get_current_user=utilisateur, hash_password=lambda m: f"hache:{m}", creer_jeton=creer_jeton,
                                  stockage=ETAT["stockage"], envoyer_code=envoyer_code, appeler_ia=appeler_ia, transcrire=transcrire,
                                  est_super_admin=lambda u: u.get("id") == "admin-1", avant_connexion=avant_connexion, voix_ia=VoixFactice(), lire_story=lire_story, envoyeurs=(envoi_texte, fenetre_ouverte, envoi_texte),
                                  etat_contrat=lambda c: {"statut": "expire" if c.get("contract_number") == "C-2026-014" else "a_jour", "echeance": "2026-12-31"})
    app.include_router(api)
    with TestClient(app) as c:
        c.portal.call(db.settings.insert_one, {"_id": "global", "wa_access_token": "x", "wa_phone_number_id": "1"})
        yield c


def _attendre(client, condition, essais=50):
    """Laisse finir un travail d'arrière-plan (envoi du code, analyse) en donnant la main à la boucle du serveur de test."""
    for _ in range(essais):
        if condition():
            return
        client.portal.call(asyncio.sleep, 0.02)
    raise AssertionError("travail d'arrière-plan non terminé")


def _inscrire(client, numero="70 12 34 56", email="awa.badini@gmail.com"):
    r = client.post("/api/centre/public/code", json={"whatsapp": numero, "indicatif": "226", "usage": "inscription"})
    assert r.status_code == 200 and "70123456" not in r.text, r.text
    _attendre(client, lambda: ETAT["codes"])
    code = ETAT["codes"][-1][1]
    return client.post("/api/centre/public/inscription", json={
        "full_name": "BADINI Awa", "email": email, "password": "MotDePasse1", "whatsapp": numero, "indicatif": "226", "code": code,
        "secteur": "Pharmacie / Officine", "a_apprendre": ["Aizenta", "Inconnu"], "utilises": [], "avatar": "avatar-03"})


def _monter_un_tiroir(client):
    """Super-administrateur : une salle, un tiroir, trois contenus (texte, vidéo, image) publiés."""
    salle = client.post("/api/centre/admin/salles", json={"type": "formation", "nom": "Formations", "publie": True}).json()
    tiroir = client.post("/api/centre/admin/tiroirs", json={"salle_id": salle["id"], "nom": "Aizenta", "description": "Stock", "publie": True}).json()
    texte = client.post("/api/centre/admin/contenus", data={"tiroir_id": tiroir["id"], "titre": "La caisse", "type": "texte", "publie": "true", "ordre": "1",
                                                            "texte": "À la caisse, on enregistre chaque vente puis on imprime le reçu."})
    assert texte.status_code == 200, texte.text
    video = client.post("/api/centre/admin/contenus", data={"tiroir_id": tiroir["id"], "titre": "Démonstration", "type": "video", "publie": "true", "ordre": "2"},
                        files={"fichier": ("demo.mp4", bytes(range(256)) * 20, "video/mp4")})
    assert video.status_code == 200 and "chemin" not in video.json(), video.text
    ETAT["id_texte"] = texte.json()["id"]
    return salle, tiroir, texte.json(), video.json()


def test_inscription_whatsapp_prouve_puis_connexion(client):
    # Sans code juste : pas de compte
    faux = client.post("/api/centre/public/inscription", json={"full_name": "BADINI Awa", "email": "awa.badini@gmail.com", "password": "MotDePasse1",
                                                               "whatsapp": "70123456", "code": "000000", "secteur": "Autre"})
    assert faux.status_code == 400
    r = _inscrire(client)
    assert r.status_code == 200 and r.json()["user"]["role"] == "apprenant" and r.json()["access_token"].startswith("jeton-"), r.text
    db = ETAT["db"]
    compte = client.portal.call(db.users.find_one, {"email": "awa.badini@gmail.com"})
    assert compte["whatsapp"] == "+22670123456" and compte["whatsapp_verifie_le"] and compte["password_hash"] == "hache:MotDePasse1"
    fiche_code = client.portal.call(db[cf.COL_CODES].find_one, {"_id": "inscription:22670123456"})
    assert "empreinte" not in fiche_code                                                 # code détruit après usage
    assert ETAT["codes"][-1][1] not in str(fiche_code)
    # Le même code ne sert pas deux fois ; même e-mail ou même numéro : refusé
    assert _inscrire(client, numero="70 99 88 77").status_code == 409                    # e-mail déjà pris
    # Lot 504.1 — connexion par code : un numéro SANS compte reçoit « compte_absent » (invitation à s'inscrire), aucun code ne part
    avant = len(ETAT["codes"])
    inconnu = client.post("/api/centre/public/code", json={"whatsapp": "60 00 00 01", "usage": "connexion"})
    assert inconnu.status_code == 404 and inconnu.json()["code"] == "compte_absent" and len(ETAT["codes"]) == avant
    assert "créez d'abord votre compte" in inconnu.json()["detail"] and "60000001" not in inconnu.text
    connu = client.post("/api/centre/public/code", json={"whatsapp": "70 12 34 56", "usage": "connexion"})
    assert connu.status_code == 200
    _attendre(client, lambda: len(ETAT["codes"]) > avant)
    # Un code par minute
    assert client.post("/api/centre/public/code", json={"whatsapp": "70 12 34 56", "usage": "connexion"}).status_code == 429
    assert client.post("/api/centre/public/connexion", json={"whatsapp": "70 12 34 56", "code": "999999"}).status_code == 400
    ok = client.post("/api/centre/public/connexion", json={"whatsapp": "70 12 34 56", "code": ETAT["codes"][-1][1]})
    assert ok.status_code == 200 and ok.json()["user"]["email"] == "awa.badini@gmail.com"
    assert client.post("/api/centre/public/connexion", json={"whatsapp": "70 12 34 56", "code": ETAT["codes"][-1][1]}).status_code == 400   # usage unique


def test_cinq_essais_faux_bloquent_le_code(client):
    client.post("/api/centre/public/code", json={"whatsapp": "70 12 34 56", "usage": "inscription"})
    _attendre(client, lambda: ETAT["codes"])
    corps = {"full_name": "BADINI Awa", "email": "awa.badini@gmail.com", "password": "MotDePasse1", "whatsapp": "70123456", "secteur": "Autre"}
    for _ in range(5):
        assert client.post("/api/centre/public/inscription", json={**corps, "code": "000000"}).status_code == 400
    bloque = client.post("/api/centre/public/inscription", json={**corps, "code": ETAT["codes"][-1][1]})
    assert bloque.status_code == 400 and "Trop d'essais" in bloque.json()["detail"]


def test_administration_reservee_au_super_administrateur(client):
    ETAT["utilisateur"] = {"id": "u2", "role": "admin", "email": "autre@client.bf"}
    assert client.get("/api/centre/admin/arbre").status_code == 403
    assert client.post("/api/centre/admin/salles", json={"type": "formation", "nom": "Salle"}).status_code == 403
    ETAT["utilisateur"] = {"id": "u3", "role": "apprenant"}
    assert client.get("/api/centre/admin/apprenants").status_code == 403


def test_parcours_complet_apprenant(client):
    salle, tiroir, texte, video = _monter_un_tiroir(client)
    # Fichier refusé : mauvaise extension ; salle non vide : non supprimable
    assert client.post("/api/centre/admin/contenus", data={"tiroir_id": tiroir["id"], "titre": "Piège", "type": "video"},
                       files={"fichier": ("x.exe", b"abc", "application/octet-stream")}).status_code == 400
    assert client.delete(f"/api/centre/admin/salles/{salle['id']}").status_code == 409
    # Une salle NON publiée reste invisible des apprenants
    client.post("/api/centre/admin/salles", json={"type": "demonstration", "nom": "Brouillon", "publie": False})
    # Analyse par l'IA (arrière-plan) : propositions NON publiées
    lance = client.post(f"/api/centre/admin/tiroirs/{tiroir['id']}/analyser")
    assert lance.status_code == 200 and lance.json()["etat"] == "en_cours", lance.text
    _attendre(client, lambda: client.get(f"/api/centre/admin/tiroirs/{tiroir['id']}/detail").json()["ia"].get("etat") == "pret")
    detail = client.get(f"/api/centre/admin/tiroirs/{tiroir['id']}/detail").json()
    assert detail["ia"]["resume"] == "Aizenta gère le stock." and detail["ia"]["publie"] is False
    assert [q["statut"] for q in detail["questions"]] == ["brouillon", "brouillon"]
    assert "Bonjour, cette vidéo montre la caisse" in ETAT["ia"][0][1]                   # la vidéo a été transcrite puis lue

    # ---- l'apprenant entre ----
    r = _inscrire(client)
    ETAT["utilisateur"] = {"id": r.json()["user"]["id"], "role": "apprenant", "full_name": "BADINI Awa", "whatsapp": "+22670123456"}
    moi = client.get("/api/centre/moi").json()
    assert moi["admin"] is False and moi["profil"]["a_apprendre"] == ["Aizenta"] and moi["profil"]["avatar"] == "avatar-03"   # « Inconnu » écarté
    accueil = client.get("/api/centre/accueil").json()
    assert [s["nom"] for s in accueil["salles"]] == ["Formations"]                       # la salle brouillon n'apparaît pas
    carte = accueil["salles"][0]["tiroirs"][0]
    assert carte["total"] == 2 and carte["etat"] == "non commencé" and carte["questions"] == 0 and accueil["reprendre"] == []
    vue = client.get(f"/api/centre/tiroirs/{tiroir['id']}").json()
    assert vue["explications"] is None and vue["questions"] == 0                         # rien de l'IA avant publication
    assert all("chemin" not in c for c in vue["contenus"])
    assert client.post(f"/api/centre/tiroirs/{tiroir['id']}/evaluation", json={"reponses": {}}).status_code == 400

    # Lecture de la vidéo : jeton, morceaux, reprise
    acces = client.get(f"/api/centre/contenus/{video['id']}/acces").json()
    assert acces["position"] == 0 and "BADINI Awa" in acces["filigrane"] and "70123456" not in acces["filigrane"]
    assert client.get(f"/api/centre/media/{video['id']}").status_code == 403             # sans jeton
    assert client.get(f"/api/centre/media/{texte['id']}?j={acces['jeton']}").status_code == 403      # jeton d'un autre contenu
    morceau = client.get(f"/api/centre/media/{video['id']}?j={acces['jeton']}", headers={"Range": "bytes=10-19"})
    assert morceau.status_code == 206 and morceau.content == bytes(range(10, 20)) and morceau.headers["content-range"] == "bytes 10-19/5120"
    assert "no-store" in morceau.headers["cache-control"]
    entier = client.get(f"/api/centre/media/{video['id']}?j={acces['jeton']}")
    assert entier.status_code == 200 and len(entier.content) == 5120
    p = client.post(f"/api/centre/contenus/{video['id']}/progression", json={"position": 42, "duree": 120}).json()
    assert p["termine"] is False and p["avancement"] == 35
    assert client.get(f"/api/centre/contenus/{video['id']}/acces").json()["position"] == 42          # on reprend où l'on s'est arrêté
    accueil = client.get("/api/centre/accueil").json()
    assert accueil["reprendre"][0]["nom"] == "Aizenta" and accueil["reprendre"][0]["reprendre_titre"] == "Démonstration"
    assert accueil["bilan"]["contenus_ouverts"] == 1 and accueil["bilan"]["contenus_termines"] == 0
    client.post(f"/api/centre/contenus/{video['id']}/progression", json={"position": 118, "duree": 120})
    # Un contenu terminé le reste, même si l'on revient au début
    assert client.post(f"/api/centre/contenus/{video['id']}/progression", json={"position": 3, "duree": 120}).json()["termine"] is True

    # ---- le super-administrateur relit et publie ----
    ETAT["utilisateur"] = SUPER
    assert client.put(f"/api/centre/admin/tiroirs/{tiroir['id']}/explications",
                      json={"resume": "Aizenta gère le stock et la caisse.", "points": ["Toujours valider l'inventaire"], "publie": True}).status_code == 200
    assert client.post(f"/api/centre/admin/tiroirs/{tiroir['id']}/questions/publier").json()["publiees"] == 2
    assert client.post(f"/api/centre/admin/tiroirs/{tiroir['id']}/questions", json={"enonce": "Mal formée ?", "choix": ["A", "a"], "bonne": 0}).status_code == 400

    # ---- évaluation, corrigé, Liluvine ----
    ETAT["utilisateur"] = {"id": r.json()["user"]["id"], "role": "apprenant", "full_name": "BADINI Awa"}
    vue = client.get(f"/api/centre/tiroirs/{tiroir['id']}").json()
    assert vue["explications"]["resume"].startswith("Aizenta gère") and vue["questions"] == 2
    assert vue["contenus"][0]["points"] == ["La caisse enregistre les ventes"]
    sujets = client.get(f"/api/centre/tiroirs/{tiroir['id']}/evaluation").json()["questions"]
    assert len(sujets) == 2 and all("bonne" not in q and "explication" not in q for q in sujets)     # jamais les réponses dans le sujet
    reponses = {sujets[0]["id"]: 1, sujets[1]["id"]: 0}
    note = client.post(f"/api/centre/tiroirs/{tiroir['id']}/evaluation", json={"reponses": reponses}).json()
    assert note["score"] == 1 and note["pourcentage"] == 50 and note["reussie"] is False
    assert note["a_revoir"] == [{"id": texte["id"], "titre": "La caisse"}]               # le contenu de la question ratée
    assert note["questions"][0]["bonne"] == 0                                            # le corrigé arrive avec la note
    corrige = client.get(f"/api/centre/tiroirs/{tiroir['id']}/reponses").json()["questions"]
    assert corrige[0]["explication"] == "La vente se saisit à la caisse."
    client.post(f"/api/centre/tiroirs/{tiroir['id']}/evaluation", json={"reponses": {sujets[0]["id"]: 0, sujets[1]["id"]: 0}})
    assert client.post(f"/api/centre/tiroirs/{tiroir['id']}/liluvine", json={"question": "Où saisir une vente ?"}).json()["reponse"].startswith("La vente")
    assert "NOTES DU TIROIR" in ETAT["ia"][-1][1] and "on enregistre chaque vente" in ETAT["ia"][-1][1]

    # ---- suivi par le super-administrateur ----
    ETAT["utilisateur"] = SUPER
    ligne = client.get("/api/centre/admin/apprenants").json()["apprenants"][0]
    assert ligne["nom"] == "BADINI Awa" and ligne["whatsapp_verifie"] is True and ligne["evaluations"] == 2 and ligne["moyenne"] == 75
    assert ligne["corrige_vu_avant"] == 1 and ligne["termines"] == 1                     # 2e évaluation passée après lecture du corrigé
    detail = client.get(f"/api/centre/admin/tiroirs/{tiroir['id']}/detail").json()
    assert detail["tentatives"] == 2 and detail["difficultes"][0]["fausses"] == 1 and detail["questions_apprenants"][0]["question"] == "Où saisir une vente ?"
    # Suppression d'un contenu : fichier retiré du stockage, avancement effacé
    assert client.delete(f"/api/centre/admin/contenus/{video['id']}").status_code == 200
    _attendre(client, lambda: not ETAT["stockage"].fichiers)
    assert client.portal.call(ETAT["db"][cf.COL_PROGRESSIONS].count_documents, {"contenu_id": video["id"]}) == 0


def test_pdf_montre_page_par_page(client):
    import fitz
    doc = fitz.open()
    for n in range(2):
        doc.new_page().insert_text((72, 72), f"Guide Biolog page {n + 1}")
    _, tiroir, _, _ = _monter_un_tiroir(client)
    r = client.post("/api/centre/admin/contenus", data={"tiroir_id": tiroir["id"], "titre": "Guide", "type": "pdf", "publie": "true"},
                    files={"fichier": ("guide.pdf", doc.tobytes(), "application/pdf")})
    assert r.status_code == 200, r.text
    pdf = r.json()
    fiche = client.portal.call(ETAT["db"][cf.COL_CONTENUS].find_one, {"id": pdf["id"]})
    assert len(fiche["pages"]) == 2 and "Guide Biolog page 2" in fiche["texte_extrait"]
    acces = client.get(f"/api/centre/contenus/{pdf['id']}/acces").json()
    assert acces["pages"] == 2
    page = client.get(f"/api/centre/media/{pdf['id']}?j={acces['jeton']}&page=2")
    assert page.status_code == 200 and page.headers["content-type"] == "image/jpeg" and page.content[:3] == b"\xff\xd8\xff"   # une image, pas le PDF
    assert client.get(f"/api/centre/media/{pdf['id']}?j={acces['jeton']}&page=3").status_code == 404
    assert client.get(f"/api/centre/media/{pdf['id']}?j={acces['jeton']}").status_code == 404        # le PDF lui-même n'est jamais servi
    assert client.post(f"/api/centre/contenus/{pdf['id']}/progression", json={"position": 2}).json()["termine"] is True


def test_limite_de_demandes_par_adresse_ip(client):
    for n in range(cf.CODES_PAR_IP):
        assert client.post("/api/centre/public/code", json={"whatsapp": f"70 00 00 {n:02d}", "usage": "inscription"}).status_code == 200
    assert client.post("/api/centre/public/code", json={"whatsapp": "70 00 01 00", "usage": "inscription"}).status_code == 429
    assert time.time() > 0


# ---------------------------------------------------------------------------------------------------------------------------
# Lot 505 — image des salles, client de l'apprenant, durée d'accès, salles payantes et paiements
# ---------------------------------------------------------------------------------------------------------------------------
def test_lot505_logique():
    assert cf.acces_apprenant({}, 1000.0)["mode"] == "illimite" and cf.acces_apprenant({"acces_jours": 0}, 1000.0)["expire"] is False
    a = cf.acces_apprenant({"acces_jours": 30, "acces_debut_s": 0.0}, 86400 * 29.5)
    assert a["mode"] == "limite" and a["jours_restants"] == 1 and a["expire"] is False
    assert cf.acces_apprenant({"acces_jours": 30, "acces_debut_s": 0.0}, 86400 * 30.0)["expire"] is True
    assert cf.situation_salle({"payant": False, "cout": 5000}, [])["ouvert"] is True
    s = cf.situation_salle({"payant": True, "cout": 10000}, [{"montant": 4000}])
    assert (s["paye"], s["reste"], s["ouvert"]) == (4000, 6000, False)
    assert cf.situation_salle({"payant": True, "cout": 10000}, [{"montant": 4000}, {"montant": 6000}])["ouvert"] is True
    assert cf.paiement_valide({"date": "2026-11-30", "montant": 5000, "moyen": "orange_money", "reference": "PP261130.1"})["montant"] == 5000
    for faux in ({"date": "2026-13-40", "montant": 5, "moyen": "wave"}, {"date": "2026-11-30", "montant": 0, "moyen": "wave"}, {"date": "2026-11-30", "montant": 5, "moyen": "troc"}):
        assert cf.paiement_valide(faux) is None
    assert cf.contrat_lisible({"id": "c"}, {"statut": "sans_echeance"})["statut"] == "sans_contrat"
    assert cf.contrat_lisible({"id": "c", "contract_number": "C-1"}, {"statut": "a_jour", "echeance": "2026-12-31"})["libelle"] == "Contrat actif"
    assert cf.contrat_lisible({"id": "c"}, {"statut": "expire"})["statut"] == "expire"
    assert cf.contrat_lisible({"id": "c", "account_status": "suspended"}, {"statut": "a_jour"})["statut"] == "suspendu"
    assert cf.contrat_lisible(None, None)["statut"] == "inconnu"


def test_lot505_salle_payante_client_et_duree_d_acces(client):
    salle, tiroir, texte, video = _monter_un_tiroir(client)
    db = ETAT["db"]
    # Image de présentation de la salle : déposée par le super-administrateur, servie à l'accueil
    assert client.get(f"/api/centre/public/salles/{salle['id']}/image").status_code == 404
    assert client.post(f"/api/centre/admin/salles/{salle['id']}/image", files={"fichier": ("salle.exe", b"x", "image/png")}).status_code == 400
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 200
    assert client.post(f"/api/centre/admin/salles/{salle['id']}/image", files={"fichier": ("salle.png", png, "image/png")}).status_code == 200
    image = client.get(f"/api/centre/public/salles/{salle['id']}/image")
    assert image.status_code == 200 and image.content == png and image.headers["content-type"] == "image/png"
    # La salle devient payante
    assert client.put(f"/api/centre/admin/salles/{salle['id']}", json={"type": "formation", "nom": "Formations", "description": "Nos logiciels de santé",
                                                                        "publie": True, "payant": True, "cout": 10000}).status_code == 200
    assert client.get(f"/api/centre/public/salles/{salle['id']}/image").status_code == 200           # l'image survit à la modification
    # Un client SAWALI (contrat expiré) et un apprenant
    client.portal.call(db.users.insert_one, {"id": "cli-1", "role": "client", "company": "Pharmacie du Progrès", "email": "p@x.bf", "account_status": "active",
                                             "contract_number": "C-2026-014", "etat_test": "expire"})
    r = _inscrire(client)
    uid = r.json()["user"]["id"]
    apprenant = {"id": uid, "role": "apprenant", "full_name": "BADINI Awa"}
    ETAT["utilisateur"] = apprenant
    accueil = client.get("/api/centre/accueil").json()
    s = accueil["salles"][0]
    assert s["image"] and s["description"] == "Nos logiciels de santé" and s["paiement"] == {"payant": True, "cout": 10000, "devise": "FCFA", "paye": 0, "reste": 10000, "ouvert": False}
    assert s["tiroirs"][0]["verrou"] is True
    ferme = client.get(f"/api/centre/tiroirs/{tiroir['id']}")
    assert ferme.status_code == 402 and "10000 FCFA" in ferme.json()["detail"]
    assert client.get(f"/api/centre/contenus/{video['id']}/acces").status_code == 402               # le contenu d'une salle non payée ne s'ouvre pas
    assert client.get("/api/centre/moi").json()["client"] is None
    assert client.post("/api/centre/admin/paiements", json={"user_id": uid, "salle_id": salle["id"], "date": "2026-11-30", "montant": 1, "moyen": "wave"}).status_code == 403

    # ---- super-administrateur : client, paiements ----
    ETAT["utilisateur"] = SUPER
    ligne = client.get("/api/centre/admin/apprenants").json()["apprenants"][0]
    assert ligne["client"] is None and ligne["client_renseigne"] is False and ligne["acces"]["mode"] == "illimite"
    assert client.get("/api/centre/admin/clients").json()["clients"] == [{"id": "cli-1", "nom": "Pharmacie du Progrès",
        "contrat": {"statut": "expire", "libelle": "Contrat expiré", "echeance": "2026-12-31", "numero": "C-2026-014"}}]
    assert client.put(f"/api/centre/admin/apprenants/{uid}", json={"client_id": "inconnu"}).status_code == 404
    fixe = client.put(f"/api/centre/admin/apprenants/{uid}", json={"client_id": "cli-1", "acces_jours": 30}).json()
    assert fixe["client"]["contrat"]["libelle"] == "Contrat expiré" and fixe["acces"]["jours_restants"] == 30
    ligne = client.get("/api/centre/admin/apprenants").json()["apprenants"][0]
    assert ligne["client"]["nom"] == "Pharmacie du Progrès" and ligne["client_renseigne"] is True and ligne["acces"]["mode"] == "limite"
    # Paiement refusé s'il est mal formé ; acompte : la salle reste fermée
    corps = {"user_id": uid, "salle_id": salle["id"], "date": "2026-11-30", "moyen": "orange_money"}
    assert client.post("/api/centre/admin/paiements", json={**corps, "montant": 4000, "moyen": "troc"}).status_code == 400
    acompte = client.post("/api/centre/admin/paiements", json={**corps, "montant": 4000}).json()
    assert acompte["paiement"]["preuve"] == "declare" and acompte["salles"][0]["reste"] == 6000 and acompte["salles"][0]["ouvert"] is False
    # Solde avec une référence retrouvée dans les SMS de paiement reçus par SAWALI : « vérifié par SMS »
    import time as _t
    from datetime import datetime, timezone
    mois = datetime.now(timezone.utc).strftime("%Y-%m")
    client.portal.call(db.settings.insert_one, {"_id": f"transactions-sms:{mois}", "items": [
        {"k": "sms-1", "genre": "RECETTE", "reference": "PP2611.30.A1", "montant": 6000, "ms": _t.time() * 1000}]})
    solde = client.post("/api/centre/admin/paiements", json={**corps, "montant": 6000, "reference": "pp261130a1"}).json()
    assert solde["paiement"]["preuve"] == "sms" and solde["salles"][0]["ouvert"] is True and solde["salles"][0]["paye"] == 10000
    # Le même SMS ne prouve pas un second paiement
    encore = client.post("/api/centre/admin/paiements", json={**corps, "montant": 6000, "reference": "PP261130A1"}).json()
    assert encore["paiement"]["preuve"] == "declare"
    assert client.delete(f"/api/centre/admin/paiements/{encore['paiement']['id']}").status_code == 200
    assert client.get("/api/centre/admin/apprenants").json()["apprenants"][0]["paye"] == 10000

    # ---- lot 506 : contrat du client EXPIRÉ = salles fermées par défaut ; seul le super-administrateur autorise ----
    assert client.get("/api/centre/admin/apprenants").json()["apprenants"][0]["blocage"]["motif"] == "contrat"
    ETAT["utilisateur"] = apprenant
    ferme = client.get(f"/api/centre/tiroirs/{tiroir['id']}")
    assert ferme.status_code == 403 and "contrat expiré" in ferme.json()["detail"]
    assert client.get("/api/centre/accueil").status_code == 403
    assert client.get("/api/centre/moi").json()["blocage"] == {"bloque": True, "motif": "contrat", "message": ferme.json()["detail"]}
    assert client.put(f"/api/centre/admin/apprenants/{uid}", json={"client_id": "cli-1", "acces_decision": "autorise"}).status_code == 403   # pas l'apprenant lui-même
    ETAT["utilisateur"] = SUPER
    assert client.put(f"/api/centre/admin/apprenants/{uid}", json={"client_id": "cli-1", "acces_jours": 30, "acces_decision": "sesame"}).status_code == 422
    autorise = client.put(f"/api/centre/admin/apprenants/{uid}", json={"client_id": "cli-1", "acces_jours": 30, "acces_decision": "autorise"}).json()
    assert autorise["blocage"]["bloque"] is False and autorise["acces_decision"] == "autorise"

    # ---- l'apprenant : salle ouverte, client affiché en clair, puis accès expiré ----
    ETAT["utilisateur"] = apprenant
    assert client.get(f"/api/centre/tiroirs/{tiroir['id']}").status_code == 200
    assert client.get("/api/centre/accueil").json()["salles"][0]["tiroirs"][0]["verrou"] is False
    moi = client.get("/api/centre/moi").json()
    assert moi["client"]["nom"] == "Pharmacie du Progrès" and moi["client"]["contrat"]["statut"] == "expire" and moi["acces"]["jours_restants"] == 30
    client.portal.call(db[cf.COL_PROFILS].update_one, {"user_id": uid}, {"$set": {"acces_debut_s": _t.time() - 31 * 86400}})
    expire = client.get("/api/centre/accueil")
    assert expire.status_code == 403 and "durée d'accès" in expire.json()["detail"]
    assert client.get(f"/api/centre/tiroirs/{tiroir['id']}").status_code == 403
    assert client.get("/api/centre/moi").json()["acces"]["expire"] is True                          # « Mon compte » reste lisible
    # Le super-administrateur prolonge : même durée, « renouveler » repart d'aujourd'hui
    ETAT["utilisateur"] = SUPER
    assert client.put(f"/api/centre/admin/apprenants/{uid}", json={"client_id": "cli-1", "acces_jours": 30}).json()["acces"]["expire"] is True
    assert client.put(f"/api/centre/admin/apprenants/{uid}", json={"client_id": "cli-1", "acces_jours": 30, "renouveler": True}).json()["acces"]["jours_restants"] == 30
    assert client.put(f"/api/centre/admin/apprenants/{uid}", json={"client_id": None, "acces_jours": None}).json()["acces"]["mode"] == "illimite"
    ETAT["utilisateur"] = apprenant
    assert client.get("/api/centre/accueil").status_code == 200


def test_lot506_blocage_decision_du_super_administrateur():
    contrat_expire, contrat_actif = {"statut": "expire", "libelle": "Contrat expiré"}, {"statut": "a_jour", "libelle": "Contrat actif"}
    assert cf.blocage_apprenant({}, contrat_expire, 0)["motif"] == "contrat"                       # bloqué PAR DÉFAUT
    assert cf.blocage_apprenant({}, {"statut": "suspendu", "libelle": "Compte suspendu"}, 0)["bloque"] is True
    assert cf.blocage_apprenant({"acces_decision": "autorise"}, contrat_expire, 0)["bloque"] is False
    assert cf.blocage_apprenant({"acces_decision": "bloque"}, contrat_actif, 0)["motif"] == "decision"   # bloqué même avec un contrat actif
    assert cf.blocage_apprenant({}, {"statut": "grace"}, 0)["bloque"] is False                     # période de grâce : ouvert
    assert cf.blocage_apprenant({}, None, 0)["bloque"] is False                                    # sans client : ouvert
    # « autorisé » ne prolonge pas une durée d'accès dépassée
    assert cf.blocage_apprenant({"acces_decision": "autorise", "acces_jours": 5, "acces_debut_s": 0}, contrat_actif, 10 * 86400)["motif"] == "duree"
    # découpage du texte lu par la voix : rien de perdu, aucune coupe au milieu d'un mot
    texte = " ".join(f"Phrase numéro {i} de la démonstration." for i in range(200))
    morceaux = cf.decouper_texte(texte, 500)
    assert all(len(m) <= 500 for m in morceaux) and " ".join(morceaux) == texte and len(morceaux) > 10


def test_lot506_vocal_voix_clonee_illustration_et_statistiques(client):
    salle, tiroir, texte, video = _monter_un_tiroir(client)
    db, magasin = ETAT["db"], ETAT["stockage"]
    lire = lambda: client.portal.call(db[cf.COL_CONTENUS].find_one, {"id": video["id"]})
    # ---- vocal d'accompagnement : gardé, puis TRANSCRIT en arrière-plan et associé au contenu ----
    assert client.post(f"/api/centre/admin/contenus/{video['id']}/vocal", files={"fichier": ("note.exe", b"x", "audio/mpeg")}).status_code == 400
    depot = client.post(f"/api/centre/admin/contenus/{video['id']}/vocal", files={"fichier": ("explication.mp3", b"ID3" + b"0" * 500, "audio/mpeg")})
    assert depot.status_code == 200 and depot.json()["etat"] == "en_cours", depot.text
    _attendre(client, lambda: (lire().get("vocal") or {}).get("etat") == "pret")
    assert lire()["transcription"] == "Bonjour, cette vidéo montre la caisse d'Aizenta." and lire()["vocal"]["chemin"] in magasin.fichiers
    # ---- voix clonée : accord exigé, clé du serveur exigée, une seule voix ----
    echantillon = {"fichier": ("ma-voix.mp3", b"ID3" + b"1" * 900, "audio/mpeg")}
    assert client.post(f"/api/centre/admin/contenus/{video['id']}/narration").status_code == 400             # pas encore de voix
    assert client.post("/api/centre/admin/voix", data={"nom": "Voix de Jean-François"}, files=echantillon).status_code == 400   # accord non coché
    ETAT["voix_service"] = False
    assert client.post("/api/centre/admin/voix", data={"nom": "V", "accord": "true"}, files=echantillon).status_code == 503
    ETAT["voix_service"] = True
    assert client.post("/api/centre/admin/voix", data={"nom": "Voix de Jean-François", "accord": "true"}, files=echantillon).status_code == 200
    arbre = client.get("/api/centre/admin/arbre").json()
    assert arbre["voix"] == {"service": True, "nom": "Voix de Jean-François", "prete": True, "cree_le": arbre["voix"]["cree_le"]}
    assert "voix-1" not in str(arbre)                                                                        # l'identifiant de la voix ne sort pas du serveur
    # ---- la voix clonée lit la transcription (arrière-plan) ----
    assert client.post(f"/api/centre/admin/contenus/{video['id']}/narration").json()["etat"] == "en_cours"
    _attendre(client, lambda: (lire().get("narration") or {}).get("etat") == "pret")
    assert ("lire", "voix-1", "Bonjour, cette vidéo montre la caisse d'Aizenta.") in ETAT["voix"]
    assert magasin.fichiers[lire()["narration"]["chemin"]].startswith(b"MP3:")
    # ---- illustration : média du Story Studio (recopié) ou fichier chargé ----
    client.portal.call(db.story_assets.insert_many, [
        {"id": "st-1", "kind": "image", "title": "Caisse en 3D", "status": "ready", "engine": "gpt-image", "created_at": "2026-11-29T10:00:00"},
        {"id": "st-2", "kind": "video", "prompt": "Encore en cours", "status": "processing", "created_at": "2026-11-30T10:00:00"}])
    assert client.get("/api/centre/admin/story-studio").json()["medias"] == [
        {"id": "st-1", "genre": "image", "titre": "Caisse en 3D", "moteur": "gpt-image", "cree_le": "2026-11-29T10:00:00"}]
    assert client.post(f"/api/centre/admin/contenus/{video['id']}/illustration", data={"asset_id": "st-2"}).status_code == 404   # pas prêt
    assert client.post(f"/api/centre/admin/contenus/{video['id']}/illustration", data={"asset_id": ""}).status_code == 400
    choix = client.post(f"/api/centre/admin/contenus/{video['id']}/illustration", data={"asset_id": "st-1"})
    assert choix.status_code == 200 and choix.json() == {"ok": True, "genre": "image", "origine": "story_studio"}, choix.text
    premier = lire()["illustration"]["chemin"]
    assert client.post(f"/api/centre/admin/contenus/{video['id']}/illustration", files={"fichier": ("x.exe", b"x", "image/png")}).status_code == 400
    assert client.post(f"/api/centre/admin/contenus/{video['id']}/illustration", files={"fichier": ("ia.webp", b"RIFFwebp", "image/webp")}).json()["origine"] == "depot"
    _attendre(client, lambda: premier not in magasin.fichiers)                                               # l'ancienne illustration est supprimée
    ligne = next(c for c in client.get("/api/centre/admin/arbre").json()["contenus"] if c["id"] == video["id"])
    assert ligne["vocal"]["etat"] == "pret" and ligne["narration"]["etat"] == "pret" and ligne["illustration"] == {"genre": "image", "origine": "depot"}
    assert "chemin" not in str(ligne)

    # ---- l'apprenant : audio d'explication, illustration et transcription dans le lecteur ; statistiques comptées ----
    uid = _inscrire(client).json()["user"]["id"]
    ETAT["utilisateur"] = {"id": uid, "role": "apprenant", "full_name": "BADINI Awa"}
    assert client.get("/api/centre/admin/statistiques").status_code == 403
    assert client.post(f"/api/centre/admin/contenus/{video['id']}/narration").status_code == 403
    assert client.get("/api/centre/accueil").status_code == 200
    vu = next(c for c in client.get(f"/api/centre/tiroirs/{tiroir['id']}").json()["contenus"] if c["id"] == video["id"])
    assert vu["audio"] is True and vu["illustration"] == "image"
    acces = client.get(f"/api/centre/contenus/{video['id']}/acces").json()
    assert acces["audio"] == "narration" and acces["illustration"] == "image" and "caisse d'Aizenta" in acces["transcription"]
    jeton = acces["jeton"]
    son = client.get(f"/api/centre/media/{video['id']}?j={jeton}&piece=narration")
    assert son.status_code in (200, 206) and son.content.startswith(b"MP3:") and son.headers["content-type"] == "audio/mpeg"
    image = client.get(f"/api/centre/media/{video['id']}?j={jeton}&piece=illustration")
    assert image.status_code in (200, 206) and image.content == b"RIFFwebp"
    assert client.get(f"/api/centre/media/{video['id']}?j={jeton}&piece=chemin").status_code == 404
    assert client.post(f"/api/centre/contenus/{video['id']}/progression", json={"position": 95, "duree": 100}).status_code == 200
    _attendre(client, lambda: (client.portal.call(db[cf.COL_VISITES].find_one, {"user_id": uid}) or {}).get("contenus"))

    ETAT["utilisateur"] = SUPER
    stats = client.get("/api/centre/admin/statistiques?jours=7").json()
    assert stats["jours"] == 7 and len(stats["par_jour"]) == 7
    assert stats["cles"]["actifs"] == 1 and stats["cles"]["visites"] == 1 and stats["cles"]["contenus_termines"] == 1 and stats["cles"]["inscriptions"] == 1
    assert stats["cles"]["inscrits"] == 1 and stats["par_jour"][-1]["visiteurs"] == 1 and stats["par_jour"][-1]["inscriptions"] == 1
    assert stats["par_tiroir"][0] == {"id": tiroir["id"], "nom": "Aizenta", "apprenants": 1, "ouvertures": 1, "termines": 1, "evaluations": 0, "moyenne": None}
    assert stats["top_contenus"] == [{"id": video["id"], "titre": "Démonstration", "ouvertures": 1}]
    # ---- retrait d'une pièce, suppression de la voix (les lectures déjà produites restent), suppression du contenu ----
    assert client.delete(f"/api/centre/admin/contenus/{video['id']}/vocal").status_code == 200 and "vocal" not in lire() and lire()["transcription"]
    assert client.delete("/api/centre/admin/voix").status_code == 200
    _attendre(client, lambda: ("supprimer", "voix-1") in ETAT["voix"])
    assert client.get("/api/centre/admin/arbre").json()["voix"]["prete"] is False and lire()["narration"]["etat"] == "pret"
    annexes = [lire()["narration"]["chemin"], lire()["illustration"]["chemin"]]
    assert client.delete(f"/api/centre/admin/contenus/{video['id']}").status_code == 200
    _attendre(client, lambda: not any(a in magasin.fichiers for a in annexes))


def test_lot506_modifier_acces_logique_pure():
    jour = 86400
    limite = {"acces_jours": 30, "acces_debut_s": 0}
    # prolonger : ajoute à la fin actuelle ; accès déjà expiré : repart d'aujourd'hui
    assert cf.modifier_acces(limite, "prolonger", 10 * jour, jours=7)["acces_fin_s"] == 37 * jour
    assert cf.modifier_acces(limite, "prolonger", 40 * jour, jours=7)["acces_fin_s"] == 47 * jour
    nouveau = {**limite, **cf.modifier_acces(limite, "prolonger", 40 * jour, jours=7)}
    assert cf.acces_apprenant(nouveau, 40 * jour)["jours_restants"] == 7 and nouveau["acces_jours"] == 47
    try:
        cf.modifier_acces({}, "prolonger", 0, jours=7)
        raise AssertionError("illimité : rien à prolonger")
    except ValueError as exc:
        assert "illimité" in str(exc)
    # date limite : dernier jour inclus, jamais dans le passé
    fin = cf.modifier_acces({}, "date_limite", cf.fin_de_journee("2026-12-01") - 5 * jour, date="2026-12-15")["acces_fin_s"]
    assert fin == cf.fin_de_journee("2026-12-15")
    for mauvaise in ("2020-01-01", "15/12/2026", ""):
        try:
            cf.modifier_acces({}, "date_limite", cf.fin_de_journee("2026-12-01"), date=mauvaise)
            raise AssertionError(mauvaise)
        except ValueError:
            pass
    assert cf.modifier_acces(limite, "revoquer", 0) == {"acces_decision": "bloque"}
    assert cf.modifier_acces(limite, "illimite", 0)["acces_fin_s"] is None
    assert cf.en_ligne(100, 200) is True and cf.en_ligne(100, 400) is False and cf.en_ligne(None, 1) is False


def test_lot506_presence_decisions_d_acces_et_parcours(client):
    salle, tiroir, texte, video = _monter_un_tiroir(client)
    db = ETAT["db"]
    uid = _inscrire(client).json()["user"]["id"]
    apprenant = {"id": uid, "role": "apprenant", "full_name": "BADINI Awa"}
    # ---- présence : le navigateur signale l'apprenant ; deux signaux rapprochés = une seule session ----
    ETAT["utilisateur"] = apprenant
    assert client.post("/api/centre/presence").json()["intervalle"] == 60
    assert client.post("/api/centre/presence").status_code == 200
    assert client.portal.call(db[cf.COL_SESSIONS].count_documents, {"user_id": uid}) == 1
    client.get(f"/api/centre/contenus/{texte['id']}/acces")
    client.post(f"/api/centre/contenus/{texte['id']}/progression", json={"position": 1, "duree": 1, "termine": True})
    assert client.post(f"/api/centre/admin/apprenants/{uid}/acces", json={"action": "revoquer"}).status_code == 403
    # Une session ancienne (silence > 5 min) : le signal suivant en ouvre une nouvelle
    client.portal.call(db[cf.COL_SESSIONS].update_many, {"user_id": uid}, {"$inc": {"debut_s": -3600, "fin_s": -1800}})
    client.post("/api/centre/presence")
    assert client.portal.call(db[cf.COL_SESSIONS].count_documents, {"user_id": uid}) == 2

    # ---- super-administrateur : liste (connectés en tête), décisions d'accès, parcours ----
    ETAT["utilisateur"] = SUPER
    client.post("/api/centre/presence")                                              # le super-administrateur n'est pas compté
    liste = client.get("/api/centre/admin/apprenants").json()
    assert liste["en_ligne"] == 1 and liste["apprenants"][0]["en_ligne"] is True and liste["apprenants"][0]["sessions"] == 2
    assert liste["apprenants"][0]["session"]["debut"] and liste["apprenants"][0]["acces"]["mode"] == "illimite"
    assert client.post(f"/api/centre/admin/apprenants/{uid}/acces", json={"action": "prolonger", "jours": 7}).status_code == 400   # illimité
    fixe = client.post(f"/api/centre/admin/apprenants/{uid}/acces", json={"action": "date_limite", "date": "2030-12-31", "motif": "Contrat annuel"})
    assert fixe.status_code == 200 and fixe.json()["acces"]["fin"].startswith("2030-12-31T23:59:59"), fixe.text
    promesse = client.post(f"/api/centre/admin/apprenants/{uid}/acces", json={"action": "prolonger", "jours": 15, "motif": "Promesse de paiement au 15/12"}).json()
    assert promesse["acces"]["fin"].startswith("2031-01-15")
    # La fiche enregistrée sans changer la durée garde la date limite
    garde = client.put(f"/api/centre/admin/apprenants/{uid}", json={"client_id": None, "acces_jours": promesse["acces"]["jours"]}).json()
    assert garde["acces"]["fin"].startswith("2031-01-15")
    # Révoquer : l'apprenant est coupé tout de suite ; rétablir : il revient
    assert client.post(f"/api/centre/admin/apprenants/{uid}/acces", json={"action": "revoquer", "motif": "Impayé"}).json()["blocage"]["motif"] == "decision"
    ETAT["utilisateur"] = apprenant
    assert client.get("/api/centre/accueil").status_code == 403 and client.get("/api/centre/moi").json()["blocage"]["bloque"] is True
    ETAT["utilisateur"] = SUPER
    assert client.post(f"/api/centre/admin/apprenants/{uid}/acces", json={"action": "retablir"}).json()["blocage"]["bloque"] is False
    assert client.post(f"/api/centre/admin/apprenants/{uid}/acces", json={"action": "date_limite", "date": "2001-01-01"}).status_code == 400
    assert client.post(f"/api/centre/admin/apprenants/inconnu/acces", json={"action": "revoquer"}).status_code == 404
    parcours = client.get(f"/api/centre/admin/apprenants/{uid}/parcours").json()
    assert len(parcours["sessions"]) == 2 and parcours["sessions"][0]["en_cours"] is True and parcours["sessions"][1]["duree_s"] == 1800
    assert parcours["contenus"][0] == {**parcours["contenus"][0], "contenu": "La caisse", "tiroir": "Aizenta", "salle": "Formations", "termine": True}
    assert [j["action"] for j in parcours["journal"]] == ["retablir", "revoquer", "prolonger", "date_limite"]
    assert parcours["journal"][2]["motif"] == "Promesse de paiement au 15/12" and parcours["journal"][2]["libelle"] == "Prolongation"
    assert parcours["journal"][2]["fin_avant"].startswith("2030-12-31") and parcours["journal"][2]["par"] == SUPER["email"]


def test_lot506_situation_examen_logique_pure():
    h = 3600
    ex = {"id": "e1", "etat": "approuve", "titre": "Examen", "debut_s": 10 * h, "duree_min": 60, "tolerance_min": 15}
    assert cf.situation_examen([], 0, {}, set())["mode"] == "libre"
    assert cf.situation_examen([{**ex, "etat": "propose"}], 0, {}, set())["mode"] == "libre"        # proposé ≠ approuvé
    assert cf.situation_examen([ex], 9 * h, {}, set())["etat"] == "a_venir"
    assert cf.situation_examen([ex], 10 * h + 14 * 60, {}, set())["etat"] == "ouvert"                # 14 min de retard : entre
    assert cf.situation_examen([ex], 10 * h + 16 * 60, {}, set())["etat"] == "trop_tard"             # 16 min : fermé
    assert cf.situation_examen([ex], 10 * h + 50 * 60, {"e1": {}}, set())["etat"] == "ouvert"        # entré à temps : compose jusqu'à la fin
    assert cf.situation_examen([ex], 10 * h + 50 * 60, {"e1": {}}, {"e1"})["etat"] == "rendu"
    assert cf.situation_examen([ex], 12 * h, {"e1": {}}, set())["etat"] == "termine"
    # validation : 1 h et 15 min par défaut, durée 1 h 30 en heures décimales, dates passées refusées
    v = cf.examen_valide({"debut": "2030-01-07T09:00"}, cf.debut_examen("2029-12-01T00:00"))
    assert (v["duree_min"], v["tolerance_min"]) == (60, 15)
    assert cf.examen_valide({"debut": "2030-01-07 09:00", "duree_heures": 1.5, "tolerance_minutes": 10}, cf.debut_examen("2030-01-01T00:00"))["duree_min"] == 90
    for mauvais in ({"debut": "2001-01-01T09:00"}, {"debut": "demain"}, {"debut": "2030-01-07T09:00", "duree_min": 5}, {"debut": "2030-01-07T09:00", "tolerance_min": 90}):
        try:
            cf.examen_valide(mauvais, cf.debut_examen("2029-12-01T00:00"))
            raise AssertionError(mauvais)
        except ValueError:
            pass
    assert cf.chevauche({"id": "x", "debut_s": 10 * h + 30 * 60, "duree_min": 60}, [ex])["id"] == "e1"
    assert cf.chevauche({"id": "x", "debut_s": 11 * h, "duree_min": 60}, [ex]) is None


def test_lot506_examen_programme_par_liluvine_et_approuve(client):
    import time as _t
    from datetime import datetime, timezone
    salle, tiroir, texte, video = _monter_un_tiroir(client)
    db = ETAT["db"]
    dans = lambda s_: datetime.fromtimestamp(_t.time() + s_, timezone.utc).strftime("%Y-%m-%dT%H:%M")
    # Sans question publiée : impossible à approuver
    assert client.post(f"/api/centre/admin/tiroirs/{tiroir['id']}/examens", json={"debut": dans(86400)}).status_code == 400
    q = client.post(f"/api/centre/admin/tiroirs/{tiroir['id']}/questions", json={"enonce": "Où enregistre-t-on une vente ?", "choix": ["À la caisse", "Au stock"],
                                                                               "bonne": 0, "explication": "", "contenu_id": None, "publiee": True})
    assert q.status_code == 200, q.text
    qid = client.get(f"/api/centre/admin/tiroirs/{tiroir['id']}/detail").json()["questions"][0]["id"]
    # Liluvine propose : réponse inutilisable → 422 ; bonne réponse → proposition « à approuver », rien d'ouvert aux apprenants
    assert client.post(f"/api/centre/admin/tiroirs/{tiroir['id']}/examens/proposer", json={"consigne": "lundi matin"}).status_code == 422
    ETAT["examen_ia"] = '{"titre": "Examen Aizenta", "debut": "' + dans(3 * 86400) + '", "duree_heures": 1, "tolerance_minutes": 15, "raison": "Lundi, 9 h."}'
    prop = client.post(f"/api/centre/admin/tiroirs/{tiroir['id']}/examens/proposer", json={"consigne": "lundi matin"}).json()["examen"]
    assert prop["etat"] == "propose" and prop["propose_par"] == "liluvine" and prop["duree_min"] == 60 and prop["tolerance_min"] == 15
    assert "lundi matin" in ETAT["ia"][-1][1]
    uid = _inscrire(client).json()["user"]["id"]
    apprenant = {"id": uid, "role": "apprenant", "full_name": "BADINI Awa"}
    ETAT["utilisateur"] = apprenant
    assert client.get(f"/api/centre/tiroirs/{tiroir['id']}/evaluation").json()["examen"]["mode"] == "libre"   # non approuvé : libre
    assert client.post(f"/api/centre/admin/examens/{prop['id']}/approuver", json={"debut": dans(3 * 86400)}).status_code == 403
    # ---- le super-administrateur approuve (en corrigeant l'heure) ----
    ETAT["utilisateur"] = SUPER
    ok = client.post(f"/api/centre/admin/examens/{prop['id']}/approuver", json={"titre": "Examen Aizenta", "debut": dans(2 * 86400), "duree_min": 60, "tolerance_min": 15})
    assert ok.status_code == 200 and ok.json()["examen"]["etat"] == "approuve", ok.text
    assert client.post(f"/api/centre/admin/tiroirs/{tiroir['id']}/examens", json={"debut": dans(2 * 86400 + 1800)}).status_code == 409   # chevauchement
    # ---- l'apprenant : à venir, ni questions ni corrigé ----
    ETAT["utilisateur"] = apprenant
    ev = client.get(f"/api/centre/tiroirs/{tiroir['id']}/evaluation").json()
    assert ev["examen"]["etat"] == "a_venir" and ev["questions"] == []
    assert client.get(f"/api/centre/tiroirs/{tiroir['id']}/reponses").status_code == 403
    assert client.post(f"/api/centre/tiroirs/{tiroir['id']}/evaluation", json={"reponses": {qid: 0}}).status_code == 403
    # ---- l'examen commence il y a 10 minutes : entrée permise, une copie, note sans corrigé ----
    client.portal.call(db[cf.COL_EXAMENS].update_one, {"id": prop["id"]}, {"$set": {"debut_s": _t.time() - 600}})
    ev = client.get(f"/api/centre/tiroirs/{tiroir['id']}/evaluation").json()
    assert ev["examen"]["etat"] == "ouvert" and len(ev["questions"]) == 1 and "bonne" not in str(ev["questions"])
    copie = client.post(f"/api/centre/tiroirs/{tiroir['id']}/evaluation", json={"reponses": {qid: 0}}).json()
    assert copie["examen"] is True and copie["pourcentage"] == 100 and copie["questions"] == []
    assert client.get(f"/api/centre/tiroirs/{tiroir['id']}/evaluation").json()["examen"]["etat"] == "rendu"
    assert client.post(f"/api/centre/tiroirs/{tiroir['id']}/evaluation", json={"reponses": {qid: 1}}).status_code == 403      # une seule copie
    # ---- un retardataire au-delà des 15 minutes : entrée fermée ----
    autre = _inscrire(client, numero="70 55 44 33", email="issa.ouedraogo@gmail.com").json()["user"]["id"]
    ETAT["utilisateur"] = {"id": autre, "role": "apprenant", "full_name": "OUEDRAOGO Issa"}
    client.portal.call(db[cf.COL_EXAMENS].update_one, {"id": prop["id"]}, {"$set": {"debut_s": _t.time() - 20 * 60}})
    tard = client.get(f"/api/centre/tiroirs/{tiroir['id']}/evaluation").json()
    assert tard["examen"]["etat"] == "trop_tard" and tard["questions"] == [] and "15 minutes" in tard["examen"]["message"]
    # ---- fin de l'examen : le corrigé s'ouvre ; la liste du super-administrateur compte entrées et copies ----
    client.portal.call(db[cf.COL_EXAMENS].update_one, {"id": prop["id"]}, {"$set": {"debut_s": _t.time() - 2 * 3600}})
    assert client.get(f"/api/centre/tiroirs/{tiroir['id']}/reponses").status_code == 200
    ETAT["utilisateur"] = SUPER
    liste = client.get(f"/api/centre/admin/examens?tiroir_id={tiroir['id']}").json()
    assert liste["defauts"] == {"duree_min": 60, "tolerance_min": 15}
    assert liste["examens"][0]["entres"] == 1 and liste["examens"][0]["copies"] == 1 and liste["examens"][0]["passe"] is True
    assert client.post(f"/api/centre/admin/examens/{prop['id']}/approuver", json={"debut": dans(86400)}).status_code == 409   # déjà commencé
    assert client.delete(f"/api/centre/admin/examens/{prop['id']}").status_code == 200
    ETAT["utilisateur"] = apprenant
    assert client.get(f"/api/centre/tiroirs/{tiroir['id']}/evaluation").json()["examen"]["mode"] == "libre"   # annulé : retour au mode libre


def test_lot506_annotations_video_et_image(client):
    salle, tiroir, texte, video = _monter_un_tiroir(client)
    formes = [{"forme": "fleche", "x1": 0.1, "y1": 0.2, "x2": 1.7, "y2": -3, "couleur": "#3b82f6", "debut": 12, "fin": 18},
              {"forme": "numero", "x1": 0.5, "y1": 0.5, "numero": 2, "debut": 3, "couleur": "javascript:"},
              {"forme": "texte", "x1": 0.2, "y1": 0.8, "texte": "  Cliquez ici  ", "debut": 3, "fin": 2},
              {"forme": "texte", "x1": 0.2, "y1": 0.8, "texte": "   "}]
    r = client.put(f"/api/centre/admin/contenus/{video['id']}/annotations", json={"annotations": formes, "duree": 15})
    assert r.status_code == 200 and r.json()["nombre"] == 3, r.text
    a = r.json()["annotations"]
    assert [x["forme"] for x in a] == ["texte", "numero", "fleche"]                     # rangées par moment d'apparition
    assert a[1]["couleur"] == "#ef4444" and a[1]["fin"] == 8                           # couleur hors palette refusée ; 5 s par défaut
    assert a[0]["fin"] == 3.5 and a[0]["texte"] == "Cliquez ici"                       # fin avant le début : corrigée
    assert a[0]["taille"] == 2                                                          # taille du texte : moyenne par défaut (lot 512.1)
    assert (a[2]["x2"], a[2]["y2"], a[2]["debut"]) == (1.0, 0.0, 12)                  # ramené dans l'image ; borné à la durée
    assert client.put(f"/api/centre/admin/contenus/{texte['id']}/annotations", json={"annotations": []}).status_code == 400
    assert client.put(f"/api/centre/admin/contenus/{video['id']}/annotations", json={"annotations": [{"forme": "virus", "x1": 0, "y1": 0}]}).status_code == 400
    assert client.put(f"/api/centre/admin/contenus/{video['id']}/annotations", json={"annotations": [{"forme": "cadre"}] * 301}).status_code == 400
    # L'apprenant les reçoit avec le contenu ; il ne peut pas les modifier
    ETAT["utilisateur"] = {"id": _inscrire(client).json()["user"]["id"], "role": "apprenant", "full_name": "BADINI Awa"}
    assert client.get(f"/api/centre/contenus/{video['id']}/acces").json()["annotations"] == a
    assert client.put(f"/api/centre/admin/contenus/{video['id']}/annotations", json={"annotations": []}).status_code == 403


def test_lot5121_taille_du_texte_des_annotations(client):
    """Lot 512.1 : la taille du texte (1 à 4) est gardée, bornée, et ignorée hors texte."""
    salle, tiroir, texte, video = _monter_un_tiroir(client)
    formes = [{"forme": "texte", "x1": .1, "y1": .1, "texte": "A", "taille": 4, "debut": 1},
              {"forme": "texte", "x1": .1, "y1": .2, "texte": "B", "taille": 99, "debut": 2},
              {"forme": "texte", "x1": .1, "y1": .3, "texte": "C", "taille": "xx", "debut": 3},
              {"forme": "cadre", "x1": .1, "y1": .1, "x2": .5, "y2": .5, "taille": 3, "debut": 4}]
    r = client.put(f"/api/centre/admin/contenus/{video['id']}/annotations", json={"annotations": formes, "duree": 15})
    assert r.status_code == 200, r.text
    a = r.json()["annotations"]
    assert [x.get("taille") for x in a] == [4, 4, 2, None]
