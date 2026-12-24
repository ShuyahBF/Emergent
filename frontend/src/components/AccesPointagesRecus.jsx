/*
  Lot 602 — « Correspondants Autorisés » des pointages : par client, les numéros WhatsApp qui peuvent envoyer des photos à Liluvine, et le lien à leur partager.
  Créer / modifier dans une fenêtre ; copier le lien ; révoquer. Modifier donne un NOUVEAU lien (l'ancien ne marche plus).
  API : /admin/correspondants-pointages (backend/routes/pointage_correspondants.py).
*/
import React, { useCallback, useEffect, useState } from "react";
import { Ban, Copy, Pencil, Save, UserPlus, X } from "lucide-react";
import { toast } from "sonner";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { apiClient } from "@/lib/api";
import ThTri from "@/components/ThTri";
import { useTri } from "@/lib/tri";

const API = "/admin/correspondants-pointages";
const erreurDe = (e, defaut) => (typeof e?.response?.data?.detail === "string" ? e.response.data.detail : defaut);
const jour = (iso) => (iso ? iso.slice(0, 10).split("-").reverse().join("/") : "");
const saisie = "w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-[#1E90FF]";

export default function AccesPointagesRecus({ clients }) {
  const [acces, setAcces] = useState([]);
  const [fiche, setFiche] = useState(null);          // fenêtre : { id?, client, numeros, duree_jours, libelle }
  const [initiale, setInitiale] = useState("");

  const lire = useCallback(async () => {
    try { setAcces((await apiClient.get(API)).data.acces); } catch (e) { toast.error(erreurDe(e, "Accès illisibles")); }
  }, []);
  useEffect(() => { lire(); }, [lire]);

  const ouvrir = (a) => {
    const f = a ? { id: a.id, client: a.client, numeros: a.numeros.map((n) => `+${n}`).join("\n"), duree_jours: 30, libelle: a.libelle || "" }
      : { client: "", numeros: "", duree_jours: 30, libelle: "" };
    setFiche(f);
    setInitiale(JSON.stringify(f));
  };
  const enregistrer = async () => {
    const corps = { client: fiche.client, libelle: fiche.libelle, duree_jours: Number(fiche.duree_jours), numeros: fiche.numeros.split(/[\n;,]+/).map((x) => x.trim()).filter(Boolean) };
    const t = toast.loading("Enregistrement en cours…");
    try {
      await (fiche.id ? apiClient.put(`${API}/${fiche.id}`, corps) : apiClient.post(API, corps));
      toast.success(fiche.id ? "Accès modifié : partagez le NOUVEAU lien" : "Accès créé : copiez le lien et partagez-le", { id: t });
      setFiche(null);
      lire();
    } catch (e) { toast.error(erreurDe(e, "Enregistrement impossible"), { id: t }); }
  };
  const copier = async (a) => {
    try {
      await navigator.clipboard.writeText(`${window.location.origin}${a.lien}`);
      toast.success("Lien copié");
    } catch { window.prompt("Copiez le lien :", `${window.location.origin}${a.lien}`); }
  };
  const revoquer = async (a) => {
    if (!window.confirm(`Révoquer l'accès du client ${a.client} ? Ses numéros ne pourront plus envoyer de photos.`)) return;
    try { await apiClient.post(`${API}/${a.id}/revoquer`); toast.success("Accès révoqué"); lire(); } catch (e) { toast.error(erreurDe(e, "Révocation impossible")); }
  };

  const { lignes, tri, basculer } = useTri(acces, { client: (a) => a.client, numeros: (a) => a.numeros[0] || "", libelle: (a) => a.libelle, expire: (a) => a.expire_le });

  return (
    <section className="rounded-md border border-slate-200 bg-white p-3" data-testid="acces-pointages">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-sm font-bold text-[#0E1F3D]">Correspondants Autorisés (WhatsApp Et Lien)</h2>
        <button type="button" onClick={() => ouvrir(null)} className="inline-flex items-center gap-2 rounded-md bg-[#1E90FF] px-3 py-2 text-sm font-semibold text-white"><UserPlus className="h-4 w-4" aria-hidden="true" />Nouvel Accès</button>
      </div>
      {!acces.length ? <p className="mt-2 text-sm text-muted-foreground">Aucun accès : créez-en un pour qu'un correspondant envoie les pages à Liluvine.</p> : (
        <div className="mt-2 overflow-x-auto">
          <table className="w-full min-w-[40rem] text-sm">
            <thead className="bg-slate-100 text-left">
              <tr>
                <ThTri cle="client" tri={tri} onTri={basculer}>Client</ThTri>
                <ThTri cle="numeros" tri={tri} onTri={basculer}>Numéros autorisés</ThTri>
                <ThTri cle="libelle" tri={tri} onTri={basculer}>Libellé</ThTri>
                <ThTri cle="expire" tri={tri} onTri={basculer}>Valable jusqu'au</ThTri>
                <th className="p-2">Actions</th>
              </tr>
            </thead>
            <tbody>
              {lignes.map((a) => (
                <tr key={a.id} className="border-t border-slate-200">
                  <td className="p-2 font-semibold text-[#1E90FF]">{a.client}</td>
                  <td className="p-2">{a.numeros.map((n) => `+${n}`).join(", ")}</td>
                  <td className="p-2">{a.libelle}</td>
                  <td className={`p-2 ${a.actif ? "text-emerald-700" : "text-red-700"}`}>{jour(a.expire_le)}{a.revoque ? " · révoqué" : a.actif ? "" : " · expiré"}</td>
                  <td className="whitespace-nowrap p-2">
                    <button type="button" disabled={!a.actif} onClick={() => copier(a)} title="Copier le lien à partager" aria-label="Copier le lien à partager" className="rounded p-1.5 text-[#1E90FF] hover:bg-sky-100 disabled:opacity-40"><Copy className="h-4 w-4" aria-hidden="true" /></button>
                    <button type="button" onClick={() => ouvrir(a)} title="Modifier ou renouveler" aria-label="Modifier ou renouveler" className="rounded p-1.5 text-orange-700 hover:bg-orange-50"><Pencil className="h-4 w-4" aria-hidden="true" /></button>
                    <button type="button" disabled={!a.actif} onClick={() => revoquer(a)} title="Révoquer" aria-label="Révoquer" className="rounded p-1.5 text-red-700 hover:bg-red-50 disabled:opacity-40"><Ban className="h-4 w-4" aria-hidden="true" /></button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <Dialog open={!!fiche} onOpenChange={(o) => !o && setFiche(null)}>
        <DialogContent className="max-h-[85dvh] max-w-md overflow-y-auto">
          <DialogHeader><DialogTitle>{fiche?.id ? "Modifier L'Accès" : "Nouvel Accès"}</DialogTitle></DialogHeader>
          {fiche && (
            <div className="space-y-3 text-sm">
              <label className="block"><span className="text-xs font-semibold">Client (base Biolog) *</span>
                <select className={saisie} value={fiche.client} onChange={(e) => setFiche({ ...fiche, client: e.target.value })}>
                  <option value="">— Choisir —</option>
                  {fiche.client && !clients.some((c) => c.code === fiche.client) && <option value={fiche.client}>{fiche.client}</option>}
                  {clients.map((c) => <option key={c.code} value={c.code}>{c.code}</option>)}
                </select></label>
              <label className="block"><span className="text-xs font-semibold">Numéros WhatsApp autorisés * (un par ligne)</span>
                <textarea className={saisie} rows={3} value={fiche.numeros} placeholder="+226 70 00 00 00" onChange={(e) => setFiche({ ...fiche, numeros: e.target.value })} /></label>
              <label className="block"><span className="text-xs font-semibold">Durée du lien *</span>
                <select className={saisie} value={fiche.duree_jours} onChange={(e) => setFiche({ ...fiche, duree_jours: e.target.value })}>
                  {[7, 10, 30, 60, 90].map((n) => <option key={n} value={n}>{n} jours</option>)}
                </select></label>
              <label className="block"><span className="text-xs font-semibold">Libellé</span>
                <input className={saisie} value={fiche.libelle} placeholder="Secrétariat de la clinique" onChange={(e) => setFiche({ ...fiche, libelle: e.target.value })} /></label>
              <div className="flex flex-wrap items-center justify-end gap-2">
                {JSON.stringify(fiche) !== initiale && <span className="mr-auto font-semibold text-orange-700">Modifié, non enregistré</span>}
                <button type="button" onClick={() => setFiche(null)} className="inline-flex items-center gap-2 rounded-md border border-slate-300 px-3 py-2 font-semibold"><X className="h-4 w-4" aria-hidden="true" />Fermer</button>
                <button type="button" onClick={enregistrer} disabled={!fiche.client || !fiche.numeros.trim()} className="inline-flex items-center gap-2 rounded-md bg-[#1E90FF] px-3 py-2 font-semibold text-white disabled:opacity-40"><Save className="h-4 w-4" aria-hidden="true" />Enregistrer</button>
              </div>
            </div>
          )}
        </DialogContent>
      </Dialog>
    </section>
  );
}
