// ============================================================================
// ZonesPartageesBloc.jsx — Lot 503 : « Zones au choix des super-administrateurs (liste partagée) ».
// Une SEULE liste dans SAWALI, proposée au lancement de Loois Mobile sur TOUS les téléphones au profil « Super-administrateur »
// (en plus de leur zone de lancement). Chaque ligne : application (Biolog, Aizenta, eKol), base, code client ; la zone se déduit.
// Doublons : une ligne identique sur les 3 colonnes est signalée « répétée » et ignorée à l'enregistrement ; une même zone avec une
// AUTRE base est un conflit signalé en rouge (enregistrement bloqué tant qu'il reste). Modification réservée au super-administrateur.
// Backend : GET / PUT /api/admin/android-zones-partagees.
// ============================================================================
import React, { useEffect, useMemo, useState } from "react";
import { Plus, RefreshCw, Save, X } from "lucide-react";
import { toast } from "sonner";
import { apiClient } from "@/lib/api";

// Zone déduite de l'application et du code client (même règle que le serveur, appareils_android.zone_depuis)
export const zoneDe = (applications, app, code) => {
  const a = applications.find((x) => x.cle === app);
  if (!a) return "";
  if (a.cle === "ekol") return "ekol";
  return code ? `${a.prefixe}${code.toUpperCase()}` : "";
};
const appDe = (zone) => (zone === "ekol" ? "ekol" : (zone || "").startsWith("docx=") ? "biolog" : (zone || "").startsWith("doc=") ? "aizenta" : "");

/** État de chaque ligne : « repetee » (identique à une ligne précédente) ou « conflit » (même zone, autre base), avec le numéro de la ligne d'origine. */
export function analyserLignes(applications, lignes) {
  const vues = {};
  return lignes.map((l, i) => {
    const zone = zoneDe(applications, l.application, l.client_code);
    if (!zone) return { zone, etat: "" };
    const d = vues[zone];
    if (d === undefined) { vues[zone] = i; return { zone, etat: "" }; }
    const o = lignes[d];
    const memeBase = (o.base || "").trim() === (l.base || "").trim() && (o.client_code || "").toUpperCase() === (l.client_code || "").toUpperCase();
    return { zone, etat: memeBase ? "repetee" : "conflit", ligne: d + 1 };
  });
}

export default function ZonesPartageesBloc() {
  const [donnees, setDonnees] = useState(null);          // { zones, enregistree, maximum, applications, peut_modifier }
  const [lignes, setLignes] = useState([]);
  const [enCours, setEnCours] = useState(false);

  const charger = async (avecToast) => {
    if (avecToast) toast("Lecture de la liste partagée en cours…");
    try {
      const r = await apiClient.get("/admin/android-zones-partagees");
      setDonnees(r.data);
      setLignes((r.data.zones || []).map((z) => ({ application: appDe(z.zone), base: z.base, client_code: z.client_code })));
      if (avecToast) toast.success(`${(r.data.zones || []).length} zone(s) dans la liste partagée.`);
    } catch (e) { setDonnees({ zones: [], applications: [], peut_modifier: false }); if (avecToast) toast.error(e?.response?.data?.detail || "Lecture impossible"); }
  };
  useEffect(() => { charger(false); }, []);

  const applications = donnees?.applications || [];
  const analyse = useMemo(() => analyserLignes(applications, lignes), [applications, lignes]);
  const conflits = analyse.filter((a) => a.etat === "conflit").length;
  const peut = !!donnees?.peut_modifier;
  const maj = (i, champ, v) => setLignes((ls) => ls.map((l, j) => (j !== i ? l : { ...l, [champ]: champ === "client_code" ? v.toUpperCase() : v })));

  const enregistrer = async () => {
    setEnCours(true); toast("Enregistrement de la liste partagée…");
    try {
      // Lignes sans application et lignes répétées : non envoyées
      const zones = lignes.filter((l, i) => l.application && analyse[i].etat !== "repetee");
      const r = await apiClient.put("/admin/android-zones-partagees", { zones });
      toast.success(`Liste partagée enregistrée : ${r.data.zones.length} zone(s).`); await charger(false);
    } catch (e) { toast.error(e?.response?.data?.detail || "Enregistrement impossible"); }
    finally { setEnCours(false); }
  };

  if (!donnees) return <p className="text-sm text-slate-500">Chargement de la liste partagée…</p>;
  return (
    <details className="rounded-lg border border-slate-200 p-3" data-testid="zones-partagees" open>
      <summary className="cursor-pointer font-semibold text-slate-700">Zones au choix des super-administrateurs (liste partagée) — {lignes.length} zone(s)</summary>
      <p className="mt-2 text-xs text-slate-600">Proposées au lancement de Loois Mobile sur <b>tous</b> les téléphones au profil « Super-administrateur », en plus de leur zone de lancement.
        La zone se déduit de l'application et du code client. Une ligne répétée à l'identique est ignorée ; une même zone avec une autre base est refusée.</p>
      {!donnees.enregistree && lignes.length > 0 && <p className="mt-1 text-xs font-semibold text-amber-800">Liste reprise des fiches des téléphones : vérifiez-la puis enregistrez-la.</p>}
      {!peut && <p className="mt-1 text-xs font-semibold text-amber-800">Lecture seule : seul le super-administrateur SAWALI modifie cette liste.</p>}
      <fieldset disabled={!peut} className="mt-2 space-y-1">
        {lignes.map((l, i) => (
          <div key={i}>
            <div className="grid grid-cols-[1.5rem_minmax(0,1fr)_minmax(0,1fr)_5rem_auto] items-center gap-1">
              <span className="text-right text-xs tabular-nums text-slate-500">{i + 1}</span>
              <select value={l.application || ""} onChange={(e) => maj(i, "application", e.target.value)} aria-label={`Application, ligne ${i + 1}`} className="w-full min-w-0 rounded-lg border border-slate-300 bg-white px-2 py-1.5 text-sm" data-testid={`zone-partagee-app-${i}`}>
                <option value="">— Application —</option>
                {applications.map((a) => <option key={a.cle} value={a.cle}>{a.libelle}</option>)}</select>
              <input value={l.base || ""} onChange={(e) => maj(i, "base", e.target.value)} placeholder="myAizenta-AMY" aria-label={`Base de données, ligne ${i + 1}`} className="w-full min-w-0 rounded-lg border border-slate-300 px-2 py-1.5 text-sm" />
              <input value={l.client_code || ""} onChange={(e) => maj(i, "client_code", e.target.value)} placeholder="AMY" aria-label={`Code client, ligne ${i + 1}`} className="w-full min-w-0 rounded-lg border border-slate-300 px-2 py-1.5 text-sm" />
              <button type="button" onClick={() => setLignes((ls) => ls.filter((_, j) => j !== i))} title="Retirer cette zone" aria-label={`Retirer la ligne ${i + 1}`}
                className="inline-flex items-center justify-center rounded-full border border-slate-300 px-2 py-1.5 text-slate-600"><X className="h-4 w-4" /></button>
            </div>
            <p className={`ml-7 text-[11px] ${analyse[i].etat === "conflit" ? "font-semibold text-red-700" : analyse[i].etat === "repetee" ? "text-amber-700" : "text-slate-500"}`} data-testid={`zone-partagee-etat-${i}`}>
              {analyse[i].zone ? `Zone /${analyse[i].zone}` : "Zone : choisissez l'application et le code client"}
              {analyse[i].etat === "repetee" && ` · répète la ligne ${analyse[i].ligne} : ignorée à l'enregistrement`}
              {analyse[i].etat === "conflit" && ` · conflit avec la ligne ${analyse[i].ligne} (même zone, autre base) : gardez une seule ligne`}</p>
          </div>))}
        <div className="flex flex-wrap items-center gap-2 pt-1 boutons-distincts">
          <button type="button" onClick={() => setLignes((ls) => [...ls, { application: "", base: "", client_code: "" }])} disabled={lignes.length >= (donnees.maximum || 50)}
            className="inline-flex items-center gap-1 rounded-full border border-slate-300 px-3 py-1 text-xs font-semibold" data-testid="zones-partagees-ajouter"><Plus className="h-3.5 w-3.5" /> Ajouter une zone</button>
          <button type="button" onClick={enregistrer} disabled={enCours || conflits > 0} data-testid="zones-partagees-enregistrer"
            title={conflits > 0 ? "Corrigez d'abord les conflits signalés en rouge" : "Enregistrer la liste partagée"}
            className="inline-flex items-center gap-1 rounded-full bg-sky-700 px-3 py-1 text-xs font-semibold text-white disabled:opacity-50"><Save className="h-3.5 w-3.5" /> Enregistrer la liste</button>
          <button type="button" onClick={() => charger(true)} className="inline-flex items-center gap-1 rounded-full border border-slate-300 px-3 py-1 text-xs font-semibold"><RefreshCw className="h-3.5 w-3.5" /> Actualiser</button>
          {conflits > 0 && <span className="text-xs font-semibold text-red-700">{conflits} conflit(s) à corriger</span>}
        </div>
      </fieldset>
    </details>
  );
}
