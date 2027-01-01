// Lot 707 — découpage des trames de fichier pour la liaison directe
import { decouperTrame, voieDirecte, ouvrirDirect } from "./direct";

test("une petite trame reste entière, une grosse est découpée avec le même en-tête", () => {
  const petite = new Uint8Array([2, 7, 0, 0, 0, 1, 2]);
  expect(decouperTrame(petite.buffer, 100)).toHaveLength(1);
  const grosse = new Uint8Array(5 + 25).map((_, i) => i);
  const morceaux = decouperTrame(grosse.buffer, 15);
  expect(morceaux).toHaveLength(3);
  morceaux.forEach((m) => expect(Array.from(m.subarray(0, 5))).toEqual([0, 1, 2, 3, 4]));
  expect(morceaux.flatMap((m) => Array.from(m.subarray(5)))).toEqual(Array.from(grosse.subarray(5)));
});

test("la voie imite un WebSocket", () => {
  const envois = [];
  const v = voieDirecte({ readyState: "open", bufferedAmount: 3, send: (d) => envois.push(d) });
  v.send("texte");
  expect([v.readyState, v.bufferedAmount, envois]).toEqual([1, 3, ["texte"]]);
});

test("navigateur sans WebRTC : pas de direct", () => {
  expect(ouvrirDirect({ signaler: () => {}, surMessage: () => {}, surEtat: () => {} })).toBeNull();
});
