/*
  Lot 604 — sablier et jauge d'un traitement de photos : étape en cours, pourcentage et temps écoulé.
  `avancement` (0 à 100) et `etape` viennent du serveur ; `depuis` (date ISO) sert au chronomètre.
*/
import React, { useEffect, useState } from "react";
import { Hourglass } from "lucide-react";

const ecoule = (s) => (s < 60 ? `${s} s` : `${Math.floor(s / 60)} min ${String(s % 60).padStart(2, "0")} s`);

export default function JaugeTraitement({ avancement = 0, etape = "", depuis }) {
  const [maintenant, setMaintenant] = useState(Date.now());
  useEffect(() => {
    const t = setInterval(() => setMaintenant(Date.now()), 1000);   // le chronomètre avance chaque seconde
    return () => clearInterval(t);
  }, []);
  const pct = Math.max(3, Math.min(100, Math.round(avancement || 0)));
  const secondes = depuis ? Math.max(0, Math.round((maintenant - new Date(depuis).getTime()) / 1000)) : null;
  return (
    <div className="rounded-md border border-sky-200 bg-sky-50 p-3" role="status" data-testid="jauge-traitement">
      <p className="flex items-center gap-2 text-sm font-semibold text-[#0E1F3D]">
        <Hourglass className="h-5 w-5 animate-spin text-orange-600 [animation-duration:2s]" aria-hidden="true" />
        <span className="flex-1">{etape || "Traitement en cours…"}</span>
        <span className="tabular-nums">{pct} %</span>
      </p>
      <div className="mt-2 h-2.5 overflow-hidden rounded-full bg-slate-200" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100} aria-label="Avancement du traitement">
        <div className="h-full rounded-full bg-[#1E90FF] transition-all duration-700" style={{ width: `${pct}%` }} />
      </div>
      {secondes !== null && <p className="mt-1 text-xs tabular-nums text-slate-600">Temps écoulé : {ecoule(secondes)}</p>}
    </div>
  );
}
