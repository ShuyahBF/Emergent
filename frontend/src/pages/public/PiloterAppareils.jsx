// Lot 700 — « Piloter mes appareils » : l'abonné s'identifie par son numéro WhatsApp et un code, voit ses appareils rattachés
// et prend la main sur l'un d'eux (la personne présente devant l'appareil doit accepter). Même console que le support.
import React, { useCallback, useEffect, useRef, useState } from "react";
import axios from "axios";
import { Download, History, KeyRound, LogOut, Monitor, MonitorSmartphone, PlusCircle, RefreshCw, Smartphone } from "lucide-react";
import { toast } from "sonner";
import ControleDistance from "@/components/ControleDistance";
import JournalCad from "@/components/controleDistance/JournalCad";
import { apiClient } from "@/lib/api";

const CLE = "cad_pilote";   // jeton : 10 jours sur un poste mémorisé, sinon 12 h et jusqu'à la fermeture de l'onglet
const lireJeton = () => sessionStorage.getItem(CLE) || localStorage.getItem(CLE) || "";
const effacerJeton = () => { sessionStorage.removeItem(CLE); localStorage.removeItem(CLE); };
const nomDuPoste = () => {
  const a = navigator.userAgent;
  const systeme = /Android/.test(a) ? "Android" : /iPhone|iPad/.test(a) ? "iPhone" : /Windows/.test(a) ? "Windows" : /Mac/.test(a) ? "Mac" : "Autre";
  const logiciel = window.SawaliAndroid ? "Application SAWALI" : /Edg\//.test(a) ? "Edge" : /Chrome/.test(a) ? "Chrome" : /Firefox/.test(a) ? "Firefox" : "Navigateur";
  return `${logiciel} · ${systeme}`;
};
const api = axios.create({ baseURL: `${apiClient.defaults.baseURL}/cad/pilote` });
api.interceptors.request.use((c) => { c.headers["X-CaD-Pilote"] = lireJeton(); return c; });
const detail = (e, defaut) => (typeof e?.response?.data?.detail === "string" ? e.response.data.detail : defaut);
const champ = "mt-1 w-full rounded-lg border border-slate-300 px-3 py-3 text-base focus:border-blue-500 focus:outline-none";
const principal = "flex w-full items-center justify-center gap-2 rounded-lg bg-[#1E90FF] px-4 py-3 text-sm font-bold text-white disabled:bg-slate-300";

export default function PiloterAppareils() {
  const [jeton, setJeton] = useState(lireJeton);
  const [memoriser, setMemoriser] = useState(true);    // lot 704 : poste mémorisé 10 jours
  const [ajout, setAjout] = useState(null);            // code d'ajout d'un appareil
  const [postes, setPostes] = useState(null);          // postes mémorisés
  const [telephone, setTelephone] = useState("");
  const [code, setCode] = useState("");
  const [codeDemande, setCodeDemande] = useState(false);
  const [donnees, setDonnees] = useState(null);
  const [choisi, setChoisi] = useState(null);
  const [occupe, setOccupe] = useState(false);
  const enCoursRef = useRef(false);
  const [journalOuvert, setJournalOuvert] = useState(false);   // lot 702 : « Mon Activité »

  const quitter = useCallback((avertir = false) => {
    effacerJeton(); setJeton(""); setAjout(null); setPostes(null); setDonnees(null); setChoisi(null); setCodeDemande(false); setCode("");
    if (avertir) toast.info("Accès expiré : saisissez un nouveau code.");
  }, []);

  const charger = useCallback(async (annonce = false) => {
    if (enCoursRef.current) return;
    enCoursRef.current = true;
    const t = annonce ? toast.loading("Actualisation en cours…") : null;
    try {
      const r = await api.get("/appareils");
      setDonnees(r.data);
      if (annonce) toast.success(`${r.data.appareils.length} appareil(s) relu(s)`, { id: t });
    } catch (e) {
      if (t) toast.dismiss(t);
      if (e?.response?.status === 401) quitter(true); else if (annonce) toast.error(detail(e, "Lecture impossible"));
    } finally { enCoursRef.current = false; }
  }, [quitter]);

  // Liste relue toutes les 30 secondes tant qu'aucune prise en main n'est ouverte
  useEffect(() => {
    if (!jeton || choisi) return undefined;
    charger();
    const m = setInterval(() => charger(), 30000);
    return () => clearInterval(m);
  }, [jeton, choisi, charger]);

  const demanderCode = async (e) => {
    e.preventDefault(); setOccupe(true);
    try { const r = await api.post("/code", { telephone }); toast.success(r.data.message); setCodeDemande(true); }
    catch (err) { toast.error(detail(err, "Demande impossible")); } finally { setOccupe(false); }
  };
  const entrer = async (e) => {
    e.preventDefault(); setOccupe(true);
    try {
      const r = await api.post("/entrer", { telephone, code, memoriser, poste: nomDuPoste() });
      (memoriser ? localStorage : sessionStorage).setItem(CLE, r.data.jeton); setJeton(r.data.jeton);
    }
    catch (err) { toast.error(detail(err, "Code refusé")); } finally { setOccupe(false); }
  };
  const sortir = async () => { try { await api.post("/sortir"); } catch { /* déjà fermé */ } quitter(); };

  const ajouterAppareil = async () => {
    try { const r = await api.post("/code-ajout"); setAjout(r.data); }
    catch (err) { toast.error(detail(err, "Code impossible")); }
  };
  const voirPostes = async () => {
    if (postes) { setPostes(null); return; }
    try { const r = await api.get("/postes-memorises"); setPostes(r.data.postes); }
    catch (err) { toast.error(detail(err, "Lecture impossible")); }
  };
  const oublier = async (p) => {
    if (!window.confirm(`Oublier le poste « ${p.libelle || "sans nom"} » ? Il redemandera un code WhatsApp.`)) return;
    try {
      await api.delete(`/postes-memorises/${p.id}`);
      if (p.courant) { quitter(); return; }
      setPostes((l) => (l || []).filter((x) => x.id !== p.id)); toast.success("Poste oublié");
    } catch (err) { toast.error(detail(err, "Impossible")); }
  };

  if (choisi) {
    return (
      <div className="fixed inset-0 bg-[#0E1F3D]">
        <ControleDistance posteId={choisi.poste_id} posteNom={choisi.nom} api={api} abonne onClose={() => setChoisi(null)} />
      </div>
    );
  }

  // L'identité SAWALI (logo, adresse officielle) est ajoutée autour de la page par App.js (pages ouvertes par un lien)
  return (
      <main className="mx-auto max-w-xl px-4 py-6">
        <h1 className="flex items-center gap-2 text-xl font-bold text-[#0A1E3D]"><MonitorSmartphone className="h-6 w-6 text-[#1E90FF]" aria-hidden="true" />Piloter Mes Appareils</h1>

        {!jeton && (
          <div className="mt-4 rounded-2xl border-l-4 border-[#1E90FF] bg-white p-4 shadow-sm">
            <form onSubmit={demanderCode}>
              <label className="text-sm font-bold text-[#0A1E3D]">Numéro WhatsApp de l'abonnement *
                <input required inputMode="tel" className={champ} value={telephone} onChange={(e) => setTelephone(e.target.value)} placeholder="+226 70 00 00 00" />
              </label>
              <button type="submit" disabled={occupe || telephone.trim().length < 8} className={`${principal} mt-3`}>
                {codeDemande ? "🔁 Renvoyer Un Code" : "✉️ Recevoir Le Code"}
              </button>
            </form>
            {codeDemande && (
              <form onSubmit={entrer} className="mt-4">
                <label className="text-sm font-bold text-[#0A1E3D]">Code reçu sur WhatsApp *
                  <input required inputMode="numeric" autoComplete="one-time-code" maxLength={6} className={champ} value={code} onChange={(e) => setCode(e.target.value)} />
                </label>
                <label className="mt-3 flex items-start gap-2 text-sm text-[#0A1E3D]">
                  <input type="checkbox" className="mt-1 h-4 w-4" checked={memoriser} onChange={(e) => setMemoriser(e.target.checked)} />
                  <span><b>Mémoriser ce poste pendant 10 jours</b> (plus de code WhatsApp). Décochez sur un appareil qui n'est pas à vous.</span>
                </label>
                <button type="submit" disabled={occupe || code.length < 6} className={`${principal} mt-3 !bg-emerald-700 disabled:!bg-slate-300`}>✔️ Entrer</button>
              </form>
            )}
            <p className="mt-3 text-xs text-slate-600">Ne donnez jamais ce code à quelqu'un qui vous appelle : il permet de prendre la main sur vos appareils.</p>
          </div>
        )}

        {jeton && (
          <>
            <p className="mt-1 text-sm text-slate-600">{donnees ? `${donnees.compte.nom} · ${donnees.appareils.length} appareil(s)` : "Patientez…"}</p>
            <div className="boutons-distincts mt-3 flex flex-wrap gap-2">
              <button type="button" onClick={() => charger(true)} className="inline-flex items-center gap-1 rounded-full bg-sky-600 px-4 py-2 text-xs font-bold text-white"><RefreshCw className="h-4 w-4" aria-hidden="true" />Actualiser</button>
              <button type="button" onClick={() => setJournalOuvert((v) => !v)} aria-expanded={journalOuvert} className="inline-flex items-center gap-1 rounded-full bg-emerald-700 px-4 py-2 text-xs font-bold text-white"><History className="h-4 w-4" aria-hidden="true" />Mon Activité</button>
              <button type="button" onClick={ajouterAppareil} className="inline-flex items-center gap-1 rounded-full bg-[#1E90FF] px-4 py-2 text-xs font-bold text-white"><PlusCircle className="h-4 w-4" aria-hidden="true" />Ajouter Un Appareil</button>
              <button type="button" onClick={voirPostes} aria-expanded={Boolean(postes)} className="inline-flex items-center gap-1 rounded-full bg-indigo-700 px-4 py-2 text-xs font-bold text-white"><KeyRound className="h-4 w-4" aria-hidden="true" />Postes Mémorisés</button>
              <button type="button" onClick={sortir} className="inline-flex items-center gap-1 rounded-full bg-slate-600 px-4 py-2 text-xs font-bold text-white"><LogOut className="h-4 w-4" aria-hidden="true" />Sortir</button>
            </div>
            {ajout && (
              <div className="mt-3 rounded-2xl border-l-4 border-[#1E90FF] bg-white p-4 text-sm text-[#0A1E3D] shadow-sm" data-testid="code-ajout">
                <p>Sur le nouvel appareil, ouvrez SAWALI Assistance et saisissez le numéro <b>{ajout.telephone}</b> et ce code :</p>
                <p className="my-2 text-center font-mono text-3xl font-bold tracking-widest text-blue-800">{ajout.code}</p>
                <p className="text-xs text-slate-600">Valable 10 minutes, une seule fois. Aucun message WhatsApp n'est envoyé.</p>
                <button type="button" onClick={() => { setAjout(null); charger(true); }} className="mt-2 rounded-full bg-slate-600 px-4 py-1.5 text-xs font-bold text-white">✖️ Fermer</button>
              </div>
            )}
            {postes && (
              <ul className="mt-3 space-y-1" data-testid="postes-memorises">
                {postes.map((p) => (
                  <li key={p.id || p.cree_le} className="flex items-center gap-2 rounded-xl bg-white p-2 text-xs ring-1 ring-slate-200">
                    <span className="min-w-0 flex-1 text-[#0A1E3D]"><b>{p.libelle || "Poste"}{p.courant ? " (celui-ci)" : ""}</b>
                      <span className="block text-slate-600">valable jusqu'au {new Date(p.expire_le).toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" })}</span></span>
                    <button type="button" onClick={() => oublier(p)} className="rounded-full bg-rose-600 px-3 py-1.5 font-bold text-white">🗑️ Oublier</button>
                  </li>
                ))}
              </ul>
            )}
            {journalOuvert && <JournalCad client={api} url="/journal" />}
            <ul className="mt-3 space-y-2">
              {(donnees?.appareils || []).map((a) => (
                <li key={a.poste_id} className="flex items-center gap-3 rounded-2xl bg-white p-3 shadow-sm ring-1 ring-slate-200">
                  {a.systeme === "windows"
                    ? <Monitor className="h-8 w-8 shrink-0 text-[#1E90FF]" aria-label="Ordinateur" />
                    : <Smartphone className="h-8 w-8 shrink-0 text-[#1E90FF]" aria-label="Téléphone ou tablette" />}
                  <div className="min-w-0 flex-1">
                    <p className="truncate font-bold text-[#0A1E3D]">{a.nom}</p>
                    <p className="truncate text-xs text-slate-600">{a.systeme === "windows" ? `PC Windows ${a.android}` : `${a.modele} · Android ${a.android}`}</p>
                    <p className={`mt-0.5 flex items-center gap-1 text-xs font-bold ${a.en_ligne ? "text-emerald-700" : "text-rose-700"}`}>
                      <span className={`h-2.5 w-2.5 rounded-full ${a.en_ligne ? "bg-emerald-600" : "bg-rose-600"}`} />{a.en_ligne ? "En ligne" : "Hors ligne"}
                    </p>
                  </div>
                  <button type="button" onClick={() => setChoisi(a)} title="Prendre la main" aria-label={`Prendre la main sur ${a.nom}`}
                          className="grid h-12 w-12 shrink-0 place-items-center rounded-full bg-[#1E90FF] text-white"><MonitorSmartphone className="h-5 w-5" /></button>
                </li>
              ))}
              {donnees && !donnees.appareils.length && <li className="rounded-2xl bg-white p-4 text-center text-sm text-slate-500">Aucun appareil rattaché : installez « SAWALI Assistance » sur l'appareil à aider.</li>}
            </ul>
            {/* Lot 705 : version Windows (service) à installer sur les ordinateurs de l'abonné */}
            <a href="/telechargements/SawaliAssistance.exe" download className="mt-3 flex items-center justify-center gap-2 rounded-lg border border-[#1E90FF] bg-white px-4 py-3 text-sm font-bold text-[#0A1E3D]">
              <Download className="h-4 w-4" aria-hidden="true" />Télécharger Pour Un PC Windows
            </a>
            <p className="mt-1 text-xs text-slate-600">Windows 10 ou 11 (64 bits) et « .NET 8 Desktop Runtime » (Windows propose de l'installer). Android : ShuyahStore.</p>
          </>
        )}
      </main>
  );
}
