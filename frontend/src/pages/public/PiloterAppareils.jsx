// Lot 700 — « Piloter mes appareils » : l'abonné s'identifie par son numéro WhatsApp et un code, voit ses appareils rattachés
// et prend la main sur l'un d'eux (la personne présente devant l'appareil doit accepter). Même console que le support.
import React, { useCallback, useEffect, useRef, useState } from "react";
import axios from "axios";
import { Check, Download, History, KeyRound, LogOut, Monitor, MonitorSmartphone, PlusCircle, RefreshCw, Send, Smartphone, Trash2, X } from "lucide-react";
import { toast } from "sonner";
import ControleDistance from "@/components/ControleDistance";
import JournalCad from "@/components/controleDistance/JournalCad";
import Picto from "@/components/controleDistance/Picto";
import TelesMur from "@/components/controleDistance/TelesMur";
import { apiClient } from "@/lib/api";

const CLE_LISTE = "cad_liste";
const CLE = "cad_pilote";   // jeton : 10 jours sur un poste mémorisé, sinon 12 h et jusqu'à la fermeture de l'onglet
const lireJeton = () => sessionStorage.getItem(CLE) || localStorage.getItem(CLE) || "";
const effacerJeton = () => { [sessionStorage, localStorage].forEach((m) => { m.removeItem(CLE); m.removeItem(CLE_LISTE); }); };
// Lot 706 : la dernière liste connue est gardée à côté du jeton (même mémoire) pour s'afficher tout de suite
const memoireDuJeton = () => (localStorage.getItem(CLE) ? localStorage : sessionStorage);
const listeGardee = () => { try { return JSON.parse(memoireDuJeton().getItem(CLE_LISTE) || "null"); } catch { return null; } };
const garderListe = (d) => { try { memoireDuJeton().setItem(CLE_LISTE, JSON.stringify(d)); } catch { /* mémoire pleine : sans importance */ } };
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

// Onglets de la page : un par domaine
const ONGLETS = [
  ["appareils", "Appareils", MonitorSmartphone],
  ["activite", "Mon Activité", History],
  ["ajouter", "Ajouter", PlusCircle],
  ["acces", "Accès", KeyRound],
];

export default function PiloterAppareils() {
  const [jeton, setJeton] = useState(lireJeton);
  const [memoriser, setMemoriser] = useState(true);    // lot 704 : poste mémorisé 10 jours
  const [ajout, setAjout] = useState(null);            // code d'ajout d'un appareil
  const [postes, setPostes] = useState(null);          // postes mémorisés
  const [techs, setTechs] = useState(null);            // lot 718 : techniciens autorisés
  const [nouveau, setNouveau] = useState({ nom: "", numero: "" });
  const [telephone, setTelephone] = useState("");
  const [code, setCode] = useState("");
  const [codeDemande, setCodeDemande] = useState(false);
  const [donnees, setDonnees] = useState(() => (lireJeton() ? listeGardee() : null));
  const [onglet, setOnglet] = useState("appareils");
  const [choisi, setChoisi] = useState(null);
  const [occupe, setOccupe] = useState(false);
  const enCoursRef = useRef(false);

  const quitter = useCallback((avertir = false) => {
    effacerJeton(); setJeton(""); setAjout(null); setPostes(null); setDonnees(null); setChoisi(null); setCodeDemande(false); setCode(""); setOnglet("appareils");
    if (avertir) toast.info("Accès expiré : saisissez un nouveau code.");
  }, []);

  const charger = useCallback(async (annonce = false) => {
    if (enCoursRef.current) return;
    enCoursRef.current = true;
    const t = annonce ? toast.loading("Actualisation en cours…") : null;
    try {
      // Lot 706 : la première lecture a pu partir dès l'ouverture de la page (index.html), pendant le chargement du site
      const avance = window.__cadListe;
      window.__cadListe = null;
      const prete = avance ? await avance : null;
      const r = prete ? { data: prete } : await api.get("/appareils");
      setDonnees(r.data); garderListe(r.data);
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
  const ouvrirOnglet = async (code) => {
    setOnglet(code);
    if (code !== "acces") return;
    api.get("/techniciens").then((r) => setTechs(r.data)).catch(() => {});
    try { const r = await api.get("/postes-memorises"); setPostes(r.data.postes); }
    catch (err) { toast.error(detail(err, "Lecture impossible")); }
  };
  // Lot 716 : retirer un appareil de son abonnement (perdu, vendu, hors service)
  const retirer = async (a) => {
    if (!window.confirm(`Retirer « ${a.nom} » de votre abonnement ?${a.en_ligne ? " Il est EN LIGNE." : ""} Il faudra le rattacher de nouveau pour le revoir.`)) return;
    try {
      await api.delete(`/appareils/${a.poste_id.replace(/^cad-/, "")}`);
      toast.success("Appareil retiré");
      setDonnees((d) => { const n = { ...d, appareils: d.appareils.filter((x) => x.poste_id !== a.poste_id) }; garderListe(n); return n; });
    } catch (err) { toast.error(detail(err, "Retrait impossible")); }
  };
  // Lot 718 : numéros WhatsApp autorisés à piloter en plus du titulaire
  const ajouterTech = async (e) => {
    e.preventDefault();
    try { const r = await api.post("/techniciens", nouveau); setTechs(r.data); setNouveau({ nom: "", numero: "" }); toast.success("Technicien autorisé"); }
    catch (err) { toast.error(detail(err, "Ajout impossible")); }
  };
  const retirerTech = async (t) => {
    if (!window.confirm(`Retirer ${t.nom} ? Il perd tout de suite l'accès à vos appareils.`)) return;
    try { const r = await api.delete(`/techniciens/${encodeURIComponent(t.numero.replace("+", ""))}`); setTechs(r.data); toast.success("Technicien retiré"); }
    catch (err) { toast.error(detail(err, "Retrait impossible")); }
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
              <div className="mt-3 flex justify-center">
                <Picto type="submit" disabled={occupe || telephone.trim().length < 8} Icone={codeDemande ? RefreshCw : Send}
                       legende={codeDemande ? "Renvoyer Un Code" : "Recevoir Le Code"} />
              </div>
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
                <div className="mt-3 flex justify-center">
                  <Picto type="submit" disabled={occupe || code.length < 6} Icone={Check} legende="Entrer" couleur="bg-emerald-700" />
                </div>
              </form>
            )}
            <p className="mt-3 text-xs text-slate-600">Ne donnez jamais ce code à quelqu'un qui vous appelle : il permet de prendre la main sur vos appareils.</p>
          </div>
        )}

        {jeton && (
          <>
            <p className="mt-1 text-sm text-slate-600">{donnees ? `${donnees.compte.nom} · ${donnees.appareils.length} appareil(s)` : "Patientez…"}</p>
            <div role="tablist" aria-label="Rubriques" className="mt-3 grid grid-cols-4 gap-1 rounded-xl bg-white p-1 ring-1 ring-slate-200">
              {ONGLETS.map(([code, libelle, Icone]) => (
                <button key={code} type="button" role="tab" aria-selected={onglet === code} onClick={() => ouvrirOnglet(code)}
                        className="flex min-h-[56px] flex-col items-center justify-center gap-1 rounded-lg text-[11px] font-semibold text-[#0A1E3D]">
                  <Icone className="h-6 w-6" aria-hidden="true" /><span>{libelle}</span>
                </button>
              ))}
            </div>

            {onglet === "appareils" && (
              <div role="tabpanel">
                <ul className="mt-3 space-y-2">
                  {(donnees?.appareils || []).map((a) => (
                    <li key={a.poste_id} className="flex items-center gap-3 rounded-2xl bg-white p-3 shadow-sm ring-1 ring-slate-200">
                      {a.systeme === "windows"
                        ? <Monitor className="h-10 w-10 shrink-0 text-[#1E90FF]" aria-label="Ordinateur" />
                        : <Smartphone className="h-10 w-10 shrink-0 text-[#1E90FF]" aria-label="Téléphone ou tablette" />}
                      <div className="min-w-0 flex-1">
                        <p className="truncate font-bold text-[#0A1E3D]">{a.nom}</p>
                        <p className="truncate text-xs text-slate-600">{a.systeme === "windows" ? `PC Windows ${a.android}` : `${a.modele} · Android ${a.android}`}{a.version ? ` · version ${a.version}` : ""}</p>
                        <p className={`mt-0.5 flex items-center gap-1 text-xs font-bold ${a.en_ligne ? "text-emerald-700" : "text-rose-700"}`}>
                          <span className={`h-2.5 w-2.5 rounded-full ${a.en_ligne ? "bg-emerald-600" : "bg-rose-600"}`} />{a.en_ligne ? "En ligne" : "Hors ligne"}
                        </p>
                      </div>
                      <button type="button" onClick={() => retirer(a)} title="Retirer cet appareil" aria-label={`Retirer l'appareil ${a.nom}`}
                              className="grid h-11 w-11 shrink-0 place-items-center rounded-full bg-rose-600 text-white"><Trash2 className="h-5 w-5" aria-hidden="true" /></button>
                      <button type="button" onClick={() => setChoisi(a)} title="Prendre la main" aria-label={`Prendre la main sur ${a.nom}`}
                              className="grid h-16 w-16 shrink-0 place-items-center rounded-full bg-[#1E90FF] text-white shadow"><MonitorSmartphone className="h-8 w-8" /></button>
                    </li>
                  ))}
                  {donnees && !donnees.appareils.length && <li className="rounded-2xl bg-white p-4 text-center text-sm text-slate-500">Aucun appareil rattaché : voyez l'onglet « Ajouter ».</li>}
                </ul>
                <div className="mt-4 flex justify-center"><Picto Icone={RefreshCw} legende="Actualiser" couleur="bg-sky-600" onClick={() => charger(true)} /></div>
              </div>
            )}

            {onglet === "activite" && <div role="tabpanel"><JournalCad client={api} url="/journal" /></div>}

            {onglet === "ajouter" && (
              <div role="tabpanel">
                <div className="mt-4 flex justify-center gap-6">
                  <Picto Icone={Smartphone} legende="Téléphone Ou Tablette" onClick={ajouterAppareil} />
                  {/* Lot 705 : version Windows (service) à installer sur les ordinateurs de l'abonné */}
                  <Picto Icone={Download} legende="Télécharger Pour Un PC Windows" couleur="bg-indigo-700" href="/telechargements/SawaliAssistance.exe" />
                </div>
                {ajout && (
                  <div className="mt-3 rounded-2xl border-l-4 border-[#1E90FF] bg-white p-4 text-sm text-[#0A1E3D] shadow-sm" data-testid="code-ajout">
                    <p>Sur le nouvel appareil, ouvrez SAWALI Assistance et saisissez le numéro <b>{ajout.telephone}</b> et ce code :</p>
                    <p className="my-2 text-center font-mono text-3xl font-bold tracking-widest text-blue-800">{ajout.code}</p>
                    <p className="text-xs text-slate-600">Valable 10 minutes, une seule fois. Aucun message WhatsApp n'est envoyé.</p>
                    <div className="mt-2 flex justify-center"><Picto Icone={X} legende="Fermer" couleur="bg-slate-600" onClick={() => { setAjout(null); charger(true); }} /></div>
                  </div>
                )}
                <p className="mt-3 text-xs text-slate-600">Windows 10 ou 11 (64 bits) et « .NET 8 Desktop Runtime » (Windows propose de l'installer). Fichiers en liaison directe : il faut aussi <a className="font-bold text-blue-800 underline" href="https://aka.ms/vs/17/release/vc_redist.x64.exe">Visual C++ de Microsoft</a>, presque toujours déjà présent. PC déjà rattaché : lancez le nouveau programme puis « Réinstaller Ou Redémarrer Le Service ». Android : installez « SAWALI Assistance » depuis ShuyahStore.</p>
              </div>
            )}

            {onglet === "acces" && (
              <div role="tabpanel">
                {techs?.titulaire && <div className="mt-3"><TelesMur client={api} base="/teles" adressePage={`${apiClient.defaults.baseURL}/assistance-mur/tv`} /></div>}
                {techs?.titulaire && (
                  <div className="mt-3" data-testid="mes-techniciens">
                    <h2 className="text-sm font-bold text-[#0A1E3D]">Mes Techniciens · {techs.techniciens.length + 1} / {techs.max} (vous compris)</h2>
                    <ul className="mt-2 space-y-1">
                      {techs.techniciens.map((t) => (
                        <li key={t.numero} className="flex items-center gap-2 rounded-xl bg-white p-2 text-xs ring-1 ring-slate-200">
                          <span className="min-w-0 flex-1 text-[#0A1E3D]"><b>{t.nom}</b><span className="block text-slate-600">{t.numero}</span></span>
                          <button type="button" onClick={() => retirerTech(t)} title="Retirer ce technicien" aria-label={`Retirer ${t.nom}`}
                                  className="grid h-11 w-11 shrink-0 place-items-center rounded-full bg-rose-600 text-white"><Trash2 className="h-5 w-5" aria-hidden="true" /></button>
                        </li>
                      ))}
                    </ul>
                    {techs.techniciens.length + 1 < techs.max ? (
                      <form onSubmit={ajouterTech} className="mt-2 rounded-xl bg-white p-3 ring-1 ring-slate-200">
                        <label className="text-sm font-bold text-[#0A1E3D]">Nom *
                          <input required maxLength={60} className={champ} value={nouveau.nom} onChange={(e) => setNouveau({ ...nouveau, nom: e.target.value })} placeholder="BADINI Awa" />
                        </label>
                        <label className="mt-2 block text-sm font-bold text-[#0A1E3D]">Numéro WhatsApp *
                          <input required inputMode="tel" className={champ} value={nouveau.numero} onChange={(e) => setNouveau({ ...nouveau, numero: e.target.value })} placeholder="+226 70 00 00 00" />
                        </label>
                        <div className="mt-2 flex justify-center"><Picto type="submit" Icone={PlusCircle} legende="Autoriser" couleur="bg-emerald-700" /></div>
                      </form>
                    ) : (
                      <p className="mt-2 text-xs text-slate-600">Nombre atteint. Votre abonnement permet {techs.max} technicien(s), 5 au plus : demandez à SAWALI pour l'augmenter.</p>
                    )}
                  </div>
                )}
                <h2 className="mt-3 text-sm font-bold text-[#0A1E3D]">Postes Mémorisés</h2>
                <ul className="mt-2 space-y-1" data-testid="postes-memorises">
                  {(postes || []).map((p) => (
                    <li key={p.id || p.cree_le} className="flex items-center gap-2 rounded-xl bg-white p-2 text-xs ring-1 ring-slate-200">
                      <span className="min-w-0 flex-1 text-[#0A1E3D]"><b>{p.libelle || "Poste"}{p.courant ? " (celui-ci)" : ""}</b>
                        <span className="block text-slate-600">valable jusqu'au {new Date(p.expire_le).toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" })}</span></span>
                      <button type="button" onClick={() => oublier(p)} title="Oublier ce poste" aria-label={`Oublier le poste ${p.libelle || "sans nom"}`}
                              className="grid h-12 w-12 shrink-0 place-items-center rounded-full bg-rose-600 text-white"><Trash2 className="h-6 w-6" aria-hidden="true" /></button>
                    </li>
                  ))}
                </ul>
                {postes && !postes.length && <p className="mt-2 text-xs text-slate-600">Aucun poste mémorisé.</p>}
                <div className="mt-6 flex justify-center"><Picto Icone={LogOut} legende="Sortir" couleur="bg-slate-600" onClick={sortir} /></div>
              </div>
            )}
          </>
        )}
      </main>
  );
}
