"""Où les suivis sont gardés : MongoDB Atlas en production, la mémoire pour les tests.
(Équivalent WinDev : un fichier « Suivi » avec sa clé unique « _id ».)"""
import asyncio
from datetime import datetime, timezone


class DepotMemoire:
    """Utilisé par les tests : un simple dictionnaire."""

    def __init__(self):
        self.fiches = {}

    async def preparer(self):
        pass

    async def creer(self, fiche):
        self.fiches[fiche["_id"]] = fiche

    async def lire(self, id_):
        f = self.fiches.get(id_)
        return None if f is None or f["expire"] < datetime.now(timezone.utc) else dict(f)

    async def accepter(self, id_, champs):
        """Vrai seulement pour la PREMIÈRE acceptation."""
        f = self.fiches.get(id_)
        if f is None or f.get("parent"):
            return False
        f.update(champs)
        return True

    async def ouvrir(self, id_, jeton_empreinte):
        """Vrai une seule fois, pour un suivi accepté qui n'a pas encore de jeton de parent."""
        f = self.fiches.get(id_)
        if f is None or not f.get("parent") or f.get("parent_empreinte"):
            return False
        f["parent_empreinte"] = jeton_empreinte
        return True

    async def noter(self, id_, champs):
        self.fiches[id_].update(champs)

    async def compter_invitation(self, id_, maxi):
        """Rang de la nouvelle invitation, ou 0 si le maximum est atteint."""
        f = self.fiches[id_]
        if f.get("invitations", 0) >= maxi:
            return 0
        f["invitations"] = f.get("invitations", 0) + 1
        return f["invitations"]

    async def ajouter(self, id_, points, maxi, expire):
        f = self.fiches[id_]
        f["points"] = (f["points"] + points)[-maxi:]
        f["expire"] = expire

    async def supprimer(self, id_):
        self.fiches.pop(id_, None)

    presse = None                                            # dernier passage des actualités
    compteurs = None

    async def compter(self, nom, maxi, expire):
        """Rang de la nouvelle utilisation, ou 0 si le maximum est atteint."""
        if self.compteurs is None:
            self.compteurs = {}
        if self.compteurs.get(nom, 0) >= maxi:
            return 0
        self.compteurs[nom] = self.compteurs.get(nom, 0) + 1
        return self.compteurs[nom]

    async def rendre(self, nom, n=1):
        self.compteurs[nom] -= n

    async def lire_compteur(self, nom):
        return (self.compteurs or {}).get(nom, 0)

    async def ajouter_au_compteur(self, nom, n, maxi, expire):
        """Ajoute n d'un coup, seulement si le maximum n'est pas dépassé."""
        if self.compteurs is None:
            self.compteurs = {}
        if self.compteurs.get(nom, 0) + n > maxi:
            return False
        self.compteurs[nom] = self.compteurs.get(nom, 0) + n
        return True

    # ----- Essai gratuit : date de début, gardée sans échéance -----
    essais = None

    async def debut_essai(self, cle, maintenant):
        if self.essais is None:
            self.essais = {}
        return self.essais.setdefault(cle, maintenant)

    async def reculer_essai(self, cle, debut):
        self.essais[cle] = min(self.essais[cle], debut)

    # ----- Classes -----
    classes = None

    def _k(self):
        if self.classes is None:
            self.classes, self.partages = {}, {}
        return self.classes

    async def noter_classe(self, id_, champs):
        c = self._k()[id_]
        for cle, valeur in champs.items():
            if "." in cle:
                a, b = cle.split(".", 1)
                c.setdefault(a, {})[b] = valeur
            else:
                c[cle] = valeur

    async def lire_classe(self, id_):
        c = self._k().get(id_)
        return None if c is None else {**c, "membres": [dict(m) for m in c["membres"]]}

    async def classe_par_code(self, code):
        for c in list(self._k().values()):
            if c["code"] == code:
                return await self.lire_classe(c["_id"])
        return None

    async def classes_de(self, compte):
        return [await self.lire_classe(c["_id"]) for c in self._k().values() if any(m["compte"] == compte for m in c["membres"])]

    async def ecrire_classe(self, c):
        self._k()[c["_id"]] = dict(c)

    async def ajouter_membre(self, id_, m):
        self._k()[id_]["membres"] = self._k()[id_]["membres"] + [m]

    async def supprimer_classe(self, id_):
        self._k().pop(id_, None)
        for e in [k for k, v in self.partages.items() if v["classe"] == id_]:
            del self.partages[e]

    async def elements(self, classe, maxi):
        self._k()
        return [dict(e) for e in self.partages.values() if e["classe"] == classe][-maxi:]

    async def element(self, id_):
        self._k()
        return self.partages.get(id_)

    async def ecrire_element(self, e):
        self._k()
        self.partages[e["_id"]] = dict(e)

    async def supprimer_element(self, id_):
        self.partages.pop(id_, None)

    async def noter_score(self, id_, compte, score):
        self.partages[id_]["scores"] = {**self.partages[id_].get("scores", {}), compte: score}

    async def elaguer(self, classe, garder):
        self._k()
        for e in [k for k, v in self.partages.items() if v["classe"] == classe][:-garder]:
            del self.partages[e]

    async def lire_presse(self):
        return self.presse

    async def ecrire_presse(self, donnees):
        self.presse = donnees

    # ----- Comptes des apprenants -----
    comptes = None

    def _c(self):
        if self.comptes is None:
            self.comptes, self.blocs, self.codes = {}, {}, {}
        return self.comptes

    async def lire_tele_fiche(self, id_):
        f = self.__dict__.setdefault("tele_fiches", {}).get(id_)
        return None if f is None else dict(f)

    async def ecrire_tele_fiche(self, fiche):
        self.__dict__.setdefault("tele_fiches", {})[fiche["_id"]] = dict(fiche)

    async def garder_tele_fiches(self, tele, gardees, expire):
        fiches = self.__dict__.setdefault("tele_fiches", {})
        for i in [i for i, f in fiches.items() if f["tele"] == tele and i not in gardees]:
            del fiches[i]
        return {i for i, f in fiches.items() if f["tele"] == tele}

    async def compter_tele_fiches(self, tele):
        return sum(1 for f in self.__dict__.setdefault("tele_fiches", {}).values() if f["tele"] == tele)

    async def effacer_tele_fiches(self, tele):
        await self.garder_tele_fiches(tele, set(), None)

    async def lire_tele(self, id_):
        f = self.__dict__.setdefault("teles", {}).get(id_)
        return None if f is None else dict(f, comptes=list(f["comptes"]))

    async def chercher_tele(self, code):
        return next((dict(f, comptes=list(f["comptes"])) for f in self.__dict__.setdefault("teles", {}).values() if f["code"] == code), None)

    async def ecrire_tele(self, tele):
        self.__dict__.setdefault("teles", {})[tele["_id"]] = dict(tele)

    async def lire_compte(self, id_):
        f = self._c().get(id_)
        return None if f is None else dict(f)

    async def chercher_compte(self, champ, valeur):
        for f in self._c().values():
            v = f
            for morceau in champ.split("."):
                v = (v or {}).get(morceau)
            if v == valeur:
                return dict(f)
        return None

    async def ecrire_compte(self, compte):
        self._c()[compte["_id"]] = dict(compte)

    async def supprimer_compte(self, id_):
        self._c().pop(id_, None)
        for cle in [c for c in self.blocs if c[0] == id_]:
            del self.blocs[cle]

    async def avancer_version(self, id_, base_version, maj):
        f = self._c()[id_]
        if f.get("version", 0) != base_version:
            return 0
        f["version"], f["maj"] = base_version + 1, maj
        return f["version"]

    async def lire_bloc(self, compte, nom):
        self._c()
        return None if (compte, nom) not in self.blocs else {"contenu": self.blocs[(compte, nom)]}

    async def ecrire_bloc(self, compte, nom, contenu):
        self._c()
        self.blocs[(compte, nom)] = contenu

    async def ecrire_photo_partage(self, id_, nom, contenu, expire):
        await self.ecrire_bloc(id_, nom, contenu)

    async def prolonger_photos(self, id_, expire):
        pass                                                 # en mémoire, rien n'expire

    async def garder_blocs(self, compte, noms):
        self._c()
        for cle in [c for c in self.blocs if c[0] == compte and c[1] not in noms]:
            del self.blocs[cle]

    async def tailles(self, compte):
        self._c()
        return {n: len(v) for (c, n), v in self.blocs.items() if c == compte}

    async def ecrire_code(self, empreinte, compte, expire):
        self._c()
        self.codes[empreinte] = {"compte": compte, "expire": expire}

    async def prendre_code(self, empreinte):
        self._c()
        return self.codes.pop(empreinte, None)

    # ----- Identité : réglages, journal, liste des comptes -----
    reglages, lignes = None, None

    async def lire_reglages(self):
        return dict(self.reglages or {})

    async def ecrire_reglages(self, r):
        self.reglages = dict(r)

    securite = None

    async def lire_securite(self):
        return dict(self.securite or {})

    async def ecrire_securite(self, s):
        self.securite = dict(s)

    async def ajouter_journal(self, ligne):
        self.lignes = (self.lignes or []) + [dict(ligne)]

    async def lire_journal(self, maxi):
        return list(reversed(self.lignes or []))[:maxi]

    async def lister_comptes(self):
        return [dict(c) for c in self._c().values()]

    # ----- Statistiques du jour : des NOMBRES seulement -----
    async def statistiques(self, debut, fin):
        comptes = self._c().values()
        maintenant = datetime.now(timezone.utc)
        return {"comptes": len(comptes),
                "nouveaux": sum(1 for c in comptes if debut <= c.get("cree_le", "") <= fin),
                "suivis": sum(1 for f in self.fiches.values() if f.get("parent") and f["expire"] > maintenant),
                "classes": len(self.classes or {}),
                "teles": sum(1 for t in self.__dict__.get("teles", {}).values() if t.get("comptes"))}


class DepotMongo:
    """Collection « suivis » : MongoDB efface tout seul les fiches expirées (index TTL)."""

    def __init__(self, adresse, base="polleni"):
        from motor.motor_asyncio import AsyncIOMotorClient
        bd = AsyncIOMotorClient(adresse, tz_aware=True)[base]
        self.table = bd["suivis"]
        self.tele_fiches = bd["tele_fiches"]                  # révisions déposées pour la télé (30 jours)
        self.teles = bd["teles"]                             # téléviseurs et leur code, gardés pour toujours
        self.presse = bd["presse"]                           # une seule fiche : le dernier passage des actualités
        self.compteurs = bd["compteurs"]                     # quotas (lecture des pages)
        self.comptes, self.blocs, self.codes = bd["comptes"], bd["blocs"], bd["codes_google"]
        self.essais, self.classes, self.partages = bd["essais"], bd["classes"], bd["classe_elements"]
        self.reglages, self.journal = bd["reglages"], bd["journal_identite"]

    async def preparer(self):
        await self.table.create_index("expire", expireAfterSeconds=0)
        await self.compteurs.create_index("expire", expireAfterSeconds=0)
        await self.comptes.create_index("identifiant", unique=True)
        await self.comptes.create_index("google.sub", unique=True, sparse=True)
        await self.blocs.create_index([("compte", 1), ("nom", 1)], unique=True)
        await self.codes.create_index("efface_le", expireAfterSeconds=0)
        await self.blocs.create_index("expire", expireAfterSeconds=0)       # seules les photos de suivi portent cette date
        await self.classes.create_index("code", unique=True)
        await self.classes.create_index("membres.compte")
        await self.partages.create_index([("classe", 1), ("le", -1)])
        await self.comptes.create_index("identite.empreinte", sparse=True)
        await self.journal.create_index("le")
        await self.tele_fiches.create_index("tele")
        await self.tele_fiches.create_index("expire", expireAfterSeconds=0)
        await self.teles.create_index("code", unique=True)     # un code n'est jamais donné deux fois

    async def creer(self, fiche):
        await self.table.insert_one(fiche)

    async def lire(self, id_):
        return await self.table.find_one({"_id": id_, "expire": {"$gt": datetime.now(timezone.utc)}})

    async def accepter(self, id_, champs):
        r = await self.table.update_one({"_id": id_, "parent": None}, {"$set": champs})
        return r.modified_count == 1

    async def ouvrir(self, id_, jeton_empreinte):
        r = await self.table.update_one({"_id": id_, "parent": {"$ne": None}, "parent_empreinte": {"$exists": False}},
                                        {"$set": {"parent_empreinte": jeton_empreinte}})
        return r.modified_count == 1

    async def noter(self, id_, champs):
        await self.table.update_one({"_id": id_}, {"$set": champs})

    async def compter_invitation(self, id_, maxi):
        from pymongo import ReturnDocument
        f = await self.table.find_one_and_update({"_id": id_, "invitations": {"$not": {"$gte": maxi}}},
                                                 {"$inc": {"invitations": 1}}, return_document=ReturnDocument.AFTER)
        return f["invitations"] if f else 0

    async def ajouter(self, id_, points, maxi, expire):
        await self.table.update_one({"_id": id_}, {"$push": {"points": {"$each": points, "$slice": -maxi}}, "$set": {"expire": expire}})

    async def supprimer(self, id_):
        await self.table.delete_one({"_id": id_})

    async def lire_presse(self):
        return await self.presse.find_one({"_id": "dernier"}, {"_id": 0})

    async def ecrire_presse(self, donnees):
        await self.presse.replace_one({"_id": "dernier"}, donnees, upsert=True)

    async def compter(self, nom, maxi, expire):
        from pymongo import ReturnDocument
        from pymongo.errors import DuplicateKeyError
        try:
            f = await self.compteurs.find_one_and_update({"_id": nom, "n": {"$lt": maxi}}, {"$inc": {"n": 1}, "$set": {"expire": expire}},
                                                         upsert=True, return_document=ReturnDocument.AFTER)
        except DuplicateKeyError:                            # la fiche existe et le maximum est atteint
            return 0
        return f["n"]

    async def rendre(self, nom, n=1):
        await self.compteurs.update_one({"_id": nom}, {"$inc": {"n": -n}})

    async def lire_compteur(self, nom):
        f = await self.compteurs.find_one({"_id": nom})
        return (f or {}).get("n", 0)

    async def ajouter_au_compteur(self, nom, n, maxi, expire):
        from pymongo.errors import DuplicateKeyError
        if n > maxi:
            return False
        try:
            await self.compteurs.update_one({"_id": nom, "n": {"$lte": maxi - n}}, {"$inc": {"n": n}, "$set": {"expire": expire}}, upsert=True)
        except DuplicateKeyError:                            # la fiche existe et il ne reste pas assez de place
            return False
        return True

    async def debut_essai(self, cle, maintenant):
        from pymongo import ReturnDocument
        f = await self.essais.find_one_and_update({"_id": cle}, {"$setOnInsert": {"debut": maintenant}}, upsert=True,
                                                  return_document=ReturnDocument.AFTER)
        return f["debut"]

    async def reculer_essai(self, cle, debut):
        await self.essais.update_one({"_id": cle}, {"$min": {"debut": debut}})

    # ----- Classes -----
    async def lire_classe(self, id_):
        return await self.classes.find_one({"_id": id_})

    async def classe_par_code(self, code):
        return await self.classes.find_one({"code": code})

    async def classes_de(self, compte):
        return await self.classes.find({"membres.compte": compte}).to_list(100)

    async def ecrire_classe(self, c):
        await self.classes.replace_one({"_id": c["_id"]}, c, upsert=True)

    async def noter_classe(self, id_, champs):
        await self.classes.update_one({"_id": id_}, {"$set": champs})

    async def ajouter_membre(self, id_, m):
        await self.classes.update_one({"_id": id_}, {"$push": {"membres": m}})

    async def supprimer_classe(self, id_):
        await self.partages.delete_many({"classe": id_})
        await self.classes.delete_one({"_id": id_})

    async def elements(self, classe, maxi):
        return list(reversed(await self.partages.find({"classe": classe}).sort("le", -1).to_list(maxi)))

    async def element(self, id_):
        return await self.partages.find_one({"_id": id_})

    async def ecrire_element(self, e):
        await self.partages.insert_one(e)

    async def supprimer_element(self, id_):
        await self.partages.delete_one({"_id": id_})

    async def noter_score(self, id_, compte, score):
        await self.partages.update_one({"_id": id_}, {"$set": {f"scores.{compte}": score}})

    async def elaguer(self, classe, garder):
        trop = await self.partages.find({"classe": classe}, {"_id": 1}).sort("le", -1).skip(garder).to_list(100)
        if trop:
            await self.partages.delete_many({"_id": {"$in": [e["_id"] for e in trop]}})

    # ----- Comptes des apprenants -----
    async def lire_tele_fiche(self, id_):
        return await self.tele_fiches.find_one({"_id": id_})

    async def ecrire_tele_fiche(self, fiche):
        await self.tele_fiches.replace_one({"_id": fiche["_id"]}, fiche, upsert=True)

    async def garder_tele_fiches(self, tele, gardees, expire):
        await self.tele_fiches.delete_many({"tele": tele, "_id": {"$nin": list(gardees)}})
        await self.tele_fiches.update_many({"tele": tele}, {"$set": {"expire": expire}})
        return {f["_id"] async for f in self.tele_fiches.find({"tele": tele}, {"_id": 1})}

    async def compter_tele_fiches(self, tele):
        return await self.tele_fiches.count_documents({"tele": tele})

    async def effacer_tele_fiches(self, tele):
        await self.tele_fiches.delete_many({"tele": tele})

    async def lire_tele(self, id_):
        return await self.teles.find_one({"_id": id_})

    async def chercher_tele(self, code):
        return await self.teles.find_one({"code": code})

    # ----- Statistiques du jour : cinq comptages indépendants, lancés ensemble -----
    async def statistiques(self, debut, fin):
        noms = ("comptes", "nouveaux", "suivis", "classes", "teles")
        nombres = await asyncio.gather(
            self.comptes.count_documents({}),
            self.comptes.count_documents({"cree_le": {"$gte": debut, "$lte": fin}}),
            self.table.count_documents({"parent": {"$ne": None}, "expire": {"$gt": datetime.now(timezone.utc)}}),
            self.classes.count_documents({}),
            self.teles.count_documents({"comptes.0": {"$exists": True}}))
        return dict(zip(noms, nombres))

    async def ecrire_tele(self, tele):
        await self.teles.replace_one({"_id": tele["_id"]}, tele, upsert=True)

    async def lire_compte(self, id_):
        return await self.comptes.find_one({"_id": id_})

    async def chercher_compte(self, champ, valeur):
        return await self.comptes.find_one({champ: valeur})

    async def ecrire_compte(self, compte):
        await self.comptes.replace_one({"_id": compte["_id"]}, compte, upsert=True)

    async def supprimer_compte(self, id_):
        await self.blocs.delete_many({"compte": id_})
        await self.comptes.delete_one({"_id": id_})

    async def avancer_version(self, id_, base_version, maj):
        r = await self.comptes.update_one({"_id": id_, "version": base_version}, {"$set": {"version": base_version + 1, "maj": maj}})
        return base_version + 1 if r.modified_count == 1 else 0

    async def lire_bloc(self, compte, nom):
        return await self.blocs.find_one({"compte": compte, "nom": nom})

    async def ecrire_bloc(self, compte, nom, contenu):
        await self.blocs.update_one({"compte": compte, "nom": nom}, {"$set": {"contenu": contenu, "taille": len(contenu)}}, upsert=True)

    async def ecrire_photo_partage(self, id_, nom, contenu, expire):
        await self.blocs.update_one({"compte": id_, "nom": nom}, {"$set": {"contenu": contenu, "taille": len(contenu), "expire": expire}}, upsert=True)

    async def prolonger_photos(self, id_, expire):
        await self.blocs.update_many({"compte": id_}, {"$set": {"expire": expire}})

    async def garder_blocs(self, compte, noms):
        await self.blocs.delete_many({"compte": compte, "nom": {"$nin": list(noms)}})

    async def tailles(self, compte):
        return {b["nom"]: b.get("taille", 0) async for b in self.blocs.find({"compte": compte}, {"nom": 1, "taille": 1})}

    async def ecrire_code(self, empreinte, compte, expire):
        await self.codes.insert_one({"_id": empreinte, "compte": compte, "expire": expire,
                                     "efface_le": datetime.fromtimestamp(expire, timezone.utc)})

    async def prendre_code(self, empreinte):
        return await self.codes.find_one_and_delete({"_id": empreinte})

    async def lire_reglages(self):
        return await self.reglages.find_one({"_id": "acces"}, {"_id": 0}) or {}

    async def ecrire_reglages(self, r):
        await self.reglages.replace_one({"_id": "acces"}, r, upsert=True)

    async def lire_securite(self):
        return await self.reglages.find_one({"_id": "securite"}, {"_id": 0}) or {}

    async def ecrire_securite(self, s):
        await self.reglages.replace_one({"_id": "securite"}, s, upsert=True)

    async def ajouter_journal(self, ligne):
        await self.journal.insert_one(dict(ligne))

    async def lire_journal(self, maxi):
        return await self.journal.find({}, {"_id": 0}).sort("le", -1).to_list(maxi)

    async def lister_comptes(self):
        return await self.comptes.find({}, {"sessions": 0, "preuve": 0, "sel": 0}).to_list(5000)
