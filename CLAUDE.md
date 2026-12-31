# Règles permanentes du propriétaire (ShuyahBF)

Ces règles s'appliquent à TOUS les sites, projets et applications, existants
(SAWALI, Ster, adLyn, beAuthentik, …) et futurs. Elles font partie de la
méthode de travail par défaut, sans qu'il soit nécessaire de les redemander.

## Livraison et déploiement
- Après chaque mise à jour prête pour Render : fusionner automatiquement,
  puis informer le propriétaire dans le chat ET par e-mail HTML
  (jfrancois.ouoba@gmail.com) : date et heure, identification (dépôt, branche,
  commit, version, lot), périmètre, comment vérifier, à activer, points
  d'attention, reste à faire.
- Commits : auteur ET committer `ShuyahBF <jfrancois.ouoba@gmail.com>`,
  messages et commentaires en français, aucune mention d'IA ni de Co-Authored-By.
- Commentaires clairs sur chaque bloc de code (le propriétaire vient de WinDev).
- Ne jamais commiter, afficher ni envoyer de secret (clés, mots de passe,
  chaînes de connexion) : ils vont uniquement dans les variables
  d'environnement, saisies par le propriétaire.

## Version et lot (règles 1 et 2)
1. À chaque déploiement, le numéro de version ET le numéro de lot sont mis à
   jour (jamais une constante figée qui n'est plus incrémentée).
2. Affichage de la version (règle du 04/10/2026) :
   - page de connexion ET portail (barre latérale, en-tête ou pied de page de
     toutes les pages connectées) : « Version X · déployée le JJ/MM/AAAA HH:MM »
     (ex. « Version 1.84 · déployée le 04/10/2026 01:35 »), sans lot ni commit ;
   - pages d'administration / paramétrage : libellé complet
     « Version X · Lot N · commit · déployée le JJ/MM/AAAA HH:MM »
     (ex. « Version 1.84 · Lot 57.1 · 252c6a7 · déployée le 04/10/2026 01:35 ») ;
   - date/heure au format français court
     (`toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" })`).
   - SAWALI : fonction `libelleVersion(version, detaille)` et composant
     `BandeauVersion` dans `frontend/src/components/EtatConnexion.jsx`
     (libellé détaillé affiché en haut de /admin/settings).
- Une seule source par plateforme :
  - SAWALI : `backend/lot.py` (LOT, LOT_LIBELLE), exposé par `/api/version` ;
    version = compteur de déploiements `1.N`. Modifier `lot.py` à chaque
    déploiement force aussi le redéploiement du serveur (Render ne redéploie
    un service à `rootDir` que si un fichier de son dossier change).
  - Ster : `frontend/src/version.js` (VERSION +1 à chaque déploiement,
    LOT = numéro de la PR fusionnée).
  - adLyn, beAuthentik : même principe (lot = numéro de la PR fusionnée).
- Nouveau projet : prévoir dès le départ cette source unique et l'affichage.

## Nouveautés à chaque lot (règle 5, 06/10/2026 : « Ça doit être systématique ! »)
- À CHAQUE lot déployé, la page Paramètres (AdminSettings) présente sa carte « Nouveautés » :
  - SAWALI : ajouter une entrée dans `backend/nouveautes.py` avec le MÊME numéro que `backend/lot.py`
    (titre, description d'une ligne, date, `rubrique` = titre exact de la rubrique des Paramètres ou
    `lien` = écran à ouvrir). Le test `tests/test_regle_nouveautes.py` échoue si le lot courant n'a pas sa carte.
  - Une nouveauté située sur un autre écran a aussi sa carte (clic = ouverture de l'écran).
- Même principe sur toute plateforme qui possède une page de paramètres / nouveautés.

## Tableaux (règle 3)
- Règle du 29/10/2026 : les NOMBRES (quantités, montants, pourcentages) sont TOUJOURS alignés à DROITE, en-tête de colonne compris (écran : `text-right tabular-nums` ; PDF reportlab : style de paragraphe `alignment=2`).
- Sur TOUT tableau : ligne survolée = fond bleu clair transparent
  (`rgba(56, 189, 248, 0.16)`) ; ligne sélectionnée = fond orange clair
  (`#f6a35b`) avec police BLEU NUIT (`#0A1E3D`, contraste 7,7:1) — règle modifiée le 28/10/2026 : l'ancienne police blanche n'avait que 2:1
  de contraste (illisible).
- Mise en œuvre globale dans le CSS de chaque plateforme ; une ligne est
  sélectionnée si elle porte `ligne-selectionnee`, `aria-selected="true"`,
  `data-selected="true"`, ou si la case à cocher de sa première cellule est cochée.

## Boutons côte à côte (règle 8, 15/10/2026 : « Tous les boutons se ressemblent… La mise en évidence des boutons de cette manière devient une règle »)
- Des boutons placés côte à côte se distinguent par un MINCE FILET de couleur différente qui entoure chaque bouton
  (bleu, vert, orange, violet, rose, cyan, à tour de rôle) ; un bouton seul n'est pas concerné.
- Mise en œuvre (SAWALI) : classe `boutons-distincts` sur le conteneur de la rangée (règle dans `frontend/src/index.css`,
  enfants directs `button` / `a[role="button"]`). Toute rangée de boutons créée ou modifiée la reçoit ; les rangées
  d'icônes, d'onglets ou de pagination n'en ont pas besoin. Même principe sur toute autre plateforme.
- Les écrans importants (alertes à traiter, encadrés d'action) se placent EN HAUT de la page, jamais enfouis dans une section.

## Collections MongoDB : nouvelles collections PERMISES (propriétaire, 28/11/2026 : « Pour les collections MongoDB tu peux en créer des nouvelles. Depuis cette règle j'ai changé mon service MongoDB »)
- L'ancienne contrainte « aucune nouvelle collection (cluster MongoDB plein) » est LEVÉE : le service MongoDB a changé. Une fonction qui a besoin de
  ses propres données crée ses collections (avec leurs index : règle 7) au lieu de ranger des fiches dans `settings`.
- Les mentions « aucune nouvelle collection » des lots plus anciens (ci-dessous) décrivent le choix fait à l'époque ; elles ne s'imposent plus aux nouveaux lots.
- Premier lot concerné : 497 (pointage d'inventaire par téléphone : `pointage_inventaires`, `pointage_saisies`, `pointage_structures`).

## Parallélisation automatique des traitements (règle du propriétaire, 12/12/2026 : « parallélise automatiquement tous traitements/tâches qui le peuvent »)
- Tout traitement ou tâche dont les parties sont INDÉPENDANTES (lectures de base, comptages, appels à des services, calculs) est lancé EN PARALLÈLE dès sa conception : serveur Python = `asyncio.gather(...)` (avec `return_exceptions=True`
  quand une lecture qui échoue ne doit pas casser les autres) ; jamais une suite de `await` l'un après l'autre quand rien ne les lie. Même principe côté site (`Promise.all`) et en tâche de fond (`asyncio.create_task`).
- On ne parallélise PAS ce qui dépend d'un résultat précédent, ni des écritures qui doivent rester ordonnées (numérotation, solde, transaction) ; deux écritures sur la même fiche restent en série.
- Un code existant que l'on retouche et qui enchaîne des lectures indépendantes est parallélisé au passage. Modèles : `backend/consignes_stats.py` (6 lectures ensemble), `routes/liluvine_wa_autoreply.py` (contexte du compte + RAG métier, base de connaissances + mémoire Qdrant, lectures de consignes).
- Cette règle prolonge la règle 7 (chargement des pages et gros calculs) : elle vaut pour TOUTES les plateformes, existantes ou à venir.

## Outils de maintenance et d'analyse (règle 9, 17/10/2026 : « règle ultra importante »)
Le propriétaire vient de WinDev : il ne maîtrise ni Python ni PowerShell et préfère les interfaces graphiques.
- NE JAMAIS lui concevoir d'outil de maintenance ou d'analyse qui demande le moins du monde de manipuler Python, PowerShell ou Visual Studio.
- Privilégier une INTERFACE GRAPHIQUE dans la plateforme : rubrique des Paramètres avec un bouton, puis tableau, graphiques et export CSV.
  Calcul en arrière-plan (règle 7), lecture seule par défaut, accès réservé au bon rôle.
  Modèle : « Audit des collections MongoDB » (lot 225, `backend/routes/audit_collections_mongo.py`).
- Si PowerShell est vraiment inévitable (action sur un poste Windows, sans interface possible) : TOUT dans UN SEUL fichier de commandes
  (.ps1) prêt à l'emploi, commenté bloc par bloc, accompagné d'un mode d'emploi détaillé (où l'enregistrer, comment le lancer,
  ce qu'il affiche, que faire en cas d'erreur). Secrets saisis à l'écran, jamais écrits dans un fichier ni dans le chat.
- Un outil à usage unique (script Python, suite de commandes à enchaîner) n'est PAS une réponse acceptable.

## Listes finies = listes déroulantes (règle 10, 17/10/2026)
- Dès que l'ensemble des valeurs possibles est fini et connu (opérateurs, pays, rôles, statuts, catégories, devises, modes de
  paiement…), le champ est une LISTE DÉROULANTE, jamais une saisie libre ni une grille de grosses cartes.
- Si un nouveau choix doit rester possible, ajouter en fin de liste « Autre… » qui ouvre une saisie libre, seulement dans ce cas.
- Une valeur déjà enregistrée mais absente de la liste reste sélectionnable (jamais de perte de donnée à l'édition).
- Même principe sur toute plateforme, existante ou à venir.

## Fenêtres modales dimensionnées (règle 11, 17/10/2026 : « comme pour beAuthentik et adLyn »)
- Sur PC comme sur mobile, une fenêtre modale n'est jamais exagérément grande : largeur 28 rem au plus (`max-w-md`), 36 rem pour un
  formulaire à plusieurs colonnes (`max-w-xl`), hauteur 85 % de l'écran au plus (`max-h-[85dvh]`) avec défilement DANS la fenêtre.
- Sur mobile : feuille collée en bas ou fenêtre centrée avec marge, jamais plein écran sauf besoin réel (scanner, aperçu).
- Un seul composant de modale par plateforme (ex. `components/Modal.jsx`) porte ces dimensions ; les écrans ne les redéfinissent pas.

## Attentes et chargements
- Toute attente longue (connexion, recherche…) affiche un toast « Patientez… »
  et une jauge circulaire transparente (arc qui tourne), comme sur SAWALI.

## Présence auprès de SAWALI (règle 4)
- Toute plateforme ou application que nous créons et déployons (application
  Windows / WinDev, service Windows, serveur web…) a l'OBLIGATION de déclarer
  sa présence à SAWALI, dès sa première version :
  - `POST https://api.sawalismartsystems.com/api/presence-logiciel` au
    démarrage puis toutes les 5 minutes ;
  - corps JSON : `application`, `version`, `deploye_le`, `machine`,
    `utilisateur`, `site`, `systeme`, `demarre_le` (seuls `application`,
    `version` et `machine` sont obligatoires) ;
  - en-tête facultatif `X-Cle-Loois` (clé du support, `LOOIS_SUPPORT_CLE`)
    pour un poste « vérifié » ;
  - envoi en arrière-plan, JAMAIS bloquant ; aucun secret ni donnée
    patient / élève dans le signal.
- Suivi : SAWALI → Plateformes en temps réel → « Postes Windows — versions
  déployées » (poste en ligne si signal < 12 min, version à mettre à jour).
- Modèles : Loois `Loois/Services/PresenceLoois.cs` (C#) ; WinDev : procédure
  `SignalPresenceSawali` + `TimerSys` (envoyée par e-mail le 06/10/2026).

## Dépôts GitHub des plateformes (règle permanente du propriétaire, 14/10/2026 : « rends-les permanents quelles que soient les sessions »)
Tous les dépôts sont sous le compte GitHub `ShuyahBF`. Quand une demande nomme une plateforme, utiliser CE tableau sans
le redemander. Dépôt absent de la session : `list_repos` (requête « ShuyahBF »), puis `add_repo` (accès « push » pour
modifier), cloner UNE fois (`git clone --depth 1`, délai généreux), puis `register_repo_root`.

| Plateforme | Dépôt | Branche de base / déploiement |
|---|---|---|
| SAWALI | `ShuyahBF/Emergent` | PR vers `render-production` (Render y déploie) |
| ZandGo | `ShuyahBF/zandgo` | `main` |
| Portail e-Kol (élèves et parents) | `ShuyahBF/ekol-portail` | `main` |
| adLyn | `ShuyahBF/telecom-boutique` | `main` |
| beAuthentik | `ShuyahBF/site-meetafrican` | `main` |
| ALBARKA | `ShuyahBF/albarka-portal` | PR vers `render-production` (Render y déploie) |
| Ster (= DentalCare, confirmé par le propriétaire le 14/10/2026) | `ShuyahBF/dentalcare` | `main` |
| Loois (logiciel Windows) et sa mise à jour | `ShuyahBF/Loois`, `ShuyahBF/Loois-MAJ` | `main` |
| Aizenta (analyse qualité des stocks) | `ShuyahBF/Aizenta-Analyse-Qualit-Gestion-Stocks` | voir ses règles |
| BF Mobility (VTC) | `ShuyahBF/sawali-bfmobility` | `main` |
| auRor (= mobile-payments : paiements mobiles, séquences USSD des opérateurs) | `ShuyahBF/Claude` (dossiers `mobile-payments-web` et `mobile-payments-app`) | voir ses règles |

auRor et mobile-payments désignent la MÊME plateforme (précisé par le propriétaire le 14/11/2026) : ses séquences USSD sont la source de référence ; toute copie dans une autre plateforme (ex. SAWALI, paiement au comptoir des officines) doit être corrigée en même temps.

Autres dépôts utiles : `ShuyahBF/Claude` (règles techniques, `TECHNICAL_RULES.md`), `ShuyahBF/reglesmetier_claude` (règles métier).
Dépôt refusé par le contrôle d'accès de la session (ex. `shuyah-mirror`) : ne pas insister, le dire au propriétaire.

## Chargement des pages et gros calculs (règle 7, 15/10/2026 : « C'est une RÈGLE ! »)
Constat e-Kol (lots 33 à 36) : le tableau de bord mettait 37 s en moyenne (jusqu'à 87 s) ; après correction, moins de 1 s.
Cette méthode s'applique à TOUTES les plateformes et à tout projet à venir, dès la première version.
- **Mesurer d'abord** : chaque appel au serveur note sa durée (journal des accès, route « Appels les plus lents » : moyenne,
  5 derniers, dernier, maximum). On corrige la route réellement lente, jamais au hasard. Tout nouveau projet prévoit cette mesure.
- **Jamais d'appel à un service externe lent ou limité DANS la requête d'une page** (géolocalisation d'IP, SMS, WhatsApp, API
  tierce, envoi d'e-mail…) : il part en ARRIÈRE-PLAN (`asyncio.create_task`, tâche planifiée), la page répond tout de suite avec
  la valeur connue ou « en cours d'identification », et le résultat est gardé en cache pour l'affichage suivant.
- **Jamais de boucle N+1** (une lecture de base PAR élève / client / ligne) : lire EN BLOC (une requête par collection, ou une
  agrégation) puis regrouper en mémoire.
- **Gros calculs** (statistiques, totaux, situations, tableaux de bord) : lectures indépendantes lancées EN PARALLÈLE
  (`asyncio.gather`) ; calcul lourd (> 1 s) = cache court (ex. 60 s) ou pré-calcul planifié, jamais refait à chaque clic.
- **Authentification et droits** : lire compte et droits en même temps, pas l'un après l'autre.
- **Index** sur tout filtre fréquent (école/site, type, date) : jamais de parcours complet d'une collection dans une requête de page.
- **Objectif** : toute route d'affichage répond en moins de 1 s côté serveur. Au-delà, on corrige AVANT de livrer ; un appel
  externe en arrière-plan reçoit un test qui prouve que la requête n'attend pas.
- **Écran** : afficher d'abord ce qui est prêt ; une section lente ne doit pas bloquer le reste de la page (chargement séparé).

## Outils de la session et comptes rendus par e-mail (règle 12, 17/10/2026 : « ajoute cette règle partout »)
- **Outils différés** : dans une session, les outils des connecteurs (Gmail, Google Drive, Agenda, Render, GitHub…) apparaissent par leur NOM
  seulement ; ils ne sont utilisables qu'après les avoir chargés avec ToolSearch. AVANT de dire qu'un outil manque, le CHERCHER avec ToolSearch
  (ex. « gmail send message », « google drive create file »). Ne jamais conclure « je n'ai pas l'outil » sans cette recherche.
- **Compte rendu par e-mail** : après chaque livraison, envoyer l'e-mail HTML à jfrancois.ouoba@gmail.com avec l'outil Gmail
  (`mcp__Gmail__send_message`, champ `htmlBody`) : date et heure, identification (dépôt, lot, commit), périmètre, comment vérifier, à activer,
  points d'attention, reste à faire. Ce n'est pas un envoi « à un tiers » : le propriétaire l'a demandé de façon permanente (règle « Livraison et déploiement »).
- **Google Drive** : disponible pour déposer ou lire des documents si le propriétaire le demande ; jamais de secret dans un document.

## Exemples d'identification dans les formulaires (règle 13, 06/11/2026)
- Dans TOUT formulaire où la personne s'identifie (nom, e-mail), les exemples affichés sont LOCAUX : nom « BADINI Awa » (NOM puis prénom) et
  e-mail Gmail « awa.badini@gmail.com ». Jamais « Jean Dupont », « Prénom Nom » ni « @entreprise.fr / @exemple.com ».
- SAWALI : constantes uniques `EXEMPLE_NOM` / `EXEMPLE_EMAIL` dans `frontend/src/lib/exemplesIdentite.js`, importées par chaque formulaire.
  Même principe sur toute plateforme (une seule source par plateforme).

## Compte rendu par e-mail : TOUJOURS, même pour un ajout ou une correction insignifiante (règle du propriétaire, 14/11/2026)
- Après CHAQUE livraison, sans exception de taille (petite correction, changement de libellé, simple règle ajoutée au CLAUDE.md), envoyer l'e-mail HTML de
  compte rendu à jfrancois.ouoba@gmail.com (`mcp__Gmail__send_message`, champ `htmlBody`) : date et heure, identification (dépôt, branche, commit, lot),
  périmètre, comment vérifier, à activer, points d'attention, reste à faire. Ne jamais attendre que le propriétaire le demande.
- Cette règle précise la règle « Livraison et déploiement » ; elle vaut aussi pour les recettes et vérifications faites sans changement de code.

## Pictogrammes sur toutes les actions et enregistrement jamais « deviné » (règle 15, 14/11/2026 : « C'est une règle importante »)
- **Toute action possible** dans un bloc, une page ou une fenêtre (enregistrer, modifier, supprimer, annuler, fermer, ouvrir, actualiser, ajouter, choisir, utiliser, exporter…)
  porte un **PICTOGRAMME** accompagné d'une légende courte. Jamais de bouton sans pictogramme, ni d'action cachée dans un simple texte souligné. Dans une ligne de tableau
  répétée, le pictogramme seul est admis s'il a une info-bulle et un libellé d'accessibilité.
- **Ne JAMAIS laisser l'utilisateur deviner** qu'en changeant de champ (sortie du champ, bascule, liste) les données sont enregistrées. Deux seules façons admises :
  1. **bouton « Enregistrer » avec pictogramme** (✓ / disquette), actif seulement quand la valeur a changé, avec la mention « modifié, non enregistré » ; ou
  2. si l'enregistrement est AUTOMATIQUE par choix, une indication visible à côté du champ (pictogramme + « enregistré automatiquement ») et une confirmation après
     chaque enregistrement (toast, coche) — jamais un enregistrement silencieux.
- Mise en œuvre : web = `lucide-react` ; Android Compose = `Icons` + libellé ; WinForms = image sur le bouton. Valable pour toute plateforme, existante ou à venir.

## Écrans colorés, conviviaux et guidés (règle 16, 14/11/2026 : « ce qui retient l'attention de l'utilisateur, ce sont des écrans riches et pas monotones »)
- **Couleurs sobres et différentes** pour mettre en valeur ce qui est important : champs clés, montants, états, échéances, références, boutons d'action. **Jamais un tableau tout en noir** :
  par exemple identifiant / référence en bleu, montants en vert (reçu) ou rouge (dû), échéances et retards en orange / rouge, action principale en bouton de couleur pleine avec son pictogramme.
- Couleurs **modestes**, juste pour attirer l'œil sur l'essentiel (pas d'arc-en-ciel) ; contraste lisible (≥ 4,5:1) et **jamais la couleur seule** : toujours aussi un pictogramme ou un texte.
- Des interfaces **plus conviviales, intuitives et marquantes, sans ajouter de complexité** : les actions importantes (imprimer, enregistrer, payer…) sont **visibles dans le tableau** (colonne d'action
  avec pictogramme coloré), jamais cachées dans un détail ou un menu replié ; l'utilisateur n'a ni à chercher ni à deviner.
- Pensée **support** : chaque action importante doit pouvoir être décrite par sa couleur et son pictogramme (« dans la colonne du bouton bleu en forme d'imprimante, cliquez dessus »).
- Cette règle complète les règles « Tableaux » (survol bleu clair, sélection orange) et « Pictogrammes » (règle 15).

## Boutons « Actualiser » et toasts (règle 17, 14/11/2026 : « C'est une règle. Ne suppose pas »)
- Après TOUTE correction ou nouveauté qui change des RÉSULTATS présentés (graphique, totaux, liste, statut, calcul), l'écran concerné a un bouton « Actualiser » (avec pictogramme,
  règle 15) que l'utilisateur peut actionner : on ne suppose jamais qu'il verra la correction apparaître tout seul.
- TOUTE actualisation affiche un TOAST « … en cours » dès l'appui, puis un toast de résultat (ce qui a été relu, nombre d'éléments, erreurs éventuelles). Jamais d'actualisation silencieuse.
- On ne suppose pas non plus ce que montre l'écran de l'utilisateur : si un résultat ne change pas après une correction, demander la capture et la version affichée, et vérifier avec les valeurs réelles.
- Mise en œuvre : Concentration = `Avis.enCours` / `Avis.resultat` ; web = `toast` de l'application ; WinForms = infobulle ou message d'état.

## Menus et sous-menus : majuscule à chaque mot (règle 18, 14/11/2026 : « chaque 1ère lettre des mots est en majuscule sauf si le contraire est précisé. Valable pour toutes les plateformes »)
- Dans TOUS les menus et sous-menus (barre latérale, groupes dépliables, onglets de navigation, menus d'application), **chaque mot du libellé commence par une majuscule** :
  « Gestion Des Contacts », « Demandes À SAWALI », « Contacts Clients ». Seule exception : quand le propriétaire précise le contraire pour un libellé.
- Seule la première lettre de chaque mot est forcée en majuscule : les sigles et noms déjà en majuscules (SAWALI, DG, OHADA, PI-SPI) ne sont jamais abaissés ; un mot qui suit une apostrophe garde sa casse (« L'ordre »).
- Mise en œuvre : UNE fonction par plateforme, appliquée au dessin des libellés (web : `titreMenu` ; WinForms / Android : équivalent), avec une option « casse libre » pour une exception. On n'écrit pas les majuscules à la main libellé par libellé.
- Valable pour toutes les plateformes, existantes ou à venir.

## Tableaux : toutes les colonnes triables (règle 19, 15/11/2026 : « pour tout tableau présentant des données, rends toutes les colonnes triables si les types de champs le permettent »)
- Sur TOUT tableau qui présente des données (écran, application, état), **chaque colonne est triable** d'un clic sur son en-tête dès que le type de champ le permet (texte, nombre, montant, date) :
  1er clic = croissant (▲), 2e clic = décroissant (▼), 3e clic = ordre d'origine. L'en-tête de la colonne triée est mis en évidence (orange) avec son pictogramme ▲ / ▼ ; les autres colonnes portent un pictogramme ⇅ discret.
- Les valeurs VIDES restent toujours en dernier, quel que soit le sens. Les textes se comparent sans accents ni majuscules, les nombres et montants numériquement, les dates chronologiquement (jamais comme du texte).
- Tableau PAGINÉ ou chargé par morceaux : le tri se fait côté SERVEUR, sur toutes les lignes filtrées, AVANT la pagination (trier seulement les lignes affichées donnerait un faux classement). Petit tableau entièrement chargé : tri dans le navigateur.
- Seules les colonnes d'ACTIONS (boutons) et les colonnes sans valeur comparable (case à cocher de sélection, pictogramme seul) ne sont pas triables.
- Mise en œuvre : SAWALI = `frontend/src/lib/tri.js` (`useTri`, `trierLignes`) et `frontend/src/components/ThTri.jsx` (en-tête triable), tri serveur de Transactions SMS dans `backend/routes/transactions_sms.py` (`trier`) ; e-Kol = `triTableaux.js` ; WinForms = `DataGridView` avec `SortMode = Automatic` ; Android Compose = en-tête cliquable. Même règle sur toute plateforme, existante ou à venir.
- Cette règle complète la règle 3 « Tableaux » (survol, sélection, nombres à droite).

## Détails et corrections : fenêtre modale, pas d'allongement de la page (règle 20, 15/11/2026 : « utilise une fenêtre modale plutôt que allonger le contenu des pages comme tu le fais souvent sauf informations contraires de ma part »)
- Pour afficher les DÉTAILS d'une ligne de tableau ou faciliter une CORRECTION, ouvrir une FENÊTRE MODALE (dimensions de la règle 11 : `max-w-md` / `max-w-xl`, `max-h-[85dvh]`, défilement dans la fenêtre), jamais un panneau qui allonge la page sous le tableau ni une ligne dépliée.
- Les décisions possibles (accepter, refuser, enregistrer…) sont proposées dans la modale, avec pictogramme et légende (règle 15) ; « Fermer » toujours présent.
- Exception seulement si le propriétaire demande le contraire pour un écran précis. Android : feuille ou dialogue ; WinForms : fenêtre de dialogue.
- SAWALI : composant `components/ui/dialog.jsx` ; exemple : dossier du demandeur dans `FamilleTvSection.jsx`.

## Sécurité, authenticité, détournement et bonne foi : à penser AVANT d'implémenter (règle 21, 15/11/2026 : « sauf instructions contraires de ma part, pense à l'aspect sécurité, authenticité des informations, que les usages ne soient pas détournés, à la bonne foi »)
- Pour toute fonction (demande d'accès, inscription, paiement, partage…), se poser AVANT d'écrire le code : qui peut mentir, qui peut détourner l'usage, que peut-on VRAIMENT prouver ?
- **Ne jamais s'appuyer sur la seule bonne foi de l'utilisateur.** Distinguer trois degrés et les afficher à l'administrateur : « vérifié » (prouvé : code reçu par e-mail ou WhatsApp), « relevé par le serveur » (adresse IP, localisation, ancienneté), « déclaré, non vérifiable » (saisie libre, détails du téléphone : simple indice, jamais une preuve).
- **Demander peu à l'utilisateur** : ne demander que ce qui sera prouvé ; une saisie non vérifiable décourage sans protéger. Collecter automatiquement ce qui est utile (jamais d'identifiant personnel inutile) et informer dans la politique de confidentialité.
- **Ancrer la confiance sur ce que le serveur voit lui-même** (ex. la télé : son adresse IP à l'appairage, puis à chaque interrogation ; un autre pays la bloque jusqu'à confirmation de SAWALI), pas sur ce que le téléphone déclare. Prévoir le déplacement, la revente, le partage et le vol d'un appareil.
- **Limiter les abus** : captcha à usage unique, limites par compte et par adresse IP, délai après refus, jetons signés à durée courte, codes à essais limités, aucun secret dans les journaux. Un service externe de contrôle indisponible ne bloque jamais l'utilisateur honnête (échec ouvert) ni ne s'exécute dans la requête de la page (règle 7).
- Un indicateur de risque AIDE la décision de l'administrateur, il ne décide pas seul ; chaque blocage automatique est levable par un administrateur (bouton avec pictogramme).


## Pictogramme œil sur toute saisie secrète (règle 22, 16/11/2026 : « pour toute saisie d'un mot de passe, pin ou passphrase mettre un pictogramme œil pour afficher ou masquer. Applique cela à tous nos projets, web comme Android »)
- **Toute saisie d'un mot de passe, d'un code PIN, d'une phrase secrète, d'un jeton ou d'une clé secrète** (connexion, création, confirmation, changement, ouverture d'un coffre, fenêtre de sécurité d'un paiement, paramètres…) porte un **pictogramme œil** : œil ouvert = saisie masquée (un clic l'affiche), œil barré / singe = saisie visible (un clic la masque). **Masquée par défaut** à chaque ouverture.
- Le pictogramme est **dans le champ** (à droite), avec une description d'accessibilité (« Afficher la saisie » / « Masquer la saisie ») et une zone tactile d'au moins 44 px.
- **Un seul composant par plateforme**, utilisé partout (jamais un `<input type="password">` nu) : web = `ChampMotDePasse` / `MotDePasse` / `PasswordInput` (ou le champ de base de l'interface qui l'intègre quand `type="password"`) ; Android Compose = champ avec `trailingIcon` (`Visibility` / `VisibilityOff`) ; Android à vues = `FrameLayout` + œil ; WinForms = case ou bouton œil qui bascule `UseSystemPasswordChar`.
- Un nouvel écran, un nouveau projet : le champ secret reçoit l'œil dès la première version. Exception : la saisie d'un code à usage unique (code reçu par e-mail ou SMS, code de l'application d'authentification), qui n'est pas un secret durable.

## Tableaux de plus de 30 lignes : barre de défilement (règle 24, 18/11/2026 : « C'est une règle à considérer partout sur toutes les plateformes »)
- Tout tableau qui présente PLUS DE 30 LIGNES défile dans son cadre (hauteur = 30 lignes + l'en-tête) au lieu d'allonger la page ; l'en-tête reste visible en haut pendant le défilement ;
  à l'impression, toutes les lignes sortent. Exception possible : `<table data-sans-defilement>`.
- SAWALI : module global `frontend/src/lib/defilementTableaux.js` (installé dans `index.js`, règles CSS dans `index.css`, test `defilementTableaux.test.js`) : rien à ajouter tableau par tableau.
  Autres sites web : même module copié. Android Compose : liste de plus de 30 lignes dans une `LazyColumn` à hauteur bornée. WinForms : `DataGridView` à hauteur fixe (défilement natif).

## Git en session cloud : alerte « commits non poussés » à tort (propriétaire, 18/11/2026 : « fais tout pour que ce problème ne revienne plus. Beaucoup de prudence »)
- **Cause** : dans un dépôt cloné en superficiel, seule `main` est suivie (`remote.origin.fetch`). Une branche poussée n'a donc AUCUNE référence locale `origin/<branche>` : le garde-fou de fin de session compare alors à `origin/HEAD` et annonce des commits « non poussés » (2, puis 5…) alors que tout est sur GitHub. Après une fusion « squash », les commits d'origine ne sont jamais « fusionnés » au sens de git : l'alerte persiste.
- **Avant le premier push** d'une branche : `git config --add remote.origin.fetch '+refs/heads/<branche>:refs/remotes/origin/<branche>'`, puis `git push -u origin <branche>`. Branche déjà poussée sans cela : `git update-ref refs/remotes/origin/<branche> $(git ls-remote origin refs/heads/<branche> | cut -f1)`.
- **Après la fusion** : récupérer la référence de la branche de base (`git fetch --depth=1 origin +refs/heads/<base>:refs/remotes/origin/<base>`, ex. `render-production`), se placer dessus sans rien écrire (`git checkout --detach origin/<base>`), puis supprimer la branche locale UNIQUEMENT si son commit est identique à celui de la branche distante (`git ls-remote origin <branche>`). Jamais de `git branch -D` sans cette vérification, jamais de push forcé ni de commit vide pour « faire taire » l'alerte, jamais de modification du script du garde-fou.

## Totaux sous les colonnes numériques (règle 25, 18/11/2026 : « je veux que cela soit une règle pour toutes les plateformes sauf pour ALBARKA »)
- Sur TOUTES les plateformes SAUF ALBARKA (existantes ou à venir : SAWALI, Loois, Aizenta, e-Kol, adLyn, beAuthentik, Ster, ZandGo, BF Mobility, auRor…), tout tableau qui présente des colonnes de MONTANTS ou de QUANTITÉS porte, collée dessous, une ligne de TOTAUX toujours visible : somme de chaque colonne numérique des lignes AFFICHÉES (donc filtrées), nombre de lignes dans la première colonne, nombres alignés à DROITE. Jamais de somme sur un pourcentage ou une moyenne.
- ALBARKA est EXCLUE de cette règle : aucun total ajouté sous ses tableaux, sauf demande contraire du propriétaire.
- Mise en œuvre : web = ligne de pied collée en bas du cadre défilant (règle 24), un seul composant par plateforme ; WinForms (Loois) = `PiedTotauxGrille` ; Android Compose = ligne fixe sous la liste. Les tableaux existants suivent, lot par lot.

## Recherche plein texte du tableau de bord (lot 451, propriétaire 19/11/2026)
- Tableau de bord du portail → « Rechercher dans mes rapports, suivis, notes et tâches » (`frontend/src/components/RechercheDocuments.jsx`) : liste type / date et heure / extrait surligné / auteur, colonnes triables ; un clic ouvre le document dans une modale en LECTURE SEULE (contenu nettoyé par `lib/htmlLectureSeule.js`).
- Serveur : `GET /api/me/recherche-documents?q=&types=` et `GET /api/me/recherche-documents/{kind}/{id}` (`server_parts/p08`), logique pure dans `backend/recherche_documents.py` (sans casse ni accents, 50 résultats au plus par type, 4 lectures en parallèle, aucune nouvelle collection).
- DROITS : `_base_visibilite_notes(user)` est la source UNIQUE des droits de lecture de ces quatre types ; la liste `/me/notes/{kind}` ET la recherche l'utilisent. Toute nouvelle lecture de ces documents passe par elle (tests `tests/test_recherche_documents.py`).

## Compte rendu par e-mail AUTOMATIQUE après toute livraison (règle du propriétaire, 19/11/2026 : « L'envoi de l'e-mail doit être automatique »)
- L'e-mail HTML à jfrancois.ouoba@gmail.com (outil Gmail, voir règle 12) part TOUT SEUL à la fin de CHAQUE livraison, sans que le
  propriétaire ait à le demander ni à le rappeler, et sans demander confirmation avant l'envoi.
- « Livraison » = tout ce qui atteint le propriétaire ou les utilisateurs, même sans fusion ni déploiement Render : dépôt d'un APK ou d'une
  nouvelle version dans ShuyahStore, publication d'une version, correction, changement de libellé, simple règle ajoutée au CLAUDE.md, fichier
  envoyé au propriétaire. Aucune exception de taille.
- Ne pas conclure « la règle ne s'applique pas, rien n'a été déployé sur Render » : en cas de doute, envoyer l'e-mail.
- Contenu : date et heure, identification (dépôt, branche, commit, version, lot), périmètre, comment vérifier, à activer, points
  d'attention, reste à faire. Jamais de secret (clé, mot de passe, chaîne de connexion) dans l'e-mail.
- Charger l'outil Gmail avec ToolSearch AVANT de dire qu'il manque ; s'il est vraiment indisponible, le dire dans le chat et ne pas clore la livraison.


## Signature et publication des APK : clé permanente seulement, publication directe dans ShuyahStore (règle du propriétaire, 19/11/2026)
- **Plus JAMAIS la clé de test** (option `-PsignerAvecCleLocale=true`, clé « Android Debug ») pour un APK livré au propriétaire, **sauf demande EXPRESSE** de sa part dans la conversation. Cette règle remplace toute consigne plus ancienne qui l'autorisait.
- Tout APK est signé avec la clé PERMANENTE de ShuyahStore (variables `ANDROID_KEYSTORE_FILE` / `_PASSWORD` / `ANDROID_KEY_ALIAS` / `ANDROID_KEY_PASSWORD`). Avant de livrer, vérifier avec `apksigner verify --print-certs` que le certificat est celui de ShuyahStore (« CN=ShuyahStore »), jamais « Android Debug ».
- **Fichier de clé absent** (chemin de `ANDROID_KEYSTORE_FILE` introuvable : c'est le cas dans une session neuve) : ne construire AUCUN APK de remplacement. Le dire au propriétaire et lui demander de joindre `cle-shuyahstore-shuyahstore.p12` à la conversation (pièce jointe, jamais collé dans le texte) ; le recopier à l'emplacement attendu, sans l'afficher ni le commiter.
- **Publication DIRECTE dans ShuyahStore à CHAQUE livraison** (`POST https://shuyahstore-api.onrender.com/api/dev/depot`, jeton injecté par le secret réseau « Jeton de dépôt ShuyahStore »), en plus de l'envoi de l'APK dans le chat. Dire dans le compte rendu si la version a été publiée directement ou mise en validation.

## Pastilles de notifications dans le menu (RÈGLE PERMANENTE du propriétaire, 19/11/2026 : « pour toutes les plateformes disposant d'une sidebar »)
- Chaque lien de menu (sidebar, barre de navigation) qui reçoit des notifications affiche une BULLE avec le NOMBRE d'éléments non encore lus / traités : Centre de Messagerie, Réservations, Alertes, Stock, Demandes… Le nombre est écrit (jamais la couleur seule), plafonné à « 99+ », avec une étiquette d'accessibilité.
- Une seule route légère de compteurs par plateforme (filtrée par droits), relue périodiquement (30 s) et après chaque action qui change un compteur ; calculs lourds gardés quelques dizaines de secondes (règle 7). Tout NOUVEAU lien qui reçoit des notifications ajoute sa clé et sa pastille.
- Modèle : Dialyse, `GET /notifications/compteurs` (`backend/app/notifications.py`) et `frontend/src/composants/MiseEnPage.jsx`.

## Recherche du client lié et curseur en majuscules (lot 451.1, propriétaire 23/11/2026)
- « Nouvelle intervention », « Modifier intervention » (`pages/portal/Interventions.jsx`) et la bulle « Nouveau ticket d'intervention » (`components/TicketsBubble.jsx`) : le « Client lié » (premier champ) n'est plus une longue liste déroulante mais un champ de RECHERCHE
  (`components/ChampClientRecherche.jsx`, logique pure `lib/rechercheClients.js` testée) : tout ou partie du code, du nom complet, de la société ou du nom, sans tenir compte des majuscules ni des accents, plusieurs mots = tous doivent se retrouver ; flèches + Entrée au clavier.
- Un champ saisi en MAJUSCULES ne doit JAMAIS faire sauter le curseur à la fin : on n'écrit plus `onChange={(e) => setX(e.target.value.toUpperCase())}` (React réécrit la valeur et replace le curseur) mais `onChange={(e) => saisieMajuscules(e, setX)}` (`lib/saisieMajuscules.js` : valeur rangée tout de suite par `flushSync`, puis curseur remis en place).
  Vérifié dans un vrai navigateur (curseur resté à la position 7 au lieu de 16). Les ~25 autres champs en majuscules de l'application suivent cette règle lors de leur prochaine modification.

## Client lié canonique : « Client canonique introuvable » à l'enregistrement d'une fiche (lot 451.2, propriétaire 23/11/2026 : « c'est quelque chose que j'avais autorisé »)
- Cause : la CRÉATION d'un client accepte n'importe quel compte comme client canonique (suggestion « cette société existe déjà »), mais la MISE À JOUR re-vérifiait le lien à chaque enregistrement avec une liste de rôles plus étroite : si le client canonique avait un autre rôle, la fiche ne s'enregistrait plus, même sans toucher au lien.
- Règle (`backend/liens_clients.py`, `lien_a_valider`, tests `tests/test_liens_clients.py`) : un lien INCHANGÉ n'est jamais re-vérifié ; un lien CHANGÉ doit viser un compte existant (tout rôle, comme à la création) ; le client lié déjà enregistré reste toujours dans la liste déroulante de la fiche (`AdminClients.jsx`).
  Le message ne reste que pour un compte réellement supprimé, et le dit clairement.

- Lot 451.3 (23/11/2026) : les 20 autres champs en majuscules de l'application (devises, codes coupon, codes téléphone TV, pays, motifs et étiquettes de tickets, nom d'officine, initiales de suivi de RDV…) utilisent aussi `saisieMajuscules` : plus aucun `e.target.value.toUpperCase()` dans un `onChange`.
  Tout NOUVEAU champ saisi en majuscules utilise `saisieMajuscules` dès sa création.

## Connexion par compte Google (lot 452, propriétaire 24/11/2026)
- Flux OpenID Connect « à code » serveur → Google → serveur (`backend/google_auth.py` logique pure, `backend/routes/google_connexion.py`, test `backend/tests/test_google_connexion.py`, aucun accès réseau) ; routes `/api/auth/google/{config,demarrer,lier-url,retour,echange,etat,delier}` et `/api/admin/google-connexion` (admin).
- SÉCURITÉ : aucun compte n'est créé ni rapproché par e-mail ; seul un compte DÉJÀ LIÉ (« Mon compte » → Compte Google, connecté) ouvre une session par Google ; une identité Google = un seul compte (index `google.sub`). Google remplace le mot de passe, PAS le code de vérification : `/auth/google/echange` rend la réponse de `/auth/login` (`_emettre_otp`, extrait de `routes/auth.py`) puis `/auth/verify-otp` ouvre la session ; `_controles_connexion` (statut du compte, maintenance, cycle de vie, IP bloquée) s'applique.
- Client Google : le MÊME que Google Agenda (`google_client_id` / `google_client_secret` des Paramètres, ou GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET) ; il reste à déclarer chez Google l'adresse de retour `https://<api>/api/auth/google/retour` (affichée et copiable dans Paramètres → « 🔗 Connexion par compte Google », avec le nombre de comptes liés). GOOGLE_RETOUR_SITE / GOOGLE_REDIRECT_URI : réglages facultatifs.
- Site : `lib/googleConnexion.js`, `pages/auth/ConnexionGoogle.jsx` (route `/connexion-google`, renvoie à `/login` à l'étape « code »), `pages/portal/sections/GoogleSection.jsx`, `pages/admin/sections/GoogleConnexionAdminSection.jsx`.
- Modèles Pydantic des routes : au NIVEAU DU MODULE (FastAPI ne retrouve pas ceux déclarés dans une fonction : 422).

## Liste noire WhatsApp et notifications désactivables (lot 453, propriétaire 24/11/2026)
- **Liste noire, toutes lignes** (`backend/liste_noire_wa.py`, routes `backend/routes/liste_noire_wa.py`, test `tests/test_liste_noire_wa_lot453.py`) : un contact bloqué ne reçoit AUCUN message de SAWALI (donc ni « distribué » ni « lu ») : garde dans les 4 expéditeurs de `routes/whatsapp_helpers.py` (texte, modèle, boutons, média), les réponses de Liluvine (`_wa_send_location`, `_wa_send_image`) et les demandes d'autorisation d'appel ; ses messages reçus sont ENREGISTRÉS mais retenus (`liste_noire`, pas de non-lu, pas de notification, AUCUNE réponse d'agent IA) ; il n'est plus relayé (`decision_relais` du propriétaire, `liluvine_relais.traiter_message_entrant`, statuts « distribué / lu » non relayés aux plateformes).
- Numéro reconnu par ses 8 derniers chiffres ; stockage dans UNE fiche de `settings` (`_id = "wa_liste_noire"`), aucune nouvelle collection (cluster MongoDB plein) ; 2000 numéros au plus. BLOQUER, LISTE et DÉBLOCAGE : administrateur ET SUPERVISEUR (lots 453.1 et 453.2 : le Centre de Messagerie est celui du superviseur) ; la liste n'est visible que dans les Paramètres. Lot 453.3 : un contact bloqué DISPARAÎT de la liste du Centre de Messagerie (`GET /me/contacts` le retire par `liste_noire_wa.sans_bloques`) jusqu'à son déblocage ; la liste se relit dès le blocage.
- BLOQUER : bouton « Bloquer » (`components/BoutonBloquerWa.jsx`) dans la LISTE des contacts du Centre de Messagerie, SANS ouvrir la conversation, et dans l'en-tête d'une conversation ; la LISTE et le déblocage ne sont visibles que dans Paramètres → « ⛔ Liste noire WhatsApp (contacts bloqués) » (`pages/admin/sections/ListeNoireWaAdminSection.jsx`).
- **Notifications désactivables** (`notifier_contact`, `notifier_responsable`, absent = oui) sur les tickets et les interventions (`components/OptionsNotifWa.jsx`, `NotifWaTicket` dans `pages/portal/Tickets.jsx`) : le contact concerné ; son responsable = contact « décisionnaire » (`is_decision_maker`) de l'entreprise liée. Appliqué : message d'ouverture du ticket (`p18`), destinataires des rappels et fermetures de session (`tickets_clients.notification_autorisee`), notification « intervention créée » (client = responsable, `p14._emit_event`). Les automatisations à numéro fixe (relais admin) ne sont pas concernées.

## Consignes à Liluvine (lot 454, propriétaire 24/11/2026 : « donner des instructions à certains moments à Liluvine comme à une vraie secrétaire »)
- Menu Liluvine → « Consignes » (`pages/admin/LiluvineConsignes.jsx`, `/admin/liluvine-consignes` et `/portal/liluvine-consignes`, SUPERVISEUR compris : élément partageable « consignes » de `liluvine_partage`). On écrit une phrase ; `POST /admin/liluvine-consignes/interpreter` la fait comprendre (IA qui TRANSCRIT, le code valide nature / dates / texte : `consignes_liluvine.valider_proposition`) et la MONTRE ; RIEN n'est actif avant « Valider et activer » (dates modifiables). Heures en UTC = heure du Burkina Faso.
- Stockage : deux fiches de `settings` (`liluvine_consignes`, `liluvine_consignes_acces`), aucune nouvelle collection. Portée : les données de SAWALI (clients, contrats, tarifs, services installés, contacts, factures, reçus, RDV, bases documentaires), pas les autres plateformes.
- Trois natures : « reponse » (APPLIQUÉE : bloc « CONSIGNES DU MOMENT » ajouté au prompt de Liluvine par `liluvine_pro._resolve_base_system_prompt` et aux prompts prospect de `liluvine_wa_autoreply`, `liluvine_decroche`, `liluvine_agenda` : WhatsApp, appels, agenda, chat) ; « blocage » de créneaux et « masse » (message à un groupe, toujours confirmé avant l'envoi) : REFUSÉES à l'activation tant que le serveur ne les applique pas (jamais « acceptée mais ignorée »).
- Paramètres → « 💬 Consignes à Liluvine — numéros WhatsApp autorisés » (administrateur seul) : numéros (8 derniers chiffres), nom, client / tenant, actif. Servira au lot « consignes données par WhatsApp ». Tests : `tests/test_consignes_liluvine_lot454.py`.
- Reste (lots suivants) : application des blocages de créneaux côté serveur (interventions), envois en masse confirmés, consignes données par WhatsApp depuis un numéro autorisé.

- Lot 455 (24/11/2026) : consignes de BLOCAGE de créneaux appliquées (`consignes_liluvine.creneau_bloque` / `verifier_demande`) : une consigne « aucune demande d'intervention entre 12h et 13h jusqu'à lundi » fait refuser (HTTP 409 + message) l'ouverture d'un ticket par le site ET par la commande WhatsApp de Liluvine ; administrateur et superviseur ne sont jamais bloqués ; fin du créneau exclue. L'activation exige un créneau HH:MM–HH:MM. Reste : lot 456 (envois en masse confirmés), lot 457 (consignes par WhatsApp). Tests : `tests/test_consignes_creneaux_lot455.py`.

- Lot 456 (24/11/2026) : ENVOIS EN MASSE des consignes (`backend/consignes_masse.py`, routes `/admin/liluvine-consignes/masse/{apercu,confirmer,envois}`) : 1) APERÇU = destinataires choisis parmi les RDV de la période (non annulés, numéro valable, hors liste noire, un par numéro, 200 au plus, 31 jours au plus), numéros masqués ; 2) CONFIRMATION liée à l'aperçu VU (empreinte message + liste, valable 15 min, usage unique) ; 3) envoi en ARRIÈRE-PLAN (règle 7), texte libre seulement dans la fenêtre de 24 h, les autres sont listés « non envoyé » (jamais de modèle choisi à notre place). Stockage : fiche `settings` `liluvine_masse`. Tests : `tests/test_consignes_masse_lot456.py`. Reste : lot 457 (consignes données par WhatsApp).

- Lot 456.1 (24/11/2026) : modèle Meta des envois en masse hors fenêtre de 24 h (`consignes_masse.MODELE_NOM / MODELE_CORPS / MODELE_BOUTON`) : catégorie UTILITY, langue fr, nom `information_rdv`, corps « Bonjour {{1}}, une information concernant votre rendez-vous : {{2}} Merci de confirmer la bonne réception en appuyant sur le bouton ci-dessous. », bouton de réponse rapide « Bien reçu » (exemples : « Awa », « Votre rendez-vous de demain est décalé d'une heure. »). Le nom du modèle APPROUVÉ se règle dans Paramètres → « 💬 Consignes à Liluvine — numéros WhatsApp autorisés » (`GET/PUT /admin/liluvine-consignes/masse/modele`, écriture administrateur seul) ; sans modèle, les contacts hors fenêtre restent « non envoyé ». Suivi : carte « Envois en masse » de l'écran Consignes (texte libre / modèle / non envoyés / échecs, détail, Actualiser).

- Lot 457 (24/11/2026) : CONSIGNES PAR WHATSAPP (`backend/consignes_whatsapp.py`, branchée au début de `autoreply_to_inbound`) : seul un numéro ACTIF de la liste (Paramètres → « Consignes à Liluvine — numéros WhatsApp autorisés ») est écouté, et seulement avec le déclencheur explicite « consigne… » ; Liluvine répond par ce qu'elle a compris et n'active qu'après « OUI » (« NON » annule ; proposition valable 15 min, un « OUI » sans proposition récente est ignoré). Envoi en masse = DEUX « OUI » (1er : liste des destinataires, 2e : envoi) ; refusé à un numéro lié à un client (tenant). Stockage : fiche `settings` `liluvine_consignes_wa`. Les fonctions d'envoi réelles sont partagées avec l'écran (`consignes_masse.envoyeurs_serveur`). Tests : `tests/test_consignes_whatsapp_lot457.py`. Consignes à Liluvine : tous les lots prévus (454 à 457) sont livrés.

- Lot 458 (25/11/2026) : COMMANDE HFSQL DISTANTE VIA LILUVINE (`backend/commande_hfsql_wa.py`, branchée au début de `autoreply_to_inbound`, routes `/admin/liluvine-hfsql-acces` administrateur SEUL) : un numéro ACTIF de la liste (Paramètres → « 📡 Commande HFSQL distante via Liluvine », zones permises facultatives) écrit « hfsql docx=CMC <requête> » ; la commande passe par la file des requêtes SQL distantes (`loois_sql_distant.INTERNE`, mêmes contrôles « Prudent » `verifier`), UNE machine du client l'exécute (le service Windows ; Loois sur PC n'a pas besoin d'être ouvert) et la réponse revient sur WhatsApp : zone, base (et machine), commande rappelée, résultat du moteur HFSQL (15 lignes au plus). SELECT = tout de suite ; INSERT / UPDATE / DELETE = Liluvine répète la commande et attend « OUI » (5 min) ; une modification n'est déposée que si le client est EN LIGNE ; 20 commandes par heure et par numéro ; journal consultable (commande gardée, jamais le résultat). Tests : `tests/test_commande_hfsql_wa_lot458.py`. Pas de raccourci « SUP <n° de reçu> » : la commande SQL complète est envoyée (reste à voir avec le propriétaire).

- Lot 459 (25/11/2026) : RACCOURCIS DE COMMANDES HFSQL AVEC PARAMÈTRES (`backend/raccourcis_hfsql.py`) : une commande SQL distante réussie devient un raccourci ; les valeurs qui changent s'écrivent entre accolades comme dans HFSQL (`UPDATE VenteClinique SET Mag = {vStatut} WHERE Référence = {RefNum}`). Par WhatsApp : « hfsql » = liste numérotée, « hfsql 1 » (ou le nom ; zone autre : « hfsql 1 docx=PHL ») = Liluvine demande chaque valeur DANS L'ORDRE d'apparition (un paramètre répété = une seule valeur ; « annuler » arrête), exécute et renvoie zone, base, commande, résultat. SÛRETÉ : hors apostrophes un nombre reste un nombre, NULL reste NULL, tout autre texte est mis entre apostrophes (doublées) ; dans des apostrophes du modèle, celles de la valeur sont doublées ; 200 caractères, ni retour à la ligne ni accolade ; chaque valeur est validée dès sa réception ; la commande RÉSOLUE repasse par `verifier` (Prudent). Case « Demander OUI avant d'exécuter » par raccourci (décochée par défaut : fournir les valeurs vaut confirmation, voulu par le propriétaire). 20 raccourcis au plus (≥ 10 demandés), nom unique. Création : Loois (historique des requêtes → ⭐ Créer un raccourci, clé SQL à distance : `/api/loois-sql/raccourcis` GET / POST / DELETE) ou Paramètres → « 📡 Commande HFSQL distante via Liluvine » (`/admin/liluvine-hfsql-raccourcis`, administrateur seul). Tests : `tests/test_raccourcis_hfsql_lot459.py`, `tests/test_lot439_loois_sql_distant.py`. Prochaines étapes annoncées par le propriétaire : « parfaire pour que ce soit encore plus puissant ».

## Boutons d'action = pictogrammes, pas de gros boutons (règle du propriétaire, 27/11/2026 : « les pictogrammes remplacent les gros boutons… j'en ai fait une règle »)
- Sur tout écran, les actions (démarrer, arrêter, mesurer, actualiser, exporter, effacer, rapport…) sont des **boutons ronds à pictogramme seul**, colorés (règle 16), zone tactile d'au moins 44 px, avec **info-bulle (`title`) et libellé d'accessibilité (`aria-label`)** : jamais un gros bouton à texte.
- Une courte légende discrète peut accompagner une rangée de pictogrammes ; le pictogramme reste l'élément principal (règle 15 : pictogramme usuel et intuitif).
- Pages à nombreux blocs (ex. Sonde réseau) : les regrouper en **onglets** (Graphiques, Réglages, Mesures, Sauvegardes Et Envois) plutôt qu'une longue page. Modèle : `frontend/src/pages/admin/sections/SondeReseauSection.jsx` (lot 485).

- Lot 489.1 (27/11/2026) : « Volumétrie des tables HFSQL — cache Atlas » (`VolumetrieHfsqlSection.jsx`) : client, plateforme et durée du cache gardent une largeur fixe (`lg:grid-cols-[11rem_13rem_6.5rem_minmax(0,1fr)]`), la liste des tables prend toute la largeur restante (4 à 5 fois plus large) ; libellé « Cache (jours) » sur une ligne pour garder les champs alignés.

## Pointage d'inventaire par téléphone (lots 496 et 497, propriétaire 28/11/2026)
- Paramètres → « 📱 Pointage d'inventaire par téléphone » (`PointageInventaireSection.jsx`, administrateur) ; page du téléphone `/pointage/<jeton>` (`pages/public/PointageTelephone.jsx`, sans compte, QR code expirant en 3 jours) ; analyseur de dictée sans IA `lib/dicteePointage.js`.
- Structure = TOUT lieu de commerce (« une officine ou n'importe quel lieu de commerce ») : client Loois, officine, ou commerce déclaré (clé de suivi « CS-… », `pointage_structures`). Liste des produits : JSON d'Aizenta ou CSV (Excel). Lieux de stockage rattachés à INV SV / INV Mag (Aizenta n'a que ces deux colonnes, choix fait à la création).
- Même ligne saisie deux fois dans le même lieu = quantités ADDITIONNÉES + alerte (choix du propriétaire) ; péremption : la plus proche est gardée ; export JSON WinDev (Aizenta) ou CSV.
- Lot 498 (« chaque commerce même nouveau doit avoir sa clé pour le pointage… et un mot de passe pour être autorisé ») : collection `pointage_acces`, clé « CP-… » + mot de passe (bcrypt, montré UNE fois,
  « nouveau mot de passe » possible, révocation), générés UN À UN par l'administrateur pour un commerce connu, aussitôt pour un commerce déclaré. Sans clé active : ni création ni pointage.
  « Les deux » : Espace pointage du responsable (`/pointage-espace`, `pages/public/PointageEspace.jsx`, jeton 12 h en en-tête `X-Pointage-Jeton`, ne voit QUE son commerce) ET mot de passe sur chaque téléphone
  (`POST /public/pointage/{jeton}/acces` → en-tête `X-Pointage-Telephone`, lié à la version du mot de passe). 5 essais faux → 15 min de blocage ; 20 échecs par IP en 15 min → 429.
  C'est un SITE WEB (Chrome sur Android, iPhone aussi), pas une application Android.
- Lot 499 : « Chaque client précise à la création son pays et choisit la langue de l'interface (anglais ou français) » : pays (liste + « Autre… ») et langue fr / en sur
  `pointage_acces` (et `pointage_structures`), modifiables ; l'inventaire prend la langue du commerce. La langue s'applique à l'application Android, aux pages web du pointage
  (`lib/i18nPointage.js` : le texte français est la clé, `traduire(langue, fr, vars)`), à la dictée (`lib/dicteePointage.js` comprend aussi l'anglais ; reconnaissance en-US / fr-FR)
  et aux fichiers exportés (en-têtes CSV, alertes : `pointage_telephone.texte`). La rubrique d'administration reste en français.
  Bouton « Télécharger l'application Android » → `https://shuyahstore.store/app/bf.sawali.loois.mobile` (Loois mobile). Une saisie envoyée peut porter son propre prénom, appareil et
  heure de comptage (fichiers fusionnés par le responsable dans Loois mobile).
- Pointage hors connexion dans LOOIS MOBILE (choix du propriétaire, lot M9) : chaque téléphone télécharge l'inventaire en ligne une fois (QR + mot de passe), pointe sans Internet,
  exporte un fichier de pointage partagé (Bluetooth, WhatsApp, câble, Fichiers) ; le responsable importe, fusionne (sans doublon : uid) et envoie à SAWALI quand le réseau revient.
- Lot 500 — SOUSCRIPTION (« formules à la semaine, au mois, à l'année ou illimité ; l'accès au pointage devra se faire lorsque la souscription est vérifiée ») :
  collection `pointage_souscriptions`, UNE souscription par commerce (clé CP-…), elle conditionne la page web ET Loois Mobile. Vérification : le commerce paie par USSD
  (code marchand ; séquences du catalogue UNIQUE `routes/paiement_officine.CATALOGUE`, source auRor) puis donne la référence de la transaction, RAPPROCHÉE automatiquement
  du SMS de paiement (Transactions SMS, fiches `transactions-sms:AAAA-MM`, RECETTE, montant suffisant, 14 jours, un SMS ne sert qu'une fois : index unique `sms_k`),
  sinon l'administrateur valide d'un clic (ou enregistre une souscription payée en espèces). Les périodes s'ENCHAÎNENT (renouveler tôt ne perd aucun jour).
  Sans souscription valide : 402 à la création dans l'Espace, au téléchargement par un téléphone, et pour toute saisie SAUF celles comptées pendant une période payée
  (« finir l'envoi seulement » : heure de comptage du téléphone, déclarée). Prix / codes marchands : fiche `settings` `pointage_tarifs`. Écrans : `PointageSouscription.jsx`.
  Tests : `tests/test_pointage_souscription_lot500.py`. Loois Mobile : écran « Ma souscription », comptage fermé hors souscription (lot M9.1).
- Logique pure `backend/pointage_telephone.py`, routes `backend/routes/pointage_telephone.py`, tests `tests/test_pointage_telephone_lot496.py` et `tests/test_pointage_telephone_routes_lot496.py`.

## Graphe de connaissances Graphify : le consulter AVANT de répondre (règle du propriétaire, 28/11/2026 : « ajoute la règle aux CLAUDE.md »)
- Avant de répondre à une question sur un projet ou de modifier son code : lire d'abord `graphify-out/GRAPH_REPORT.md` du dépôt s'il existe
  (modules principaux, liens entre fichiers, communautés), puis, si `graphify-out/graph.json` est présent, interroger le graphe
  (`graphify query "<question>"`, `graphify path "A" "B"`, `graphify explain "X"`). Ensuite seulement, chercher dans les fichiers.
- Dépôt sans dossier `graphify-out/` : les graphes PUBLICS sont dans `ShuyahBF/Claude`, dossier `extensions et performances/graphify/graphes/<dépôt>/` ;
  les graphes PRIVÉS (ZandGo, Aizenta, Loois, Déplacés internes, DentalCare, e-Kol) sont dans Google Drive, dossier « Graphes ShuyahBF (privés) »
  (`<dépôt>-GRAPH_REPORT.md` et `<dépôt>-graph.json.gz`).
- Un graphe peut être en retard sur le code : en cas de doute, vérifier dans le code et le dire ; après un gros changement, proposer `graphify update`.
- Jamais de secret dans un graphe ou un rapport ; un graphe de dépôt privé n'est jamais publié dans un dépôt public.

## Configuration des téléphones : uniquement depuis SAWALI, à partir des données remontées (règle du propriétaire, 28/11/2026 : « Avec la protection de la vie privée personne ne laissera son téléphone même à un super admin pour "configurer" »)
- Valable pour TOUTE application mobile ou installée chez un client / utilisateur (Loois Mobile, ShuyahStore, applications à venir) : sa configuration se fait
  UNIQUEMENT dans SAWALI, à partir des données que le téléphone remonte (identifiant d'appareil, modèle, version, IP vue par le serveur, statut). Aucun
  réglage sensible (zone, base, profil, mode de connexion, adresse du serveur local, droits) ne se modifie sur le téléphone : l'écran de paramètres du
  téléphone est en LECTURE SEULE.
- Paramétrage des téléphones réservé au SUPER-ADMINISTRATEUR de SAWALI (`auth.est_super_admin`) ; les autres administrateurs consultent seulement.
- Le profil reçu de SAWALI est gardé sur le téléphone, CHIFFRÉ (Keystore Android, AES-GCM), pour travailler sans Internet. Sans Internet ET sans profil
  chiffré lisible : AUCUNE connexion possible (message clair, jamais de valeurs par défaut).
- Modèle : lot 502 (SAWALI `backend/appareils_android.py`, Paramètres → « Appareils Android — Loois mobile ») et Loois Mobile 1.10.0 (lot M11).

## Fusion des pull requests : TOUJOURS (règle du propriétaire, 29/11/2026 : « fusionne la PR. Toujours. C'est une règle »)
- Toute pull request ouverte par Claude est FUSIONNÉE tout de suite après son ouverture (passée de « brouillon » à « prête », puis fusionnée), sans attendre l'essai du propriétaire et sans demander :
  applications Android comprises (Loois Mobile, Concentration, Personnel de maison), dont l'APK est déjà publié dans ShuyahStore.
- Seules exceptions : une CI rouge ou un conflit non résolu. Après la fusion : se replacer sur la branche de base et supprimer la branche locale vérifiée (règle Git ci-dessus), puis envoyer le compte rendu par e-mail.

## Centre de formations, démonstrations et présentations (lot 504, propriétaire 29/11/2026)
- Portail d'accès DIRECT `/centre` (comme `/officines` : aucun menu ajouté à SAWALI), au design de GeMAO limité au conteneur `.cf` (`frontend/src/pages/centre/centre.css`, police Montserrat servie par le site). Pages : `Connexion`, `Inscription`, `Accueil`, `Tiroir` (+ `Lecteur`), `MonCompte`, `Admin` ; rubrique des Paramètres « 🎓 Centre de formations, démonstrations et présentations » (`CentreFormationsSection.jsx`).
- Vocabulaire : SALLE (formation, démonstration, présentation) → TIROIR (un logiciel, un site, un produit) → CONTENU (vidéo, son, image, PDF, texte). Collections `cf_salles`, `cf_tiroirs`, `cf_contenus`, `cf_questions`, `cf_profils`, `cf_progressions`, `cf_tentatives`, `cf_codes`, `cf_echanges`.
- Comptes : un inscrit est un compte SAWALI au rôle `apprenant` (mêmes sessions, mêmes connexions : code WhatsApp, clé d'accès / biométrie, compte Google, mot de passe). Ce rôle n'accède QU'À `/api/centre/*` et `/api/auth/*` (`roles_restreints.py`, 403 « role_restreint » ailleurs ; le site le renvoie à `/centre`). Inscription : numéro WhatsApp PROUVÉ par code (jamais gardé en clair, 5 min, 5 essais, 1 par minute, 5 par heure, 20 demandes par heure et par IP).
- Création des salles, tiroirs et contenus : SUPER-ADMINISTRATEUR seul (« pour le moment »), dans `/centre/admin`. Tout compte SAWALI peut entrer au centre comme apprenant (fiche à compléter à la première visite).
- Contenus protégés : aucun fichier n'a d'adresse publique ; lecture par jeton court signé, lié à l'apprenant et au contenu (`/api/centre/media/{id}?j=`), vidéo servie par morceaux de 2 Mo (reprise possible), PDF découpé en images à son dépôt (jamais remis comme fichier), filigrane au nom de l'apprenant, lecture suspendue hors du premier plan. LIMITE à redire au propriétaire : aucun site web n'empêche une photo de l'écran ou un enregistrement fait par le système.
- Reprise : `cf_progressions` (position toutes les 10 s, à la pause, à chaque page, à la fermeture) ; vidéo vue à 90 % = terminée ; l'accueil montre « Reprendre où je me suis arrêté ».
- Évaluations : questions à choix unique par tiroir ; l'apprenant commence par les contenus, l'évaluation OU les réponses (corrigé) ; une évaluation passée après lecture du corrigé est signalée au super-administrateur ; réussite à 70 %.
- IA : « Analyser ce tiroir » (arrière-plan) lit textes, PDF, images et transcriptions (Whisper pour un son ou une vidéo de 25 Mo au plus si OPENAI_API_KEY ; sinon la transcription saisie) et PROPOSE explication, points d'attention et questions en brouillon ; RIEN n'est montré avant la publication par le super-administrateur. Liluvine répond aux apprenants à partir des notes du tiroir (20 questions par heure) ; difficulté = question ratée par plus de 50 % (3 réponses au moins). Modèle : `CENTRE_IA_MODELE` (défaut `claude-sonnet-5`).
- Code : logique pure `backend/centre_formation.py`, routes `backend/routes/centre_formation.py`, tests `backend/tests/test_centre_formation_lot504.py`.
- Reste (lots suivants) : comprendre l'IMAGE des vidéos (aujourd'hui seule la bande son ou la transcription est lue), dépôt direct des très gros fichiers vers R2, attestations de réussite, parcours imposés par secteur, délégation de la création à d'autres rôles.
- Lot 504.1 (29/11/2026, propriétaire : « vérifier d'abord si mon numéro existe ») : à la connexion par code WhatsApp, un numéro SANS compte reçoit 404 `compte_absent` et la page ouvre une fenêtre « Créer mon compte » (numéro repris dans l'inscription) ; plus de réponse identique « compte ou non » (choix du propriétaire ; la limite de 20 demandes par heure et par IP reste). Tout compte SAWALI actif portant ce numéro entre aussi par code (comme `/auth/wa-otp`), pas seulement le rôle `apprenant`.
- Lot 505 (30/11/2026) : 1) IMAGE de présentation d'une salle (jpg / png / webp, 4 Mo, `POST /centre/admin/salles/{id}/image`, servie par `/centre/public/salles/{id}/image` : image d'accueil, non protégée) ; l'accueil des apprenants montre les salles en VIGNETTES (image, nom, description, gratuit / payant). 2) CLIENT / TENANT d'un apprenant, renseigné par le super-administrateur (`cf_profils.client_id`, JAMAIS `users.client_id` : l'abonnement du client ne doit pas couper l'apprenant), affiché en clair avec l'état du contrat (`centre_formation.contrat_lisible` sur `abonnement_acces.etat_client` : actif, en grâce, expiré, suspendu, sans contrat) ; un apprenant jamais renseigné est marqué « Nouveau : à renseigner ». 3) DURÉE D'ACCÈS par apprenant : illimité ou N jours comptés depuis le jour où ils sont accordés (`acces_jours`, `acces_debut_s` ; « Renouveler » repart d'aujourd'hui) ; expiré = 403 sur tout le centre sauf « Mon compte ». 4) SALLES PAYANTES (`payant`, `cout` en FCFA) : les tiroirs ne s'ouvrent (402) que lorsque le total des paiements de l'apprenant pour cette salle atteint le coût ; paiements saisis par le super-administrateur (`cf_paiements` : date, montant, moyen de la liste `MOYENS_PAIEMENT`, référence) ; une référence retrouvée dans les Transactions SMS (`pointage_telephone.rapprocher`, un SMS ne sert qu'une fois, pointage compris) donne la preuve « vérifié par SMS », sinon « déclaré ». Écrans : `/centre/admin` → Apprenants (boutons bleu « fiche » et vert « paiements »). Reste possible : paiement déclaré par l'apprenant lui-même (référence), échéancier, tarifs par client.
- Lot 506 (30/11/2026) : 1) BLOCAGE : contrat du client expiré ou compte suspendu = salles fermées PAR DÉFAUT ; décision du super-administrateur dans la fiche (`acces_decision` : auto / autorise / bloque, `cf.blocage_apprenant`), écran de blocage générique (`/centre/moi` → `blocage`). 2) PRÉSENCE : signal `POST /centre/presence` toutes les 60 s (`cf_sessions` : début, fin ; connecté = signal < 2 min 30 ; nouvelle session après 5 min de silence) ; liste des apprenants avec connectés en tête, dernière session, fin d'accès, filtre, export CSV, relue toutes les 30 s. 3) PARCOURS `GET /centre/admin/apprenants/{id}/parcours` (sessions, contenus par salle / tiroir, évaluations, journal) et DÉCISIONS `POST …/acces` (prolonger de N jours depuis la fin actuelle, date limite `acces_fin_s`, illimité, révoquer, rétablir ; motif ; journal `cf_acces_journal`). 4) STATISTIQUES `GET /centre/admin/statistiques?jours=` (`cf_visites` par jour et par apprenant, super-administrateur jamais compté). 5) VOCAL d'un contenu transcrit (Whisper) → transcription du contenu ; VOIX CLONÉE (ElevenLabs, `ELEVENLABS_API_KEY`, fiche settings `cf_voix`, accord exigé) qui lit la transcription (`narration`) ; ILLUSTRATION recopiée du Story Studio (`story_assets` prêts) ou chargée ; pièces servies par `/centre/media/{id}?piece=`. 6) ANNOTATIONS (`PUT /centre/admin/contenus/{id}/annotations`, `cf.annotations_valides` : flèche, cadre, cercle, numéro, texte, coordonnées 0–1, moments début / fin sur une vidéo) : éditeur `Annotations.jsx` (`EditeurAnnotations`), calque `MediaAnnote` dans le lecteur ; le fichier n'est jamais modifié. 7) EXAMENS PROGRAMMÉS (`cf_examens`, `cf_examen_passages`) : Liluvine PROPOSE (`…/examens/proposer`, consigne libre, `LILUVINE_EXAMEN_SYSTEME`, validée par `cf.examen_valide`), le super-administrateur APPROUVE (ou programme lui-même) ; 1 h et 15 min de tolérance par défaut ; questions remises seulement pendant la plage d'entrée, une copie par apprenant, note sans corrigé, corrigé fermé avant et pendant l'examen ; aucun chevauchement. Tests : `backend/tests/test_centre_formation_lot504.py`. Reste : génération IA directement depuis le centre (aujourd'hui via le Story Studio), relance WhatsApp des apprenants avant un examen.


## Ergonomie et convivialité (recommandations du propriétaire, 01/12/2026 : « étends les règles d'ergonomie aux autres dépôts en respectant la charte graphique »)
- **Saisie assistée, jamais bloquée** : tout champ dont les valeurs courantes sont connues (fabricant, modèle, catégorie, ville, motif…) propose des suggestions dans la liste du champ, mais accepte une saisie libre ;
  un choix connu pré-remplit les champs liés SANS écraser ce que l'utilisateur a déjà saisi. Ce que les utilisateurs saisissent peut enrichir le référentiel (noms seulement, jamais de donnée personnelle ni d'un autre client).
- **Listes** : liste finie = liste déroulante (règle 10) ; plus d'une dizaine d'options = liste déroulante (choisir puis configurer l'élément), jamais toutes les options empilées sur la page.
- **Import de données externes** : action explicite d'un administrateur en trois temps — chercher, cocher, importer ; jamais d'import en bloc aveugle ; toast « … en cours » puis résultat (règle 17).
- **Nouvelle version** : un bandeau prévient l'utilisateur dès qu'une version plus récente est déployée (la page compare la version chargée à la version déployée — route de version ou fichier `version.json` du build — toutes les 5 minutes et au retour sur l'onglet),
  avec « Actualiser maintenant » / « Plus tard » ; personne ne reste sur une page périmée sans le savoir.
- **Une fenêtre, un geste** : « Nouveau … » dans l'en-tête de page, crayon dans la ligne, UNE fenêtre pour créer ET modifier, onglets pour les fiches riches ; pictogrammes expressifs plutôt que gros boutons ; modales dimensionnées (règle 11).
- **Fenêtres de création et de modification** (règle 16) : bandeau d'en-tête avec pastille de pictogramme colorée et titre, sections à liseré de couleur, libellés AU-DESSUS des champs, pictogramme dans chaque champ, astérisque sur les champs obligatoires,
  aide sous le champ, focus coloré, pied avec « Modifié, non enregistré » (règle 15). Pas de formulaire nu ni de champs sans mise en valeur ; les écrans existants suivent lot par lot, tout écran créé ou retouché applique la règle.
- **Outils et scripts livrés** : compte rendu concis (ce que fait l'outil, pas le détail de l'implémentation) pour garder une vue d'ensemble.
- **Charte graphique de CE dépôt** (ne jamais reprendre celle d'une autre plateforme, par exemple GeMAO : graphite / blanc / orange) : charte SAWALI décrite dans `design_guidelines.json` — bleu nuit `#0E1F3D` (barre latérale, bandeaux d'en-tête de fenêtre), bleu électrique `#1E90FF` (action principale, pastilles de section), portail clair `#F8FAFC` / `#FFFFFF`, texte `#0F172A`, bordures `#E2E8F0` ; interface ENTIÈREMENT en français. Application Android Loois Mobile : couleurs de `Theme.kt` (BleuNuit, Orange de sélection, BleuCiel, Vert, Rouge, OrangeFonce).

- Lot 537 (12/12/2026) : CYCLE DE VIE d'une consigne : « Suspendre » (statut `suspendue` : Liluvine ne l'applique plus, texte et dates gardés), « Modifier » (ce que Liluvine fera, dates, créneau d'un blocage ; la nature, la phrase d'origine, la source et l'état ne changent pas ; consigne active = nouveau texte appliqué tout de suite ; fenêtre avec « modifié, non enregistré »), « Relancer » (consigne suspendue, arrêtée ou terminée ; si la fin est dépassée, nouvelle fin demandée, sinon 422) : `consignes_liluvine.suspendre / modifier / relancer`, routes `POST /admin/liluvine-consignes/{id}/suspendre|relancer` et `PUT /admin/liluvine-consignes/{id}` (mêmes droits qu'« Arrêter »). « Arrêter » reste définitif mais une consigne arrêtée peut être relancée.
  SOURCE : champ `source` (« site » ou « whatsapp », posé par `creer(..., source=)` ; les anciennes consignes se déduisent de « donnée par ») ; le tableau montre « Source » puis « Phrase d'origine » AVANT « Ce que Liluvine a compris ». Tests : `tests/test_consignes_cycle_lot515.py`.

- Lot 538 (12/12/2026) : consigne « week-end » non suivie sur WhatsApp (journal Render : décision « prospect » à 09:40, consigne active). Cause : la consigne était au DÉBUT du prompt, diluée par le mode WhatsApp, le contexte et la base de connaissances ; dans le chemin « client », `prompt_selon_contrat` (prompt réglé dans les Paramètres) la REMPLAÇAIT. Correction : `liluvine_wa_autoreply` relit les consignes et les place TOUT À LA FIN du prompt (`consignes_liluvine.placer_en_dernier`, suivi d'un rappel de priorité absolue) pour les deux chemins ; sans consigne active le prompt reste identique. Tests : `tests/test_consignes_cycle_lot515.py`.

- Lot 567 (14/12/2026, propriétaire : « donner un numéro de ticket d'attente si la chaîne '@ticket' se trouve dans la consigne ») : TICKET D'ATTENTE (`backend/tickets_attente.py`). Une consigne active qui contient « @ticket » fait ajouter une instruction au prompt WhatsApp : l'IA écrit exactement « @ticket », et `remplacer_dans_reponse` (dans `liluvine_wa_autoreply`, juste avant l'envoi) le remplace par un vrai numéro `#LLV-<CODE>-<AAAA><compteur>` (ex. #LLV-SAWALI-202603 puis 202607). Compteur par client et par année dans `counters` (`ticket_attente_<CODE>_<AAAA>`), avancé d'un PAS ALÉATOIRE de 1 à 9 en une opération ; <CODE> = code du client de la ligne, « SAWALI » pour la plateforme. Un même contact garde son ticket toute la journée (fiche `liluvine_wa_autoreply_state.ticket_attente`). Sans consigne « @ticket », ou si la base est en panne, le marqueur est retiré : jamais envoyé tel quel, jamais de numéro inventé. WhatsApp seulement (appels et chat : aucun numéro). Tests : `tests/test_tickets_attente_lot567.py`. Reste possible : liste des tickets délivrés pour l'équipe.
- Lot 568 (14/12/2026, propriétaire : « si c'est possible alors l'implémenter aussi pour les appels ») : le ticket « @ticket » est aussi donné PENDANT UN APPEL décroché par Liluvine. `prompt_de_l_appel` ajoute `tickets_attente.INSTRUCTION_APPEL` quand une consigne active contient « @ticket » ; `Conversation.converser` remplace le marqueur (`remplacer_dans_appel` : même ticket du jour que par message, noté dans `wa_appels.ticket_attente`) ; `Conversation.dire` garde le numéro écrit dans la transcription et le fait DIRE caractère par caractère (`pour_la_voix` : « L L V, SAWALI, 2 0 2 6, 0 3 ») ; `_cloturer` l'ajoute au résumé et l'ÉCRIT à l'appelant par WhatsApp en tâche de fond (`ecrire_a_l_appelant`, résultat dans `ticket_attente_envoi`). Appels sortants de l'agenda : non concernés. Tests : `tests/test_tickets_attente_appels_lot568.py`.
- Lot 569 (14/12/2026, propriétaire après essai : « l'énoncé du ticket est trop long… juste le nombre… le texte complet contenant le numéro en entier ») : au téléphone, `forme_orale` ne rend plus que le NOMBRE qui suit l'année (« 3 », « 104 ») ; dès que le ticket est dit, `ecrire_a_l_appelant` envoie par WhatsApp le TEXTE COMPLET de la réponse (`wa_appels.ticket_attente_texte`) avec le numéro entier, une seule fois par appel (la clôture ne sert plus que de filet de sécurité). Ceci REMPLACE l'énoncé caractère par caractère du lot 568.

## Onglets : onglet actif mis en valeur (règle du propriétaire, 15/12/2026 : « Pour les onglets j'avais fait une règle sur Loois hier. Il faut la généraliser »)
- Sur TOUTES les plateformes et applications (web, WinForms, Android), dans tout jeu d'onglets : l'onglet ACTIF, et lui seul, a une police BLANCHE EN GRAS sur fond BLEU MARINE (`#0A1E3D`),
  avec un petit trait de couleur sous son texte (seulement sous le texte de l'onglet actif, pas sur toute la largeur de la barre). Les autres onglets restent sobres (texte foncé, fond clair ou transparent).
- Mise en œuvre globale, une seule fois par plateforme : web = feuille de style générale (onglet actif = `aria-selected="true"` ou `data-state="active"` sur `role="tab"`) ;
  WinForms = dessin de l'onglet par le programme (modèle : Loois `FormControleVentes.StyliserOnglets`, 14/12/2026). Modèle web : ALBARKA (`ShuyahBF/albarka-portal`) `frontend/src/index.css` (lot 134).
- Tout écran créé ou retouché applique la règle ; les écrans existants suivent lot par lot.

## Ressaisie des reçus et factures perdus (lot 580, propriétaire 17/12/2026 : panne de disque dur du 18 mars 2026 chez un client Biolog)
- Barre latérale de l'administrateur → « Ressaisie des reçus » (`/admin/ressaisie-recus`, `pages/admin/RessaisieRecusAdmin.jsx`) : une CAMPAGNE = client + jours à ressaisir (dates ou périodes collées, par exemple la colonne « Date » de l'export « Jours sans facture » de Loois) + numéros WhatsApp AUTORISÉS (obligatoires) + listes d'aide (preneurs en charge, caissiers).
- Accès de celui qui saisit, comme la « Remise des données » d'e-Kol : lien SIGNÉ (HMAC, `/ressaisie/<jeton>`, 30 jours au plus, révocable, renouvelable : l'ancien lien cesse de fonctionner), numéro WhatsApp prouvé par un code (5 minutes, 5 essais, 60 s entre deux codes), session de 4 heures. Différence VOULUE : liste de numéros vide = PERSONNE (on écrit des montants) ; réponse identique que le numéro soit autorisé ou non ; un numéro retiré perd tout de suite sa session.
- Saisie (`pages/public/RessaisieRecus.jsx`) : seulement l'EN-TÊTE de chaque pièce, colonnes de l'historique de Loois (Référence, Patient, N° Dossier, Date/Heure, Réglé, Montant, Part Assuré, Part Assureur, % PEC, Pour, Caissier). Référence d'ORIGINE lue sur la souche : « R-… » = reçu, « numéro/année » (ex. `0426/2026`) = facture d'hospitalisation ; unique par campagne. Montant = Part Assuré + Part Assureur (parts manquantes calculées, écart refusé). Jour « terminé » = plus de saisie tant que l'administrateur ne l'a pas rouvert.
- Rien n'est écrit dans la base du client : collections `ressaisie_campagnes`, `ressaisie_pieces`, `ressaisie_codes`, `ressaisie_sessions`, `ressaisie_journal`. Chaque pièce garde qui l'a saisie / modifiée ; toute suppression reste lisible dans le journal.
- Code : logique pure `backend/ressaisie_recus.py`, routes `backend/routes/ressaisie_recus.py`, calculs du site `frontend/src/lib/ressaisieRecus.js` (export CSV pour Excel). Tests : `backend/tests/test_ressaisie_recus_lot580.py`, `frontend/src/lib/ressaisieRecus.test.js`.
- Reste à faire : Loois envoie lui-même la liste des jours sans facture, puis affiche les pièces ressaisies (marquées « ressaisie ») dans son historique.

## Licences et codes d'activation de ShuMaint (lot 589, propriétaire 21/12/2026)
- ShuMaint = logiciel Windows de maintenance des disques (dépôts `ShuyahBF/ShuMaint`, privé, et `ShuyahBF/ShuMaint-MAJ`, public : versions publiées). Ses fonctions s'ouvrent selon une FORMULE :
  Basic (état, optimisation, sauvegarde), Pro (+ clonage, migration, partitions, clé USB de démarrage), Entreprise (+ cryptage, récupération, effacement) — répartition validée le 21/12/2026.
- Paramètres → « 🛠️ ShuMaint — licences et codes d'activation » (`ShuMaintLicencesSection.jsx`, administrateur) : licence = client, formule, liée AU POSTE ou À LA CLÉ USB (ne change plus), nombre de places, échéance.
  Code d'activation « XXXX-XXXX-XXXX » montré UNE fois et envoyé par WhatsApp (Liluvine : texte libre, sinon modèle d'authentification) ; seule son empreinte (HMAC) est gardée. Une licence ne se supprime pas : elle se désactive.
- Routes publiques de ShuMaint : `POST /api/shumaint/activer` (code + empreintes → PREUVE signée), `POST /api/shumaint/renouveler` (preuve précédente → preuve fraîche, ou refus : désactivée, échue, poste libéré),
  `GET /api/shumaint/cle-publique`. 10 codes faux par adresse IP en 15 minutes → 429. La preuve est un texte « clé=valeur » signé RSA 2048 / SHA-256 ; ShuMaint la vérifie avec la clé PUBLIQUE qu'il embarque
  et revient au socle après 7 jours sans renouvellement (règle appliquée par ShuMaint).
- CLÉ DE SIGNATURE : fabriquée par SAWALI au premier besoin, gardée CHIFFRÉE (Fernet dérivé de JWT_SECRET) dans `shumaint_reglages` ; jamais dans le dépôt. Une clé présente mais illisible (JWT_SECRET changé)
  n'est JAMAIS remplacée en silence (503) : les ShuMaint déjà livrés n'auraient plus la bonne clé publique. Changer JWT_SECRET oblige donc à republier ShuMaint avec la nouvelle clé publique.
- Code : logique pure `backend/shumaint_licences.py`, routes `backend/routes/shumaint_licences.py`, tests `backend/tests/test_shumaint_licences_lot589.py`. Collections `shumaint_licences`, `shumaint_reglages`.

- Lot 590 (21/12/2026) : SUIVI DES POSTES ShuMaint (formule Entreprise). `POST /api/shumaint/etat-poste` (publique, mêmes contrôles que le renouvellement : preuve SIGNÉE, bon poste, licence active ; 403 hors formule Entreprise)
  reçoit santé des disques, place libre des volumes et dernière sauvegarde planifiée ; tout est NETTOYÉ et borné (`shumaint_licences.nettoyer_etat` : une mesure hors bornes reste absente, jamais zéro) ; collection `shumaint_postes`
  (index unique licence + empreinte ; licence « clé USB » = une fiche par machine). Un disque qui DEVIENT critique déclenche UNE alerte WhatsApp au numéro de la licence, en arrière-plan (texte libre : remis seulement dans la fenêtre
  de 24 h, sinon l'alerte reste visible à l'écran). Écran : même rubrique des Paramètres, tableau « Suivi Des Postes » (`ShuMaintPostesSection.jsx`, `GET /api/admin/shumaint-postes`, sans empreinte ni IP). Tests dans `tests/test_shumaint_licences_lot589.py`.

- Lot 591 (21/12/2026) : TARIFS DE ShuMaint (propriétaire : « comme dans auRor, le coût des formules est défini dans SAWALI et affichable dans ShuMaint au-dessus de chaque formule »). Même rubrique des Paramètres,
  bloc « Tarifs Des Formules Et Mises À Niveau » (`ShuMaintTarifsSection.jsx`) : devise, prix et période de chaque formule, phrase facultative, prix des trois mises à niveau (Basic → Pro, Basic → Entreprise, Pro → Entreprise).
  Fiche `shumaint_reglages` (`id = "tarifs"`) ; `GET/PUT /api/admin/shumaint-tarifs` (administrateur) ; `GET /api/shumaint/tarifs` PUBLIQUE, gardée 60 s, lue par ShuMaint. Un prix non renseigné reste absent (jamais zéro) ;
  une formule supérieure moins chère sur la même période est refusée (`shumaint_licences.nettoyer_tarifs` / `tarifs_coherents`). La mise à niveau d'un client = changer la formule de sa licence (déjà possible, lot 589).

- Lot 592 (21/12/2026) : SONDAGE RÉSEAU DE ShuMaint INTERPRÉTÉ PAR L'IA (propriétaire : « les résultats d'analyse sont soumis automatiquement à Claude… disponible que pour la formule Entreprise »).
  `POST /api/shumaint/analyse-reseau` (publique, mêmes contrôles que `/shumaint/etat-poste` : preuve SIGNÉE, bon poste, licence active ; 403 hors formule Entreprise) reçoit les mesures (carte, pings passerelle / DNS / Internet,
  débits, sauts, trafic de fond, logiciels les plus connectés, constats locaux), les NETTOIE (`shumaint_licences.nettoyer_mesures_reseau` : nombres bornés, libellés courts, jamais une adresse IP ni un texte libre long),
  en fait un texte (`texte_mesures_reseau`) et le soumet à l'IA (`PROMPT_RESEAU` : VERDICT, POINT D'ÉTRANGLEMENT, CAUSES PROBABLES, À FAIRE ; modèle `SHUMAINT_IA_MODELE`, défaut `claude-sonnet-5`). 12 analyses par heure et par licence
  (mémoire du serveur), 422 sans mesure exploitable, 503 si l'IA est indisponible (le diagnostic local de ShuMaint reste valable), 70 s au plus. Rien n'est gardé en base. Tests : `tests/test_shumaint_licences_lot589.py`.

- Lot 593 (23/12/2026) : NOTES VOCALES WHATSAPP (propriétaire : « le correspondant n'arrive pas à lire »). Cause : Chrome / Edge enregistrent en `audio/webm`, envoyé tel quel alors que WhatsApp ne lit que AAC, MP4 (AAC), MP3, AMR et OGG / Opus.
  `backend/audio_wa.py` (`preparer_audio`, bibliothèque `av`) lit le format RÉEL du fichier et convertit en OGG / Opus mono ce qui n'est pas lisible (WebM, Opus dans MP4, WAV…) dans `POST /me/whatsapp/send-media` (dans un thread) ; une vraie vidéo n'est jamais touchée ;
  fichier illisible = 415 avec message clair, rien n'est envoyé. Tout nouveau chemin d'envoi d'audio enregistré passe par `preparer_audio`. Tests : `tests/test_audio_wa_lot593.py`.
- Lot 594 (23/12/2026) : TRANSFERT D'UNE ANCIENNE NOTE VOCALE (propriétaire : « ça transfère toujours en .webm »). Le transfert réutilise la copie stockée : une note envoyée avant le lot 593 restait un `.webm`, partie comme document.
  `routes/wa_transfert.adapter_audio` convertit la copie (`audio_wa.preparer_audio`), l'enregistre comme nouveau fichier `.ogg` et transfère celui-ci ; fichier perdu ou illisible = motif clair, rien n'est envoyé. Tests : `tests/test_audio_wa_lot593.py`.
- Lot 595 (23/12/2026) : TEXTE JOINT À UNE NOTE VOCALE (propriétaire : « la note associée au vocal n'est pas transmise »). Meta n'accepte aucune légende sur un audio : après un audio envoyé avec succès (`/me/whatsapp/send-media`) et au transfert (`construire_envois`),
  le texte part dans un SECOND message. Au transfert on ne prend que `media_caption`, jamais `body` (pour un son reçu il contient la transcription automatique). Échec du texte = avertissement à l'agent. Tests : `tests/test_audio_wa_lot593.py`.
- Lot 596 (23/12/2026) : REMISE DES DONNÉES (propriétaire : module « Remise de données » d'e-Kol, de A à Z pour SAWALI, avec le choix de la plateforme, HORS rupture de contrat). Barre latérale de l'administrateur → « Remise Des Données »
  (`pages/admin/RemiseDonneesAdmin.jsx`) : 1) plateforme (Aizenta, Biolog, e-Kol) 2) client 3) table 4) colonnes et formats ; fichiers conservés (ZIP pour clé USB) ; partages signés (10 jours au plus, UN client d'UNE plateforme,
  numéros OBLIGATOIRES) ; messages WhatsApp avec état de remise ; journal et blocages (IP, numéros). Page publique `/remise/<jeton>` (code WhatsApp, session d'une heure). Source des données : tables synchronisées par Loois
  (`hf_<application>_<site>_<table>`) ; rien n'est lu chez le client. Mots de passe / clés jamais exportables, santé décochée au départ. Fichiers sur R2 (préfixe `remise-donnees/`, REFUSÉ par `/api/files`) sinon en morceaux MongoDB.
  Code : `backend/remise_donnees.py`, `backend/routes/remise_donnees.py` (collections `remise_*`), tests `backend/tests/test_remise_donnees_lot596.py`. Pas de volet contrat de rupture (CTR) d'e-Kol.
- Lot 597 (23/12/2026, propriétaire : « 'Schéma Explorer' de Loois permet de disposer de la structure des tables HFSQL. C'est plutôt cela qu'il faut utiliser ») : la Remise des données liste TOUTES les tables du schéma
  (`backend/loois_schemas`, `charger_schema`) avec leurs colonnes, et tous les clients connus (clés Loois, synchro). Les données restent celles des tables remontées ; « Demander la synchronisation » ajoute la table à la liste
  du CLIENT (surcharge `loois_synchro_config`, 60 tables au plus ; le client ne suit alors plus la liste commune). Schéma d'Aizenta désormais COMPLET (549 tables, `schemas/aizenta/structure.json` de la branche `main` de Loois) :
  après une nouvelle publication par l'Explorateur, relancer `python backend/outils/maj_schemas_loois.py <dépôt loois>`.
- Lot 598 (24/12/2026, propriétaire : « que cela soit possible pour au moins avoir la structure ») : bouton « Exporter la structure » à côté de « Créer les fichiers » (colonnes cochées : type, taille, décimales, sensible ;
  Excel et / ou JSON), possible sans aucune ligne remontée. Fichier conservé et partageable comme les autres (`nature = "structure"`), route `POST /admin/remise-donnees/structure`.
- Lot 599 (24/12/2026, propriétaire : « mémoriser les colonnes partagées… Si on veut on pourra sélectionner/désélectionner ») : à chaque export réussi (fichiers ou structure), les colonnes cochées sont retenues
  (`remise_selections`, clé plateforme / client / table) et recochées à la prochaine sélection de la même table ; elles restent modifiables.
- Lot 600 (24/12/2026, propriétaire : « un contact n'est flaggé 'Prospect' que s'il n'est pas en base ») : plus aucun marquage automatique « prospect » sur une fiche EXISTANTE (publicité, ligne « prospects »,
  modèle de réponse, import d'un numéro déjà connu, rattrapage nocturne). Seuls les NOUVEAUX contacts sont marqués ; le bouton manuel est inchangé. REMPLACE les lots 275 / 276 / 526 sur ce point.


- Lot 601 (24/12/2026) : POINTAGES DES CONSULTATIONS (barre latérale de l'administrateur, `/admin/pointage-consultations`) : les médecins notent souvent le N° DE DOSSIER à la place du reçu « R-… ».
  Photos transcrites par l'IA en arrière-plan (jamais gardées), lignes corrigées à l'écran, puis lecture SEULE chez le client (`DOSSIER EXAMEN.Dos_num` → `Numéro_Enreg` → `Patient` ; `VenteClinique.Dossier` (texte), références « R-… » non supprimées).
  Rapprochement : montant puis date de la page ; un nom sans rapport, un montant différent ou plusieurs reçus sont signalés, jamais tranchés en silence. Logique pure `backend/pointage_consultations.py`, routes `backend/routes/pointage_consultations.py`
  (collection `pointage_consultations`), tests `tests/test_pointage_consultations_lot601.py`.

- Lot 602 (24/12/2026) : CORRESPONDANTS DES POINTAGES (écran « Pointages Des Consultations » → « Correspondants Autorisés ») : par client, numéros WhatsApp autorisés et lien signé `/pointage-recus/<jeton>` (90 jours au plus, révocable ; modifier = nouveau lien).
  Un numéro autorisé envoie les photos à Liluvine sur WhatsApp (regroupées 45 s ; crochet dans `server_parts/p12_sms.py`) ou par le lien (code WhatsApp) ; SAWALI cherche les reçus et RENVOIE au numéro d'origine un PDF (n° de reçu, date, montant, motif des non retrouvés).
  Numéro mal lu : recherche parmi les numéros voisins du seul dossier au même nom (au moins deux mots), toujours signalée « à vérifier ». 40 photos par client et par jour. Sur WhatsApp, la photo reste dans la conversation comme tout média reçu.
  Code : `backend/routes/pointage_correspondants.py`, tests `tests/test_pointage_correspondants_lot602.py`.
- Règle du propriétaire (24/12/2026) : « À la fin de tout travail d'implémentation fusionne et pousse toujours ».

- Lot 603 (24/12/2026) : « Correspondants Autorisés » comme la Remise des données, en onglets : envoi et RENVOI du lien par Liluvine (%l = lien, %e = client ; numéros autorisés seulement) avec état de remise,
  journal des accès (`pointage_recus_journal`), blocage d'IP et de numéros (code, session, photos et messages refusés), page `/pointage-recus` avec prise de photo directe. Mêmes fichiers et tests que le lot 602.

- Lot 604 (24/12/2026) : pointages. Le numéro écrit peut être un N° DE DOSSIER ou un N° DE PATIENT (`Numéro_Enreg`) : les deux sont essayés, seul celui dont le nom concorde est retenu (reçus = dossiers de ce patient) ;
  numéro de départ facultatif (écran, lien, légende WhatsApp) pour les chiffres de tête perdus ; historique `pointage_traitements` (durée, motif) ; jauge et sablier (`JaugeTraitement`) ; message WhatsApp à la fin,
  réussie ou non ; date et heure dans le nom du PDF. Aucun reçu retrouvé = `diagnostic` enregistré sur la lecture (5 références récentes et leur colonne Dossier, sans nom).

- Lot 605 (24/12/2026) : le journal des pointages montre à l'ADMINISTRATEUR le code envoyé, jusqu'à son expiration, même utilisé ou remplacé (demande du propriétaire, pour guider l'utilisateur ; l'usage reste unique) ; code gardé chiffré dans `pointage_recus_codes`, jamais écrit dans le journal.

- Lot 606 (24/12/2026) : pointages — purge du journal des accès (tout ou par ancienneté, la purge reste inscrite) ; PDF : colonne « Montant » remplie (montant lu marqué * sans reçu), motif en rouge sous le patient (plus de colonne « Observation ») ;
  sur téléphone le PDF vient d'une adresse signée de 10 minutes en `attachment` (nom daté conservé) ; le journal dit si le PDF a été téléchargé et permet de le télécharger. Constat : les numéros écrits sur les pages ne correspondent pas aux `Dos_num` récents du client.

- Lot 607 (24/12/2026, vérifié par le propriétaire dans Biolog) : le numéro écrit par les médecins est `VenteClinique.Matricule` (= `Patient.Numéro_Enreg`). Les reçus se cherchent TOUJOURS par `Matricule` (jamais par `Dossier`) ;
  un n° de dossier reste accepté en second (il mène à son patient, puis à ses reçus). Libellé à l'écran et dans le PDF : « ID patient ».

- Lot 608 (24/12/2026) : `VenteClinique.Caisse` = `NTC` pour un reçu de caisse, `FCT` pour une facture d'hospitalisation. Le pointage des consultations ne retient que `NTC`.

- Lot 609 (24/12/2026, propriétaire : « si Caisse=NTC tu affiches un reçu de caisse et si Caisse=FCT que c'est une facture d'hospitalisation ») : le pointage cherche les DEUX (remplace le filtre du lot 608) ;
  la nature est écrite à l'écran, dans la liste de choix, le PDF et le CSV. Brouillons toujours écartés (NTC = « R-… », FCT = « numéro/année »).

- Lot 610 (24/12/2026, propriétaire : « toutes ces mesures de maintenance seront transmises à SAWALI si… un client/tenant est associé à la machine ») : `backend/routes/shumaint_machines.py`
  (`POST /api/shumaint/machine` et `/mesures`, publiques, bornées par IP ; collections `shumaint_machines`, `shumaint_mesures`, 500 mesures par machine). RIEN n'est gardé d'une machine non rattachée, hormis son annonce ;
  indépendant de la licence ; un changement de client ne montre jamais les mesures de l'ancien. Écran : Paramètres → ShuMaint → « Machines Et Mesures De Maintenance » (`ShuMaintMachinesSection.jsx`). Tests : `tests/test_shumaint_machines_lot610.py`.

- Lot 611 (24/12/2026, propriétaire : « un PDF unique par client et par période. La régénération se fait sur tout le PDF par relecture et comparaison avec la colonne de VenteClinique ») : `POST /api/admin/pointage-globaux`
  relit chaque envoi de la période (date de la page, sinon de l'envoi) puis fabrique le PDF ; un envoi non relu = échec (jamais de données périmées) ; doublons écartés et listés au pied du PDF ;
  un reçu choisi à la main est gardé à la relecture. Écran : `components/PdfPeriodePointages.jsx`.

- Lot 612 (24/12/2026, capture du propriétaire : « mauvais alignement de la page » sur téléphone) : un `sr-only` au bout d'un tableau large échappait au cadre `overflow-x-auto` et élargissait la page
  (1089 px au lieu de 393). Règle globale dans `index.css` : `:where(th, td, label, button, a):has(> .sr-only) { position: relative }`.

- Lot 613 (24/12/2026, propriétaire : PDF faux à cause du rapprochement, à refaire sans redemander la photo) : bouton « Refaire Et Renvoyer » → `POST /api/admin/pointage-consultations/{id}/refaire` : relecture chez le client
  puis renvoi du PDF au numéro d'origine (encore autorisé et non bloqué ; hors fenêtre de 24 h : message invitant à ouvrir le lien). Relecture en échec : rien n'est envoyé.

- Lot 614 (24/12/2026, propriétaire : noms lus en grande partie faux, vérifié dans Biolog) : le numéro lu fait foi ; il est cherché dans `Patient.Numéro_Enreg` et le nom de ce fichier remplace « Patient lu »
  (`VenteClinique.Libellé` n'est qu'une copie par défaut, jamais la référence). Nom de la page gardé dans `patient_lu` ; numéro existant jamais changé à cause du nom ;
  nom très différent sans montant ni date qui recoupe = « à vérifier ».

- Lot 615 (24/12/2026, propriétaire : PDF utilisé pour payer les honoraires, « l'image soit archivée et référencée » ; « Toute modification doit être historisée ») : chaque photo reçue (écran, lien, WhatsApp) est ARCHIVÉE
  dans `pointage_photos` sous « PH-année-numéro » (REMPLACE « les photos ne sont pas gardées » des lots 601-602), jamais supprimée par l'écran ; numéro par ligne et photos en annexe du PDF. Date et médecin de page corrigeables ;
  historique `pointage_modifications` (corrections, page, choix du reçu, relecture, suppression : avant / après, qui, quand). Composant `components/PreuvesPointage.jsx`.

- Lot 616 (24/12/2026) : sur la ligne en cours d'édition, pictogramme du verdict, recherche par NOM (`POST /api/admin/pointage-consultations/patients`, 4 premières lettres de chaque mot, choix dans une fenêtre) et par NUMÉRO
  (`…/lignes/{ligne}/patient` : identité + reçus, ligne enregistrée et historisée) ; photo de la page affichée en flottant à côté du tableau ; « Joindre La Photo » aux pages lues avant l'archivage (jamais de remplacement) ; filtre par verdict.
- Lot 617 (24/12/2026) : pointages, cadre fin bleu nuit autour de la ligne en cours d'édition.
- Lot 618 (24/12/2026) : pointages, onglets « Contenu » / « Photo/Image », filtre par page, verrouillage de lignes (`PUT …/verrous` ; verrouillée = jamais modifiée, ni par la saisie, ni par une relecture, ni par le PDF de période)
  et clôture d'une page quand toutes ses lignes sont verrouillées (`PUT …/pages/{page}/cloture` ; réouverture possible et historisée ; lecture avec page clôturée non supprimable).
- Lot 619 (24/12/2026) : Remise des données, « Ajouter des fichiers » à un partage actif (`POST /admin/remise-donnees/partages/{id}/fichiers` : même client et plateforme, lien / numéros / échéance inchangés, journal `fichier_ajoute`).

- Lot 620 (25/12/2026) : ARCHIVES DES SESSIONS ShuMaint (propriétaire : actions, résultats, notifications, datés / signés). `POST /api/shumaint/session` (même règle que le lot 610 : machine rattachée seulement ; signature RSA du poste vérifiée ; chemins déjà masqués par ShuMaint ;
  une clé différente de la première est signalée), collection `shumaint_sessions` (200 par machine). Écran : fenêtre des mesures → « Journaux Des Sessions ». La signature prouve que le texte vient de la clé du poste, pas qu'un administrateur du poste n'a rien retouché avant l'envoi.

- Lot 621 (25/12/2026) : `POST /api/shumaint/analyse-processus` (mêmes contrôles que le sondage réseau : preuve signée, Entreprise ; contrôle commun `licence_entreprise`) : l'IA explique UN processus (`SL.texte_processus` : champs fixes, nom d'utilisateur retiré du chemin, jamais d'adresse IP), 30 par heure et par licence, rien n'est gardé.

## Reproduire un module d'une autre plateforme : TOUT reprendre (règle du propriétaire, 26/12/2026)
- Quand on reproduit un module ou des fonctionnalités d'une autre plateforme, TOUS les éléments qui existent dans la source sont reproduits et adaptés
  (écrans, boutons, filtres, pictogrammes, barres, réglages, états, messages, droits). « Sinon on a perdu du temps pour rien. »
- L'interface peut changer selon la charge graphique de la destination ; les éléments et les fonctionnalités, eux, doivent tous y être.
- Méthode : lire le code de la source AVANT d'écrire, dresser la liste de ses éléments, la cocher un à un dans la cible, et donner cette liste
  dans le compte rendu. Un élément impossible à reprendre est signalé au propriétaire avant la livraison, jamais retiré en silence.

- Lot 632 (27/12/2026) : TICKETS D'ATTENTE gardés (collection `tickets_attente`) et listés sur l'écran « Consignes à Liluvine » (`TicketsAttente.jsx`, « Rappelé »).
- Lot 633 (27/12/2026) : Centre de formations — ATTESTATION de réussite (`backend/centre_attestations.py` : examen programmé, ou évaluation libre sans corrigé lu avant ; PDF avec code et QR ; page publique `/centre/attestation/<code>`, collection `cf_attestations`) et RAPPEL WhatsApp d'un examen (aperçu puis confirmation, un par 12 h ; hors fenêtre de 24 h, modèle Meta des envois en masse s'il est réglé). Test `tests/test_centre_attestations_lot633.py`.
- Lot 634 (27/12/2026) : paiements du centre — paiement DÉCLARÉ par l'apprenant (référence obligatoire ; validé par SMS sinon « à vérifier » par le super-administrateur), TARIF par client et ÉCHÉANCIER par salle (`cf.situation_salle`). Test `tests/test_centre_paiements_lot634.py`.
- Lot 635 (27/12/2026) : ressaisie liée à Loois (`/api/loois-ressaisie/{campagnes,jours,pieces}`, clé « SQL à distance » `X-Loois-Sql-Cle`) ; une campagne créée par Loois n'a AUCUN numéro autorisé ; champ `base` = base HFSQL du client. Test `tests/test_ressaisie_loois_lot635.py`.

- Lot 637 (27/12/2026) : le plan du réseau de ShuMaint devient un diagramme : `nettoyer_plan` garde formes, taille, couleurs, adresse IP et `styles` des lignes (listes permises, mêmes que `PlanReseauLogique` de ShuMaint). Test dans `test_shumaint_rapports_lot625.py`.

- Lot 638 (27/12/2026) : `nettoyer_plan` garde les points de passage des lignes (`styles[].points`, 8 au plus).

- Lot 639 (27/12/2026) : `nettoyer_plan` garde les dessins importés (type `dessin`, `images` PNG base 64) et les types caméra, onduleur, téléphone, smartphone, tablette.

- Lot 643 (28/12/2026) : application Android « Centre » (`android/centre`, paquet `bf.sawali.centre`, publiée dans ShuyahStore) : le Centre dans un navigateur intégré, compte Centre (code WhatsApp) ; pont `window.CentreAndroid.enregistrerPdf` pour l'attestation ; bouton Google masqué dans un navigateur intégré.
  Salle payante non réglée : visible, fermée, « Abonnement Requis ou Payant pour accéder à cette ressource ».

- Lot 644 (28/12/2026) : SERVEUR DE POLLEN-I logé dans SAWALI (le service gratuit `polleni-api` avait été suspendu par Render) : dossier `backend/pollen_i/` (SOURCE désormais, le dépôt `ShuyahBF/Claude` ne garde que l'application Android), monté sous `/pollen-i`.
  Base SÉPARÉE « polleni » sur le même cluster ; MONGO_URL, ANTHROPIC_API_KEY, GOOGLE_CLIENT_ID et GOOGLE_CLIENT_SECRET sont celles de SAWALI, sauf si une variable `POLLENI_…` du même nom existe (lot 644.1) ; adresse publique `POLLENI_ADRESSE_PUBLIQUE` (défaut `https://api.sawalismartsystems.com/pollen-i`).
  Les pages HTML utilisent des adresses RELATIVES (`api/…`, `carte/…`) ; imports relatifs dans le paquet. Tests : `python -m pytest pollen_i/tests`.

- Lot 662 (29/12/2026, propriétaire : « l'affichage d'une file d'attente basculerait par moments sur les chaînes d'actualités avant de revenir à la liste ») : ÉCRANS DE FILE D'ATTENTE.
  Page télé `/api/file-attente/tv` (`backend/file_attente_tv.html`, ES5) : elle affiche un CODE à 6 chiffres (1 h), relié dans Paramètres → « 📺 Écrans De File D'Attente » (`FileAttenteEcransSection.jsx`, administrateur) ;
  réglages par écran : nom, client suivi, source d'actualités (aucune / flux vidéo / page web, https seulement), durées d'alternance (15 à 3600 s), son, message. Ticket = `tickets_attente` : en attente → APPELÉ (`appele_le`, `guichet`) → terminé (`rappele`) ;
  « Appeler » et « Nouveau Ticket » (guichet, sans téléphone) sur l'écran Consignes → Tickets d'attente (administrateur et superviseur). Un appel ramène la liste (20 s au moins) avec un signal sonore.
  La télé ne reçoit que des NUMÉROS (jamais nom ni téléphone) et prouve son identité par un secret gardé chez elle (empreinte en base, collection `file_attente_ecrans`). Règles pures `backend/file_attente.py`, routes `backend/routes/file_attente.py`,
  tests `backend/tests/test_file_attente_lot662.py`. Application Android TV `android/file-attente` (`bf.sawali.fileattente`, pont `FileAttenteTele.quitter()`, question « ouvrir à l'allumage » au premier lancement). Impossible sur webOS grand public (ni démarrage automatique, ni application de fond).
  Reste possible : chaîne reçue par l'antenne (image dans l'image), annonce vocale du numéro, plusieurs files par écran.

- Lot 663 (29/12/2026, propriétaire : « logo de Sawali Smart Systems fusionné avec l'avatar de Liluvine (à préparer côté SAWALI pour réutilisation)… si avatar absent ou invalide on utilisera juste le logo ») : PASTILLE DE LILUVINE.
  `GET /api/liluvine/pastille.png?taille=48|96|192|512` (PUBLIQUE, PNG, 10 min de cache) : logo arrondi en haut à gauche, avatar en rond en bas à droite (40 % du côté, liseré blanc). Avatar = celui de Paramètres → « Liluvine PRO — Personnalisation visuelle (Branding) »,
  lu seulement s'il est un fichier de SAWALI (`/api/files/<id>` ; une adresse extérieure n'est jamais téléchargée) et une vraie image (Pillow) ; une COPIE réduite est gardée en base (`liluvine_pastille`) : le 29/12/2026 le fichier d'origine avait disparu (404).
  États montrés à l'administrateur (bloc « Pastille Des Notifications », Actualiser, Copier l'adresse) : valide / aucun / absent / invalide / externe. Règles pures `backend/pastille_liluvine.py`, routes `backend/routes/pastille_liluvine.py`, logo `backend/pastille/logo_sawali.png`,
  tests `backend/tests/test_pastille_liluvine_lot663.py`. Toute bulle de notification de Liluvine (site, applications Android) utilise CETTE adresse, jamais une copie de l'image dans l'application. Android : la petite icône de la barre d'état reste une silhouette d'une couleur (imposé par Android) ; la pastille sert de grande image.
  Reste : brancher les bulles (site : en bas, non envahissantes ; téléphone et tablette : notifications Android en haut, hors application).

- Lot 664 (29/12/2026) : BULLES DE LILUVINE SUR LE SITE. Composant UNIQUE `frontend/src/components/PastilleLiluvine.jsx` (image du lot 663, robot de secours si elle ne se charge pas, pictogramme d'état facultatif dans le coin) utilisé par `LiluvineLiveToast.jsx`
  (« Liluvine vient de répondre à WhatsApp ») et `AlertesAppelsLiluvine.jsx` (« Liluvine appelle »). Règle du propriétaire : dans un navigateur, les bulles de Liluvine s'affichent EN BAS (`position: "bottom-right"`), jamais en haut ; toute nouvelle bulle de Liluvine reprend ce composant et cette position.
  Android : Pollen-i 1.50.0 pose la même pastille en grande image de ses alertes (`PastilleLiluvine.kt`, dépôt `ShuyahBF/Claude`).

- Lot 665 (29/12/2026, capture du propriétaire, Loois Mobile zone PHL : « NON LU : 27/04/2026 (The numerical value is too large to fit into a 96 bit decimal.) ») : une pièce de `VenteClinique` porte dans une colonne numérique une valeur que le service Windows ne peut pas lire ;
  toute la requête échouait, donc tout le jour. `routes/android_loois._lire_plage` coupe la plage en échec en deux jusqu'à l'heure ronde, puis `android_loois.lire_plage_sans_nombres_illisibles` lit les colonnes sans nombre, chaque colonne numérique à part, et la colonne fautive pièce par pièce :
  seule la valeur illisible reste vide (comptée 0) et elle est annoncée avec les jours non lus (« NON LU : montant de la pièce R-… du … »). Rien ne change chez le client ni dans l'application. Non couvert : la méthode « page par page » du téléphone (`/android/caisse/pieces`). Tests : `tests/test_android_nombres_illisibles_lot665.py`.

- Lot 666 (29/12/2026) : suite du lot 665. `/android/caisse/pieces` (méthode « Page par page ») relit aussi un jour refusé pour un nombre trop grand, MAIS seulement si le téléphone envoie `illisibles: true` (Loois Mobile 1.25.3, lot M22.3) : un ancien téléphone garde l'échec, jamais un zéro silencieux.
  Les réponses portent `valeurs_illisibles` ; Loois Mobile les affiche « Valeur illisible : … » (`mentionsDeLecture` dans `DocumentsCaisse.kt`), « NON LU » restant réservé aux jours réellement non lus. `jours_non_lus` contient toujours ces valeurs pour les téléphones d'avant la 1.25.3.

- Lot 667 (29/12/2026, propriétaire : « dans l'extraction des données pour documents caisse (requêtes SQL distantes), insérer la colonne matricule de VenteClinique ») : `android_loois.COLONNES_PIECE` et `COLONNES_PIECE_SURES` lisent `[Matricule]` (texte, n° du patient) EN FIN de liste (les positions 0 à 10 ne bougent pas) ; `lire_pieces` rend `matricule`.
  Loois Mobile 1.25.4 (lot M22.4) : colonne « ID Patient » après « N° Dossier » dans l'Excel et le PDF, ligne « ID patient » dans l'aperçu d'une pièce, recherche possible par ce numéro. Un ancien téléphone ignore le champ.

- Lot 668 (29/12/2026, propriétaire : « rendre toutes les colonnes triables quand cela est possible ; ouvrir cette page avec le tableau trié par date/heure décroissante ») : « Historique De Nos Interventions » (`pages/portal/Interventions.jsx`) :
  en-têtes `ThTri` sur les deux tableaux (interventions, factures émises), valeurs de tri pures dans `lib/triInterventions.js` (test `triInterventions.test.js`) ; ouverture = `TRI_INITIAL_INTERVENTIONS` (date desc ; l'heure de début ou de création départage un même jour).
  `ThTri` accepte `apres` (élément placé après le bouton, ex. le filtre « Client lié ») et `classeBouton`. « Note vocale » et « Actions » ne sont pas triables.
  Même lot : `android_loois.COLONNES_RECU` finit par `Matricule` et `lire_recus` rend `matricule` (même contrat que la passerelle locale de Loois Windows, PR Loois 402).

- Lot 669 (29/12/2026, propriétaire, capture de « Tickets d'intervention » : « trier par date décroissante, je peine à me retrouver ») : `GET /me/tickets` retrie par date RÉELLE d'ouverture (`backend/tickets_tri.py`, test `tests/test_tickets_tri_lot669.py` : la base triait `opened_at` comme un texte, formes « Z » / « +00:00 » / sans fuseau mélangées) ;
  page `pages/portal/Tickets.jsx` : liste « Trier par » (`lib/triTickets.js`, test `triTickets.test.js`), défaut = date d'ouverture la plus récente en haut ; le choix n'est pas mémorisé d'une visite à l'autre.

- Lot 670 (29/12/2026, propriétaire : « j'ai créé un ticket aujourd'hui et il n'apparaît pas », bulle noire) : la demande était rattachée au ticket déjà ouvert du client (lot 54), motif et notes perdus. La bulle envoie `si_ouvert="demander"` puis propose « Ajouter à ce ticket » ou « Créer un nouveau ticket » (ce dernier : personnel habilité seulement) ; `tickets_clients.noter_demande` garde la demande dans les notes ; la bulle ouvre `/portal/tickets?numero=…`.
  Même lot : « Trop de requêtes envoyées cette heure » (Loois Mobile, jours sans facture) : les LECTURES d'un téléphone ont leur quota (`LECTURES_MOBILE_PAR_HEURE` = 4000 par téléphone), le quota commun de 600 reste pour le reste. Tests : `tests/test_lot670_bulle_ticket_et_quota_mobile.py`.


- Lot 671 (30/12/2026) : un même code client peut avoir une CLINIQUE (Biolog) et une PHARMACIE (Aizenta). Toute demande « SQL à distance » porte `application` (« biolog » / « aizenta ») et la réponse d'une autre base est refusée
  (`base_attendue`, exception PHL = « myAurora »). Constat : le service de PHL, en /doc=PHL, répondait à la clinique depuis « myAizenta-PHL » sans message. Tout nouvel appelant de la file fournit `application`. Tests : `tests/test_lot671_bases_clinique_pharmacie.py`.

- Lot 672 (30/12/2026) : la fiche « service Windows » d'un poste inclut le CLIENT (`controle_distance.id_fiche_service`) : deux serveurs « XERVEUR » de clients différents partageaient une fiche et « Prendre la main » ouvrait le mauvais. Sans nom de site, le nom affiché porte le client. Tests : `tests/test_controle_distance_lot672.py`.

- Lot 675 (30/12/2026) : relais des mises à jour de Loois (`routes/loois_relais_maj.py`, `/api/loois-maj/releases` et `/fichier/{version}/{nom}`, publics : dépôt Loois-MAJ seulement, 700 Mo par heure et par adresse IP ; Loois n'y passe que si GitHub ne répond pas). Test `tests/test_loois_relais_maj_lot675.py`.

- Lot 676 (30/12/2026) : tableau « Postes Loois » : version en cours (cache du relais, jamais d'attente de GitHub) et version des postes en retard (`versions_postes_loois.py` : en-tête X-Loois-Version, sinon présence de la même machine sans confondre les homonymes). Test `tests/test_versions_postes_lot676.py`.

- Lot 677 (30/12/2026) : identifiants Windows du contrôle à distance cherchés par client + nom de machine (`_identifiants_du_poste`), plus seulement par nom de site. Test `tests/test_controle_distance_lot677.py`.

- Lot 678 (30/12/2026) : Loois mobile — le nom d'un patient est celui du fichier `Patient` pour l'ID Patient (`VenteClinique.Matricule`), jamais la copie `Libellé` ; sinon libellé + « (non vérifié) » (même règle que Loois Windows). Test `tests/test_android_noms_patients_lot678.py`.

- Lot 679 (30/12/2026) : contrôle à distance — les boutons de la barre et le clavier virtuel ne prennent jamais le focus (`onMouseDown` + `preventDefault`) : « Entrée » après « Coller » réactivait le bouton et recollait le texte.

- Lot 680 (30/12/2026) : contrôle à distance — pointeur flèche, viseur seulement quand le poste signale une zone de saisie (message `curseur` de Loois, déjà relayé par le serveur).

- Lot 681 (30/12/2026, captures du propriétaire) : une facture d'hospitalisation a Caisse = « NTC » (« FCT » est dans « Mag ») : la nature se lit dans la RÉFÉRENCE ; son montant = PArtAssuré + PArtAssureur (« Montant » = part patient seule). Corrige les lots 608-609.

- Lot 682 (30/12/2026) : Documents de caisse de Loois Mobile — facture : montant = part assuré + part assureur, heure lue dans « HAppel » (même règle que Loois Windows).

- Lot 683 (30/12/2026) : HISTORIQUE DES DOCUMENTS DE CAISSE À DISTANCE (`backend/historique_distant.py`, routes `historique_distant.py`) : numéros autorisés (cliniques obligatoires, avec / sans détails, e-mail, expiration), commande WhatsApp « historique PHL … », file servie au service Windows Loois (`/api/loois-histo/poste/…`, clé CLIENT), fichier gardé 24 h puis remis par WhatsApp et e-mail. Reste : boutons dans Loois Mobile et Loois Windows.

- Lot 684 (30/12/2026, propriétaire : « pas de boutons spécifiques ») : les boutons Excel / PDF EXISTANTS appellent la fonction distante. Loois Mobile : routes `/android/historique` (téléphone avec `numero_historique` réglé par le super-administrateur, superviseur ou laboratoire ; sinon fabrication sur le téléphone comme avant). Loois Windows en client distant : `/loois-sql/historique` (clé « SQL à distance »).

- Lot 685 (30/12/2026, propriétaire : « %PEC=0 implique un client comptant ») : documents de caisse (`android_loois.lire_pieces`) et pointage des consultations (`recu_de`) : pour % PEC = 0, montant = colonne « Montant », part assuré = montant, part assureur = 0 (même règle que Loois Windows). Un % PEC non lu ne décide rien. Test `tests/test_comptant_lot685.py`.

## Couleurs des libellés et des valeurs (règle du propriétaire, 31/12/2026)
- Sur tout écran et page (web, WinForms, Android) : les TEXTES (libellés de champs, en-têtes de colonnes, intitulés) sont en BLEU NUIT (`#0A1E3D`)
  et en GRAS ; les VALEURS des données (listes, champs de saisie, cellules de tableau) sont en NOIR. Les couleurs qui signalent un état (montant,
  alerte, référence, ligne sélectionnée, onglet actif) restent. Mise en œuvre globale (feuille de style ou fonction unique) ; les écrans existants
  suivent lot par lot, tout écran créé ou retouché applique la règle.

- Lot 686 (31/12/2026) : règle des couleurs appliquée par un seul bloc à la fin de `frontend/src/index.css` (libellés, `th`, `dt` en bleu nuit gras ; champs, `td`, `dd` en noir ; états colorés, zones sombres et lignes sélectionnées inchangés). Ne pas écrire de sélecteur sur plusieurs lignes entre deux parties d'un même élément.

## Paramètres = réglages rares (règle du propriétaire, 31/12/2026)
- La page Paramètres ne contient que ce qu'on n'exécute pas régulièrement (réglages, listes d'autorisations, clés). Ce qui sert à interroger,
  lancer, suivre ou obtenir des résultats est une page du menu (par exemple sous « Loois SQL distant »), avec un lien depuis la rubrique de réglage.
  Les écrans existants suivent à la demande ; tout nouvel écran applique la règle. Lot 687 : historique de caisse à distance.

- Lot 688 (31/12/2026) : historique à distance, limites PAR NUMÉRO (WhatsApp et Loois Mobile) : 2 par jour et 6 h d’écart par défaut, réglables sur la fiche, compteur réinitialisable ; échec / expirée ne compte pas ; tout refus est dit au numéro (inconnu = silence). Tests dans `tests/test_historique_distant_lot683.py`.

- Lot 689 (31/12/2026) : historique de caisse PAR LIEN (`/historique/<jeton>`) : lien personnel signé (1 à 90 jours, retirable) envoyé à un numéro autorisé, code WhatsApp au numéro de la FICHE, session de 2 h, demande puis téléchargement ; mêmes cliniques et limites (lot 688) ; journal 90 jours (`histo_journal`). Corrige la rubrique des Paramètres qui plantait depuis le lot 687 (fonction `jour` absente). Tests dans `tests/test_historique_distant_lot683.py`.

- Lot 689.1 (31/12/2026) : la création du lien plantait (500) quand la fiche avait une date d’expiration (`hd.valide` attend une date). Test ajouté avec expiration et envoi.

- Lot 690 (31/12/2026) : une page ouverte par un lien (`frontend/src/lib/pagesDeLien.js`) est montée SEULE : ni session, ni connexion, ni redirection (une ancienne session expirée renvoyait à `/login`). Tout nouveau lien public s'ajoute à ce fichier et à `PagesDeLien` (App.js). Lien et code d'historique envoyés par modèle WhatsApp (Transmission universelle), pas en texte libre hors 24 h.

- Lot 691 (31/12/2026) : rubrique « Historique… à distance » : onglets Envois De Liens / Blocages / Journal Des Accès (modèle eKol), `backend/routes/historique_liens_suivi.py`. Un numéro bloqué n'est plus autorisé nulle part (lien, WhatsApp, Loois Mobile) ; IP bloquée = liens publics refusés. Collections `histo_messages`, `histo_blocages`.

- Lot 692 (31/12/2026) : le code d'activation ShuMaint part TOUJOURS par modèle WhatsApp (authentification, sinon Transmission universelle) ; texte libre seulement si la fenêtre de 24 h est ouverte. L'alerte « disque critique » (lot 590) reste en texte libre.

## Mettre l'utilisateur en confiance (règle du propriétaire, 31/12/2026, lot 693)
- Toute page ouverte par un lien porte le logo et l'identité de SAWALI (ou du site auquel elle est liée), l'adresse officielle et le rappel qu'aucun mot de passe ni code Mobile Money n'est demandé (`components/CadreLien.jsx`). Tout nouveau lien public la reprend.

- Lot 694 (31/12/2026) : contrôle à distance en onglets : les commandes de la prise en main sont posées dans la barre des onglets (`emplacement`, portail React) ; pas de seconde ligne d'en-tête au-dessus de l'écran distant.

- Lot 695 (31/12/2026) : contrôle à distance : « Forcer La Déconnexion » quand une session est déjà ouverte (`forcer` sur `POST /controle-distance/sessions` ; administrateur ou technicien de la session ; motif de fin journalisé).

- Lot 696 (31/12/2026) : relais des mises à jour de ShuMaint (`routes/shumaint_relais_maj.py`, `/api/shumaint-maj/…`) pour les postes qui ne joignent pas GitHub.
