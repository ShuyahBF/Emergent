// ============================================================================
// Lot 687 — Loois SQL distant → « Historique De Caisse À Distance » (/admin/historique-distant).
// Demander le fichier à un poste de la clinique, suivre la demande et télécharger le résultat (gardé 24 h).
// Les numéros autorisés, réglés rarement, restent dans Paramètres. Backend : /api/admin/historique-distant/*.
// ============================================================================
import React, { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Download, RefreshCw, Send, Settings } from "lucide-react";
import { toast } from "sonner";
import { apiClient } from "@/lib/api";
import { useTri } from "@/lib/tri";
import ThTri from "@/components/ThTri";

const ETATS = { attente: "⏳ En attente d'un poste", prise: "⚙️ En production", terminee: "✅ Prêt", echec: "❌ Échec", expiree: "⌛ Expirée" };
const TYPES = ["Toutes les pièces", "Reçus de caisse", "Factures d'hospitalisation"];
const jour = (t) => (t ? t.split("-").reverse().join("/") : "");
const CHAMP = "mt-1 w-full rounded-lg border border-slate-300 p-2 text-sm";
const BOUTON = "inline-flex items-center gap-1 rounded-full px-3 py-2 text-sm font-semibold";

export default function HistoriqueDistant() {
  const [demandes, setDemandes] = useState(null);
  const [luLe, setLuLe] = useState(null);          // heure de la dernière lecture réussie, montrée à côté d'« Actualiser »
  const aujourdHui = new Date().toISOString().slice(0, 10);
  const [demande, setDemande] = useState({ client: "", debut: aujourdHui, fin: aujourdHui, type: 0, format: "excel", details: true });

  // « silencieux » : la relecture automatique ne montre pas de message
  const charger = useCallback(async (silencieux = false) => {
    if (!silencieux) toast("Lecture des demandes en cours…", { id: "histo" });
    try {
      const d = await apiClient.get("/admin/historique-distant/demandes");
      setDemandes(d.data.demandes);
      setLuLe(new Date());
      if (!silencieux) toast.success(`${d.data.demandes.length} demande(s).`, { id: "histo" });
    } catch (e) { setDemandes((avant) => avant || []); if (!silencieux) toast.error(e?.response?.data?.detail || "Lecture impossible", { id: "histo" }); }
  }, []);
  useEffect(() => { charger(); }, [charger]);
  // Tant qu'une demande attend un poste ou est en production, la liste se relit toute seule toutes les 5 secondes
  const enAttente = (demandes || []).some((d) => d.etat === "attente" || d.etat === "prise");
  useEffect(() => {
    if (!enAttente) return undefined;
    const t = setInterval(() => charger(true), 5000);
    return () => clearInterval(t);
  }, [enAttente, charger]);

  const triD = useTri(demandes || [], { cree: (l) => l.cree_le, client: (l) => l.client, periode: (l) => l.debut, type: (l) => TYPES[l.type], origine: (l) => l.origine, etat: (l) => ETATS[l.etat] });

  const demander = async () => {
    toast("Envoi de la demande en cours…", { id: "histo-a" });
    try {
      await apiClient.post("/admin/historique-distant/demandes", { ...demande, client: demande.client.trim().toUpperCase() });
      toast.success("Demande déposée : la liste se met à jour toute seule.", { id: "histo-a" });
      await charger(true);
    } catch (e) { toast.error(e?.response?.data?.detail || "Action impossible", { id: "histo-a" }); }
  };
  const telecharger = async (d) => {
    toast("Téléchargement en cours…", { id: "histo-a" });
    try {
      const r = await apiClient.get(`/admin/historique-distant/demandes/${d.id}/fichier`, { responseType: "blob" });
      const lien = document.createElement("a");
      lien.href = URL.createObjectURL(r.data); lien.download = d.nom_fichier; lien.click(); URL.revokeObjectURL(lien.href);
      toast.success("Fichier téléchargé.", { id: "histo-a" });
    } catch { toast.error("Fichier absent ou effacé (gardé 24 h).", { id: "histo-a" }); }
  };

  const thD = (cle, titre) => <ThTri cle={cle} tri={triD.tri} onTri={triD.basculer}>{titre}</ThTri>;

  return (
    <div className="space-y-4" data-testid="historique-distant-page">
      <h1 className="text-2xl font-bold">📄 Historique De Caisse À Distance</h1>
      <p className="text-sm text-slate-600">
        Le fichier est produit par le service Windows Loois d'un poste de la clinique. Aussi par WhatsApp : « <b>historique PHL 01/12/2026 30/12/2026 2 pdf</b> ».
      </p>
      <div className="flex flex-wrap gap-2 boutons-distincts">
        <Link to="/admin/settings" className={`${BOUTON} bg-slate-100`}><Settings className="h-4 w-4" />Numéros Autorisés (Paramètres)</Link>
      </div>

      <div className="rounded-xl border border-slate-200 p-3">
        <h4 className="font-semibold">Demander un historique</h4>
        <div className="grid gap-2 md:grid-cols-6">
          <label className="text-sm">Clinique *<input className={CHAMP} value={demande.client} onChange={(e) => setDemande({ ...demande, client: e.target.value })} /></label>
          <label className="text-sm">Du<input type="date" className={CHAMP} value={demande.debut} onChange={(e) => setDemande({ ...demande, debut: e.target.value })} /></label>
          <label className="text-sm">Au<input type="date" className={CHAMP} value={demande.fin} onChange={(e) => setDemande({ ...demande, fin: e.target.value })} /></label>
          <label className="text-sm">Pièces<select className={CHAMP} value={demande.type} onChange={(e) => setDemande({ ...demande, type: Number(e.target.value) })}>{TYPES.map((t, i) => <option key={t} value={i}>{t}</option>)}</select></label>
          <label className="text-sm">Format<select className={CHAMP} value={demande.format} onChange={(e) => setDemande({ ...demande, format: e.target.value })}><option value="excel">Excel</option><option value="pdf">PDF</option></select></label>
          <label className="text-sm">Détails<select className={CHAMP} value={demande.details ? "oui" : "non"} onChange={(e) => setDemande({ ...demande, details: e.target.value === "oui" })}><option value="oui">Avec</option><option value="non">Sans</option></select></label>
        </div>
        <button type="button" className={`${BOUTON} mt-2 bg-emerald-600 text-white`} onClick={demander}><Send className="h-4 w-4" />Demander</button>
      </div>

      <div className="flex flex-wrap items-center gap-3">
        <button type="button" className={`${BOUTON} bg-sky-600 text-white`} onClick={() => charger()} data-testid="historique-actualiser"><RefreshCw className="h-4 w-4" />Actualiser</button>
        <span className="text-xs text-slate-500">{luLe ? `Lu à ${luLe.toLocaleTimeString("fr-FR")}` : ""}{enAttente ? " · réponse attendue : la liste se relit toutes les 5 secondes" : ""}</span>
      </div>
      <div className="overflow-x-auto">
        <table className="min-w-full text-sm">
          <thead><tr className="text-left">{thD("cree", "Demandé Le")}{thD("client", "Clinique")}{thD("periode", "Période")}{thD("type", "Pièces")}{thD("origine", "Origine")}{thD("etat", "État")}<th /></tr></thead>
          <tbody>
            {triD.lignes.map((d) => (
              <tr key={d.id} className="border-t">
                <td className="p-2">{new Date(d.cree_le).toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" })}</td>
                <td className="p-2 font-semibold text-sky-800">{d.client}</td><td className="p-2">{jour(d.debut)} → {jour(d.fin)}</td>
                <td className="p-2">{TYPES[d.type]} · {d.format === "pdf" ? "PDF" : "Excel"} · {d.details ? "avec" : "sans"} détails</td>
                <td className="p-2">{d.origine === "whatsapp" ? `WhatsApp ${d.numero}` : "SAWALI"}</td>
                <td className="p-2">{ETATS[d.etat] || d.etat}{d.erreur ? <span className="block text-xs text-red-600">{d.erreur}</span> : null}</td>
                <td className="p-2">{d.etat === "terminee" && <button type="button" title="Télécharger" aria-label="Télécharger" className="p-2 text-sky-700" onClick={() => telecharger(d)}><Download className="h-4 w-4" /></button>}</td>
              </tr>
            ))}
            {demandes && !demandes.length && <tr><td colSpan={7} className="p-3 text-slate-500">Aucune demande.</td></tr>}
          </tbody>
        </table>
      </div>
    </div>
  );
}
