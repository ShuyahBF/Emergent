// ============================================================================
// Lot 683 — Paramètres → « 📄 Historique des documents de caisse à distance ».
// L'administrateur règle QUI peut le demander (numéro WhatsApp, identité, e-mail, actif, expiration, CLINIQUES, avec ou sans détails).
// Lot 687 : demander et suivre se font dans le menu Loois SQL distant (pages/admin/HistoriqueDistant.jsx). Backend : /api/admin/historique-distant/*.
// ============================================================================
import React, { useCallback, useEffect, useState } from "react";
import { Ban, Copy, Link2, Pencil, Plus, RefreshCw, RotateCcw, Save, Send, Trash2, X } from "lucide-react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import { apiClient } from "@/lib/api";
import { useTri } from "@/lib/tri";
import ThTri from "@/components/ThTri";

const VIDE = { numero: "", identite: "", email: "", clients: "", expire: "", actif: true, avec_details: false, par_jour: 2, ecart_h: 6 };
const jour = (t) => (t ? t.slice(0, 10).split("-").reverse().join("/") : "");
const EVENEMENTS = { lien_cree: "Lien créé", lien_envoye: "Lien envoyé", lien_echec_envoi: "Lien non envoyé", lien_retire: "Lien retiré",
  code_envoye: "Code envoyé", code_echec_envoi: "Code non envoyé", code_refuse_autre_numero: "Autre numéro saisi (aucun code)", code_faux: "Code faux ou expiré",
  acces_ouvert: "Accès ouvert", demande: "Demande de document", telechargement: "Téléchargement" };
const CHAMP = "mt-1 w-full rounded-lg border border-slate-300 p-2 text-sm";
const BOUTON = "inline-flex items-center gap-1 rounded-full px-3 py-2 text-sm font-semibold";

export default function HistoriqueDistantSection() {
  const [autorises, setAutorises] = useState(null);
  const [fiche, setFiche] = useState(null);
  const [journal, setJournal] = useState([]);          // lot 689 : ce qui s'est passé sur les liens
  const aujourdHui = new Date().toISOString().slice(0, 10);

  const charger = useCallback(async () => {
    toast("Lecture de l'historique à distance en cours…", { id: "histo" });
    try {
      const a = await apiClient.get("/admin/historique-distant/autorises");
      setAutorises(a.data.autorises);
      apiClient.get("/admin/historique-distant/journal").then((j) => setJournal(j.data.lignes)).catch(() => {});
      toast.success(`${a.data.autorises.length} numéro(s).`, { id: "histo" });
    } catch (e) { setAutorises([]); toast.error(e?.response?.data?.detail || "Lecture impossible", { id: "histo" }); }
  }, []);
  useEffect(() => { charger(); }, [charger]);

  const triA = useTri(autorises || [], { identite: (l) => l.identite, numero: (l) => l.numero, email: (l) => l.email, clients: (l) => l.clients.join(", "),
    details: (l) => (l.avec_details ? "Avec" : "Sans"), par_jour: (l) => l.par_jour, ecart: (l) => l.ecart_h, utilisees: (l) => l.utilisees, expire: (l) => l.expire, actif: (l) => (l.actif ? "Oui" : "Non") });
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
  const reinitialiser = (a) => window.confirm(`Remettre à zéro le compteur de ${a.identite} (${a.numero}) ?`)
    && agir(() => apiClient.post(`/admin/historique-distant/autorises/${a.cle}/reinitialiser`), "Remise à zéro en cours…", "Compteur remis à zéro.");

  const adresse = (chemin) => `${window.location.origin}${chemin}`;
  const copierLien = async (a) => {
    try {
      const { data } = await apiClient.post(`/admin/historique-distant/autorises/${a.cle}/lien`, { envoyer: false });
      try { await navigator.clipboard.writeText(adresse(data.lien)); toast.success("Lien copié."); } catch { window.prompt("Copiez ce lien :", adresse(data.lien)); }
      await charger();
    } catch (e) { toast.error(e?.response?.data?.detail || "Action impossible"); }
  };
  const envoyerLien = (a) => window.confirm(`Envoyer par WhatsApp le lien personnel à ${a.identite} (${a.numero}) ?`)
    && agir(() => apiClient.post(`/admin/historique-distant/autorises/${a.cle}/lien`, { envoyer: true }), "Envoi du lien en cours…", "Envoi lancé : « Actualiser » montre le résultat.");
  const retirerLien = (a) => window.confirm(`Retirer le lien de ${a.identite} ? Sa session est fermée aussitôt.`)
    && agir(() => apiClient.delete(`/admin/historique-distant/autorises/${a.cle}/lien`), "Retrait en cours…", "Lien retiré.");
  const triJ = useTri(journal, { le: (l) => l.le, evenement: (l) => EVENEMENTS[l.evenement] || l.evenement, numero: (l) => l.numero, detail: (l) => l.detail, ip: (l) => l.ip });

  if (autorises === null) return null;
  const thA = (cle, titre) => <ThTri cle={cle} tri={triA.tri} onTri={triA.basculer}>{titre}</ThTri>;

  return (
    <div className="space-y-4" data-testid="historique-distant">
      <p className="text-xs text-slate-600">
        Par WhatsApp : « <b>historique PHL 01/12/2026 30/12/2026 2 pdf</b> » (0 = toutes les pièces, 1 = reçus, 2 = factures ; « sans détails » possible).
        Le fichier est produit par le service Windows Loois (à jour) d'un poste de la clinique.
      </p>
      <p className="text-xs text-slate-600">Limites par numéro (WhatsApp et Loois Mobile) : une demande refusée, en échec ou expirée ne compte pas. Heures en temps universel (Ouagadougou).</p>
      <div className="flex flex-wrap gap-2 boutons-distincts">
        <button type="button" className={`${BOUTON} bg-sky-600 text-white`} onClick={() => setFiche({ ...VIDE })}><Plus className="h-4 w-4" />Nouveau Numéro</button>
        <button type="button" className={`${BOUTON} bg-slate-100`} onClick={charger}><RefreshCw className="h-4 w-4" />Actualiser</button>
        <Link to="/admin/historique-distant" className={`${BOUTON} bg-emerald-600 text-white`}><Send className="h-4 w-4" />Demander / Suivre Un Historique</Link>
      </div>
      <div className="overflow-x-auto">
        <table className="min-w-full text-sm">
          <thead><tr className="text-left">{thA("identite", "Identité")}{thA("numero", "Numéro WA")}{thA("email", "E-mail")}{thA("clients", "Cliniques")}{thA("details", "Détails")}{thA("par_jour", "Par Jour")}{thA("ecart", "Écart (h)")}{thA("utilisees", "Faites Aujourd'hui")}{thA("expire", "Expire Le")}{thA("actif", "Actif")}<th className="p-2">Lien</th><th /></tr></thead>
          <tbody>
            {triA.lignes.map((a) => (
              <tr key={a.cle} className="border-t">
                <td className="p-2 font-semibold text-sky-800">{a.identite}</td><td className="p-2">{a.numero}</td><td className="p-2">{a.email}</td>
                <td className="p-2">{a.clients.join(", ")}</td><td className="p-2">{a.avec_details ? "Avec" : "Sans"}</td>
                <td className="p-2 text-right tabular-nums">{a.par_jour}</td><td className="p-2 text-right tabular-nums">{a.ecart_h}</td>
                <td className={`p-2 text-right tabular-nums ${a.utilisees >= a.par_jour ? "text-red-600 font-semibold" : ""}`}>{a.utilisees}</td>
                <td className={`p-2 ${a.expire && a.expire < aujourdHui ? "text-red-600" : ""}`}>{jour(a.expire) || "Jamais"}</td>
                <td className="p-2">{a.actif ? "✅ Oui" : "⛔ Non"}</td>
                <td className="p-2 whitespace-nowrap text-xs">
                  {a.lien ? `jusqu'au ${jour(a.lien_expire_le)}` : "—"}
                  {a.lien_envoi && <span className={`block ${a.lien_envoi.ok ? "text-emerald-700" : "text-red-600"}`}>{a.lien_envoi.ok ? "envoyé" : "envoi refusé"} le {jour(a.lien_envoi.le)}{a.lien_envoi.canal ? ` (${a.lien_envoi.canal === "modele" ? "modèle" : "texte libre"})` : ""}</span>}
                  {a.lien_envoi?.erreur && <span className="block max-w-[14rem] whitespace-normal text-red-600">{a.lien_envoi.erreur}</span>}
                </td>
                <td className="p-2 whitespace-nowrap">
                  <button type="button" title="Envoyer le lien par WhatsApp" aria-label="Envoyer le lien par WhatsApp" className="p-2 text-emerald-700" onClick={() => envoyerLien(a)}><Link2 className="h-4 w-4" /></button>
                  <button type="button" title="Copier le lien" aria-label="Copier le lien" className="p-2 text-violet-700" onClick={() => copierLien(a)}><Copy className="h-4 w-4" /></button>
                  {a.lien && <button type="button" title="Retirer le lien" aria-label="Retirer le lien" className="p-2 text-amber-700" onClick={() => retirerLien(a)}><Ban className="h-4 w-4" /></button>}
                  <button type="button" title="Modifier" aria-label="Modifier" className="p-2 text-sky-700" onClick={() => setFiche({ ...a, clients: a.clients.join(", ") })}><Pencil className="h-4 w-4" /></button>
                  <button type="button" title="Réinitialiser le compteur" aria-label="Réinitialiser le compteur" className="p-2 text-emerald-700" onClick={() => reinitialiser(a)}><RotateCcw className="h-4 w-4" /></button>
                  <button type="button" title="Retirer" aria-label="Retirer" className="p-2 text-red-600" onClick={() => supprimer(a)}><Trash2 className="h-4 w-4" /></button>
                </td>
              </tr>
            ))}
            {!autorises.length && <tr><td colSpan={12} className="p-3 text-slate-500">Aucun numéro autorisé.</td></tr>}
          </tbody>
        </table>
      </div>

      <p className="text-xs text-slate-600">Lien personnel : la personne saisit son numéro, reçoit un code par WhatsApp, demande le document et décide de le télécharger (gardé 24 h). Mêmes cliniques et mêmes limites.</p>
      {journal.length > 0 && (
        <div className="max-h-72 overflow-auto">
          <h4 className="mb-1 text-sm font-semibold">Journal Des Accès Par Lien</h4>
          <table className="min-w-full text-xs">
            <thead><tr className="text-left">{[["le", "Date"], ["evenement", "Évènement"], ["numero", "Numéro"], ["detail", "Détail"], ["ip", "Adresse IP"]].map(([cle, titre]) => <ThTri key={cle} cle={cle} tri={triJ.tri} onTri={triJ.basculer}>{titre}</ThTri>)}</tr></thead>
            <tbody>
              {triJ.lignes.map((l, i) => (
                <tr key={`${l.le}-${i}`} className="border-t">
                  <td className="whitespace-nowrap p-2">{new Date(l.le).toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" })}</td>
                  <td className={`p-2 ${l.ok ? "" : "text-red-600"}`}>{EVENEMENTS[l.evenement] || l.evenement}</td><td className="p-2">{l.numero}</td><td className="p-2">{l.detail}</td><td className="p-2">{l.ip}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {fiche && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-3" role="dialog" aria-label="Numéro autorisé">
          <div className="max-h-[85dvh] w-full max-w-md overflow-y-auto rounded-2xl bg-white p-4 text-slate-900">
            <h4 className="mb-2 font-semibold">📄 Numéro autorisé</h4>
            {[["numero", "Numéro WhatsApp *", "tel"], ["identite", "Identité *", "text"], ["email", "Adresse e-mail (retour par e-mail)", "email"], ["clients", "Cliniques permises * (ex. PHL, CMC)", "text"], ["expire", "Date d'expiration", "date"], ["par_jour", "Demandes acceptées par jour", "number"], ["ecart_h", "Heures au moins entre deux demandes (0 = sans écart)", "number"]].map(([cle, titre, type]) => (
              <label key={cle} className="mb-2 block text-sm">{titre}
                <input type={type} className={CHAMP} value={fiche[cle] ?? ""} placeholder={cle === "identite" ? "BADINI Awa" : cle === "email" ? "awa.badini@gmail.com" : ""}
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

    </div>
  );
}
