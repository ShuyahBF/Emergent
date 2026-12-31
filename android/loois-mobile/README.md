# Loois Mobile — application Android de SAWALI Smart Systems

Application Kotlin / Jetpack Compose (minSdk 26, Android 8+). Publiée sur ShuyahStore.

## Ce qu'elle fait (version 1.0)
- **Appareil** : au premier lancement, elle s'enregistre auprès de SAWALI (état « Interdit »). L'administrateur la renseigne et l'autorise dans
  *Paramètres → « 📱 Appareils Android — Loois mobile »* (utilisateur, zone, base de données, code client, IP vue par le serveur).
- **Connexion** : identifiant et mot de passe Loois, vérifiés chez le client par SAWALI (zone et base imposées par l'administrateur). Aucun mot de passe n'est stocké.
- **Choix de la zone au lancement** (lot M10, version 1.9.0) : un téléphone dont la fiche SAWALI liste des « zones au choix » (téléphone du super-administrateur) affiche l'écran « Choisir la zone » au démarrage ; la zone choisie part dans l'en-tête `X-Zone`, SAWALI la vérifie à chaque appel et la session est liée à cette zone. Bouton « Changer de zone » sur l'écran de connexion. Lot M11 (1.10.0) : choix réservé au profil « Super-administrateur ».
- **Paramètres en lecture seule** (lot M11, version 1.10.0) : mode de connexion et adresse du serveur local réglés par le super-administrateur dans SAWALI (fiche du téléphone), reçus avec le statut. Le profil complet de l'appareil est gardé CHIFFRÉ (Keystore) : sans Internet et sans profil lisible, aucune connexion n'est possible.
- **Lot M13.2 (1.12.2)** : le CODE de la zone connectée s'affiche dans le titre des écrans (« Corrections De Reçus | CMC », Historique De Caisse, Tableau De Bord, menu) ; le message de « Corrections De Reçus » dit ce qui est affiché selon le choix « Reçus à corriger seulement » (tous les reçus : « 130 reçu(s) du jour affichés, dont N à corriger — total »), en cliquant sur Afficher, Actualiser ou en changeant le choix.
- **Lot M13.1 (1.12.1)** : « Connexion Rapide → Clé d'accès → Réactiver » fonctionne : la clé déjà présente n'est plus « exclue » (Android refusait : « One of the excluded credentials exists on the local device ») et la nouvelle remplace l'ancienne (SAWALI, lot 503.3).
- **Lot M13 (1.12.0)** : le bouton « Paramètres » des écrans de connexion n'est visible que sur un téléphone de SUPER-ADMINISTRATEUR ; sur ce téléphone, l'identifiant, les méthodes de connexion rapide (empreinte, Google, clé d'accès) et le secret biométrique sont COMMUNS à toutes les zones : changer de zone de lancement ne redemande pas de les réactiver (côté SAWALI, les liaisons se retrouvent par appareil + méthode + identifiant, sans la zone ; l'identifiant doit exister dans la zone choisie).
- **Lot M12 (1.11.0)** : jusqu'à 5 adresses du serveur local (réglées dans SAWALI), essayées dans l'ordre ; les zones au choix viennent de la liste PARTAGÉE des super-administrateurs (SAWALI, lot 503).
- **Documents de Caisse** (lot M17, version 1.20.0, SAWALI lot 582) : tuile du menu (caisse). Période au choix (366 jours au plus par défaut ; **durée maximale réglable de 7 à 366 jours dans Paramètres → « Documents de caisse : durée maximale »**, préférence de l'appareil, sans passer par SAWALI ni Render ; génération annulable), « Afficher » Tous / Reçus de caisse / Factures d'hospitalisation, format **Excel (.xlsx) ou PDF** : les colonnes sont celles du tableau de Loois Windows (Référence, Patient, N° Dossier, Date/Heure, Réglé, Montant, Part Assuré, Part Assureur, % PEC, Pour, Caissier) avec ligne de totaux. Le fichier est FABRIQUÉ SUR L'APPAREIL (sans bibliothèque : `DocumentsCaisse.kt`) et enregistré tout seul dans Téléchargements / Loois (MediaStore, aucune autorisation ; Android 8-9 : dossier de l'application). Administrateur : « jours sans facture » (durée réglable, 366 jours par défaut) = jours sans aucun reçu ni facture, avec longueur du trou. La lecture se fait par tranches (7 jours de pièces, 15 jours de comptes) via SAWALI (Internet : la passerelle locale ne connaît pas ces routes). À la fin d'une génération, l'application rappelle la procédure de mise à jour des jours sans reçus (campagne « Ressaisie des reçus » de SAWALI, lot 580).
- **Reprise d'une préparation** (lot M22.5, version 1.27.0) : une coupure (réseau, application en arrière-plan) ne fait plus abandonner un document en préparation ; si Android ferme l'application, l'écran « Documents de Caisse » propose « Reprendre » (24 h au plus).
- **Historique de Caisse** : reçus d'un jour (un caissier ne voit que les siens), détail d'un reçu, totaux, colonnes triables ; recherche par numéro (reçu « R-… » ou facture d'hospitalisation « 0461/2026 ») ; caissier, VID, réglé, visé. Le détail montre le montant total, le PPC et les parts assuré / assureur. Le SUPERVISEUR (administrateur de l'espace) peut changer « Réglé », « Visé », la date de vente (jamais après la date du jour, heure conservée) et les deux parts (aucun recalcul automatique : leur somme doit faire le montant total ; confirmation, écriture HFSQL, relecture, journal) : seule écriture de l'application.
- **Corrections de Reçus** (lecture seule) : reçus dont la validité propre à la prestation diffère de celle de la clinique, avec la date d'expiration effective.
- **Réseau** : Internet détecté → SQL distantes via SAWALI ; sinon les **passerelles locales** du client, dont SAWALI donne les adresses et un ticket de 72 h (version 1.1) ; une adresse saisie à la main reste possible. Voir `docs/PASSERELLE_MOBILE.md` du dépôt Loois.

## Pointage d'inventaire hors connexion (lot M9, version 1.8.0)
Ouvert depuis le premier écran (« Pointage d'inventaire »), SANS autorisation de l'appareil ni compte Loois : le commerce est reconnu par le QR code
de l'inventaire (créé sur SAWALI ou dans l'Espace pointage) et par son mot de passe.
- **Une connexion, une seule fois** : scanner le QR code (lecteur intégré, zxing) → mot de passe du commerce → l'inventaire (lieux, produits, langue)
  est gardé dans le téléphone (`filesDir/pointage/<jeton>.json`).
- **Comptage sans Internet** : prénom + lieu, puis dictée (reconnaissance vocale d'Android, hors connexion si le pack de langue est installé ;
  français ou anglais selon le commerce) ou clavier ; le nom du produit s'affiche ; « Suivant » enregistre dans le téléphone, « Annule » retire la dernière.
- **Fichiers** : « Exporter » partage le fichier de pointage du téléphone (Bluetooth, WhatsApp, câble, Fichiers) ; le responsable « Importe » les
  fichiers des autres téléphones : fusion SANS doublon (chaque saisie a un uid), fichier d'un autre inventaire refusé.
- **Envoi à SAWALI** quand une connexion existe : par paquets de 200, chaque saisie garde le prénom, l'appareil et l'heure de qui a compté.
- **Souscription** (lot M9.1, SAWALI lot 500) : le comptage n'est permis que pendant une souscription vérifiée du commerce (semaine, mois, année,
  illimité) ; l'écran « Ma souscription » (clé + mot de passe du commerce) montre l'état, ouvre le clavier du téléphone avec la séquence USSD et envoie
  la référence de la transaction ; expirée : export, fusion et envoi des saisies déjà faites restent possibles.
Code : `Pointage.kt` (logique pure, dictée, fichiers, fusion, textes FR / EN), `PointageVM.kt` (stockage, réseau), `EcransPointage.kt` (écrans).
Tests : `PointageTest.kt` ; contrat `contrat/pointage_acces.json` et `pointage_saisies.json` produits par
`ECRIRE_CONTRAT_ANDROID=1 pytest backend/tests/test_pointage_telephone_routes_lot496.py`.

## Architecture
`Stockage` (réglages + jeton chiffré par le Keystore Android) · `Reseau` (HTTP JSON, adresses autorisées) · `Modeles` (lecture des réponses, formats, tri) · `Etat` (ViewModel) ·
`Ecrans` (Compose). Côté SAWALI : `backend/routes/appareils_android.py` (registre) et `backend/routes/android_loois.py` (API ; requêtes HFSQL préparées côté serveur).
L'application ne contient AUCUNE clé SQL ni requête SQL libre (la seule écriture, « Réglé » / « Visée » / parts d'un reçu par le superviseur, est fabriquée par le serveur : `sql_modifier_recu`) : SAWALI fabrique les requêtes et les fait exécuter par une machine du client (file « SQL à distance »).

## Tests
Aucun test ne contacte SAWALI (`AppViewModel.sansDemarrageReseau`) : sinon chaque test enregistrerait un faux appareil « robolectric » dans le registre de production.
`gradle :app:testDebugUnitTest` — formats, tri, adresses, écrans (Robolectric, sans téléphone) et **contrat avec SAWALI** : les fichiers de `app/src/test/resources/contrat`
sont les vraies réponses du serveur (produites par `backend/tests/test_android_loois_lot475.py`).

## Construire l'APK
Kit Android (SDK 34) + Java 17+. Signature avec la clé PERMANENTE de ShuyahStore, lue dans les variables d'environnement
`ANDROID_KEYSTORE_FILE`, `ANDROID_KEYSTORE_PASSWORD`, `ANDROID_KEY_ALIAS`, `ANDROID_KEY_PASSWORD` (jamais dans le dépôt).
`gradle :app:assembleRelease` → `app/build/outputs/apk/release/app-release.apk`. Sans clé, l'APK est « unsigned » : ne jamais le livrer.
Numérotation : lots de SAWALI = nombres simples (477…) ; lots de Loois Mobile = préfixe M (M1, M2…) ; lots de Loois Windows = préfixe L. À chaque publication : `versionApp`, `codeVersion` et `lotApp` dans `app/build.gradle.kts` sont mis à jour (la date de compilation est automatique).

## Limites connues
- Mode « serveur local » : la passerelle est dans le service Windows Loois (lot L1) ; elle n'a pas encore tourné sur une vraie machine Windows avec HFSQL : à essayer chez un client après `maj.ps1`.
- Corrections de reçus : consultation des données ; pas d'affichage ni de régénération des PDF (champs mémo non transmis par le SQL à distance, PDF corrigés gardés en SQLite sur le réseau local).
- Zones prises en charge : Biolog (`docx=`) et Aizenta (`doc=`) pour la connexion ; la caisse n'existe que pour Biolog. e-Kol : pas encore.
