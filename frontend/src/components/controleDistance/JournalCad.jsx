// Lot 702 — Journal d'activité des appareils d'abonnés : qui a pris la main, quand, combien de temps.
// Même tableau pour l'administrateur (tous les comptes) et pour l'abonné (les siens seulement).
import React, { useCallback, useEffect, useState } from "react";
import { Download, RefreshCw } from "lucide-react";
import { toast } from "sonner";
import ThTri from "@/components/ThTri";
import { useTri } from "@/lib/tri";
import { csvJournal, dureeLisible, totaux } from "@/components/controleDistance/journal";
import { enregistrerParApplication } from "@/components/controleDistance/outils";

const jour = (d) => d.toISOString().slice(0, 10);
const quand = (iso) => (iso ? new Date(iso).toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" }) : "—");
const ETATS = { terminee: "Terminée", refusee: "Refusée", expiree: "Sans réponse", demandee: "En attente", acceptee: "En cours", en_cours: "En cours" };
const champ = "rounded-lg border border-slate-300 px-2 py-1.5 text-sm text-black";
const ACCES = { le: (l) => l.le, compte: (l) => l.compte, appareil: (l) => l.appareil, par: (l) => l.par, mode: (l) => l.mode,
                statut: (l) => ETATS[l.statut] || l.statut, duree: (l) => l.duree_s, attente: (l) => l.attente_s,
                envoyes: (l) => l.fichiers_envoyes, recus: (l) => l.fichiers_recus };

export default function JournalCad({ client, url, comptes = null }) {
  const [du, setDu] = useState(() => jour(new Date(Date.now() - 30 * 86400000)));
  const [au, setAu] = useState(() => jour(new Date()));
  const [compte, setCompte] = useState("");
  const [lignes, setLignes] = useState(null);
  const { lignes: triees, tri, basculer } = useTri(lignes || [], ACCES);

  const charger = useCallback(async (annonce = false) => {
    const t = annonce ? toast.loading("Actualisation du journal en cours…") : null;
    try {
      const r = await client.get(url, { params: { du, au, ...(compte ? { compte_id: compte } : {}) } });
      setLignes(r.data.lignes || []);
      if (annonce) toast.success(`${(r.data.lignes || []).length} séance(s) relue(s)`, { id: t });
    } catch (e) {
      if (t) toast.dismiss(t);
      toast.error(typeof e?.response?.data?.detail === "string" ? e.response.data.detail : "Journal illisible");
    }
  }, [client, url, du, au, compte]);
  useEffect(() => { charger(); }, [charger]);

  const exporter = () => {
    const lien = document.createElement("a");
    const blob = new Blob(["\ufeff" + csvJournal(triees)], { type: "text/csv;charset=utf-8" });
    const nom = `journal-controle-${du}-${au}.csv`;
    // Dans l'application Android, l'enregistrement passe par le pont de téléchargement
    if (window.SawaliAndroid) { enregistrerParApplication(window.SawaliAndroid, blob, nom); return; }
    lien.href = URL.createObjectURL(blob); lien.download = nom; lien.click();
    URL.revokeObjectURL(lien.href);
    toast.success("Export CSV prêt");
  };

  const t = totaux(triees);
  return (
    <section className="mt-4" data-testid="journal-cad">
      <h3 className="text-sm font-bold text-[#0A1E3D]">📋 Journal D'activité</h3>
      <div className="mt-2 flex flex-wrap items-end gap-2 text-xs font-bold text-[#0A1E3D]">
        <label>Du<input type="date" className={`${champ} block`} value={du} onChange={(e) => setDu(e.target.value)} /></label>
        <label>Au<input type="date" className={`${champ} block`} value={au} onChange={(e) => setAu(e.target.value)} /></label>
        {comptes && (
          <label>Compte
            <select className={`${champ} block`} value={compte} onChange={(e) => setCompte(e.target.value)}>
              <option value="">Tous les comptes</option>
              {comptes.map((c) => <option key={c.id} value={c.id}>{c.nom}</option>)}
            </select>
          </label>
        )}
        <button type="button" onClick={() => charger(true)} className="inline-flex items-center gap-1 rounded-full bg-sky-600 px-3 py-2 text-white"><RefreshCw className="h-4 w-4" aria-hidden="true" />Actualiser</button>
        <button type="button" onClick={exporter} disabled={!triees.length} className="inline-flex items-center gap-1 rounded-full bg-emerald-700 px-3 py-2 text-white disabled:opacity-40"><Download className="h-4 w-4" aria-hidden="true" />Exporter CSV</button>
      </div>
      <div className="mt-2 overflow-x-auto rounded-xl bg-white ring-1 ring-slate-200">
        <table className="w-full min-w-[46rem] text-xs">
          <thead>
            <tr className="text-left text-[#0A1E3D]">
              <ThTri cle="le" tri={tri} onTri={basculer}>Début</ThTri>
              {comptes && <ThTri cle="compte" tri={tri} onTri={basculer}>Compte</ThTri>}
              <ThTri cle="appareil" tri={tri} onTri={basculer}>Appareil</ThTri>
              <ThTri cle="par" tri={tri} onTri={basculer}>Par</ThTri>
              <ThTri cle="mode" tri={tri} onTri={basculer}>Mode</ThTri>
              <ThTri cle="statut" tri={tri} onTri={basculer}>État</ThTri>
              <ThTri cle="duree" tri={tri} onTri={basculer} droite>Durée</ThTri>
              <ThTri cle="attente" tri={tri} onTri={basculer} droite>Attente</ThTri>
              <ThTri cle="envoyes" tri={tri} onTri={basculer} droite>Envoyés</ThTri>
              <ThTri cle="recus" tri={tri} onTri={basculer} droite>Récupérés</ThTri>
            </tr>
          </thead>
          <tbody>
            {triees.map((l) => (
              <tr key={`${l.numero}-${l.le}`} className="border-t border-slate-100" title={l.motif_fin}>
                <td className="p-2 text-blue-800">{quand(l.le)}</td>
                {comptes && <td className="p-2">{l.compte}</td>}
                <td className="p-2">{l.appareil}</td>
                <td className="p-2">{l.par}</td>
                <td className="p-2">{l.mode}</td>
                <td className="p-2">{l.statut === "refusee" ? "✖ " : l.statut === "terminee" ? "✔ " : "… "}{ETATS[l.statut] || l.statut}</td>
                <td className="whitespace-nowrap p-2 text-right tabular-nums">{dureeLisible(l.duree_s)}</td>
                <td className="p-2 text-right tabular-nums">{l.attente_s == null ? "—" : dureeLisible(l.attente_s)}</td>
                <td className="p-2 text-right tabular-nums">{l.fichiers_envoyes}</td>
                <td className="p-2 text-right tabular-nums">{l.fichiers_recus}</td>
              </tr>
            ))}
            {lignes && !triees.length && <tr><td colSpan={comptes ? 10 : 9} className="p-4 text-center text-slate-500">Aucune prise en main sur la période.</td></tr>}
          </tbody>
          <tfoot>
            <tr className="sticky bottom-0 border-t-2 border-slate-300 bg-slate-100 font-bold text-[#0A1E3D]">
              <td className="p-2" colSpan={comptes ? 6 : 5}>{triees.length} séance(s)</td>
              <td className="whitespace-nowrap p-2 text-right tabular-nums">{dureeLisible(t.duree)}</td>
              <td />
              <td className="p-2 text-right tabular-nums">{t.envoyes}</td>
              <td className="p-2 text-right tabular-nums">{t.recus}</td>
            </tr>
          </tfoot>
        </table>
      </div>
    </section>
  );
}
