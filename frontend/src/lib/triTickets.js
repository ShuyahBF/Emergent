// triTickets.js — ordre de la liste « Tickets d'intervention » (lot 669, propriétaire 29/12/2026 : « trier par date décroissante, je peine à me retrouver »).
// Fonctions PURES : la liste « Trier par » de la page choisit l'un de ces ordres ; à l'ouverture, les tickets les plus récents sont en haut.
import { trierLignes } from "./tri";

/** Ordre appliqué à l'ouverture de la page : date d'ouverture, la plus récente en haut. */
export const TRI_TICKETS_DEFAUT = "date_desc";

/** Choix de la liste « Trier par » (liste finie : liste déroulante). */
export const TRIS_TICKETS = [
  { v: "date_desc", label: "Date d'ouverture : la plus récente en haut", cle: "date", sens: "desc" },
  { v: "date_asc", label: "Date d'ouverture : la plus ancienne en haut", cle: "date", sens: "asc" },
  { v: "numero_asc", label: "N° de ticket (A → Z)", cle: "numero", sens: "asc" },
  { v: "client_asc", label: "Client (A → Z)", cle: "client", sens: "asc" },
  { v: "contact_asc", label: "Contact (A → Z)", cle: "contact", sens: "asc" },
  { v: "statut_asc", label: "Statut", cle: "statut", sens: "asc" },
];

const texte = (v) => (v === null || v === undefined || String(v).trim() === "" ? null : String(v).trim());

/** Valeur à comparer pour chaque ordre ; une valeur vide (null) reste toujours en dernier. */
export const ACCES_TICKETS = {
  // date ramenée à un nombre : comparaison chronologique, jamais comme du texte
  date: (t) => { const d = Date.parse(t?.opened_at || ""); return Number.isNaN(d) ? null : d; },
  numero: (t) => texte(t.number),
  client: (t) => texte(t.company_label || t.client_label),
  contact: (t) => texte(t.contact_name),
  statut: (t) => texte(t.status),
};

/** Tickets dans l'ordre choisi (`choix` = valeur d'une ligne de TRIS_TICKETS ; choix inconnu = ordre d'ouverture). */
export function trierTickets(tickets, choix) {
  const tri = TRIS_TICKETS.find((x) => x.v === choix) || TRIS_TICKETS[0];
  return trierLignes(tickets || [], { cle: tri.cle, sens: tri.sens }, ACCES_TICKETS);
}
