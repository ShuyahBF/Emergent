// ============================================================================
// Lot 691 — suivi des envois de liens d'historique, blocages et journal (mêmes éléments que « Journal et blocages » d'eKol).
// Backend : /api/admin/historique-distant/{messages,journal,blocages} (routes/historique_liens_suivi.py).
// ============================================================================
import React, { useCallback, useEffect, useState } from "react";
import { Ban, RefreshCw, Unlock } from "lucide-react";
import { toast } from "sonner";
import { apiClient } from "@/lib/api";
import { useTri } from "@/lib/tri";
import ThTri from "@/components/ThTri";

const API = "/admin/historique-distant";
const EVENEMENTS = { lien_cree: "Lien créé", lien_envoye: "Lien envoyé", lien_echec_envoi: "Lien non envoyé", lien_retire: "Lien retiré",
  code_envoye: "Code envoyé", code_echec_envoi: "Code non envoyé", code_refuse_autre_numero: "Autre numéro saisi (aucun code)", code_faux: "Code faux ou expiré",
  acces_ouvert: "Accès ouvert", demande: "Demande de document", telechargement: "Téléchargement", refus_bloque: "Refus (blocage)",
  blocage_ajoute: "Blocage ajouté", blocage_retire: "Blocage retiré" };
const PERIODES = [["", "Toutes les dates"], ["jour", "Aujourd'hui"], ["semaine", "Cette semaine"], ["mois", "Ce mois"], ["annee", "Cette année"], ["perso", "Personnalisée"]];
const COULEUR = { en_cours: "bg-slate-100 text-slate-700", accepte: "bg-sky-100 text-sky-800", envoye: "bg-sky-100 text-sky-800", remis: "bg-emerald-100 text-emerald-800",
  lu: "bg-emerald-200 text-emerald-900", echec: "bg-red-100 text-red-800", refuse: "bg-red-100 text-red-800" };
const CHAMP = "rounded-lg border border-slate-300 p-2 text-sm";
const BOUTON = "inline-flex items-center gap-1 rounded-full px-3 py-2 text-sm font-semibold disabled:opacity-40";
const dateHeure = (t) => (t ? new Date(t).toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" }) : "—");
const ko = (t) => (t ? `${(t / 1024).toLocaleString("fr-FR", { maximumFractionDigits: 0 })} Ko` : "—");
const erreur = (e, defaut) => (typeof e?.response?.data?.detail === "string" ? e.response.data.detail : defaut);

/** Bornes « du / au » d'une période (la semaine commence le lundi ; heures en temps universel). */
function bornes(periode, du, au) {
  const jour = new Date().toISOString().slice(0, 10);
  if (periode === "jour") return { du: jour, au: jour };
  if (periode === "semaine") {
    const lundi = new Date(`${jour}T00:00:00Z`);
    lundi.setUTCDate(lundi.getUTCDate() - ((lundi.getUTCDay() + 6) % 7));
    return { du: lundi.toISOString().slice(0, 10), au: jour };
  }
  if (periode === "mois") return { du: `${jour.slice(0, 7)}-01`, au: jour };
  if (periode === "annee") return { du: `${jour.slice(0, 4)}-01-01`, au: jour };
  if (periode === "perso") return { du: du || undefined, au: au || undefined };
  return {};
}

export default function HistoriqueLiensSuivi({ releve }) {
  const [onglet, setOnglet] = useState("envois");
  const [messages, setMessages] = useState([]);
  const [lignes, setLignes] = useState([]);
  const [blocages, setBlocages] = useState([]);
  const [evenement, setEvenement] = useState("");
  const [periode, setPeriode] = useState("");
  const [du, setDu] = useState("");
  const [au, setAu] = useState("");
  const [nouveau, setNouveau] = useState({ nature: "ip", valeur: "", motif: "" });

  // Les trois lectures sont indépendantes : elles partent ensemble
  const charger = useCallback(async (annonce = false) => {
    if (annonce) toast.loading("Actualisation du suivi des liens en cours…", { id: "suivi" });
    try {
      const [m, j, b] = await Promise.all([apiClient.get(`${API}/messages`),
        apiClient.get(`${API}/journal`, { params: { evenement: evenement || undefined, ...bornes(periode, du, au) } }), apiClient.get(`${API}/blocages`)]);
      setMessages(m.data.messages || []); setLignes(j.data.lignes || []); setBlocages(b.data.blocages || []);
      if (annonce) toast.success(`${m.data.messages.length} envoi(s), ${j.data.lignes.length} ligne(s) du journal, ${b.data.blocages.length} blocage(s).`, { id: "suivi" });
    } catch (e) { if (annonce) toast.error(erreur(e, "Lecture impossible"), { id: "suivi" }); }
  }, [evenement, periode, du, au]);
  useEffect(() => { charger(); }, [charger, releve]);

  const bloquer = async (nature, valeur, motif = "") => {
    try {
      await apiClient.post(`${API}/blocages`, { nature, valeur, motif });
      toast.success("Blocage enregistré."); setNouveau({ nature: "ip", valeur: "", motif: "" }); await charger();
    } catch (e) { toast.error(erreur(e, "Blocage impossible")); }
  };
  const debloquer = async (b) => {
    try { await apiClient.delete(`${API}/blocages/${b.id}`); toast.success("Blocage retiré."); await charger(); }
    catch (e) { toast.error(erreur(e, "Retrait impossible")); }
  };

  const triM = useTri(messages, { le: (m) => m.cree_le, numero: (m) => m.numero, nom: (m) => m.nom_declare, wa: (m) => m.nom_wa, canal: (m) => m.canal, etat: (m) => m.libelle_etat, maj: (m) => m.maj_le, motif: (m) => m.erreur });
  const triB = useTri(blocages, { nature: (b) => b.nature, valeur: (b) => b.valeur, motif: (b) => b.motif, depuis: (b) => b.cree_le });
  const triJ = useTri(lignes, { le: (l) => l.le, evenement: (l) => EVENEMENTS[l.evenement] || l.evenement, client: (l) => l.client, ip: (l) => l.ip, numero: (l) => l.numero,
    wa: (l) => l.nom_wa, nom: (l) => l.nom_declare, fichier: (l) => l.nom_fichier || l.detail, format: (l) => l.format, taille: (l) => l.taille, empreinte: (l) => l.sha256 });
  const th = (t, cle, titre, droite) => <ThTri cle={cle} tri={t.tri} onTri={t.basculer} droite={droite}>{titre}</ThTri>;
  const boutonBloquer = (nature, valeur, couleur, titre) => (
    <button type="button" className={`rounded-full border px-2 py-1 text-xs font-semibold ${couleur}`}
            onClick={() => window.confirm(`${titre} ${valeur} ?`) && bloquer(nature, valeur, "depuis le journal")}><Ban className="mr-1 inline h-3 w-3" aria-hidden="true" />{titre}</button>
  );

  return (
    <div className="space-y-3 border-t pt-3" data-testid="histo-liens-suivi">
      <div className="flex flex-wrap items-center gap-2">
        <div role="tablist" className="flex gap-1">
          {[["envois", "Envois De Liens"], ["blocages", "Blocages"], ["journal", "Journal Des Accès"]].map(([cle, titre]) => (
            <button key={cle} type="button" role="tab" aria-selected={onglet === cle} onClick={() => setOnglet(cle)}
                    className={`rounded-t-lg px-3 py-2 text-sm font-semibold ${onglet === cle ? "bg-[#0A1E3D] text-white" : "bg-slate-100 text-slate-700"}`}>{titre}</button>
          ))}
        </div>
        <button type="button" className={`${BOUTON} bg-slate-100`} onClick={() => charger(true)}><RefreshCw className="h-4 w-4" />Actualiser</button>
      </div>

      {onglet === "envois" && (
        <div className="max-h-96 overflow-auto">
          <table className="min-w-full text-xs">
            <thead><tr className="text-left">{th(triM, "le", "Envoyé Le")}{th(triM, "numero", "Numéro WhatsApp")}{th(triM, "nom", "Nom Déclaré")}{th(triM, "wa", "Nom Affiché WhatsApp")}{th(triM, "canal", "Mode")}{th(triM, "etat", "État De Remise")}{th(triM, "maj", "Mis À Jour")}{th(triM, "motif", "Motif")}</tr></thead>
            <tbody>
              {triM.lignes.map((m) => (
                <tr key={m.id} className="border-t">
                  <td className="whitespace-nowrap p-2">{dateHeure(m.cree_le)}</td><td className="p-2">+{m.numero}</td><td className="p-2">{m.nom_declare || "—"}</td><td className="p-2">{m.nom_wa || "—"}</td>
                  <td className="p-2">{m.canal === "modele" ? "Modèle" : "Texte libre"}</td>
                  <td className="p-2"><span className={`rounded-full px-2 py-0.5 font-semibold ${COULEUR[m.etat] || ""}`}>{m.libelle_etat}</span></td>
                  <td className="whitespace-nowrap p-2">{dateHeure(m.maj_le)}</td><td className="p-2 text-red-700">{m.erreur}</td>
                </tr>
              ))}
              {!messages.length && <tr><td colSpan={8} className="p-3 text-slate-500">Aucun envoi de lien.</td></tr>}
            </tbody>
          </table>
        </div>
      )}

      {onglet === "blocages" && (
        <div className="space-y-2">
          <div className="flex flex-wrap items-end gap-2">
            <label className="text-xs">Type<select className={`${CHAMP} block`} value={nouveau.nature} onChange={(e) => setNouveau({ ...nouveau, nature: e.target.value })}><option value="ip">Adresse IP</option><option value="numero">Numéro WhatsApp</option></select></label>
            <label className="text-xs">{nouveau.nature === "ip" ? "Adresse IP" : "Numéro"}<input className={`${CHAMP} block`} value={nouveau.valeur} placeholder={nouveau.nature === "ip" ? "ex. 41.138.0.1" : "ex. 70 11 22 33"} onChange={(e) => setNouveau({ ...nouveau, valeur: e.target.value })} /></label>
            <label className="text-xs">Motif (facultatif)<input className={`${CHAMP} block`} value={nouveau.motif} maxLength={200} onChange={(e) => setNouveau({ ...nouveau, motif: e.target.value })} /></label>
            <button type="button" className={`${BOUTON} bg-red-600 text-white`} disabled={nouveau.valeur.trim().length < 3} onClick={() => bloquer(nouveau.nature, nouveau.valeur.trim(), nouveau.motif)}><Ban className="h-4 w-4" />Bloquer</button>
          </div>
          <div className="max-h-72 overflow-auto">
            <table className="min-w-full text-xs">
              <thead><tr className="text-left">{th(triB, "nature", "Type")}{th(triB, "valeur", "Valeur")}{th(triB, "motif", "Motif")}{th(triB, "depuis", "Depuis")}<th /></tr></thead>
              <tbody>
                {triB.lignes.map((b) => (
                  <tr key={b.id} className="border-t"><td className="p-2">{b.nature === "ip" ? "Adresse IP" : "Numéro"}</td><td className="p-2 font-mono">{b.valeur}</td><td className="p-2">{b.motif || "—"}</td><td className="p-2">{dateHeure(b.cree_le)}</td>
                    <td className="p-2"><button type="button" className={`${BOUTON} bg-slate-100`} onClick={() => debloquer(b)}><Unlock className="h-4 w-4" />Débloquer</button></td></tr>
                ))}
                {!blocages.length && <tr><td colSpan={5} className="p-3 text-slate-500">Aucun blocage.</td></tr>}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {onglet === "journal" && (
        <div className="space-y-2">
          <div className="flex flex-wrap items-end gap-2">
            <label className="text-xs">Évènement<select className={`${CHAMP} block`} value={evenement} onChange={(e) => setEvenement(e.target.value)}><option value="">Tous les évènements</option>{Object.entries(EVENEMENTS).map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></label>
            <label className="text-xs">Période<select className={`${CHAMP} block`} value={periode} onChange={(e) => setPeriode(e.target.value)}>{PERIODES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></label>
            {periode === "perso" && <>
              <label className="text-xs">Du<input type="date" className={`${CHAMP} block`} value={du} max={au || undefined} onChange={(e) => setDu(e.target.value)} /></label>
              <label className="text-xs">Au<input type="date" className={`${CHAMP} block`} value={au} min={du || undefined} onChange={(e) => setAu(e.target.value)} /></label>
            </>}
          </div>
          <p className="text-xs text-slate-500">{lignes.length} ligne(s){lignes.length >= 500 ? " (les 500 plus récentes : réduisez la période)" : ""}.</p>
          <div className="max-h-96 overflow-auto">
            <table className="min-w-full text-xs">
              <thead><tr className="text-left">{th(triJ, "le", "Date Et Heure")}{th(triJ, "evenement", "Évènement")}{th(triJ, "client", "Clinique")}{th(triJ, "ip", "Adresse IP")}{th(triJ, "numero", "Numéro WhatsApp")}{th(triJ, "wa", "Nom Affiché WhatsApp")}{th(triJ, "nom", "Nom Déclaré")}{th(triJ, "fichier", "Fichier / Détail")}{th(triJ, "format", "Format")}{th(triJ, "taille", "Taille", true)}{th(triJ, "empreinte", "Empreinte")}<th /></tr></thead>
              <tbody>
                {triJ.lignes.map((l, i) => (
                  <tr key={`${l.le}-${i}`} className="border-t">
                    <td className="whitespace-nowrap p-2">{dateHeure(l.le)}</td>
                    <td className="p-2"><span className={`rounded-full px-2 py-0.5 ${l.ok === false ? "bg-red-50 text-red-700" : "bg-emerald-50 text-emerald-700"}`}>{EVENEMENTS[l.evenement] || l.evenement}</span></td>
                    <td className="p-2">{l.client || "—"}</td><td className="p-2 font-mono">{l.ip || "—"}</td><td className="p-2 font-mono">{l.numero || "—"}</td><td className="p-2">{l.nom_wa || "—"}</td><td className="p-2">{l.nom_declare || "—"}</td>
                    <td className="break-all p-2">{l.nom_fichier || l.detail || "—"}</td><td className="p-2">{l.format ? l.format.toUpperCase() : "—"}</td>
                    <td className="p-2 text-right tabular-nums">{ko(l.taille)}</td><td className="p-2 font-mono" title={l.sha256 || ""}>{l.sha256 ? `${l.sha256.slice(0, 8)}…${l.sha256.slice(-6)}` : "—"}</td>
                    <td className="whitespace-nowrap p-2">
                      {l.ip && boutonBloquer("ip", l.ip, "border-red-300 text-red-700", "Bloquer l'IP")}{" "}
                      {l.numero && boutonBloquer("numero", l.numero, "border-orange-300 text-orange-700", "Bloquer le numéro")}
                    </td>
                  </tr>
                ))}
                {!lignes.length && <tr><td colSpan={12} className="p-3 text-slate-500">Aucune ligne.</td></tr>}
              </tbody>
              {lignes.length > 0 && <tfoot><tr className="border-t-2 bg-slate-50 font-semibold"><td className="p-2" colSpan={9}>{lignes.length} ligne(s)</td><td className="p-2 text-right tabular-nums">{ko(lignes.reduce((s, l) => s + (l.taille || 0), 0))}</td><td colSpan={2} /></tr></tfoot>}
            </table>
          </div>
          <p className="text-xs text-slate-500">« Nom déclaré » = identité de la fiche ; le numéro est prouvé par le code reçu. Journal gardé 90 jours.</p>
        </div>
      )}
    </div>
  );
}
