// ============================================================================
// RessaisieRecus.jsx — Lot 580 : page de RESSAISIE DES REÇUS ET FACTURES PERDUS, ouverte par un lien sécurisé (sans compte SAWALI).
// Parcours : 1) numéro WhatsApp → code reçu par WhatsApp → nom ; 2) liste des jours à ressaisir avec leur état ;
//            3) pour un jour : tableau des pièces saisies + fenêtre « Nouvelle pièce » / « Modifier » ; « Jour terminé » quand tout est saisi.
// Colonnes = celles de l'« Historique des reçus de caisse » de Loois (en-tête seulement, pas le détail des actes).
// Backend : /api/public/ressaisie/{jeton}/… (routes/ressaisie_recus.py). Le serveur refait tous les contrôles.
// Parallèle WinDev : une fenêtre de saisie en table + une fenêtre fiche, protégée par un code à usage unique.
// ============================================================================
import React, { useCallback, useEffect, useMemo, useState } from "react";
import { useParams } from "react-router-dom";
import { ArrowLeft, BadgeCheck, CalendarDays, Clock, Coins, FileText, Hash, KeyRound, Loader2, Lock, LogOut, Pencil, Percent, Phone, Plus, ReceiptText, RefreshCw, Save, ShieldCheck, Trash2, Unlock, User, UserCheck, Users, X } from "lucide-react";
import { toast } from "sonner";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { apiClient } from "@/lib/api";
import ThTri from "@/components/ThTri";
import { useTri } from "@/lib/tri";
import { EXEMPLE_NOM } from "@/lib/exemplesIdentite";
import { dateHeure, fr, nature, parts } from "@/lib/ressaisieRecus";

const erreurDe = (e, defaut) => (typeof e?.response?.data?.detail === "string" ? e.response.data.detail : defaut);
const champ = "w-full rounded-md border border-slate-300 bg-white pl-9 pr-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-[#1E90FF] focus:border-[#1E90FF]";
const PIECE_VIDE = { reference: "", patient: "", dossier: "", heure: "", regle: true, montant: "", part_assure: "", part_assureur: "", ppc: "", preneur: "", caissier: "" };
const COULEUR_ETAT = { a_saisir: "bg-slate-100 text-slate-700", en_cours: "bg-amber-100 text-amber-800", termine: "bg-emerald-100 text-emerald-800" };

/** Un champ : libellé AU-DESSUS, pictogramme dans le champ, astérisque si obligatoire, aide dessous (règle 16). */
function Champ({ libelle, icone: Icone, obligatoire, aide, children }) {
  return (
    <label className="block">
      <span className="text-xs font-semibold text-slate-700">{libelle}{obligatoire && <span className="text-red-600"> *</span>}</span>
      <span className="relative mt-1 block">
        <Icone className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-[#1E90FF]" aria-hidden="true" />
        {children}
      </span>
      {aide && <span className="mt-1 block text-xs text-slate-500">{aide}</span>}
    </label>
  );
}

export default function RessaisieRecus() {
  const { jeton } = useParams();
  const cleSession = `ressaisie:${jeton}:session`;
  const [info, setInfo] = useState(null);                    // client, libellé, échéance (avant le code)
  const [bloque, setBloque] = useState("");                  // lien invalide, expiré ou révoqué
  const [session, setSession] = useState(() => { try { return sessionStorage.getItem(cleSession) || ""; } catch { return ""; } });
  const [telephone, setTelephone] = useState("");
  const [code, setCode] = useState("");
  const [nom, setNom] = useState("");
  const [codeDemande, setCodeDemande] = useState(false);
  const [attente, setAttente] = useState(0);                 // secondes avant de pouvoir redemander un code
  const [occupe, setOccupe] = useState(false);
  const [donnees, setDonnees] = useState(null);              // jours + listes d'aide (après le code)
  const [jour, setJour] = useState(null);                    // jour ouvert : { jour, libelle, termine, pieces, totaux }
  const [fiche, setFiche] = useState(null);                  // pièce en cours de saisie (fenêtre) ; null = fenêtre fermée
  const [ficheInitiale, setFicheInitiale] = useState(null);

  const entetes = useMemo(() => ({ headers: { "X-Ressaisie-Session": session } }), [session]);
  const fermerSession = useCallback(() => { try { sessionStorage.removeItem(cleSession); } catch { /* stockage indisponible */ } setSession(""); setDonnees(null); setJour(null); }, [cleSession]);
  const surErreur = useCallback((e, defaut) => {
    if (e?.response?.status === 401) { fermerSession(); toast.error("Session expirée : redemandez un code."); return; }
    if (e?.response?.status === 410 || e?.response?.status === 404) setBloque(erreurDe(e, "Lien invalide"));
    toast.error(erreurDe(e, defaut));
  }, [fermerSession]);

  // --- Lien : qui demande la ressaisie ? (aucune donnée tant que le code n'est pas vérifié) ---------------------------------
  useEffect(() => {
    apiClient.get(`/public/ressaisie/${jeton}`).then(({ data }) => setInfo(data)).catch((e) => setBloque(erreurDe(e, "Lien invalide")));
  }, [jeton]);

  // --- Compte à rebours avant de pouvoir redemander un code ----------------------------------------------------------------
  useEffect(() => {
    if (attente <= 0) return undefined;
    const t = setTimeout(() => setAttente((s) => s - 1), 1000);
    return () => clearTimeout(t);
  }, [attente]);

  const chargerJours = useCallback(async (avecToast = false) => {
    if (avecToast) toast.info("Actualisation des jours en cours…");
    try {
      const { data } = await apiClient.get(`/public/ressaisie/${jeton}/jours`, entetes);
      setDonnees(data);
      if (avecToast) toast.success(`${data.jours.length} jour(s) relu(s), ${data.nb_termines} terminé(s), ${data.nb_pieces} pièce(s) saisie(s)`);
    } catch (e) { surErreur(e, "Lecture des jours impossible"); }
  }, [jeton, entetes, surErreur]);

  const chargerJour = useCallback(async (j, avecToast = false) => {
    if (avecToast) toast.info("Actualisation des pièces en cours…");
    try {
      const { data } = await apiClient.get(`/public/ressaisie/${jeton}/jours/${j}`, entetes);
      setJour(data);
      if (avecToast) toast.success(`${data.pieces.length} pièce(s) relue(s) pour le ${data.libelle}`);
    } catch (e) { surErreur(e, "Lecture du jour impossible"); }
  }, [jeton, entetes, surErreur]);

  useEffect(() => { if (session) chargerJours(); }, [session, chargerJours]);

  // --- Code WhatsApp --------------------------------------------------------------------------------------------------------
  const demanderCode = async () => {
    setOccupe(true);
    toast.info("Envoi du code WhatsApp en cours…");
    try {
      const { data } = await apiClient.post(`/public/ressaisie/${jeton}/code`, { telephone });
      setCodeDemande(true); setAttente(data.delai_s || 60);
      toast.success(`Si ce numéro est autorisé, un code vient de partir par WhatsApp au ${data.telephone_masque} (valable ${data.duree_min} minutes).`);
    } catch (e) { toast.error(erreurDe(e, "Envoi du code impossible")); }
    setOccupe(false);
  };
  const verifier = async () => {
    setOccupe(true);
    try {
      const { data } = await apiClient.post(`/public/ressaisie/${jeton}/verification`, { telephone, code: code.trim(), nom: nom.trim() });
      try { sessionStorage.setItem(cleSession, data.session); } catch { /* stockage indisponible */ }
      setSession(data.session); setCode("");
      toast.success(`Bienvenue ${data.nom} : session ouverte pour ${Math.round(data.duree_min / 60)} heures.`);
    } catch (e) { toast.error(erreurDe(e, "Code incorrect ou expiré")); }
    setOccupe(false);
  };

  // --- Pièces ----------------------------------------------------------------------------------------------------------------
  const ouvrirFiche = (p) => {
    const f = p ? { ...PIECE_VIDE, ...p, heure: String(p.date_heure || "").slice(11, 16), montant: String(p.montant ?? ""), part_assure: String(p.part_assure ?? ""),
      part_assureur: String(p.part_assureur ?? ""), ppc: String(p.ppc ?? "") } : { ...PIECE_VIDE };
    setFiche(f); setFicheInitiale(f);
  };
  const modifiee = fiche && JSON.stringify(fiche) !== JSON.stringify(ficheInitiale);
  const calcul = fiche ? parts(fiche) : null;
  const natureFiche = fiche ? nature(fiche.reference) : null;
  const enregistrer = async (garderOuverte) => {
    setOccupe(true);
    try {
      const corps = { ...fiche, patient: fiche.patient.toUpperCase() };
      if (fiche.id) await apiClient.put(`/public/ressaisie/${jeton}/pieces/${fiche.id}`, corps, entetes);
      else await apiClient.post(`/public/ressaisie/${jeton}/jours/${jour.jour}/pieces`, corps, entetes);
      toast.success(fiche.id ? `Pièce ${corps.reference.toUpperCase()} modifiée` : `Pièce ${corps.reference.toUpperCase()} enregistrée`);
      // « Enregistrer et suivante » : la fenêtre reste ouverte, vidée, en gardant le caissier et le preneur (souches d'un même carnet)
      if (garderOuverte) { const suivante = { ...PIECE_VIDE, caissier: fiche.caissier, preneur: fiche.preneur }; setFiche(suivante); setFicheInitiale(suivante); }
      else { setFiche(null); setFicheInitiale(null); }
      await chargerJour(jour.jour);
    } catch (e) { surErreur(e, "Enregistrement impossible"); }
    setOccupe(false);
  };
  const supprimer = async (p) => {
    if (!window.confirm(`Supprimer la pièce ${p.reference} (${p.patient}, ${fr(p.montant)}) ?`)) return;
    try { await apiClient.delete(`/public/ressaisie/${jeton}/pieces/${p.id}`, entetes); toast.success(`Pièce ${p.reference} supprimée`); await chargerJour(jour.jour); }
    catch (e) { surErreur(e, "Suppression impossible"); }
  };
  const terminer = async (termine) => {
    if (termine && !window.confirm(`Déclarer le ${jour.libelle} TERMINÉ (${jour.pieces.length} pièce(s)) ? Il n'acceptera plus de saisie.`)) return;
    try {
      await apiClient.post(`/public/ressaisie/${jeton}/jours/${jour.jour}/etat`, { termine }, entetes);
      toast.success(termine ? "Jour déclaré terminé" : "Jour rouvert");
      await chargerJour(jour.jour);
    } catch (e) { surErreur(e, "Changement d'état impossible"); }
  };

  const triJours = useTri(donnees?.jours || [], { jour: (l) => l.jour, etat: (l) => l.etat_libelle, nombre: (l) => l.nombre, montant: (l) => l.montant });
  const triPieces = useTri(jour?.pieces || [], {
    reference: (l) => l.reference, patient: (l) => l.patient, dossier: (l) => l.dossier, date_heure: (l) => l.date_heure, regle: (l) => (l.regle ? "Oui" : "Non"),
    montant: (l) => l.montant, part_assure: (l) => l.part_assure, part_assureur: (l) => l.part_assureur, ppc: (l) => l.ppc, preneur: (l) => l.preneur, caissier: (l) => l.caissier,
  });

  // =====================================================================================================================
  // Affichage
  // =====================================================================================================================
  const Cadre = ({ children }) => (
    <div className="min-h-screen bg-slate-50">
      <header className="bg-[#0A1E3D] text-white">
        <div className="mx-auto flex max-w-6xl items-center gap-3 px-4 py-3">
          <span className="flex h-10 w-10 items-center justify-center rounded-full bg-[#1E90FF]"><ReceiptText className="h-5 w-5" aria-hidden="true" /></span>
          <div className="min-w-0 flex-1">
            <h1 className="truncate text-base font-bold">Ressaisie des reçus et factures{info ? ` — ${info.client}` : ""}</h1>
            <p className="truncate text-xs text-slate-300">{info?.libelle || "SAWALI"}</p>
          </div>
          {session && (
            <button type="button" onClick={fermerSession} title="Fermer la session" aria-label="Fermer la session" className="rounded-md p-2 hover:bg-white/10" data-testid="ressaisie-deconnexion">
              <LogOut className="h-5 w-5" aria-hidden="true" />
            </button>
          )}
        </div>
      </header>
      <main className="mx-auto max-w-6xl px-4 py-5">{children}</main>
    </div>
  );

  if (bloque) return Cadre({ children: <div className="rounded-lg border border-red-200 bg-red-50 p-6 text-center text-red-800"><Lock className="mx-auto mb-2 h-8 w-8" aria-hidden="true" />{bloque}</div> });
  if (!info) return Cadre({ children: <p className="flex items-center gap-2 text-slate-600"><Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> Vérification du lien…</p> });

  // --- 1. Identification par code WhatsApp ----------------------------------------------------------------------------------
  if (!session) {
    return Cadre({ children: (
      <div className="mx-auto max-w-md rounded-xl border border-slate-200 bg-white shadow-sm">
        <div className="flex items-center gap-3 rounded-t-xl border-b border-slate-200 bg-slate-50 px-5 py-4">
          <span className="flex h-10 w-10 items-center justify-center rounded-full bg-emerald-100 text-emerald-700"><ShieldCheck className="h-5 w-5" aria-hidden="true" /></span>
          <div>
            <h2 className="font-bold text-[#0A1E3D]">Accès sécurisé</h2>
            <p className="text-xs text-slate-500">{info.nb_jours} jour(s) à ressaisir · lien valable jusqu'au {new Date(info.expire_le).toLocaleDateString("fr-FR")}</p>
          </div>
        </div>
        <div className="space-y-4 border-l-4 border-[#1E90FF] p-5">
          <Champ libelle="Votre numéro WhatsApp" icone={Phone} obligatoire aide="8 chiffres suffisent au Burkina Faso. Seuls les numéros autorisés reçoivent un code.">
            <input className={champ} inputMode="tel" value={telephone} onChange={(e) => setTelephone(e.target.value)} placeholder="70 12 34 56" data-testid="ressaisie-telephone" />
          </Champ>
          <button type="button" disabled={occupe || attente > 0 || telephone.replace(/\D/g, "").length < 8} onClick={demanderCode} data-testid="ressaisie-demander-code"
                  className="inline-flex w-full items-center justify-center gap-2 rounded-md bg-[#1E90FF] px-4 py-2 text-sm font-semibold text-white disabled:opacity-50">
            <KeyRound className="h-4 w-4" aria-hidden="true" />{attente > 0 ? `Nouveau code possible dans ${attente} s` : codeDemande ? "Renvoyer un code" : "Recevoir le code par WhatsApp"}
          </button>
          {codeDemande && (
            <>
              <Champ libelle="Code reçu par WhatsApp" icone={KeyRound} obligatoire aide={`6 chiffres, valable ${info.duree_code_min} minutes.`}>
                <input className={`${champ} tracking-widest`} inputMode="numeric" maxLength={6} value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} placeholder="••••••" data-testid="ressaisie-code" />
              </Champ>
              <Champ libelle="Votre nom" icone={User} obligatoire aide="Il est noté sur chaque pièce que vous saisissez.">
                <input className={champ} value={nom} onChange={(e) => setNom(e.target.value)} placeholder={EXEMPLE_NOM} data-testid="ressaisie-nom" />
              </Champ>
              <button type="button" disabled={occupe || code.length !== 6 || nom.trim().length < 2} onClick={verifier} data-testid="ressaisie-verifier"
                      className="inline-flex w-full items-center justify-center gap-2 rounded-md bg-emerald-600 px-4 py-2 text-sm font-semibold text-white disabled:opacity-50">
                <BadgeCheck className="h-4 w-4" aria-hidden="true" />Ouvrir la saisie
              </button>
            </>
          )}
        </div>
      </div>
    ) });
  }

  if (!donnees) return Cadre({ children: <p className="flex items-center gap-2 text-slate-600"><Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> Lecture des jours à ressaisir…</p> });

  // --- 2. Liste des jours ---------------------------------------------------------------------------------------------------
  if (!jour) {
    return Cadre({ children: (
      <section>
        <div className="mb-3 flex flex-wrap items-center gap-3">
          <h2 className="flex-1 text-lg font-bold text-[#0A1E3D]"><CalendarDays className="mr-2 inline h-5 w-5 text-[#1E90FF]" aria-hidden="true" />Jours à ressaisir</h2>
          <span className="text-sm text-slate-600">{donnees.nb_termines} / {donnees.jours.length} terminé(s) · {donnees.nb_pieces} pièce(s) · {donnees.nom}</span>
          <button type="button" onClick={() => chargerJours(true)} title="Actualiser" aria-label="Actualiser" className="rounded-md border border-slate-300 bg-white p-2 hover:bg-slate-100" data-testid="ressaisie-actualiser-jours">
            <RefreshCw className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>
        <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
          <table className="w-full text-sm">
            <thead className="bg-slate-100 text-left text-slate-700">
              <tr>
                <ThTri cle="jour" tri={triJours.tri} onTri={triJours.basculer}>Jour</ThTri>
                <ThTri cle="etat" tri={triJours.tri} onTri={triJours.basculer}>État</ThTri>
                <ThTri cle="nombre" tri={triJours.tri} onTri={triJours.basculer} droite>Pièces</ThTri>
                <ThTri cle="montant" tri={triJours.tri} onTri={triJours.basculer} droite>Montant</ThTri>
                <th className="p-2 text-right">Action</th>
              </tr>
            </thead>
            <tbody>
              {triJours.lignes.map((j) => (
                <tr key={j.jour} className="border-t border-slate-100 hover:bg-sky-50">
                  <td className="p-2 font-medium capitalize">{j.libelle}</td>
                  <td className="p-2"><span className={`rounded-full px-2 py-0.5 text-xs font-semibold ${COULEUR_ETAT[j.etat]}`}>{j.etat_libelle}</span>{j.termine_par && <span className="ml-2 text-xs text-slate-500">par {j.termine_par}</span>}</td>
                  <td className="p-2 text-right tabular-nums">{fr(j.nombre)}</td>
                  <td className="p-2 text-right tabular-nums">{fr(j.montant)}</td>
                  <td className="p-2 text-right">
                    <button type="button" onClick={() => chargerJour(j.jour)} title={j.etat === "termine" ? "Consulter ce jour" : "Saisir ce jour"} aria-label={`Ouvrir le ${j.libelle}`}
                            className="rounded-md p-2 text-[#1E90FF] hover:bg-sky-100" data-testid={`ressaisie-ouvrir-${j.jour}`}><Pencil className="h-4 w-4" aria-hidden="true" /></button>
                  </td>
                </tr>
              ))}
            </tbody>
            <tfoot className="border-t-2 border-slate-300 bg-slate-50 font-bold text-emerald-800">
              <tr><td className="p-2" colSpan={2}>Total · {donnees.jours.length} jour(s)</td><td className="p-2 text-right tabular-nums">{fr(donnees.nb_pieces)}</td>
                <td className="p-2 text-right tabular-nums">{fr(donnees.jours.reduce((s, j) => s + (j.montant || 0), 0))}</td><td /></tr>
            </tfoot>
          </table>
        </div>
      </section>
    ) });
  }

  // --- 3. Pièces d'un jour --------------------------------------------------------------------------------------------------
  return Cadre({ children: (
    <section>
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <button type="button" onClick={() => { setJour(null); chargerJours(); }} title="Retour aux jours" aria-label="Retour aux jours" className="rounded-md border border-slate-300 bg-white p-2 hover:bg-slate-100" data-testid="ressaisie-retour">
          <ArrowLeft className="h-4 w-4" aria-hidden="true" />
        </button>
        <h2 className="flex-1 text-lg font-bold capitalize text-[#0A1E3D]">{jour.libelle}{jour.termine && <span className="ml-2 rounded-full bg-emerald-100 px-2 py-0.5 text-xs font-semibold normal-case text-emerald-800">Terminé</span>}</h2>
        <button type="button" onClick={() => chargerJour(jour.jour, true)} title="Actualiser" aria-label="Actualiser" className="rounded-md border border-slate-300 bg-white p-2 hover:bg-slate-100" data-testid="ressaisie-actualiser-pieces">
          <RefreshCw className="h-4 w-4" aria-hidden="true" />
        </button>
        {jour.termine
          ? <button type="button" onClick={() => terminer(false)} title="Rouvrir ce jour" aria-label="Rouvrir ce jour" className="rounded-md border border-amber-300 bg-white p-2 text-amber-700 hover:bg-amber-50" data-testid="ressaisie-rouvrir"><Unlock className="h-4 w-4" aria-hidden="true" /></button>
          : <>
              <button type="button" onClick={() => terminer(true)} title="Déclarer ce jour terminé" aria-label="Déclarer ce jour terminé" className="rounded-md border border-emerald-300 bg-white p-2 text-emerald-700 hover:bg-emerald-50" data-testid="ressaisie-terminer"><BadgeCheck className="h-4 w-4" aria-hidden="true" /></button>
              <button type="button" onClick={() => ouvrirFiche(null)} className="inline-flex items-center gap-2 rounded-md bg-[#1E90FF] px-3 py-2 text-sm font-semibold text-white" data-testid="ressaisie-nouvelle-piece"><Plus className="h-4 w-4" aria-hidden="true" />Nouvelle pièce</button>
            </>}
      </div>
      <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
        <table className="w-full text-sm">
          <thead className="bg-slate-100 text-left text-slate-700">
            <tr>
              <ThTri cle="reference" tri={triPieces.tri} onTri={triPieces.basculer}>Référence</ThTri>
              <ThTri cle="patient" tri={triPieces.tri} onTri={triPieces.basculer}>Patient</ThTri>
              <ThTri cle="dossier" tri={triPieces.tri} onTri={triPieces.basculer}>N° Dossier</ThTri>
              <ThTri cle="date_heure" tri={triPieces.tri} onTri={triPieces.basculer}>Date/Heure</ThTri>
              <ThTri cle="regle" tri={triPieces.tri} onTri={triPieces.basculer}>Réglé</ThTri>
              <ThTri cle="montant" tri={triPieces.tri} onTri={triPieces.basculer} droite>Montant</ThTri>
              <ThTri cle="part_assure" tri={triPieces.tri} onTri={triPieces.basculer} droite>Part Assuré</ThTri>
              <ThTri cle="part_assureur" tri={triPieces.tri} onTri={triPieces.basculer} droite>Part Assureur</ThTri>
              <ThTri cle="ppc" tri={triPieces.tri} onTri={triPieces.basculer} droite>% PEC</ThTri>
              <ThTri cle="preneur" tri={triPieces.tri} onTri={triPieces.basculer}>Pour (client preneur en charge)</ThTri>
              <ThTri cle="caissier" tri={triPieces.tri} onTri={triPieces.basculer}>Caissier</ThTri>
              <th className="p-2 text-right">Actions</th>
            </tr>
          </thead>
          <tbody>
            {triPieces.lignes.length === 0 && <tr><td colSpan={12} className="p-6 text-center text-slate-500">Aucune pièce saisie pour ce jour.</td></tr>}
            {triPieces.lignes.map((p) => (
              <tr key={p.id} className="border-t border-slate-100 hover:bg-sky-50" title={`Saisi par ${p.saisi_par || "?"}${p.modifie_par ? ` · modifié par ${p.modifie_par}` : ""}`}>
                <td className="p-2 font-medium">{p.reference}</td><td className="p-2">{p.patient}</td><td className="p-2">{p.dossier}</td>
                <td className="p-2 whitespace-nowrap">{dateHeure(p.date_heure)}</td><td className="p-2">{p.regle ? "✔" : ""}</td>
                <td className="p-2 text-right tabular-nums">{fr(p.montant)}</td><td className="p-2 text-right tabular-nums">{fr(p.part_assure)}</td>
                <td className="p-2 text-right tabular-nums">{fr(p.part_assureur)}</td><td className="p-2 text-right tabular-nums">{fr(p.ppc)}</td>
                <td className="p-2">{p.preneur}</td><td className="p-2">{p.caissier}</td>
                <td className="p-2 text-right whitespace-nowrap">
                  {!jour.termine && <>
                    <button type="button" onClick={() => ouvrirFiche(p)} title="Modifier" aria-label={`Modifier ${p.reference}`} className="rounded-md p-1.5 text-[#1E90FF] hover:bg-sky-100"><Pencil className="h-4 w-4" aria-hidden="true" /></button>
                    <button type="button" onClick={() => supprimer(p)} title="Supprimer" aria-label={`Supprimer ${p.reference}`} className="rounded-md p-1.5 text-red-600 hover:bg-red-50"><Trash2 className="h-4 w-4" aria-hidden="true" /></button>
                  </>}
                </td>
              </tr>
            ))}
          </tbody>
          <tfoot className="border-t-2 border-slate-300 bg-slate-50 font-bold text-emerald-800">
            <tr><td className="p-2" colSpan={5}>Total · {jour.totaux.nombre} pièce(s)</td><td className="p-2 text-right tabular-nums">{fr(jour.totaux.montant)}</td>
              <td className="p-2 text-right tabular-nums">{fr(jour.totaux.part_assure)}</td><td className="p-2 text-right tabular-nums">{fr(jour.totaux.part_assureur)}</td><td colSpan={4} /></tr>
          </tfoot>
        </table>
      </div>

      {/* Fenêtre unique pour créer ET modifier une pièce (règles 11, 16 et 20) */}
      <Dialog open={Boolean(fiche)} onOpenChange={(o) => { if (!o && (!modifiee || window.confirm("Fermer sans enregistrer ?"))) setFiche(null); }}>
        <DialogContent className="max-h-[92vh] w-[96vw] max-w-3xl overflow-y-auto p-0">
          <DialogHeader className="flex-row items-center gap-3 rounded-t-lg border-b border-slate-200 bg-slate-50 px-5 py-4">
            <span className="flex h-10 w-10 items-center justify-center rounded-full bg-[#1E90FF] text-white"><ReceiptText className="h-5 w-5" aria-hidden="true" /></span>
            <DialogTitle className="text-[#0A1E3D]">{fiche?.id ? "Modifier la pièce" : "Nouvelle pièce"} — {jour.libelle}</DialogTitle>
          </DialogHeader>
          {fiche && (
            <div className="space-y-5 px-5 py-4">
              <div className="grid gap-4 border-l-4 border-[#1E90FF] pl-4 sm:grid-cols-2">
                <Champ libelle="Référence" icone={Hash} obligatoire aide={natureFiche === "facture" ? "Facture d'hospitalisation." : natureFiche === "recu" ? "Reçu de caisse." : "Reçu : R-202612345 · facture d'hospitalisation : 0426/2026."}>
                  <input className={`${champ} uppercase`} value={fiche.reference} onChange={(e) => setFiche({ ...fiche, reference: e.target.value })} placeholder="R-202612345" autoFocus data-testid="piece-reference" />
                </Champ>
                <Champ libelle="Heure" icone={Clock} aide="Facultative ; la date est celle du jour ressaisi.">
                  <input type="time" className={champ} value={fiche.heure} onChange={(e) => setFiche({ ...fiche, heure: e.target.value })} data-testid="piece-heure" />
                </Champ>
                <Champ libelle="Patient" icone={User} obligatoire aide="Saisi en majuscules.">
                  <input className={`${champ} uppercase`} value={fiche.patient} onChange={(e) => setFiche({ ...fiche, patient: e.target.value.toUpperCase() })} placeholder="BADINI AWA" data-testid="piece-patient" />
                </Champ>
                <Champ libelle="N° Dossier" icone={FileText}>
                  <input className={champ} value={fiche.dossier} onChange={(e) => setFiche({ ...fiche, dossier: e.target.value })} data-testid="piece-dossier" />
                </Champ>
              </div>
              <div className="grid gap-4 border-l-4 border-emerald-500 pl-4 sm:grid-cols-2">
                <Champ libelle="Montant" icone={Coins} obligatoire aide="Total de la pièce.">
                  <input className={`${champ} text-right`} inputMode="decimal" value={fiche.montant} onChange={(e) => setFiche({ ...fiche, montant: e.target.value })} data-testid="piece-montant" />
                </Champ>
                <Champ libelle="% PEC" icone={Percent} aide="Pourcentage de prise en charge (0 à 100).">
                  <input className={`${champ} text-right`} inputMode="decimal" value={fiche.ppc} onChange={(e) => setFiche({ ...fiche, ppc: e.target.value })} data-testid="piece-ppc" />
                </Champ>
                <Champ libelle="Part Assuré" icone={Coins} aide={calcul?.partAssure !== null && fiche.part_assure === "" ? `Calculée : ${fr(calcul.partAssure)} (net payé par le patient).` : "Net payé par le patient à la caisse."}>
                  <input className={`${champ} text-right`} inputMode="decimal" value={fiche.part_assure} onChange={(e) => setFiche({ ...fiche, part_assure: e.target.value })} data-testid="piece-part-assure" />
                </Champ>
                <Champ libelle="Part Assureur" icone={Coins} aide={calcul?.partAssureur !== null && fiche.part_assureur === "" ? `Calculée : ${fr(calcul.partAssureur)} (pris en charge).` : "Pris en charge par l'assurance."}>
                  <input className={`${champ} text-right`} inputMode="decimal" value={fiche.part_assureur} onChange={(e) => setFiche({ ...fiche, part_assureur: e.target.value })} data-testid="piece-part-assureur" />
                </Champ>
                {calcul && calcul.ecart !== 0 && <p className="sm:col-span-2 rounded-md bg-red-50 px-3 py-2 text-sm font-semibold text-red-700">Écart de {fr(calcul.ecart)} : Montant ≠ Part Assuré + Part Assureur.</p>}
              </div>
              <div className="grid gap-4 border-l-4 border-amber-500 pl-4 sm:grid-cols-2">
                <Champ libelle="Pour (client preneur en charge)" icone={Users} aide="Choisissez dans la liste ou saisissez le nom lu sur la souche.">
                  <input className={champ} list="ressaisie-preneurs" value={fiche.preneur} onChange={(e) => setFiche({ ...fiche, preneur: e.target.value })} data-testid="piece-preneur" />
                </Champ>
                <Champ libelle="Caissier" icone={UserCheck} aide="Choisissez dans la liste ou saisissez le nom lu sur la souche.">
                  <input className={`${champ} uppercase`} list="ressaisie-caissiers" value={fiche.caissier} onChange={(e) => setFiche({ ...fiche, caissier: e.target.value })} data-testid="piece-caissier" />
                </Champ>
                <label className="flex items-center gap-2 text-sm font-semibold text-slate-700">
                  <input type="checkbox" className="h-4 w-4" checked={fiche.regle} onChange={(e) => setFiche({ ...fiche, regle: e.target.checked })} data-testid="piece-regle" />Pièce réglée
                </label>
                <datalist id="ressaisie-preneurs">{donnees.preneurs.map((p) => <option key={p} value={p} />)}</datalist>
                <datalist id="ressaisie-caissiers">{donnees.caissiers.map((c) => <option key={c} value={c} />)}</datalist>
              </div>
            </div>
          )}
          <div className="flex flex-wrap items-center gap-2 rounded-b-lg border-t border-slate-200 bg-slate-50 px-5 py-3">
            <span className="flex-1 text-xs font-semibold text-amber-700">{modifiee ? "Modifié, non enregistré" : ""}</span>
            <button type="button" onClick={() => { if (!modifiee || window.confirm("Fermer sans enregistrer ?")) setFiche(null); }} className="inline-flex items-center gap-2 rounded-md border border-slate-300 bg-white px-3 py-2 text-sm" data-testid="piece-annuler"><X className="h-4 w-4" aria-hidden="true" />Annuler</button>
            {fiche && !fiche.id && <button type="button" disabled={occupe || !modifiee} onClick={() => enregistrer(true)} className="inline-flex items-center gap-2 rounded-md border border-[#1E90FF] bg-white px-3 py-2 text-sm font-semibold text-[#1E90FF] disabled:opacity-50" data-testid="piece-enregistrer-suivante"><Plus className="h-4 w-4" aria-hidden="true" />Enregistrer et suivante</button>}
            <button type="button" disabled={occupe || !modifiee} onClick={() => enregistrer(false)} className="inline-flex items-center gap-2 rounded-md bg-[#1E90FF] px-3 py-2 text-sm font-semibold text-white disabled:opacity-50" data-testid="piece-enregistrer"><Save className="h-4 w-4" aria-hidden="true" />Enregistrer</button>
          </div>
        </DialogContent>
      </Dialog>
    </section>
  ) });
}
