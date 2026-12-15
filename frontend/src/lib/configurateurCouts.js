/*
  Lot 570 — Configurateur de coûts (porté d'ALBARKA) : calculs faits dans la page, pour voir le résultat AVANT d'enregistrer.
  Mêmes règles que le serveur (backend/routes/configurateur_couts.py) :
    Coût = Prix de revient × (1 + marge / 100), arrondi au franc ;  Total d'une ligne = quantité × coût.
  Une ligne est « unique » (investissement de départ) ou « mensuel » (récurrent chaque mois).
  la quantité d'une ligne est comptée telle quelle (« fixe »), PAR AGENT (« agent ») ou POUR 1 000 PIÈCES par
  mois (« pieces ») ; quantité retenue = quantité × 1, × agents, ou × pièces / 1 000.
*/
export const PERIODICITES = [
  { code: "unique", libelle: "Unique (investissement initial)", titre: "Investissement initial" },
  { code: "mensuel", libelle: "Mensuelle (coût récurrent)", titre: "Coûts récurrents, par mois" },
];

// façon de compter la quantité d'une ligne (liste déroulante de la fenêtre de saisie)
export const BASES = [
  { code: "fixe", libelle: "Fixe (quantité telle quelle)", court: "" },
  { code: "agent", libelle: "Par agent", court: "par agent" },
  { code: "client", libelle: "Par client", court: "par client" },
  { code: "pieces", libelle: "Pour 1 000 pièces par mois", court: "pour 1 000 pièces" },
];

/** Facteur d'une base : 1, nombre d'agents, nombre de clients, ou pièces par mois / 1 000 (base inconnue = fixe). */
export const facteur = (base, agents, pieces, clients) => (base === "agent" ? nombre(agents) : base === "client" ? nombre(clients) : base === "pieces" ? nombre(pieces) / 1000 : 1);

/** Nombre saisi (« 12 500 », « 12,5 ») → nombre ; vide ou illisible → 0. */
export const nombre = (v) => {
  const n = Number(String(v ?? "").replace(/\s/g, "").replace(",", "."));
  return Number.isFinite(n) ? n : 0;
};

/** Formule du propriétaire, arrondie au franc (les centièmes d'abord, pour éviter 16,499999 au lieu de 16,5). */
export const cout = (prixRevient, marge) => Math.round(Math.round(nombre(prixRevient) * (100 + nombre(marge))) / 100);

/** Montants du chiffrage : sections (unique, mensuel) triées par catégorie puis intitulé, totaux et coût global. */
export function calculer(config) {
  const marge = nombre(config?.marge);
  const mois = Math.max(1, Math.round(nombre(config?.mois) || 12));
  const agents = config?.agents ?? 1;
  const pieces = config?.pieces ?? 0;
  const clients = config?.clients ?? 0;
  const sections = PERIODICITES.map((p) => {
    const lignes = (config?.lignes || [])
      .filter((l) => (l.periodicite || "unique") === p.code)
      .map((l) => {
        const c = cout(l.prix_revient, marge);
        const q = nombre(l.quantite) * facteur(l.base, agents, pieces, clients);          // quantité RETENUE
        return { ...l, quantite_retenue: Math.round(q * 100) / 100, cout: c, total: Math.round(q * c), total_revient: Math.round(q * nombre(l.prix_revient)) };
      })
      .sort((a, b) => String(a.categorie || "").localeCompare(String(b.categorie || ""), "fr", { sensitivity: "base" })
        || String(a.intitule || "").localeCompare(String(b.intitule || ""), "fr", { sensitivity: "base" }));
    return { periodicite: p.code, titre: p.titre, lignes, total: lignes.reduce((s, l) => s + l.total, 0), total_revient: lignes.reduce((s, l) => s + l.total_revient, 0) };
  });
  const [initial, mensuel] = sections;
  return {
    marge, mois, sections,
    global: {
      initial: initial.total, mensuel: mensuel.total, recurrent: mensuel.total * mois, total: initial.total + mensuel.total * mois,
      total_revient: initial.total_revient + mensuel.total_revient * mois,
    },
  };
}

/** Catégories déjà saisies (sans doublon, triées) : suggestions du champ « Catégorie ». */
export const categories = (lignes) => [...new Set((lignes || []).map((l) => String(l.categorie || "").trim()).filter(Boolean))]
  .sort((a, b) => a.localeCompare(b, "fr", { sensitivity: "base" }));

/** 12345 → « 12 345 » (espace ordinaire, pour un affichage et des tests stables). */
export const fr = (n) => nombre(n).toLocaleString("fr-FR", { maximumFractionDigits: 2 }).replace(/[  ]/g, " ");

/** Lettre d'un scénario dans un ensemble : 1 → A, 2 → B, 3 → C. */
export const lettre = (numero) => "ABC"[numero - 1] || String(numero);
