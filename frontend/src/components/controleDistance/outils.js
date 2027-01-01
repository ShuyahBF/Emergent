// =====================================================================
// Lot 135 — Contrôle à distance : outils de la visionneuse (sans affichage).
// Pour un développeur WinDev : ce sont les « procédures globales » partagées par la visionneuse, le volet du poste
// et le clavier virtuel (format des trames, découpage des fichiers, mise en forme des valeurs).
// =====================================================================

// Types des trames binaires (octet 0) — mêmes valeurs que Loois (ControleDistanceLogique.cs) et le serveur
export const TRAME_TUILE = 1;
export const TRAME_FICHIER_VERS_POSTE = 2;
export const TRAME_FICHIER_VERS_TECHNICIEN = 3;

// Morceau de fichier envoyé (256 Ko) et taille maximale (2 Go), comme sur le poste
export const TAILLE_MORCEAU = 256 * 1024;
export const TAILLE_MAX_FICHIER = 2 * 1024 * 1024 * 1024;

// File d'envoi du WebSocket au-delà de laquelle on attend (ne pas saturer une liaison lente).
// Lot 331 : 1 Mo au lieu de 4 Mo — la jauge d'un envoi ne devance plus que d'1 Mo ce qui est réellement parti du navigateur.
const TAMPON_MAX = 1024 * 1024;

/** Trame d'un morceau de fichier : octet 0 = type, octets 1-4 = identifiant (u32 petit-boutiste), puis les données. */
export function trameFichier(type, id, donnees) {
  const octets = new Uint8Array(donnees);
  const trame = new Uint8Array(5 + octets.length);
  trame[0] = type;
  new DataView(trame.buffer).setUint32(1, id >>> 0, true);
  trame.set(octets, 5);
  return trame.buffer;
}

/** Lit l'en-tête d'une trame de fichier reçue (type 3) : { id, donnees } ou null. */
export function lireTrameFichier(tampon) {
  if (!tampon || tampon.byteLength < 5) return null;
  const vue = new DataView(tampon);
  return { type: vue.getUint8(0), id: vue.getUint32(1, true), donnees: tampon.slice(5) };
}

/** Attend que la file d'envoi du WebSocket se vide un peu (liaison lente). */
export async function attendreTampon(ws, limite = TAMPON_MAX) {
  while (ws && ws.readyState === WebSocket.OPEN && ws.bufferedAmount > limite) {
    await new Promise((ok) => setTimeout(ok, 50));
  }
}

// Lot 714 — envoi au rythme de l'appareil : environ 512 Ko « en route » au plus (2 morceaux)
export const FENETRE_ENVOI = 256 * 1024;

/** Le serveur annonce les octets arrivés sur l'appareil (« fichier_avance »). */
export function noterAvance(ws, total) {
  if (ws) ws.arrive = Math.max(ws.arrive || 0, Number(total) || 0);
}

/** Attend que l'appareil ait presque tout reçu. Faux si plus rien n'arrive. Sans aucune annonce au bout de `essai` : on n'attend plus. */
export async function attendreAppareil(ws, { essai = 20000, silence = 90000, pas = 50 } = {}) {
  let vu = ws.arrive || 0, depuis = Date.now();
  while (ws.readyState === WebSocket.OPEN && !ws.sansAvance && (ws.parti || 0) - (ws.arrive || 0) > FENETRE_ENVOI) {
    await new Promise((ok) => setTimeout(ok, pas));
    if ((ws.arrive || 0) !== vu) { vu = ws.arrive; depuis = Date.now(); }
    else if (!vu && Date.now() - depuis > essai) ws.sansAvance = true;   // appareil ou serveur sans annonces
    else if (Date.now() - depuis > silence) return false;
  }
  return true;
}

/**
 * Envoie un fichier au poste par morceaux : « fichier_debut », trames binaires de type 2, « fichier_fin ».
 * `progression(octets)` est appelée après chaque morceau.
 * Lot 281 — REPRISE : avec `options.reprise`, le poste est interrogé (« fichier_debut » avec reprise → « fichier_pret » {octets}) et l'envoi
 * repart à la position où le poste s'était arrêté ; `options.attendrePret(id, delaiMs)` renvoie ces octets (ou null sans réponse).
 * Renvoie vrai (envoyé), faux (connexion fermée en route) ou « repli » (poste sans reprise : l'appelant renvoie depuis le début).
 */
export async function envoyerFichier(ws, id, fichier, progression, dossier = "", options = {}) {
  // `dossier` : dossier de base mémorisé pour ce poste (vide = « Reçu du support SAWALI » sur son Bureau)
  // lot 284 : annule() = true → l'envoi s'arrête ; lot 714 : `rythme` = envoi par SAWALI, au rythme de l'appareil
  const { reprise = false, attendrePret = null, annule = null, rythme = false } = options;
  ws.send(JSON.stringify({ type: "fichier_debut", id, nom: fichier.name, taille: fichier.size, chemin: dossier || "",
                           reprise, modifie: fichier.lastModified || 0 }));
  let depart = 0;
  if (reprise) {
    const octets = attendrePret ? await attendrePret(id, 5000) : null;
    if (octets === null) {
      // Poste sans reprise (ancien Loois) : on annule cette tentative, l'appelant recommence depuis le début
      if (ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify({ type: "fichier_annuler", id }));
      return "repli";
    }
    depart = Math.max(0, Math.min(fichier.size, octets));
    progression?.(depart);
  }
  for (let debut = depart; debut < fichier.size; debut += TAILLE_MORCEAU) {
    if (ws.readyState !== WebSocket.OPEN) return false;
    if (annule?.()) {
      // Lot 284 : annulé par le technicien — le poste jette le fichier partiel
      ws.send(JSON.stringify({ type: "fichier_annuler", id }));
      return "annule";
    }
    const morceau = await fichier.slice(debut, Math.min(fichier.size, debut + TAILLE_MORCEAU)).arrayBuffer();
    await attendreTampon(ws);
    if (rythme && !(await attendreAppareil(ws))) return false;
    const trame = trameFichier(TRAME_FICHIER_VERS_POSTE, id, morceau);
    ws.send(trame);
    if (rythme) ws.parti = (ws.parti || 0) + trame.byteLength;
    // Lot 331 : la jauge compte les octets PARTIS du navigateur ; lot 714 : ceux arrivés sur l'appareil quand on les connaît
    const enRoute = rythme && ws.arrive ? ws.parti - ws.arrive : ws.bufferedAmount;
    progression?.(Math.max(0, Math.min(fichier.size, debut + TAILLE_MORCEAU - enRoute)));
  }
  // Lot 331 : on attend que la file soit vide avant d'annoncer la fin : « 100 % » veut dire « tout est parti », pas « tout est en file »
  await attendreTampon(ws, 0);
  if (ws.readyState !== WebSocket.OPEN) return false;
  progression?.(fichier.size);
  ws.send(JSON.stringify({ type: "fichier_fin", id }));
  return true;
}

/** Fait télécharger un Blob par le navigateur sous le nom donné. */
export function telecharger(blob, nom) {
  // Lot 700 : dans l'application Android, le navigateur intégré ne sait pas enregistrer un fichier : l'application le fait
  if (typeof window !== "undefined" && window.SawaliAndroid) { enregistrerParApplication(window.SawaliAndroid, blob, nom); return; }
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = nom || "fichier";
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 30000);
}

/** Taille lisible : « 850 Ko », « 3,2 Mo », « 1,4 Go ». */
export function tailleLisible(octets) {
  const o = Number(octets) || 0;
  if (o < 1024) return `${o} o`;
  if (o < 1024 * 1024) return `${Math.max(1, Math.round(o / 1024))} Ko`;
  if (o < 1024 * 1024 * 1024) return `${(o / 1024 / 1024).toFixed(1).replace(".", ",")} Mo`;
  return `${(o / 1024 / 1024 / 1024).toFixed(1).replace(".", ",")} Go`;
}

/** Durée lisible : « 45 s », « 12 min », « 1 h 05 ». */
export function dureeLisible(s) {
  if (s === null || s === undefined) return "—";
  if (s < 60) return `${Math.round(s)} s`;
  const m = Math.round(s / 60);
  return m < 60 ? `${m} min` : `${Math.floor(m / 60)} h ${String(m % 60).padStart(2, "0")}`;
}

/** Date lisible « 12/10/2026 14:05 ». */
export const dateLisible = (iso) => (iso ? new Date(iso).toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" }) : "—");

/** Moyenne d'une liste de nombres (null si vide). */
export function moyenne(valeurs) {
  const v = (valeurs || []).filter((x) => typeof x === "number" && Number.isFinite(x));
  return v.length ? v.reduce((a, b) => a + b, 0) / v.length : null;
}

/**
 * Mesures de fin de session envoyées au serveur (item 8). `c` : compteurs de la visionneuse.
 * Les valeurs sont arrondies ; le serveur ignore ce qui est hors bornes.
 */
export function mesuresFinales(c, moteur, echelle) {
  const latences = c.latences || [];
  const m = {
    octets_recus: Math.round(c.octetsTotal || 0),
    duree_affichee_s: c.debutAffichage ? Math.round((Date.now() - c.debutAffichage) / 1000) : 0,
  };
  if (c.premiereImageMs !== null && c.premiereImageMs !== undefined) m.premiere_image_ms = Math.round(c.premiereImageMs);
  const lat = moyenne(latences);
  if (lat !== null) {
    m.latence_moy_ms = Math.round(lat);
    m.latence_max_ms = Math.round(Math.max(...latences));
  }
  const ips = moyenne(c.ips);
  if (ips !== null) m.ips_moyen = Math.round(ips * 10) / 10;
  if (m.duree_affichee_s > 0) m.debit_moy_ko = Math.round(m.octets_recus / 1024 / m.duree_affichee_s);
  if (moteur) m.capture = moteur;
  if (echelle) m.echelle = echelle;
  return m;
}

/** Libellés des actions système (confirmation demandée avant l'envoi). */
export const ACTIONS_SYSTEME = {
  ctrl_alt_suppr: { titre: "Ctrl+Alt+Suppr", texte: "Envoyer Ctrl+Alt+Suppr au poste (écran de sécurité de Windows) ?", danger: false },
  // Lot 135.2 : bureaux virtuels de Windows (Win+Tab). L'écran de l'utilisateur change sous ses yeux ; il revient en arrière avec Win+Ctrl+← / →.
  bureau_suivant: { titre: "Bureau virtuel suivant", texte: "Afficher le bureau virtuel suivant (Win+Ctrl+→) ? L'écran de l'utilisateur change sous ses yeux ; il peut revenir avec Win+Ctrl+←.", danger: false },
  bureau_precedent: { titre: "Bureau virtuel précédent", texte: "Afficher le bureau virtuel précédent (Win+Ctrl+←) ? L'écran de l'utilisateur change sous ses yeux.", danger: false },
  bureau_nouveau: { titre: "Nouveau bureau virtuel", texte: "Créer un nouveau bureau virtuel et l'afficher (Win+Ctrl+D) ? L'utilisateur voit le changement et peut revenir à son bureau avec Win+Ctrl+←.", danger: false },
  verrouiller: { titre: "Verrouiller", texte: "Verrouiller le poste ? L'utilisateur devra saisir son mot de passe.", danger: false },
  deconnecter: { titre: "Déconnecter l'utilisateur", texte: "Fermer la session Windows de l'utilisateur ? Les documents non enregistrés seront perdus.", danger: true },
  redemarrer: { titre: "Redémarrer", texte: "Redémarrer le poste dans 5 secondes ? Les applications seront fermées de force. Le service Windows Loois permet de reprendre la main après le redémarrage.", danger: true },
  eteindre: { titre: "Éteindre", texte: "Éteindre le poste dans 5 secondes ? Il faudra le rallumer sur place.", danger: true },
};

/** Lot 140 — Maintenance du disque (outils Windows seulement) : confirmation demandée avant l'envoi ; « disque » = choix du lecteur. */
export const ACTIONS_MAINTENANCE = {
  chkdsk_scan: { titre: "Analyser le disque (chkdsk /scan)", disque: true,
    texte: "Analyse en ligne du disque avec l'outil Windows chkdsk (lecture seule, aucune réparation). Le poste reste utilisable ; la durée dépend de la taille du disque (de quelques minutes à plus d'une heure)." },
  defrag_analyser: { titre: "Analyser la fragmentation (defrag /A)", disque: true,
    texte: "Mesure la fragmentation du disque avec l'outil Windows defrag, sans rien modifier. Rapide (quelques minutes)." },
  defrag_optimiser: { titre: "Défragmenter / optimiser (defrag /O)", disque: true,
    texte: "Optimise le disque avec l'outil Windows defrag : défragmentation d'un disque dur, TRIM d'un SSD (jamais de défragmentation d'un SSD). Le poste ralentit pendant l'opération, qui peut durer longtemps." },
  sfc_scan: { titre: "Vérifier les fichiers système (sfc /scannow)", disque: false,
    texte: "Vérifie et répare les fichiers système protégés de Windows (outil sfc). Dure souvent 10 à 30 minutes ; le poste reste utilisable." },
};

// ---------------------------------------------------------------------
// Lot 135 — TRANSFERT DE POSTE À POSTE : chaque visionneuse en mode « Contrôler » s'inscrit ici avec la fonction qui
// dépose un fichier sur SON poste. Le volet « Fichiers » d'un autre onglet peut ainsi copier un fichier d'un poste
// contrôlé vers un autre (le fichier passe par le navigateur du technicien, à travers SAWALI).
// ---------------------------------------------------------------------
export const registrePostes = new Map();   // posteId → { nom, recevoir(blob, nom) }

/** Postes contrôlés ouverts dans les autres onglets (destinations possibles d'une copie). */
export function autresPostes(posteId) {
  return [...registrePostes.entries()].filter(([id]) => id !== posteId).map(([id, p]) => ({ id, nom: p.nom, recevoir: p.recevoir }));
}


// =====================================================================
// Lot 331 — CLAVIER : c'est la disposition du TECHNICIEN (AZERTY…) qui compte, pas celle du poste contrôlé.
// Avant : seul le « code physique » de la touche partait (la touche à la place du Q d'un clavier US) et le poste l'interprétait avec SA
// disposition : un « a » tapé en AZERTY pouvait arriver « q ». Maintenant :
//   - touche qui produit un caractère (lettre, chiffre, ponctuation, accent, @, €…) → le CARACTÈRE tapé part tel quel et est saisi sur le
//     poste en « Unicode » (code vide, `touche` = le caractère) : identique quelle que soit la disposition du poste ;
//   - raccourci (Ctrl / Alt / Windows + une lettre ou un chiffre) → la touche est désignée par sa LETTRE (Ctrl+A = la touche « A » de
//     votre clavier) : « KeyA », « Digit1 »… ;
//   - touches sans caractère (Entrée, flèches, F1…, Maj, Ctrl, Alt…) et Espace → code physique, comme avant ;
//   - touche morte (accent circonflexe…) : ignorée, le caractère composé arrive à la frappe suivante.
// =====================================================================

/** Message « clavier » à envoyer au poste pour un évènement `ev` du navigateur ; null si rien à envoyer. `action` : "bas" ou "haut". */
export function messageClavier(action, ev) {
  const touche = ev.key || "";
  const code = ev.code || "";
  if (touche === "Dead" || touche === "Process" || touche === "Unidentified" || touche === "Compose") return null;   // touche morte, saisie assistée
  const altGr = Boolean(ev.altGraph) || touche === "AltGraph";
  const raccourci = !altGr && Boolean(ev.ctrlKey || ev.metaKey || ev.altKey);   // AltGr = Ctrl+Alt pour le navigateur : ce n'est PAS un raccourci
  const imprimable = [...touche].length === 1 && touche !== " ";
  if (imprimable && !raccourci) return { type: "clavier", action, code: "", touche };               // caractère tapé (Unicode)
  if (imprimable && raccourci) {
    if (/^[a-z]$/i.test(touche)) return { type: "clavier", action, code: `Key${touche.toUpperCase()}`, touche };
    if (/^[0-9]$/.test(touche)) return { type: "clavier", action, code: `Digit${touche}`, touche };
  }
  return { type: "clavier", action, code, touche };                                                   // touche de commande : code physique
}

/** Lot 700 — remet un fichier à l'application Android par tranches de 512 Ko (texte base 64). */
export async function enregistrerParApplication(pont, blob, nom) {
  const id = pont.debut(nom || "fichier");
  if (!id) return;
  const TRANCHE = 512 * 1024;
  for (let i = 0; i < blob.size; i += TRANCHE) {
    const octets = new Uint8Array(await blob.slice(i, i + TRANCHE).arrayBuffer());
    let texte = "";
    for (let j = 0; j < octets.length; j += 0x8000) texte += String.fromCharCode.apply(null, octets.subarray(j, j + 0x8000));
    pont.morceau(id, btoa(texte));
  }
  pont.fin(id);
}
