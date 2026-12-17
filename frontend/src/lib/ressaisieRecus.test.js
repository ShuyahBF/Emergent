import { csv, dateHeure, nature, nombre, parts } from "@/lib/ressaisieRecus";

describe("ressaisie des reçus perdus (lot 580)", () => {
  it("reconnaît un reçu et une facture d'hospitalisation", () => {
    expect(nature("r-202612345")).toBe("recu");
    expect(nature("0426/2026")).toBe("facture");
    expect(nature("PCR-2026090828")).toBeNull();
    expect(nature("0426/26")).toBeNull();
  });

  it("lit les nombres saisis à la française", () => {
    expect(nombre("22 000")).toBe(22000);
    expect(nombre("12,5")).toBe(12.5);
    expect(nombre("")).toBeNull();
    expect(nombre("abc")).toBeNull();
  });

  it("calcule les parts comme le serveur", () => {
    expect(parts({ montant: "22 000", ppc: 80 })).toEqual({ partAssure: 4400, partAssureur: 17600, ppc: 80, ecart: 0 });
    expect(parts({ montant: 250000 })).toEqual({ partAssure: 250000, partAssureur: 0, ppc: 0, ecart: 0 });
    expect(parts({ montant: 10000, part_assureur: 2500 })).toEqual({ partAssure: 7500, partAssureur: 2500, ppc: 25, ecart: 0 });
    expect(parts({ montant: 10000, part_assure: 5000, part_assureur: 4000 }).ecart).toBe(1000);
  });

  it("exporte toutes les colonnes dans un CSV pour Excel", () => {
    const texte = csv([{ reference: "0426/2026", patient: "DAO; DRAMANE", dossier: "12", date_heure: "2026-03-18T09:05", regle: true,
      montant: 22000.5, part_assure: 4400, part_assureur: 17600.5, ppc: 80, preneur: "=SONAR", caissier: "SAADIA", saisi_par: "BADINI Awa", saisi_le: "2026-12-17T22:10:00+00:00" }]);
    const [titres, ligne] = texte.replace("\ufeff", "").trim().split("\r\n");
    expect(titres.split(";")).toHaveLength(13);
    expect(titres.startsWith("Référence;Patient;N° Dossier;Date/Heure;Réglé;Montant;Part Assuré;Part Assureur;% PEC")).toBe(true);
    expect(ligne).toContain('"DAO; DRAMANE"');
    expect(ligne).toContain("18/03/2026 09:05;Oui;22000,5;4400;17600,5;80");
    expect(ligne).toContain("'=SONAR");                          // une formule n'est jamais exécutée par Excel
    expect(dateHeure("2026-03-18T09:05")).toBe("18/03/2026 09:05");
  });
});
