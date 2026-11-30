// Garde-fou (lot 512.3) : l'administration du Centre doit s'afficher, ses onglets Salles et Tiroirs aussi (une icône non importée avait rendu la page blanche).
import React from "react";
import { createRoot } from "react-dom/client";
import { act } from "react-dom/test-utils";
jest.mock("../pages/centre/CentreCadre", () => ({ useCentre: () => ({ moi: { admin: true } }) }));
jest.mock("../pages/centre/Accueil", () => ({ BadgeSalle: () => null }));
jest.mock("../pages/centre/Lecteur", () => () => null);
jest.mock("../pages/centre/Annotations", () => ({ EditeurAnnotations: () => null }));
jest.mock("../pages/centre/centreApi", () => ({
  centreApi: { get: async () => ({ data: { salles: [{ id: "s1", nom: "Aizenta", type: "formation", ordre: 1, publie: true, payant: false }, { id: "s2", nom: "Biolog", type: "formation", ordre: 2, publie: true, payant: false }], tiroirs: [{ id: "t1", salle_id: "s1", nom: "Alpha", ordre: 1, publie: true, questions_publiees: 0, questions_brouillon: 0 }, { id: "t2", salle_id: "s2", nom: "Beta", ordre: 1, publie: true, questions_publiees: 0, questions_brouillon: 0 }], contenus: [{ id: "c1", tiroir_id: "t1", titre: "Video un", type: "texte", ordre: 1, publie: true }, { id: "c2", tiroir_id: "t2", titre: "Video deux", type: "texte", ordre: 1, publie: true }], types_salle: { formation: "Formations" }, types_contenu: {}, devise: "FCFA", voix: {} } }) },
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
  expect(div.textContent).not.toContain("Beta");                       // seule la salle sélectionnée (Aizenta) montre ses tiroirs
  const aller = async (nom) => act(async () => { [...div.querySelectorAll('[role="tab"]')].find((b) => new RegExp(nom).test(b.textContent)).click(); });
  // sélection d'une autre salle : ses tiroirs et le titre suivent
  await aller("Salles");
  await act(async () => { [...div.querySelectorAll("tbody tr")].find((tr) => /Biolog/.test(tr.textContent)).click(); });
  await aller("Tiroirs");
  expect(div.textContent).toContain("Tiroirs De La Salle « Biolog »");
  expect(div.textContent).toContain("Beta");
  expect(div.textContent).not.toContain("Alpha");
  // sélection d'un tiroir : les contenus et le titre suivent
  await act(async () => { [...div.querySelectorAll("tbody tr")].find((tr) => /Beta/.test(tr.textContent)).click(); });
  await aller("Contenus");
  expect(div.textContent).toContain("Contenus Du Tiroir « Beta »");
  expect(div.textContent).toContain("Video deux");
  expect(div.textContent).not.toContain("Video un");
});
