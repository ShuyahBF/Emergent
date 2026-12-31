/*
  Lot 689 — page du lien envoyé à un numéro autorisé : /historique/:jeton
    1. Son numéro WhatsApp → code reçu par WhatsApp.
    2. Clinique, période, type et format → la demande part vers un poste de la clinique.
    3. Le fichier apparaît dans la liste : la personne décide de le télécharger (gardé 24 h).
  API : /public/historique-lien/{jeton} (backend/routes/historique_distant.py).
*/
import React, { useCallback, useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import { Download, KeyRound, LogIn, RefreshCw, Send, Smartphone } from "lucide-react";
import { toast } from "sonner";
import { apiClient } from "@/lib/api";

const ETATS = { attente: "⏳ En attente d'un poste", prise: "⚙️ En production", terminee: "✅ Prêt", echec: "❌ Échec", expiree: "⌛ Expirée" };
const TYPES = ["Toutes les pièces", "Reçus de caisse", "Factures d'hospitalisation"];
const erreurDe = (e, defaut) => (typeof e?.response?.data?.detail === "string" ? e.response.data.detail : defaut);
const jour = (t) => (t ? t.split("-").reverse().join("/") : "");
const saisie = "mt-1 w-full rounded-md border border-slate-300 bg-white px-3 py-3 text-base text-black focus:outline-none focus:ring-2 focus:ring-[#1E90FF]";
const libelle = "block text-sm font-bold text-[#0A1E3D]";
const plein = "inline-flex w-full items-center justify-center gap-2 rounded-md bg-[#1E90FF] px-4 py-3 font-semibold text-white disabled:opacity-40";

export default function HistoriqueLien() {
  const { jeton } = useParams();
  const base = `/public/historique-lien/${jeton}`;
  const garde = `historique-numero-${jeton.slice(-12)}`;       // mémoire de l'onglet : le numéro saisi, jamais le code
  const [infos, setInfos] = useState(null);
  const [erreur, setErreur] = useState("");
  const [telephone, setTelephone] = useState(() => sessionStorage.getItem(garde) || "");
  const [code, setCode] = useState("");
  const [codeDemande, setCodeDemande] = useState(() => !!sessionStorage.getItem(garde));
  const [session, setSession] = useState("");
  const [moi, setMoi] = useState(null);
  const [occupe, setOccupe] = useState(false);
  const aujourdHui = new Date().toISOString().slice(0, 10);
  const [demande, setDemande] = useState({ client: "", debut: aujourdHui, fin: aujourdHui, type: 0, format: "excel", details: false });

  useEffect(() => {
    apiClient.get(base).then((r) => setInfos(r.data)).catch((e) => setErreur(erreurDe(e, "Lien inutilisable")));
  }, [base]);

  const entetes = useCallback((extra = {}) => ({ headers: { "X-Historique-Session": session }, ...extra }), [session]);
  const lire = useCallback(async () => {
    if (!session) return;
    try {
      const { data } = await apiClient.get(`${base}/moi`, entetes());
      setMoi(data);
      setDemande((d) => (d.client ? d : { ...d, client: data.clients[0] || "" }));
    } catch (e) { if (e?.response?.status === 401) { setSession(""); setMoi(null); setCodeDemande(false); toast.error("Session expirée : redemandez un code"); } }
  }, [base, session, entetes]);
  useEffect(() => { lire(); }, [lire]);
  // Tant qu'une demande attend ou est en production, la liste se relit toutes les 5 secondes
  const enAttente = (moi?.demandes || []).some((d) => d.etat === "attente" || d.etat === "prise");
  useEffect(() => {
    if (!enAttente) return undefined;
    const t = setInterval(lire, 5000);
    return () => clearInterval(t);
  }, [enAttente, lire]);

  const faire = async (attente, action) => {
    setOccupe(true);
    const t = toast.loading(attente);
    try { toast.success(await action(), { id: t }); } catch (e) { toast.error(erreurDe(e, "Impossible pour le moment"), { id: t }); }
    setOccupe(false);
  };
  const demanderCode = () => faire("Envoi du code en cours…", async () => {
    await apiClient.post(`${base}/code`, { telephone });
    sessionStorage.setItem(garde, telephone);
    setCodeDemande(true);
    return "Si ce numéro est celui du lien, un code vient de lui être envoyé sur WhatsApp";
  });
  const valider = () => faire("Vérification en cours…", async () => {
    const { data } = await apiClient.post(`${base}/verification`, { telephone, code });
    sessionStorage.removeItem(garde);
    setSession(data.session);
    return "Accès ouvert";
  });
  const demander = () => faire("Envoi de la demande en cours…", async () => {
    try { await apiClient.post(`${base}/demandes`, demande, entetes()); } finally { await lire(); }
    return "Demande envoyée : la liste se met à jour toute seule";
  });
  const actualiser = () => faire("Lecture en cours…", async () => { await lire(); return "Liste actualisée"; });
  const telecharger = (d) => faire("Téléchargement en cours…", async () => {
    const r = await apiClient.get(`${base}/demandes/${d.id}/fichier`, entetes({ responseType: "blob" }));
    const a = document.createElement("a");
    a.href = URL.createObjectURL(r.data);
    a.download = d.nom_fichier;
    document.body.appendChild(a);
    a.click();
    a.remove();
    return `Téléchargement de ${d.nom_fichier}`;
  });
  const champ = (cle, valeur) => setDemande((d) => ({ ...d, [cle]: valeur }));

  return (
    <main className="mx-auto min-h-screen max-w-md space-y-4 bg-[#F8FAFC] p-4" data-testid="historique-lien">
      <h1 className="text-xl font-bold text-[#0A1E3D]">Historique Des Documents De Caisse</h1>
      {erreur && <p role="alert" className="font-semibold text-red-700">{erreur}</p>}
      {infos && <p className="text-sm text-slate-600">Lien personnel valable jusqu'au {new Date(infos.expire_le).toLocaleDateString("fr-FR")}</p>}

      {infos && !session && (
        <div className="space-y-3">
          <label className={libelle}><Smartphone className="mr-1 inline h-4 w-4 text-[#1E90FF]" aria-hidden="true" />Votre numéro WhatsApp *
            <input className={saisie} inputMode="tel" value={telephone} onChange={(e) => setTelephone(e.target.value)} placeholder="70 00 00 00" data-testid="telephone" /></label>
          <button type="button" className={plein} disabled={occupe || telephone.trim().length < 6} onClick={demanderCode}><Send className="h-4 w-4" aria-hidden="true" />Recevoir Un Code</button>
          {codeDemande && (
            <>
              <label className={libelle}><KeyRound className="mr-1 inline h-4 w-4 text-[#1E90FF]" aria-hidden="true" />Code reçu *
                <input className={saisie} inputMode="numeric" value={code} onChange={(e) => setCode(e.target.value)} data-testid="code" /></label>
              <button type="button" className={plein} disabled={occupe || code.trim().length < 4} onClick={valider}><LogIn className="h-4 w-4" aria-hidden="true" />Valider</button>
            </>
          )}
        </div>
      )}

      {session && moi && (
        <div className="space-y-3">
          <p className="text-sm text-slate-700">{moi.identite} · {moi.utilisees} demande(s) sur {moi.par_jour} aujourd'hui</p>
          <label className={libelle}>Clinique *
            <select className={saisie} value={demande.client} onChange={(e) => champ("client", e.target.value)}>
              {moi.clients.map((c) => <option key={c} value={c}>{c}</option>)}
            </select></label>
          <div className="grid grid-cols-2 gap-2">
            <label className={libelle}>Du *<input type="date" className={saisie} value={demande.debut} onChange={(e) => champ("debut", e.target.value)} /></label>
            <label className={libelle}>Au *<input type="date" className={saisie} value={demande.fin} onChange={(e) => champ("fin", e.target.value)} /></label>
          </div>
          <label className={libelle}>Pièces
            <select className={saisie} value={demande.type} onChange={(e) => champ("type", Number(e.target.value))}>
              {TYPES.map((t, i) => <option key={t} value={i}>{t}</option>)}
            </select></label>
          <label className={libelle}>Format
            <select className={saisie} value={demande.format} onChange={(e) => champ("format", e.target.value)}>
              <option value="excel">Excel</option><option value="pdf">PDF</option>
            </select></label>
          {moi.avec_details && (
            <label className="flex items-center gap-2 text-sm font-bold text-[#0A1E3D]"><input type="checkbox" className="h-5 w-5" checked={demande.details} onChange={(e) => champ("details", e.target.checked)} />Avec les détails des pièces</label>
          )}
          {moi.blocage && <p className="text-sm font-semibold text-amber-800">Demande impossible pour l'instant : {moi.blocage}</p>}
          <button type="button" className={plein} disabled={occupe || !demande.client || !!moi.blocage} onClick={demander} data-testid="demander"><Send className="h-4 w-4" aria-hidden="true" />Demander Le Document</button>
          <button type="button" className="inline-flex items-center gap-2 text-sm font-semibold text-[#1E90FF]" disabled={occupe} onClick={actualiser}><RefreshCw className="h-4 w-4" aria-hidden="true" />Actualiser</button>
          <ul className="space-y-2">
            {moi.demandes.map((d) => (
              <li key={d.id} className="rounded-md border border-slate-200 bg-white p-3 text-sm text-black">
                <p className="font-bold text-[#0A1E3D]">{d.client} · {jour(d.debut)} → {jour(d.fin)}</p>
                <p>{TYPES[d.type]} · {d.format === "pdf" ? "PDF" : "Excel"}{d.details ? " · avec détails" : ""}</p>
                <p>{ETATS[d.etat]}</p>
                {d.erreur && <p className="text-red-700">{d.erreur}</p>}
                {d.etat === "terminee" && (
                  <button type="button" disabled={occupe} onClick={() => telecharger(d)} className="mt-2 inline-flex items-center gap-2 rounded-md bg-emerald-600 px-3 py-2 font-semibold text-white disabled:opacity-40"><Download className="h-4 w-4" aria-hidden="true" />Télécharger</button>
                )}
              </li>
            ))}
            {!moi.demandes.length && <li className="text-sm text-slate-500">Aucune demande sur les dernières 24 heures.</li>}
          </ul>
        </div>
      )}
    </main>
  );
}
