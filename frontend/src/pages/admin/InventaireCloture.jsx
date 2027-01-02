/*
  Lot 729 — CLÔTURE d'un inventaire : le responsable, le lien sécurisé envoyé par WhatsApp (PDF du pointage et photos),
  et les fichiers Aizenta de l'inventaire validé, rendus tels quels. API : /admin/inventaire-wa/{cid}/documents|lien|revoquer.
*/
import React, { useCallback, useEffect, useState } from "react";
import { Copy, Download, Link2Off, Save, Send, Trash2, Upload } from "lucide-react";
import { toast } from "sonner";
import { apiClient } from "@/lib/api";

const BOUTON = "inline-flex items-center gap-1.5 rounded-lg px-3 py-2 text-sm font-semibold disabled:opacity-40";
const erreurDe = (e) => e?.response?.data?.detail || "Action impossible : réessayez.";
const quand = (d) => new Date(d).toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" });
const ETATS = { en_cours: "Préparation du PDF et des liens en cours…", prete: "Clôture terminée.", echec: "La préparation a échoué : rouvrez puis clôturez à nouveau." };
const EVENEMENTS = { code_envoye: "Code envoyé", code_echec_envoi: "Code non parti", numero_non_autorise: "Numéro refusé", connexion: "Connexion", telechargement: "Téléchargement" };

export default function InventaireCloture({ api, detail, occupe, modifier }) {
  const actuel = detail.responsable ? `${detail.responsable.numero} ; ${detail.responsable.nom}` : "";
  const [responsable, setResponsable] = useState(actuel);
  const [infos, setInfos] = useState(null);
  const [superNumero, setSuperNumero] = useState("");   // lot 740 : numéro du super-administrateur
  const [type, setType] = useState("aizenta_pdf");
  const [fichier, setFichier] = useState(null);
  const [tour, setTour] = useState(0);
  const [travail, setTravail] = useState(false);

  useEffect(() => { setResponsable(actuel); }, [actuel]);
  const lire = useCallback(async () => { const { data } = await apiClient.get(`${api}/documents`); setInfos(data); }, [api]);
  useEffect(() => { lire().catch((e) => toast.error(erreurDe(e))); }, [lire, detail.ouverte, detail.cloture_etat, tour]);
  useEffect(() => { setSuperNumero(infos?.super_admin_numero || ""); }, [infos?.super_admin_numero]);
  // Tant que la clôture se prépare, on relit toutes les 5 secondes
  useEffect(() => {
    if (infos?.cloture_etat !== "en_cours") return undefined;
    const t = setTimeout(() => setTour((n) => n + 1), 5000);
    return () => clearTimeout(t);
  }, [infos]);

  const agir = async (message, travailler, reussi) => {
    setTravail(true);
    const t = toast.loading(message);
    try { await travailler(); await lire(); toast.success(reussi, { id: t }); }
    catch (e) { toast.error(erreurDe(e), { id: t }); }
    finally { setTravail(false); }
  };
  const telecharger = (d) => agir("Préparation du fichier en cours…", async () => {
    const { data } = await apiClient.get(`${api}/documents/${d.id}`, { responseType: "blob" });
    const lien = document.createElement("a");
    lien.href = URL.createObjectURL(data); lien.download = d.fichier; lien.click();
    setTimeout(() => URL.revokeObjectURL(lien.href), 60000);
  }, "Fichier prêt");

  return (
    <div className="space-y-3 rounded-lg border-l-4 border-[#1E90FF] bg-white p-3">
      <h3 className="font-bold text-[#0E1F3D]">Responsable, Lien Et Documents</h3>
      <label className="block text-sm font-bold text-[#0E1F3D]">Responsable (numéro ; nom)
        <input className="mt-1 block w-full rounded-lg border px-3 py-2 font-mono font-normal" value={responsable} onChange={(e) => setResponsable(e.target.value)} placeholder="70 00 00 00 ; BADINI Awa" />
      </label>
      <div className="flex flex-wrap items-center gap-2">
        <button type="button" className={`${BOUTON} bg-[#1E90FF] text-white`} disabled={occupe || responsable === actuel} onClick={() => modifier({ responsable })}><Save className="h-4 w-4" /> Enregistrer Le Responsable</button>
        {responsable !== actuel && <span className="text-sm text-amber-700">modifié, non enregistré</span>}
      </div>
      {infos && (
        <>
          {/* Lot 740 — le numéro du super-administrateur se saisit ici (commun à tous les inventaires) */}
          <label className="block text-sm font-bold text-[#0E1F3D]">Numéro WhatsApp du super-administrateur
            <input type="tel" inputMode="tel" className="mt-1 block w-full rounded-lg border px-3 py-2 font-mono font-normal" value={superNumero} onChange={(e) => setSuperNumero(e.target.value)} placeholder="70 00 00 00" />
          </label>
          <div className="flex flex-wrap items-center gap-2">
            <button type="button" className={`${BOUTON} bg-[#1E90FF] text-white`} disabled={travail || superNumero === (infos.super_admin_numero || "")}
              onClick={() => agir("Enregistrement du numéro en cours…", () => apiClient.put("/admin/inventaire-wa-super-admin", { numero: superNumero }), "Numéro enregistré")}><Save className="h-4 w-4" /> Enregistrer Le Numéro</button>
            {superNumero !== (infos.super_admin_numero || "") && <span className="text-sm text-amber-700">modifié, non enregistré</span>}
          </div>
          {!infos.super_admin_joignable && <p className="text-sm text-rose-700">Aucun numéro enregistré : le super-administrateur ne recevra pas le lien.</p>}
          <p className="text-sm">{detail.ouverte ? "À la clôture (bouton « Clore »), le PDF est généré et le lien part au super-administrateur et au responsable." : ETATS[infos.cloture_etat] || ""}</p>
          {infos.envois.length > 0 && <ul className="text-sm">{infos.envois.map((e) => <li key={e.numero + e.nom} className={e.ok ? "text-emerald-700" : "text-rose-700"}>{e.ok ? "✓" : "✗"} {e.nom} ({e.numero}) — {e.ok ? "lien envoyé" : "envoi refusé"} le {quand(e.le)}</li>)}</ul>}
          {infos.cloture_etat === "prete" && (
            <div className="flex flex-wrap gap-2">
              <button type="button" className={`${BOUTON} border`} disabled={travail} onClick={() => agir("Envoi du lien en cours…", () => apiClient.post(`${api}/lien`), "Envoi terminé : voir le résultat")}><Send className="h-4 w-4" /> Renvoyer Le Lien</button>
              {infos.lien && <button type="button" className={`${BOUTON} border`} onClick={() => navigator.clipboard.writeText(infos.lien).then(() => toast.success("Lien copié"))}><Copy className="h-4 w-4" /> Copier Le Lien</button>}
              {infos.lien && <button type="button" className={`${BOUTON} border text-rose-700`} disabled={travail} onClick={() => agir("Coupure de l'accès en cours…", () => apiClient.post(`${api}/revoquer`), "Accès coupé")}><Link2Off className="h-4 w-4" /> Couper L'Accès</button>}
            </div>
          )}
          <div className="flex flex-wrap items-end gap-2">
            <label className="text-sm font-bold text-[#0E1F3D]">Après validation dans Aizenta
              <select className="mt-1 block rounded-lg border px-2 py-2 font-normal" value={type} onChange={(e) => setType(e.target.value)}>
                {Object.entries(infos.types).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
              </select>
            </label>
            <input type="file" aria-label="Fichier à charger" className="text-sm" onChange={(e) => setFichier(e.target.files?.[0] || null)} />
            <button type="button" className={`${BOUTON} bg-emerald-700 text-white`} disabled={travail || !fichier}
              onClick={() => agir("Chargement du fichier en cours…", async () => { const f = new FormData(); f.append("fichier", fichier); f.append("type", type); await apiClient.post(`${api}/documents`, f, { headers: { "Content-Type": "multipart/form-data" } }); setFichier(null); }, "Fichier chargé")}><Upload className="h-4 w-4" /> Charger</button>
          </div>
          <ul className="divide-y text-sm">
            {infos.documents.map((d) => (
              <li key={d.id} className="flex flex-wrap items-center justify-between gap-2 py-1">
                <span><b className="text-[#0E1F3D]">{d.libelle}</b> — {d.fichier} <span className="text-slate-600">({quand(d.le)})</span></span>
                <span>
                  <button type="button" title="Télécharger" aria-label={`Télécharger ${d.fichier}`} className="p-2 text-[#1E90FF]" onClick={() => telecharger(d)}><Download className="h-4 w-4" /></button>
                  {d.id !== "pointage" && <button type="button" title="Retirer" aria-label={`Retirer ${d.fichier}`} className="p-2 text-rose-700" onClick={() => window.confirm(`Retirer « ${d.fichier} » ?`) && agir("Retrait en cours…", () => apiClient.delete(`${api}/documents/${d.id}`), "Fichier retiré")}><Trash2 className="h-4 w-4" /></button>}
                </span>
              </li>
            ))}
          </ul>
          {infos.journal.length > 0 && <details><summary className="cursor-pointer text-sm font-bold text-[#0E1F3D]">Journal des accès</summary>
            <ul className="text-xs">{infos.journal.map((j) => <li key={j.id}>{quand(j.le)} — {EVENEMENTS[j.evenement] || j.evenement} {j.nom ? `· ${j.nom}` : ""} {j.ip ? `· ${j.ip}` : ""}</li>)}</ul></details>}
        </>
      )}
    </div>
  );
}
