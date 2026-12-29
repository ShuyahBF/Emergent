// Tests des valeurs de tri de la page « Historique de nos interventions » (lot 668).
import { trierLignes } from "./tri";
import { ACCES_FACTURES, TRI_INITIAL_INTERVENTIONS, accesInterventions, dateHeureIntervention } from "./triInterventions";

const lignes = [
  { id: "a", intervention_number: "INT-2", title: "Zèbre", client_id: "c1", intervention_date: "2026-12-28", created_at: "2026-12-28T08:00:00Z", duration_hours: 2, status: "planned" },
  { id: "b", intervention_number: "INT-10", title: "abeille", client_id: "c2", intervention_date: "2026-12-29", created_at: "2026-12-29T09:00:00Z", duration_hours: 0, status: "completed", invoiced: true, invoice_number: "F-1" },
  { id: "c", intervention_number: "", title: "Étoile", client_id: "c1", intervention_date: "2026-12-29", created_at: "2026-12-29T15:30:00Z", duration_hours: 0.5, status: "in_progress" },
  { id: "d", title: "Sans date", client_id: "c2", intervention_date: "", status: "cancelled" },
];
const acces = accesInterventions((id) => ({ c1: "Clinique B", c2: "Atelier A" }[id]), (s) => ({ planned: "Planifiée", completed: "Terminée", in_progress: "En cours", cancelled: "Annulée" }[s]));
const ordre = (tri) => trierLignes(lignes, tri, acces).map((l) => l.id).join("");

test("à l'ouverture : date/heure décroissante, la plus récente en haut, sans date en dernier", () => {
  expect(TRI_INITIAL_INTERVENTIONS).toEqual({ cle: "date", sens: "desc" });
  expect(ordre(TRI_INITIAL_INTERVENTIONS)).toBe("cbad");            // c (15:30) avant b (09:00) le même jour
  expect(ordre({ cle: "date", sens: "asc" })).toBe("abcd");         // la ligne sans date reste en dernier dans les deux sens
});

test("une date qui porte son heure est prise telle quelle ; une heure d'un autre jour n'est pas utilisée", () => {
  expect(dateHeureIntervention({ intervention_date: "2026-12-29T10:00:00Z" })).toBe(Date.parse("2026-12-29T10:00:00Z"));
  expect(dateHeureIntervention({ intervention_date: "2026-12-29", created_at: "2026-12-30T07:00:00Z" })).toBe(Date.parse("2026-12-29"));
  expect(dateHeureIntervention({ intervention_date: "pas une date" })).toBeNull();
});

test("textes sans accents ni majuscules, nombres numériquement, vides en dernier", () => {
  expect(ordre({ cle: "titre", sens: "asc" })).toBe("bcda");        // abeille, Étoile, Sans date, Zèbre
  expect(ordre({ cle: "reference", sens: "asc" })).toBe("abcd");    // INT-2 avant INT-10 ; références vides en dernier
  expect(ordre({ cle: "duree", sens: "desc" })).toBe("acbd");       // 2 h, 0,5 h, puis les durées vides
  expect(ordre({ cle: "client", sens: "asc" })).toBe("bdac");       // Atelier A avant Clinique B (texte affiché)
  expect(ordre({ cle: "facture", sens: "asc" })[0]).toBe("b");      // seule pièce facturée
});

test("factures : montants, dates et retard", () => {
  const f = [
    { id: 1, invoice_number: "F-2", total_xof: 5000, deposited_at: "2026-12-01T10:00:00Z", payment_status: "unpaid", days_overdue: 3 },
    { id: 2, invoice_number: "F-1", total_xof: 20000, deposited_at: null, payment_status: "paid", paid_at: "2026-12-20T10:00:00Z", days_overdue: 9 },
  ];
  const o = (tri) => trierLignes(f, tri, ACCES_FACTURES).map((x) => x.id).join("");
  expect(o({ cle: "total", sens: "desc" })).toBe("21");
  expect(o({ cle: "depot", sens: "desc" })).toBe("12");             // dépôt non renseigné en dernier
  expect(o({ cle: "retard", sens: "desc" })).toBe("12");            // une facture payée n'a plus de retard
});
