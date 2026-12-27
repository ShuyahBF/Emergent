// Admin.jsx — Lot 504 : administration du centre de formations (super-administrateur SAWALI seul, « pour le moment »).
// Quatre onglets (règle du 27/11/2026 : onglets plutôt qu'une longue page) :
//   1. Salles puis Tiroirs — créer les salles (formations, démonstrations, présentations) puis leurs tiroirs (un logiciel, un site, un produit) ;
//   2. Contenus          — déposer les vidéos, sons, images, PDF et textes d'un tiroir, les ordonner, les publier ;
//   3. Évaluations Et IA — faire analyser le tiroir par l'IA, relire et publier explications, points d'attention et questions, voir les difficultés ;
//   4. Apprenants        — les inscrits et leur parcours.
// Lot 506 : 5. Statistiques (accès et utilisation, export CSV) ; 6. Voix Et Médias IA (voix clonée, Story Studio) ;
//   apprenants connectés (sessions début / fin), parcours détaillé, révoquer / prolonger l'accès (promesse de paiement…) ;
//   vocal transcrit, lecture par la voix clonée, illustration IA et annotations (flèches, cadres, numéros) d'un contenu ;
//   évaluations programmées : Liluvine propose la date, le super-administrateur approuve (1 h et 15 min de tolérance par défaut).
// Détails et corrections dans une fenêtre modale (règle 20), tableaux triables (règle 19), nombres à droite, totaux sous les quantités (règle 25).
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Navigate } from "react-router-dom";
import { toast } from "sonner";
import { useTri } from "@/lib/tri";
import { API } from "@/lib/api";
import { centreApi, dateHeure, duree as dureeLisible, exporterCsv, messageErreur } from "./centreApi";
import { EditeurAnnotations } from "./Annotations";
import { BadgeSalle } from "./Accueil";
import { useCentre } from "./CentreCadre";
import Lecteur from "./Lecteur";
import { Attente, Avatar, Bouton, BoutonIcone, Modale, Pico, ThTri } from "./outils";

const VIDE_SALLE = { type: "formation", nom: "", description: "", ordre: 0, publie: false, payant: false, cout: 0, tarifs_clients: [], echeances: [] };
const aujourdhui = () => new Date().toISOString().slice(0, 10);
const nombre = (n) => Number(n || 0).toLocaleString("fr-FR");

/** Badge de l'état du contrat d'un client SAWALI (actif, en grâce, expiré, suspendu, sans contrat) : texte + pictogramme. */
function BadgeContrat({ contrat }) {
  const classe = contrat.statut === "actif" ? "e-fini" : contrat.statut === "sans_contrat" ? "e-non" : contrat.statut === "grace" ? "e-cours" : "e-alerte";
  return <span className={`badge ${classe}`}><Pico nom={contrat.statut === "actif" ? "ok" : contrat.statut === "sans_contrat" ? "attente" : "alerte"} taille={12} />{contrat.libelle}</span>;
}
/** Durée d'accès d'un apprenant, en clair. */
const accesLisible = (a) => (a?.mode !== "limite" ? "Illimité" : a.expire ? "Expiré" : `${a.jours_restants} j restant(s)`);
// Lot 506 — listes finies (règle 10) : durées et tolérances d'un examen, périodes des statistiques, décisions d'accès
const DUREES_EXAMEN = [[15, "15 min"], [30, "30 min"], [45, "45 min"], [60, "1 h"], [90, "1 h 30"], [120, "2 h"], [180, "3 h"], [240, "4 h"], [360, "6 h"], [480, "8 h"]];
const TOLERANCES = [[0, "Aucune"], [5, "5 min"], [10, "10 min"], [15, "15 min"], [20, "20 min"], [30, "30 min"], [45, "45 min"], [60, "1 h"]];
const PERIODES = [[7, "7 derniers jours"], [30, "30 derniers jours"], [90, "3 derniers mois"], [365, "12 derniers mois"]];
const DECISIONS = { auto: "Automatique (contrat expiré = bloqué)", autorise: "Autorisé malgré le contrat", bloque: "Bloqué par le super-administrateur" };
const ACTIONS_ACCES = [["prolonger", "Prolonger de N jours"], ["date_limite", "Fixer une date limite"], ["illimite", "Rendre l'accès illimité"], ["revoquer", "Révoquer l'accès maintenant"], ["retablir", "Rétablir l'accès"]];
const FILTRES_APPRENANTS = [["tous", "Tous les apprenants"], ["en_ligne", "Connectés maintenant"], ["bloques", "Accès bloqué"], ["a_renseigner", "Client à renseigner"]];
/** ISO (UTC = heure du Burkina Faso) → valeur d'un champ « date et heure » (AAAA-MM-JJTHH:MM). */
const versChamp = (iso) => (iso ? iso.slice(0, 16) : "");
const dansJours = (j, h = 9) => { const d = new Date(Date.now() + j * 86400000); d.setUTCHours(h, 0, 0, 0); return d.toISOString().slice(0, 16); };
const ETAT_PIECE = { en_cours: ["e-cours", "attente", "En cours…"], pret: ["e-fini", "ok", "Prêt"], erreur: ["e-alerte", "alerte", "Échec"] };
function EtatPiece({ x }) {
  if (!x?.etat) return <span className="badge e-non"><Pico nom="attente" taille={12} />Aucun</span>;
  const [classe, pico, libelle] = ETAT_PIECE[x.etat] || ETAT_PIECE.pret;
  return <span className={`badge ${classe}`} title={x.erreur || ""}><Pico nom={pico} taille={12} />{libelle}</span>;
}
const VIDE_QUESTION = { enonce: "", choix: ["", "", ""], bonne: 0, explication: "", contenu_id: "", publiee: false };

/** Cadre d'un tableau : au-delà de 30 lignes, il défile dans son cadre, en-tête fixe (règle 24). */
function Cadre({ lignes, children }) {
  return <div className={`cadre-tableau ${lignes > 30 ? "defile" : ""}`}>{children}</div>;
}
const Publie = ({ oui }) => <span className={`badge ${oui ? "e-fini" : "e-brouillon"}`}><Pico nom={oui ? "voir" : "masquer"} taille={12} />{oui ? "Publié" : "Brouillon"}</span>;
const tailleLisible = (o) => (!o ? "—" : o > 1048576 ? `${(o / 1048576).toFixed(1)} Mo` : `${Math.max(1, Math.round(o / 1024))} Ko`);

export default function Admin() {
  const { moi } = useCentre();
  const [arbre, setArbre] = useState(null);                 // salles, tiroirs, contenus, listes
  const [onglet, setOnglet] = useState("salles");
  const [rechSalles, setRechSalles] = useState("");           // recherche au-dessus du tableau des salles
  const [rechContenus, setRechContenus] = useState("");         // recherche au-dessus du tableau des contenus
  const [rechTiroirs, setRechTiroirs] = useState("");          // recherche au-dessus du tableau des tiroirs
  const [salleId, setSalleId] = useState("");               // salle dont on voit les tiroirs
  const [tiroirId, setTiroirId] = useState("");             // tiroir dont on voit les contenus / l'évaluation
  const [fenetre, setFenetre] = useState(null);             // { genre, donnees } : formulaire ouvert dans la modale
  const [attente, setAttente] = useState(false);
  const [envoi, setEnvoi] = useState(0);                    // pourcentage d'un dépôt de fichier en cours
  const [detail, setDetail] = useState(null);               // évaluation et IA du tiroir choisi
  const [apprenants, setApprenants] = useState(null);
  const [apercu, setApercu] = useState(null);               // contenu ouvert dans le lecteur (aperçu)
  const fichier = useRef(null);
  const imageSalle = useRef(null);                          // image de présentation choisie dans la fenêtre d'une salle (lot 505)
  const [clients, setClients] = useState(null);             // clients (tenants) de SAWALI, lus à la première ouverture d'une fiche
  const [filtreClient, setFiltreClient] = useState("");
  const [compta, setCompta] = useState(null);               // salles payantes et paiements de l'apprenant ouvert
  const fermerApercu = useCallback(() => setApercu(null), []);      // fonction stable : le lecteur ne se recharge pas à chaque dessin
  // ---- Lot 506 ----
  const [periode, setPeriode] = useState(30);
  const [stats, setStats] = useState(null);                 // statistiques d'accès et d'utilisation
  const [story, setStory] = useState(null);                 // médias prêts du Story Studio
  const [examensListe, setExamensListe] = useState(null);   // examens programmés du tiroir choisi
  const [consigneExamen, setConsigneExamen] = useState("");
  const [parcours, setParcours] = useState(null);           // parcours détaillé de l'apprenant ouvert
  const [filtreApprenants, setFiltreApprenants] = useState("tous");
  const [annoter, setAnnoter] = useState(null);             // contenu ouvert dans l'éditeur d'annotations
  const vocal = useRef(null);
  const echantillon = useRef(null);
  const fichierIllustration = useRef(null);
  const fermerAnnotations = useCallback(() => { setAnnoter(null); }, []);

  const charger = useCallback(async () => {
    const r = await centreApi.get("/centre/admin/arbre");
    setArbre(r.data);
    setSalleId((s) => (r.data.salles.some((x) => x.id === s) ? s : r.data.salles[0]?.id || ""));
    // au premier chargement : le tiroir choisi est le premier de la première salle (les contenus suivent la sélection)
    setTiroirId((t) => (r.data.tiroirs.some((x) => x.id === t) ? t : (r.data.tiroirs.find((x) => x.salle_id === r.data.salles[0]?.id) || r.data.tiroirs[0])?.id || ""));
    return r.data;
  }, []);
  const chargerDetail = useCallback(async (id) => {
    if (!id) { setDetail(null); return null; }
    const r = await centreApi.get(`/centre/admin/tiroirs/${id}/detail`);
    setDetail(r.data);
    return r.data;
  }, []);
  const chargerApprenants = useCallback(async () => {
    const r = await centreApi.get("/centre/admin/apprenants");
    setApprenants(r.data.apprenants);
    return r.data.apprenants;
  }, []);

  const chargerStats = useCallback(async (j) => { const r = await centreApi.get(`/centre/admin/statistiques?jours=${j}`); setStats(r.data); return r.data; }, []);
  const chargerExamens = useCallback(async (id) => { if (!id) { setExamensListe([]); return []; } const r = await centreApi.get(`/centre/admin/examens?tiroir_id=${id}`); setExamensListe(r.data.examens); return r.data.examens; }, []);
  const chargerStory = useCallback(async () => { const r = await centreApi.get("/centre/admin/story-studio"); setStory(r.data.medias); return r.data.medias; }, []);

  useEffect(() => { if (moi.admin) charger().catch((e) => toast.error(messageErreur(e))); }, [moi.admin, charger]);
  useEffect(() => { if (moi.admin && onglet === "stats") chargerStats(periode).catch((e) => toast.error(messageErreur(e))); }, [moi.admin, onglet, periode, chargerStats]);
  useEffect(() => { if (moi.admin && onglet === "evaluations") chargerExamens(tiroirId).catch((e) => toast.error(messageErreur(e))); }, [moi.admin, onglet, tiroirId, chargerExamens]);
  useEffect(() => { if (moi.admin && onglet === "voix" && !story) chargerStory().catch((e) => toast.error(messageErreur(e))); }, [moi.admin, onglet, story, chargerStory]);
  // Apprenants : la présence (connectés) est relue toutes les 30 secondes tant que l'onglet est ouvert
  useEffect(() => {
    if (!moi.admin || onglet !== "apprenants") return undefined;
    const minuterie = setInterval(() => chargerApprenants().catch(() => {}), 30000);
    return () => clearInterval(minuterie);
  }, [moi.admin, onglet, chargerApprenants]);
  // Vocal en transcription ou lecture par la voix clonée en cours : l'état est relu toutes les 4 secondes
  const piecesEnCours = (arbre?.contenus || []).some((c) => c.vocal?.etat === "en_cours" || c.narration?.etat === "en_cours");
  useEffect(() => {
    if (!piecesEnCours) return undefined;
    const minuterie = setInterval(() => charger().catch(() => {}), 4000);
    return () => clearInterval(minuterie);
  }, [piecesEnCours, charger]);
  useEffect(() => { if (moi.admin && onglet === "evaluations") chargerDetail(tiroirId).catch((e) => toast.error(messageErreur(e))); }, [moi.admin, onglet, tiroirId, chargerDetail]);
  useEffect(() => { if (moi.admin && onglet === "apprenants" && !apprenants) chargerApprenants().catch((e) => toast.error(messageErreur(e))); }, [moi.admin, onglet, apprenants, chargerApprenants]);
  // Analyse en cours : l'état est relu toutes les 4 secondes jusqu'à la fin
  useEffect(() => {
    if (onglet !== "evaluations" || detail?.ia?.etat !== "en_cours") return undefined;
    const minuterie = setInterval(() => chargerDetail(tiroirId).then((x) => { if (x?.ia?.etat === "pret") toast.success(`Analyse terminée : ${x.ia.questions || 0} question(s) proposée(s).`); if (x?.ia?.etat === "erreur") toast.error(`Analyse impossible : ${x.ia.erreur}`); }).catch(() => {}), 4000);
    return () => clearInterval(minuterie);
  }, [onglet, detail?.ia?.etat, tiroirId, chargerDetail]);

  // ---- données dérivées et tris (toujours avant tout « return ») ----
  const salles = useMemo(() => arbre?.salles || [], [arbre]);
  // Tiroirs de la SALLE SÉLECTIONNÉE (clic sur une ligne de l'onglet Salles), avec leur nombre de contenus
  const tiroirsSalle = useMemo(() => (arbre?.tiroirs || []).filter((t) => t.salle_id === salleId).map((t) => ({ ...t, nom_salle: (arbre?.salles || []).find((x) => x.id === t.salle_id)?.nom || "—", nb_contenus: (arbre?.contenus || []).filter((c) => c.tiroir_id === t.id).length })), [arbre, salleId]);
  // Recherche sans accents ni majuscules ; plusieurs mots = tous doivent se retrouver
  const sansAccent = (x) => String(x ?? "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
  const correspond = (q, ...champs) => { const t = sansAccent(champs.join(" ")); return sansAccent(q).split(/\s+/).filter(Boolean).every((m) => t.includes(m)); };
  const contenusTiroir = useMemo(() => (arbre?.contenus || []).filter((c) => c.tiroir_id === tiroirId), [arbre, tiroirId]);
  const lignesSalles = useMemo(() => salles.map((s) => ({ ...s, nb_tiroirs: (arbre?.tiroirs || []).filter((t) => t.salle_id === s.id).length })), [salles, arbre]);
  const sallesVues = useMemo(() => lignesSalles.filter((l) => correspond(rechSalles, l.nom, l.ordre, arbre?.types_salle[l.type], l.publie ? "publié" : "brouillon", l.payant ? "payant" : "gratuit")), [lignesSalles, rechSalles, arbre]);
  const triSalles = useTri(sallesVues, { ordre: (l) => l.ordre, nom: (l) => l.nom, type: (l) => arbre?.types_salle[l.type], tiroirs: (l) => l.nb_tiroirs, cout: (l) => (l.payant ? l.cout : 0), publie: (l) => (l.publie ? "Publié" : "Brouillon") });
  const tiroirsVus = useMemo(() => tiroirsSalle.filter((t) => correspond(rechTiroirs, t.nom, t.nom_salle, t.ordre, t.publie ? "publié" : "brouillon")), [tiroirsSalle, rechTiroirs]);
  const triTiroirs = useTri(tiroirsVus, { salle: (l) => l.nom_salle, ordre: (l) => l.ordre, nom: (l) => l.nom, contenus: (l) => l.nb_contenus, publiees: (l) => l.questions_publiees, brouillons: (l) => l.questions_brouillon, publie: (l) => (l.publie ? "Publié" : "Brouillon") });
  const contenusVus = useMemo(() => contenusTiroir.filter((c) => correspond(rechContenus, c.titre, c.ordre, arbre?.types_contenu[c.type], c.publie ? "publié" : "brouillon")), [contenusTiroir, rechContenus, arbre]);
  const triContenus = useTri(contenusVus, { ordre: (l) => l.ordre, titre: (l) => l.titre, type: (l) => arbre?.types_contenu[l.type], taille: (l) => l.taille || 0, publie: (l) => (l.publie ? "Publié" : "Brouillon"), cree: (l) => l.cree_le });
  const difficulteDe = useMemo(() => Object.fromEntries((detail?.difficultes || []).map((x) => [x.question_id, x])), [detail]);
  const triQuestions = useTri(detail?.questions || [], { enonce: (l) => l.enonce, origine: (l) => l.origine, statut: (l) => l.statut, reponses: (l) => difficulteDe[l.id]?.reponses ?? 0, echec: (l) => difficulteDe[l.id]?.taux_echec ?? 0 });
  const apprenantsFiltres = useMemo(() => (apprenants || []).filter((a) => filtreApprenants === "tous" || (filtreApprenants === "en_ligne" && a.en_ligne)
    || (filtreApprenants === "bloques" && a.blocage?.bloque) || (filtreApprenants === "a_renseigner" && !a.client_renseigne)), [apprenants, filtreApprenants]);
  const triStats = useTri(stats?.par_tiroir || [], { nom: (l) => l.nom, apprenants: (l) => l.apprenants, ouvertures: (l) => l.ouvertures, termines: (l) => l.termines, evaluations: (l) => l.evaluations, moyenne: (l) => l.moyenne });
  const triExamens = useTri(examensListe || [], { titre: (l) => l.titre, debut: (l) => l.debut, duree: (l) => l.duree_min, etat: (l) => l.libelle_etat, entres: (l) => l.entres, copies: (l) => l.copies });
  const triApprenants = useTri(apprenantsFiltres, { nom: (l) => l.nom, secteur: (l) => l.secteur, ouverts: (l) => l.ouverts, termines: (l) => l.termines, evaluations: (l) => l.evaluations, moyenne: (l) => l.moyenne, vu: (l) => l.vu_le, inscrit: (l) => l.inscrit_le, client: (l) => l.client?.nom, acces: (l) => (l.acces?.mode === "limite" ? l.acces.jours_restants : null), paye: (l) => l.paye,
    enligne: (l) => (l.en_ligne ? 1 : 0), session: (l) => l.session?.fin, fin: (l) => l.acces?.fin });

  if (!moi.admin) return <Navigate to="/centre" replace />;
  if (!arbre) return <Attente texte="Patientez… chargement du centre" />;

  const tiroirChoisi = arbre.tiroirs.find((t) => t.id === tiroirId);
  // Sélection d'une salle : l'onglet Tiroirs ne montre que ses tiroirs ; le tiroir choisi devient le premier de cette salle (ses contenus suivent)
  const choisirSalle = (id) => { setSalleId(id); setTiroirId((arbre.tiroirs.find((t) => t.salle_id === id) || {}).id || ""); };
  const nomSalle = (id) => salles.find((s) => s.id === id)?.nom || "—";

  // Bouton « Actualiser » : toast « en cours » puis résultat chiffré (règle 17)
  const actualiser = async () => {
    toast("Actualisation du centre en cours…");
    try {
      const a = await charger();
      if (onglet === "evaluations") await chargerDetail(tiroirId);
      if (onglet === "apprenants") await chargerApprenants();
      if (onglet === "stats") await chargerStats(periode);
      if (onglet === "evaluations") await chargerExamens(tiroirId);
      if (onglet === "voix") await chargerStory();
      toast.success(`Centre : ${a.salles.length} salle(s), ${a.tiroirs.length} tiroir(s), ${a.contenus.length} contenu(s) relu(s).`);
    } catch (e) { toast.error(`Échec de l'actualisation : ${messageErreur(e)}`); }
  };

  /** Exécute une action du serveur avec jauge, message de réussite et relecture de l'écran. */
  const agir = async (action, reussite, { fermer = true, relireDetail = false } = {}) => {
    setAttente(true);
    try {
      await action();
      if (fermer) setFenetre(null);
      await charger();
      if (relireDetail) await chargerDetail(tiroirId);
      toast.success(reussite);
    } catch (e) { toast.error(messageErreur(e)); } finally { setAttente(false); setEnvoi(0); }
  };
  const supprimer = (libelle, adresse, opts) => { if (window.confirm(`Supprimer ${libelle} ?`)) agir(() => centreApi.delete(adresse), `${libelle} : supprimé.`, opts); };
  // Lot 634 — paiements déclarés par les apprenants, à accepter ou refuser
  const [attenteP, setAttenteP] = useState([]);
  const chargerClients = async () => { if (!clients) { try { setClients((await centreApi.get("/centre/admin/clients")).data.clients); } catch (err) { toast.error(messageErreur(err)); } } };
  const chargerAttente = useCallback(async () => { setAttenteP((await centreApi.get("/centre/admin/paiements/attente")).data.paiements); }, []);
  useEffect(() => { chargerAttente().catch(() => {}); }, [chargerAttente]);
  const deciderPaiement = async (x, accepte) => {
    if (!window.confirm(`${accepte ? "Accepter" : "Refuser"} le paiement de ${x.apprenant} (${x.montant} FCFA, réf. ${x.reference}) ?`)) return;
    toast("Enregistrement en cours…");
    try {
      await centreApi.post(`/centre/admin/paiements/${x.id}/decision`, { accepte });
      toast.success(accepte ? "Paiement accepté." : "Paiement refusé.");
      await chargerAttente();
      chargerApprenants().catch(() => {});
    } catch (err) { toast.error(messageErreur(err)); }
  };

  const ouvrir = (genre, donnees) => setFenetre({ genre, donnees: { ...donnees } });
  const saisir = (morceau) => setFenetre((f) => ({ ...f, donnees: { ...f.donnees, ...morceau } }));
  const d = fenetre?.donnees;

  // ---- enregistrements ----
  const enregistrerSalle = (e) => {
    e.preventDefault();
    const corps = { type: d.type, nom: d.nom, description: d.description, ordre: Number(d.ordre) || 0, publie: !!d.publie, payant: !!d.payant, cout: d.payant ? Number(d.cout) || 0 : 0,
      tarifs_clients: d.payant ? (d.tarifs_clients || []).filter((t) => t.client_id).map((t) => ({ client_id: t.client_id, cout: Number(t.cout) || 0 })) : [],
      echeances: d.payant ? (d.echeances || []).filter((t) => t.date && t.montant).map((t) => ({ date: t.date, montant: Number(t.montant) })) : [] };
    if (corps.payant && corps.cout <= 0) { toast.error("Salle payante : saisissez son coût."); return; }
    const image = imageSalle.current?.files?.[0];
    if (image && image.size > 4 * 1048576) { toast.error("Image trop lourde : 4 Mo au plus."); return; }
    agir(async () => {
      // La salle est enregistrée d'abord ; l'image de présentation choisie est déposée ensuite
      const rep = d.id ? await centreApi.put(`/centre/admin/salles/${d.id}`, corps) : await centreApi.post("/centre/admin/salles", corps);
      const id = d.id || rep.data.id;
      if (image) { const f = new FormData(); f.append("fichier", image); await centreApi.post(`/centre/admin/salles/${id}/image`, f); }
    }, `Salle « ${d.nom} » enregistrée${image ? " avec son image" : ""}.`);
  };
  const retirerImage = () => agir(() => centreApi.delete(`/centre/admin/salles/${d.id}/image`), "Image de la salle retirée.");

  // ---- Lot 505 : fiche d'un apprenant (client, durée d'accès) et paiements des salles payantes ----
  const ouvrirFiche = async (a) => {
    ouvrir("apprenant", { ...a, client_id: a.client?.id || "", limite: a.acces?.mode === "limite", acces_jours: a.acces?.jours || 30, renouveler: false, acces_decision: a.acces_decision || "auto" });
    setFiltreClient("");
    await chargerClients();
  };
  const enregistrerFiche = (e) => {
    e.preventDefault();
    agir(async () => { await centreApi.put(`/centre/admin/apprenants/${d.id}`, { client_id: d.client_id || null, acces_jours: d.limite ? Number(d.acces_jours) || 0 : null, renouveler: !!d.renouveler, acces_decision: d.acces_decision || "auto" }); await chargerApprenants(); },
         `Fiche de ${d.nom} enregistrée.`);
  };
  const ouvrirPaiements = async (a) => {
    setCompta(null);
    ouvrir("paiements", { ...a, salle_id: "", date: aujourdhui(), montant: "", moyen: "orange_money", reference: "" });
    try {
      const x = (await centreApi.get(`/centre/admin/apprenants/${a.id}/paiements`)).data;
      setCompta(x);
      const premiere = x.salles.find((s_) => !s_.ouvert) || x.salles[0];
      if (premiere) setFenetre((f) => (f ? { ...f, donnees: { ...f.donnees, salle_id: premiere.id, montant: premiere.reste || "" } } : f));
    } catch (err) { toast.error(messageErreur(err)); }
  };
  const enregistrerPaiement = async (e) => {
    e.preventDefault();
    setAttente(true);
    try {
      const x = (await centreApi.post("/centre/admin/paiements", { user_id: d.id, salle_id: d.salle_id, date: d.date, montant: Number(d.montant) || 0, moyen: d.moyen, reference: d.reference || "" })).data;
      setCompta(x);
      saisir({ montant: "", reference: "" });
      toast.success(x.paiement.preuve === "sms" ? "Paiement enregistré et VÉRIFIÉ par le SMS de paiement reçu." : "Paiement enregistré (déclaré : aucun SMS de paiement ne porte cette référence).");
      chargerApprenants().catch(() => {});
    } catch (err) { toast.error(messageErreur(err)); } finally { setAttente(false); }
  };
  const retirerPaiement = async (id) => {
    if (!window.confirm("Supprimer ce paiement ?")) return;
    try { await centreApi.delete(`/centre/admin/paiements/${id}`); setCompta((await centreApi.get(`/centre/admin/apprenants/${d.id}/paiements`)).data); chargerApprenants().catch(() => {}); toast.success("Paiement supprimé."); }
    catch (err) { toast.error(messageErreur(err)); }
  };
  // ---- Lot 506 : parcours et décisions d'accès d'un apprenant ----
  const ouvrirParcours = async (a, genre = "parcours") => {
    setParcours(null);
    ouvrir(genre, { ...a, action: a.blocage?.motif === "decision" ? "retablir" : a.acces?.mode === "limite" ? "prolonger" : "date_limite", jours: 7, date: "", motif: "" });
    try { setParcours((await centreApi.get(`/centre/admin/apprenants/${a.id}/parcours`)).data); } catch (err) { toast.error(messageErreur(err)); }
  };
  const deciderAcces = async (e) => {
    e.preventDefault();
    if (d.action === "revoquer" && !window.confirm(`Révoquer maintenant l'accès de ${d.nom} ? Il ne pourra plus entrer dans les salles.`)) return;
    setAttente(true);
    try {
      const x = (await centreApi.post(`/centre/admin/apprenants/${d.id}/acces`, { action: d.action, jours: d.action === "prolonger" ? Number(d.jours) || 0 : null, date: d.action === "date_limite" ? d.date : null, motif: d.motif || "" })).data;
      const fin = x.acces.mode === "limite" ? `fin le ${dateHeure(x.acces.fin)}` : "accès illimité";
      toast.success(x.blocage.bloque ? `${d.nom} : accès bloqué. ${x.blocage.message}` : `${d.nom} : accès ouvert, ${fin}.`);
      saisir({ acces: x.acces, blocage: x.blocage, acces_decision: x.acces_decision, motif: "" });
      setParcours((await centreApi.get(`/centre/admin/apprenants/${d.id}/parcours`)).data);
      chargerApprenants().catch(() => {});
    } catch (err) { toast.error(messageErreur(err)); } finally { setAttente(false); }
  };
  const exporterApprenants = () => exporterCsv(`apprenants-centre-${aujourdhui()}.csv`,
    ["Apprenant", "E-mail", "Client", "Connecté", "Dernière session (début)", "Dernière session (fin)", "Accès", "Fin d'accès", "Bloqué", "Consultés", "Terminés", "Évaluations", "Moyenne", `Payé (${arbre.devise})`],
    triApprenants.lignes.map((a) => [a.nom, a.email, a.client?.nom || "", a.en_ligne ? "Oui" : "Non", dateHeure(a.session?.debut), dateHeure(a.session?.fin), accesLisible(a.acces),
      a.acces?.fin ? dateHeure(a.acces.fin) : "", a.blocage?.bloque ? a.blocage.message : "", a.ouverts, a.termines, a.evaluations, a.moyenne ?? "", a.paye]));

  // ---- Lot 506 : vocal, voix clonée, illustration d'un contenu ----
  const deposerVocal = () => {
    const f = vocal.current?.files?.[0];
    if (!f) { toast.error("Choisissez le vocal à déposer."); return; }
    if (f.size > 25 * 1048576) { toast.error("Vocal trop lourd : 25 Mo au plus."); return; }
    const corps = new FormData(); corps.append("fichier", f);
    toast("Patientez… dépôt du vocal, puis transcription automatique");
    agir(() => centreApi.post(`/centre/admin/contenus/${d.id}/vocal`, corps, { timeout: 0 }), "Vocal déposé : la transcription arrive dans un instant.", { fermer: false });
  };
  const lancerNarration = () => { toast("La voix clonée lit la transcription (une à deux minutes)…");
    agir(() => centreApi.post(`/centre/admin/contenus/${d.id}/narration`), "Lecture par votre voix lancée.", { fermer: false }); };
  const affecterIllustration = (assetId) => {
    const corps = new FormData();
    if (assetId) corps.append("asset_id", assetId);
    else { const f = fichierIllustration.current?.files?.[0]; if (!f) { toast.error("Choisissez une image ou une vidéo."); return; } corps.append("fichier", f); }
    toast("Patientez… copie de l'illustration dans le centre");
    agir(() => centreApi.post(`/centre/admin/contenus/${d.id}/illustration`, corps, { timeout: 0 }), "Illustration affectée au contenu.", { fermer: false });
  };
  const retirerPiece = (piece, libelle) => { if (window.confirm(`Retirer ${libelle} de ce contenu ?`)) agir(() => centreApi.delete(`/centre/admin/contenus/${d.id}/${piece}`), `${libelle} : retiré.`, { fermer: false }); };
  const ouvrirPieces = (c) => { ouvrir("pieces", c); if (!story) chargerStory().catch(() => {}); };
  const clonerVoix = (e) => {
    e.preventDefault();
    const f = echantillon.current?.files?.[0];
    if (!f) { toast.error("Choisissez l'enregistrement de votre voix."); return; }
    const corps = new FormData(); corps.append("nom", d.nom || "Voix du centre"); corps.append("accord", d.accord ? "true" : "false"); corps.append("fichier", f);
    toast("Patientez… clonage de votre voix");
    agir(() => centreApi.post("/centre/admin/voix", corps, { timeout: 0 }), "Voix clonée : elle peut maintenant lire les transcriptions.");
  };

  // ---- Lot 506 : évaluations programmées ----
  const proposerExamen = async () => {
    setAttente(true);
    toast("Liluvine prépare une proposition de date…");
    try {
      const x = (await centreApi.post(`/centre/admin/tiroirs/${tiroirId}/examens/proposer`, { consigne: consigneExamen })).data.examen;
      await chargerExamens(tiroirId);
      setConsigneExamen("");
      toast.success("Proposition de Liluvine prête : relisez-la puis approuvez-la.");
      ouvrir("examen", { ...x, debut: versChamp(x.debut) });
    } catch (err) { toast.error(messageErreur(err)); } finally { setAttente(false); }
  };
  const enregistrerExamen = (e) => {
    e.preventDefault();
    const corps = { titre: d.titre || "Évaluation", debut: d.debut, duree_min: Number(d.duree_min) || 60, tolerance_min: Number(d.tolerance_min) };
    agir(async () => { if (d.id) await centreApi.post(`/centre/admin/examens/${d.id}/approuver`, corps); else await centreApi.post(`/centre/admin/tiroirs/${tiroirId}/examens`, corps); await chargerExamens(tiroirId); },
         d.id && d.etat === "propose" ? "Examen approuvé : il s'ouvrira aux apprenants à l'heure dite." : "Examen programmé.");
  };
  const annulerExamen = (x) => { if (window.confirm(x.etat === "propose" ? "Refuser cette proposition de Liluvine ?" : `Annuler l'examen « ${x.titre} » ?`))
    agir(async () => { await centreApi.delete(`/centre/admin/examens/${x.id}`); await chargerExamens(tiroirId); }, x.etat === "propose" ? "Proposition refusée." : "Examen annulé."); };

  // Lot 633 — rappel WhatsApp : on montre d'abord le message et le nombre de destinataires, puis on demande confirmation
  const rappelerExamen = async (x) => {
    toast("Préparation du rappel en cours…");
    try {
      const a = (await centreApi.get(`/centre/admin/examens/${x.id}/rappel`)).data;
      if (!a.destinataires) { toast.error("Aucun apprenant à rappeler pour cet examen."); return; }
      if (!window.confirm(`Envoyer ce rappel par WhatsApp à ${a.destinataires} apprenant(s) ?\n\n${a.message}`)) return;
      const r = (await centreApi.post(`/centre/admin/examens/${x.id}/rappel`)).data;
      toast.success(`Rappel en cours d'envoi à ${r.destinataires} apprenant(s). Actualisez pour voir le résultat.`);
      await chargerExamens(tiroirId);
    } catch (err) { toast.error(messageErreur(err)); }
  };

  const enregistrerTiroir = (e) => { e.preventDefault(); const corps = { salle_id: d.salle_id, nom: d.nom, description: d.description, ordre: Number(d.ordre) || 0, publie: !!d.publie };
    agir(() => (d.id ? centreApi.put(`/centre/admin/tiroirs/${d.id}`, corps) : centreApi.post("/centre/admin/tiroirs", corps)), `Tiroir « ${d.nom} » enregistré.`); };
  const enregistrerContenu = (e) => {
    e.preventDefault();
    if (d.id) {           // correction d'un contenu existant (le fichier ne change pas : supprimer puis redéposer pour le remplacer)
      agir(() => centreApi.put(`/centre/admin/contenus/${d.id}`, { titre: d.titre, description: d.description, texte: d.texte || "", transcription: d.transcription || "", ordre: Number(d.ordre) || 0, publie: !!d.publie }), `Contenu « ${d.titre} » enregistré.`);
      return;
    }
    const f = fichier.current?.files?.[0];
    if (d.type !== "texte" && !f) { toast.error("Choisissez le fichier à déposer."); return; }
    const max = arbre.tailles_max_mo[d.type];
    if (f && f.size > max * 1048576) { toast.error(`Fichier trop lourd : ${max} Mo au plus pour ce type de contenu.`); return; }
    const corps = new FormData();
    Object.entries({ tiroir_id: tiroirId, titre: d.titre, type: d.type, description: d.description || "", texte: d.texte || "", transcription: d.transcription || "", ordre: Number(d.ordre) || 0, publie: d.publie ? "true" : "false" }).forEach(([k, v]) => corps.append(k, v));
    if (f) corps.append("fichier", f);
    toast("Patientez… dépôt du contenu en cours");
    agir(() => centreApi.post("/centre/admin/contenus", corps, { timeout: 0, onUploadProgress: (p) => setEnvoi(p.total ? Math.round((100 * p.loaded) / p.total) : 0) }), `Contenu « ${d.titre} » déposé.`);
  };
  const enregistrerQuestion = (e) => {
    e.preventDefault();
    const choix = d.choix.map((c) => c.trim()).filter(Boolean);
    const corps = { enonce: d.enonce, choix, bonne: Math.min(Number(d.bonne) || 0, choix.length - 1), explication: d.explication || "", contenu_id: d.contenu_id || null, publiee: !!d.publiee };
    agir(() => (d.id ? centreApi.put(`/centre/admin/questions/${d.id}`, corps) : centreApi.post(`/centre/admin/tiroirs/${tiroirId}/questions`, corps)), "Question enregistrée.", { relireDetail: true });
  };
  const enregistrerExplications = (e) => { e.preventDefault();
    agir(() => centreApi.put(`/centre/admin/tiroirs/${tiroirId}/explications`, { resume: d.resume, points: d.points.split("\n").map((p) => p.trim()).filter(Boolean), publie: !!d.publie }), d.publie ? "Explications publiées aux apprenants." : "Explications enregistrées (non publiées).", { relireDetail: true }); };
  const analyser = async () => {
    toast("Patientez… l'IA lit les contenus du tiroir (une à deux minutes)");
    try { await centreApi.post(`/centre/admin/tiroirs/${tiroirId}/analyser`); await chargerDetail(tiroirId); } catch (e) { toast.error(messageErreur(e)); }
  };

  const ONGLETS = [["salles", "Salles", "salle", sallesVues.length], ["tiroirs", "Tiroirs", "tiroir", tiroirsVus.length], ["contenus", "Contenus", "contenus", contenusVus.length],
                   ["evaluations", "Évaluations Et IA", "ia", null], ["apprenants", "Apprenants", "apprenants", apprenants?.length ?? null],
                   ["stats", "Statistiques", "stats", null], ["voix", "Voix Et Médias IA", "voix", null]];
  // Choix du tiroir (liste déroulante groupée par salle : la liste peut être longue)
  const choixTiroir = (
    <label className="champ" style={{ flex: "1 1 260px", maxWidth: 420 }}>Tiroir
      <select value={tiroirId} onChange={(e) => { setTiroirId(e.target.value); const t = arbre.tiroirs.find((x) => x.id === e.target.value); if (t) setSalleId(t.salle_id); }}>
        {arbre.tiroirs.length === 0 && <option value="">Aucun tiroir : créez-en un dans l'onglet « Tiroirs »</option>}
        {salles.map((s) => <optgroup key={s.id} label={s.nom}>{arbre.tiroirs.filter((t) => t.salle_id === s.id).map((t) => <option key={t.id} value={t.id}>{t.nom}</option>)}</optgroup>)}
      </select>
    </label>
  );
  const ia = detail?.ia || {};
  const brouillons = (detail?.questions || []).filter((q) => q.statut === "brouillon").length;

  return (
    <>
      <div className="entete-page">
        <div><div className="surtitre">Super-administrateur SAWALI</div><h1>Administration Du Centre</h1></div>
        <div className="actions"><BoutonIcone nom="actualiser" titre="Actualiser" variante="contour" onClick={actualiser} /></div>
      </div>
      {!arbre.stockage && <p className="carte surface erreur" style={{ marginBottom: 18 }}><span><Pico nom="alerte" /> Le stockage des fichiers (Cloudflare R2) n'est pas configuré sur le serveur : seuls les contenus « Texte » peuvent être déposés.</span></p>}

      <div className="onglets" role="tablist">
        {ONGLETS.map(([cle, libelle, pico, n]) => (
          <button type="button" role="tab" key={cle} aria-selected={onglet === cle} className={`onglet ${onglet === cle ? "actif" : ""}`} onClick={() => setOnglet(cle)}>
            <Pico nom={pico} taille={16} />{libelle}{n !== null && <span className="pastille">{n}</span>}
          </button>
        ))}
      </div>

      {/* ================================================= 1. SALLES ET TIROIRS ================================================= */}
      {onglet === "salles" && (
        <>
          <div className="entete-page" style={{ marginBottom: 12 }}><h2 style={{ margin: 0 }}><Pico nom="salle" /> Salles</h2>
            <div className="actions"><BoutonIcone nom="ajouter" titre="Créer une salle" variante="accent" onClick={() => ouvrir("salle", { ...VIDE_SALLE, ordre: salles.length + 1 })} /></div></div>
          <div className="recherche-tableau" style={{ margin: "0 0 12px" }}><label className="champ" style={{ margin: 0 }}><span style={{ display: "flex", gap: 8, alignItems: "center" }}><Pico nom="chercher" taille={16} /><input type="search" value={rechSalles} onChange={(e) => setRechSalles(e.target.value)} placeholder="Rechercher une salle (nom, type, état…)" aria-label="Rechercher une salle (nom, type, état…)" /></span></label></div>
          {salles.length === 0 ? <p className="vide">Aucune salle. Créez la première avec le bouton orange « + ».</p> : sallesVues.length === 0 ? <p className="vide">Aucune salle ne correspond à « {rechSalles} ».</p> : (
            <Cadre lignes={salles.length}><table>
              <thead><tr><ThTri cle="ordre" {...triSalles} nombre>Ordre</ThTri><ThTri cle="nom" {...triSalles}>Salle</ThTri><ThTri cle="type" {...triSalles}>Type</ThTri>
                <ThTri cle="tiroirs" {...triSalles} nombre>Tiroirs</ThTri><ThTri cle="cout" {...triSalles} nombre>Accès</ThTri><ThTri cle="publie" {...triSalles}>État</ThTri><th>Actions</th></tr></thead>
              <tbody>{triSalles.lignes.map((s) => (
                <tr key={s.id} className={`cliquable ${s.id === salleId ? "ligne-selectionnee" : ""}`} aria-selected={s.id === salleId} onClick={() => choisirSalle(s.id)}>
                  <td className="nombre">{s.ordre}</td>
                  <td className="ref">{s.image ? <img className="mini-image" src={`${API}/centre/public/salles/${s.id}/image?v=${s.image}`} alt="" /> : <span className="mini-image"><Pico nom="image" taille={14} /></span>} {s.nom}</td>
                  <td><Pico nom={s.type} taille={14} /> {arbre.types_salle[s.type]}</td>
                  <td className="nombre">{s.nb_tiroirs}</td><td className="nombre"><BadgeSalle p={{ payant: s.payant, cout: s.cout, devise: arbre.devise, paye: 0 }} /></td><td><Publie oui={s.publie} /></td>
                  <td><div className="actions" onClick={(e) => e.stopPropagation()}>
                    <BoutonIcone nom="modifier" titre={`Modifier la salle ${s.nom}`} onClick={() => ouvrir("salle", s)} />
                    <BoutonIcone nom="supprimer" titre={`Supprimer la salle ${s.nom}`} variante="danger" onClick={() => supprimer(`la salle « ${s.nom} »`, `/centre/admin/salles/${s.id}`)} />
                  </div></td>
                </tr>))}</tbody>
              <tfoot className="totaux"><tr><td className="nombre">{sallesVues.length}</td><td colSpan={2}>salle(s){rechSalles ? ` (sur ${salles.length})` : ""}</td><td className="nombre">{sallesVues.reduce((n, x) => n + x.nb_tiroirs, 0)}</td><td colSpan={3} /></tr></tfoot>
            </table></Cadre>
          )}

        </>
      )}

      {/* ================================================= 1 bis. TIROIRS ================================================= */}
      {onglet === "tiroirs" && (
        <>
          <div className="entete-page" style={{ marginBottom: 12 }}><h2 style={{ margin: 0 }}><Pico nom="tiroir" /> Tiroirs De La Salle « {nomSalle(salleId)} »</h2>
            <div className="actions"><BoutonIcone nom="ajouter" titre="Créer un tiroir" variante="accent" onClick={() => ouvrir("tiroir", { salle_id: salleId || salles[0]?.id || "", nom: "", description: "", ordre: tiroirsSalle.length + 1, publie: false })} /></div></div>
          <div className="recherche-tableau" style={{ margin: "0 0 12px" }}><label className="champ" style={{ margin: 0 }}><span style={{ display: "flex", gap: 8, alignItems: "center" }}><Pico nom="chercher" taille={16} /><input type="search" value={rechTiroirs} onChange={(e) => setRechTiroirs(e.target.value)} placeholder="Rechercher un tiroir (nom, salle, état…)" aria-label="Rechercher un tiroir (nom, salle, état…)" /></span></label></div>
          {tiroirsSalle.length === 0 ? <p className="vide">Cette salle n'a pas encore de tiroir : un tiroir porte le nom d'un logiciel, d'un site ou d'un produit (Aizenta, Biolog, e-Kol…).</p> : tiroirsVus.length === 0 ? <p className="vide">Aucun tiroir ne correspond à « {rechTiroirs} ».</p> : (
            <Cadre lignes={tiroirsVus.length}><table>
              <thead><tr><ThTri cle="ordre" {...triTiroirs} nombre>Ordre</ThTri><ThTri cle="nom" {...triTiroirs}>Tiroir</ThTri><ThTri cle="contenus" {...triTiroirs} nombre>Contenus</ThTri>
                <ThTri cle="publiees" {...triTiroirs} nombre>Questions publiées</ThTri><ThTri cle="brouillons" {...triTiroirs} nombre>Brouillons</ThTri><ThTri cle="publie" {...triTiroirs}>État</ThTri><th>Actions</th></tr></thead>
              <tbody>{triTiroirs.lignes.map((t) => (
                <tr key={t.id} className={`cliquable ${t.id === tiroirId ? "ligne-selectionnee" : ""}`} aria-selected={t.id === tiroirId} onClick={() => setTiroirId(t.id)}>
                  <td className="nombre">{t.ordre}</td><td className="ref">{t.nom}</td><td className="nombre">{t.nb_contenus}</td>
                  <td className="nombre ok-texte">{t.questions_publiees}</td><td className={`nombre ${t.questions_brouillon ? "alerte-texte" : ""}`}>{t.questions_brouillon}</td><td><Publie oui={t.publie} /></td>
                  <td><div className="actions" onClick={(e) => e.stopPropagation()}>
                    <BoutonIcone nom="contenus" titre={`Contenus du tiroir ${t.nom}`} variante="bleu" onClick={() => { setTiroirId(t.id); setOnglet("contenus"); }} />
                    <BoutonIcone nom="ia" titre={`Évaluation et IA du tiroir ${t.nom}`} variante="violet" onClick={() => { setTiroirId(t.id); setOnglet("evaluations"); }} />
                    <BoutonIcone nom="modifier" titre={`Modifier le tiroir ${t.nom}`} onClick={() => ouvrir("tiroir", t)} />
                    <BoutonIcone nom="supprimer" titre={`Supprimer le tiroir ${t.nom}`} variante="danger" onClick={() => supprimer(`le tiroir « ${t.nom} »`, `/centre/admin/tiroirs/${t.id}`)} />
                  </div></td>
                </tr>))}</tbody>
              <tfoot className="totaux"><tr><td className="nombre">{tiroirsVus.length}</td><td>tiroir(s){rechTiroirs ? ` (sur ${tiroirsSalle.length})` : ""}</td><td className="nombre">{tiroirsVus.reduce((n, t) => n + t.nb_contenus, 0)}</td>
                <td className="nombre">{tiroirsVus.reduce((n, t) => n + t.questions_publiees, 0)}</td><td className="nombre">{tiroirsVus.reduce((n, t) => n + t.questions_brouillon, 0)}</td><td colSpan={2} /></tr></tfoot>
            </table></Cadre>
          )}
        </>
      )}

      {/* ================================================= 2. CONTENUS ================================================= */}
      {onglet === "contenus" && (
        <>
          <div className="ligne-form" style={{ alignItems: "flex-end" }}>
            <h2 style={{ margin: 0, flex: 1 }}><Pico nom="contenus" /> Contenus Du Tiroir « {tiroirChoisi?.nom || "—"} »{tiroirChoisi ? <small style={{ fontWeight: 400 }}> · salle {nomSalle(tiroirChoisi.salle_id)}</small> : null}</h2>
            {tiroirChoisi && <BoutonIcone nom="deposer" titre="Déposer un contenu dans ce tiroir" variante="accent" onClick={() => ouvrir("contenu", { type: "video", titre: "", description: "", texte: "", transcription: "", ordre: contenusTiroir.length + 1, publie: true })} />}
          </div>
          {tiroirChoisi && <div className="recherche-tableau" style={{ margin: "0 0 12px" }}><label className="champ" style={{ margin: 0 }}><span style={{ display: "flex", gap: 8, alignItems: "center" }}><Pico nom="chercher" taille={16} /><input type="search" value={rechContenus} onChange={(e) => setRechContenus(e.target.value)} placeholder="Rechercher un contenu (titre, type, état…)" aria-label="Rechercher un contenu" /></span></label></div>}
          {!tiroirChoisi ? <p className="vide">Aucun tiroir sélectionné : choisissez une ligne dans l'onglet « Tiroirs ».</p> : contenusVus.length === 0 && contenusTiroir.length > 0 ? <p className="vide">Aucun contenu ne correspond à « {rechContenus} ».</p> : contenusTiroir.length === 0 ? <p className="vide">Ce tiroir est vide. Déposez une vidéo, un son, une image, un PDF ou un texte avec le bouton orange.</p> : (
            <Cadre lignes={contenusVus.length}><table>
              <thead><tr><ThTri cle="ordre" {...triContenus} nombre>Ordre</ThTri><ThTri cle="titre" {...triContenus}>Contenu</ThTri><ThTri cle="type" {...triContenus}>Type</ThTri>
                <ThTri cle="taille" {...triContenus} nombre>Taille</ThTri><ThTri cle="cree" {...triContenus}>Déposé le</ThTri><ThTri cle="publie" {...triContenus}>État</ThTri><th>Accompagnement</th><th>Actions</th></tr></thead>
              <tbody>{triContenus.lignes.map((c) => (
                <tr key={c.id}>
                  <td className="nombre">{c.ordre}</td><td className="ref cellule-longue">{c.titre}</td><td><Pico nom={c.type} taille={14} /> {arbre.types_contenu[c.type]}</td>
                  <td className="nombre">{tailleLisible(c.taille)}</td><td>{dateHeure(c.cree_le)}</td><td><Publie oui={c.publie} /></td>
                  <td><span className="actions" style={{ gap: 4 }}>
                    {c.vocal && <span className={`badge ${c.vocal.etat === "erreur" ? "e-alerte" : "e-info"}`} title="Vocal du formateur (transcrit)"><Pico nom="micro" taille={12} /></span>}
                    {c.narration && <span className={`badge ${c.narration.etat === "erreur" ? "e-alerte" : "e-fini"}`} title="Lu par la voix clonée"><Pico nom="voix" taille={12} /></span>}
                    {c.illustration && <span className="badge e-brouillon" title="Illustration IA"><Pico nom="illustration" taille={12} /></span>}
                    {c.annotations?.length > 0 && <span className="badge e-cours" title={`${c.annotations.length} annotation(s)`}><Pico nom="annoter" taille={12} />{c.annotations.length}</span>}
                    {!c.vocal && !c.narration && !c.illustration && !c.annotations?.length && <span style={{ color: "var(--doux)" }}>—</span>}
                  </span></td>
                  <td><div className="actions">
                    <BoutonIcone nom="lire" titre={`Aperçu de « ${c.titre} » (comme un apprenant)`} variante="vert" onClick={() => setApercu(c)} />
                    <BoutonIcone nom="micro" titre={`Vocal, voix clonée et illustration de « ${c.titre} »`} variante="violet" onClick={() => ouvrirPieces(c)} />
                    {(c.type === "video" || c.type === "image") && <BoutonIcone nom="annoter" titre={`Annoter « ${c.titre} » (flèches, cadres, numéros)`} variante="bleu" onClick={() => setAnnoter(c)} />}
                    <BoutonIcone nom="modifier" titre={`Modifier « ${c.titre} »`} onClick={() => ouvrir("contenu", c)} />
                    <BoutonIcone nom="supprimer" titre={`Supprimer « ${c.titre} »`} variante="danger" onClick={() => supprimer(`le contenu « ${c.titre} »`, `/centre/admin/contenus/${c.id}`)} />
                  </div></td>
                </tr>))}</tbody>
            </table></Cadre>
          )}
        </>
      )}

      {/* ================================================= 3. ÉVALUATIONS ET IA ================================================= */}
      {onglet === "evaluations" && (
        <>
          <div className="ligne-form" style={{ alignItems: "flex-end" }}>{choixTiroir}</div>
          {!tiroirChoisi ? null : !detail ? <Attente /> : (
            <>
              {/* Lot 506 — évaluations programmées (en haut : propositions à approuver) */}
              <div className="carte surface" style={{ marginBottom: 22 }}>
                <h3><Pico nom="duree" /> Évaluations programmées (examens)</h3>
                <p className="aide" style={{ margin: 0 }}>Sans examen approuvé, l'évaluation se passe librement. Avec un examen approuvé, elle ne s'ouvre qu'à l'heure dite : entrée jusqu'à la fin de la tolérance de retard, une copie par apprenant, corrigé visible après l'examen. Par défaut : 1 h, 15 min de tolérance (heure du Burkina Faso).</p>
                <div className="ligne-form" style={{ alignItems: "flex-end" }}>
                  <label className="champ" style={{ flex: "1 1 280px" }}>Consigne pour Liluvine (facultatif)<input value={consigneExamen} maxLength={400} placeholder="La semaine prochaine, un matin, 2 heures" onChange={(e) => setConsigneExamen(e.target.value)} /></label>
                  <div className="actions boutons-distincts">
                    <Bouton nom="liluvine" variante="accent" onClick={proposerExamen} disabled={attente}>Liluvine propose une date</Bouton>
                    <Bouton nom="ajouter" onClick={() => ouvrir("examen", { titre: `Évaluation ${tiroirChoisi.nom}`, debut: dansJours(2), duree_min: 60, tolerance_min: 15 })}>Programmer moi-même</Bouton>
                  </div>
                </div>
                {examensListe?.length > 0 && (
                  <Cadre lignes={examensListe.length}><table>
                    <thead><tr><ThTri cle="titre" {...triExamens}>Examen</ThTri><ThTri cle="debut" {...triExamens}>Début</ThTri><ThTri cle="duree" {...triExamens} nombre>Durée</ThTri>
                      <ThTri cle="etat" {...triExamens}>État</ThTri><ThTri cle="entres" {...triExamens} nombre>Entrés</ThTri><ThTri cle="copies" {...triExamens} nombre>Copies</ThTri><th>Actions</th></tr></thead>
                    <tbody>{triExamens.lignes.map((x) => (
                      <tr key={x.id}>
                        <td className="ref cellule-longue">{x.titre}{x.propose_par === "liluvine" && <><br /><small style={{ color: "var(--doux)" }}><Pico nom="liluvine" taille={12} /> {x.raison || "Proposé par Liluvine"}</small></>}</td>
                        <td>{dateHeure(x.debut)}<br /><small style={{ color: "var(--doux)" }}>entrée jusqu'à {dateHeure(x.entree_jusqu).slice(-5)}</small></td>
                        <td className="nombre">{DUREES_EXAMEN.find((y) => y[0] === x.duree_min)?.[1] || `${x.duree_min} min`}</td>
                        <td><span className={`badge ${x.etat === "approuve" ? (x.passe ? "e-non" : "e-fini") : x.etat === "propose" ? "e-cours" : "e-alerte"}`}><Pico nom={x.etat === "approuve" ? "valide" : x.etat === "propose" ? "liluvine" : "non"} taille={12} />{x.etat === "approuve" && x.passe ? "Terminé" : x.libelle_etat}</span>
                          {x.rappel && <><br /><small style={{ color: "var(--doux)" }}><Pico nom="whatsapp" taille={12} /> Rappel du {dateHeure(x.rappel.le)} : {x.rappel.termine ? `${x.rappel.envoyes} envoyé(s), ${x.rappel.hors_fenetre} hors fenêtre de 24 h, ${x.rappel.echecs} échec(s)` : `envoi à ${x.rappel.total} en cours`}</small></>}</td>
                        <td className="nombre">{x.entres}</td><td className="nombre ok-texte">{x.copies}</td>
                        <td><div className="actions">
                          {x.etat !== "annule" && !x.passe && <BoutonIcone nom={x.etat === "propose" ? "valide" : "modifier"} titre={x.etat === "propose" ? "Relire et approuver cette proposition" : "Modifier l'examen (avant son début)"} variante={x.etat === "propose" ? "vert" : "bleu"}
                                                                           onClick={() => ouvrir("examen", { ...x, debut: versChamp(x.debut) })} />}
                          {x.etat === "approuve" && !x.passe && <BoutonIcone nom="whatsapp" titre="Rappeler cet examen par WhatsApp" variante="vert" onClick={() => rappelerExamen(x)} />}
                          {x.etat !== "annule" && <BoutonIcone nom="non" titre={x.etat === "propose" ? "Refuser la proposition" : "Annuler l'examen"} variante="danger" onClick={() => annulerExamen(x)} />}
                        </div></td>
                      </tr>))}</tbody>
                  </table></Cadre>
                )}
              </div>

              <div className="compte-grille" style={{ marginBottom: 22 }}>
                <div className="carte surface">
                  <h3><Pico nom="ia" /> Analyse du tiroir par l'IA</h3>
                  <p className="aide" style={{ margin: 0 }}>L'IA lit les contenus (textes, PDF, images, transcriptions des vidéos et des sons), rédige une explication, marque les points d'attention et propose des questions. Rien n'est montré aux apprenants avant votre publication.</p>
                  {ia.etat === "en_cours" ? <Attente texte="Patientez… analyse en cours" /> : (
                    <div className="actions">
                      <Bouton nom="ia" variante="accent" onClick={analyser}>{ia.etat === "pret" ? "Relancer l'analyse" : "Analyser ce tiroir"}</Bouton>
                      {ia.etat === "pret" && <span className="badge e-fini"><Pico nom="ok" taille={12} />Analysé le {dateHeure(ia.fini_le)}</span>}
                      {ia.etat === "erreur" && <span className="badge e-alerte"><Pico nom="alerte" taille={12} />Échec</span>}
                    </div>
                  )}
                  {ia.etat === "erreur" && <p className="erreur">{ia.erreur}</p>}
                  {ia.sans_matiere?.length > 0 && <p className="alerte-texte" style={{ margin: 0 }}><Pico nom="alerte" taille={14} /> Non lus par l'IA (ajoutez une description ou une transcription) : {ia.sans_matiere.join(", ")}</p>}
                </div>
                <div className="carte">
                  <h3><Pico nom="attention" /> Explication et points d'attention</h3>
                  {ia.resume ? <p style={{ margin: 0 }}>{ia.resume.slice(0, 260)}{ia.resume.length > 260 ? "…" : ""}</p> : <p className="aide" style={{ margin: 0 }}>Pas encore d'explication : lancez l'analyse ou rédigez-la.</p>}
                  <div className="actions">
                    <Bouton nom="modifier" onClick={() => ouvrir("explications", { resume: ia.resume || "", points: (ia.points || []).join("\n"), publie: !!ia.publie })}>Relire et publier</Bouton>
                    <Publie oui={!!ia.publie} /><span className="chip">{(ia.points || []).length} point(s)</span>
                  </div>
                </div>
              </div>

              <div className="kpis" style={{ marginBottom: 18 }}>
                <div className="kpi"><Pico nom="evaluation" taille={22} /><b>{detail.tentatives}</b><span>Évaluations passées</span></div>
                <div className="kpi"><Pico nom="valide" taille={22} /><b>{detail.moyenne === null ? "—" : `${detail.moyenne} %`}</b><span>Moyenne du tiroir</span></div>
                <div className={`kpi ${detail.difficultes.some((x) => x.difficulte) ? "alerte" : ""}`}><Pico nom="difficulte" taille={22} /><b>{detail.difficultes.filter((x) => x.difficulte).length}</b><span>Difficultés repérées</span></div>
                <div className="kpi"><Pico nom="liluvine" taille={22} /><b>{detail.questions_apprenants.length}</b><span>Questions à Liluvine</span></div>
              </div>

              <div className="entete-page" style={{ marginBottom: 12 }}><h2 style={{ margin: 0 }}><Pico nom="evaluation" /> Questions De L'évaluation</h2>
                <div className="actions">
                  {brouillons > 0 && <Bouton nom="valide" variante="primaire" onClick={() => agir(() => centreApi.post(`/centre/admin/tiroirs/${tiroirId}/questions/publier`), `${brouillons} brouillon(s) publié(s).`, { relireDetail: true })}>Publier les {brouillons} brouillon(s)</Bouton>}
                  <BoutonIcone nom="ajouter" titre="Écrire une question" variante="accent" onClick={() => ouvrir("question", VIDE_QUESTION)} />
                </div></div>
              {detail.questions.length === 0 ? <p className="vide">Aucune question. Lancez l'analyse par l'IA ou écrivez la première question.</p> : (
                <Cadre lignes={detail.questions.length}><table>
                  <thead><tr><ThTri cle="enonce" {...triQuestions}>Question</ThTri><ThTri cle="origine" {...triQuestions}>Origine</ThTri><ThTri cle="statut" {...triQuestions}>État</ThTri>
                    <ThTri cle="reponses" {...triQuestions} nombre>Réponses</ThTri><ThTri cle="echec" {...triQuestions} nombre>Échec</ThTri><th>Actions</th></tr></thead>
                  <tbody>{triQuestions.lignes.map((q) => { const x = difficulteDe[q.id]; return (
                    <tr key={q.id}>
                      <td className="cellule-longue">{q.enonce}<br /><small className="ok-texte"><Pico nom="ok" taille={12} /> {q.choix[q.bonne]}</small></td>
                      <td>{q.origine === "ia" ? <span className="badge e-info"><Pico nom="ia" taille={12} />IA</span> : <span className="badge"><Pico nom="modifier" taille={12} />Saisie</span>}</td>
                      <td><Publie oui={q.statut === "publiee"} /></td>
                      <td className="nombre">{x?.reponses ?? 0}</td>
                      <td className={`nombre ${x?.difficulte ? "alerte-texte" : ""}`}>{x?.reponses ? `${x.taux_echec} %` : "—"}{x?.difficulte && <> <Pico nom="difficulte" taille={13} /></>}</td>
                      <td><div className="actions">
                        <BoutonIcone nom="modifier" titre="Relire, corriger, publier ou retirer cette question" variante="bleu" onClick={() => ouvrir("question", { ...q, choix: [...q.choix, "", ""].slice(0, Math.max(3, q.choix.length)), contenu_id: q.contenu_id || "", publiee: q.statut === "publiee" })} />
                        <BoutonIcone nom="supprimer" titre="Supprimer cette question" variante="danger" onClick={() => supprimer("cette question", `/centre/admin/questions/${q.id}`, { relireDetail: true })} />
                      </div></td>
                    </tr>); })}</tbody>
                </table></Cadre>
              )}
              {detail.questions_apprenants.length > 0 && (
                <>
                  <h2><Pico nom="liluvine" /> Ce Que Les Apprenants Demandent À Liluvine</h2>
                  <ul className="points">{detail.questions_apprenants.slice(0, 12).map((x, i) => <li key={i}><Pico nom="liluvine" taille={16} /><span>{x.question} <small style={{ color: "var(--doux)" }}>· {dateHeure(x.cree_le)}</small></span></li>)}</ul>
                </>
              )}
            </>
          )}
        </>
      )}

      {/* ================================================= 4. APPRENANTS ================================================= */}
      {onglet === "apprenants" && attenteP.length > 0 && (
        <div className="carte surface" style={{ marginBottom: 16 }}>
          <h3><Pico nom="paiement" /> Paiements déclarés à vérifier ({attenteP.length})</h3>
          <Cadre lignes={attenteP.length}><table>
            <thead><tr><th>Apprenant</th><th>Salle</th><th>Date</th><th className="nombre">Montant</th><th>Moyen Et Référence</th><th>Actions</th></tr></thead>
            <tbody>{attenteP.map((x) => (
              <tr key={x.id}><td className="ref">{x.apprenant}</td><td>{x.salle}</td><td>{new Date(x.date).toLocaleDateString("fr-FR")}</td><td className="nombre ok-texte">{nombre(x.montant)}</td>
                <td>{x.moyen_libelle}<br /><small style={{ color: "var(--doux)" }}>{x.reference}</small></td>
                <td><div className="actions"><BoutonIcone nom="ok" titre="Accepter ce paiement" variante="vert" onClick={() => deciderPaiement(x, true)} /><BoutonIcone nom="non" titre="Refuser ce paiement" variante="danger" onClick={() => deciderPaiement(x, false)} /></div></td></tr>))}</tbody>
            <tfoot className="totaux"><tr><td>{attenteP.length} paiement(s)</td><td colSpan={2} /><td className="nombre">{nombre(attenteP.reduce((n, x) => n + x.montant, 0))}</td><td colSpan={2} /></tr></tfoot>
          </table></Cadre>
        </div>
      )}
      {onglet === "apprenants" && (!apprenants ? <Attente /> : apprenants.length === 0 ? <p className="vide">Aucun inscrit pour le moment. Adresse à communiquer : <b>{window.location.origin}/centre</b></p> : (
        <>
          <div className="kpis" style={{ marginBottom: 16 }}>
            <div className="kpi"><Pico nom="enligne" taille={22} /><b className="ok-texte">{apprenants.filter((a) => a.en_ligne).length}</b><span>Connectés maintenant</span></div>
            <div className="kpi"><Pico nom="apprenants" taille={22} /><b>{apprenants.length}</b><span>Inscrits</span></div>
            <div className={`kpi ${apprenants.some((a) => a.blocage?.bloque) ? "alerte" : ""}`}><Pico nom="cadenas" taille={22} /><b>{apprenants.filter((a) => a.blocage?.bloque).length}</b><span>Accès bloqués</span></div>
            <div className="kpi"><Pico nom="alerte" taille={22} /><b>{apprenants.filter((a) => !a.client_renseigne).length}</b><span>Client à renseigner</span></div>
          </div>
          <div className="ligne-form" style={{ alignItems: "flex-end", marginBottom: 12 }}>
            <label className="champ" style={{ flex: "0 1 280px" }}>Afficher<select value={filtreApprenants} onChange={(e) => setFiltreApprenants(e.target.value)}>{FILTRES_APPRENANTS.map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
            <BoutonIcone nom="exporter" titre="Exporter la liste affichée (CSV)" variante="vert" onClick={exporterApprenants} />
            <span className="aide" style={{ margin: 0 }}>Présence relue toutes les 30 secondes · connecté = actif il y a moins de 3 minutes.</span>
          </div>
          <Cadre lignes={triApprenants.lignes.length}><table>
            <thead><tr><ThTri cle="enligne" {...triApprenants}>En Ligne</ThTri><ThTri cle="nom" {...triApprenants}>Apprenant</ThTri><ThTri cle="client" {...triApprenants}>Client</ThTri>
              <ThTri cle="session" {...triApprenants}>Dernière Session</ThTri><ThTri cle="acces" {...triApprenants} nombre>Accès</ThTri><ThTri cle="fin" {...triApprenants}>Fin D'accès</ThTri>
              <ThTri cle="paye" {...triApprenants} nombre>Payé ({arbre.devise})</ThTri><ThTri cle="ouverts" {...triApprenants} nombre>Consultés</ThTri>
              <ThTri cle="termines" {...triApprenants} nombre>Terminés</ThTri><ThTri cle="moyenne" {...triApprenants} nombre>Moyenne</ThTri><th>Actions</th></tr></thead>
            <tbody>{triApprenants.lignes.map((a) => (
              <tr key={a.id}>
                <td>{a.en_ligne ? <span className="ok-texte" style={{ whiteSpace: "nowrap" }}><span className="pastille-enligne" />Connecté</span> : <span style={{ color: "var(--doux)" }}>Hors ligne</span>}</td>
                <td><span style={{ display: "inline-flex", gap: 10, alignItems: "center" }}><Avatar id={a.avatar} taille={30} /><span><b className="ref">{a.nom}</b><br /><small style={{ color: "var(--doux)" }}>{a.email}</small></span></span></td>
                <td>{a.client ? <><b>{a.client.nom}</b><br /><BadgeContrat contrat={a.client.contrat} /></> : a.client_renseigne ? <span className="badge e-non"><Pico nom="attente" taille={12} />Aucun client</span> : <span className="badge e-brouillon"><Pico nom="alerte" taille={12} />Nouveau : à renseigner</span>}</td>
                <td style={{ whiteSpace: "nowrap" }}>{a.session ? <>{dateHeure(a.session.debut)}<br /><small style={{ color: "var(--doux)" }}>→ {a.en_ligne ? "en cours" : dateHeure(a.session.fin)} · {a.sessions} session(s)</small></> : "—"}</td>
                <td className={`nombre ${a.blocage?.bloque ? "alerte-texte" : ""}`}>{a.blocage?.bloque ? <span className="badge e-alerte" title={a.blocage.message}><Pico nom="cadenas" taille={12} />{a.blocage.motif === "contrat" ? "Contrat expiré" : a.blocage.motif === "duree" ? "Expiré" : "Révoqué"}</span> : accesLisible(a.acces)}</td>
                <td>{a.acces?.fin ? dateHeure(a.acces.fin) : "—"}</td>
                <td className="nombre ok-texte">{nombre(a.paye)}</td><td className="nombre">{a.ouverts}</td><td className="nombre ok-texte">{a.termines}</td>
                <td className={`nombre ${a.moyenne !== null && a.moyenne < 70 ? "alerte-texte" : "ok-texte"}`}>{a.moyenne === null ? "—" : `${a.moyenne} %`}</td>
                <td><div className="actions">
                  <BoutonIcone nom="client" titre={`Fiche de ${a.nom} : client, durée et décision d'accès`} variante="bleu" onClick={() => ouvrirFiche(a)} />
                  <BoutonIcone nom="parcours" titre={`Parcours de ${a.nom} : sessions, contenus, évaluations`} variante="violet" onClick={() => ouvrirParcours(a)} />
                  <BoutonIcone nom={a.blocage?.bloque ? "retablir" : "prolonger"} titre={`Accès de ${a.nom} : prolonger, date limite, révoquer ou rétablir`} variante="accent" onClick={() => ouvrirParcours(a, "acces")} />
                  <BoutonIcone nom="paiement" titre={`Paiements de ${a.nom} (salles payantes)`} variante="vert" onClick={() => ouvrirPaiements(a)} />
                </div></td>
              </tr>))}</tbody>
            <tfoot className="totaux"><tr><td>{triApprenants.lignes.filter((a) => a.en_ligne).length} connecté(s)</td><td>{triApprenants.lignes.length} apprenant(s)</td><td colSpan={4} />
              <td className="nombre">{nombre(triApprenants.lignes.reduce((n, a) => n + a.paye, 0))}</td><td className="nombre">{triApprenants.lignes.reduce((n, a) => n + a.ouverts, 0)}</td>
              <td className="nombre">{triApprenants.lignes.reduce((n, a) => n + a.termines, 0)}</td><td colSpan={2} /></tr></tfoot>
          </table></Cadre>
        </>
      ))}

      {/* ================================================= 5. STATISTIQUES ================================================= */}
      {onglet === "stats" && (
        <>
          <div className="ligne-form" style={{ alignItems: "flex-end", marginBottom: 14 }}>
            <label className="champ" style={{ flex: "0 1 260px" }}>Période<select value={periode} onChange={(e) => { setStats(null); setPeriode(Number(e.target.value)); }}>{PERIODES.map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
            {stats && <BoutonIcone nom="exporter" titre="Exporter les statistiques par jour et par tiroir (CSV)" variante="vert" onClick={() => exporterCsv(`statistiques-centre-${stats.du}-${stats.au}.csv`,
              ["Jour", "Apprenants actifs", "Visites", "Contenus ouverts", "Inscriptions"], stats.par_jour.map((j) => [j.jour, j.visiteurs, j.visites, j.contenus, j.inscriptions]))} />}
          </div>
          {!stats ? <Attente texte="Patientez… calcul des statistiques" /> : (
            <>
              <div className="kpis" style={{ marginBottom: 18 }}>
                <div className="kpi"><Pico nom="apprenants" taille={22} /><b>{stats.cles.inscrits}</b><span>Inscrits (total)</span></div>
                <div className="kpi"><Pico nom="inscrire" taille={22} /><b className="ok-texte">{stats.cles.inscriptions}</b><span>Nouvelles inscriptions</span></div>
                <div className="kpi"><Pico nom="activite" taille={22} /><b>{stats.cles.actifs}</b><span>Apprenants actifs</span></div>
                <div className="kpi"><Pico nom="entrer" taille={22} /><b>{stats.cles.visites}</b><span>Visites</span></div>
                <div className="kpi"><Pico nom="contenus" taille={22} /><b>{stats.cles.contenus_ouverts}</b><span>Contenus consultés</span></div>
                <div className="kpi"><Pico nom="valide" taille={22} /><b className="ok-texte">{stats.cles.contenus_termines}</b><span>Contenus terminés</span></div>
                <div className="kpi"><Pico nom="evaluation" taille={22} /><b>{stats.cles.evaluations}</b><span>Évaluations ({stats.cles.reussies} réussie(s))</span></div>
                <div className="kpi"><Pico nom="stats" taille={22} /><b>{stats.cles.moyenne === null ? "—" : `${stats.cles.moyenne} %`}</b><span>Moyenne</span></div>
              </div>
              <div className="carte" style={{ marginBottom: 18 }}>
                <h3><Pico nom="activite" /> Apprenants actifs par jour, du {new Date(stats.du).toLocaleDateString("fr-FR")} au {new Date(stats.au).toLocaleDateString("fr-FR")}</h3>
                {(() => { const max = Math.max(1, ...stats.par_jour.map((j) => j.visiteurs)); return (
                  <div className="barres-jour" role="img" aria-label="Apprenants actifs par jour">
                    {stats.par_jour.map((j) => <div key={j.jour} className="barre-jour" style={{ height: `${Math.max(2, (100 * j.visiteurs) / max)}%`, opacity: j.visiteurs ? 1 : 0.25 }}
                                                     title={`${new Date(j.jour).toLocaleDateString("fr-FR")} : ${j.visiteurs} apprenant(s), ${j.contenus} contenu(s) ouvert(s), ${j.inscriptions} inscription(s)`} />)}
                  </div>); })()}
                <p className="aide" style={{ margin: "6px 0 0" }}>Survolez une barre pour le détail du jour. Pic : {Math.max(0, ...stats.par_jour.map((j) => j.visiteurs))} apprenant(s) en un jour.</p>
              </div>
              <h2><Pico nom="tiroir" /> Utilisation Par Tiroir</h2>
              <Cadre lignes={stats.par_tiroir.length}><table>
                <thead><tr><ThTri cle="nom" {...triStats}>Tiroir</ThTri><ThTri cle="apprenants" {...triStats} nombre>Apprenants</ThTri><ThTri cle="ouvertures" {...triStats} nombre>Consultés</ThTri>
                  <ThTri cle="termines" {...triStats} nombre>Terminés</ThTri><ThTri cle="evaluations" {...triStats} nombre>Évaluations</ThTri><ThTri cle="moyenne" {...triStats} nombre>Moyenne</ThTri></tr></thead>
                <tbody>{triStats.lignes.map((t) => (
                  <tr key={t.id}><td className="ref">{t.nom}</td><td className="nombre">{t.apprenants}</td><td className="nombre">{t.ouvertures}</td><td className="nombre ok-texte">{t.termines}</td>
                    <td className="nombre">{t.evaluations}</td><td className={`nombre ${t.moyenne !== null && t.moyenne < 70 ? "alerte-texte" : "ok-texte"}`}>{t.moyenne === null ? "—" : `${t.moyenne} %`}</td></tr>))}</tbody>
                <tfoot className="totaux"><tr><td>{stats.par_tiroir.length} tiroir(s)</td><td /><td className="nombre">{stats.par_tiroir.reduce((n, t) => n + t.ouvertures, 0)}</td>
                  <td className="nombre">{stats.par_tiroir.reduce((n, t) => n + t.termines, 0)}</td><td className="nombre">{stats.par_tiroir.reduce((n, t) => n + t.evaluations, 0)}</td><td /></tr></tfoot>
              </table></Cadre>
              {stats.top_contenus.length > 0 && (
                <>
                  <h2><Pico nom="contenus" /> Contenus Les Plus Consultés</h2>
                  <Cadre lignes={stats.top_contenus.length}><table>
                    <thead><tr><th>Contenu</th><th className="nombre">Apprenants</th></tr></thead>
                    <tbody>{stats.top_contenus.map((c) => <tr key={c.id}><td className="ref">{c.titre}</td><td className="nombre">{c.ouvertures}</td></tr>)}</tbody>
                  </table></Cadre>
                </>
              )}
            </>
          )}
        </>
      )}

      {/* ================================================= 6. VOIX ET MÉDIAS IA ================================================= */}
      {onglet === "voix" && (
        <div className="compte-grille">
          <div className="carte surface">
            <h3><Pico nom="voix" /> Ma voix clonée</h3>
            {!arbre.voix.service ? <p className="erreur" style={{ margin: 0 }}><Pico nom="alerte" taille={14} /> Clonage indisponible : la variable ELEVENLABS_API_KEY n'est pas définie sur le serveur (à saisir dans Render).</p>
              : arbre.voix.prete ? (
                <>
                  <div className="compte-ligne"><div><b>{arbre.voix.nom}</b><small>Clonée le {dateHeure(arbre.voix.cree_le)} · lit les transcriptions des contenus (bouton violet « micro » de l'onglet Contenus)</small></div><span className="badge e-fini"><Pico nom="ok" taille={12} />Prête</span></div>
                  <div className="actions"><Bouton nom="supprimer" variante="danger" onClick={() => window.confirm("Supprimer votre voix clonée ? Les lectures déjà produites restent.") && agir(() => centreApi.delete("/centre/admin/voix"), "Voix clonée supprimée.", { fermer: false })}>Supprimer ma voix</Bouton>
                    <Bouton nom="micro" onClick={() => ouvrir("voix", { nom: arbre.voix.nom, accord: false })}>Remplacer par un nouvel enregistrement</Bouton></div>
                </>
              ) : (
                <>
                  <p className="aide" style={{ margin: 0 }}>Enregistrez une à trois minutes de votre voix (sans musique ni bruit), puis déposez le fichier : votre voix lira ensuite les transcriptions des contenus.</p>
                  <div className="actions"><Bouton nom="micro" variante="accent" onClick={() => ouvrir("voix", { nom: `Voix de ${moi.compte.full_name || "SAWALI"}`, accord: false })}>Cloner ma voix</Bouton></div>
                </>
              )}
          </div>
          <div className="carte">
            <h3><Pico nom="illustration" /> Images et vidéos générées par IA</h3>
            <p className="aide" style={{ margin: 0 }}>Générez-les dans le Story Studio de SAWALI, puis affectez-les à un contenu (bouton violet « micro » de l'onglet Contenus). Un fichier généré ailleurs peut aussi être chargé.</p>
            <div className="actions boutons-distincts"><a role="button" className="btn accent" href="/admin/story-studio" target="_blank" rel="noreferrer"><Pico nom="ia" />Ouvrir le Story Studio</a>
              <Bouton nom="actualiser" onClick={() => { toast("Lecture du Story Studio en cours…"); chargerStory().then((m) => toast.success(`${m.length} média(s) prêt(s) dans le Story Studio.`)).catch((e) => toast.error(messageErreur(e))); }}>Relire la bibliothèque</Bouton></div>
            {!story ? <Attente /> : <p style={{ margin: 0 }}><b>{story.length}</b> média(s) prêt(s) : {story.filter((m) => m.genre === "image").length} image(s), {story.filter((m) => m.genre === "video").length} vidéo(s).</p>}
          </div>
        </div>
      )}

      {/* ================================================= FENÊTRES ================================================= */}
      {fenetre?.genre === "salle" && (
        <Modale large titre={d.id ? "Modifier la salle" : "Créer une salle"} fermer={() => setFenetre(null)}>
          <form onSubmit={enregistrerSalle} style={{ display: "grid", gap: 12 }}>
            <label className="champ">Type de salle<select value={d.type} onChange={(e) => saisir({ type: e.target.value })}>{Object.entries(arbre.types_salle).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
            <label className="champ">Nom de la salle<input value={d.nom} onChange={(e) => saisir({ nom: e.target.value })} minLength={2} maxLength={80} placeholder="Formations aux logiciels de santé" required autoFocus /></label>
            <label className="champ">Description<textarea value={d.description} onChange={(e) => saisir({ description: e.target.value })} maxLength={600} /></label>
            <label className="champ">Image de présentation (jpg, png ou webp · 4 Mo au plus){d.image ? " — une image est déjà en place : en choisir une autre la remplace" : ""}
              <input ref={imageSalle} type="file" accept=".jpg,.jpeg,.png,.webp" style={{ height: "auto", padding: 10 }} />
            </label>
            {d.id && d.image && <div className="actions"><img className="mini-image" style={{ width: 112, height: 63 }} src={`${API}/centre/public/salles/${d.id}/image?v=${d.image}`} alt="Image actuelle de la salle" /><Bouton nom="supprimer" variante="danger" onClick={retirerImage}>Retirer l'image</Bouton></div>}
            <div className="grille2">
              <label className="champ">Accès à la salle
                <select value={d.payant ? "payant" : "gratuit"} onChange={(e) => saisir({ payant: e.target.value === "payant" })}><option value="gratuit">Gratuit</option><option value="payant">Payant</option></select>
              </label>
              {d.payant && <label className="champ">Coût ({arbre.devise})<input type="number" min={1} step={1} inputMode="numeric" value={d.cout} onChange={(e) => saisir({ cout: e.target.value })} required /></label>}
              <label className="champ">Ordre d'affichage<input type="number" min={0} max={999} value={d.ordre} onChange={(e) => saisir({ ordre: e.target.value })} /></label>
            </div>
            {d.payant && (<>
              {/* Lot 634 — prix propre à un client, et paiement en tranches (facultatifs) */}
              <h3 style={{ margin: 0 }}><Pico nom="client" /> Tarifs par client</h3>
              {(d.tarifs_clients || []).map((t, i) => (
                <div className="ligne-form" key={i}>
                  <select aria-label="Client" value={t.client_id} onChange={(e) => saisir({ tarifs_clients: d.tarifs_clients.map((x, j) => (j === i ? { ...x, client_id: e.target.value } : x)) })}>
                    <option value="">Choisir le client…</option>{(clients || []).map((c) => <option key={c.id} value={c.id}>{c.nom}</option>)}
                  </select>
                  <input type="number" min={0} step={1} aria-label="Coût pour ce client" placeholder="Coût (0 = gratuit)" value={t.cout} onChange={(e) => saisir({ tarifs_clients: d.tarifs_clients.map((x, j) => (j === i ? { ...x, cout: e.target.value } : x)) })} />
                  <BoutonIcone nom="supprimer" titre="Retirer ce tarif" variante="danger" onClick={() => saisir({ tarifs_clients: d.tarifs_clients.filter((_, j) => j !== i) })} />
                </div>))}
              <div className="actions"><Bouton nom="ajouter" onClick={() => { chargerClients(); saisir({ tarifs_clients: [...(d.tarifs_clients || []), { client_id: "", cout: "" }] }); }}>Ajouter un tarif client</Bouton></div>
              <h3 style={{ margin: 0 }}><Pico nom="duree" /> Échéancier</h3>
              <p className="aide" style={{ margin: 0 }}>Sans tranche : paiement complet avant l'accès. Avec des tranches (2 à 12, total = coût) : la salle reste ouverte tant que les tranches échues sont payées ; la première est toujours exigée.</p>
              {(d.echeances || []).map((t, i) => (
                <div className="ligne-form" key={i}>
                  <input type="date" aria-label="Date limite" value={t.date} onChange={(e) => saisir({ echeances: d.echeances.map((x, j) => (j === i ? { ...x, date: e.target.value } : x)) })} />
                  <input type="number" min={1} step={1} aria-label="Montant de la tranche" placeholder="Montant" value={t.montant} onChange={(e) => saisir({ echeances: d.echeances.map((x, j) => (j === i ? { ...x, montant: e.target.value } : x)) })} />
                  <BoutonIcone nom="supprimer" titre="Retirer cette tranche" variante="danger" onClick={() => saisir({ echeances: d.echeances.filter((_, j) => j !== i) })} />
                </div>))}
              <div className="actions"><Bouton nom="ajouter" onClick={() => saisir({ echeances: [...(d.echeances || []), { date: "", montant: "" }] })}>Ajouter une tranche</Bouton></div>
              {(d.echeances || []).length > 0 && <p className="aide" style={{ margin: 0 }}>Total des tranches : {nombre(d.echeances.reduce((n, x) => n + (Number(x.montant) || 0), 0))} / coût {nombre(Number(d.cout) || 0)}</p>}
            </>)}
            <label style={{ display: "flex", gap: 10, alignItems: "center" }}><input type="checkbox" style={{ width: 18, height: 18, padding: 0 }} checked={!!d.publie} onChange={(e) => saisir({ publie: e.target.checked })} />Publiée (visible des apprenants)</label>
            {attente ? <Attente /> : <div className="actions"><Bouton nom="enregistrer" variante="primaire" type="submit">Enregistrer</Bouton><Bouton nom="fermer" onClick={() => setFenetre(null)}>Annuler</Bouton></div>}
          </form>
        </Modale>
      )}
      {fenetre?.genre === "tiroir" && (
        <Modale titre={d.id ? "Modifier le tiroir" : "Créer un tiroir"} fermer={() => setFenetre(null)}>
          <form onSubmit={enregistrerTiroir} style={{ display: "grid", gap: 12 }}>
            <label className="champ">Salle<select value={d.salle_id} onChange={(e) => saisir({ salle_id: e.target.value })}>{salles.map((s) => <option key={s.id} value={s.id}>{s.nom}</option>)}</select></label>
            <label className="champ">Nom du logiciel, du site ou du produit<input value={d.nom} onChange={(e) => saisir({ nom: e.target.value })} minLength={2} maxLength={80} placeholder="Aizenta" required autoFocus /></label>
            <label className="champ">Description<textarea value={d.description} onChange={(e) => saisir({ description: e.target.value })} maxLength={600} /></label>
            <label className="champ">Ordre d'affichage<input type="number" min={0} max={999} value={d.ordre} onChange={(e) => saisir({ ordre: e.target.value })} /></label>
            <label style={{ display: "flex", gap: 10, alignItems: "center" }}><input type="checkbox" style={{ width: 18, height: 18, padding: 0 }} checked={!!d.publie} onChange={(e) => saisir({ publie: e.target.checked })} />Publié (visible des apprenants)</label>
            {attente ? <Attente /> : <div className="actions"><Bouton nom="enregistrer" variante="primaire" type="submit">Enregistrer</Bouton><Bouton nom="fermer" onClick={() => setFenetre(null)}>Annuler</Bouton></div>}
          </form>
        </Modale>
      )}
      {fenetre?.genre === "contenu" && (
        <Modale large titre={d.id ? "Modifier le contenu" : `Déposer un contenu dans « ${tiroirChoisi?.nom} »`} fermer={() => !attente && setFenetre(null)}>
          <form onSubmit={enregistrerContenu} style={{ display: "grid", gap: 12 }}>
            <div className="grille2">
              <label className="champ">Type de contenu<select value={d.type} disabled={!!d.id} onChange={(e) => saisir({ type: e.target.value })}>{Object.entries(arbre.types_contenu).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
              <label className="champ">Ordre dans le tiroir<input type="number" min={0} max={999} value={d.ordre} onChange={(e) => saisir({ ordre: e.target.value })} /></label>
            </div>
            <label className="champ">Titre<input value={d.titre} onChange={(e) => saisir({ titre: e.target.value })} minLength={2} maxLength={120} placeholder="Enregistrer une vente à la caisse" required /></label>
            <label className="champ">Description (ce que montre ce contenu)<textarea value={d.description || ""} onChange={(e) => saisir({ description: e.target.value })} maxLength={1000} style={{ minHeight: 64 }} /></label>
            {!d.id && d.type !== "texte" && (
              <label className="champ">Fichier ({arbre.extensions[d.type].map((x) => `.${x}`).join(", ")} · {arbre.tailles_max_mo[d.type]} Mo au plus)
                <input ref={fichier} type="file" accept={arbre.extensions[d.type].map((x) => `.${x}`).join(",")} style={{ height: "auto", padding: 10 }} required />
              </label>
            )}
            {d.type === "texte" && <label className="champ">Texte du contenu<textarea value={d.texte || ""} onChange={(e) => saisir({ texte: e.target.value })} maxLength={60000} style={{ minHeight: 180 }} required /></label>}
            {(d.type === "video" || d.type === "audio") && <label className="champ">Transcription ou notes (ce qui est dit : aide l'IA à comprendre la {d.type === "video" ? "vidéo" : "bande son"})<textarea value={d.transcription || ""} onChange={(e) => saisir({ transcription: e.target.value })} maxLength={60000} /></label>}
            <label style={{ display: "flex", gap: 10, alignItems: "center" }}><input type="checkbox" style={{ width: 18, height: 18, padding: 0 }} checked={!!d.publie} onChange={(e) => saisir({ publie: e.target.checked })} />Publié (visible des apprenants)</label>
            {attente ? <Attente texte={envoi ? `Patientez… dépôt en cours (${envoi} %)` : "Patientez…"} /> : <div className="actions"><Bouton nom={d.id ? "enregistrer" : "deposer"} variante="primaire" type="submit">{d.id ? "Enregistrer" : "Déposer"}</Bouton><Bouton nom="fermer" onClick={() => setFenetre(null)}>Annuler</Bouton></div>}
          </form>
        </Modale>
      )}
      {fenetre?.genre === "explications" && (
        <Modale large titre="Explication et points d'attention" fermer={() => setFenetre(null)}>
          <form onSubmit={enregistrerExplications} style={{ display: "grid", gap: 12 }}>
            <label className="champ">Explication d'ensemble du tiroir<textarea value={d.resume} onChange={(e) => saisir({ resume: e.target.value })} maxLength={3000} style={{ minHeight: 150 }} /></label>
            <label className="champ">Points d'attention à retenir (un par ligne, 12 au plus)<textarea value={d.points} onChange={(e) => saisir({ points: e.target.value })} style={{ minHeight: 150 }} /></label>
            <label style={{ display: "flex", gap: 10, alignItems: "center" }}><input type="checkbox" style={{ width: 18, height: 18, padding: 0 }} checked={!!d.publie} onChange={(e) => saisir({ publie: e.target.checked })} />Publier aux apprenants (avec les explications de chaque contenu)</label>
            {attente ? <Attente /> : <div className="actions"><Bouton nom="enregistrer" variante="primaire" type="submit">Enregistrer</Bouton><Bouton nom="fermer" onClick={() => setFenetre(null)}>Annuler</Bouton></div>}
          </form>
        </Modale>
      )}
      {fenetre?.genre === "question" && (
        <Modale large titre={d.id ? "Relire la question" : "Écrire une question"} fermer={() => setFenetre(null)}>
          <form onSubmit={enregistrerQuestion} style={{ display: "grid", gap: 12 }}>
            <label className="champ">Énoncé<textarea value={d.enonce} onChange={(e) => saisir({ enonce: e.target.value })} minLength={5} maxLength={500} style={{ minHeight: 70 }} required /></label>
            <div className="champ" style={{ display: "grid", gap: 8, fontSize: ".8rem", color: "var(--doux)", fontWeight: 600 }}>Choix (cochez la bonne réponse ; 2 à 6 choix)
              {d.choix.map((c, i) => (
                <span key={i} style={{ display: "flex", gap: 10, alignItems: "center" }}>
                  <input type="radio" name="bonne" style={{ width: 18, height: 18, padding: 0, flex: "0 0 auto" }} checked={Number(d.bonne) === i} onChange={() => saisir({ bonne: i })} aria-label={`Le choix ${i + 1} est la bonne réponse`} />
                  <input style={{ flex: 1 }} value={c} maxLength={300} placeholder={`Choix ${i + 1}`} onChange={(e) => saisir({ choix: d.choix.map((x, j) => (j === i ? e.target.value : x)) })} />
                </span>
              ))}
              {d.choix.length < 6 && <span><Bouton nom="ajouter" onClick={() => saisir({ choix: [...d.choix, ""] })}>Ajouter un choix</Bouton></span>}
            </div>
            <label className="champ">Explication (montrée dans le corrigé)<textarea value={d.explication || ""} onChange={(e) => saisir({ explication: e.target.value })} maxLength={1000} style={{ minHeight: 70 }} /></label>
            <label className="champ">Contenu à revoir si la réponse est fausse
              <select value={d.contenu_id || ""} onChange={(e) => saisir({ contenu_id: e.target.value })}><option value="">Aucun</option>{(detail?.contenus || []).map((c) => <option key={c.id} value={c.id}>{c.titre}</option>)}</select>
            </label>
            <label style={{ display: "flex", gap: 10, alignItems: "center" }}><input type="checkbox" style={{ width: 18, height: 18, padding: 0 }} checked={!!d.publiee} onChange={(e) => saisir({ publiee: e.target.checked })} />Publiée (posée aux apprenants)</label>
            {attente ? <Attente /> : <div className="actions"><Bouton nom="enregistrer" variante="primaire" type="submit">Enregistrer</Bouton><Bouton nom="fermer" onClick={() => setFenetre(null)}>Annuler</Bouton></div>}
          </form>
        </Modale>
      )}
      {fenetre?.genre === "apprenant" && (
        <Modale large titre={d.nom} fermer={() => setFenetre(null)}>
          <form onSubmit={enregistrerFiche} style={{ display: "grid", gap: 12 }}>
            <div className="compte-ligne"><div><b>WhatsApp</b><small>{d.whatsapp || "—"}</small></div>
              <span className={`badge ${d.whatsapp_verifie ? "e-fini" : "e-non"}`}><Pico nom={d.whatsapp_verifie ? "valide" : "attente"} taille={12} />{d.whatsapp_verifie ? "Vérifié (code reçu)" : "Non vérifié"}</span></div>
            <div className="compte-ligne"><div><b>Secteur · logiciels</b><small>{d.secteur || "—"} (déclaré) · veut apprendre : {d.a_apprendre.join(", ") || "—"} · utilise : {d.utilises.join(", ") || "—"}</small></div></div>
            <div className="compte-ligne"><div><b>Parcours</b><small>Inscrit le {dateHeure(d.inscrit_le)} · {d.ouverts} contenu(s) consulté(s), {d.termines} terminé(s) · {d.evaluations} évaluation(s){d.moyenne !== null ? `, moyenne ${d.moyenne} %` : ""}{d.corrige_vu_avant > 0 ? ` · ${d.corrige_vu_avant} passée(s) après lecture du corrigé` : ""}</small></div></div>
            <h3><Pico nom="client" /> Client / Tenant</h3>
            {!clients ? <Attente texte="Patientez… lecture des clients" /> : (
              <>
                {clients.length > 10 && <input type="search" placeholder="Chercher un client…" value={filtreClient} onChange={(e) => setFiltreClient(e.target.value)} aria-label="Chercher un client" />}
                <label className="champ">Client auquel appartient cet apprenant
                  <select value={d.client_id} onChange={(e) => saisir({ client_id: e.target.value })}>
                    <option value="">Aucun client</option>
                    {clients.filter((c) => c.id === d.client_id || !filtreClient.trim() || (c.nom || "").toLowerCase().includes(filtreClient.trim().toLowerCase())).map((c) => <option key={c.id} value={c.id}>{c.nom} — {c.contrat.libelle}</option>)}
                  </select>
                </label>
                {d.client_id && clients.find((c) => c.id === d.client_id) && (() => { const c = clients.find((x) => x.id === d.client_id); return (
                  <div className="compte-ligne"><div><b>{c.nom}</b><small>{c.contrat.numero ? `Contrat ${c.contrat.numero}` : "Aucun numéro de contrat"}{c.contrat.echeance ? ` · échéance ${new Date(c.contrat.echeance).toLocaleDateString("fr-FR")}` : ""}</small></div><BadgeContrat contrat={c.contrat} /></div>); })()}
              </>
            )}
            <h3><Pico nom="duree" /> Durée de l'accès</h3>
            <div className="grille2">
              <label className="champ">Accès au centre
                <select value={d.limite ? "limite" : "illimite"} onChange={(e) => saisir({ limite: e.target.value === "limite" })}><option value="illimite">Illimité</option><option value="limite">Limité à un nombre de jours</option></select>
              </label>
              {d.limite && <label className="champ">Nombre de jours accordés<input type="number" min={1} max={3650} step={1} inputMode="numeric" value={d.acces_jours} onChange={(e) => saisir({ acces_jours: e.target.value })} required /></label>}
            </div>
            {d.limite && d.acces?.mode === "limite" && (
              <>
                <p className="aide" style={{ margin: 0 }}>Aujourd'hui : {d.acces.expire ? "accès expiré" : `${d.acces.jours_restants} jour(s) restant(s)`}, fin le {dateHeure(d.acces.fin)}. Changer le nombre de jours repart d'aujourd'hui.</p>
                <label style={{ display: "flex", gap: 10, alignItems: "center" }}><input type="checkbox" style={{ width: 18, height: 18, padding: 0 }} checked={!!d.renouveler} onChange={(e) => saisir({ renouveler: e.target.checked })} />Renouveler : repartir d'aujourd'hui pour la même durée</label>
              </>
            )}
            <h3><Pico nom="cadenas" /> Décision d'accès</h3>
            <label className="champ">Accès aux salles
              <select value={d.acces_decision || "auto"} onChange={(e) => saisir({ acces_decision: e.target.value })}>{Object.entries(DECISIONS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>
            </label>
            {d.blocage?.bloque && <p className="alerte-texte" style={{ margin: 0 }}><Pico nom="alerte" taille={14} /> Aujourd'hui : {d.blocage.message}</p>}
            {attente ? <Attente /> : <div className="actions"><Bouton nom="enregistrer" variante="primaire" type="submit">Enregistrer</Bouton><Bouton nom="fermer" onClick={() => setFenetre(null)}>Fermer</Bouton></div>}
          </form>
        </Modale>
      )}
      {(fenetre?.genre === "parcours" || fenetre?.genre === "acces") && (
        <Modale large titre={`${fenetre.genre === "acces" ? "Accès" : "Parcours"} de ${d.nom}`} fermer={() => setFenetre(null)}>
          <div className="compte-ligne"><div><b>{d.en_ligne ? <><span className="pastille-enligne" />Connecté maintenant</> : "Hors ligne"}</b>
            <small>{d.session ? `Dernière session : ${dateHeure(d.session.debut)} → ${d.en_ligne ? "en cours" : dateHeure(d.session.fin)}` : "Jamais connecté au centre"}{parcours ? ` · temps total ${dureeLisible(parcours.temps_total_s)}` : ""}</small></div>
            <span className={`badge ${d.blocage?.bloque ? "e-alerte" : "e-fini"}`}><Pico nom={d.blocage?.bloque ? "cadenas" : "ok"} taille={12} />{d.blocage?.bloque ? "Bloqué" : "Accès ouvert"}</span></div>
          <div className="compte-ligne"><div><b>Accès</b><small>{d.acces?.mode === "limite" ? `${d.acces.expire ? "Expiré" : `${d.acces.jours_restants} jour(s) restant(s)`} · du ${dateHeure(d.acces.debut)} au ${dateHeure(d.acces.fin)}` : "Illimité"}{d.blocage?.bloque ? ` · ${d.blocage.message}` : ""}</small></div></div>
          {fenetre.genre === "acces" && (
            <form onSubmit={deciderAcces} style={{ display: "grid", gap: 12 }}>
              <div className="grille2">
                <label className="champ">Décision<select value={d.action} onChange={(e) => saisir({ action: e.target.value })}>{ACTIONS_ACCES.map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
                {d.action === "prolonger" && <label className="champ">Jours à ajouter<input type="number" min={1} max={3650} step={1} inputMode="numeric" value={d.jours} onChange={(e) => saisir({ jours: e.target.value })} required /></label>}
                {d.action === "date_limite" && <label className="champ">Dernier jour d'accès (inclus)<input type="date" min={aujourdhui()} value={d.date} onChange={(e) => saisir({ date: e.target.value })} required /></label>}
              </div>
              <label className="champ">Motif (gardé au journal)<input value={d.motif} maxLength={300} placeholder="Promesse de paiement au 15/12" onChange={(e) => saisir({ motif: e.target.value })} /></label>
              {attente ? <Attente /> : <div className="actions boutons-distincts"><Bouton nom={d.action === "revoquer" ? "revoquer" : d.action === "retablir" ? "retablir" : "prolonger"} variante={d.action === "revoquer" ? "danger" : "primaire"} type="submit">Appliquer</Bouton><Bouton nom="fermer" onClick={() => setFenetre(null)}>Fermer</Bouton></div>}
            </form>
          )}
          {!parcours ? <Attente texte="Patientez… lecture du parcours" /> : (
            <>
              {fenetre.genre === "parcours" && (
                <>
                  <h3><Pico nom="enligne" /> Sessions ({parcours.sessions.length})</h3>
                  {parcours.sessions.length === 0 ? <p className="aide" style={{ margin: 0 }}>Aucune session.</p> : (
                    <Cadre lignes={parcours.sessions.length}><table>
                      <thead><tr><th>Début</th><th>Fin</th><th className="nombre">Durée</th></tr></thead>
                      <tbody>{parcours.sessions.map((x, i) => <tr key={i}><td>{dateHeure(x.debut)}</td><td>{x.en_cours ? <span className="ok-texte"><span className="pastille-enligne" />en cours</span> : dateHeure(x.fin)}</td><td className="nombre">{dureeLisible(x.duree_s)}</td></tr>)}</tbody>
                      <tfoot className="totaux"><tr><td>{parcours.sessions.length} session(s)</td><td /><td className="nombre">{dureeLisible(parcours.temps_total_s)}</td></tr></tfoot>
                    </table></Cadre>
                  )}
                  <h3><Pico nom="contenus" /> Contenus consultés ({parcours.contenus.length})</h3>
                  {parcours.contenus.length === 0 ? <p className="aide" style={{ margin: 0 }}>Aucun contenu ouvert.</p> : (
                    <Cadre lignes={parcours.contenus.length}><table>
                      <thead><tr><th>Contenu</th><th>Salle · Tiroir</th><th className="nombre">Avancement</th><th>Dernière lecture</th></tr></thead>
                      <tbody>{parcours.contenus.map((x, i) => <tr key={i}><td className="ref cellule-longue">{x.contenu}</td><td>{x.salle} · {x.tiroir}</td>
                        <td className={`nombre ${x.termine ? "ok-texte" : ""}`}>{x.termine ? "Terminé" : x.avancement === null ? "—" : `${x.avancement} %`}</td><td>{dateHeure(x.vu_le)}</td></tr>)}</tbody>
                    </table></Cadre>
                  )}
                  <h3><Pico nom="evaluation" /> Évaluations ({parcours.evaluations.length})</h3>
                  {parcours.evaluations.length === 0 ? <p className="aide" style={{ margin: 0 }}>Aucune évaluation passée.</p> : (
                    <Cadre lignes={parcours.evaluations.length}><table>
                      <thead><tr><th>Tiroir</th><th>Le</th><th className="nombre">Note</th><th>Résultat</th></tr></thead>
                      <tbody>{parcours.evaluations.map((x, i) => <tr key={i}><td className="ref">{x.tiroir}</td><td>{dateHeure(x.le)}</td><td className="nombre">{x.score} / {x.total} ({x.pourcentage} %)</td>
                        <td><span className={`badge ${x.reussie ? "e-fini" : "e-alerte"}`}><Pico nom={x.reussie ? "valide" : "alerte"} taille={12} />{x.reussie ? "Réussie" : "À retravailler"}</span>{x.corrige_vu_avant && <> <span className="badge e-cours" title="Passée après lecture du corrigé"><Pico nom="reponses" taille={12} />Corrigé lu avant</span></>}</td></tr>)}</tbody>
                    </table></Cadre>
                  )}
                </>
              )}
              <h3><Pico nom="duree" /> Journal des décisions d'accès</h3>
              {parcours.journal.length === 0 ? <p className="aide" style={{ margin: 0 }}>Aucune décision enregistrée.</p> : (
                <Cadre lignes={parcours.journal.length}><table>
                  <thead><tr><th>Le</th><th>Décision</th><th>Fin d'accès</th><th>Motif</th></tr></thead>
                  <tbody>{parcours.journal.map((x, i) => <tr key={i}><td>{dateHeure(x.le)}<br /><small style={{ color: "var(--doux)" }}>{x.par}</small></td><td>{x.libelle}{x.jours ? ` (+${x.jours} j)` : ""}</td>
                    <td>{x.fin_apres || x.fin_avant ? <>{x.fin_avant ? dateHeure(x.fin_avant) : "illimité"} → <b>{x.fin_apres ? dateHeure(x.fin_apres) : "illimité"}</b></> : "—"}</td><td className="cellule-longue">{x.motif || "—"}</td></tr>)}</tbody>
                </table></Cadre>
              )}
              {fenetre.genre === "parcours" && <div className="actions boutons-distincts"><Bouton nom="prolonger" variante="accent" onClick={() => setFenetre((f) => ({ ...f, genre: "acces" }))}>Gérer l'accès</Bouton><Bouton nom="fermer" onClick={() => setFenetre(null)}>Fermer</Bouton></div>}
            </>
          )}
        </Modale>
      )}
      {fenetre?.genre === "pieces" && (() => { const c = arbre.contenus.find((x) => x.id === d.id) || d; return (
        <Modale large titre={`Accompagnement de « ${c.titre} »`} fermer={() => setFenetre(null)}>
          <h3><Pico nom="micro" /> Vocal du formateur (transcrit automatiquement)</h3>
          <div className="compte-ligne"><div><b>Vocal</b><small>{c.vocal?.erreur || "mp3, m4a, ogg, wav · 25 Mo au plus · sa transcription devient celle du contenu (lue par l'IA et Liluvine)"}</small></div><EtatPiece x={c.vocal} /></div>
          <div className="ligne-form" style={{ alignItems: "flex-end" }}>
            <input ref={vocal} type="file" accept=".mp3,.m4a,.ogg,.wav,.aac,.webm" style={{ height: "auto", padding: 10, flex: "1 1 220px" }} aria-label="Fichier du vocal" />
            <div className="actions boutons-distincts"><Bouton nom="deposer" variante="accent" onClick={deposerVocal} disabled={attente}>Déposer le vocal</Bouton>{c.vocal && <Bouton nom="supprimer" variante="danger" onClick={() => retirerPiece("vocal", "le vocal")}>Retirer</Bouton>}</div>
          </div>
          {c.transcription && <p className="aide" style={{ margin: 0, maxHeight: 110, overflow: "auto", whiteSpace: "pre-wrap" }}><b>Transcription :</b> {c.transcription}</p>}
          <h3><Pico nom="voix" /> Lecture par ma voix clonée</h3>
          <div className="compte-ligne"><div><b>Explication audio</b><small>{c.narration?.erreur || (arbre.voix.prete ? `Votre voix « ${arbre.voix.nom} » lit la transcription ; l'apprenant l'écoute dans le lecteur.` : "Aucune voix clonée : onglet « Voix Et Médias IA ».")}</small></div><EtatPiece x={c.narration} /></div>
          <div className="actions boutons-distincts">
            <Bouton nom="voix" variante="primaire" onClick={lancerNarration} disabled={attente || !arbre.voix.prete || !c.transcription || c.narration?.etat === "en_cours"}>{c.narration?.etat === "pret" ? "Relire avec ma voix" : "Faire lire par ma voix"}</Bouton>
            {c.narration && <Bouton nom="supprimer" variante="danger" onClick={() => retirerPiece("narration", "la lecture par la voix clonée")}>Retirer</Bouton>}
          </div>
          <h3><Pico nom="illustration" /> Illustration générée par IA</h3>
          <div className="compte-ligne"><div><b>Illustration</b><small>{c.illustration ? `${c.illustration.genre === "video" ? "Vidéo" : "Image"} ${c.illustration.origine === "story_studio" ? "du Story Studio" : "chargée"} : l'apprenant peut l'afficher à la place du contenu` : "Aucune"}</small></div>
            {c.illustration ? <span className="badge e-fini"><Pico nom="ok" taille={12} />En place</span> : <span className="badge e-non"><Pico nom="attente" taille={12} />Aucune</span>}</div>
          {!story ? <Attente texte="Patientez… lecture du Story Studio" /> : story.length > 0 && (
            <div className="ligne-form" style={{ alignItems: "flex-end" }}>
              <label className="champ" style={{ flex: "1 1 260px" }}>Média du Story Studio<select value={d.asset_id || ""} onChange={(e) => saisir({ asset_id: e.target.value })}><option value="">Choisir…</option>
                {story.map((m) => <option key={m.id} value={m.id}>{m.genre === "video" ? "Vidéo" : "Image"} · {m.titre} · {dateHeure(m.cree_le)}</option>)}</select></label>
              <Bouton nom="illustration" variante="accent" onClick={() => (d.asset_id ? affecterIllustration(d.asset_id) : toast.error("Choisissez un média du Story Studio."))} disabled={attente}>Affecter</Bouton>
            </div>
          )}
          <div className="ligne-form" style={{ alignItems: "flex-end" }}>
            <input ref={fichierIllustration} type="file" accept=".jpg,.jpeg,.png,.webp,.mp4,.webm,.mov" style={{ height: "auto", padding: 10, flex: "1 1 220px" }} aria-label="Fichier d'illustration" />
            <div className="actions boutons-distincts"><Bouton nom="deposer" onClick={() => affecterIllustration("")} disabled={attente}>Charger un fichier</Bouton>{c.illustration && <Bouton nom="supprimer" variante="danger" onClick={() => retirerPiece("illustration", "l'illustration")}>Retirer</Bouton>}</div>
          </div>
          {(c.type === "video" || c.type === "image") && <div className="actions"><Bouton nom="annoter" variante="primaire" onClick={() => { setFenetre(null); setAnnoter(c); }}>Annoter le média (flèches, cadres, numéros)</Bouton></div>}
          <div className="actions"><Bouton nom="fermer" onClick={() => setFenetre(null)}>Fermer</Bouton></div>
        </Modale>); })()}
      {fenetre?.genre === "voix" && (
        <Modale titre="Cloner ma voix" fermer={() => !attente && setFenetre(null)}>
          <form onSubmit={clonerVoix} style={{ display: "grid", gap: 12 }}>
            <label className="champ">Nom de la voix<input value={d.nom} maxLength={60} onChange={(e) => saisir({ nom: e.target.value })} required /></label>
            <label className="champ">Enregistrement de votre voix (1 à 3 minutes, mp3, m4a, wav · 10 Mo au plus)<input ref={echantillon} type="file" accept=".mp3,.m4a,.ogg,.wav,.aac,.webm" style={{ height: "auto", padding: 10 }} required /></label>
            <label style={{ display: "flex", gap: 10, alignItems: "flex-start" }}><input type="checkbox" style={{ width: 18, height: 18, padding: 0, marginTop: 3 }} checked={!!d.accord} onChange={(e) => saisir({ accord: e.target.checked })} />
              Cette voix est la mienne, ou celle d'une personne qui a donné son accord pour qu'elle soit clonée et utilisée par le centre.</label>
            {attente ? <Attente texte="Patientez… clonage en cours" /> : <div className="actions"><Bouton nom="micro" variante="primaire" type="submit" disabled={!d.accord}>Cloner</Bouton><Bouton nom="fermer" onClick={() => setFenetre(null)}>Annuler</Bouton></div>}
          </form>
        </Modale>
      )}
      {fenetre?.genre === "examen" && (
        <Modale titre={d.etat === "propose" ? "Proposition de Liluvine" : d.id ? "Modifier l'examen" : "Programmer un examen"} fermer={() => setFenetre(null)}>
          <form onSubmit={enregistrerExamen} style={{ display: "grid", gap: 12 }}>
            {d.etat === "propose" && d.raison && <p className="carte surface" style={{ margin: 0 }}><Pico nom="liluvine" taille={15} /> {d.raison}</p>}
            <label className="champ">Titre<input value={d.titre || ""} maxLength={120} onChange={(e) => saisir({ titre: e.target.value })} required /></label>
            <label className="champ">Début (heure du Burkina Faso)<input type="datetime-local" value={d.debut} min={dansJours(0, new Date().getUTCHours()).slice(0, 16)} onChange={(e) => saisir({ debut: e.target.value })} required /></label>
            <div className="grille2">
              <label className="champ">Durée<select value={d.duree_min} onChange={(e) => saisir({ duree_min: Number(e.target.value) })}>{DUREES_EXAMEN.map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                {!DUREES_EXAMEN.some((x) => x[0] === Number(d.duree_min)) && <option value={d.duree_min}>{d.duree_min} min</option>}</select></label>
              <label className="champ">Tolérance de retard<select value={d.tolerance_min} onChange={(e) => saisir({ tolerance_min: Number(e.target.value) })}>{TOLERANCES.map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                {!TOLERANCES.some((x) => x[0] === Number(d.tolerance_min)) && <option value={d.tolerance_min}>{d.tolerance_min} min</option>}</select></label>
            </div>
            <p className="aide" style={{ margin: 0 }}>Les apprenants entrent du début jusqu'à {d.tolerance_min} min après ; l'examen se ferme pour tous {DUREES_EXAMEN.find((x) => x[0] === Number(d.duree_min))?.[1] || `${d.duree_min} min`} après le début.</p>
            {attente ? <Attente /> : <div className="actions boutons-distincts"><Bouton nom="valide" variante="primaire" type="submit">{d.etat === "propose" ? "Approuver" : "Enregistrer"}</Bouton><Bouton nom="fermer" onClick={() => setFenetre(null)}>Annuler</Bouton></div>}
          </form>
        </Modale>
      )}
      {fenetre?.genre === "paiements" && (
        <Modale large titre={`Paiements de ${d.nom}`} fermer={() => setFenetre(null)}>
          {!compta ? <Attente texte="Patientez… lecture des paiements" /> : compta.salles.length === 0 ? (
            <><p className="vide" style={{ padding: 0 }}>Aucune salle n'est payante. Rendez une salle payante dans l'onglet « Salles » (bouton crayon), avec son coût.</p>
              <div className="actions"><Bouton nom="fermer" onClick={() => setFenetre(null)}>Fermer</Bouton></div></>
          ) : (
            <>
              {compta.salles.map((x) => (
                <div className="compte-ligne" key={x.id}><div><b>{x.nom}</b><small>Coût {nombre(x.cout)} {x.devise} · payé {nombre(x.paye)} · reste {nombre(x.reste)}</small></div>
                  <span className={`badge ${x.ouvert ? "e-fini" : "e-alerte"}`}><Pico nom={x.ouvert ? "ok" : "cadenas"} taille={12} />{x.ouvert ? "Accès ouvert" : "Accès fermé"}</span></div>
              ))}
              <h3><Pico nom="ajouter" /> Enregistrer un paiement</h3>
              <form onSubmit={enregistrerPaiement} style={{ display: "grid", gap: 12 }}>
                <div className="grille2">
                  <label className="champ">Salle payante<select value={d.salle_id} onChange={(e) => saisir({ salle_id: e.target.value })} required>{compta.salles.map((x) => <option key={x.id} value={x.id}>{x.nom}</option>)}</select></label>
                  <label className="champ">Date du paiement<input type="date" value={d.date} max={aujourdhui()} onChange={(e) => saisir({ date: e.target.value })} required /></label>
                  <label className="champ">Montant ({arbre.devise})<input type="number" min={1} step={1} inputMode="numeric" value={d.montant} onChange={(e) => saisir({ montant: e.target.value })} required /></label>
                  <label className="champ">Moyen de paiement<select value={d.moyen} onChange={(e) => saisir({ moyen: e.target.value })}>{Object.entries(compta.moyens).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
                </div>
                <label className="champ">Référence de la transaction (facultatif : rapprochée du SMS de paiement reçu par SAWALI)<input value={d.reference} maxLength={60} placeholder="PP261130.1234.A12345" onChange={(e) => saisir({ reference: e.target.value })} /></label>
                {attente ? <Attente /> : <div className="actions"><Bouton nom="enregistrer" variante="primaire" type="submit">Enregistrer le paiement</Bouton><Bouton nom="fermer" onClick={() => setFenetre(null)}>Fermer</Bouton></div>}
              </form>
              {compta.paiements.length > 0 && (
                <>
                  <h3><Pico nom="paiement" /> Paiements enregistrés</h3>
                  <Cadre lignes={compta.paiements.length}><table>
                    <thead><tr><th>Date</th><th className="nombre">Montant</th><th>Moyen Et Preuve</th><th>Action</th></tr></thead>
                    <tbody>{compta.paiements.map((x) => (
                      <tr key={x.id}><td>{new Date(x.date).toLocaleDateString("fr-FR")}<br /><small style={{ color: "var(--doux)" }}>{compta.salles.find((y) => y.id === x.salle_id)?.nom || "—"}{x.statut === "attente" ? " · à vérifier" : x.statut === "refuse" ? " · refusé" : ""}</small></td><td className="nombre ok-texte">{nombre(x.montant)}</td>
                        <td className="cellule-longue" style={{ minWidth: 0 }}>{compta.moyens[x.moyen] || x.moyen}{x.reference && <> · <small className="ref">{x.reference}</small></>}<br />
                          {x.preuve === "sms" ? <span className="badge e-fini"><Pico nom="valide" taille={12} />Vérifié par SMS</span> : <span className="badge e-non"><Pico nom="modifier" taille={12} />Déclaré</span>}</td>
                        <td><BoutonIcone nom="supprimer" titre="Supprimer ce paiement" variante="danger" onClick={() => retirerPaiement(x.id)} /></td></tr>))}</tbody>
                    <tfoot className="totaux"><tr><td>{compta.paiements.length} paiement(s)</td><td className="nombre">{nombre(compta.paiements.reduce((n, x) => n + x.montant, 0))}</td><td colSpan={2} /></tr></tfoot>
                  </table></Cadre>
                </>
              )}
            </>
          )}
        </Modale>
      )}
      {apercu && <Lecteur contenu={apercu} fermer={fermerApercu} />}
      {annoter && <EditeurAnnotations contenu={annoter} fermer={() => { fermerAnnotations(); charger().catch(() => {}); }} />}
    </>
  );
}
