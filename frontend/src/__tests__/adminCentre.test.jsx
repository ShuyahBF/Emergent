// Garde-fou (lot 512.3) : l'administration du Centre doit s'afficher, ses onglets Salles et Tiroirs aussi (une icône non importée avait rendu la page blanche).
import React from "react";
import { createRoot } from "react-dom/client";
import { act } from "react-dom/test-utils";
jest.mock("../pages/centre/CentreCadre", () => ({ useCentre: () => ({ moi: { admin: true } }) }));
jest.mock("../pages/centre/Accueil", () => ({ BadgeSalle: () => null }));
jest.mock("../pages/centre/Lecteur", () => () => null);
jest.mock("../pages/centre/Annotations", () => ({ EditeurAnnotations: () => null }));
jest.mock("../pages/centre/centreApi", () => ({
  centreApi: { get: async () => ({ data: { salles: [{ id: "s1", nom: "Aizenta", type: "formation", ordre: 1, publie: true, payant: false }], tiroirs: [{ id: "t1", salle_id: "s1", nom: "Alpha", ordre: 1, publie: true, questions_publiees: 0, questions_brouillon: 0 }], contenus: [], types_salle: { formation: "Formations" }, types_contenu: {}, devise: "FCFA", voix: {} } }) },
  dateHeure: (x) => x, duree: (x) => x, exporterCsv: () => {}, messageErreur: (e) => String(e),
}));

jest.mock("@/lib/tri", () => jest.requireActual("../lib/tri"), { virtual: true });
jest.mock("@/lib/api", () => ({ API: "" }), { virtual: true });
jest.mock("react-router-dom", () => ({ Navigate: () => null }), { virtual: true });
jest.mock("sonner", () => ({ toast: Object.assign(() => {}, { error: () => {}, success: () => {} }) }));
import Admin from "../pages/centre/Admin";

test("rend", async () => {
  global.IS_REACT_ACT_ENVIRONMENT = true;
  const div = document.createElement("div"); document.body.appendChild(div);
  const erreurs = []; const old = console.error; console.error = (...a) => { erreurs.push(String(a[0]).slice(0, 300)); };
  const root = createRoot(div);
  await act(async () => { root.render(<Admin />); });
  await act(async () => { await new Promise((r) => setTimeout(r, 300)); });
  expect(div.textContent).toContain("Aizenta");
  const onglet = [...div.querySelectorAll('[role="tab"]')].find((b) => /Tiroirs/.test(b.textContent));
  await act(async () => { onglet.click(); });
  console.error = old;
  expect(erreurs.filter((e) => !/act.*deprecated/.test(e))).toEqual([]);   // aucune erreur React à l'affichage
  expect(div.textContent).toContain("Alpha");
});
