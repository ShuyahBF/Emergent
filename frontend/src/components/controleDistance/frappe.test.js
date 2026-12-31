// Lot 701 — frappe en direct : ajouts, effacements et remplacements par la correction automatique.
import { differenceDeFrappe } from "./frappe";

test("ajout d'un caractère", () => expect(differenceDeFrappe("bon", "bonj")).toEqual({ effacer: 0, ajouter: "j" }));
test("effacement", () => expect(differenceDeFrappe("bonj", "bon")).toEqual({ effacer: 1, ajouter: "" }));
test("mot corrigé par le téléphone", () => expect(differenceDeFrappe("bnjour", "bonjour")).toEqual({ effacer: 5, ajouter: "onjour" }));
test("accent composé", () => expect(differenceDeFrappe("e", "é")).toEqual({ effacer: 1, ajouter: "é" }));
