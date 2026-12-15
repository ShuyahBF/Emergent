import { calculer, categories, cout, fr, nombre } from "./configurateurCouts";

test("formule : coût = prix de revient × (1 + marge / 100), arrondi au franc", () => {
  expect(cout(300000, 0)).toBe(300000);
  expect(cout(300000, 20)).toBe(360000);
  expect(cout(1000, 12.5)).toBe(1125);
  expect(cout(15, 10)).toBe(17);          // 16,5 → 17, comme le serveur
  expect(cout("12 500", "10")).toBe(13750);
  expect(cout("", null)).toBe(0);
});

test("calculer : sections, totaux par quantité et coût global", () => {
  const r = calculer({ marge: 25, mois: 6, lignes: [
    { categorie: "B", intitule: "Scanner", quantite: 3, prix_revient: 300000, periodicite: "unique" },
    { categorie: "A", intitule: "Forfait", quantite: 2, prix_revient: 10000, periodicite: "mensuel" },
    { categorie: "A", intitule: "Atlas", quantite: 1, prix_revient: 35000, periodicite: "mensuel" },
  ] });
  expect(r.sections.map((s) => s.periodicite)).toEqual(["unique", "mensuel"]);
  expect(r.sections[0].lignes[0]).toMatchObject({ cout: 375000, total: 1125000, total_revient: 900000 });
  expect(r.sections[1].lignes.map((l) => l.intitule)).toEqual(["Atlas", "Forfait"]);
  expect(r.global).toEqual({ initial: 1125000, mensuel: 68750, recurrent: 412500, total: 1537500, total_revient: 1230000 });
  expect(calculer(null).global.total).toBe(0);
});

test("saisie et affichage des nombres", () => {
  expect(nombre("1 250,5")).toBe(1250.5);
  expect(nombre("abc")).toBe(0);
  expect(fr(2900000)).toBe("2 900 000");
  expect(categories([{ categorie: " Hébergement " }, { categorie: "hébergement" }, { categorie: "Connexion" }, { categorie: "" }]))
    .toEqual(["Connexion", "Hébergement", "hébergement"]);
});

test("lot 128 — quantités par agent et pour 1 000 pièces", () => {
  const { calculer: calc, facteur: f } = require("./configurateurCouts");
  const r = calc({ marge: 0, mois: 12, agents: 5, pieces: 6000, lignes: [
    { id: "a", categorie: "M", intitule: "Scanner", quantite: 1, prix_revient: 300000, periodicite: "unique", base: "agent" },
    { id: "b", categorie: "IA", intitule: "Lecture", quantite: 1, prix_revient: 13500, periodicite: "mensuel", base: "pieces" },
    { id: "c", categorie: "H", intitule: "Render", quantite: 1, prix_revient: 18000, periodicite: "mensuel" },
  ] });
  expect(r.sections[0].lignes[0].quantite_retenue).toBe(5);
  expect(r.global.initial).toBe(1500000);
  expect(r.global.mensuel).toBe(81000 + 18000);
  expect(f("autre", 5, 6000)).toBe(1);
});
