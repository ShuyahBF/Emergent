// Lot 702 — journal d'activité du contrôle à distance : mise en forme, totaux et export CSV.

/** 3 725 secondes → « 1 h 02 min » ; 90 → « 1 min 30 s ». */
export function dureeLisible(secondes) {
  const s = Math.max(0, Math.round(secondes || 0));
  if (s >= 3600) return `${Math.floor(s / 3600)} h ${String(Math.floor((s % 3600) / 60)).padStart(2, "0")} min`;
  if (s >= 60) return `${Math.floor(s / 60)} min ${String(s % 60).padStart(2, "0")} s`;
  return `${s} s`;
}

export const totaux = (lignes) => lignes.reduce((t, l) => ({
  duree: t.duree + (l.duree_s || 0), envoyes: t.envoyes + (l.fichiers_envoyes || 0), recus: t.recus + (l.fichiers_recus || 0),
}), { duree: 0, envoyes: 0, recus: 0 });

// Une cellule qui commence par = + - @ serait lue comme une formule par Excel : on la neutralise
const cellule = (v) => {
  let texte = String(v ?? "");
  if (/^[=+\-@\t\r]/.test(texte)) texte = `'${texte}`;
  return `"${texte.replace(/"/g, '""')}"`;
};

export function csvJournal(lignes) {
  const titres = ["N°", "Début (UTC)", "Fin (UTC)", "Compte", "Appareil", "Pris en main par", "Mode", "État", "Durée (s)", "Attente avant accord (s)", "Fichiers envoyés", "Fichiers récupérés", "Fin de séance"];
  const rangees = lignes.map((l) => [l.numero, l.le, l.fin_le, l.compte, l.appareil, l.par, l.mode, l.statut, l.duree_s, l.attente_s, l.fichiers_envoyes, l.fichiers_recus, l.motif_fin]);
  return [titres, ...rangees].map((r) => r.map(cellule).join(";")).join("\r\n");
}
