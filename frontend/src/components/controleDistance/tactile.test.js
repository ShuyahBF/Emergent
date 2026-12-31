import { creerGestes } from "./tactile";

const monter = () => {
  const envois = [];
  let tache = null;
  const g = creerGestes({
    clic: (a, b, p) => envois.push(`${a} ${b} ${p.clientX},${p.clientY}`),
    molette: (d) => envois.push(`molette ${d}`),
    minuterie: (f) => { tache = f; return 1; },
    annuler: () => { tache = null; },
  });
  return { g, envois, attendre: () => tache && tache() };
};

test("toucher bref = clic gauche", () => {
  const { g, envois } = monter();
  g.poser(1, 10, 10); g.lever(1, 11, 10);
  expect(envois).toEqual(["bas gauche 10,10", "haut gauche 10,10"]);
});

test("maintien = clic droit, sans clic au relâchement", () => {
  const { g, envois, attendre } = monter();
  g.poser(1, 5, 5); attendre(); g.lever(1, 5, 5);
  expect(envois).toEqual(["bas droit 5,5", "haut droit 5,5"]);
});

test("glisser = cliquer-déplacer", () => {
  const { g, envois } = monter();
  g.poser(1, 0, 0); g.bouger(1, 0, 40); g.lever(1, 0, 60);
  expect(envois).toEqual(["bas gauche 0,0", "deplacer gauche 0,40", "haut gauche 0,60"]);
});

test("deux doigts = molette, sans clic", () => {
  const { g, envois } = monter();
  g.poser(1, 0, 0); g.poser(2, 50, 0); g.bouger(1, 0, 10); g.lever(1, 0, 10); g.lever(2, 50, 0);
  expect(envois).toEqual(["molette 15"]);
});
