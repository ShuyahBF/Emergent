/*
  Lot 513 — Parc informatique : onglets « Pannes » et « MTTR » de pages/portal/ParcInformatique.jsx.
  - Pannes : déclaration (portail ; WhatsApp : « PANNE <n° d'inventaire> <description> » à Liluvine, comme GeMAO), prise en charge, rétablissement,
    annulation, création de l'intervention qui traite la panne (« Traiter », reliée à la panne : sa fin remet l'équipement en service).
  - MTTR : temps moyen de rétablissement (du signalement à la remise en service), médiane, délai de prise en charge, MTBF, disponibilité,
    regroupés par catégorie, site, fabricant ou équipement ; export CSV.
  API : /me/parc/incidents…, /me/parc/mttr (backend/routes/parc_incidents.py).
*/
import React, { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { AlertTriangle, CheckCircle2, Download, Hammer, Loader2, MessageCircle, Plus, RefreshCw, Wrench, X, XCircle } from "lucide-react";
import { apiClient } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { FormulaireIntervention, champ, dateHeureFr, erreur, telecharger } from "@/components/ParcInterventions";

// Durée lisible : 95 → « 1 h 35 », 3000 → « 2 j 2 h »
export const dureeLongue = (m) => {
  if (m === null || m === undefined) return "—";
  const n = Math.round(Number(m));
  if (n < 60) return `${n} min`;
  if (n < 1440) return `${Math.floor(n / 60)} h ${String(n % 60).padStart(2, "0")}`;
  return `${Math.floor(n / 1440)} j ${Math.floor((n % 1440) / 60)} h`;
};
const STATUTS = {
  signale: ["Signalée", "bg-rose-100 text-rose-700"],
  pris_en_charge: ["Prise en charge", "bg-amber-100 text-amber-800"],
  retabli: ["Rétablie", "bg-emerald-100 text-emerald-700"],
  annule: ["Annulée", "bg-slate-200 text-slate-600"],
};
const CANAUX = { portail: "Portail", whatsapp: "WhatsApp", webhook: "Webhook", telephone: "Téléphone", manuel: "Saisie manuelle" };

// Formulaire (fenêtre modale, règle 11) : déclarer une panne
function FormulairePanne({ equipements, compteClientId, admin, onClose, onFait }) {
  const [f, setF] = useState({ equipement_id: "", description: "", urgence: "normale", canal: "portail", signale_le: "" });
  const [occupe, setOccupe] = useState(false);
  const enregistrer = async () => {
    if (!f.equipement_id) { toast.error("Choisissez l'équipement en panne"); return; }
    setOccupe(true);
    try {
      const r = await apiClient.post("/me/parc/incidents", { ...f, signale_le: f.signale_le ? new Date(f.signale_le).toISOString() : null, compte_client_id: compteClientId || undefined });
      toast.success(`Panne ${r.data.numero} enregistrée`);
      onFait();
    } catch (e) { toast.error(erreur(e, "Déclaration impossible")); }
    setOccupe(false);
  };
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-3" onClick={onClose}>
      <div className="max-h-[85dvh] w-full max-w-xl overflow-y-auto rounded-xl bg-white p-4 shadow-xl" onClick={(e) => e.stopPropagation()} data-testid="parc-panne-form">
        <div className="mb-3 flex items-center gap-2">
          <AlertTriangle className="h-5 w-5 text-rose-600" /><h2 className="text-lg font-semibold">Déclarer une panne</h2>
          <button type="button" className="ml-auto rounded-full p-1 hover:bg-slate-100" onClick={onClose} aria-label="Fermer" title="Fermer"><X className="h-5 w-5" /></button>
        </div>
        <div className="space-y-3 text-sm">
          <label className="block"><span className="font-medium">Équipement en panne</span>
            <select className={champ} value={f.equipement_id} onChange={(e) => setF({ ...f, equipement_id: e.target.value })} data-testid="parc-panne-equipement">
              <option value="">— Choisir —</option>
              {equipements.filter((e) => e.etat !== "reforme").map((e) => <option key={e.id} value={e.id}>{e.numero_inventaire} · {[e.categorie, e.fabricant, e.modele].filter(Boolean).join(" ")}{e.site ? ` · ${e.site}` : ""}</option>)}
            </select></label>
          <label className="block"><span className="font-medium">Ce qui ne va pas</span>
            <textarea className={champ} rows={3} maxLength={2000} value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} placeholder="Ex. : l'imprimante ne démarre plus" data-testid="parc-panne-description" /></label>
          <div className="grid gap-3 sm:grid-cols-2">
            <label className="block"><span className="font-medium">Urgence</span>
              <select className={champ} value={f.urgence} onChange={(e) => setF({ ...f, urgence: e.target.value })}><option value="normale">Normale</option><option value="haute">Haute (bloque le travail)</option></select></label>
            {admin && <label className="block"><span className="font-medium">Canal</span>
              <select className={champ} value={f.canal} onChange={(e) => setF({ ...f, canal: e.target.value })}>{Object.entries(CANAUX).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></label>}
          </div>
          {admin && <label className="block"><span className="font-medium">Signalée le (si la panne date d'avant, facultatif)</span>
            <input type="datetime-local" className={champ} value={f.signale_le} onChange={(e) => setF({ ...f, signale_le: e.target.value })} /></label>}
        </div>
        <div className="mt-4 flex justify-end gap-2">
          <Button variant="outline" onClick={onClose} title="Fermer sans enregistrer"><X className="mr-1 h-4 w-4" /> Annuler</Button>
          <Button onClick={enregistrer} disabled={occupe} data-testid="parc-panne-enregistrer">{occupe ? <Loader2 className="mr-1 h-4 w-4 animate-spin" /> : <Plus className="mr-1 h-4 w-4" />} Enregistrer la panne</Button>
        </div>
      </div>
    </div>
  );
}

function Pannes({ compteClientId, equipements, admin, onChange }) {
  const [donnees, setDonnees] = useState(null);
  const [statut, setStatut] = useState("ouvertes");
  const [q, setQ] = useState("");
  const [nouvelle, setNouvelle] = useState(false);
  const [traiter, setTraiter] = useState(null);          // panne dont on crée l'intervention
  const charger = useCallback(async () => {
    try {
      const r = await apiClient.get("/me/parc/incidents", { params: { statut, q: q || undefined, compte_client_id: compteClientId || undefined } });
      setDonnees(r.data);
    } catch (e) { toast.error(erreur(e, "Pannes indisponibles")); }
  }, [statut, q, compteClientId]);
  useEffect(() => { const t = setTimeout(charger, 250); return () => clearTimeout(t); }, [charger]);
  const agir = async (p, action, corps = {}) => {
    try { await apiClient.post(`/me/parc/incidents/${p.id}/${action}`, corps); await charger(); onChange?.(); toast.success("Panne mise à jour"); }
    catch (e) { toast.error(erreur(e, "Action impossible")); }
  };
  const c = donnees?.compte || {};
  const ouvertes = (c.signale || 0) + (c.pris_en_charge || 0);
  return (
    <div className="space-y-3">
      <div className="rounded-lg border border-sky-200 bg-sky-50 p-3 text-xs text-sky-900">
        <MessageCircle className="mr-1 inline h-4 w-4" /> Vos utilisateurs peuvent aussi déclarer une panne par WhatsApp en écrivant à Liluvine :
        <b> PANNE &lt;n° d'inventaire&gt; &lt;ce qui ne va pas&gt;</b> (ex. « PANNE PARC-PHL-0007 l'imprimante ne démarre plus »). Le numéro doit être celui d'un compte ou du responsable du client.
      </div>
      <div className="flex flex-wrap items-center gap-2">
        {[["ouvertes", `Ouvertes (${ouvertes})`], ["retabli", `Rétablies (${c.retabli || 0})`], ["annule", `Annulées (${c.annule || 0})`], ["", "Toutes"]].map(([k, l]) => (
          <button key={k || "toutes"} type="button" onClick={() => setStatut(k)} className={`rounded-full px-3 py-1 text-xs ring-1 ${statut === k ? "bg-slate-800 text-white ring-slate-800" : "bg-white ring-slate-300"}`}>{l}</button>
        ))}
        <input className={`${champ} ml-auto w-full sm:w-64`} placeholder="Numéro, équipement, description…" value={q} onChange={(e) => setQ(e.target.value)} />
        <Button size="sm" variant="outline" onClick={charger} title="Actualiser la liste" aria-label="Actualiser"><RefreshCw className="h-4 w-4" /></Button>
        <Button size="sm" onClick={() => setNouvelle(true)} data-testid="parc-panne-nouvelle"><Plus className="mr-1 h-4 w-4" /> Déclarer une panne</Button>
      </div>
      <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
        <table className="w-full text-sm">
          <thead className="bg-slate-50 text-left text-xs uppercase text-slate-500">
            <tr><th className="p-2">N°</th><th className="p-2">Équipement</th><th className="p-2">Panne</th><th className="p-2">Signalée</th><th className="p-2">Canal</th><th className="p-2">Statut</th><th className="p-2 text-right">Durée</th><th className="p-2">Actions</th></tr>
          </thead>
          <tbody>
            {(donnees?.pannes || []).map((p) => (
              <tr key={p.id} className="border-t align-top" data-testid={`parc-panne-${p.numero}`}>
                <td className="p-2 font-mono text-xs">{p.numero}{p.urgence === "haute" && <span className="ml-1 rounded bg-rose-100 px-1 text-[10px] text-rose-700">urgent</span>}</td>
                <td className="p-2"><b>{p.equipement.numero_inventaire}</b><div className="text-xs text-slate-500">{[p.equipement.categorie, p.equipement.fabricant, p.equipement.modele].filter(Boolean).join(" ")}{p.client_nom ? ` · ${p.client_nom}` : ""}</div></td>
                <td className="max-w-xs p-2">{p.description}<div className="text-xs text-slate-500">par {p.signale_par?.nom || (p.signale_par?.telephone ? `+${p.signale_par.telephone}` : "—")}</div></td>
                <td className="whitespace-nowrap p-2">{dateHeureFr(p.signale_le)}</td>
                <td className="p-2 text-xs">{CANAUX[p.canal] || p.canal}</td>
                <td className="p-2"><span className={`rounded-full px-2 py-0.5 text-xs ${STATUTS[p.statut]?.[1]}`}>{STATUTS[p.statut]?.[0] || p.statut}</span></td>
                <td className="whitespace-nowrap p-2 text-right tabular-nums">{dureeLongue(p.duree_min)}{p.statut === "pris_en_charge" || p.statut === "signale" ? <div className="text-xs text-rose-600">en cours</div> : null}</td>
                <td className="p-2">
                  {(p.statut === "signale" || p.statut === "pris_en_charge") && (
                    <div className="flex flex-wrap gap-1">
                      {p.statut === "signale" && <Button size="sm" variant="outline" onClick={() => agir(p, "prendre")} title="Prendre la panne en charge" aria-label="Prendre en charge"><Hammer className="h-4 w-4" /></Button>}
                      <Button size="sm" variant="outline" onClick={() => setTraiter(p)} title="Créer l'intervention qui traite cette panne" aria-label="Traiter (créer l'intervention)"><Wrench className="h-4 w-4" /></Button>
                      <Button size="sm" variant="outline" className="text-emerald-700" onClick={() => agir(p, "retablir")} title="L'équipement est rétabli (remis en service)" aria-label="Rétablir"><CheckCircle2 className="h-4 w-4" /></Button>
                      <Button size="sm" variant="outline" className="text-slate-500" onClick={() => window.confirm("Annuler cette panne ?") && agir(p, "annuler")} title="Annuler la panne (déclarée par erreur)" aria-label="Annuler"><XCircle className="h-4 w-4" /></Button>
                    </div>
                  )}
                </td>
              </tr>
            ))}
            {donnees && !donnees.pannes.length && <tr><td colSpan={8} className="p-6 text-center text-slate-500">Aucune panne {statut === "ouvertes" ? "ouverte" : "dans cette liste"}.</td></tr>}
          </tbody>
        </table>
      </div>
      {nouvelle && <FormulairePanne equipements={equipements} compteClientId={compteClientId} admin={admin} onClose={() => setNouvelle(false)} onFait={() => { setNouvelle(false); charger(); onChange?.(); }} />}
      {traiter && (
        <FormulaireIntervention equipements={equipements} compteClientId={compteClientId} equipementsInitiaux={[traiter.equipement_id]} incidentId={traiter.id}
          problemeInitial={traiter.description} onClose={() => setTraiter(null)} onEnregistre={() => { charger(); onChange?.(); }} />
      )}
    </div>
  );
}

function Mttr({ compteClientId }) {
  const [jours, setJours] = useState(90);
  const [groupe, setGroupe] = useState("categorie");
  const [stats, setStats] = useState(null);
  const charger = useCallback(async () => {
    try { setStats((await apiClient.get("/me/parc/mttr", { params: { jours, groupe, compte_client_id: compteClientId || undefined } })).data); }
    catch (e) { toast.error(erreur(e, "Indicateurs indisponibles")); }
  }, [jours, groupe, compteClientId]);
  useEffect(() => { charger(); }, [charger]);
  const g = stats?.global;
  const cartes = g ? [
    ["MTTR", dureeLongue(g.mttr_min), "Temps moyen de rétablissement : du signalement à la remise en service", "text-indigo-700"],
    ["Médiane", dureeLongue(g.mttr_median_min), "La moitié des pannes sont rétablies plus vite", "text-indigo-700"],
    ["Prise en charge", dureeLongue(g.mtta_min), "Délai moyen entre le signalement et la prise en charge (MTTA)", "text-amber-700"],
    ["MTBF", dureeLongue(g.mtbf_min), "Temps moyen entre deux pannes d'un équipement", "text-emerald-700"],
    ["Disponibilité", g.disponibilite_pct === null ? "—" : `${String(g.disponibilite_pct).replace(".", ",")} %`, "Part du temps où les équipements ont fonctionné", "text-emerald-700"],
    ["Pannes", `${g.nb_pannes}`, `${g.nb_retablis} rétablie(s), ${g.en_cours} en cours`, "text-rose-700"],
  ] : [];
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <label className="text-xs text-slate-600">Période
          <select className={`${champ} ml-1 inline-block w-auto`} value={jours} onChange={(e) => setJours(Number(e.target.value))} data-testid="parc-mttr-jours">
            {[[30, "30 jours"], [90, "90 jours"], [180, "6 mois"], [365, "1 an"]].map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></label>
        <label className="text-xs text-slate-600">Regrouper par
          <select className={`${champ} ml-1 inline-block w-auto`} value={groupe} onChange={(e) => setGroupe(e.target.value)} data-testid="parc-mttr-groupe">
            {[["categorie", "Catégorie"], ["site", "Site"], ["fabricant", "Fabricant"], ["equipement", "Équipement"]].map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></label>
        <Button size="sm" variant="outline" onClick={charger} title="Actualiser" aria-label="Actualiser"><RefreshCw className="h-4 w-4" /></Button>
        <Button size="sm" variant="outline" className="ml-auto" onClick={() => telecharger("/me/parc/mttr/export.csv", `mttr-${groupe}-${jours}j.csv`, { jours, groupe, compte_client_id: compteClientId || undefined })}><Download className="mr-1 h-4 w-4" /> Export CSV</Button>
      </div>
      <div className="grid gap-2 sm:grid-cols-3 lg:grid-cols-6">
        {cartes.map(([t, v, aide, cls]) => (
          <div key={t} className="rounded-lg border border-slate-200 bg-white p-3" title={aide}>
            <div className="text-xs text-slate-500">{t}</div><div className={`text-xl font-bold tabular-nums ${cls}`}>{v}</div><div className="text-[11px] leading-tight text-slate-400">{aide}</div>
          </div>))}
      </div>
      <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
        <table className="w-full text-sm">
          <thead className="bg-slate-50 text-left text-xs uppercase text-slate-500">
            <tr><th className="p-2">{{ categorie: "Catégorie", site: "Site", fabricant: "Fabricant", equipement: "Équipement" }[groupe]}</th><th className="p-2 text-right">Équip.</th><th className="p-2 text-right">Pannes</th><th className="p-2 text-right">En cours</th>
              <th className="p-2 text-right">MTTR</th><th className="p-2 text-right">Médiane</th><th className="p-2 text-right">Prise en charge</th><th className="p-2 text-right">MTBF</th><th className="p-2 text-right">Arrêt total</th><th className="p-2 text-right">Dispo.</th></tr>
          </thead>
          <tbody>
            {(stats?.groupes || []).map((x) => (
              <tr key={x.cle} className="border-t">
                <td className="p-2">{x.libelle}</td><td className="p-2 text-right tabular-nums">{x.nb_equipements}</td><td className="p-2 text-right tabular-nums font-semibold">{x.nb_pannes}</td>
                <td className={`p-2 text-right tabular-nums ${x.en_cours ? "font-semibold text-rose-600" : ""}`}>{x.en_cours}</td>
                <td className="p-2 text-right tabular-nums font-semibold text-indigo-700">{dureeLongue(x.mttr_min)}</td><td className="p-2 text-right tabular-nums">{dureeLongue(x.mttr_median_min)}</td>
                <td className="p-2 text-right tabular-nums">{dureeLongue(x.mtta_min)}</td><td className="p-2 text-right tabular-nums">{dureeLongue(x.mtbf_min)}</td>
                <td className="p-2 text-right tabular-nums">{dureeLongue(x.arret_min)}</td>
                <td className="p-2 text-right tabular-nums">{x.disponibilite_pct === null ? "—" : `${String(x.disponibilite_pct).replace(".", ",")} %`}</td>
              </tr>))}
            {stats && !stats.groupes.length && <tr><td colSpan={10} className="p-6 text-center text-slate-500">Aucun équipement dans ce périmètre.</td></tr>}
          </tbody>
        </table>
      </div>
      <p className="text-xs text-slate-500">Le MTTR ne compte que les pannes rétablies ; une panne encore ouverte compte dans le temps d'arrêt et la disponibilité. Un poste seul tombe rarement en panne : regroupez par catégorie, site ou fabricant pour un MTTR fiable.</p>
    </div>
  );
}

export default function ParcPannes({ vue, compteClientId, equipements, admin, onChange }) {
  return vue === "mttr" ? <Mttr compteClientId={compteClientId} /> : <Pannes compteClientId={compteClientId} equipements={equipements} admin={admin} onChange={onChange} />;
}
