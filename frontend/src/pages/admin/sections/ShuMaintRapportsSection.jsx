// Lot 625 — Rapports remontés par les postes ShuMaint (infogérance activée sur le poste) : liste triable et téléchargement.
// Le contenu vient d'un poste client : il est TÉLÉCHARGÉ, jamais affiché dans la page de SAWALI.
import React, { useCallback, useEffect, useState } from "react";
import { Download, RefreshCw } from "lucide-react";
import { toast } from "sonner";
import { apiClient } from "@/lib/api";
import { useTri } from "@/lib/tri";
import ThTri from "@/components/ThTri";

const quand = (iso) => (iso ? new Date(iso).toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" }) : "—");

export default function ShuMaintRapportsSection() {
  const [rapports, setRapports] = useState([]);
  const charger = useCallback(async (annonce = false) => {
    const t = annonce ? toast.loading("Actualisation des rapports en cours…") : null;
    try {
      const { data } = await apiClient.get("/admin/shumaint-rapports");
      setRapports(data.rapports || []);
      if (annonce) toast.success(`Rapports relus : ${data.rapports.length}`, { id: t });
    } catch { if (annonce) toast.error("Lecture des rapports impossible", { id: t }); }
  }, []);
  useEffect(() => { charger(); }, [charger]);
  // Lot 636 : rapports rangés par poste (liste déroulante), tous formats
  const [poste, setPoste] = useState("");
  const postes = [...new Set(rapports.map((r) => r.machine).filter(Boolean))].sort((a, b) => a.localeCompare(b, "fr"));
  const { lignes, tri, basculer } = useTri(poste ? rapports.filter((r) => r.machine === poste) : rapports, { numero: (r) => r.numero, client: (r) => r.client, machine: (r) => r.machine, type: (r) => r.type, recu: (r) => r.recu_le, taille: (r) => r.octets });

  const telecharger = async (r) => {
    const t = toast.loading("Téléchargement en cours…");
    try {
      const { data } = await apiClient.get(`/admin/shumaint-rapports/${r.id}`);
      const octets = Uint8Array.from(atob(data.contenu), (c) => c.charCodeAt(0));
      const url = URL.createObjectURL(new Blob([octets], { type: "application/octet-stream" }));
      const a = document.createElement("a");
      a.href = url; a.download = `${data.numero}.${data.format}`; a.click();
      URL.revokeObjectURL(url);
      toast.success("Rapport téléchargé", { id: t });
    } catch { toast.error("Téléchargement impossible", { id: t }); }
  };

  return (
    <div className="mt-4 space-y-2 border-t border-slate-200 pt-3" data-testid="shumaint-rapports">
      <p className="text-sm font-semibold text-[#0E1F3D]">Rapports Des Postes</p>
      <label className="mr-2 inline-flex items-center gap-1.5 text-sm text-slate-600">Poste
        <select value={poste} onChange={(e) => setPoste(e.target.value)} className="rounded-lg border border-slate-300 px-2 py-1.5 text-sm" data-testid="shumaint-rapports-poste">
          <option value="">Tous les postes</option>
          {postes.map((p) => <option key={p} value={p}>{p}</option>)}
        </select>
      </label>
      <button type="button" onClick={() => charger(true)} className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 px-3 py-1.5 text-sm hover:bg-slate-50"><RefreshCw className="h-4 w-4" aria-hidden="true" /> Actualiser</button>
      {lignes.length === 0 ? <p className="text-sm text-slate-500">Aucun rapport pour l'instant.</p> : (
        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <thead><tr className="text-left text-slate-600">
              <ThTri cle="numero" tri={tri} onTri={basculer}>Numéro</ThTri><ThTri cle="client" tri={tri} onTri={basculer}>Client</ThTri>
              <ThTri cle="machine" tri={tri} onTri={basculer}>Machine</ThTri><ThTri cle="type" tri={tri} onTri={basculer}>Rapport</ThTri>
              <ThTri cle="recu" tri={tri} onTri={basculer}>Reçu</ThTri><ThTri cle="taille" tri={tri} onTri={basculer} droite>Ko</ThTri><th className="p-2 font-semibold">Action</th>
            </tr></thead>
            <tbody>{lignes.map((r) => (
              <tr key={r.id} className="border-t border-slate-100">
                <td className="p-2 font-mono text-[#1E90FF]">{r.numero}</td><td className="p-2">{r.client}</td><td className="p-2 font-semibold">{r.machine}</td>
                <td className="p-2">{r.type} <span className="text-slate-400">({(r.format || "").toUpperCase()})</span></td><td className="p-2">{quand(r.recu_le)}</td><td className="p-2 text-right tabular-nums">{Math.ceil(r.octets / 1024)}</td>
                <td className="p-2"><button type="button" title="Télécharger le rapport" aria-label="Télécharger le rapport" onClick={() => telecharger(r)} className="inline-flex h-9 w-9 items-center justify-center rounded-full bg-sky-600 text-white"><Download className="h-4 w-4" aria-hidden="true" /></button></td>
              </tr>))}</tbody>
            <tfoot><tr className="border-t-2 border-slate-300 bg-slate-50 font-semibold"><td className="p-2" colSpan={5}>{lignes.length} rapport(s)</td><td className="p-2 text-right tabular-nums">{lignes.reduce((s, r) => s + Math.ceil(r.octets / 1024), 0)}</td><td /></tr></tfoot>
          </table>
        </div>
      )}
    </div>
  );
}
