// ============================================================================
// RemiseTelechargement.jsx — Lot 596 : page ouverte par le lien sécurisé /remise/<jeton> (sans compte SAWALI).
// Parcours : 1) numéro WhatsApp → code reçu par WhatsApp → nom ; 2) liste des fichiers partagés, à télécharger un par un.
// Backend : /api/public/remise/{jeton}/… (routes/remise_donnees.py). Le serveur refait tous les contrôles et journalise chaque accès.
// ============================================================================
import React, { useCallback, useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import { Download, KeyRound, Loader2, Lock, LogOut, Package, Phone, RefreshCw, ShieldCheck, User } from "lucide-react";
import { toast } from "sonner";
import { apiClient } from "@/lib/api";
import ThTri from "@/components/ThTri";
import { useTri } from "@/lib/tri";
import { EXEMPLE_NOM } from "@/lib/exemplesIdentite";

const erreurDe = (e, defaut) => (typeof e?.response?.data?.detail === "string" ? e.response.data.detail : defaut);
const champ = "w-full rounded-md border border-slate-300 bg-white pl-9 pr-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-[#1E90FF] focus:border-[#1E90FF]";
const bouton = "inline-flex w-full items-center justify-center gap-2 rounded-md bg-[#1E90FF] px-4 py-2 text-sm font-semibold text-white disabled:opacity-40";

/** Un champ : libellé AU-DESSUS, pictogramme dans le champ. */
function Champ({ libelle, icone: Icone, children }) {
  return (
    <label className="block">
      <span className="text-xs font-semibold text-slate-700">{libelle}</span>
      <span className="relative mt-1 block">
        <Icone className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-[#1E90FF]" aria-hidden="true" />
        {children}
      </span>
    </label>
  );
}

export default function RemiseTelechargement() {
  const { jeton } = useParams();
  const cleSession = `remise:${jeton}:session`;
  const [info, setInfo] = useState(null);
  const [bloque, setBloque] = useState("");                 // lien invalide, expiré ou révoqué
  const [session, setSession] = useState(() => { try { return sessionStorage.getItem(cleSession) || ""; } catch { return ""; } });
  const [telephone, setTelephone] = useState("");
  const [code, setCode] = useState("");
  const [nom, setNom] = useState("");
  const [codeDemande, setCodeDemande] = useState(false);
  const [attente, setAttente] = useState(0);
  const [occupe, setOccupe] = useState(false);
  const [fichiers, setFichiers] = useState(null);

  const fermer = useCallback(() => { try { sessionStorage.removeItem(cleSession); } catch { /* stockage indisponible */ } setSession(""); setFichiers(null); }, [cleSession]);
  const surErreur = useCallback((e, defaut) => {
    if (e?.response?.status === 401) { fermer(); toast.error("Session expirée : redemandez un code."); return; }
    if (e?.response?.status === 410) setBloque(erreurDe(e, "Lien invalide"));
    toast.error(erreurDe(e, defaut));
  }, [fermer]);

  useEffect(() => {
    apiClient.get(`/public/remise/${jeton}`).then(({ data }) => setInfo(data)).catch((e) => setBloque(erreurDe(e, "Lien invalide")));
  }, [jeton]);

  useEffect(() => {
    if (attente <= 0) return undefined;
    const t = setTimeout(() => setAttente((s) => s - 1), 1000);
    return () => clearTimeout(t);
  }, [attente]);

  const charger = useCallback(async (avecToast = false) => {
    if (avecToast) toast.info("Actualisation des fichiers en cours…");
    try {
      const { data } = await apiClient.get(`/public/remise/${jeton}/fichiers`, { headers: { "X-Remise-Session": session } });
      setFichiers(data.fichiers);
      if (avecToast) toast.success(`${data.fichiers.length} fichier(s) relu(s)`);
    } catch (e) { surErreur(e, "Lecture des fichiers impossible"); }
  }, [jeton, session, surErreur]);
  useEffect(() => { if (session) charger(); }, [session, charger]);

  const demanderCode = async () => {
    setOccupe(true);
    toast.info("Envoi du code WhatsApp en cours…");
    try {
      const { data } = await apiClient.post(`/public/remise/${jeton}/code`, { telephone });
      setCodeDemande(true); setAttente(data.delai_s || 60);
      toast.success(`Si ce numéro est autorisé, un code vient de partir par WhatsApp au ${data.telephone_masque} (valable ${data.duree_min} minutes).`);
    } catch (e) { toast.error(erreurDe(e, "Envoi du code impossible")); }
    setOccupe(false);
  };
  const verifier = async () => {
    setOccupe(true);
    try {
      const { data } = await apiClient.post(`/public/remise/${jeton}/verification`, { telephone, code: code.trim(), nom: nom.trim() });
      try { sessionStorage.setItem(cleSession, data.session); } catch { /* stockage indisponible */ }
      setSession(data.session); setCode("");
      toast.success("Accès ouvert pour une heure.");
    } catch (e) { toast.error(erreurDe(e, "Code incorrect ou expiré")); }
    setOccupe(false);
  };
  const telecharger = async (f) => {
    const id = toast.loading(`Téléchargement de « ${f.nom} » en cours…`);
    try {
      const { data } = await apiClient.get(`/public/remise/${jeton}/fichiers/${f.id}`, { headers: { "X-Remise-Session": session }, responseType: "blob", timeout: 600000 });
      const url = URL.createObjectURL(data);
      const a = document.createElement("a");
      a.href = url; a.download = f.nom; document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 5000);
      toast.success(`« ${f.nom} » téléchargé`, { id });
    } catch (e) {
      toast.dismiss(id);
      surErreur(e, "Téléchargement impossible");
    }
  };

  const tri = useTri(fichiers || [], { nom: (f) => f.nom, table: (f) => f.table, lignes: (f) => f.nb_lignes, taille: (f) => f.taille });

  const corps = () => {
    if (bloque) return <div className="rounded-lg border border-red-200 bg-red-50 p-6 text-center text-red-800"><Lock className="mx-auto mb-2 h-8 w-8" aria-hidden="true" />{bloque}</div>;
    if (!info) return <p className="flex items-center gap-2 text-slate-600"><Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> Vérification du lien…</p>;
    if (!session) {
      return (
        <div className="mx-auto max-w-md space-y-4 rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <h2 className="flex items-center gap-2 font-bold text-[#0A1E3D]"><ShieldCheck className="h-5 w-5 text-emerald-700" aria-hidden="true" />Accès sécurisé</h2>
          <p className="text-xs text-slate-500">{info.nb_fichiers} fichier(s) · lien valable jusqu'au {new Date(info.expire_le).toLocaleDateString("fr-FR")}</p>
          <Champ libelle="Votre numéro WhatsApp" icone={Phone}>
            <input className={champ} inputMode="tel" value={telephone} onChange={(e) => setTelephone(e.target.value)} placeholder="70 12 34 56" data-testid="remise-telephone" />
          </Champ>
          <button type="button" className={bouton} disabled={occupe || attente > 0 || telephone.replace(/\D/g, "").length < 8} onClick={demanderCode}>
            <KeyRound className="h-4 w-4" aria-hidden="true" />{attente > 0 ? `Nouveau code dans ${attente} s` : "Recevoir le code"}
          </button>
          {codeDemande && (
            <>
              <Champ libelle="Code à 6 chiffres" icone={KeyRound}>
                <input className={champ} inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} data-testid="remise-code" />
              </Champ>
              <Champ libelle="Votre nom" icone={User}>
                <input className={champ} value={nom} onChange={(e) => setNom(e.target.value)} placeholder={EXEMPLE_NOM} maxLength={80} />
              </Champ>
              <button type="button" className={bouton} disabled={occupe || code.length !== 6} onClick={verifier}><ShieldCheck className="h-4 w-4" aria-hidden="true" />Ouvrir</button>
            </>
          )}
        </div>
      );
    }
    if (!fichiers) return <p className="text-sm text-slate-600">Patientez…</p>;
    return (
      <div className="space-y-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
        <button type="button" onClick={() => charger(true)} className="inline-flex items-center gap-2 rounded-md border border-slate-300 px-3 py-2 text-sm font-semibold"><RefreshCw className="h-4 w-4" aria-hidden="true" />Actualiser</button>
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="bg-slate-50 text-left">
              <tr>
                <ThTri cle="nom" tri={tri.tri} onTri={tri.basculer}>Fichier</ThTri>
                <ThTri cle="table" tri={tri.tri} onTri={tri.basculer}>Table</ThTri>
                <ThTri cle="lignes" tri={tri.tri} onTri={tri.basculer} droite>Lignes</ThTri>
                <ThTri cle="taille" tri={tri.tri} onTri={tri.basculer} droite>Taille</ThTri>
                <th className="p-2">Télécharger</th>
              </tr>
            </thead>
            <tbody>
              {tri.lignes.map((f) => (
                <tr key={f.id} className="border-t border-slate-100">
                  <td className="break-all p-2">{f.nom}<span className="block break-all font-mono text-[10px] text-slate-400">SHA-256 : {f.sha256}</span></td>
                  <td className="p-2">{f.table}</td>
                  <td className="p-2 text-right tabular-nums">{f.nature === "structure" ? "structure seule" : Number(f.nb_lignes || 0).toLocaleString("fr-FR")}</td>
                  <td className="p-2 text-right tabular-nums">{f.taille_lisible}</td>
                  <td className="p-2">
                    <button type="button" onClick={() => telecharger(f)} title={`Télécharger ${f.nom}`} aria-label={`Télécharger ${f.nom}`} className="rounded-full bg-[#1E90FF] p-2.5 text-white"><Download className="h-4 w-4" aria-hidden="true" /></button>
                  </td>
                </tr>
              ))}
              {!fichiers.length && <tr><td colSpan={5} className="p-6 text-center text-slate-500">Aucun fichier disponible.</td></tr>}
            </tbody>
            {fichiers.length > 0 && (
              <tfoot className="border-t-2 border-slate-300 bg-slate-50 font-semibold">
                <tr><td className="p-2" colSpan={2}>{fichiers.length} fichier(s)</td><td className="p-2 text-right tabular-nums">{fichiers.reduce((s, f) => s + (f.nb_lignes || 0), 0).toLocaleString("fr-FR")}</td>
                  <td className="p-2 text-right tabular-nums">{(fichiers.reduce((s, f) => s + (f.taille || 0), 0) / 1024 / 1024).toFixed(1).replace(".", ",")} Mo</td><td /></tr>
              </tfoot>
            )}
          </table>
        </div>
      </div>
    );
  };

  return (
    <div className="min-h-screen bg-slate-50">
      <header className="bg-[#0A1E3D] text-white">
        <div className="mx-auto flex max-w-4xl items-center gap-3 px-4 py-3">
          <span className="flex h-10 w-10 items-center justify-center rounded-full bg-[#1E90FF]"><Package className="h-5 w-5" aria-hidden="true" /></span>
          <div className="min-w-0 flex-1">
            <h1 className="truncate text-base font-bold">Remise des données{info ? ` — ${info.client}` : ""}</h1>
            <p className="truncate text-xs text-slate-300">{info ? [info.plateforme, info.libelle].filter(Boolean).join(" · ") : "SAWALI"}</p>
          </div>
          {session && <button type="button" onClick={fermer} title="Fermer la session" aria-label="Fermer la session" className="rounded-md p-2 hover:bg-white/10"><LogOut className="h-5 w-5" aria-hidden="true" /></button>}
        </div>
      </header>
      <main className="mx-auto max-w-4xl px-4 py-5">{corps()}</main>
    </div>
  );
}
