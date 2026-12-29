import base64
import re

from fastapi.testclient import TestClient

from pollen_i.depot import DepotMemoire
from pollen_i.serveur import creer_application

PHOTO = base64.b64encode(b"\xff\xd8\xff\xe0photo").decode()


def _compte(c, numero):
    return {"X-Jeton": c.post("/api/comptes", json={"identifiant": numero, "preuve": "a" * 64, "accord_parent": True}).json()["jeton"]}


def test_tele_reliee_une_fois_puis_revisions():
    depot = DepotMemoire()
    c = TestClient(creer_application(depot))
    moi, autre = _compte(c, "70000051"), _compte(c, "70000052")
    tv = c.post("/api/tv").json()
    cote_tele, racine = {"X-Jeton": tv["jeton"]}, f"/api/tv/{tv['id']}"
    assert len(tv["code"]) == 6 and c.get("/tv").status_code == 200
    assert c.post("/api/tv/appairer", json={"code": tv["code"]}).status_code == 401                 # compte exigé
    assert c.post("/api/tv/appairer", headers=moi, json={"code": tv["code"]}).json() == {"id": tv["id"], "code": tv["code"]}
    assert c.get("/api/tv/mienne", headers=moi).json()["code"] == tv["code"]                        # gardée dans le compte

    dossier = {"dossier": {"cours": [{"id": 1, "texte": "Le cycle de l'eau"}]}, "images": ["p1"]}
    assert c.put(f"{racine}/dossier", headers=autre, json=dossier).status_code == 404               # pas reliée à ce compte
    assert c.put(f"{racine}/dossier", headers=moi, json=dossier).json()["manquantes"] == ["p1"]
    assert c.put(f"{racine}/image/p1", headers=moi, json={"image": "aGVsbG8="}).status_code == 422
    assert c.put(f"{racine}/image/p1", headers=moi, json={"image": PHOTO}).status_code == 200
    assert c.put(f"{racine}/dossier", headers=moi, json=dossier).json()["manquantes"] == []
    assert c.get(f"{racine}/dossier", headers=moi).status_code == 404                               # secret propre à la télé

    # Redémarrage du serveur : code, liaison et révisions sont toujours là, téléphone éteint
    c2 = TestClient(creer_application(depot))
    etat = c2.get(racine, headers=cote_tele).json()
    assert etat["code"] == tv["code"] and etat["appaire"] and etat["version"] > 0
    assert c2.get(f"{racine}/dossier", headers=cote_tele).json()["dossier"]["cours"][0]["texte"] == "Le cycle de l'eau"
    assert c2.get(f"{racine}/image/p1", headers=cote_tele).json()["image"] == PHOTO
    assert c2.put(f"{racine}/dossier", headers=moi, json=dossier).json()["allumee"] is True

    # « Oublier » efface les révisions ; le code reste à cette télé et n'est pas redonné
    assert c2.delete(racine, headers=moi).status_code == 200
    assert c2.get(f"{racine}/dossier", headers=cote_tele).json()["dossier"] is None
    assert c2.get(f"{racine}/image/p1", headers=cote_tele).status_code == 404
    assert c2.post("/api/tv").json()["code"] != tv["code"]
    assert c2.get(racine, headers=cote_tele).json()["code"] == tv["code"]


def test_la_tele_suit_le_telephone_seulement_si_elle_le_demande():
    c = TestClient(creer_application(DepotMemoire()))
    moi, autre = _compte(c, "70000061"), _compte(c, "70000062")
    tv = c.post("/api/tv").json()
    cote_tele, racine = {"X-Jeton": tv["jeton"]}, f"/api/tv/{tv['id']}"
    c.post("/api/tv/appairer", headers=moi, json={"code": tv["code"]})
    ou = {"ecran": "jour", "jour": 3}
    # Sans la bascule, rien n'est gardé ; le téléphone ne peut pas l'activer à la place de la télé
    assert c.put(f"{racine}/ou", headers=moi, json=ou).json()["suivre"] is False
    assert c.put(f"{racine}/suivre", headers=moi, json={"suivre": True}).status_code == 403
    assert c.put(f"{racine}/suivre", headers=cote_tele, json={"suivre": True}).status_code == 200
    assert c.get("/api/tv/mienne", headers=moi).json()["suivre"] is True
    assert c.put(f"{racine}/ou", headers=autre, json=ou).status_code == 404
    assert c.put(f"{racine}/ou", headers=moi, json={"ecran": "journal"}).status_code == 422          # page inconnue ou privée
    assert c.put(f"{racine}/ou", headers=moi, json=ou).json()["suivre"] is True
    etat = c.get(racine, headers=cote_tele).json()
    assert etat["ou"]["ecran"] == "jour" and etat["ou"]["jour"] == 3 and etat["ou_version"] > 0
    # Miroir du téléphone : le tri, la hauteur de défilement, la taille du texte et le filtre de chapitre suivent aussi
    miroir = {"ecran": "matieres", "tri": 2, "sens": -1, "defile": 640}
    assert c.put(f"{racine}/ou", headers=moi, json=miroir).json()["suivre"] is True
    recu = c.get(racine, headers=cote_tele).json()["ou"]
    assert (recu["ecran"], recu["tri"], recu["sens"], recu["defile"]) == ("matieres", 2, -1, 640)
    assert c.put(f"{racine}/ou", headers=moi, json={"ecran": "progression", "matiere": 3, "chapitre": "L'eau", "tri": 1, "sens": 1}).json()["suivre"] is True
    assert c.get(racine, headers=cote_tele).json()["ou"]["ecran"] == "progression"
    lecture = {"ecran": "lecture", "page": 4, "taille": 24, "chapitre": "L'eau", "matiere": 1}
    assert c.put(f"{racine}/ou", headers=moi, json=lecture).json()["suivre"] is True
    assert c.get(racine, headers=cote_tele).json()["ou"]["taille"] == 24
    for faux in ({"ecran": "matieres", "tri": 9}, {"ecran": "lecture", "taille": 200}, {"ecran": "pages", "chapitre": "x" * 81}, {"ecran": "jour", "defile": 1001}):
        assert c.put(f"{racine}/ou", headers=moi, json=faux).status_code == 422
    # « Arrêter » sur le téléphone : la bascule se remet à zéro
    assert c.put(f"{racine}/suivre", headers=autre, json={"suivre": False}).status_code == 404
    assert c.put(f"{racine}/suivre", headers=moi, json={"suivre": False}).status_code == 200
    etat = c.get(racine, headers=cote_tele).json()
    assert etat["suivre"] is False and etat["ou"] is None


def test_la_page_de_confidentialite_est_publique_et_la_tele_propose_une_demonstration():
    c = TestClient(creer_application(DepotMemoire()))
    regles = c.get("/tv/confidentialite")
    assert regles.status_code == 200 and "30 jours" in regles.text and "30 days" in regles.text
    tele = c.get("/tv").text
    # Sans téléphone relié, la télé offre une démonstration (données inventées) et sa page de confidentialité
    assert "Voir Une Démonstration" in tele and "Confidentialité" in tele and "function DEMO()" in tele


def test_une_tele_restee_sur_une_ancienne_page_se_recharge_et_un_ecran_inconnu_n_ouvre_pas_plus():
    # Constat du 29/12/2026 : télé ouverte avant le déploiement + téléphone à jour = « Progression » ouvrait « Plus »
    client = TestClient(creer_application(DepotMemoire()))
    page = client.get("/tv").text
    marque = re.search(r"var PAGE = '([0-9a-f]{12})'", page)
    assert marque and "__EMPREINTE_PAGE__" not in page
    t = client.post("/api/tv").json()
    etat = client.get("/api/tv/" + t["id"], headers={"X-Jeton": t["jeton"]}).json()
    assert etat["page"] == marque.group(1)                      # la même empreinte dans la page et dans l'interrogation
    assert "r.page !== PAGE" in page and "window.location.reload()" in page
    assert "else if (e === 'accueil') { onglet = 'plus'" in page and "else return;" in page


def test_le_defilement_du_telephone_est_applique_aussi_sur_un_ancien_navigateur_et_reste_visible():
    # Constat du 29/12/2026 sur une télé webOS 3.9 : le téléphone envoyait bien sa hauteur, la télé ne bougeait pas
    page = TestClient(creer_application(DepotMemoire())).get("/tv").text
    assert "document.body.scrollTop = y" in page and "function hauteurPage()" in page     # « body » défile sur un ancien navigateur
    assert "setTimeout(placer, 1200)" in page and "if (suit && defileVoulu) placer();" in page   # repris après les images
    assert "defileFait = '↕ '" in page                                                     # la hauteur reçue s'affiche dans la ligne d'état
    # Second constat : le pourcentage s'affichait mais l'écran restait immobile -> la page est déplacée elle-même si la fenêtre ne défile pas
    assert "function allerA(y)" in page and "translateY(-" in page and "window.scrollBy" not in page


def test_barre_du_haut_zoom_borne_et_a_propos():
    # Demandes du 29/12/2026 : logo, zoom de 60 à 100 %, coccinelle pour « Suivre mon téléphone », quitter, nom de l'apprenant suivi, « À Propos »
    page = TestClient(creer_application(DepotMemoire())).get("/tv").text
    assert "ZOOM_MAX = 100, ZOOM_MIN = 60" in page and "zoomer(-10)" in page and "zoomer(10)" in page
    assert "coccinelle(suit)" in page and "'Suivre mon téléphone'" in page      # le libellé reste lu par les lecteurs d'écran (aria-label)
    assert "#barre .b.nu{background:none" in page                               # coccinelle et « Quitter » sans fond
    assert "var corps = couleurs ? '#E53935' : 'none'" in page.replace("trait = couleurs ? '#111111' : '#FFFFFF', corps", "var corps")   # en couleurs seulement quand la télé suit
    assert "picto('nu', '', 'Quitter Pollen-i', quitter).innerHTML = SORTIE" in page and "dossier.eleve" in page and "var LOGO = '<svg" in page
    assert "window.PolleniTele.quitter()" in page                              # Android TV : le bouton « Quitter » passe par le pont de l'application
    assert "'WhatsApp : +226 25 65 81 65'" in page                             # contact de Liluvine donné par le propriétaire
    # Android TV (application 1.0.2) : petite fenêtre et démarrage automatique, seulement si l'application offre son pont
    assert "PONT.peutPip()" in page and "PONT.pip()" in page and "function basculerDemarrage()" in page and "'Démarrage Automatique'" in page
    assert "tuile('ℹ️', 'À Propos'" in page and "© 2026 SAWALI SMART SYSTEMS SARL" in page and "contact@sawalismartsystems.com" in page


def test_la_demonstration_montre_plusieurs_pages_de_cours_illustrees():
    # Constat du 29/12/2026 : la démonstration ne montrait qu'une page, sans illustration
    page = TestClient(creer_application(DepotMemoire())).get("/tv").text
    exemple = page[page.index("function DEMO()"):page.index("// ---------- Confidentialité")]
    assert len(re.findall(r"\{ id: \d, matiere: \d, chapitre:", exemple)) >= 7
    for n in range(1, 7):
        assert "image: 'demo%d'" % n in exemple and "images.demo%d = page(" % n in page
    assert "http" not in page[page.index("function imagesDemo()"):page.index("function quitterDemo()")].replace("http://www.w3.org/2000/svg", "")   # aucun fichier pris sur le réseau
