// ============================================================================
// Lot 683 — Paramètres → « 📄 Historique des documents de caisse à distance ».
// L'administrateur règle QUI peut le demander (numéro WhatsApp, identité, e-mail, actif, expiration, CLINIQUES, avec ou sans détails),
// peut le demander lui-même et télécharge les fichiers produits (gardés 24 h). Backend : /api/admin/historique-distant/*.
// ============================================================================
import React, { useCallback, useEffect, useState } from "react";
import { Download, Pencil, Plus, RefreshCw, Save, Send, Trash2, X } from "lucide-react";
import { toast } from "sonner";
import { apiClient } from "@/lib/api";
import { useTri } from "@/lib/tri";
import ThTri from "@/components/ThTri";

const VIDE = { numero: "", identite: "", email: "", clients: "", expire: "", actif: true, avec_details: false };
const ETATS = { attente: "⏳ En attente d'un poste", prise: "⚙️ En production", terminee: "✅ Prêt", echec: "❌ Échec", expiree: "⌛ Expirée" };
const TYPES = ["Toutes les pièces", "Reçus de caisse", "Factures d'hospitalisation"];
const jour = (t) => (t ? t.split("-").reverse().join("/") : "");
const CHAMP = "mt-1 w-full rounded-lg border border-slate-300 p-2 text-sm";
const BOUTON = "inline-flex items-center gap-1 rounded-full px-3 py-2 text-sm font-semibold";

export default function HistoriqueDistantSection() {
  const [autorises, setAutorises] = useState(null);
  const [demandes, setDemandes] = useState([]);
  const [fiche, setFiche] = useState(null);
  const aujourdHui = new Date().toISOString().slice(0, 10);
  const [demande, setDemande] = useState({ client: "", debut: aujourdHui, fin: aujourdHui, type: 0, format: "excel", details: true });

  const charger = useCallback(async () => {
    toast("Lecture de l'historique à distance en cours…", { id: "histo" });
    try {
      const [a, d] = await Promise.all([apiClient.get("/admin/historique-distant/autorises"), apiClient.get("/admin/historique-distant/demandes")]);
      setAutorises(a.data.autorises); setDemandes(d.data.demandes);
      toast.success(`${a.data.autorises.length} numéro(s), ${d.data.demandes.length} demande(s).`, { id: "histo" });
    } catch (e) { setAutorises([]); toast.error(e?.response?.data?.detail || "Lecture impossible", { id: "histo" }); }
  }, []);
  useEffect(() => { charger(); }, [charger]);

  const triA = useTri(autorises || [], { identite: (l) => l.identite, numero: (l) => l.numero, email: (l) => l.email, clients: (l) => l.clients.join(", "),
    details: (l) => (l.avec_details ? "Avec" : "Sans"), expire: (l) => l.expire, actif: (l) => (l.actif ? "Oui" : "Non") });
  const triD = useTri(demandes, { cree: (l) => l.cree_le, client: (l) => l.client, periode: (l) => l.debut, type: (l) => TYPES[l.type], origine: (l) => l.origine, etat: (l) => ETATS[l.etat] });

  const agir = async (action, encours, ok) => {
    toast(encours, { id: "histo-a" });
    try { await action(); toast.success(ok, { id: "histo-a" }); await charger(); return true; }
    catch (e) { toast.error(e?.response?.data?.detail || "Action impossible", { id: "histo-a" }); return false; }
  };
  const enregistrer = async () => {
    if (await agir(() => apiClient.post("/admin/historique-distant/autorises", fiche), "Enregistrement en cours…", "Numéro enregistré.")) setFiche(null);
  };
  const supprimer = (a) => window.confirm(`Retirer ${a.identite} (${a.numero}) ?`)
    && agir(() => apiClient.delete(`/admin/historique-distant/autorises/${a.cle}`), "Retrait en cours…", "Numéro retiré.");
  const demander = () => agir(() => apiClient.post("/admin/historique-distant/demandes", { ...demande, client: demande.client.trim().toUpperCase() }),
    "Envoi de la demande en cours…", "Demande déposée : actualisez dans une minute.");
  const telecharger = async (d) => {
    toast("Téléchargement en cours…", { id: "histo-a" });
    try {
      const r = await apiClient.get(`/admin/historique-distant/demandes/${d.id}/fichier`, { responseType: "blob" });
      const lien = document.createElement("a");
      lien.href = URL.createObjectURL(r.data); lien.download = d.nom_fichier; lien.click(); URL.revokeObjectURL(lien.href);
      toast.success("Fichier téléchargé.", { id: "histo-a" });
    } catch { toast.error("Fichier absent ou effacé (gardé 24 h).", { id: "histo-a" }); }
  };

  if (autorises === null) return null;
  const thA = (cle, titre) => <ThTri cle={cle} tri={triA.tri} onTri={triA.basculer}>{titre}</ThTri>;
  const thD = (cle, titre) => <ThTri cle={cle} tri={triD.tri} onTri={triD.basculer}>{titre}</ThTri>;

  return (
    <div className="space-y-4" data-testid="historique-distant">
      <p className="text-xs text-slate-600">
        Par WhatsApp : « <b>historique PHL 01/12/2026 30/12/2026 2 pdf</b> » (0 = toutes les pièces, 1 = reçus, 2 = factures ; « sans détails » possible).
        Le fichier est produit par le service Windows Loois (à jour) d'un poste de la clinique.
      </p>
      <div className="flex flex-wrap gap-2 boutons-distincts">
        <button type="button" className={`${BOUTON} bg-sky-600 text-white`} onClick={() => setFiche({ ...VIDE })}><Plus className="h-4 w-4" />Nouveau Numéro</button>
        <button type="button" className={`${BOUTON} bg-slate-100`} onClick={charger}><RefreshCw className="h-4 w-4" />Actualiser</button>
      </div>
      <div className="overflow-x-auto">
        <table className="min-w-full text-sm">
          <thead><tr className="text-left">{thA("identite", "Identité")}{thA("numero", "Numéro WA")}{thA("email", "E-mail")}{thA("clients", "Cliniques")}{thA("details", "Détails")}{thA("expire", "Expire Le")}{thA("actif", "Actif")}<th /></tr></thead>
          <tbody>
            {triA.lignes.map((a) => (
              <tr key={a.cle} className="border-t">
                <td className="p-2 font-semibold text-sky-800">{a.identite}</td><td className="p-2">{a.numero}</td><td className="p-2">{a.email}</td>
                <td className="p-2">{a.clients.join(", ")}</td><td className="p-2">{a.avec_details ? "Avec" : "Sans"}</td>
                <td className={`p-2 ${a.expire && a.expire < aujourdHui ? "text-red-600" : ""}`}>{jour(a.expire) || "Jamais"}</td>
                <td className="p-2">{a.actif ? "✅ Oui" : "⛔ Non"}</td>
                <td className="p-2 whitespace-nowrap">
                  <button type="button" title="Modifier" aria-label="Modifier" className="p-2 text-sky-700" onClick={() => setFiche({ ...a, clients: a.clients.join(", ") })}><Pencil className="h-4 w-4" /></button>
                  <button type="button" title="Retirer" aria-label="Retirer" className="p-2 text-red-600" onClick={() => supprimer(a)}><Trash2 className="h-4 w-4" /></button>
                </td>
              </tr>
            ))}
            {!autorises.length && <tr><td colSpan={8} className="p-3 text-slate-500">Aucun numéro autorisé.</td></tr>}
          </tbody>
        </table>
      </div>

      {fiche && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-3" role="dialog" aria-label="Numéro autorisé">
          <div className="max-h-[85dvh] w-full max-w-md overflow-y-auto rounded-2xl bg-white p-4 text-slate-900">
            <h4 className="mb-2 font-semibold">📄 Numéro autorisé</h4>
            {[["numero", "Numéro WhatsApp *", "tel"], ["identite", "Identité *", "text"], ["email", "Adresse e-mail (retour par e-mail)", "email"], ["clients", "Cliniques permises * (ex. PHL, CMC)", "text"], ["expire", "Date d'expiration", "date"]].map(([cle, titre, type]) => (
              <label key={cle} className="mb-2 block text-sm">{titre}
                <input type={type} className={CHAMP} value={fiche[cle] || ""} placeholder={cle === "identite" ? "BADINI Awa" : cle === "email" ? "awa.badini@gmail.com" : ""}
                       onChange={(e) => setFiche({ ...fiche, [cle]: e.target.value })} />
              </label>
            ))}
            <label className="mb-1 flex items-center gap-2 text-sm"><input type="checkbox" checked={fiche.avec_details} onChange={(e) => setFiche({ ...fiche, avec_details: e.target.checked })} />Avec les détails (lignes de produits)</label>
            <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={fiche.actif} onChange={(e) => setFiche({ ...fiche, actif: e.target.checked })} />Actif</label>
            <p className="mt-2 text-xs text-orange-600">Modifié, non enregistré tant que vous n'avez pas appuyé sur « Enregistrer ».</p>
            <div className="mt-2 flex justify-end gap-2 boutons-distincts">
              <button type="button" className={`${BOUTON} bg-slate-100`} onClick={() => setFiche(null)}><X className="h-4 w-4" />Fermer</button>
              <button type="button" className={`${BOUTON} bg-sky-600 text-white`} onClick={enregistrer}><Save className="h-4 w-4" />Enregistrer</button>
            </div>
          </div>
        </div>
      )}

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
            {!demandes.length && <tr><td colSpan={7} className="p-3 text-slate-500">Aucune demande.</td></tr>}
          </tbody>
        </table>
      </div>
    </div>
  );
}
