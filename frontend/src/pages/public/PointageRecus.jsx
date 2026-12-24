/*
  Lot 602 — page du lien partagé au correspondant : /pointage-recus/:jeton
    1. Son numéro WhatsApp → code reçu par WhatsApp.
    2. Prise de photo (ou choix dans la galerie) des pages de pointage, puis envoi.
    3. Le tableau complété lui revient en PDF sur WhatsApp ; il peut aussi l'ouvrir ici ou le faire renvoyer.
  API : /public/pointage-recus/{jeton} (backend/routes/pointage_correspondants.py).
*/
import React, { useCallback, useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import { Camera, FileImage, FileText, KeyRound, LogIn, RefreshCw, Send, Smartphone, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { apiClient } from "@/lib/api";
import JaugeTraitement from "@/components/JaugeTraitement";

const erreurDe = (e, defaut) => (typeof e?.response?.data?.detail === "string" ? e.response.data.detail : defaut);
const quand = (iso) => new Date(iso).toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" });
const saisie = "w-full rounded-md border border-slate-300 bg-white px-3 py-3 text-base focus:outline-none focus:ring-2 focus:ring-[#1E90FF]";
const plein = "inline-flex w-full items-center justify-center gap-2 rounded-md bg-[#1E90FF] px-4 py-3 font-semibold text-white disabled:opacity-40";

export default function PointageRecus() {
  const { jeton } = useParams();
  const base = `/public/pointage-recus/${jeton}`;
  const [infos, setInfos] = useState(null);
  const [erreur, setErreur] = useState("");
  const garde = `pointage-code-${jeton.slice(-12)}`;           // lot 605 : mémoire de l'onglet (numéro saisi, jamais le code)
  const [telephone, setTelephone] = useState(() => sessionStorage.getItem(garde) || "");
  const [code, setCode] = useState("");
  const [codeDemande, setCodeDemande] = useState(() => !!sessionStorage.getItem(garde));
  const [session, setSession] = useState("");
  const [envois, setEnvois] = useState([]);
  const [occupe, setOccupe] = useState(false);
  const [depart, setDepart] = useState("");             // lot 604 : numéro de départ, facultatif
  const [montee, setMontee] = useState(null);         // envoi des photos vers le serveur : { pct, depuis }
  const [photos, setPhotos] = useState([]);           // photos prises, pas encore envoyées : { fichier, apercu }

  useEffect(() => {
    apiClient.get(base).then((r) => setInfos(r.data)).catch((e) => setErreur(erreurDe(e, "Lien inutilisable")));
  }, [base]);

  const entetes = useCallback((extra = {}) => ({ headers: { "X-Pointage-Session": session, ...extra } }), [session]);
  const lire = useCallback(async () => {
    if (!session) return;
    try { setEnvois((await apiClient.get(`${base}/envois`, entetes())).data.envois); }
    catch (e) { if (e?.response?.status === 401) { setSession(""); setCodeDemande(false); toast.error("Session expirée : redemandez un code"); } }
  }, [base, session, entetes]);
  useEffect(() => { lire(); }, [lire]);
  // Tant qu'un envoi est en cours de traitement, la liste se relit toutes les 3 secondes.
  useEffect(() => {
    if (!envois.some((e) => e.etat !== "pret" && e.etat !== "echec")) return undefined;
    const t = setTimeout(lire, 3000);
    return () => clearTimeout(t);
  }, [envois, lire]);

  const faire = async (attente, action) => {
    setOccupe(true);
    const t = toast.loading(attente);
    try { toast.success(await action(), { id: t }); } catch (e) { toast.error(erreurDe(e, "Impossible pour le moment"), { id: t }); }
    setOccupe(false);
  };
  const demander = () => faire("Envoi du code en cours…", async () => {
    await apiClient.post(`${base}/code`, { telephone });
    sessionStorage.setItem(garde, telephone);
    setCodeDemande(true);
    return "Si ce numéro est autorisé, un code vient de lui être envoyé sur WhatsApp";
  });
  const valider = () => faire("Vérification en cours…", async () => {
    const { data } = await apiClient.post(`${base}/verification`, { telephone, code });
    sessionStorage.removeItem(garde);
    setSession(data.session);
    return "Accès ouvert";
  });
  const ajouter = (fichiers) => setPhotos((p) => {
    const place = infos.photos_max - p.length;
    if (fichiers.length > place) toast.error(`${infos.photos_max} photos au plus par envoi`);
    return [...p, ...fichiers.slice(0, place).map((f) => ({ fichier: f, apercu: URL.createObjectURL(f) }))];
  });
  const retirer = (i) => setPhotos((p) => p.filter((_, k) => k !== i));
  const deposer = () => faire("Envoi des photos en cours…", async () => {
    const corps = new FormData();
    photos.forEach((p) => corps.append("photos", p.fichier));
    corps.append("depart", depart);
    const depuis = new Date().toISOString();
    setMontee({ pct: 3, depuis });
    try {
      await apiClient.post(`${base}/envois`, corps, { ...entetes({ "Content-Type": "multipart/form-data" }), onUploadProgress: (e) => setMontee({ pct: e.total ? (100 * e.loaded) / e.total : 50, depuis }) });
    } finally { setMontee(null); }
    setPhotos([]);
    await lire();
    return "Photos reçues : vous serez prévenu sur WhatsApp, vous pouvez quitter la page";
  });
  // Lot 606 — le PDF vient d'une vraie adresse du serveur : le téléphone garde son nom (client, date et heure).
  const ouvrirPdf = (envoi) => faire("Préparation du PDF…", async () => {
    const { data } = await apiClient.post(`${base}/envois/${envoi.id}/pdf`, {}, entetes());
    const a = document.createElement("a");
    a.href = `${apiClient.defaults.baseURL || ""}${data.chemin}`;
    a.download = data.nom;
    document.body.appendChild(a);
    a.click();
    a.remove();
    return `Téléchargement de ${data.nom}`;
  });
  const renvoyer = (id) => faire("Renvoi sur WhatsApp…", async () => {
    const { data } = await apiClient.post(`${base}/envois/${id}/renvoyer`, {}, entetes());
    if (!data.envoye) throw { response: { data: { detail: "WhatsApp n'a pas accepté le document : écrivez d'abord un mot à Liluvine, puis recommencez." } } };
    return "PDF renvoyé sur WhatsApp";
  });

  return (
    <main className="mx-auto min-h-screen max-w-md space-y-4 bg-[#F8FAFC] p-4" data-testid="pointage-recus">
      <h1 className="text-xl font-bold text-[#0E1F3D]">Pointages Des Consultations</h1>
      {erreur && <p role="alert" className="font-semibold text-red-700">{erreur}</p>}
      {infos && <p className="text-sm text-slate-600">{infos.client}{infos.libelle ? ` · ${infos.libelle}` : ""} · lien valable jusqu'au {quand(infos.expire_le)}</p>}

      {infos && !session && (
        <div className="space-y-3">
          <label className="block text-sm font-semibold"><Smartphone className="mr-1 inline h-4 w-4 text-[#1E90FF]" aria-hidden="true" />Votre numéro WhatsApp *
            <input className={saisie} inputMode="tel" value={telephone} onChange={(e) => setTelephone(e.target.value)} placeholder="70 00 00 00" data-testid="telephone" /></label>
          <button type="button" className={plein} disabled={occupe || telephone.trim().length < 6} onClick={demander}><Send className="h-4 w-4" aria-hidden="true" />Recevoir Un Code</button>
          {codeDemande && (
            <>
              <label className="block text-sm font-semibold"><KeyRound className="mr-1 inline h-4 w-4 text-[#1E90FF]" aria-hidden="true" />Code reçu *
                <input className={saisie} inputMode="numeric" value={code} onChange={(e) => setCode(e.target.value)} data-testid="code" /></label>
              <button type="button" className={plein} disabled={occupe || code.trim().length < 4} onClick={valider}><LogIn className="h-4 w-4" aria-hidden="true" />Valider</button>
            </>
          )}
        </div>
      )}

      {session && (
        <div className="space-y-3">
          <label className={`${plein} cursor-pointer ${occupe ? "pointer-events-none opacity-40" : ""}`}>
            <Camera className="h-5 w-5" aria-hidden="true" />Prendre Une Photo
            <input type="file" accept="image/*" capture="environment" className="sr-only" data-testid="appareil" onChange={(e) => { ajouter(Array.from(e.target.files || [])); e.target.value = ""; }} />
          </label>
          <label className={`inline-flex w-full cursor-pointer items-center justify-center gap-2 rounded-md border border-[#1E90FF] px-4 py-3 font-semibold text-[#1E90FF] ${occupe ? "pointer-events-none opacity-40" : ""}`}>
            <FileImage className="h-5 w-5" aria-hidden="true" />Choisir Dans La Galerie
            <input type="file" accept="image/*" multiple className="sr-only" data-testid="photos" onChange={(e) => { ajouter(Array.from(e.target.files || [])); e.target.value = ""; }} />
          </label>
          <p className="text-xs text-slate-600">Vos photos sont conservées par SAWALI, numérotées, comme pièces justificatives des honoraires.</p>
          <label className="block text-sm font-semibold">Numéro de départ (facultatif)
            <input className={saisie} inputMode="numeric" value={depart} onChange={(e) => setDepart(e.target.value.replace(/\D/g, "").slice(0, 9))} placeholder="6 chiffres" data-testid="depart" />
            <span className="text-xs font-normal text-slate-500">Un n° de patient proche de ceux des pages : il aide à relire un chiffre perdu.</span></label>
          {montee && <JaugeTraitement avancement={montee.pct} etape="Envoi des photos…" depuis={montee.depuis} />}
          {photos.length > 0 && (
            <>
              <ul className="grid grid-cols-3 gap-2">
                {photos.map((p, i) => (
                  <li key={p.apercu} className="relative">
                    <img src={p.apercu} alt={`Page ${i + 1}`} className="h-28 w-full rounded-md border border-slate-300 object-cover" />
                    <button type="button" onClick={() => retirer(i)} title={`Retirer la page ${i + 1}`} aria-label={`Retirer la page ${i + 1}`} className="absolute right-1 top-1 rounded-full bg-white p-2 text-red-700 shadow"><Trash2 className="h-4 w-4" aria-hidden="true" /></button>
                  </li>
                ))}
              </ul>
              <button type="button" disabled={occupe} onClick={deposer} data-testid="envoyer" className="inline-flex w-full items-center justify-center gap-2 rounded-md bg-emerald-600 px-4 py-3 font-semibold text-white disabled:opacity-40">
                <Send className="h-5 w-5" aria-hidden="true" />Envoyer {photos.length} Page(s)
              </button>
            </>
          )}
          <p className="text-xs text-slate-500">Photographiez chaque page à plat, entière et nette. Les photos sont transcrites par un service d'IA.</p>
          <button type="button" className="inline-flex items-center gap-2 text-sm font-semibold text-[#1E90FF]" onClick={() => { lire(); toast.success("Liste actualisée"); }}><RefreshCw className="h-4 w-4" aria-hidden="true" />Actualiser</button>
          <ul className="space-y-2">
            {envois.map((e) => (
              <li key={e.id} className="rounded-md border border-slate-200 bg-white p-3 text-sm">
                <p className="font-semibold">{quand(e.cree_le)}</p>
                {e.etat === "pret" || e.etat === "echec"
                  ? <p>{e.etat === "pret" ? `${e.trouves} reçu(s) retrouvé(s) sur ${e.lignes} ligne(s)` : "Aucune ligne reconnue : reprenez les photos"}</p>
                  : <div className="mt-1"><JaugeTraitement avancement={e.avancement} etape={e.etape} depuis={e.cree_le} /></div>}
                {e.erreur && <p className="text-red-700">{e.erreur}</p>}
                {e.etat === "pret" && e.lignes > 0 && (
                  <div className="boutons-distincts mt-2 flex flex-wrap gap-2">
                    <button type="button" disabled={occupe} onClick={() => ouvrirPdf(e)} className="inline-flex items-center gap-2 rounded-md border border-slate-300 px-3 py-2 font-semibold"><FileText className="h-4 w-4" aria-hidden="true" />Télécharger Le PDF</button>
                    <button type="button" disabled={occupe} onClick={() => renvoyer(e.id)} className="inline-flex items-center gap-2 rounded-md border border-slate-300 px-3 py-2 font-semibold"><Send className="h-4 w-4" aria-hidden="true" />Renvoyer Sur WhatsApp</button>
                  </div>
                )}
              </li>
            ))}
          </ul>
        </div>
      )}
    </main>
  );
}
