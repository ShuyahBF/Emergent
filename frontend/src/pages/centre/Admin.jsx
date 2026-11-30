// Admin.jsx — Lot 504 : administration du centre de formations (super-administrateur SAWALI seul, « pour le moment »).
// Quatre onglets (règle du 27/11/2026 : onglets plutôt qu'une longue page) :
//   1. Salles Et Tiroirs — créer les salles (formations, démonstrations, présentations) puis leurs tiroirs (un logiciel, un site, un produit) ;
//   2. Contenus          — déposer les vidéos, sons, images, PDF et textes d'un tiroir, les ordonner, les publier ;
//   3. Évaluations Et IA — faire analyser le tiroir par l'IA, relire et publier explications, points d'attention et questions, voir les difficultés ;
//   4. Apprenants        — les inscrits et leur parcours.
// Détails et corrections dans une fenêtre modale (règle 20), tableaux triables (règle 19), nombres à droite, totaux sous les quantités (règle 25).
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Navigate } from "react-router-dom";
import { toast } from "sonner";
import { useTri } from "@/lib/tri";
import { API } from "@/lib/api";
import { centreApi, dateHeure, messageErreur } from "./centreApi";
import { BadgeSalle } from "./Accueil";
import { useCentre } from "./CentreCadre";
import Lecteur from "./Lecteur";
import { Attente, Avatar, Bouton, BoutonIcone, Modale, Pico, ThTri } from "./outils";

const VIDE_SALLE = { type: "formation", nom: "", description: "", ordre: 0, publie: false, payant: false, cout: 0 };
const aujourdhui = () => new Date().toISOString().slice(0, 10);
const nombre = (n) => Number(n || 0).toLocaleString("fr-FR");

/** Badge de l'état du contrat d'un client SAWALI (actif, en grâce, expiré, suspendu, sans contrat) : texte + pictogramme. */
function BadgeContrat({ contrat }) {
  const classe = contrat.statut === "actif" ? "e-fini" : contrat.statut === "sans_contrat" ? "e-non" : contrat.statut === "grace" ? "e-cours" : "e-alerte";
  return <span className={`badge ${classe}`}><Pico nom={contrat.statut === "actif" ? "ok" : contrat.statut === "sans_contrat" ? "attente" : "alerte"} taille={12} />{contrat.libelle}</span>;
}
/** Durée d'accès d'un apprenant, en clair. */
const accesLisible = (a) => (a?.mode !== "limite" ? "Illimité" : a.expire ? "Expiré" : `${a.jours_restants} j restant(s)`);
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

  const charger = useCallback(async () => {
    const r = await centreApi.get("/centre/admin/arbre");
    setArbre(r.data);
    setSalleId((s) => (r.data.salles.some((x) => x.id === s) ? s : r.data.salles[0]?.id || ""));
    setTiroirId((t) => (r.data.tiroirs.some((x) => x.id === t) ? t : r.data.tiroirs[0]?.id || ""));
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

  useEffect(() => { if (moi.admin) charger().catch((e) => toast.error(messageErreur(e))); }, [moi.admin, charger]);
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
  const tiroirsSalle = useMemo(() => (arbre?.tiroirs || []).filter((t) => t.salle_id === salleId).map((t) => ({ ...t, nb_contenus: (arbre?.contenus || []).filter((c) => c.tiroir_id === t.id).length })), [arbre, salleId]);
  const contenusTiroir = useMemo(() => (arbre?.contenus || []).filter((c) => c.tiroir_id === tiroirId), [arbre, tiroirId]);
  const lignesSalles = useMemo(() => salles.map((s) => ({ ...s, nb_tiroirs: (arbre?.tiroirs || []).filter((t) => t.salle_id === s.id).length })), [salles, arbre]);
  const triSalles = useTri(lignesSalles, { ordre: (l) => l.ordre, nom: (l) => l.nom, type: (l) => arbre?.types_salle[l.type], tiroirs: (l) => l.nb_tiroirs, cout: (l) => (l.payant ? l.cout : 0), publie: (l) => (l.publie ? "Publié" : "Brouillon") });
  const triTiroirs = useTri(tiroirsSalle, { ordre: (l) => l.ordre, nom: (l) => l.nom, contenus: (l) => l.nb_contenus, publiees: (l) => l.questions_publiees, brouillons: (l) => l.questions_brouillon, publie: (l) => (l.publie ? "Publié" : "Brouillon") });
  const triContenus = useTri(contenusTiroir, { ordre: (l) => l.ordre, titre: (l) => l.titre, type: (l) => arbre?.types_contenu[l.type], taille: (l) => l.taille || 0, publie: (l) => (l.publie ? "Publié" : "Brouillon"), cree: (l) => l.cree_le });
  const difficulteDe = useMemo(() => Object.fromEntries((detail?.difficultes || []).map((x) => [x.question_id, x])), [detail]);
  const triQuestions = useTri(detail?.questions || [], { enonce: (l) => l.enonce, origine: (l) => l.origine, statut: (l) => l.statut, reponses: (l) => difficulteDe[l.id]?.reponses ?? 0, echec: (l) => difficulteDe[l.id]?.taux_echec ?? 0 });
  const triApprenants = useTri(apprenants || [], { nom: (l) => l.nom, secteur: (l) => l.secteur, ouverts: (l) => l.ouverts, termines: (l) => l.termines, evaluations: (l) => l.evaluations, moyenne: (l) => l.moyenne, vu: (l) => l.vu_le, inscrit: (l) => l.inscrit_le, client: (l) => l.client?.nom, acces: (l) => (l.acces?.mode === "limite" ? l.acces.jours_restants : null), paye: (l) => l.paye });

  if (!moi.admin) return <Navigate to="/centre" replace />;
  if (!arbre) return <Attente texte="Patientez… chargement du centre" />;

  const tiroirChoisi = arbre.tiroirs.find((t) => t.id === tiroirId);
  const nomSalle = (id) => salles.find((s) => s.id === id)?.nom || "—";

  // Bouton « Actualiser » : toast « en cours » puis résultat chiffré (règle 17)
  const actualiser = async () => {
    toast("Actualisation du centre en cours…");
    try {
      const a = await charger();
      if (onglet === "evaluations") await chargerDetail(tiroirId);
      if (onglet === "apprenants") await chargerApprenants();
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
  const ouvrir = (genre, donnees) => setFenetre({ genre, donnees: { ...donnees } });
  const saisir = (morceau) => setFenetre((f) => ({ ...f, donnees: { ...f.donnees, ...morceau } }));
  const d = fenetre?.donnees;

  // ---- enregistrements ----
  const enregistrerSalle = (e) => {
    e.preventDefault();
    const corps = { type: d.type, nom: d.nom, description: d.description, ordre: Number(d.ordre) || 0, publie: !!d.publie, payant: !!d.payant, cout: d.payant ? Number(d.cout) || 0 : 0 };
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
    ouvrir("apprenant", { ...a, client_id: a.client?.id || "", limite: a.acces?.mode === "limite", acces_jours: a.acces?.jours || 30, renouveler: false });
    setFiltreClient("");
    if (!clients) { try { setClients((await centreApi.get("/centre/admin/clients")).data.clients); } catch (err) { toast.error(messageErreur(err)); } }
  };
  const enregistrerFiche = (e) => {
    e.preventDefault();
    agir(async () => { await centreApi.put(`/centre/admin/apprenants/${d.id}`, { client_id: d.client_id || null, acces_jours: d.limite ? Number(d.acces_jours) || 0 : null, renouveler: !!d.renouveler }); await chargerApprenants(); },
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

  const ONGLETS = [["salles", "Salles Et Tiroirs", "salle", salles.length], ["contenus", "Contenus", "contenus", arbre.contenus.length],
                   ["evaluations", "Évaluations Et IA", "ia", null], ["apprenants", "Apprenants", "apprenants", apprenants?.length ?? null]];
  // Choix du tiroir (liste déroulante groupée par salle : la liste peut être longue)
  const choixTiroir = (
    <label className="champ" style={{ flex: "1 1 260px", maxWidth: 420 }}>Tiroir
      <select value={tiroirId} onChange={(e) => setTiroirId(e.target.value)}>
        {arbre.tiroirs.length === 0 && <option value="">Aucun tiroir : créez-en un dans « Salles Et Tiroirs »</option>}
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
          {salles.length === 0 ? <p className="vide">Aucune salle. Créez la première avec le bouton orange « + ».</p> : (
            <Cadre lignes={salles.length}><table>
              <thead><tr><ThTri cle="ordre" {...triSalles} nombre>Ordre</ThTri><ThTri cle="nom" {...triSalles}>Salle</ThTri><ThTri cle="type" {...triSalles}>Type</ThTri>
                <ThTri cle="tiroirs" {...triSalles} nombre>Tiroirs</ThTri><ThTri cle="cout" {...triSalles} nombre>Accès</ThTri><ThTri cle="publie" {...triSalles}>État</ThTri><th>Actions</th></tr></thead>
              <tbody>{triSalles.lignes.map((s) => (
                <tr key={s.id} className={`cliquable ${s.id === salleId ? "ligne-selectionnee" : ""}`} aria-selected={s.id === salleId} onClick={() => setSalleId(s.id)}>
                  <td className="nombre">{s.ordre}</td>
                  <td className="ref">{s.image ? <img className="mini-image" src={`${API}/centre/public/salles/${s.id}/image?v=${s.image}`} alt="" /> : <span className="mini-image"><Pico nom="image" taille={14} /></span>} {s.nom}</td>
                  <td><Pico nom={s.type} taille={14} /> {arbre.types_salle[s.type]}</td>
                  <td className="nombre">{s.nb_tiroirs}</td><td className="nombre"><BadgeSalle p={{ payant: s.payant, cout: s.cout, devise: arbre.devise, paye: 0 }} /></td><td><Publie oui={s.publie} /></td>
                  <td><div className="actions" onClick={(e) => e.stopPropagation()}>
                    <BoutonIcone nom="modifier" titre={`Modifier la salle ${s.nom}`} onClick={() => ouvrir("salle", s)} />
                    <BoutonIcone nom="supprimer" titre={`Supprimer la salle ${s.nom}`} variante="danger" onClick={() => supprimer(`la salle « ${s.nom} »`, `/centre/admin/salles/${s.id}`)} />
                  </div></td>
                </tr>))}</tbody>
              <tfoot className="totaux"><tr><td className="nombre">{salles.length}</td><td colSpan={2}>salle(s)</td><td className="nombre">{arbre.tiroirs.length}</td><td colSpan={3} /></tr></tfoot>
            </table></Cadre>
          )}

          {salleId && (
            <>
              <div className="entete-page" style={{ margin: "26px 0 12px" }}><h2 style={{ margin: 0 }}><Pico nom="tiroir" /> Tiroirs De « {nomSalle(salleId)} »</h2>
                <div className="actions"><BoutonIcone nom="ajouter" titre="Créer un tiroir dans cette salle" variante="accent" onClick={() => ouvrir("tiroir", { salle_id: salleId, nom: "", description: "", ordre: tiroirsSalle.length + 1, publie: false })} /></div></div>
              {tiroirsSalle.length === 0 ? <p className="vide">Cette salle n'a pas encore de tiroir : un tiroir porte le nom d'un logiciel, d'un site ou d'un produit (Aizenta, Biolog, e-Kol…).</p> : (
                <Cadre lignes={tiroirsSalle.length}><table>
                  <thead><tr><ThTri cle="ordre" {...triTiroirs} nombre>Ordre</ThTri><ThTri cle="nom" {...triTiroirs}>Tiroir</ThTri><ThTri cle="contenus" {...triTiroirs} nombre>Contenus</ThTri>
                    <ThTri cle="publiees" {...triTiroirs} nombre>Questions publiées</ThTri><ThTri cle="brouillons" {...triTiroirs} nombre>Brouillons</ThTri><ThTri cle="publie" {...triTiroirs}>État</ThTri><th>Actions</th></tr></thead>
                  <tbody>{triTiroirs.lignes.map((t) => (
                    <tr key={t.id}>
                      <td className="nombre">{t.ordre}</td><td className="ref">{t.nom}</td><td className="nombre">{t.nb_contenus}</td>
                      <td className="nombre ok-texte">{t.questions_publiees}</td><td className={`nombre ${t.questions_brouillon ? "alerte-texte" : ""}`}>{t.questions_brouillon}</td><td><Publie oui={t.publie} /></td>
                      <td><div className="actions">
                        <BoutonIcone nom="contenus" titre={`Contenus du tiroir ${t.nom}`} variante="bleu" onClick={() => { setTiroirId(t.id); setOnglet("contenus"); }} />
                        <BoutonIcone nom="ia" titre={`Évaluation et IA du tiroir ${t.nom}`} variante="violet" onClick={() => { setTiroirId(t.id); setOnglet("evaluations"); }} />
                        <BoutonIcone nom="modifier" titre={`Modifier le tiroir ${t.nom}`} onClick={() => ouvrir("tiroir", t)} />
                        <BoutonIcone nom="supprimer" titre={`Supprimer le tiroir ${t.nom}`} variante="danger" onClick={() => supprimer(`le tiroir « ${t.nom} »`, `/centre/admin/tiroirs/${t.id}`)} />
                      </div></td>
                    </tr>))}</tbody>
                  <tfoot className="totaux"><tr><td className="nombre">{tiroirsSalle.length}</td><td>tiroir(s)</td><td className="nombre">{tiroirsSalle.reduce((n, t) => n + t.nb_contenus, 0)}</td>
                    <td className="nombre">{tiroirsSalle.reduce((n, t) => n + t.questions_publiees, 0)}</td><td className="nombre">{tiroirsSalle.reduce((n, t) => n + t.questions_brouillon, 0)}</td><td colSpan={2} /></tr></tfoot>
                </table></Cadre>
              )}
            </>
          )}
        </>
      )}

      {/* ================================================= 2. CONTENUS ================================================= */}
      {onglet === "contenus" && (
        <>
          <div className="ligne-form" style={{ alignItems: "flex-end" }}>
            {choixTiroir}
            {tiroirChoisi && <BoutonIcone nom="deposer" titre="Déposer un contenu dans ce tiroir" variante="accent" onClick={() => ouvrir("contenu", { type: "video", titre: "", description: "", texte: "", transcription: "", ordre: contenusTiroir.length + 1, publie: true })} />}
          </div>
          {!tiroirChoisi ? null : contenusTiroir.length === 0 ? <p className="vide">Ce tiroir est vide. Déposez une vidéo, un son, une image, un PDF ou un texte avec le bouton orange.</p> : (
            <Cadre lignes={contenusTiroir.length}><table>
              <thead><tr><ThTri cle="ordre" {...triContenus} nombre>Ordre</ThTri><ThTri cle="titre" {...triContenus}>Contenu</ThTri><ThTri cle="type" {...triContenus}>Type</ThTri>
                <ThTri cle="taille" {...triContenus} nombre>Taille</ThTri><ThTri cle="cree" {...triContenus}>Déposé le</ThTri><ThTri cle="publie" {...triContenus}>État</ThTri><th>Actions</th></tr></thead>
              <tbody>{triContenus.lignes.map((c) => (
                <tr key={c.id}>
                  <td className="nombre">{c.ordre}</td><td className="ref cellule-longue">{c.titre}</td><td><Pico nom={c.type} taille={14} /> {arbre.types_contenu[c.type]}</td>
                  <td className="nombre">{tailleLisible(c.taille)}</td><td>{dateHeure(c.cree_le)}</td><td><Publie oui={c.publie} /></td>
                  <td><div className="actions">
                    <BoutonIcone nom="lire" titre={`Aperçu de « ${c.titre} » (comme un apprenant)`} variante="vert" onClick={() => setApercu(c)} />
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
      {onglet === "apprenants" && (!apprenants ? <Attente /> : apprenants.length === 0 ? <p className="vide">Aucun inscrit pour le moment. Adresse à communiquer : <b>{window.location.origin}/centre</b></p> : (
        <Cadre lignes={apprenants.length}><table>
          <thead><tr><ThTri cle="nom" {...triApprenants}>Apprenant</ThTri><ThTri cle="client" {...triApprenants}>Client</ThTri><ThTri cle="acces" {...triApprenants} nombre>Accès</ThTri>
            <ThTri cle="paye" {...triApprenants} nombre>Payé ({arbre.devise})</ThTri><ThTri cle="ouverts" {...triApprenants} nombre>Consultés</ThTri>
            <ThTri cle="termines" {...triApprenants} nombre>Terminés</ThTri><ThTri cle="evaluations" {...triApprenants} nombre>Évaluations</ThTri><ThTri cle="moyenne" {...triApprenants} nombre>Moyenne</ThTri>
            <ThTri cle="vu" {...triApprenants}>Dernière visite</ThTri><th>Actions</th></tr></thead>
          <tbody>{triApprenants.lignes.map((a) => (
            <tr key={a.id}>
              <td><span style={{ display: "inline-flex", gap: 10, alignItems: "center" }}><Avatar id={a.avatar} taille={30} /><span><b className="ref">{a.nom}</b><br /><small style={{ color: "var(--doux)" }}>{a.email}</small></span></span></td>
              <td>{a.client ? <><b>{a.client.nom}</b><br /><BadgeContrat contrat={a.client.contrat} /></> : a.client_renseigne ? <span className="badge e-non"><Pico nom="attente" taille={12} />Aucun client</span> : <span className="badge e-brouillon"><Pico nom="alerte" taille={12} />Nouveau : à renseigner</span>}</td>
              <td className={`nombre ${a.acces?.expire ? "alerte-texte" : ""}`}>{accesLisible(a.acces)}</td><td className="nombre ok-texte">{nombre(a.paye)}</td><td className="nombre">{a.ouverts}</td><td className="nombre ok-texte">{a.termines}</td><td className="nombre">{a.evaluations}</td>
              <td className={`nombre ${a.moyenne !== null && a.moyenne < 70 ? "alerte-texte" : "ok-texte"}`}>{a.moyenne === null ? "—" : `${a.moyenne} %`}</td>
              <td>{dateHeure(a.vu_le)}</td>
              <td><div className="actions">
                <BoutonIcone nom="client" titre={`Fiche de ${a.nom} : client et durée d'accès`} variante="bleu" onClick={() => ouvrirFiche(a)} />
                <BoutonIcone nom="paiement" titre={`Paiements de ${a.nom} (salles payantes)`} variante="vert" onClick={() => ouvrirPaiements(a)} />
              </div></td>
            </tr>))}</tbody>
          <tfoot className="totaux"><tr><td>{triApprenants.lignes.length} apprenant(s)</td><td colSpan={2} /><td className="nombre">{nombre(apprenants.reduce((n, a) => n + a.paye, 0))}</td><td className="nombre">{apprenants.reduce((n, a) => n + a.ouverts, 0)}</td>
            <td className="nombre">{apprenants.reduce((n, a) => n + a.termines, 0)}</td><td className="nombre">{apprenants.reduce((n, a) => n + a.evaluations, 0)}</td><td colSpan={3} /></tr></tfoot>
        </table></Cadre>
      ))}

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
            {attente ? <Attente /> : <div className="actions"><Bouton nom="enregistrer" variante="primaire" type="submit">Enregistrer</Bouton><Bouton nom="fermer" onClick={() => setFenetre(null)}>Fermer</Bouton></div>}
          </form>
        </Modale>
      )}
      {fenetre?.genre === "paiements" && (
        <Modale large titre={`Paiements de ${d.nom}`} fermer={() => setFenetre(null)}>
          {!compta ? <Attente texte="Patientez… lecture des paiements" /> : compta.salles.length === 0 ? (
            <><p className="vide" style={{ padding: 0 }}>Aucune salle n'est payante. Rendez une salle payante dans « Salles Et Tiroirs » (bouton crayon), avec son coût.</p>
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
                      <tr key={x.id}><td>{new Date(x.date).toLocaleDateString("fr-FR")}<br /><small style={{ color: "var(--doux)" }}>{compta.salles.find((y) => y.id === x.salle_id)?.nom || "—"}</small></td><td className="nombre ok-texte">{nombre(x.montant)}</td>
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
    </>
  );
}
