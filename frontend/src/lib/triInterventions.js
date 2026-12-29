// triInterventions.js — valeurs de tri des tableaux de la page « Historique de nos interventions » (règle 19 : toutes les colonnes triables).
// Fonctions PURES (aucun écran) : chaque fonction rend la valeur à comparer pour UNE colonne. Une valeur vide (null) reste toujours en dernier (lib/tri.js).
// Demande du propriétaire (29/12/2026) : la page s'ouvre triée par date/heure DÉCROISSANTE (la plus récente en haut).

/** Tri appliqué à l'ouverture de la page : date/heure, de la plus récente à la plus ancienne. */
export const TRI_INITIAL_INTERVENTIONS = { cle: "date", sens: "desc" };

/** Texte ISO → nombre de millisecondes (comparaison chronologique, jamais comme du texte) ; null si vide ou illisible. */
export function instant(iso) {
  if (!iso) return null;
  const t = Date.parse(iso);
  return Number.isNaN(t) ? null : t;
}

/**
 * Date/heure d'une intervention. La date affichée est `intervention_date` ; quand elle n'a PAS d'heure (« 2026-12-29 »),
 * l'heure de début (`date_heure_debut`) puis de création (`created_at`) départage deux interventions du même jour.
 */
export function dateHeureIntervention(i) {
  const jour = String(i?.intervention_date || "");
  if (!jour) return null;
  if (jour.length > 10) return instant(jour);                       // la date porte déjà son heure
  const base = instant(jour);
  if (base === null) return null;
  for (const autre of [i.date_heure_debut, i.created_at]) {         // heure prise ailleurs, seulement si c'est bien le même jour
    const t = instant(autre);
    if (t !== null && String(autre).slice(0, 10) === jour) return t;
  }
  return base;
}

/** Colonnes triables du tableau des interventions ; `libelleClient(id)` et `libelleStatut(code)` donnent le texte AFFICHÉ (on trie ce que l'on voit). */
export function accesInterventions(libelleClient, libelleStatut) {
  const texte = (v) => (v === null || v === undefined || String(v).trim() === "" ? null : String(v).trim());
  return {
    reference: (i) => texte(i.intervention_number),
    titre: (i) => texte(i.title),
    client: (i) => texte(libelleClient(i.client_id)),
    date: dateHeureIntervention,
    rapporteur: (i) => texte(i.reporter_name),
    technicien: (i) => texte(i.technician),
    duree: (i) => { const d = Number(i.duration_hours) || 0; return d > 0 ? d : null; },
    statut: (i) => texte(libelleStatut(i.status)),
    facture: (i) => (i.invoiced ? texte(i.invoice_number) : null),
    // « Note vocale » n'a pas de valeur comparable (un lecteur audio) : colonne non triable, comme « Actions ».
  };
}

/** Colonnes triables du tableau « Factures émises ». */
export const ACCES_FACTURES = {
  numero: (f) => (f.invoice_number ? String(f.invoice_number) : null),
  tenant: (f) => (f.tenant_name ? String(f.tenant_name) : null),
  total: (f) => Number(f.total_xof) || 0,
  depot: (f) => instant(f.deposited_at),
  echeance: (f) => Number(f.due_days ?? 30),
  paiement: (f) => (f.payment_status === "paid" ? instant(f.paid_at) : null),
  retard: (f) => (f.payment_status === "paid" || f.days_overdue === null || f.days_overdue === undefined ? null : Number(f.days_overdue)),
};
