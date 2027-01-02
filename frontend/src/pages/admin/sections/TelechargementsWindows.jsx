/* Lot 752 — liens de téléchargement des logiciels Windows (toujours la dernière version publiée). */
import React from "react";
import { Download } from "lucide-react";

const API = process.env.REACT_APP_BACKEND_URL || "";
const LOOIS = "https://github.com/ShuyahBF/Loois-MAJ/releases/latest/download";
const LIENS = [
  { nom: "Loois", href: `${LOOIS}/Loois.zip` },
  { nom: "Service Loois", href: `${LOOIS}/LooisSyncService.zip` },
  { nom: "ShuMaint", href: `${API}/api/shumaint-maj/ShuMaint.zip` },
];

export default function TelechargementsWindows() {
  return (
    <section className="rounded-xl border border-slate-200 bg-white p-4" data-testid="telechargements-windows">
      <h2 className="mb-2 font-bold text-[#0A1E3D]">Téléchargements Windows</h2>
      <div className="boutons-distincts flex flex-wrap gap-2">
        {LIENS.map((l) => (
          <a key={l.nom} role="button" href={l.href} rel="noreferrer" className="inline-flex items-center gap-1.5 rounded-lg bg-slate-100 px-3 py-2 text-sm font-semibold text-[#0A1E3D]">
            <Download className="h-4 w-4" /> {l.nom} (.zip)
          </a>
        ))}
      </div>
    </section>
  );
}
