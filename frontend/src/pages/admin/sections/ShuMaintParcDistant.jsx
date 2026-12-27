// Lot 623 — Parc distant d'un client ShuMaint : ses postes, leur tableau de bord et, si le CLIENT a autorisé l'infogérance,
// le lancement d'opérations par SAWALI. Les postes se gèrent (ajouter, clé, supprimer) dans ShuMaint, par le client.
import React, { useCallback, useEffect, useState } from "react";
import { Network, Play, RefreshCw, ShieldCheck, ShieldOff, X } from "lucide-react";
import { toast } from "sonner";
import { apiClient } from "@/lib/api";
import { useTri } from "@/lib/tri";
import ThTri from "@/components/ThTri";
import BoutonHistorique from "@/components/ShuMaintHistorique";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";

const quand = (iso) => (iso ? new Date(iso).toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" }) : "jamais");
const STATUTS = { attente: "En attente", remis: "En cours", fait: "Fait", echec: "Échec", annule: "Annulé", expire: "Expiré" };
const detail = (e, d) => (typeof e?.response?.data?.detail === "string" ? e.response.data.detail : d);

export default function ShuMaintParcDistant({ licence, fermer }) {
  const [vue, setVue] = useState(null);
  const [poste, setPoste] = useState(null);
  const [ordres, setOrdres] = useState([]);
  const [action, setAction] = useState("");
  const base = `/admin/shumaint-distant/${licence.id}`;

  const lireOrdres = useCallback(async (p) => {
    try { setOrdres((await apiClient.get(`${base}/postes/${p.id}/ordres`)).data.ordres); } catch { setOrdres([]); }
  }, [base]);
  const charger = useCallback(async (annonce = false) => {
    const t = annonce ? toast.loading("Actualisation du parc en cours…") : null;
    try {
      const r = (await apiClient.get(base)).data;
      setVue(r);
      if (annonce) toast.success(`Parc relu : ${r.postes.length} poste(s)`, { id: t });
    } catch (e) { toast.error(detail(e, "Lecture du parc impossible"), { id: t || undefined }); }
  }, [base]);
  useEffect(() => { charger(); }, [charger]);
  const choisir = (p) => { setPoste(p); setAction(""); lireOrdres(p); };
  const lancer = async () => {
    const t = toast.loading("Envoi de l'opération en cours…");
    try {
      await apiClient.post(`${base}/ordre`, { poste_id: poste.id, action });
      toast.success("Opération envoyée : le poste la prendra à son prochain passage", { id: t });
      lireOrdres(poste);
    } catch (e) { toast.error(detail(e, "Envoi impossible"), { id: t }); }
  };
  const { lignes, tri, basculer } = useTri(vue?.postes || [], { nom: (p) => p.nom, site: (p) => p.site, vu: (p) => p.vu_le, alertes: (p) => (p.tableau.alertes || []).length });

  return (
    <Dialog open onOpenChange={(o) => !o && fermer()}>
      <DialogContent className="max-h-[85dvh] max-w-xl overflow-y-auto" data-testid="shumaint-fenetre-parc">
        <DialogHeader><DialogTitle className="flex items-center gap-2 rounded-lg bg-[#0E1F3D] px-3 py-2 text-white"><Network className="h-4 w-4" aria-hidden="true" /> Parc distant — {licence.client}</DialogTitle></DialogHeader>
        {!vue ? <p className="text-sm text-slate-500">Patientez…</p> : (
          <div className="space-y-3 text-xs">
            <p className={`flex items-center gap-1.5 font-semibold ${vue.infogerance ? "text-emerald-700" : "text-orange-700"}`}>
              {vue.infogerance ? <ShieldCheck className="h-4 w-4" aria-hidden="true" /> : <ShieldOff className="h-4 w-4" aria-hidden="true" />}
              {vue.infogerance ? "Infogérance autorisée par le client : SAWALI peut lancer des opérations." : "Infogérance retirée par le client : consultation seulement (il la rétablit dans ShuMaint, page « Parc Distant »)."}
            </p>
            <button type="button" onClick={() => charger(true)} className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 px-3 py-1.5"><RefreshCw className="h-4 w-4" aria-hidden="true" /> Actualiser</button>
            {lignes.length === 0 ? <p className="text-slate-500">Aucun poste enregistré par le client.</p> : (
              <div className="overflow-x-auto"><table className="w-full">
                <thead><tr className="text-left text-slate-600">
                  <ThTri cle="nom" tri={tri} onTri={basculer}>Poste</ThTri><ThTri cle="site" tri={tri} onTri={basculer}>Site</ThTri>
                  <ThTri cle="vu" tri={tri} onTri={basculer}>Dernier contact</ThTri><ThTri cle="alertes" tri={tri} onTri={basculer} droite>Alertes</ThTri>
                </tr></thead>
                <tbody>{lignes.map((p) => (
                  <tr key={p.id} aria-selected={poste?.id === p.id} onClick={() => choisir(p)} className="cursor-pointer border-t border-slate-100">
                    <td className="p-2 font-semibold text-[#0E1F3D]">{p.nom}</td><td className="p-2">{p.site || "—"}</td><td className="p-2">{quand(p.vu_le)}</td>
                    <td className="p-2 text-right tabular-nums text-red-700">{(p.tableau.alertes || []).length}</td>
                  </tr>))}</tbody>
                <tfoot><tr className="border-t-2 border-slate-300 bg-slate-50 font-semibold"><td className="p-2" colSpan={3}>{lignes.length} poste(s) sur {vue.machines_max}</td>
                  <td className="p-2 text-right tabular-nums">{lignes.reduce((s, p) => s + (p.tableau.alertes || []).length, 0)}</td></tr></tfoot>
              </table></div>
            )}
            {poste && (
              <div className="space-y-2 border-l-4 border-[#1E90FF] pl-3">
                <p className="flex items-center gap-2 font-semibold text-[#0E1F3D]">{poste.nom} — {poste.machine || "pas encore relié"} <BoutonHistorique machineId={poste.machine_id} nom={poste.nom} /></p>
                {(poste.tableau.recommandations || []).map((r) => <p key={r.action} className="text-orange-700">À faire : {vue.actions.find((a) => a.code === r.action)?.libelle || r.action} — {r.raison}</p>)}
                {[...(poste.tableau.alertes || []), ...(poste.tableau.disques || []), ...(poste.tableau.volumes || [])].map((l, i) => <p key={i}>{l}</p>)}
                <div className="flex flex-wrap items-center gap-2">
                  <select value={action} onChange={(e) => setAction(e.target.value)} disabled={!vue.infogerance} className="rounded-lg border border-slate-300 px-2 py-1.5">
                    <option value="">Choisir une opération…</option>{vue.actions.map((a) => <option key={a.code} value={a.code}>{a.libelle}</option>)}
                  </select>
                  <button type="button" disabled={!action || !vue.infogerance} onClick={lancer} className="inline-flex items-center gap-1 rounded-lg bg-[#1E90FF] px-3 py-1.5 font-semibold text-white disabled:opacity-50"><Play className="h-4 w-4" aria-hidden="true" /> Lancer</button>
                </div>
                {ordres.map((o) => <p key={o.id}><b>{quand(o.cree_le)}</b> · {o.libelle} · {STATUTS[o.statut]}{o.resultat ? ` — ${o.resultat}` : ""}</p>)}
              </div>
            )}
            <div className="flex justify-end"><button type="button" onClick={fermer} className="inline-flex items-center gap-1 rounded-lg border border-slate-300 px-3 py-1.5"><X className="h-4 w-4" aria-hidden="true" /> Fermer</button></div>
          </div>
        )}
      </DialogContent>
    </Dialog>
  );
}
