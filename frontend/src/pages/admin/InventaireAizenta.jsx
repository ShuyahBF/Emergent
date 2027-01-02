/*
  Lot 743 — ENVOYER LE POINTAGE DANS AIZENTA : comparer (lecture seule), essayer 5 lignes, envoyer tout, arrêter, anciennes valeurs.
  API : /admin/inventaire-wa/{id}/aizenta (backend/routes/inventaire_aizenta.py). Écriture réservée au super-administrateur.
*/
import React, { useCallback, useEffect, useState } from "react";
import { Download, FlaskConical, GitCompareArrows, RefreshCw, Send, Square } from "lucide-react";
import { toast } from "sonner";
import { apiClient } from "@/lib/api";
import JaugeInventaire from "./JaugeInventaire";

const BOUTON = "inline-flex items-center gap-1.5 rounded-lg px-3 py-2 text-sm font-semibold disabled:opacity-40";
const erreurDe = (e) => e?.response?.data?.detail || "Action impossible : réessayez.";

export default function InventaireAizenta({ api }) {
  const [etat, setEtat] = useState(null);
  const [client, setClient] = useState("");
  const [numero, setNumero] = useState("");
  const [peremptions, setPeremptions] = useState(false);

  const lire = useCallback(async () => {
    const { data } = await apiClient.get(api);
    setEtat(data);
    return data;
  }, [api]);

  useEffect(() => { lire().catch((e) => toast.error(erreurDe(e))); }, [lire]);
  // Pendant une comparaison ou un envoi, l'avancement se relit toutes les 3 secondes
  useEffect(() => {
    if (!etat?.en_cours) return undefined;
    const t = setInterval(() => lire().catch(() => {}), 3000);
    return () => clearInterval(t);
  }, [etat?.en_cours, lire]);

  const lancer = async (chemin, corps, enCours) => {
    const id = toast.loading(enCours);
    try {
      await apiClient.post(`${api}/${chemin}`, corps);
      await lire();
      toast.success("Lancé : l'avancement s'affiche ci-dessous.", { id });
    } catch (e) { toast.error(erreurDe(e), { id }); }
  };

  // Deux confirmations avant toute écriture dans la base de la pharmacie
  const envoyer = (essai) => {
    const combien = essai ? Math.min(5, etat.a_ecrire) : etat.a_ecrire;
    if (!window.confirm(`Écrire ${combien} ligne(s) dans Aizenta (${etat.client}, inventaire ${etat.numero}) ?`)) return;
    if (!window.confirm("Dernière confirmation : la base de la pharmacie va être modifiée.")) return;
    lancer("envoyer", { essai, confirmation: "ECRIRE" }, "Envoi en cours de lancement…");
  };

  const actualiser = async () => {
    const id = toast.loading("Actualisation en cours…");
    try { const d = await lire(); toast.success(d.message || "Aucune opération pour l'instant.", { id }); }
    catch (e) { toast.error(erreurDe(e), { id }); }
  };

  const anciennes = async () => {
    const id = toast.loading("Préparation du fichier en cours…");
    try {
      const { data } = await apiClient.get(`${api}/anciennes-valeurs`, { responseType: "blob" });
      const url = URL.createObjectURL(data);
      const a = document.createElement("a");
      a.href = url; a.download = "aizenta.anciennes-valeurs.csv"; a.click();
      URL.revokeObjectURL(url);
      toast.success("Fichier téléchargé.", { id });
    } catch (e) { toast.error(erreurDe(e), { id }); }
  };

  // Lot 745 : JSON initial, JSON à comparer et contenu d'Aizenta gardés à chaque comparaison
  const telechargerCopie = async (copie, nature) => {
    const id = toast.loading("Préparation du fichier en cours…");
    try {
      const { data, headers } = await apiClient.get(`${api}/sauvegardes/${copie.id}/${nature}`, { responseType: "blob" });
      const url = URL.createObjectURL(data);
      const a = document.createElement("a");
      a.href = url;
      a.download = /filename="([^"]+)"/.exec(headers["content-disposition"] || "")?.[1] || `${nature}.${nature === "aizenta" ? "csv" : "json"}`;
      a.click();
      URL.revokeObjectURL(url);
      toast.success("Fichier téléchargé.", { id });
    } catch (e) { toast.error(erreurDe(e), { id }); }
  };

  if (!etat) return null;
  const libre = !etat.en_cours;
  const pretAEcrire = libre && etat.pret && etat.a_ecrire > 0 && etat.peut_ecrire;

  return (
    <section className="space-y-3 rounded-xl border border-slate-200 bg-white p-4" data-testid="inventaire-aizenta">
      <h3 className="font-bold text-[#0A1E3D]">Envoi Vers Aizenta</h3>
      <p className="text-sm text-slate-600">L'ordinateur de la pharmacie doit être allumé, avec Internet et le service Loois. Validez l'inventaire dans Aizenta seulement après l'envoi.</p>
      <div className="flex flex-wrap items-end gap-3">
        <label className="text-sm font-bold text-[#0A1E3D]">Base Loois
          <input className="mt-1 block w-28 rounded-lg border border-slate-300 px-2 py-1.5 font-normal text-black" value={client} onChange={(e) => setClient(e.target.value)} placeholder={etat.client || "WDD"} />
        </label>
        <label className="text-sm font-bold text-[#0A1E3D]">N° D'Inventaire Aizenta
          <input className="mt-1 block w-40 rounded-lg border border-slate-300 px-2 py-1.5 font-normal text-black" value={numero} maxLength={6} onChange={(e) => setNumero(e.target.value)} placeholder={etat.numero || "Automatique"} />
        </label>
        <label className="flex items-center gap-2 text-sm font-bold text-[#0A1E3D]">
          <input type="checkbox" checked={peremptions} onChange={(e) => setPeremptions(e.target.checked)} /> Envoyer aussi les péremptions
        </label>
      </div>
      <div className="boutons-distincts flex flex-wrap gap-2">
        <button type="button" className={`${BOUTON} bg-[#1E90FF] text-white`} disabled={!libre} onClick={() => lancer("comparer", { client: client || etat.client || "", numero: numero || "", peremptions }, "Comparaison en cours de lancement…")}><GitCompareArrows className="h-4 w-4" /> Comparer (Lecture Seule)</button>
        <button type="button" className={`${BOUTON} bg-slate-100 text-[#0A1E3D]`} disabled={!pretAEcrire} onClick={() => envoyer(true)}><FlaskConical className="h-4 w-4" /> Essayer 5 Lignes</button>
        <button type="button" className={`${BOUTON} bg-emerald-600 text-white`} disabled={!pretAEcrire} onClick={() => envoyer(false)}><Send className="h-4 w-4" /> Envoyer Tout</button>
        <button type="button" className={`${BOUTON} bg-rose-100 text-rose-700`} disabled={libre} onClick={() => lancer("arreter", {}, "Arrêt demandé…")}><Square className="h-4 w-4" /> Arrêter</button>
        <button type="button" className={`${BOUTON} bg-slate-100 text-[#0A1E3D]`} onClick={actualiser}><RefreshCw className="h-4 w-4" /> Actualiser</button>
        <button type="button" className={`${BOUTON} bg-slate-100 text-[#0A1E3D]`} onClick={anciennes}><Download className="h-4 w-4" /> Anciennes Valeurs</button>
      </div>
      {etat.client && (
        <p className="text-sm text-slate-600">{etat.en_bloc ? "Envoi en bloc disponible : les lignes partent par paquets de 100." : "Envoi ligne par ligne : le service Loois de la pharmacie n'est pas encore à jour, ou ne répond pas."}</p>
      )}
      {etat.en_cours && (
        <JaugeInventaire titre={etat.operation === "envoi" ? "Écriture dans Aizenta" : "Lecture d'Aizenta"} fait={etat.fait} total={etat.total} debut={etat.operation === "envoi" ? etat.debut : null} />
      )}
      {etat.message && <p className={`text-sm font-semibold ${etat.erreur ? "text-rose-700" : "text-[#0A1E3D]"}`}>{etat.message}</p>}
      {!etat.en_cours && etat.message?.startsWith("Écriture :") && <p className="text-sm text-amber-700">Envoi interrompu : cliquez « Comparer » puis « Envoyer Tout » pour le reprendre.</p>}
      {etat.exemple_peremption && <p className="text-sm text-slate-600">Péremption déjà présente dans Aizenta, pour contrôler le format : « {etat.exemple_peremption} ».</p>}
      {etat.exemples?.length > 0 && (
        <div className="overflow-x-auto">
          <table className="min-w-full text-sm">
            <thead><tr><th className="px-2 py-1 text-right">N°</th><th className="px-2 py-1 text-left">Produit</th><th className="px-2 py-1 text-left">À Écrire</th></tr></thead>
            <tbody>{etat.exemples.map((l) => (
              <tr key={l.chrono}><td className="px-2 py-1 text-right tabular-nums">{l.chrono}</td><td className="px-2 py-1">{l.libelle}</td>
                <td className="px-2 py-1">{Object.entries(l.valeurs).map(([k, v]) => `${k === "IMagasin" ? "Magasin" : k === "ISalle" ? "Salle" : "Péremption"} ${v}`).join(", ")}</td></tr>
            ))}</tbody>
          </table>
        </div>
      )}
      {etat.nb_deja_saisies > 0 && (
        <p className="text-sm text-amber-700">{etat.nb_deja_saisies} ligne(s) déjà saisie(s) à la pharmacie, non touchée(s) : N° {etat.deja_saisies.map((l) => l.chrono).join(", ")}{etat.nb_deja_saisies > 30 ? " …" : ""}</p>
      )}
      {etat.echecs?.length > 0 && <p className="text-sm text-rose-700">Échecs : {etat.echecs.map((e) => `N° ${e.chrono} (${e.motif})`).join(" ; ")}</p>}
      {etat.sauvegardes?.length > 0 && (
        <div className="space-y-1">
          <h4 className="text-sm font-bold text-[#0A1E3D]">Sauvegardes Avant Comparaison</h4>
          {etat.sauvegardes.map((s) => (
            <div key={s.id} className="boutons-distincts flex flex-wrap items-center gap-2 text-sm">
              <span className="text-black">{new Date(s.le).toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" })}</span>
              <button type="button" className={`${BOUTON} bg-slate-100 text-[#0A1E3D]`} onClick={() => telechargerCopie(s, "initial")}><Download className="h-4 w-4" /> JSON Initial</button>
              <button type="button" className={`${BOUTON} bg-slate-100 text-[#0A1E3D]`} onClick={() => telechargerCopie(s, "complet")}><Download className="h-4 w-4" /> JSON À Comparer</button>
              {s.aizenta && <button type="button" className={`${BOUTON} bg-slate-100 text-[#0A1E3D]`} onClick={() => telechargerCopie(s, "aizenta")}><Download className="h-4 w-4" /> Aizenta Lu (CSV)</button>}
            </div>
          ))}
        </div>
      )}
      {!etat.peut_ecrire && <p className="text-sm text-slate-500">L'écriture est réservée au super-administrateur.</p>}
    </section>
  );
}
