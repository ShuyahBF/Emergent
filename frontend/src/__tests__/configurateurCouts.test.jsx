/** @jest-environment jsdom */
// Lot 570 — configurateur de coûts de SAWALI : la page lit les clients et les ensembles, affiche le scénario ouvert,
// « Nouvel Ensemble » et « Valider Scénarios » appellent le serveur, et un ensemble validé passe en lecture seule.
import React from "react";
import { createRoot } from "react-dom/client";
import { act } from "react-dom/test-utils";

// Serveur, toasts et composants d'interface remplacés par des doublures simples
const mockGet = jest.fn();
const mockPost = jest.fn();
jest.mock("@/lib/api", () => ({ apiClient: { get: (...a) => mockGet(...a), post: (...a) => mockPost(...a), put: jest.fn(), delete: jest.fn() } }), { virtual: true });
jest.mock("sonner", () => ({ toast: { success: jest.fn(), error: jest.fn(), loading: jest.fn(() => "t") } }));
jest.mock("@/components/ui/button", () => ({ Button: ({ children, size, variant, ...p }) => <button {...p}>{children}</button> }), { virtual: true });
jest.mock("@/components/ui/dialog", () => {
  const Boite = ({ children }) => <div>{children}</div>;
  return { Dialog: ({ open, children }) => (open ? <div>{children}</div> : null), DialogContent: Boite, DialogHeader: Boite, DialogTitle: Boite };
}, { virtual: true });
// Le calcul n'est PAS doublé : la page utilise la vraie bibliothèque (jest ne connaît pas l'alias « @ »)
jest.mock("@/lib/configurateurCouts", () => jest.requireActual("../lib/configurateurCouts"), { virtual: true });
jest.mock("../pages/admin/ConfigurateurGraphiques", () => ({ ensemble }) => <div data-testid="graphiques">graphiques de {ensemble}</div>);

import ConfigurateurCouts from "../pages/admin/ConfigurateurCouts";

// Données d'essai : un brouillon avec une ligne d'investissement et une ligne mensuelle
const CONFIG = { titre: "Devis — SAWALI (interne)", nom: "Essentiel", agents: 1, clients: 0, pieces: 0, marge: 20, mois: 12, lignes: [
  { id: "a", categorie: "Matériel", intitule: "Scanner", quantite: 3, prix_revient: 300000, periodicite: "unique", base: "fixe" },
  { id: "b", categorie: "Hébergement", intitule: "Serveur", quantite: 1, prix_revient: 10000, periodicite: "mensuel", base: "fixe" },
] };
const BROUILLON = { id: "e1", client_id: "interne", client_nom: "SAWALI (interne)", statut: "brouillon", numero: "", cree_le: "2026-12-15T10:00:00+00:00" };
const VALIDE = { ...BROUILLON, statut: "valide", numero: "2026SCNR-SAWALI2S-001" };
const onglets = (ens) => [1, 2, 3].map((n) => ({ numero: n, nom: n === 1 ? "Essentiel" : `Scénario ${"ABC"[n - 1]}`, numero_devis: ens.numero ? `${ens.numero}${"ABC"[n - 1]}` : "" }));

// Réponses du serveur selon l'adresse appelée ; `etat.ensemble` change quand l'ensemble est validé
const etat = { ensemble: BROUILLON };
beforeEach(() => {
  etat.ensemble = BROUILLON;
  mockGet.mockReset(); mockPost.mockReset();
  mockGet.mockImplementation((url) => {
    if (url.endsWith("/clients")) return Promise.resolve({ data: { clients: [{ id: "interne", nom: "SAWALI (interne)", code: "SAWALI2S" }, { id: "c1", nom: "Clinique Yennenga", code: "YENNENGA" }] } });
    if (url.endsWith("/ensembles")) return Promise.resolve({ data: { ensembles: [etat.ensemble] } });
    return Promise.resolve({ data: { acces: "complet", configuration: CONFIG, scenario: 1, scenarios: onglets(etat.ensemble), ensemble: etat.ensemble, categories: [{ nom: "Hébergement", lignes: 1 }, { nom: "Matériel", lignes: 1 }] } });
  });
});

const monter = async () => {
  global.IS_REACT_ACT_ENVIRONMENT = true;
  const conteneur = document.createElement("div"); document.body.appendChild(conteneur);
  await act(async () => { createRoot(conteneur).render(<ConfigurateurCouts parametrage />); });
  await act(() => new Promise((r) => setTimeout(r, 30)));
  return conteneur;
};
const par = (c, id) => c.querySelector(`[data-testid="${id}"]`);

test("brouillon : clients, ensemble, scénario ouvert, puis « Valider Scénarios » numérote et verrouille", async () => {
  const c = await monter();
  const texte = () => c.textContent.replace(/[  ]/g, " ");
  // Listes déroulantes du client et de l'ensemble ; appels portés par l'identifiant de l'ensemble
  expect([...par(c, "configurateur-client").options].map((o) => o.value)).toEqual(["interne", "c1"]);
  expect(par(c, "configurateur-ensemble").value).toBe("e1");
  expect(mockGet).toHaveBeenCalledWith("/admin/configurateur-couts", { params: { ensemble: "e1", scenario: 1 } });
  // Marge de 20 % : scanner 360 000 × 3 = 1 080 000 ; global 1 080 000 + 12 × 12 000 = 1 224 000
  expect(texte()).toContain("1 080 000");
  expect(par(c, "configurateur-total-global").textContent.replace(/[  ]/g, " ")).toBe("1 224 000");
  expect(par(c, "configurateur-statut").textContent).toContain("Brouillon");
  expect(par(c, "configurateur-enregistrer")).not.toBeNull();
  expect([...par(c, "configurateur-copier").options].map((o) => o.textContent)).toEqual(["Copier vers…", "Scénario B", "Scénario C"]);
  // Les 3 onglets des scénarios + « Graphiques » ; un seul onglet actif
  expect(c.querySelectorAll('[role="tab"]').length).toBe(4);
  expect(c.querySelectorAll('[role="tab"][aria-selected="true"]').length).toBe(1);

  // « Valider Scénarios » : confirmation, appel au serveur, puis lecture seule avec les numéros A, B, C
  window.confirm = jest.fn(() => true);
  etat.ensemble = VALIDE;
  mockPost.mockResolvedValue({ data: { ensemble: VALIDE, scenarios: onglets(VALIDE) } });
  await act(async () => { par(c, "configurateur-valider").click(); });
  expect(mockPost).toHaveBeenCalledWith("/admin/configurateur-couts/ensembles/e1/valider");
  expect(par(c, "configurateur-statut").textContent).toContain("2026SCNR-SAWALI2S-001A");
  expect(par(c, "scenario-2").textContent).toContain("2026SCNR-SAWALI2S-001B");
  expect(par(c, "configurateur-valider")).toBeNull();
  expect(par(c, "configurateur-enregistrer")).toBeNull();
  expect(par(c, "configurateur-copier")).toBeNull();
  expect(par(c, "configurateur-marge").disabled).toBe(true);
  expect(c.querySelector('[aria-label="Modifier Scanner"]')).toBeNull();
});

test("« Nouvel Ensemble » crée l'ensemble du client choisi et l'ouvre ; l'onglet Graphiques reçoit l'ensemble", async () => {
  const c = await monter();
  const NOUVEAU = { ...BROUILLON, id: "e2" };
  mockPost.mockResolvedValue({ data: { ensemble: NOUVEAU, scenarios: onglets(NOUVEAU) } });
  mockGet.mockImplementation((url) => {
    if (url.endsWith("/ensembles")) return Promise.resolve({ data: { ensembles: [NOUVEAU, BROUILLON] } });
    return Promise.resolve({ data: { acces: "complet", configuration: { ...CONFIG, nom: "Scénario A", lignes: [] }, scenario: 1, scenarios: onglets(NOUVEAU), ensemble: NOUVEAU, categories: [] } });
  });
  await act(async () => { par(c, "configurateur-nouvel-ensemble").click(); });
  await act(() => new Promise((r) => setTimeout(r, 30)));
  expect(mockPost).toHaveBeenCalledWith("/admin/configurateur-couts/ensembles", { client_id: "interne" });
  expect(par(c, "configurateur-ensemble").value).toBe("e2");
  expect(c.textContent).toContain("Aucune ligne dans cette section.");
  await act(async () => { par(c, "onglet-graphiques").click(); });
  expect(par(c, "graphiques").textContent).toBe("graphiques de e2");
});
