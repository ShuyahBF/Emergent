// ressaisieRecus.js — Lot 580 : petits calculs PURS de la ressaisie des reçus et factures perdus (testés : ressaisieRecus.test.js).
// Le serveur refait TOUS les contrôles (backend/ressaisie_recus.py) ; ces fonctions ne servent qu'à guider la saisie et à exporter.

/** « 12 500 » ou « 12500,5 » → nombre ; vide ou illisible → null. */
export function nombre(v) {
  if (v === null || v === undefined || v === "") return null;
  const n = Number(String(v).replace(/[\s\u00a0\u202f]/g, "").replace(",", "."));
  return Number.isFinite(n) ? n : null;
}

/** Nombre affiché avec séparateur de milliers (« 22 000 »). */
export const fr = (n) => Number(n || 0).toLocaleString("fr-FR", { maximumFractionDigits: 2 });

/** Nature d'une référence : « recu » (R-…), « facture » d'hospitalisation (0426/2026) ou null. */
export function nature(reference) {
  const r = String(reference || "").trim().toUpperCase();
  if (/^R-\d{5,12}$/.test(r)) return "recu";
  if (/^\d{1,6}\/\d{4}$/.test(r)) return "facture";
  return null;
}

/**
 * Parts calculées pendant la saisie (même règle que le serveur) : Montant = Part Assuré + Part Assureur.
 * Rend { partAssure, partAssureur, ppc, ecart } ; `ecart` ≠ 0 quand les trois valeurs saisies ne tombent pas juste.
 */
export function parts({ montant, part_assure, part_assureur, ppc }) {
  const m = nombre(montant), a = nombre(part_assure), b = nombre(part_assureur), p = nombre(ppc);
  if (m === null) return { partAssure: null, partAssureur: null, ppc: p, ecart: 0 };
  let pa = a, pb = b;
  if (pa === null && pb === null) { pb = p ? Math.round((m * p) / 100) : 0; pa = m - pb; }
  else if (pa === null) pa = m - pb;
  else if (pb === null) pb = m - pa;
  return { partAssure: pa, partAssureur: pb, ppc: p === null ? (m ? Math.round((pb * 10000) / m) / 100 : 0) : p, ecart: m - (pa + pb) };
}

/** Colonnes de l'export, dans l'ordre du tableau de Loois (mêmes titres). */
export const COLONNES_EXPORT = [
  ["reference", "Référence"], ["patient", "Patient"], ["dossier", "N° Dossier"], ["date_heure", "Date/Heure"], ["regle", "Réglé"],
  ["montant", "Montant"], ["part_assure", "Part Assuré"], ["part_assureur", "Part Assureur"], ["ppc", "% PEC"],
  ["preneur", "Pour (client preneur en charge)"], ["caissier", "Caissier"], ["saisi_par", "Saisi par"], ["saisi_le", "Saisi le"],
];

/** « 2026-03-18T09:05 » → « 18/03/2026 09:05 ». */
export function dateHeure(iso) {
  const m = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}:\d{2})/.exec(String(iso || ""));
  return m ? `${m[3]}/${m[2]}/${m[1]} ${m[4]}` : String(iso || "");
}

/** Fichier CSV lisible par Excel (séparateur « ; », virgule décimale, BOM UTF-8) : toutes les colonnes, une ligne par pièce. */
export function csv(pieces) {
  const cellule = (v) => {
    let t = v === null || v === undefined ? "" : String(v);
    if (/^[=+\-@]/.test(t) && !/^-?\d/.test(t)) t = `'${t}`;        // jamais de formule injectée dans Excel
    return /[";\n]/.test(t) ? `"${t.replace(/"/g, '""')}"` : t;
  };
  const valeur = (p, cle) => {
    if (cle === "regle") return p.regle ? "Oui" : "Non";
    if (cle === "date_heure") return dateHeure(p.date_heure);
    if (cle === "saisi_le") return dateHeure(String(p.saisi_le || "").slice(0, 16));
    if (["montant", "part_assure", "part_assureur", "ppc"].includes(cle)) return String(p[cle] ?? 0).replace(".", ",");
    return p[cle];
  };
  const lignes = [COLONNES_EXPORT.map(([, titre]) => cellule(titre)).join(";")];
  for (const p of pieces || []) lignes.push(COLONNES_EXPORT.map(([cle]) => cellule(valeur(p, cle))).join(";"));
  return `\ufeff${lignes.join("\r\n")}\r\n`;
}
