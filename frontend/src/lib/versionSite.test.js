import { empreinteHtml, empreinteChargee, nouvelleVersionDisponible } from "./versionSite";

describe("versionSite", () => {
  test("empreinteHtml extrait et trie les fichiers principaux", () => {
    const html = '<script src="/static/js/main.abc123.js"></script><link href="/static/css/main.def456.css">';
    expect(empreinteHtml(html)).toBe("/static/css/main.def456.css|/static/js/main.abc123.js");
  });

  test("empreinteHtml vide sans fichier principal", () => {
    expect(empreinteHtml("<html></html>")).toBe("");
    expect(empreinteHtml(null)).toBe("");
  });

  test("empreinteChargee lit le document", () => {
    document.head.innerHTML = '<script src="/static/js/main.abc123.js"></script>';
    expect(empreinteChargee(document)).toBe("/static/js/main.abc123.js");
    document.head.innerHTML = "";
  });

  test("nouvelleVersionDisponible", () => {
    expect(nouvelleVersionDisponible("a", "b")).toBe(true);
    expect(nouvelleVersionDisponible("a", "a")).toBe(false);
    expect(nouvelleVersionDisponible("", "b")).toBe(false);
    expect(nouvelleVersionDisponible("a", "")).toBe(false);
  });
});

// Lot 524 — avis « serveur mis à jour » (superviseur / administrateur)
import { estResponsable, lotServeurNouveau, lireLotVu, ecrireLotVu, CLE_LOT_VU } from "./versionSite";

describe("versionSite — lots du serveur (lot 524)", () => {
  test("estResponsable : admin, superviseur, rôles suivis ; jamais un client ni un visiteur", () => {
    expect(estResponsable({ role: "admin" })).toBe(true);
    expect(estResponsable({ role: "superviseur" })).toBe(true);
    expect(estResponsable({ role: "client", tracked_role: "Administrateur" })).toBe(true);
    expect(estResponsable({ role: "client", tracked_role: "Superviseur" })).toBe(true);
    expect(estResponsable({ role: "client", tracked_role: "Moderation" })).toBe(false);
    expect(estResponsable({ role: "client" })).toBe(false);
    expect(estResponsable(null)).toBe(false);
  });
  test("lotServeurNouveau : seulement si les deux lots sont connus et différents", () => {
    expect(lotServeurNouveau("523", "524")).toBe(true);
    expect(lotServeurNouveau("524", "524")).toBe(false);
    expect(lotServeurNouveau("", "524")).toBe(false);
    expect(lotServeurNouveau("523", "")).toBe(false);
  });
  test("lot vu : lecture / écriture sûres, même sans stockage", () => {
    const memo = {};
    const stockage = { getItem: (k) => memo[k] ?? null, setItem: (k, v) => { memo[k] = v; } };
    expect(lireLotVu(stockage)).toBe("");
    ecrireLotVu("524", stockage);
    expect(memo[CLE_LOT_VU]).toBe("524");
    expect(lireLotVu(stockage)).toBe("524");
    const casse = { getItem: () => { throw new Error("bloqué"); }, setItem: () => { throw new Error("bloqué"); } };
    expect(lireLotVu(casse)).toBe("");
    expect(() => ecrireLotVu("1", casse)).not.toThrow();
  });
});
