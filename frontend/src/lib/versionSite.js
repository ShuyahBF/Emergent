/*
  versionSite.js — détection d'une nouvelle version du site (lot 264).

  Principe : à chaque déploiement, le build du site produit des fichiers dont le nom change
  (ex. /static/js/main.1a2b3c4d.js). La page ouverte dans le navigateur garde les anciens noms.
  Si la page d'accueil fraîchement téléchargée cite d'autres noms, une nouvelle version est en ligne.
*/

// Extrait l'empreinte (noms des fichiers main.*.js / main.*.css) d'un texte HTML.
// Retourne une chaîne triée et jointe, ou "" si aucun fichier principal n'est trouvé.
export function empreinteHtml(html) {
  const trouves = String(html || "").match(/\/static\/(?:js|css)\/main\.[0-9a-f]+\.(?:js|css)/g) || [];
  return [...new Set(trouves)].sort().join("|");
}

// Empreinte de la page actuellement chargée : lit les balises <script> et <link> du document.
export function empreinteChargee(doc) {
  const morceaux = [];
  doc.querySelectorAll("script[src], link[rel='stylesheet'][href]").forEach((el) => {
    morceaux.push(el.getAttribute("src") || el.getAttribute("href") || "");
  });
  return empreinteHtml(morceaux.join("\n"));
}

// Vrai si une nouvelle version est en ligne : les deux empreintes existent et diffèrent.
// En développement (aucun fichier « main.<hash> »), l'empreinte est vide : jamais d'avertissement.
export function nouvelleVersionDisponible(chargee, enLigne) {
  return !!chargee && !!enLigne && chargee !== enLigne;
}

// ---------------------------------------------------------------------------------------------------------------------------
// Lot 524 — mises à jour du SERVEUR seul (demande du propriétaire, 11/12/2026 : « oui au superviseur ou à l'administrateur une fois
// connectés »). Un lot qui ne touche que le serveur ne change pas les fichiers main.*.js/css : le bandeau ci-dessus ne le voyait pas.
// On compare donc aussi le numéro de lot de /api/version au dernier lot « vu » dans ce navigateur (mémorisé localement).
// ---------------------------------------------------------------------------------------------------------------------------
export const CLE_LOT_VU = "sawali_lot_serveur_vu";

// Vrai pour un superviseur ou un administrateur (rôle du compte, ou rôle suivi « Administrateur » / « Superviseur »).
export function estResponsable(user) {
  if (!user) return false;
  if (user.role === "admin" || user.role === "superviseur") return true;
  return user.tracked_role === "Administrateur" || user.tracked_role === "Superviseur";
}

// Vrai si le serveur annonce un lot différent du dernier lot vu (les deux doivent être connus : jamais d'avis au premier passage).
export function lotServeurNouveau(lotVu, lotEnLigne) {
  return !!lotVu && !!lotEnLigne && String(lotVu) !== String(lotEnLigne);
}

// Lecture / écriture du dernier lot vu, sans jamais lever d'erreur (navigation privée, stockage bloqué…).
export function lireLotVu(stockage = typeof window !== "undefined" ? window.localStorage : null) {
  try { return stockage?.getItem(CLE_LOT_VU) || ""; } catch (e) { return ""; }
}
export function ecrireLotVu(lot, stockage = typeof window !== "undefined" ? window.localStorage : null) {
  try { if (lot) stockage?.setItem(CLE_LOT_VU, String(lot)); } catch (e) { /* stockage indisponible : sans importance */ }
}
