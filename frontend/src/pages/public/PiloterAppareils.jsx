// Lot 700 — « Piloter mes appareils » : l'abonné s'identifie par son numéro WhatsApp et un code, voit ses appareils rattachés
// et prend la main sur l'un d'eux (la personne présente devant l'appareil doit accepter). Même console que le support.
import React, { useCallback, useEffect, useRef, useState } from "react";
import axios from "axios";
import { History, LogOut, MonitorSmartphone, RefreshCw, Smartphone } from "lucide-react";
import { toast } from "sonner";
import ControleDistance from "@/components/ControleDistance";
import JournalCad from "@/components/controleDistance/JournalCad";
import { apiClient } from "@/lib/api";

const CLE = "cad_pilote";   // jeton de 12 h, gardé pour la durée de l'onglet seulement
const api = axios.create({ baseURL: `${apiClient.defaults.baseURL}/cad/pilote` });
api.interceptors.request.use((c) => { c.headers["X-CaD-Pilote"] = sessionStorage.getItem(CLE) || ""; return c; });
const detail = (e, defaut) => (typeof e?.response?.data?.detail === "string" ? e.response.data.detail : defaut);
const champ = "mt-1 w-full rounded-lg border border-slate-300 px-3 py-3 text-base focus:border-blue-500 focus:outline-none";
const principal = "flex w-full items-center justify-center gap-2 rounded-lg bg-[#1E90FF] px-4 py-3 text-sm font-bold text-white disabled:bg-slate-300";

export default function PiloterAppareils() {
  const [jeton, setJeton] = useState(() => sessionStorage.getItem(CLE) || "");
  const [telephone, setTelephone] = useState("");
  const [code, setCode] = useState("");
  const [codeDemande, setCodeDemande] = useState(false);
  const [donnees, setDonnees] = useState(null);
  const [choisi, setChoisi] = useState(null);
  const [occupe, setOccupe] = useState(false);
  const enCoursRef = useRef(false);
  const [journalOuvert, setJournalOuvert] = useState(false);   // lot 702 : « Mon Activité »

  const quitter = useCallback((avertir = false) => {
    sessionStorage.removeItem(CLE); setJeton(""); setDonnees(null); setChoisi(null); setCodeDemande(false); setCode("");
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
    try { const r = await api.post("/entrer", { telephone, code }); sessionStorage.setItem(CLE, r.data.jeton); setJeton(r.data.jeton); }
    catch (err) { toast.error(detail(err, "Code refusé")); } finally { setOccupe(false); }
  };
  const sortir = async () => { try { await api.post("/sortir"); } catch { /* déjà fermé */ } quitter(); };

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
                <button type="submit" disabled={occupe || code.length < 6} className={`${principal} mt-3 !bg-emerald-700 disabled:!bg-slate-300`}>✔️ Entrer</button>
              </form>
            )}
            <p className="mt-3 text-xs text-slate-600">Ne donnez jamais ce code à quelqu'un qui vous appelle : il permet de prendre la main sur vos appareils.</p>
          </div>
        )}

        {jeton && (
          <>
            <p className="mt-1 text-sm text-slate-600">{donnees ? `${donnees.compte.nom} · ${donnees.appareils.length} appareil(s)` : "Patientez…"}</p>
            <div className="boutons-distincts mt-3 flex gap-2">
              <button type="button" onClick={() => charger(true)} className="inline-flex items-center gap-1 rounded-full bg-sky-600 px-4 py-2 text-xs font-bold text-white"><RefreshCw className="h-4 w-4" aria-hidden="true" />Actualiser</button>
              <button type="button" onClick={() => setJournalOuvert((v) => !v)} aria-expanded={journalOuvert} className="inline-flex items-center gap-1 rounded-full bg-emerald-700 px-4 py-2 text-xs font-bold text-white"><History className="h-4 w-4" aria-hidden="true" />Mon Activité</button>
              <button type="button" onClick={sortir} className="inline-flex items-center gap-1 rounded-full bg-slate-600 px-4 py-2 text-xs font-bold text-white"><LogOut className="h-4 w-4" aria-hidden="true" />Sortir</button>
            </div>
            {journalOuvert && <JournalCad client={api} url="/journal" />}
            <ul className="mt-3 space-y-2">
              {(donnees?.appareils || []).map((a) => (
                <li key={a.poste_id} className="flex items-center gap-3 rounded-2xl bg-white p-3 shadow-sm ring-1 ring-slate-200">
                  <Smartphone className="h-8 w-8 shrink-0 text-[#1E90FF]" aria-hidden="true" />
                  <div className="min-w-0 flex-1">
                    <p className="truncate font-bold text-[#0A1E3D]">{a.nom}</p>
                    <p className="truncate text-xs text-slate-600">{a.modele} · Android {a.android}</p>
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
          </>
        )}
      </main>
  );
}
