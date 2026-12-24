/*
  Lot 601 — « Pointages Des Consultations » (administrateur) : lire les photos des pages de pointage et retrouver les reçus.
    1. Choisir les photos : l'IA transcrit (chaque photo est archivée comme preuve, avec un numéro repris sur le PDF).
    2. Corriger les lignes (patient, n° de patient ou de reçu, montant), puis « Enregistrer ».
    3. Choisir le client et « Chercher Les Reçus » : lecture seule dans sa base Biolog, par le service Windows Loois.
  API : /admin/pointage-consultations (backend/routes/pointage_consultations.py).
*/
import React, { useCallback, useEffect, useRef, useState } from "react";
import { AlertTriangle, BedDouble, CheckCircle2, Download, FileImage, FileText, HelpCircle, ListFilter, Plus, ReceiptText, RefreshCw, Save, Search, Trash2, XCircle, Send, History, UserSearch, Lock, LockOpen, TableProperties, Image as ImageIcon } from "lucide-react";
import { toast } from "sonner";
import { apiClient } from "@/lib/api";
import ThTri from "@/components/ThTri";
import AccesPointagesRecus from "@/components/AccesPointagesRecus";
import JaugeTraitement from "@/components/JaugeTraitement";
import { nomPdf } from "@/lib/pointagePdf";
import PdfPeriodePointages from "@/components/PdfPeriodePointages";
import { ChoixPatient, HistoriquePointage, OngletPhoto, PageEntete, PhotoFlottante } from "@/components/PreuvesPointage";
import { useTri } from "@/lib/tri";

const API = "/admin/pointage-consultations";
const erreurDe = (e, defaut) => (typeof e?.response?.data?.detail === "string" ? e.response.data.detail : defaut);
const fr = (n) => (n === null || n === undefined || n === "" ? "" : Number(n).toLocaleString("fr-FR"));
const jour = (iso) => (iso ? iso.slice(0, 10).split("-").reverse().join("/") : "");
const enCours = (etat) => etat === "lecture" || etat === "recherche";
const saisie = "w-full rounded border border-slate-300 bg-white px-2 py-1 text-sm focus:outline-none focus:ring-2 focus:ring-[#1E90FF]";

// Verdict d'une ligne : pictogramme + texte (jamais la couleur seule).
const VERDICTS = {
  trouve: { libelle: "Trouvé", icone: CheckCircle2, couleur: "text-emerald-700" },
  a_verifier: { libelle: "À vérifier", icone: AlertTriangle, couleur: "text-orange-700" },
  plusieurs: { libelle: "Plusieurs reçus", icone: ListFilter, couleur: "text-violet-700" },
  sans_recu: { libelle: "Aucun reçu", icone: XCircle, couleur: "text-red-700" },
  dossier_inconnu: { libelle: "Patient inconnu", icone: XCircle, couleur: "text-red-700" },
  sans_numero: { libelle: "Sans numéro", icone: HelpCircle, couleur: "text-slate-600" },
};

const bouton = "inline-flex items-center gap-2 rounded-md px-3 py-2 text-sm font-semibold disabled:opacity-40";
// Lot 609 : nature de la pièce (colonne « Caisse » de Biolog : NTC = reçu de caisse, FCT = facture d'hospitalisation).
const NATURES = {
  recu: { libelle: "Reçu de caisse", icone: ReceiptText, couleur: "text-emerald-700" },
  facture: { libelle: "Facture d'hospitalisation", icone: BedDouble, couleur: "text-violet-700" },
};
const natureDe = (l) => (l.reference ? NATURES[l.nature || "recu"] : null);
const numeroDe = (l) => l.reference_lue || l.dossier || "";
// Motif d'une ligne non retrouvée (mêmes phrases que le PDF envoyé au correspondant).
const motif = (l) => {
  const r = (l.remarques || []).join(" ; ");
  if (l.verdict === "a_verifier") return r;
  if (l.verdict === "plusieurs") return "Choisissez le bon reçu";
  if (l.verdict === "sans_recu") return [l.reference_lue ? `Reçu ${l.reference_lue} introuvable` : "Aucun reçu pour ce patient", r].filter(Boolean).join(" ; ");
  if (l.verdict === "dossier_inconnu") return "N° de patient introuvable dans Biolog";
  if (l.verdict === "sans_numero") return "N° absent ou illisible";
  return "";
};

export default function PointageConsultationsAdmin() {
  const [lectures, setLectures] = useState(null);
  const [doc, setDoc] = useState(null);              // lecture ouverte
  const [lignes, setLignes] = useState([]);          // copie modifiable des lignes
  const [modifie, setModifie] = useState(false);
  const [clients, setClients] = useState([]);
  const [client, setClient] = useState("");
  const [occupe, setOccupe] = useState(false);
  const [depart, setDepart] = useState("");           // lot 604 : numéro de départ, facultatif
  const [photos, setPhotos] = useState(null);        // lot 615 : { envoi, page } dont les photos sont affichées
  const [historique, setHistorique] = useState(null);
  const [actif, setActif] = useState("");            // lot 616 : ligne en cours d'édition
  const [filtre, setFiltre] = useState("");          // lot 616 : verdict affiché ("" = tous)
  const [choix, setChoix] = useState(null);          // lot 616 : patients proposés pour un nom
  const [onglet, setOnglet] = useState("contenu");   // lot 618 : « contenu » ou « photo »
  const [filtrePage, setFiltrePage] = useState("");  // lot 618 : page affichée ("" = toutes)
  const [pagePhoto, setPagePhoto] = useState(1);
  const [coches, setCoches] = useState([]);          // lot 618 : lignes sélectionnées pour le verrouillage
  const minuteur = useRef(null);

  const [relire, setRelire] = useState(0);   // lot 603.1 : « Actualiser » relit aussi les correspondants et leur suivi
  const poser = useCallback((d) => {
    setDoc(d);
    setLignes(d.lignes.map((l) => ({ ...l, numero: numeroDe(l) })));
    setModifie(false);
    if (d.client) setClient(d.client);
    if (d.depart) setDepart(d.depart);
  }, []);

  const lister = useCallback(async (avecToast = false) => {
    const t = avecToast ? toast.loading("Actualisation en cours…") : null;
    try {
      const [a, b] = await Promise.all([apiClient.get(API), apiClient.get(`${API}/clients`)]);
      setLectures(a.data.lectures);
      setClients(b.data.clients);
      if (t) toast.success(`${a.data.lectures.length} lecture(s) relue(s)`, { id: t });
    } catch (e) {
      toast.error(erreurDe(e, "Chargement impossible"), { id: t || undefined });
    }
  }, []);

  useEffect(() => { lister(); }, [lister]);
  useEffect(() => { setFiltrePage(""); setCoches([]); setOnglet("contenu"); }, [doc?.id]);

  // Tant qu'un travail tourne sur le serveur, on relit la lecture toutes les 2 secondes.
  useEffect(() => {
    if (!doc || !enCours(doc.etat)) return undefined;
    minuteur.current = setTimeout(async () => {
      try {
        const { data } = await apiClient.get(`${API}/${doc.id}`);
        poser(data);
        if (!enCours(data.etat)) {
          if (data.erreur) toast.error(data.erreur);
          else toast.success(doc.etat === "lecture" ? `${data.lignes.length} ligne(s) lue(s)` : `${data.lignes.filter((l) => l.reference).length} reçu(s) retrouvé(s)`);
          lister();
        }
      } catch {
        setDoc((d) => (d ? { ...d } : d));            // réseau coupé : on réessaie au tour suivant
      }
    }, 2000);
    return () => clearTimeout(minuteur.current);
  }, [doc, poser, lister]);

  const ouvrir = async (id) => {
    if (modifie && !window.confirm("Des corrections ne sont pas enregistrées. Les abandonner ?")) return;
    try {
      poser((await apiClient.get(`${API}/${id}`)).data);
    } catch (e) { toast.error(erreurDe(e, "Ouverture impossible")); }
  };

  const deposer = async (fichiers) => {
    if (!fichiers.length) return;
    const corps = new FormData();
    fichiers.forEach((f) => corps.append("photos", f));
    corps.append("depart", depart);
    setOccupe(true);
    const t = toast.loading("Envoi des photos en cours…");
    try {
      const { data } = await apiClient.post(API, corps, { headers: { "Content-Type": "multipart/form-data" } });
      poser((await apiClient.get(`${API}/${data.id}`)).data);
      toast.success("Photos reçues : lecture en cours…", { id: t });
      lister();
    } catch (e) { toast.error(erreurDe(e, "Envoi impossible"), { id: t }); }
    setOccupe(false);
  };

  const changer = (id, champ, valeur) => {
    setLignes((ls) => ls.map((l) => (l.id === id ? { ...l, [champ]: valeur } : l)));
    setModifie(true);
  };
  const ajouter = () => {
    const page = Number(filtrePage) || (lignes.length ? lignes[lignes.length - 1].page : 1);
    if (pageClose(page)) { toast.error(`La page ${page} est clôturée`); return; }
    setFiltre("");
    setLignes((ls) => [...ls, { id: `n${Date.now()}`, page, patient: "", numero: "", montant: "", verdict: "", remarques: [], recus: [] }]);
    setModifie(true);
  };
  const retirer = (id) => { setLignes((ls) => ls.filter((l) => l.id !== id)); setModifie(true); };

  const enregistrer = async () => {
    const t = toast.loading("Enregistrement en cours…");
    try {
      const envoi = lignes.map((l) => ({ id: l.id, page: l.page, patient: l.patient, dossier: l.numero, reference_lue: /^\s*r/i.test(l.numero) ? l.numero : "", montant: l.montant, doute: l.doute || "" }));
      poser((await apiClient.put(`${API}/${doc.id}/lignes`, { lignes: envoi })).data);
      toast.success("Corrections enregistrées", { id: t });
    } catch (e) { toast.error(erreurDe(e, "Enregistrement impossible"), { id: t }); }
  };

  const chercher = async () => {
    try {
      await apiClient.post(`${API}/${doc.id}/rechercher`, { client, depart });
      poser({ ...doc, etat: "recherche", client, erreur: "", avancement: 50, etape: "Recherche demandée", travail_le: new Date().toISOString() });
      toast.info(`Recherche chez ${client} en cours…`);
    } catch (e) { toast.error(erreurDe(e, "Recherche impossible")); }
  };

  const choisirRecu = async (l, reference) => {
    try {
      const { data } = await apiClient.put(`${API}/${doc.id}/lignes/${l.id}/recu`, { reference });
      setLignes((ls) => ls.map((x) => (x.id === l.id ? { ...data, numero: numeroDe(data) } : x)));
      toast.success(`Reçu ${reference} retenu`);
    } catch (e) { toast.error(erreurDe(e, "Choix impossible")); }
  };

  // Lot 616 — ce qui a été tapé sur une ligne et pas encore enregistré.
  const origineDe = (id) => doc?.lignes.find((x) => x.id === id);
  const differe = (l) => { const o = origineDe(l.id); return !o || l.patient !== o.patient || String(l.numero) !== String(numeroDe(o)) || String(l.montant ?? "") !== String(o.montant ?? ""); };

  // Le numéro donne l'identité et les reçus : la ligne est rapprochée et enregistrée tout de suite (annoncé par le message).
  const appliquer = async (l, numero) => {
    if (!client) { toast.error("Choisissez d'abord le client (base Biolog)"); return; }
    const t = toast.loading(`Recherche du patient n° ${numero} en cours…`);
    try {
      const { data } = await apiClient.post(`${API}/${doc.id}/lignes/${l.id}/patient`, { client, numero: String(numero), montant: l.montant });
      const neuve = { ...data, numero: numeroDe(data) };
      const suivantes = lignes.map((x) => (x.id === l.id ? neuve : x));
      setLignes(suivantes);
      setDoc((d) => ({ ...d, lignes: d.lignes.map((x) => (x.id === l.id ? data : x)) }));
      setModifie(suivantes.some((x) => x.id !== l.id && differe(x)) || suivantes.length !== doc.lignes.length);
      toast.success(`${data.patient} : ligne enregistrée (${VERDICTS[data.verdict]?.libelle || "à vérifier"})`, { id: t });
    } catch (e) { toast.error(erreurDe(e, "Recherche impossible"), { id: t }); }
  };

  const chercherNom = async (l) => {
    if (!client) { toast.error("Choisissez d'abord le client (base Biolog)"); return; }
    const t = toast.loading("Recherche du nom en cours…");
    try {
      const { data } = await apiClient.post(`${API}/patients`, { client, nom: l.patient });
      if (!data.patients.length) { toast.error("Aucun patient ne ressemble à ce nom", { id: t }); return; }
      toast.success(`${data.patients.length} patient(s) trouvé(s)`, { id: t });
      setChoix({ ligne: l, nom: l.patient, patients: data.patients });
    } catch (e) { toast.error(erreurDe(e, "Recherche impossible"), { id: t }); }
  };

  // Lot 618 — verrouillage (les lignes doivent être enregistrées) et clôture d'une page.
  const pageClose = (n) => doc?.pages.some((p) => p.page === n && p.close);
  const verrouiller = async (ids, oui) => {
    const t = toast.loading(oui ? "Verrouillage en cours…" : "Déverrouillage en cours…");
    try {
      poser((await apiClient.put(`${API}/${doc.id}/verrous`, { ids, verrouiller: oui })).data);
      setCoches([]);
      toast.success(`${ids.length} ligne(s) ${oui ? "verrouillée(s)" : "déverrouillée(s)"}`, { id: t });
    } catch (e) { toast.error(erreurDe(e, "Verrouillage impossible"), { id: t }); }
  };
  const cloturer = async (page, oui) => {
    if (!window.confirm(oui ? `Clôturer la page ${page} ? Ses lignes ne pourront plus être modifiées.` : `Rouvrir la page ${page} ? La réouverture est inscrite dans l'historique.`)) return;
    const t = toast.loading(oui ? "Clôture en cours…" : "Réouverture en cours…");
    try {
      poser((await apiClient.put(`${API}/${doc.id}/pages/${page}/cloture`, { cloturer: oui })).data);
      toast.success(oui ? `Page ${page} clôturée` : `Page ${page} rouverte`, { id: t });
    } catch (e) { toast.error(erreurDe(e, "Impossible"), { id: t }); }
  };

  const supprimer = async () => {
    if (!window.confirm("Supprimer définitivement cette lecture et ses lignes ?")) return;
    try {
      await apiClient.delete(`${API}/${doc.id}`);
      setDoc(null); setLignes([]); setModifie(false);
      toast.success("Lecture supprimée");
      lister();
    } catch (e) { toast.error(erreurDe(e, "Suppression impossible")); }
  };

  const ouvrirPdf = async () => {
    const t = toast.loading("Préparation du PDF…");
    try {
      const { data } = await apiClient.get(`${API}/${doc.id}/pdf`, { responseType: "blob" });
      const a = document.createElement("a");
      a.href = URL.createObjectURL(data);
      a.download = nomPdf(doc.client, doc.id, doc.cherche_le || doc.cree_le);
      a.click();
      toast.success("PDF téléchargé", { id: t });
    } catch (e) { toast.error(erreurDe(e, "PDF impossible"), { id: t }); }
  };

  // Lot 613 — relit les reçus, refait le PDF et le renvoie à l'expéditeur (la photo n'est plus nécessaire).
  const refaire = async () => {
    if (!window.confirm(`Relire les reçus, puis renvoyer le nouveau PDF par WhatsApp au +${doc.numero} ?`)) return;
    const t = toast.loading("Relecture en cours…");
    try {
      await apiClient.post(`${API}/${doc.id}/refaire`);
      toast.success("Relecture lancée : le PDF partira à la fin", { id: t });
      ouvrir(doc.id);
    } catch (e) { toast.error(erreurDe(e, "Impossible de refaire le PDF"), { id: t }); }
  };

  const exporter = () => {
    const cellule = (v) => {
      const t = String(v ?? "");
      return `"${(/^[=+\-@]/.test(t) ? `'${t}` : t).replace(/"/g, '""')}"`;       // jamais de formule dans Excel
    };
    const titres = ["Page", "Patient lu", "N° lu", "Montant lu", "Patient Biolog", "Reçu ou facture", "Nature", "Date du reçu", "Montant du reçu", "Verdict", "Motif"];
    const corps = lignes.map((l) => [l.page, l.patient, l.numero, l.montant ?? "", l.patient_biolog, l.reference, natureDe(l)?.libelle || "", jour(l.date_recu), l.montant_recu ?? "", VERDICTS[l.verdict]?.libelle || "", motif(l)]);
    const texte = [titres, ...corps].map((r) => r.map(cellule).join(";")).join("\r\n");
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob(["\ufeff" + texte], { type: "text/csv;charset=utf-8" }));
    a.download = `pointages-consultations-${doc.id}.csv`;
    a.click();
    URL.revokeObjectURL(a.href);
  };

  const dePage = filtrePage ? lignes.filter((l) => l.page === Number(filtrePage)) : lignes;
  const affichees = filtre ? dePage.filter((l) => l.verdict === filtre) : dePage;
  const { lignes: triees, tri, basculer } = useTri(affichees, {
    page: (l) => l.page, patient: (l) => l.patient, numero: (l) => Number(String(l.numero).replace(/\D/g, "")) || "", montant: (l) => (l.montant === "" || l.montant === null ? "" : Number(l.montant)),
    biolog: (l) => l.patient_biolog, reference: (l) => l.reference, montant_recu: (l) => l.montant_recu ?? "", date_recu: (l) => l.date_recu || "", verdict: (l) => VERDICTS[l.verdict]?.libelle || "",
  });
  const somme = (cle) => triees.reduce((s, l) => s + (Number(String(l[cle] ?? "").replace(/\s/g, "")) || 0), 0);
  const fige = !doc || enCours(doc.etat);
  // Sélection : seules les lignes enregistrées et affichées comptent ; les pages clôturées ne se (dé)verrouillent plus.
  const selectionnables = triees.filter((l) => origineDe(l.id) && !pageClose(l.page));
  const selection = selectionnables.filter((l) => coches.includes(l.id));
  const aVerrouiller = selection.filter((l) => !l.verrou).map((l) => l.id);
  const aDeverrouiller = selection.filter((l) => l.verrou).map((l) => l.id);

  return (
    <div className="space-y-4" data-testid="pointage-consultations">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="flex items-center gap-2 text-xl font-bold text-[#0E1F3D]"><ReceiptText className="h-5 w-5 text-[#1E90FF]" aria-hidden="true" />Pointages Des Consultations</h1>
        <div className="boutons-distincts flex flex-wrap gap-2">
          <label className={`${bouton} cursor-pointer bg-[#1E90FF] text-white ${occupe ? "pointer-events-none opacity-40" : ""}`}>
            <FileImage className="h-4 w-4" aria-hidden="true" />Lire Des Photos
            <input type="file" accept="image/*" multiple className="sr-only" data-testid="photos" onChange={(e) => { deposer(Array.from(e.target.files || [])); e.target.value = ""; }} />
          </label>
          <button type="button" className={`${bouton} border border-slate-300 bg-white`} onClick={() => { lister(true); setRelire((n) => n + 1); if (doc && !modifie) ouvrir(doc.id); }}><RefreshCw className="h-4 w-4" aria-hidden="true" />Actualiser</button>
        </div>
      </div>
      <p className="text-xs text-muted-foreground">Les photos (noms de patients) sont envoyées au service d'IA d'Anthropic pour être transcrites ; SAWALI les archive, numérotées, comme preuves jointes au PDF. La recherche des reçus lit la base du client sans rien y écrire.</p>

      <AccesPointagesRecus clients={clients} relire={relire} />

      <PhotoFlottante envoi={photos?.envoi} page={photos?.page} onClose={() => setPhotos(null)} />
      <ChoixPatient choix={choix} onClose={() => setChoix(null)} onChoisir={(p) => { const l = choix.ligne; setChoix(null); appliquer(l, p.numero); }} />
      <HistoriquePointage envoi={historique} onClose={() => setHistorique(null)} />

      <PdfPeriodePointages clients={clients} apresRelecture={() => { if (doc?.id) ouvrir(doc.id); }} />

      {lectures && lectures.length > 0 && (
        <label className="block max-w-xl text-sm">
          <span className="text-xs font-semibold text-slate-700">Lectures précédentes</span>
          <select className={saisie} value={doc?.id || ""} onChange={(e) => e.target.value && ouvrir(e.target.value)}>
            <option value="">— Choisir —</option>
            {lectures.map((l) => (
              <option key={l.id} value={l.id}>{`${jour(l.cree_le)} · ${l.medecins || "médecin ?"} · page(s) du ${l.dates.split(", ").map(jour).join(", ") || "?"} · ${l.trouves}/${l.lignes} reçu(s)`}</option>
            ))}
          </select>
        </label>
      )}

      {doc && (
        <div className="space-y-3">
          {doc.pages.map((p) => (
            <PageEntete key={`${doc.id}-${p.page}`} doc={doc} page={p} nbLignes={lignes.filter((l) => l.page === p.page).length} fige={fige || modifie || !!p.close}
                        onVoir={(page) => setPhotos({ envoi: doc.id, page })} onEnregistre={poser} />
          ))}
          {enCours(doc.etat) && <JaugeTraitement avancement={doc.avancement} etape={doc.etape} depuis={doc.travail_le} />}
          {doc.erreur && <p className="text-sm font-semibold text-red-700" role="alert">{doc.erreur}</p>}

          <div className="flex flex-wrap items-end gap-2">
            <label className="text-sm">
              <span className="block text-xs font-semibold text-slate-700">Client (base Biolog) *</span>
              <select className={`${saisie} min-w-[12rem]`} value={client} onChange={(e) => setClient(e.target.value)} data-testid="client">
                <option value="">— Choisir —</option>
                {client && !clients.some((c) => c.code === client) && <option value={client}>{client}</option>}
                {clients.map((c) => <option key={c.code} value={c.code}>{`${c.code} — ${c.en_ligne ? "en ligne" : "hors ligne"}`}</option>)}
              </select>
            </label>
            <label className="text-sm">
              <span className="block text-xs font-semibold text-slate-700">Numéro de départ (facultatif)</span>
              <input className={`${saisie} w-44 text-right tabular-nums`} inputMode="numeric" value={depart} placeholder="6 chiffres" onChange={(e) => setDepart(e.target.value.replace(/\D/g, "").slice(0, 9))} data-testid="depart" />
            </label>
            <div className="boutons-distincts flex flex-wrap gap-2">
              <button type="button" className={`${bouton} bg-emerald-600 text-white`} disabled={fige || modifie || !client || !lignes.length} onClick={chercher} data-testid="chercher"
                      title={modifie ? "Enregistrez d'abord vos corrections" : "Chercher les reçus dans la base du client"}><Search className="h-4 w-4" aria-hidden="true" />Chercher Les Reçus</button>
              <button type="button" className={`${bouton} bg-[#1E90FF] text-white`} disabled={fige || !modifie} onClick={enregistrer} data-testid="enregistrer"><Save className="h-4 w-4" aria-hidden="true" />Enregistrer</button>
              <button type="button" className={`${bouton} border border-slate-300 bg-white`} disabled={fige} onClick={ajouter}><Plus className="h-4 w-4" aria-hidden="true" />Ajouter Une Ligne</button>
              <button type="button" className={`${bouton} border border-slate-300 bg-white`} disabled={!lignes.length} onClick={exporter}><Download className="h-4 w-4" aria-hidden="true" />Exporter (CSV)</button>
              <button type="button" className={`${bouton} border border-slate-300 bg-white`} disabled={fige || modifie || !lignes.length} onClick={ouvrirPdf}><FileText className="h-4 w-4" aria-hidden="true" />PDF</button>
              <button type="button" className={`${bouton} border border-slate-300 bg-white`} onClick={() => setHistorique(doc.id)} data-testid="historique"><History className="h-4 w-4" aria-hidden="true" />Historique</button>
              {doc.numero && doc.client && <button type="button" className={`${bouton} border border-emerald-600 bg-white text-emerald-700`} disabled={fige || modifie || !lignes.length} onClick={refaire} data-testid="refaire"><Send className="h-4 w-4" aria-hidden="true" />Refaire Et Renvoyer</button>}
              <button type="button" className={`${bouton} border border-red-300 bg-white text-red-700`} disabled={fige || doc.pages.some((p) => p.close)} onClick={supprimer} title={doc.pages.some((p) => p.close) ? "Une page est clôturée : rouvrez-la d'abord" : "Supprimer cette lecture"}><Trash2 className="h-4 w-4" aria-hidden="true" />Supprimer</button>
            </div>
            {modifie && <span className="text-sm font-semibold text-orange-700">Modifié, non enregistré</span>}
          </div>

          <div role="tablist" className="flex flex-wrap gap-1 border-b border-slate-200">
            {[["contenu", "Contenu", TableProperties], ["photo", "Photo/Image", ImageIcon]].map(([id, libelle, Icone]) => (
              <button key={id} type="button" role="tab" aria-selected={onglet === id} data-testid={`lecture-onglet-${id}`}
                      onClick={() => { if (id === "photo") setPagePhoto(Number(filtrePage) || lignes.find((l) => l.id === actif)?.page || doc.pages[0]?.page || 1); setOnglet(id); }}
                      className={`inline-flex items-center gap-2 rounded-t-md px-4 py-2 text-sm ${onglet === id ? "bg-[#0A1E3D] font-bold text-white" : "text-slate-700 hover:bg-slate-100"}`}>
                <Icone className="h-4 w-4" aria-hidden="true" /><span className={onglet === id ? "border-b-2 border-[#1E90FF]" : ""}>{libelle}</span>
              </button>
            ))}
          </div>

          {onglet === "photo" && <OngletPhoto doc={doc} page={pagePhoto} onPage={setPagePhoto} onEnregistre={(d) => (modifie ? setDoc((x) => ({ ...x, pages: d.pages })) : poser(d))} />}

          {onglet === "contenu" && <>
          <div className="flex flex-wrap items-center gap-3">
          <label className="inline-flex items-center gap-2 text-sm font-semibold text-slate-700">
            Page
            <select className={`${saisie} w-48`} value={filtrePage} onChange={(e) => setFiltrePage(e.target.value)} data-testid="filtre-page">
              <option value="">{`Toutes les pages (${doc.pages.length})`}</option>
              {doc.pages.map((p) => <option key={p.page} value={p.page}>{`Page ${p.page} (${lignes.filter((l) => l.page === p.page).length})${p.close ? " · clôturée" : ""}`}</option>)}
            </select>
          </label>
          <label className="inline-flex items-center gap-2 text-sm font-semibold text-slate-700">
            <ListFilter className="h-4 w-4 text-violet-700" aria-hidden="true" />Afficher
            <select className={`${saisie} w-64`} value={filtre} onChange={(e) => setFiltre(e.target.value)} data-testid="filtre-verdict">
              <option value="">{`Toutes les lignes (${dePage.length})`}</option>
              {Object.entries(VERDICTS).map(([cle, v]) => <option key={cle} value={cle}>{`${v.libelle} (${dePage.filter((l) => l.verdict === cle).length})`}</option>)}
            </select>
          </label>
          </div>

          <div className="boutons-distincts flex flex-wrap items-center gap-2">
            <button type="button" className={`${bouton} border border-slate-300 bg-white text-[#0A1E3D]`} disabled={fige || modifie || !aVerrouiller.length} onClick={() => verrouiller(aVerrouiller, true)} data-testid="verrouiller"
                    title={modifie ? "Enregistrez d'abord vos corrections" : "Verrouiller les lignes cochées"}><Lock className="h-4 w-4" aria-hidden="true" />Verrouiller ({aVerrouiller.length})</button>
            <button type="button" className={`${bouton} border border-slate-300 bg-white text-orange-700`} disabled={fige || modifie || !aDeverrouiller.length} onClick={() => verrouiller(aDeverrouiller, false)} data-testid="deverrouiller"
                    title={modifie ? "Enregistrez d'abord vos corrections" : "Déverrouiller les lignes cochées"}><LockOpen className="h-4 w-4" aria-hidden="true" />Déverrouiller ({aDeverrouiller.length})</button>
            {doc.pages.filter((p) => !filtrePage || p.page === Number(filtrePage)).map((p) => {
              const de = doc.lignes.filter((l) => l.page === p.page);
              if (p.close) return <button key={p.page} type="button" className={`${bouton} border border-orange-400 bg-white text-orange-700`} disabled={fige || modifie} onClick={() => cloturer(p.page, false)}
                                          title={`Clôturée le ${jour(p.close.le)} par ${p.close.par}`}><LockOpen className="h-4 w-4" aria-hidden="true" />Rouvrir La Page {p.page}</button>;
              return de.length && de.every((l) => l.verrou) ? <button key={p.page} type="button" className={`${bouton} bg-emerald-600 text-white`} disabled={fige || modifie} onClick={() => cloturer(p.page, true)} data-testid={`cloturer-${p.page}`}><CheckCircle2 className="h-4 w-4" aria-hidden="true" />Clôturer La Page {p.page}</button> : null;
            })}
          </div>

          <div className="overflow-x-auto rounded-md border border-slate-200 bg-white">
            <table className="w-full min-w-[68rem] text-sm">
              <thead className="bg-slate-100 text-left">
                <tr>
                  <th className="w-10 p-2"><input type="checkbox" aria-label="Cocher toutes les lignes affichées" checked={selectionnables.length > 0 && selection.length === selectionnables.length}
                                                   onChange={(e) => setCoches(e.target.checked ? selectionnables.map((l) => l.id) : [])} data-testid="tout-cocher" /></th>
                  <ThTri cle="page" tri={tri} onTri={basculer} droite>Page</ThTri>
                  <ThTri cle="patient" tri={tri} onTri={basculer}>Patient lu</ThTri>
                  <ThTri cle="numero" tri={tri} onTri={basculer} droite>ID patient / reçu</ThTri>
                  <ThTri cle="montant" tri={tri} onTri={basculer} droite>Montant lu</ThTri>
                  <ThTri cle="biolog" tri={tri} onTri={basculer}>Patient (Biolog)</ThTri>
                  <ThTri cle="reference" tri={tri} onTri={basculer}>Reçu ou facture</ThTri>
                  <ThTri cle="date_recu" tri={tri} onTri={basculer}>Date</ThTri>
                  <ThTri cle="montant_recu" tri={tri} onTri={basculer} droite>Montant réel</ThTri>
                  <ThTri cle="verdict" tri={tri} onTri={basculer}>Verdict</ThTri>
                  <th className="p-2"><span className="sr-only">Actions</span></th>
                </tr>
              </thead>
              <tbody>
                {triees.map((l) => {
                  const v = VERDICTS[l.verdict];
                  const Icone = v?.icone;
                  const piece = natureDe(l);
                  const close = pageClose(l.page);
                  const gele = fige || !!l.verrou || close;   // lot 618 : ligne verrouillée ou page clôturée
                  return (
                    <tr key={l.id} // Lot 617 — la ligne en cours d'édition est entourée d'un cadre fin bleu nuit (en plus du fond de sélection).
                        className={`border-t border-slate-200 align-top ${actif === l.id ? "outline outline-2 -outline-offset-2 outline-[#0A1E3D]" : ""}`} onFocus={() => setActif(l.id)} onClick={() => setActif(l.id)} data-selected={actif === l.id ? "true" : undefined}>
                      <td className="p-2" onClick={(e) => e.stopPropagation()}>
                        {origineDe(l.id) && !close && <input type="checkbox" aria-label="Cocher la ligne" checked={coches.includes(l.id)}
                                                            onChange={(e) => setCoches((c) => (e.target.checked ? [...c, l.id] : c.filter((x) => x !== l.id)))} />}
                      </td>
                      <td className="whitespace-nowrap p-2 text-right tabular-nums">
                        {actif === l.id && v && <span className={`mr-1 inline-block align-middle ${v.couleur}`} title={v.libelle}><Icone className="h-4 w-4" aria-label={v.libelle} /></span>}
                        {l.page}
                        {doc.pages.some((p) => p.page === l.page && p.photo) && <button type="button" className="ml-1 rounded p-1 text-violet-700 hover:bg-violet-50" title="Voir la photo de cette page" aria-label="Voir la photo de cette page" onClick={() => setPhotos({ envoi: doc.id, page: l.page })}><FileImage className="h-4 w-4" aria-hidden="true" /></button>}
                      </td>
                      <td className="p-1">
                        <span className="flex items-center gap-1">
                          <input className={saisie} value={l.patient} disabled={gele} aria-label="Patient lu" onChange={(e) => changer(l.id, "patient", e.target.value)}
                                 onKeyDown={(e) => e.key === "Enter" && !gele && origineDe(l.id) && chercherNom(l)} />
                          {!gele && (actif === l.id || differe(l)) && origineDe(l.id) && <button type="button" className="shrink-0 rounded p-1.5 text-[#1E90FF] hover:bg-sky-100 disabled:opacity-40" disabled={gele} title="Chercher ce nom dans le fichier Patient pour corriger le numéro" aria-label="Chercher le patient par son nom" onClick={() => chercherNom(l)}><UserSearch className="h-4 w-4" /></button>}
                        </span>
                        {l.patient_lu && l.patient_lu !== l.patient && <span className="mt-0.5 block text-xs text-slate-500">lu sur la page : {l.patient_lu}</span>}
                        {l.doute && <span className="mt-0.5 flex items-start gap-1 text-xs text-orange-700"><HelpCircle className="mt-0.5 h-3 w-3 shrink-0" aria-hidden="true" />{l.doute}</span>}
                      </td>
                      <td className="w-40 p-1">
                        <span className="flex items-center gap-1">
                          <input className={`${saisie} text-right tabular-nums text-[#1E90FF]`} value={l.numero} disabled={gele} aria-label="Numéro de patient ou de reçu" onChange={(e) => changer(l.id, "numero", e.target.value)}
                                 onKeyDown={(e) => e.key === "Enter" && !gele && origineDe(l.id) && appliquer(l, l.numero)} />
                          {!gele && (actif === l.id || differe(l)) && origineDe(l.id) && <button type="button" className="shrink-0 rounded p-1.5 text-emerald-700 hover:bg-emerald-50 disabled:opacity-40" disabled={gele || !/^\d+$/.test(String(l.numero))} title="Chercher ce numéro dans le fichier Patient pour corriger l'identité (la ligne est enregistrée)" aria-label="Chercher le patient par son numéro" onClick={() => appliquer(l, l.numero)}><Search className="h-4 w-4" /></button>}
                        </span>
                      </td>
                      <td className="w-28 p-1"><input className={`${saisie} text-right tabular-nums`} inputMode="numeric" value={l.montant ?? ""} disabled={gele} aria-label="Montant lu" onChange={(e) => changer(l.id, "montant", e.target.value)} /></td>
                      <td className="p-2">{l.patient_biolog}</td>
                      <td className="p-2">
                        {l.verdict === "plusieurs" ? (
                          <select className={saisie} value="" disabled={gele || modifie} aria-label="Choisir le reçu" onChange={(e) => e.target.value && choisirRecu(l, e.target.value)}>
                            <option value="">— Choisir —</option>
                            {l.recus.map((r) => <option key={r.reference} value={r.reference}>{`${r.reference} · ${NATURES[r.nature || "recu"].libelle} · ${jour(r.date)} · ${fr(r.montant)} F`}</option>)}
                          </select>
                        ) : <span className="font-semibold text-[#1E90FF]">{l.reference}</span>}
                        {piece && <span className={`mt-0.5 flex items-center gap-1 text-xs font-semibold ${piece.couleur}`}><piece.icone className="h-3 w-3 shrink-0" aria-hidden="true" />{piece.libelle}</span>}
                      </td>
                      <td className="p-2">{jour(l.date_recu)}</td>
                      <td className="p-2 text-right tabular-nums text-emerald-700">{fr(l.montant_recu)}</td>
                      <td className="p-2">
                        {v && <span className={`flex items-center gap-1 font-semibold ${v.couleur}`}><Icone className="h-4 w-4" aria-hidden="true" />{v.libelle}</span>}
                        {motif(l) && <span className="block text-xs text-orange-700">{motif(l)}</span>}
                      </td>
                      <td className="whitespace-nowrap p-1">
                        {origineDe(l.id) && <button type="button" className={`rounded p-1.5 disabled:opacity-60 ${l.verrou ? "text-[#0A1E3D]" : "text-slate-400 hover:bg-slate-100"}`} disabled={fige || modifie || close}
                                                   title={close ? "Page clôturée" : l.verrou ? "Verrouillée : cliquer pour déverrouiller" : "Cliquer pour verrouiller"} aria-label={l.verrou ? "Déverrouiller la ligne" : "Verrouiller la ligne"}
                                                   onClick={() => verrouiller([l.id], !l.verrou)}>{l.verrou ? <Lock className="h-4 w-4" aria-hidden="true" /> : <LockOpen className="h-4 w-4" aria-hidden="true" />}</button>}
                        <button type="button" className="rounded p-1.5 text-red-700 hover:bg-red-50 disabled:opacity-40" disabled={gele} title="Retirer la ligne" aria-label="Retirer la ligne" onClick={() => retirer(l.id)}><Trash2 className="h-4 w-4" aria-hidden="true" /></button></td>
                    </tr>
                  );
                })}
              </tbody>
              <tfoot className="border-t-2 border-slate-300 bg-slate-50 font-semibold">
                <tr>
                  <td className="p-2" colSpan={4}>{triees.length} ligne(s) · {triees.filter((l) => l.reference).length} pièce(s) retrouvée(s)</td>
                  <td className="p-2 text-right tabular-nums">{fr(somme("montant"))}</td>
                  <td colSpan={3} />
                  <td className="p-2 text-right tabular-nums">{fr(somme("montant_recu"))}</td>
                  <td colSpan={2} />
                </tr>
              </tfoot>
            </table>
          </div>
          </>}
        </div>
      )}
    </div>
  );
}
