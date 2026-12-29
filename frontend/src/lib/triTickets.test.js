// Tests de l'ordre de la liste des tickets d'intervention (lot 669).
import { TRIS_TICKETS, TRI_TICKETS_DEFAUT, trierTickets } from "./triTickets";

const tickets = [
  { number: "SAWALI-2026-0009", opened_at: "2026-11-28T10:46:00+00:00", company_label: "SAWALI SMART SYSTEMS", contact_name: "Soeur Caroline", status: "open" },
  { number: "CENTRE-2026-0001", opened_at: "2026-12-21T08:48:00Z", company_label: "CENTRE MEDICAL", contact_name: "SOEUR CAROLINE", status: "open" },
  { number: "SAWALI-2026-0012", opened_at: "2026-12-25T02:03:00+00:00", company_label: "SAWALI SMART SYSTEMS", contact_name: "SANNA Azize", status: "in_progress" },
  { number: "ECOLE-2026-0020", opened_at: "", company_label: "", client_label: "École des métiers", contact_name: "Diane", status: "open" },
];
const ordre = (choix) => trierTickets(tickets, choix).map((t) => t.number.split("-")[0] + t.number.slice(-2)).join(" ");

test("à l'ouverture : la date la plus récente en haut, un ticket sans date en dernier", () => {
  expect(TRI_TICKETS_DEFAUT).toBe("date_desc");
  expect(TRIS_TICKETS[0].v).toBe(TRI_TICKETS_DEFAUT);
  expect(ordre(TRI_TICKETS_DEFAUT)).toBe("SAWALI12 CENTRE01 SAWALI09 ECOLE20");
  expect(ordre("date_asc")).toBe("SAWALI09 CENTRE01 SAWALI12 ECOLE20");     // sans date : en dernier dans les deux sens
});

test("les autres ordres, et un choix inconnu revient à la date décroissante", () => {
  expect(ordre("numero_asc")).toBe("CENTRE01 ECOLE20 SAWALI09 SAWALI12");
  expect(ordre("client_asc")).toBe("CENTRE01 ECOLE20 SAWALI09 SAWALI12");   // le nom du client sert quand la société est vide
  expect(ordre("contact_asc").startsWith("ECOLE20 SAWALI12")).toBe(true);   // Diane, SANNA, puis les deux « Soeur Caroline » (sans casse)
  expect(ordre("inconnu")).toBe(ordre("date_desc"));
  expect(trierTickets(null, "date_desc")).toEqual([]);
});
