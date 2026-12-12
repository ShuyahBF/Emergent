// ConcentrationBas.jsx — lot 555 : mode « Concentration » dans la barre latérale (juste avant le bouton Réglages).
// Un clic sur le pictogramme ouvre un petit panneau : on choisit le texte de réponse de Liluvine, la durée (un nombre d'heures OU une date de fin)
// et la portée (mon compte / général / sélection de clients), puis « Activer maintenant ». Liluvine répond alors avec ce texte à tout contact, du moment de l'activation
// jusqu'à la fin. C'est une consigne ordinaire (visible dans l'écran Consignes, arrêtable) : rien de caché.
// Réservé à l'administrateur et au superviseur autorisé (le serveur refuse les autres).
import React, { useCallback, useEffect, useState } from "react";
import { Focus, FolderOpen, Play, Save, Sparkles, Square, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { apiClient } from "@/lib/api";
import { ListeClients, useClientsTenants } from "@/components/ListeClientsMulti";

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
  const [clientsChoisis, setClientsChoisis] = useState([]);   // lot 560 : clients cochés quand la portée est « clients »
  const clients = useClientsTenants(!!etat?.est_admin);
  const [occupe, setOccupe] = useState(false);
  const [messages, setMessages] = useState(null);      // lot 557 : messages enregistrés (null = pas encore lus, on prend ceux de l'état)
  const [choix, setChoix] = useState("");              // message enregistré sélectionné dans la liste
  useEffect(() => { if (etat && !texte) setTexte(etat.texte_defaut || ""); }, [etat]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!etat) return <p className="text-[11px] text-slate-400">Lecture de l'état…</p>;

  const activer = async () => {
    setOccupe(true); toast("Activation de la concentration en cours…");
    try {
      await apiClient.post("/admin/liluvine-concentration", { texte_reponse: texte, heures: mode === "heures" ? Number(heures) : null, fin: mode === "fin" ? fin : "", portee, tenants: portee === "clients" ? clientsChoisis : [] });
      toast.success("Concentration activée : Liluvine répond avec votre texte."); window.dispatchEvent(new Event("sawali:consignes-vu")); await relire();
    } catch (e) { toast.error(e?.response?.data?.detail || "Activation impossible"); } finally { setOccupe(false); }
  };
  const arreter = async () => {
    setOccupe(true); toast("Arrêt de la concentration en cours…");
    try { await apiClient.post(`/admin/liluvine-consignes/${etat.active.id}/arreter`); toast.success("Concentration arrêtée : Liluvine reprend son fonctionnement normal."); window.dispatchEvent(new Event("sawali:consignes-vu")); await relire(); }
    catch (e) { toast.error(e?.response?.data?.detail || "Arrêt impossible"); } finally { setOccupe(false); }
  };

  const liste = messages || etat.messages || [];
  const dejaEnregistre = liste.some((m) => m.texte.trim().toLowerCase() === texte.trim().toLowerCase());
  const modifie = texte.trim().length >= 5 && !dejaEnregistre;           // « modifié, non enregistré »
  // Enregistrer le message tel qu'il est écrit (actif seulement s'il est nouveau ou modifié)
  const enregistrer = async () => {
    setOccupe(true); toast("Enregistrement du message en cours…");
    try { const r = await apiClient.post("/admin/liluvine-concentration/messages", { texte }); setMessages(r.data.messages); setChoix(r.data.message.id); toast.success("Message enregistré : vous pourrez le recharger."); }
    catch (e) { toast.error(e?.response?.data?.detail || "Enregistrement impossible"); } finally { setOccupe(false); }
  };
  // Charger un message déjà enregistré dans le champ
  const charger = (id) => { setChoix(id); const m = liste.find((x) => x.id === id); if (m) { setTexte(m.texte); toast.success("Message chargé."); } };
  const supprimer = async () => {
    if (!choix) return; setOccupe(true); toast("Suppression du message en cours…");
    try { const r = await apiClient.delete(`/admin/liluvine-concentration/messages/${choix}`); setMessages(r.data.messages); setChoix(""); toast.success("Message supprimé de la liste."); }
    catch (e) { toast.error(e?.response?.data?.detail || "Suppression impossible"); } finally { setOccupe(false); }
  };
  // Faire rédiger (ou améliorer) le texte par l'IA : il reste dans le champ, rien n'est enregistré ni activé
  const generer = async () => {
    setOccupe(true); toast("Rédaction par l'IA en cours…");
    try {
      const r = await apiClient.post("/admin/liluvine-concentration/generer", { brouillon: texte, heures: mode === "heures" ? Number(heures) : null });
      setTexte(r.data.texte || texte);
      if (r.data.ia) toast.success("Texte proposé par l'IA : relisez-le, puis enregistrez ou activez."); else toast.error("IA indisponible : texte conservé tel quel.");
    } catch (e) { toast.error(e?.response?.data?.detail || "Rédaction impossible"); } finally { setOccupe(false); }
  };

  const c = etat.active;
  if (c) {
    return (
      <div className="space-y-1.5" data-testid="panneau-concentration">
        <p className="text-[11px] font-semibold text-emerald-300 inline-flex items-center gap-1"><Focus className="h-3.5 w-3.5" /> Concentration active</p>
        <p className="text-[11px] text-slate-300">Jusqu'au <b>{fr(c.fin)}</b> · {c.tenants?.length > 1 ? `${c.tenants.length} clients` : c.tenants?.length ? "mon compte ou 1 client" : "général"}</p>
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
      {/* Lot 557 : IA, enregistrer, charger (pictogramme + légende, règle 15) */}
      <div className="flex flex-wrap items-center gap-1">
        <button type="button" onClick={generer} disabled={occupe} data-testid="concentration-ia" title="Faire rédiger ou améliorer le message par l'IA"
          className="inline-flex items-center gap-1 rounded bg-violet-500/25 px-1.5 py-1 text-[10px] font-semibold text-violet-100 ring-1 ring-violet-400/40 hover:bg-violet-500/35 disabled:opacity-50"><Sparkles className="h-3 w-3" /> IA</button>
        <button type="button" onClick={enregistrer} disabled={occupe || !modifie} data-testid="concentration-enregistrer" title="Enregistrer ce message pour le réutiliser"
          className="inline-flex items-center gap-1 rounded bg-sky-500/25 px-1.5 py-1 text-[10px] font-semibold text-sky-100 ring-1 ring-sky-400/40 hover:bg-sky-500/35 disabled:opacity-40"><Save className="h-3 w-3" /> Enregistrer</button>
        {modifie && <span className="text-[10px] text-amber-300">modifié, non enregistré</span>}
      </div>
      {liste.length > 0 && (
        <div className="flex items-center gap-1">
          <FolderOpen className="h-3 w-3 shrink-0 text-slate-400" />
          <select value={choix} onChange={(e) => charger(e.target.value)} className={champ} aria-label="Charger un message enregistré" data-testid="concentration-charger">
            <option value="" className="bg-slate-800 text-white">Charger un message enregistré…</option>
            {liste.map((m) => <option key={m.id} value={m.id} className="bg-slate-800 text-white">{m.texte.slice(0, 60)}</option>)}
          </select>
          <button type="button" onClick={supprimer} disabled={occupe || !choix} data-testid="concentration-supprimer" aria-label="Supprimer le message enregistré" title="Supprimer le message enregistré"
            className="shrink-0 rounded p-1 text-rose-300 hover:bg-white/10 disabled:opacity-30"><Trash2 className="h-3.5 w-3.5" /></button>
        </div>
      )}
      <div className="flex gap-1 text-[10px]">
        <label className="inline-flex items-center gap-1 text-slate-300"><input type="radio" checked={mode === "heures"} onChange={() => setMode("heures")} /> Pendant</label>
        <label className="inline-flex items-center gap-1 text-slate-300"><input type="radio" checked={mode === "fin"} onChange={() => setMode("fin")} /> Jusqu'au</label>
      </div>
      {mode === "heures"
        ? <label className="block text-[10px] text-slate-400">Nombre d'heures (1 à {etat.heures_max})<input type="number" min={1} max={etat.heures_max} value={heures} onChange={(e) => setHeures(e.target.value)} className={`${champ} mt-0.5`} data-testid="concentration-heures" /></label>
        : <label className="block text-[10px] text-slate-400">Date et heure de fin<input type="datetime-local" value={fin} onChange={(e) => setFin(e.target.value)} className={`${champ} mt-0.5`} data-testid="concentration-fin" /></label>}
      <label className="block text-[10px] text-slate-400">Portée
        <select value={portee} onChange={(e) => setPortee(e.target.value)} className={`${champ} mt-0.5`} data-testid="concentration-portee">
          <option value="compte" className="bg-slate-800 text-white">Mon compte</option><option value="general" className="bg-slate-800 text-white">Général (tous les clients)</option>
          {etat.est_admin && <option value="clients" className="bg-slate-800 text-white">Sélection de clients…</option>}</select></label>
      {portee === "clients" && (
        <div data-testid="concentration-clients"><ListeClients sombre largeur="w-full" libelleTous="Aucun client coché" clients={clients} ligne={{ tenants: clientsChoisis, tenants_noms: [] }} onChange={(codes) => setClientsChoisis(codes)} />
          <p className="mt-0.5 text-[10px] text-slate-400">Cochez un ou plusieurs clients : seuls leurs contacts recevront cette réponse.</p></div>)}
      <button type="button" onClick={activer} disabled={occupe || texte.trim().length < 5 || (portee === "clients" && clientsChoisis.length === 0)} data-testid="concentration-activer"
        className="w-full inline-flex items-center justify-center gap-1 rounded bg-emerald-500/25 px-2 py-1 text-[11px] font-semibold text-emerald-100 ring-1 ring-emerald-400/40 hover:bg-emerald-500/35 disabled:opacity-50"><Play className="h-3 w-3" /> Activer maintenant</button>
    </div>
  );
}
