/*
  Lot 746 — JAUGE des transactions d'inventaire : cercle qui se remplit (ou qui tourne tant que le total est inconnu),
  nombre fait sur le total, et temps restant estimé d'après la vitesse depuis le début.
*/
import React from "react";

const R = 26;
const TOUR = 2 * Math.PI * R;

export default function JaugeInventaire({ titre, fait = 0, total = 0, debut = null }) {
  const connu = total > 0;
  const part = connu ? Math.min(1, (fait || 0) / total) : 0.25;
  const ecoule = debut ? (Date.now() - new Date(debut).getTime()) / 1000 : 0;
  const restant = connu && fait > 5 && ecoule > 0 ? Math.ceil(((total - fait) * ecoule) / fait / 60) : null;
  return (
    <div className="flex items-center gap-3 rounded-lg border border-slate-200 bg-white/80 p-2" role="progressbar"
      aria-label={titre} aria-valuemin={0} aria-valuemax={total || 100} aria-valuenow={connu ? fait : undefined} data-testid="jauge-inventaire">
      <svg viewBox="0 0 64 64" className={`h-16 w-16 shrink-0 ${connu ? "" : "animate-spin"}`}>
        <circle cx="32" cy="32" r={R} fill="none" stroke="#1E90FF" strokeOpacity="0.18" strokeWidth="7" />
        <circle cx="32" cy="32" r={R} fill="none" stroke="#1E90FF" strokeWidth="7" strokeLinecap="round"
          strokeDasharray={`${part * TOUR} ${TOUR}`} transform="rotate(-90 32 32)" />
        {connu && <text x="32" y="37" textAnchor="middle" fontSize="15" fontWeight="700" fill="#0A1E3D">{Math.floor(part * 100)}%</text>}
      </svg>
      <div className="text-sm">
        <p className="font-bold text-[#0A1E3D]">{titre}</p>
        <p className="text-black tabular-nums">{connu ? `${fait} sur ${total}` : "En cours…"}</p>
        {restant !== null && <p className="text-slate-600">Encore environ {restant} min</p>}
      </div>
    </div>
  );
}
