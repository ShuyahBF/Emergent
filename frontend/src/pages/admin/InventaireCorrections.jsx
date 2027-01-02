/*
  Lot 749 — PAGES D'ÉCARTS : seules les écritures manuscrites sont lues. Chaque proposition est comparée à la photo puis
  validée, modifiée ou refusée ; rien n'est envoyé dans Aizenta sans validation.
*/
import React, { useCallback, useEffect, useState } from "react";
import { Check, Eye, RefreshCw, X } from "lucide-react";
import { toast } from "sonner";
import { apiClient } from "@/lib/api";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";

const BOUTON = "inline-flex items-center gap-1.5 rounded-lg px-3 py-2 text-sm font-semibold disabled:opacity-40";
const CHAMP = "w-20 rounded-lg border border-slate-300 px-2 py-1 text-right text-black";
const erreurDe = (e) => e?.response?.data?.detail || "Action impossible : réessayez.";
const nombre = (v) => (v === "" || v === null || v === undefined ? null : Number(v));

export default function InventaireCorrections({ api, active, occupe, modifier }) {
  const [liste, setListe] = useState([]);
  const [saisies, setSaisies] = useState({});
  const [photo, setPhoto] = useState(null);

  const lire = useCallback(async () => {
    const { data } = await apiClient.get(`${api}/corrections`);
    setListe(data.corrections || []);
    return data.corrections || [];
  }, [api]);
  useEffect(() => { lire().catch(() => {}); }, [lire]);

  const valeur = (p, cle) => (saisies[p.id]?.[cle] ?? p[cle] ?? "");
  const saisir = (p, cle, v) => setSaisies((s) => ({ ...s, [p.id]: { ...s[p.id], [cle]: v } }));

  const decider = async (p, statut) => {
    const id = toast.loading("Enregistrement en cours…");
    try {
      await apiClient.put(`${api}/corrections/${p.id}`, {
        statut, chrono: nombre(valeur(p, "chrono")), inv_mag: nombre(valeur(p, "inv_mag")), inv_sv: nombre(valeur(p, "inv_sv")), peremption: valeur(p, "peremption"),
      });
      await lire();
      toast.success(statut === "validee" ? "Correction validée." : "Correction refusée.", { id });
    } catch (e) { toast.error(erreurDe(e), { id }); }
  };

  const actualiser = async () => {
    const id = toast.loading("Actualisation en cours…");
    try { const l = await lire(); toast.success(`${l.filter((p) => p.statut === "a_valider").length} correction(s) à valider.`, { id }); }
    catch (e) { toast.error(erreurDe(e), { id }); }
  };

  const voir = async (p) => {
    const id = toast.loading("Ouverture de la photo…");
    try { const { data } = await apiClient.get(`${api}/photos/${p.photo}/images`); setPhoto({ titre: `Photo ${p.rang} — ${p.expediteur}`, pages: data.pages }); toast.dismiss(id); }
    catch (e) { toast.error(erreurDe(e), { id }); }
  };

  const aValider = liste.filter((p) => p.statut === "a_valider");
  return (
    <section className="space-y-3 rounded-xl border border-slate-200 bg-white p-4" data-testid="inventaire-corrections">
      <h3 className="font-bold text-[#0A1E3D]">Pages D'Écarts (Corrections Manuscrites)</h3>
      <label className="flex items-start gap-2 text-sm font-bold text-[#0A1E3D]">
        <input type="checkbox" className="mt-1" checked={active} disabled={occupe} onChange={(e) => modifier({ corrections: e.target.checked })} />
        Les prochaines photos sont des pages d'écarts (enregistré automatiquement)
      </label>
      <p className="text-sm text-slate-600">
        {aValider.length} à valider, {liste.filter((p) => p.statut === "validee").length} validée(s), {liste.filter((p) => p.statut === "refusee").length} refusée(s).
        Après validation : « Comparer » puis « Envoyer Tout ».
      </p>
      <button type="button" className={`${BOUTON} bg-slate-100 text-[#0A1E3D]`} onClick={actualiser}><RefreshCw className="h-4 w-4" /> Actualiser</button>
      {aValider.length > 0 && (
        <div className="overflow-x-auto">
          <table className="min-w-full text-sm">
            <thead><tr>
              {["Photo", "N°", "Produit / Manuscrit", "Actuel (Mag / Salle)", "Magasin", "Salle", "Péremption", "Décision"].map((t) => <th key={t} className="px-2 py-1 text-left">{t}</th>)}
            </tr></thead>
            <tbody>{aValider.map((p) => (
              <tr key={p.id}>
                <td className="px-2 py-1"><button type="button" title="Voir la photo" aria-label="Voir la photo" className={`${BOUTON} bg-slate-100`} onClick={() => voir(p)}><Eye className="h-4 w-4" /> {p.rang}</button></td>
                <td className="px-2 py-1"><input type="number" className={CHAMP} value={valeur(p, "chrono")} onChange={(e) => saisir(p, "chrono", e.target.value)} /></td>
                <td className="px-2 py-1"><span className="font-semibold text-black">{p.libelle}</span><br />
                  <span className={p.incertain ? "text-amber-700" : "text-slate-600"}>{p.incertain ? "⚠ À vérifier — " : ""}{p.manuscrit}{p.note ? ` (${p.note})` : ""}</span></td>
                <td className="px-2 py-1 text-right tabular-nums text-black">{p.actuel?.magasin ?? "—"} / {p.actuel?.salle ?? "—"}</td>
                <td className="px-2 py-1"><input type="number" min="0" className={CHAMP} value={valeur(p, "inv_mag")} onChange={(e) => saisir(p, "inv_mag", e.target.value)} /></td>
                <td className="px-2 py-1"><input type="number" min="0" className={CHAMP} value={valeur(p, "inv_sv")} onChange={(e) => saisir(p, "inv_sv", e.target.value)} /></td>
                <td className="px-2 py-1"><input className={`${CHAMP} w-24`} placeholder="MM/AAAA" value={valeur(p, "peremption")} onChange={(e) => saisir(p, "peremption", e.target.value)} /></td>
                <td className="px-2 py-1"><div className="boutons-distincts flex gap-1">
                  <button type="button" className={`${BOUTON} bg-emerald-600 text-white`} onClick={() => decider(p, "validee")}><Check className="h-4 w-4" /> Valider</button>
                  <button type="button" className={`${BOUTON} bg-rose-100 text-rose-700`} onClick={() => decider(p, "refusee")}><X className="h-4 w-4" /> Refuser</button>
                </div></td>
              </tr>
            ))}</tbody>
          </table>
        </div>
      )}
      <Dialog open={!!photo} onOpenChange={(o) => !o && setPhoto(null)}>
        <DialogContent className="max-w-xl max-h-[85dvh] overflow-auto">
          <DialogHeader><DialogTitle>{photo?.titre}</DialogTitle></DialogHeader>
          {photo?.pages?.map((src, i) => <img key={i} src={src} alt={`Page ${i + 1}`} className="w-full" />)}
        </DialogContent>
      </Dialog>
    </section>
  );
}
