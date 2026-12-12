// CartesConsignes.jsx — lot 551 : cartes FIXES en tête de l'écran « Consignes à Liluvine ».
// Quatre cartes : consignes (total), consignes traitées, messages laissés traités, messages laissés NON traités (nombre + intervalle de dates).
// Source unique : GET /admin/liluvine-consignes-compteurs (les mêmes chiffres que les bulles du menu et la synthèse journalière).
// La zone reste collée en haut de la page (sticky) quand on fait défiler le tableau. Relue à chaque actualisation de l'écran (événement « sawali:consignes-vu »).
import React, { useCallback, useEffect, useState } from "react";
import { CheckCircle2, ClipboardList, Inbox, MailCheck } from "lucide-react";
import { apiClient } from "@/lib/api";

// « 2026-12-12T15:26:32 » (UTC = heure du Burkina) → « 12/12/2026 15:26 »
function jourHeure(iso) {
  const s = String(iso || "");
  return s.length >= 16 ? `${s.slice(8, 10)}/${s.slice(5, 7)}/${s.slice(0, 4)} ${s.slice(11, 16)}` : "";
}

// Une carte : pictogramme coloré, grand nombre écrit, libellé et détail (jamais la couleur seule)
function Carte({ icone: Icone, couleur, titre, nombre, detail, testid }) {
  return (
    <div className={`flex-1 min-w-[10.5rem] rounded-xl border bg-white p-3 shadow-sm ${couleur.bordure}`} data-testid={testid}>
      <div className="flex items-center gap-2">
        <span className={`inline-flex h-8 w-8 items-center justify-center rounded-full ${couleur.pastille}`}><Icone className="h-4 w-4" /></span>
        <span className="text-xs font-semibold text-slate-700">{titre}</span>
      </div>
      <div className={`mt-1 text-2xl font-bold tabular-nums ${couleur.nombre}`}>{nombre}</div>
      <div className="text-[11px] text-slate-600 leading-tight min-h-[1.5rem]">{detail}</div>
    </div>
  );
}

export default function CartesConsignes() {
  const [st, setSt] = useState(null);
  const lire = useCallback(async () => {
    try { const r = await apiClient.get("/admin/liluvine-consignes-compteurs"); setSt(r.data); } catch { /* écran sans droit ou serveur occupé : les cartes restent vides */ }
  }, []);
  useEffect(() => { lire(); }, [lire]);
  useEffect(() => {
    window.addEventListener("sawali:consignes-vu", lire);
    return () => window.removeEventListener("sawali:consignes-vu", lire);
  }, [lire]);
  if (!st) return null;
  const d = jourHeure(st.depuis), f = jourHeure(st.jusqu_a);
  return (
    // Zone FIXE : collée en haut de la page, fond opaque pour ne pas laisser voir le tableau qui défile dessous
    <div className="sticky top-0 z-20 -mx-4 px-4 py-2 bg-slate-50/95 backdrop-blur border-b border-slate-200" data-testid="cartes-consignes">
      <div className="flex flex-wrap gap-2">
        <Carte icone={ClipboardList} testid="carte-total" titre="Consignes" nombre={st.total}
          couleur={{ bordure: "border-sky-200", pastille: "bg-sky-100 text-sky-700", nombre: "text-sky-800" }}
          detail={`${st.actives} active(s)${st.suspendues ? ` · ${st.suspendues} suspendue(s)` : ""}`} />
        <Carte icone={CheckCircle2} testid="carte-traitees" titre="Consignes traitées" nombre={st.traitees}
          couleur={{ bordure: "border-emerald-200", pastille: "bg-emerald-100 text-emerald-700", nombre: "text-emerald-800" }}
          detail="terminées ou arrêtées" />
        <Carte icone={MailCheck} testid="carte-messages-traites" titre="Messages traités" nombre={st.messages_traites}
          couleur={{ bordure: "border-teal-200", pastille: "bg-teal-100 text-teal-700", nombre: "text-teal-800" }}
          detail={`messages laissés remis · ${st.recus_jour || 0} reçu(s) aujourd'hui`} />
        <Carte icone={Inbox} testid="carte-messages-a-traiter" titre="Messages non traités" nombre={st.a_traiter}
          couleur={st.a_traiter ? { bordure: "border-orange-300", pastille: "bg-orange-100 text-orange-700", nombre: "text-orange-700" }
                                : { bordure: "border-slate-200", pastille: "bg-slate-100 text-slate-600", nombre: "text-slate-700" }}
          detail={st.a_traiter ? (d && f ? `du ${d} au ${f}` : "") : "aucun message en attente"} />
      </div>
    </div>
  );
}
