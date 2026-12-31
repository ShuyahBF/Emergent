// Lot 690 — seules les pages ouvertes par un lien sont indépendantes ; les écrans du site ne le sont pas.
import { estPageDeLien } from "./pagesDeLien";

test("pages de lien reconnues", () => {
  ["/historique/abc.1.d", "/remise/x", "/ressaisie/x", "/pointage-recus/x", "/pointage/x"].forEach((c) => expect(estPageDeLien(c)).toBe(true));
  ["/", "/login", "/admin/historique-distant", "/admin/ressaisie-recus", "/pointage-espace", "/portal/historique/1"].forEach((c) => expect(estPageDeLien(c)).toBe(false));
});
