// Lot 702 — durées, totaux et export du journal.
import { csvJournal, dureeLisible, totaux } from "./journal";

test("durées", () => {
  expect(dureeLisible(45)).toBe("45 s");
  expect(dureeLisible(90)).toBe("1 min 30 s");
  expect(dureeLisible(3725)).toBe("1 h 02 min");
});
test("totaux des lignes affichées", () => {
  expect(totaux([{ duree_s: 10, fichiers_envoyes: 1 }, { duree_s: 5, fichiers_recus: 2 }])).toEqual({ duree: 15, envoyes: 1, recus: 2 });
});
test("export sans formule", () => {
  expect(csvJournal([{ appareil: "=1+1" }])).toContain("\"'=1+1\"");
});
