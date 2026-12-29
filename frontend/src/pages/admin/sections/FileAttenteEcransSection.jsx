// ============================================================================
// Lot 662 — ÉCRANS DE FILE D'ATTENTE (télé d'une salle d'attente).
//   1. La télé ouvre l'adresse indiquée ci-dessous (ou l'application Android TV « File D'Attente ») : elle affiche un CODE à 6 chiffres.
//   2. Ici, « Relier Un Écran » : on saisit ce code ; la télé affiche alors les tickets appelés et les numéros en attente.
//   3. Le crayon règle l'écran : nom, client suivi, source des actualités (l'écran alterne liste / actualités), durées, message du bas.
// La télé ne reçoit que des numéros de ticket, jamais un nom ni un numéro de téléphone.
// Backend : GET /admin/file-attente/ecrans, POST …/relier, PUT …/{id}, DELETE …/{id}. Les tickets s'appellent depuis « Consignes à Liluvine ».
// ============================================================================
import React, { useCallback, useEffect, useState } from "react";
import { Copy, Link2, MonitorPlay, Pencil, RefreshCw, Save, Trash2, Tv, X } from "lucide-react";
import { toast } from "sonner";
import { apiClient } from "@/lib/api";
import ThTri from "@/components/ThTri";
import { useTri } from "@/lib/tri";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";

const VIDE = { nom: "", client_id: "", source: "aucune", adresse: "", son: false, duree_liste: 60, duree_actualites: 180, message: "", actif: true };
const champ = "mt-1 w-full rounded-lg border border-slate-300 px-2 py-1.5 text-sm focus:border-sawali-blue focus:outline-none focus:ring-1 focus:ring-sawali-blue";

export default function FileAttenteEcransSection() {
  const [donnees, setDonnees] = useState(null);       // null = lecture en cours
  const [code, setCode] = useState("");               // code affiché par la télé à relier
  const [nomNouveau, setNomNouveau] = useState("");
  const [edition, setEdition] = useState(null);       // écran ouvert dans la fenêtre de réglage
  const [depart, setDepart] = useState("");           // réglages à l'ouverture : sert à dire « modifié, non enregistré »
  const [enCours, setEnCours] = useState(false);
  const [choisi, setChoisi] = useState("");

  // Lecture des écrans (toast « en cours » puis résultat : règle 17)
  const charger = useCallback(async (annonce = true) => {
    if (annonce) toast("Lecture des écrans en cours…");
    try {
      const r = await apiClient.get("/admin/file-attente/ecrans");
      setDonnees(r.data);
      if (annonce) toast.success(`${r.data.ecrans.length} écran(s), dont ${r.data.ecrans.filter((e) => e.en_ligne).length} en ligne.`);
    } catch (e) { setDonnees({ erreur: e?.response?.data?.detail || "Lecture impossible", ecrans: [] }); if (annonce) toast.error("Lecture des écrans impossible"); }
  }, []);
  useEffect(() => { charger(false); }, [charger]);

  const adresseTele = `${String(apiClient.defaults?.baseURL || "").replace(/\/api\/?$/, "")}${donnees?.adresse_tele || "/api/file-attente/tv"}`;
  const nomClient = (id) => (id ? (donnees?.clients || []).find((c) => c.id === id)?.nom || id : "SAWALI");

  const relier = async () => {
    setEnCours(true); toast("Liaison de l'écran en cours…");
    try {
      const r = await apiClient.post("/admin/file-attente/ecrans/relier", { code, nom: nomNouveau });
      toast.success(`Écran « ${r.data.nom} » relié : réglez-le avec le crayon.`);
      setCode(""); setNomNouveau(""); await charger(false);
    } catch (e) { toast.error(e?.response?.data?.detail || "Liaison impossible"); }
    finally { setEnCours(false); }
  };

  const ouvrir = (e) => { const f = { ...VIDE, ...e }; setEdition(f); setDepart(JSON.stringify(f)); };
  const modifie = edition && JSON.stringify(edition) !== depart;
  const enregistrer = async () => {
    setEnCours(true); toast("Enregistrement en cours…");
    try {
      await apiClient.put(`/admin/file-attente/ecrans/${edition.id}`, edition);
      toast.success(`Écran « ${edition.nom} » enregistré : la télé applique les réglages en quelques secondes.`);
      setEdition(null); await charger(false);
    } catch (e) { toast.error(e?.response?.data?.detail || "Enregistrement impossible"); }
    finally { setEnCours(false); }
  };
  const retirer = async (e) => {
    if (!window.confirm(`Retirer l'écran « ${e.nom} » ? La télé réaffichera un code à relier.`)) return;
    toast("Retrait en cours…");
    try { await apiClient.delete(`/admin/file-attente/ecrans/${e.id}`); toast.success("Écran retiré."); await charger(false); }
    catch (err) { toast.error(err?.response?.data?.detail || "Retrait impossible"); }
  };
  const copier = async () => {
    try { await navigator.clipboard.writeText(adresseTele); toast.success("Adresse de la télé copiée."); } catch { toast.error("Copie impossible : sélectionnez l'adresse à la main."); }
  };

  const { lignes, tri, basculer } = useTri(donnees?.ecrans || [], {
    nom: (e) => e.nom, client: (e) => nomClient(e.client_id), source: (e) => donnees?.sources?.[e.source] || e.source,
    liste: (e) => e.duree_liste, actus: (e) => e.duree_actualites, etat: (e) => (e.en_ligne ? "en ligne" : "hors ligne"),
  });

  if (!donnees) return <p className="text-sm text-slate-500">Chargement…</p>;
  if (donnees.erreur) return <p className="text-sm text-red-700">{donnees.erreur}</p>;
  const durees = donnees.durees || { min: 15, max: 3600 };
  return (
    <div className="space-y-4" data-testid="file-attente-ecrans">
      <p className="text-xs text-slate-600">
        Une télé de salle d'attente affiche les <b>tickets appelés</b> et les <b>numéros en attente</b>, et peut alterner avec une chaîne d'actualités.
        Un ticket appelé ramène tout de suite la liste, avec un signal sonore. La télé ne reçoit que des numéros de ticket, jamais un nom ni un téléphone.
        Les tickets s'appellent depuis <b>Liluvine → Consignes → Tickets d'attente</b>.
      </p>

      {/* Adresse à ouvrir sur la télé */}
      <div className="flex flex-wrap items-center gap-2 rounded-lg border border-sky-200 bg-sky-50 p-2 text-sm">
        <Tv className="h-4 w-4 text-sawali-blue" /><span className="font-semibold">Adresse à ouvrir sur la télé :</span>
        <code className="break-all rounded bg-white px-2 py-0.5 text-xs">{adresseTele}</code>
        <button type="button" onClick={copier} className="inline-flex items-center gap-1 rounded-full border border-slate-300 bg-white px-3 py-1 text-xs"><Copy className="h-3 w-3" /> Copier</button>
      </div>

      {/* Relier une télé par son code */}
      <div className="rounded-lg border-l-4 border-sawali-blue bg-white p-3 shadow-sm">
        <h3 className="inline-flex items-center gap-1 text-sm font-bold"><Link2 className="h-4 w-4 text-sawali-blue" /> Relier Un Écran</h3>
        <div className="mt-2 grid gap-2 sm:grid-cols-[10rem_minmax(0,1fr)_auto] sm:items-end">
          <label className="text-xs font-semibold text-slate-700">Code affiché par la télé <span className="text-orange-600">*</span>
            <input value={code} onChange={(e) => setCode(e.target.value.replace(/[^\d\s-]/g, "").slice(0, 8))} inputMode="numeric" placeholder="123 456" className={`${champ} font-mono tracking-widest`} data-testid="file-attente-code" />
          </label>
          <label className="text-xs font-semibold text-slate-700">Nom de l'écran
            <input value={nomNouveau} onChange={(e) => setNomNouveau(e.target.value)} maxLength={60} placeholder="Salle d'attente" className={champ} />
          </label>
          <button type="button" onClick={relier} disabled={enCours || code.replace(/\D/g, "").length !== 6}
                  className="inline-flex items-center justify-center gap-1 rounded-full bg-sawali-blue px-4 py-1.5 text-sm font-semibold text-white disabled:opacity-40"><Link2 className="h-4 w-4" /> Relier</button>
        </div>
        <p className="mt-1 text-xs text-slate-500">Le code reste valable une heure. {donnees.ecrans.length} écran(s) relié(s) sur {donnees.maximum} au plus.</p>
      </div>

      {/* Écrans reliés */}
      <div className="flex items-center gap-2">
        <h3 className="inline-flex items-center gap-1 text-sm font-bold"><MonitorPlay className="h-4 w-4 text-sawali-blue" /> Écrans reliés</h3>
        <button type="button" onClick={() => charger(true)} className="inline-flex items-center gap-1 rounded-full border border-slate-300 px-3 py-1 text-xs"><RefreshCw className="h-3 w-3" /> Actualiser</button>
      </div>
      {donnees.ecrans.length === 0 ? <p className="text-sm text-slate-500">Aucun écran relié pour le moment.</p> : (
        <div className="overflow-x-auto"><table className="w-full text-sm">
          <thead className="bg-slate-50 text-slate-700"><tr>
            <ThTri cle="nom" tri={tri} onTri={basculer}>Écran</ThTri><ThTri cle="client" tri={tri} onTri={basculer}>Tickets de</ThTri>
            <ThTri cle="source" tri={tri} onTri={basculer}>Actualités</ThTri><ThTri cle="liste" tri={tri} onTri={basculer} droite>Liste (s)</ThTri>
            <ThTri cle="actus" tri={tri} onTri={basculer} droite>Actualités (s)</ThTri><ThTri cle="etat" tri={tri} onTri={basculer}>État</ThTri><th className="p-2 text-left">Actions</th>
          </tr></thead>
          <tbody>{lignes.map((e) => (
            <tr key={e.id} onClick={() => setChoisi(e.id)} aria-selected={choisi === e.id} className={`cursor-pointer border-t hover:bg-sky-400/15 ${choisi === e.id ? "ligne-selectionnee" : ""}`} data-testid="file-attente-ligne">
              <td className="p-2 font-semibold text-sawali-blue">{e.nom}{e.actif === false && <span className="ml-1 rounded-full bg-slate-200 px-2 py-0.5 text-xs text-slate-700">⏸ En pause</span>}</td>
              <td className="p-2">{nomClient(e.client_id)}</td>
              <td className="p-2">{e.source === "aucune" ? "—" : <span title={e.adresse}>{e.source === "video" ? "🎞️ Flux vidéo" : "🌐 Page web"}{e.son ? " · 🔊" : " · 🔇"}</span>}</td>
              <td className="p-2 text-right tabular-nums">{e.duree_liste}</td>
              <td className="p-2 text-right tabular-nums">{e.source === "aucune" ? "—" : e.duree_actualites}</td>
              <td className="p-2"><span className={`rounded-full px-2 py-0.5 text-xs font-semibold ${e.en_ligne ? "bg-emerald-100 text-emerald-800" : "bg-slate-200 text-slate-700"}`}>{e.en_ligne ? "● En ligne" : "○ Hors ligne"}</span></td>
              <td className="p-2 whitespace-nowrap">
                <button type="button" onClick={(ev) => { ev.stopPropagation(); ouvrir(e); }} title="Régler cet écran" aria-label={`Régler l'écran ${e.nom}`} className="mr-1 inline-flex h-9 w-9 items-center justify-center rounded-full bg-sawali-blue text-white"><Pencil className="h-4 w-4" /></button>
                <button type="button" onClick={(ev) => { ev.stopPropagation(); retirer(e); }} title="Retirer cet écran" aria-label={`Retirer l'écran ${e.nom}`} className="inline-flex h-9 w-9 items-center justify-center rounded-full bg-red-600 text-white"><Trash2 className="h-4 w-4" /></button>
              </td>
            </tr>
          ))}</tbody>
        </table></div>
      )}

      {/* Fenêtre de réglage d'un écran (règles 11, 15, 16 et 20) */}
      <Dialog open={!!edition} onOpenChange={(o) => { if (!o) setEdition(null); }}>
        <DialogContent className="max-h-[85dvh] max-w-xl overflow-y-auto p-0" data-testid="file-attente-edition">
          {edition && (<>
            <DialogHeader className="bg-[#0E1F3D] px-4 py-3 text-white">
              <DialogTitle className="flex items-center gap-2 text-base"><span className="inline-flex h-8 w-8 items-center justify-center rounded-full bg-sawali-blue"><MonitorPlay className="h-4 w-4" /></span>Régler L'Écran</DialogTitle>
            </DialogHeader>
            <div className="space-y-3 px-4 pb-2">
              <fieldset className="rounded-lg border-l-4 border-sawali-blue bg-slate-50 p-3">
                <legend className="px-1 text-xs font-bold text-sawali-blue">Écran</legend>
                <label className="block text-xs font-semibold text-slate-700">Nom affiché en haut de la télé <span className="text-orange-600">*</span>
                  <input value={edition.nom} onChange={(e) => setEdition({ ...edition, nom: e.target.value })} maxLength={60} className={champ} />
                </label>
                <label className="mt-2 block text-xs font-semibold text-slate-700">Tickets à afficher
                  <select value={edition.client_id || ""} onChange={(e) => setEdition({ ...edition, client_id: e.target.value })} className={champ}>
                    <option value="">SAWALI (tickets de la plateforme)</option>
                    {(donnees.clients || []).map((c) => <option key={c.id} value={c.id}>{c.nom}</option>)}
                    {edition.client_id && !(donnees.clients || []).some((c) => c.id === edition.client_id) && <option value={edition.client_id}>{edition.client_id}</option>}
                  </select>
                  <span className="mt-1 block font-normal text-slate-500">Seuls les tickets du jour de ce client s'affichent.</span>
                </label>
                <label className="mt-2 block text-xs font-semibold text-slate-700">Message du bas de l'écran
                  <input value={edition.message || ""} onChange={(e) => setEdition({ ...edition, message: e.target.value })} maxLength={200} placeholder="Bienvenue. Gardez votre ticket : votre numéro s'affichera ici." className={champ} />
                </label>
                <label className="mt-2 flex items-center gap-2 text-xs font-semibold text-slate-700">
                  <input type="checkbox" checked={edition.actif !== false} onChange={(e) => setEdition({ ...edition, actif: e.target.checked })} /> Écran en service (décoché : la télé affiche « en pause »)
                </label>
              </fieldset>
              <fieldset className="rounded-lg border-l-4 border-orange-400 bg-slate-50 p-3">
                <legend className="px-1 text-xs font-bold text-orange-600">Actualités en alternance</legend>
                <label className="block text-xs font-semibold text-slate-700">Source
                  <select value={edition.source} onChange={(e) => setEdition({ ...edition, source: e.target.value })} className={champ}>
                    {Object.entries(donnees.sources || {}).map(([cle, libelle]) => <option key={cle} value={cle}>{libelle}</option>)}
                  </select>
                </label>
                {edition.source !== "aucune" && (<>
                  <label className="mt-2 block text-xs font-semibold text-slate-700">Adresse <span className="text-orange-600">*</span>
                    <input value={edition.adresse || ""} onChange={(e) => setEdition({ ...edition, adresse: e.target.value.trim() })} maxLength={500} placeholder="https://…" className={`${champ} font-mono text-xs`} />
                    <span className="mt-1 block font-normal text-slate-500">{edition.source === "video" ? "Adresse directe d'un flux (.m3u8) ou d'une vidéo (.mp4), en https." : "Adresse du lecteur intégré d'une chaîne (lien « intégrer »), en https. Certains sites refusent d'être affichés dans une autre page."} N'utilisez qu'une source que vous avez le droit de diffuser en public.</span>
                  </label>
                  <div className="mt-2 grid gap-2 sm:grid-cols-2">
                    <label className="block text-xs font-semibold text-slate-700">Durée de la liste (secondes)
                      <input type="number" min={durees.min} max={durees.max} value={edition.duree_liste} onChange={(e) => setEdition({ ...edition, duree_liste: Number(e.target.value) })} className={`${champ} text-right tabular-nums`} />
                    </label>
                    <label className="block text-xs font-semibold text-slate-700">Durée des actualités (secondes)
                      <input type="number" min={durees.min} max={durees.max} value={edition.duree_actualites} onChange={(e) => setEdition({ ...edition, duree_actualites: Number(e.target.value) })} className={`${champ} text-right tabular-nums`} />
                    </label>
                  </div>
                  <p className="mt-1 text-xs text-slate-500">De {durees.min} à {durees.max} secondes. Un ticket appelé ramène la liste pendant au moins 20 secondes.</p>
                  <label className="mt-2 flex items-center gap-2 text-xs font-semibold text-slate-700">
                    <input type="checkbox" checked={!!edition.son} onChange={(e) => setEdition({ ...edition, son: e.target.checked })} /> Jouer le son des actualités (coupé sinon ; une page web garde son propre réglage)
                  </label>
                </>)}
              </fieldset>
            </div>
            <div className="boutons-distincts sticky bottom-0 flex flex-wrap items-center justify-end gap-2 border-t bg-white px-4 py-3">
              {modifie && <span className="mr-auto text-xs font-semibold text-orange-600">Modifié, non enregistré</span>}
              <button type="button" onClick={() => setEdition(null)} className="inline-flex items-center gap-1 rounded-full border border-slate-300 px-3 py-1.5 text-sm"><X className="h-4 w-4" /> Fermer</button>
              <button type="button" onClick={enregistrer} disabled={!modifie || enCours} className="inline-flex items-center gap-1 rounded-full bg-sawali-blue px-4 py-1.5 text-sm font-semibold text-white disabled:opacity-40"><Save className="h-4 w-4" /> Enregistrer</button>
            </div>
          </>)}
        </DialogContent>
      </Dialog>
    </div>
  );
}
