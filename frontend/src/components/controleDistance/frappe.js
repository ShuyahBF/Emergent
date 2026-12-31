// Lot 701 — Frappe en direct depuis le clavier d'un téléphone vers un PC : ce qui a changé dans la zone de saisie.
// Rend le nombre de caractères à effacer sur le poste, puis le texte à y ajouter (correction automatique comprise).
export function differenceDeFrappe(avant, apres) {
  const a = [...(avant || "")];
  const b = [...(apres || "")];
  let commun = 0;
  while (commun < a.length && commun < b.length && a[commun] === b[commun]) commun += 1;
  return { effacer: a.length - commun, ajouter: b.slice(commun).join("") };
}
