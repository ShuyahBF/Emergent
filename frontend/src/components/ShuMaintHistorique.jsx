// Lot 640 — Historique des documents (rapports, diagrammes) d'UNE machine ShuMaint, ouvert depuis toute liste de machines.
// Le contenu vient d'un poste client : il est TÉLÉCHARGÉ, jamais affiché dans la page de SAWALI.
import React, { useState } from "react";
import { Download, FolderClock, X } from "lucide-react";
import { toast } from "sonner";
import { apiClient } from "@/lib/api";
import { useTri } from "@/lib/tri";
import ThTri from "@/components/ThTri";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";

const quand = (iso) => (iso ? new Date(iso).toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" }) : "—");
const ko = (d) => Math.ceil(d.octets / 1024);

// Téléchargement d'un rapport ou d'un diagramme sous son numéro
export async function telechargerDocument(d) {
  const t = toast.loading("Téléchargement en cours…");
  try {
    const { data } = await apiClient.get(`/admin/shumaint-rapports/${d.id}`);
    const octets = Uint8Array.from(atob(data.contenu), (c) => c.charCodeAt(0));
    const url = URL.createObjectURL(new Blob([octets], { type: "application/octet-stream" }));
    const a = document.createElement("a");
    a.href = url; a.download = `${data.numero}.${data.format}`; a.click();
    URL.revokeObjectURL(url);
    toast.success("Document téléchargé", { id: t });
  } catch { toast.error("Téléchargement impossible", { id: t }); }
}

function Liste({ documents }) {
  const { lignes, tri, basculer } = useTri(documents, { recu: (d) => d.recu_le, type: (d) => d.type, numero: (d) => d.numero, taille: (d) => d.octets });
  if (lignes.length === 0) return <p className="text-sm text-slate-500">Aucun document reçu de cette machine.</p>;
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-xs">
        <thead><tr className="text-left text-slate-600">
          <ThTri cle="recu" tri={tri} onTri={basculer}>Reçu</ThTri><ThTri cle="type" tri={tri} onTri={basculer}>Document</ThTri>
          <ThTri cle="numero" tri={tri} onTri={basculer}>Numéro</ThTri><ThTri cle="taille" tri={tri} onTri={basculer} droite>Ko</ThTri>
          <th className="p-2 font-semibold">Action</th>
        </tr></thead>
        <tbody>{lignes.map((d) => (
          <tr key={d.id} className="border-t border-slate-100">
            <td className="p-2">{quand(d.recu_le)}</td>
            <td className="p-2 font-semibold">{d.type} <span className="font-normal text-slate-400">({(d.format || "").toUpperCase()})</span></td>
            <td className="break-all p-2 font-mono text-[#1E90FF]">{d.numero}</td>
            <td className="p-2 text-right tabular-nums">{ko(d)}</td>
            <td className="p-2"><button type="button" title="Télécharger le document" aria-label="Télécharger le document" onClick={() => telechargerDocument(d)} className="inline-flex h-9 w-9 items-center justify-center rounded-full bg-sky-600 text-white"><Download className="h-4 w-4" aria-hidden="true" /></button></td>
          </tr>))}</tbody>
        <tfoot><tr className="border-t-2 border-slate-300 bg-slate-50 font-semibold"><td className="p-2" colSpan={3}>{lignes.length} document(s)</td><td className="p-2 text-right tabular-nums">{lignes.reduce((s, d) => s + ko(d), 0)}</td><td /></tr></tfoot>
      </table>
    </div>
  );
}

export default function BoutonHistorique({ machineId, nom }) {
  const [documents, setDocuments] = useState(null);
  const ouvrir = async (e) => {
    e.stopPropagation();
    const t = toast.loading("Lecture de l'historique en cours…");
    try {
      const { data } = await apiClient.get(`/admin/shumaint-machines/${machineId}/documents`);
      setDocuments(data.documents);
      toast.success(`${data.documents.length} document(s)`, { id: t });
    } catch { toast.error("Historique illisible", { id: t }); }
  };
  return (
    <>
      <button type="button" onClick={ouvrir} disabled={!machineId} title={machineId ? "Historique des rapports et diagrammes" : "Aucun document reçu de ce poste"} aria-label={`Historique des documents de ${nom}`}
              className="inline-flex h-9 w-9 items-center justify-center rounded-full bg-violet-600 text-white disabled:opacity-40"><FolderClock className="h-4 w-4" aria-hidden="true" /></button>
      <Dialog open={!!documents} onOpenChange={(o) => !o && setDocuments(null)}>
        <DialogContent className="max-h-[85dvh] max-w-xl overflow-y-auto" data-testid="shumaint-historique">
          <DialogHeader><DialogTitle className="flex items-center gap-2 rounded-lg bg-[#0E1F3D] px-3 py-2 text-white"><FolderClock className="h-4 w-4" aria-hidden="true" /> Historique — {nom}</DialogTitle></DialogHeader>
          {documents && <Liste documents={documents} />}
          <div className="flex justify-end"><button type="button" onClick={() => setDocuments(null)} className="inline-flex items-center gap-1 rounded-lg border border-slate-300 px-3 py-1.5 text-sm"><X className="h-4 w-4" aria-hidden="true" /> Fermer</button></div>
        </DialogContent>
      </Dialog>
    </>
  );
}
