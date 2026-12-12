// ConcentrationBas.jsx — lot 555 : mode « Concentration » dans la barre latérale (juste avant le bouton Réglages).
// Un clic sur le pictogramme ouvre un petit panneau : on choisit le texte de réponse de Liluvine, la durée (un nombre d'heures OU une date de fin)
// et la portée (mon compte / général), puis « Activer maintenant ». Liluvine répond alors avec ce texte à tout contact, du moment de l'activation
// jusqu'à la fin. C'est une consigne ordinaire (visible dans l'écran Consignes, arrêtable) : rien de caché.
// Réservé à l'administrateur et au superviseur autorisé (le serveur refuse les autres).
import React, { useCallback, useEffect, useState } from "react";
import { Focus, Play, Square } from "lucide-react";
import { toast } from "sonner";
import { apiClient } from "@/lib/api";

// État de la concentration (lue au chargement, toutes les 60 s et quand les consignes changent)
export function useConcentration(actif) {
  const [etat, setEtat] = useState(null);
  const lire = useCallback(async () => {
    try { const r = await apiClient.get("/admin/liluvine-concentration"); setEtat(r.data); } catch { setEtat(null); }
  }, []);
  useEffect(() => {
    if (!actif) return undefined;
    lire();
    const t = setInterval(lire, 60000);
    window.addEventListener("sawali:consignes-vu", lire);
    return () => { clearInterval(t); window.removeEventListener("sawali:consignes-vu", lire); };
  }, [actif, lire]);
  return { etat, relire: lire };
}

// Le pictogramme (vert qui pulse quand la concentration est active)
export function BoutonConcentration({ actif, ouvert, onClick }) {
  return (
    <button type="button" onClick={onClick} aria-expanded={ouvert} data-testid="bouton-concentration"
      aria-label={actif ? "Concentration active : ouvrir" : "Activer le mode Concentration"}
      title={actif ? "Concentration ACTIVE : Liluvine répond à votre place" : "Concentration : Liluvine répond avec votre texte, pour une durée choisie"}
      className={`inline-flex items-center justify-center h-5 w-5 rounded transition-colors ${actif ? "bg-emerald-500/30 text-emerald-200 animate-pulse" : ouvert ? "bg-sawali-blue text-white" : "text-slate-300 hover:bg-white/10 hover:text-white"}`}>
      <Focus className="h-3.5 w-3.5" />
    </button>
  );
}

const fr = (iso) => { const s = String(iso || ""); return s.length >= 16 ? `${s.slice(8, 10)}/${s.slice(5, 7)} ${s.slice(11, 16)}` : ""; };

// Le panneau déplié sous la rangée de boutons
export function PanneauConcentration({ etat, relire }) {
  const [texte, setTexte] = useState("");
  const [mode, setMode] = useState("heures");          // « heures » ou « fin »
  const [heures, setHeures] = useState(2);
  const [fin, setFin] = useState("");
  const [portee, setPortee] = useState("compte");
  const [occupe, setOccupe] = useState(false);
  useEffect(() => { if (etat && !texte) setTexte(etat.texte_defaut || ""); }, [etat]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!etat) return <p className="text-[11px] text-slate-400">Lecture de l'état…</p>;

  const activer = async () => {
    setOccupe(true); toast("Activation de la concentration en cours…");
    try {
      await apiClient.post("/admin/liluvine-concentration", { texte_reponse: texte, heures: mode === "heures" ? Number(heures) : null, fin: mode === "fin" ? fin : "", portee });
      toast.success("Concentration activée : Liluvine répond avec votre texte."); window.dispatchEvent(new Event("sawali:consignes-vu")); await relire();
    } catch (e) { toast.error(e?.response?.data?.detail || "Activation impossible"); } finally { setOccupe(false); }
  };
  const arreter = async () => {
    setOccupe(true); toast("Arrêt de la concentration en cours…");
    try { await apiClient.post(`/admin/liluvine-consignes/${etat.active.id}/arreter`); toast.success("Concentration arrêtée : Liluvine reprend son fonctionnement normal."); window.dispatchEvent(new Event("sawali:consignes-vu")); await relire(); }
    catch (e) { toast.error(e?.response?.data?.detail || "Arrêt impossible"); } finally { setOccupe(false); }
  };

  const c = etat.active;
  if (c) {
    return (
      <div className="space-y-1.5" data-testid="panneau-concentration">
        <p className="text-[11px] font-semibold text-emerald-300 inline-flex items-center gap-1"><Focus className="h-3.5 w-3.5" /> Concentration active</p>
        <p className="text-[11px] text-slate-300">Jusqu'au <b>{fr(c.fin)}</b> · {c.tenants?.length ? "mon compte" : "général"}</p>
        <p className="text-[11px] text-slate-400 italic line-clamp-3">« {c.texte_reponse || c.resume} »</p>
        <button type="button" onClick={arreter} disabled={occupe} data-testid="concentration-arreter"
          className="w-full inline-flex items-center justify-center gap-1 rounded bg-rose-500/20 px-2 py-1 text-[11px] font-semibold text-rose-200 ring-1 ring-rose-400/40 hover:bg-rose-500/30 disabled:opacity-50"><Square className="h-3 w-3" /> Arrêter la concentration</button>
      </div>
    );
  }
  const champ = "w-full rounded bg-white/10 px-1.5 py-1 text-[11px] text-white ring-1 ring-white/15 placeholder:text-slate-500 [color-scheme:dark]";   // lot 556 : [color-scheme:dark] = liste déroulante sombre, texte lisible
  return (
    <div className="space-y-1.5" data-testid="panneau-concentration">
      <p className="text-[11px] font-semibold text-slate-200 inline-flex items-center gap-1"><Focus className="h-3.5 w-3.5" /> Mode Concentration</p>
      <label className="block text-[10px] text-slate-400">Réponse de Liluvine
        <textarea value={texte} onChange={(e) => setTexte(e.target.value)} rows={3} maxLength={600} className={`${champ} mt-0.5`} data-testid="concentration-texte" /></label>
      <div className="flex gap-1 text-[10px]">
        <label className="inline-flex items-center gap-1 text-slate-300"><input type="radio" checked={mode === "heures"} onChange={() => setMode("heures")} /> Pendant</label>
        <label className="inline-flex items-center gap-1 text-slate-300"><input type="radio" checked={mode === "fin"} onChange={() => setMode("fin")} /> Jusqu'au</label>
      </div>
      {mode === "heures"
        ? <label className="block text-[10px] text-slate-400">Nombre d'heures (1 à {etat.heures_max})<input type="number" min={1} max={etat.heures_max} value={heures} onChange={(e) => setHeures(e.target.value)} className={`${champ} mt-0.5`} data-testid="concentration-heures" /></label>
        : <label className="block text-[10px] text-slate-400">Date et heure de fin<input type="datetime-local" value={fin} onChange={(e) => setFin(e.target.value)} className={`${champ} mt-0.5`} data-testid="concentration-fin" /></label>}
      <label className="block text-[10px] text-slate-400">Portée
        <select value={portee} onChange={(e) => setPortee(e.target.value)} className={`${champ} mt-0.5`} data-testid="concentration-portee">
          <option value="compte" className="bg-slate-800 text-white">Mon compte</option><option value="general" className="bg-slate-800 text-white">Général (tous les clients)</option></select></label>
      <button type="button" onClick={activer} disabled={occupe || texte.trim().length < 5} data-testid="concentration-activer"
        className="w-full inline-flex items-center justify-center gap-1 rounded bg-emerald-500/25 px-2 py-1 text-[11px] font-semibold text-emerald-100 ring-1 ring-emerald-400/40 hover:bg-emerald-500/35 disabled:opacity-50"><Play className="h-3 w-3" /> Activer maintenant</button>
    </div>
  );
}
