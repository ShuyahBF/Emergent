/*
  Lot 570 — « Configurateur de coûts » de SAWALI : scénarios de devis PAR CLIENT (porté d'ALBARKA, lots 124 à 134).
  Ce que fait la page :
    - liste déroulante « Client » (ou « SAWALI (interne) »), puis liste déroulante de ses ENSEMBLES de scénarios ;
    - « Nouvel Ensemble » crée toujours 3 scénarios vides (A, B, C), en brouillon ;
    - « Valider Scénarios » enregistre l'ensemble pour de bon et le numérote : 2026SCNR-SAWALI2S-001A / B / C.
      Un ensemble validé ne se modifie plus (lecture seule) ;
    - chaque scénario : catégorie, intitulé, quantité, prix de revient, coût.  Coût = Prix de revient × (1 + marge / 100) ;
    - copie d'un scénario vers un autre, catégories, impression, 4e onglet « Graphiques ».
  Accès : barre latérale → « Configurateur de coûts », pour l'administrateur et le superviseur. Le client choisi est le
  DESTINATAIRE du devis (même liste que « Client concerné » des Suivis). Le superviseur ne voit que les ensembles émis par
  SA société (le serveur y veille) ; le numéro porte le code de la société émettrice.
  `parametrage` = saisie complète (c'est ce qu'ouvre le menu) ; sans lui, simple consultation du prix total.
  API : /admin/configurateur-couts (backend/routes/configurateur_couts.py). Calculs : lib/configurateurCouts.js.
*/
import React, { useEffect, useMemo, useRef, useState } from "react";
import { Calculator, Pencil, Percent, Plus, Printer, RotateCcw, Save, Trash2, Hash, Tag, FileText, Coins, CalendarClock, Users, Building2, Files, Tags, Check, X, Copy, BarChart3, FolderPlus, BadgeCheck, Lock, Download, Upload } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { apiClient } from "@/lib/api";
// Message d'erreur du serveur (texte de `detail`), sinon le message par défaut
const extractError = (e, defaut) => (typeof e?.response?.data?.detail === "string" ? e.response.data.detail : defaut);
import ConfigurateurGraphiques from "./ConfigurateurGraphiques";
import { BASES, PERIODICITES, facteur, calculer, categories, cout, fr, lettre, nombre } from "@/lib/configurateurCouts";

const LIGNE_VIDE = { categorie: "", intitule: "", quantite: "1", prix_revient: "", periodicite: "unique", base: "fixe" };
const champ = "w-full rounded-md border border-slate-300 bg-white pl-9 pr-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-[#1E90FF] focus:border-[#1E90FF] disabled:bg-slate-100 disabled:text-slate-500";

/** Un champ de la fenêtre : libellé AU-DESSUS, pictogramme dans le champ, astérisque si obligatoire, aide dessous (règle 16). */
function Champ({ libelle, icone: Icone, obligatoire, aide, children }) {
  return (
    <label className="block">
      <span className="text-xs font-semibold text-slate-700">{libelle}{obligatoire && <span className="text-red-600"> *</span>}</span>
      <span className="relative mt-1 block">
        <Icone className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-[#1E90FF]" aria-hidden="true" />
        {children}
      </span>
      {aide && <span className="mt-1 block text-xs text-muted-foreground">{aide}</span>}
    </label>
  );
}

export default function ConfigurateurCouts({ parametrage = false }) {
  const [config, setConfig] = useState(null);          // chiffrage en cours de saisie
  const [modifie, setModifie] = useState(false);       // « Modifié, non enregistré » (règle 15)
  const [erreur, setErreur] = useState("");
  const [occupe, setOccupe] = useState(false);
  const [saisie, setSaisie] = useState(null);          // ligne ouverte dans la fenêtre (création ou modification)
  const [acces, setAcces] = useState("complet");       // « complet » (saisie, Paramètres) ou « consultation » (menu : prix total seulement)
  const [calculServeur, setCalculServeur] = useState(null);   // montants déjà calculés par le serveur (consultation)

  // trois scénarios en onglets, chacun avec son chiffrage et ses coûts
  const [scenario, setScenario] = useState(1);         // onglet ouvert (1 à 3)
  const [onglets, setOnglets] = useState([]);          // [{ numero, nom }] donnés par le serveur
  // 4e onglet « Graphiques » ; `apercus` = coûts affichés de chaque scénario ouvert, pour que le graphe suive
  // tout de suite un réglage pas encore enregistré ; `charge` = scénario auquel appartient le chiffrage affiché
  const [graphiques, setGraphiques] = useState(false);
  const [apercus, setApercus] = useState({});
  const charge = useRef(0);

  // Clients et ensembles : listes déroulantes du haut de page
  const [clients, setClients] = useState([]);          // [{ id, nom, code }] ; le premier est « SAWALI (interne) »
  const [clientId, setClientId] = useState("interne");
  const [ensembles, setEnsembles] = useState(null);    // ensembles du client choisi (null = lecture en cours)
  const [ensembleId, setEnsembleId] = useState("");    // ensemble ouvert
  const [ensemble, setEnsemble] = useState(null);      // { id, statut, numero, client_nom… } de l'ensemble ouvert
  const verrouille = ensemble?.statut === "valide";    // ensemble validé = devis numéroté, lecture seule
  const base = { ensemble: ensembleId };               // paramètre commun à tous les appels d'un ensemble

  // Liste des clients, lue une fois
  useEffect(() => {
    apiClient.get("/admin/configurateur-couts/clients").then(({ data }) => {
      const liste = data.clients || [];
      setClients(liste);
      // Client affiché absent de la liste reçue (ex. « interne » pour un superviseur) : on se place sur le premier
      if (liste.length && !liste.some((c) => c.id === clientId)) setClientId(liste[0].id);
    }).catch((e) => setErreur(extractError(e, "Accès refusé")));
  }, []);

  // Ensembles du client choisi ; le plus récent s'ouvre (ou celui demandé après une création)
  const lireEnsembles = (id, aOuvrir = "") => apiClient.get("/admin/configurateur-couts/ensembles", { params: { client_id: id } })
    .then(({ data }) => { const liste = data.ensembles || []; setEnsembles(liste); setScenario(1); setGraphiques(false); setEssais({}); setApercus({}); setEnsembleId(aOuvrir || liste[0]?.id || ""); if (!liste.length) { setConfig(null); setEnsemble(null); setOnglets([]); } })
    .catch((e) => setErreur(extractError(e, "Accès refusé")));
  useEffect(() => { setEnsembles(null); lireEnsembles(clientId); /* eslint-disable-next-line react-hooks/exhaustive-deps */ }, [clientId]);

  // Lecture du scénario ouvert de l'ensemble ouvert
  const recevoir = (data) => { setEnsemble(data.ensemble || null); setOnglets(data.scenarios || []); if (data.categories) setCats(data.categories); };
  useEffect(() => {
    if (!ensembleId) return;
    apiClient.get("/admin/configurateur-couts", { params: parametrage ? { ...base, scenario } : { ...base, vue: "consultation", scenario } }).then(({ data }) => { charge.current = scenario; setAcces(data.acces || "complet"); setCalculServeur(data.calcul); setConfig(data.configuration); recevoir(data); setModifie(false); depart.current = { mois: data.configuration.mois, agents: data.configuration.agents, clients: data.configuration.clients, pieces: data.configuration.pieces }; }).catch((e) => setErreur(extractError(e, "Accès refusé")));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [parametrage, scenario, ensembleId]);

  // Changer de client ou d'ensemble : on prévient si des changements ne sont pas enregistrés
  const quitter = () => !modifie || window.confirm("Des changements ne sont pas enregistrés. Continuer sans les enregistrer ?");
  const choisirClient = (id) => { if (quitter()) { setModifie(false); setClientId(id); } };
  const choisirEnsemble = (id) => { if (quitter()) { setModifie(false); setScenario(1); setGraphiques(false); setEssais({}); setApercus({}); setEnsembleId(id); } };

  // « Nouvel Ensemble » : le serveur crée 3 scénarios vides (A, B, C) pour le client choisi
  const nouvelEnsemble = async () => {
    if (!quitter()) return;
    setOccupe(true);
    const attente = toast.loading("Création de l'ensemble en cours…");
    try {
      const { data } = await apiClient.post("/admin/configurateur-couts/ensembles", { client_id: clientId });
      setModifie(false);
      await lireEnsembles(clientId, data.ensemble.id);
      toast.success("Nouvel ensemble créé : 3 scénarios vides", { id: attente });
    } catch (e) { toast.error(extractError(e, "Création impossible"), { id: attente }); } finally { setOccupe(false); }
  };

  // « Valider Scénarios » : l'ensemble est numéroté (…-001A, B, C) et ne se modifie plus
  const validerEnsemble = async () => {
    if (!window.confirm("Valider ces 3 scénarios ? L'ensemble reçoit son numéro et ne pourra plus être modifié.")) return;
    setOccupe(true);
    const attente = toast.loading("Validation des scénarios en cours…");
    try {
      const { data } = await apiClient.post(`/admin/configurateur-couts/ensembles/${ensembleId}/valider`);
      setEnsemble(data.ensemble); setOnglets(data.scenarios || []);
      setEnsembles((liste) => (liste || []).map((x) => (x.id === data.ensemble.id ? data.ensemble : x)));
      toast.success(`Scénarios validés : ${data.ensemble.numero}A, B et C`, { id: attente });
    } catch (e) { toast.error(extractError(e, "Validation impossible"), { id: attente }); } finally { setOccupe(false); }
  };

  // Suppression d'un ensemble en brouillon (un ensemble validé ne se supprime jamais)
  const supprimerEnsemble = async () => {
    if (!window.confirm("Supprimer cet ensemble en brouillon et ses 3 scénarios ?")) return;
    setOccupe(true);
    const attente = toast.loading("Suppression de l'ensemble en cours…");
    try {
      await apiClient.delete(`/admin/configurateur-couts/ensembles/${ensembleId}`);
      setModifie(false);
      await lireEnsembles(clientId);
      toast.success("Ensemble supprimé", { id: attente });
    } catch (e) { toast.error(extractError(e, "Suppression impossible"), { id: attente }); } finally { setOccupe(false); }
  };

  // Changer d'onglet : en saisie, on prévient si des changements ne sont pas enregistrés (ils seraient perdus)
  const ouvrirScenario = (numero) => {
    if (numero === scenario) { setGraphiques(false); return; }
    if (modifie && !window.confirm("Des changements ne sont pas enregistrés. Changer de scénario sans les enregistrer ?")) return;
    setGraphiques(false);
    setScenario(numero);
  };

  // Tout est recalculé à l'écran à chaque changement (marge, mois, lignes)
  // En consultation, la page n'a pas le prix de revient : elle affiche les montants calculés par le serveur
  const complet = acces === "complet";
  const editable = complet && !verrouille;             // la saisie s'arrête dès que l'ensemble est validé
  const calcul = useMemo(() => (complet ? calculer(config) : calculServeur), [config, complet, calculServeur]);

  // CATÉGORIES (liste commune à tous les ensembles) : créer, renommer, supprimer.
  const [cats, setCats] = useState([]);                // [{ nom, lignes }] : lignes = nombre de lignes enregistrées qui la portent
  const [gestionCats, setGestionCats] = useState(false);   // fenêtre « Catégories » ouverte
  const [nouvelleCat, setNouvelleCat] = useState("");
  const [renommage, setRenommage] = useState(null);    // { ancien, nom } : catégorie en cours de renommage
  // Liste proposée dans la fenêtre d'une ligne : catégories gérées + celles des lignes pas encore enregistrées
  const suggestions = useMemo(() => [...new Set([...cats.map((c) => c.nom), ...categories(config?.lignes)])]
    .sort((a, b) => a.localeCompare(b, "fr", { sensitivity: "base" })), [cats, config]);
  const actionCategorie = async (appel, enCours, fait) => {
    setOccupe(true);
    const attente = toast.loading(enCours);
    try { const { data } = await appel(); setCats(data.categories || []); toast.success(fait, { id: attente }); return true; }
    catch (e) { toast.error(extractError(e, "Opération impossible"), { id: attente }); return false; }
    finally { setOccupe(false); }
  };
  const creerCategorie = async () => {
    const nom = nouvelleCat.trim();
    if (!nom) { toast.error("Saisissez le nom de la catégorie"); return; }
    if (await actionCategorie(() => apiClient.post("/admin/configurateur-couts/categories", { nom }, { params: { societe: ensemble?.societe_id } }), "Ajout de la catégorie en cours…", "Catégorie ajoutée")) setNouvelleCat("");
  };
  const renommerCategorie = async () => {
    const { ancien } = renommage; const nom = renommage.nom.trim();
    if (!nom) { toast.error("Saisissez le nouveau nom"); return; }
    if (nom === ancien) { setRenommage(null); return; }
    if (await actionCategorie(() => apiClient.put("/admin/configurateur-couts/categories", { ancien, nom }, { params: { societe: ensemble?.societe_id } }), "Renommage de la catégorie en cours…", "Catégorie renommée dans les ensembles en brouillon")) {
      // Les lignes affichées suivent aussi (le serveur a déjà renommé celles des 3 scénarios enregistrés)
      setConfig((c) => ({ ...c, lignes: c.lignes.map((l) => (String(l.categorie).trim().toLowerCase() === ancien.trim().toLowerCase() ? { ...l, categorie: nom } : l)) }));
      setRenommage(null);
    }
  };
  const supprimerCategorie = async (c) => {
    if (!window.confirm(`Supprimer la catégorie « ${c.nom} » ?`)) return;
    await actionCategorie(() => apiClient.delete("/admin/configurateur-couts/categories", { params: { nom: c.nom, societe: ensemble?.societe_id } }), "Suppression de la catégorie en cours…", "Catégorie supprimée");
  };

  const changer = (cle, valeur) => { setConfig((c) => ({ ...c, [cle]: valeur })); setModifie(true); };

  // CONSULTATION (depuis le menu) : durée, agents et pièces se règlent pour voir l'impact
  // sur les coûts. C'est une simulation : le serveur recalcule (il est seul à connaître les prix), rien n'est enregistré.
  // chaque scénario garde ses valeurs essayées tant que la page reste ouverte (puis « Enregistrer »).
  const [essais, setEssais] = useState({});            // { numéro de scénario: valeurs essayées } ; absent = valeurs enregistrées
  const essai = essais[scenario] || null;
  const setEssai = (valeur) => setEssais((tous) => ({ ...tous, [scenario]: typeof valeur === "function" ? valeur(tous[scenario] || null) : valeur }));
  const depart = useRef(null);                         // valeurs enregistrées, pour « Valeurs de départ »
  const parametresEssai = (v) => ({ ...base, vue: "consultation", scenario, agents: Math.round(nombre(v.agents)), clients: Math.round(nombre(v.clients)), pieces: Math.round(nombre(v.pieces)), mois: Math.round(nombre(v.mois)) });
  const essaiValide = (v) => nombre(v.agents) >= 1 && nombre(v.agents) <= 1000 && nombre(v.clients) >= 0 && nombre(v.clients) <= 1000000 && nombre(v.pieces) >= 0 && nombre(v.pieces) <= 10000000 && nombre(v.mois) >= 1 && nombre(v.mois) <= 120;
  useEffect(() => {
    if (!essai || !essaiValide(essai)) return undefined;
    // Attente courte : un seul appel quand la saisie s'arrête, pas un par touche
    const minuteur = setTimeout(() => {
      apiClient.get("/admin/configurateur-couts", { params: parametresEssai(essai) })
        .then(({ data }) => setCalculServeur(data.calcul)).catch((e) => toast.error(extractError(e, "Calcul impossible")));
    }, 350);
    return () => clearTimeout(minuteur);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [essai, scenario, ensembleId]);
  // depuis la consultation, on ENREGISTRE ses réglages pour ce scénario : durée, agents,
  // clients, pièces. Jamais « en silence » : bouton « Enregistrer » et mention « Modifié, non enregistré » (règle 15).
  const enregistrerEssai = async () => {
    if (!essai || !essaiValide(essai)) return;
    setOccupe(true);
    const attente = toast.loading("Enregistrement des réglages en cours…");
    try {
      const v = parametresEssai(essai);
      const { data } = await apiClient.put("/admin/configurateur-couts/hypotheses", { mois: v.mois, agents: v.agents, clients: v.clients, pieces: v.pieces }, { params: { ...base, scenario } });
      setCalculServeur(data.calcul); setConfig(data.configuration);
      depart.current = { mois: data.configuration.mois, agents: data.configuration.agents, clients: data.configuration.clients, pieces: data.configuration.pieces };
      setEssai(null);
      toast.success("Réglages enregistrés pour ce scénario", { id: attente });
    } catch (e) { toast.error(extractError(e, "Enregistrement impossible"), { id: attente }); } finally { setOccupe(false); }
  };
  const essayer = (cle, valeur) => setEssai((v) => ({ ...(v || depart.current), [cle]: valeur }));

  // à chaque recalcul, l'aperçu du scénario OUVERT est noté ; le graphe ne s'en sert que pour un scénario
  // modifié et pas encore enregistré (sinon il prend les coûts enregistrés, relevés sur le serveur)
  useEffect(() => {
    if (!calcul || !config || charge.current !== scenario) return;
    setApercus((tous) => ({ ...tous, [scenario]: { nom: config.nom, mois: calcul.mois, initial: calcul.global.initial, mensuel: calcul.global.mensuel } }));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [calcul, scenario]);
  const apercusEnCours = useMemo(() => Object.fromEntries(Object.entries(apercus).filter(([n]) => (parametrage ? modifie && Number(n) === scenario : !!essais[n]))),
    [apercus, parametrage, modifie, scenario, essais]);

  // Enregistrement : les nombres saisis en texte sont convertis, puis le serveur renvoie le chiffrage tel qu'il l'a gardé
  const enregistrer = async () => {
    setOccupe(true);
    const attente = toast.loading("Enregistrement du chiffrage en cours…");
    try {
      const { data } = await apiClient.put("/admin/configurateur-couts", {
        titre: config.titre, nom: (config.nom || "").trim(), agents: Math.max(1, Math.round(nombre(config.agents))), clients: Math.max(0, Math.round(nombre(config.clients))), pieces: Math.max(0, Math.round(nombre(config.pieces))), marge: nombre(config.marge), mois: Math.max(1, Math.round(nombre(config.mois))),
        lignes: config.lignes.map((l) => ({ ...l, quantite: nombre(l.quantite), prix_revient: nombre(l.prix_revient) })),
      }, { params: { ...base, scenario } });
      setConfig(data.configuration); recevoir(data); setModifie(false);
      toast.success("Chiffrage enregistré", { id: attente });
    } catch (e) { toast.error(extractError(e, "Enregistrement impossible"), { id: attente }); } finally { setOccupe(false); }
  };

  const reinitialiser = async () => {
    if (!window.confirm("Vider ce scénario ? Ses lignes, sa marge et ses hypothèses seront effacées ; les deux autres scénarios ne changent pas.")) return;
    setOccupe(true);
    const attente = toast.loading("Vidage du scénario en cours…");
    try {
      const { data } = await apiClient.post("/admin/configurateur-couts/reinitialiser", null, { params: { ...base, scenario } });
      setConfig(data.configuration); recevoir(data); setModifie(false);
      toast.success("Scénario vidé", { id: attente });
    } catch (e) { toast.error(extractError(e, "Opération impossible"), { id: attente }); } finally { setOccupe(false); }
  };

  // copie du scénario OUVERT (tel qu'enregistré) vers un autre : la destination est remplacée mais garde son nom
  const copierVers = async (cible) => {
    const nomDe = (n) => (onglets.find((o) => o.numero === n) || {}).nom || `Scénario ${lettre(n)}`;
    if (!window.confirm(`Copier « ${nomDe(scenario)} » vers « ${nomDe(cible)} » ? La marge, les hypothèses et les lignes de « ${nomDe(cible)} » seront remplacées ; son nom est conservé.`)) return;
    setOccupe(true);
    const attente = toast.loading("Copie du scénario en cours…");
    try {
      const { data } = await apiClient.post("/admin/configurateur-couts/copier", null, { params: { ...base, source: scenario, cible } });
      setOnglets(data.scenarios || []); setCats(data.categories || []);
      toast.success(`« ${nomDe(scenario)} » copié vers « ${nomDe(cible)} »`, { id: attente });
    } catch (e) { toast.error(extractError(e, "Copie impossible"), { id: attente }); } finally { setOccupe(false); }
  };

  // Lot 574 — Export : le serveur fournit le fichier (catégories, éléments et coûts des 3 scénarios de l'ensemble ouvert),
  // le navigateur le télécharge. Le même fichier se réimporte ici ou sur ALBARKA.
  const exporter = async () => {
    const attente = toast.loading("Export en cours…");
    try {
      const { data } = await apiClient.get("/admin/configurateur-couts/export", { params: base, responseType: "blob" });
      const lien = document.createElement("a");
      lien.href = URL.createObjectURL(new Blob([data], { type: "application/json" }));
      lien.download = `configurateur-couts-sawali-${ensemble?.numero || new Date().toISOString().slice(0, 10)}.json`;
      lien.click();
      URL.revokeObjectURL(lien.href);
      toast.success("Fichier exporté : catégories, éléments et coûts des 3 scénarios", { id: attente });
    } catch (e) { toast.error(extractError(e, "Export impossible"), { id: attente }); }
  };

  // Lot 574 — Import : le fichier choisi est lu puis envoyé au serveur, qui AJOUTE les éléments nouveaux à l'ensemble ouvert.
  // Un élément dont l'intitulé existe déjà dans le scénario est MIS À JOUR : intitulé gardé, autres champs repris du fichier.
  const importer = async (fichier) => {
    if (!fichier) return;
    let contenu;
    try { contenu = JSON.parse(await fichier.text()); } catch { toast.error("Ce fichier n'est pas un export du configurateur"); return; }
    const nb = (contenu.scenarios || []).reduce((n, x) => n + (x.lignes || []).length, 0);
    if (!window.confirm(`Importer « ${fichier.name} » (origine : ${contenu.origine || "inconnue"}, ${nb} ligne(s)) dans cet ensemble ? Les lignes dont l'intitulé existe déjà sont MISES À JOUR (catégorie, quantité, prix de revient… repris du fichier) ; les lignes nouvelles sont ajoutées.`)) return;
    setOccupe(true);
    const attente = toast.loading("Import en cours…");
    try {
      const { data } = await apiClient.post("/admin/configurateur-couts/import", contenu, { params: { ...base, scenario } });
      setCalculServeur(data.calcul); setConfig(data.configuration); recevoir(data); setModifie(false);
      const r = data.import || {};
      toast.success(`Import terminé : ${r.ajoutees || 0} ligne(s) ajoutée(s), ${r.mises_a_jour || 0} mise(s) à jour, ${r.inchangees || 0} inchangée(s), ${r.categories || 0} catégorie(s) nouvelle(s)`, { id: attente });
    } catch (e) { toast.error(extractError(e, "Import impossible"), { id: attente }); } finally { setOccupe(false); }
  };

  // Lot 577 — Import SANS ensemble ouvert (ou sur un devis validé) : un seul geste crée un nouvel ensemble pour le client
  // choisi puis y importe le fichier. Les deux appels se suivent forcément : l'import a besoin de l'ensemble créé.
  const importerNouvel = async (fichier) => {
    if (!fichier || !quitter()) return;
    let contenu;
    try { contenu = JSON.parse(await fichier.text()); } catch { toast.error("Ce fichier n'est pas un export du configurateur"); return; }
    const nb = (contenu.scenarios || []).reduce((n, x) => n + (x.lignes || []).length, 0);
    if (!window.confirm(`Créer un nouvel ensemble et y importer « ${fichier.name} » (origine : ${contenu.origine || "inconnue"}, ${nb} ligne(s)) ?`)) return;
    setOccupe(true);
    const attente = toast.loading("Import en cours…");
    let cree = "";
    try {
      const { data: nouveau } = await apiClient.post("/admin/configurateur-couts/ensembles", { client_id: clientId });
      cree = nouveau.ensemble.id;
      const { data } = await apiClient.post("/admin/configurateur-couts/import", contenu, { params: { ensemble: cree, scenario: 1 } });
      setModifie(false);
      await lireEnsembles(clientId, cree);
      const r = data.import || {};
      toast.success(`Nouvel ensemble créé et import terminé : ${r.ajoutees || 0} ligne(s) ajoutée(s), ${r.categories || 0} catégorie(s) nouvelle(s)`, { id: attente });
    } catch (e) {
      // Fichier refusé après la création : l'ensemble vide créé reste affiché (il se supprime par la corbeille)
      if (cree) await lireEnsembles(clientId, cree).catch(() => {});
      toast.error(extractError(e, "Import impossible"), { id: attente });
    } finally { setOccupe(false); }
  };

  // Impression : la page HTML vient du serveur (donc du chiffrage ENREGISTRÉ) et s'ouvre dans un nouvel onglet
  const imprimer = async (version) => {
    const attente = toast.loading("Préparation de la page à imprimer en cours…");
    try {
      const { data } = await apiClient.get("/admin/configurateur-couts/page", { params: version === "total" && essai && essaiValide(essai) ? { ...parametresEssai(essai), version, vue: undefined } : { ...base, version, scenario }, responseType: "blob" });
      window.open(URL.createObjectURL(new Blob([data], { type: "text/html" })), "_blank");
      toast.success("Page ouverte : bouton « Imprimer » en haut de la page", { id: attente });
    } catch (e) { toast.error(extractError(e, "Page indisponible"), { id: attente }); }
  };

  // Fenêtre unique pour créer ET modifier une ligne
  const validerLigne = () => {
    const l = { ...saisie, categorie: saisie.categorie.trim(), intitule: saisie.intitule.trim() };
    if (!l.categorie || !l.intitule) { toast.error("La catégorie et l'intitulé sont obligatoires"); return; }
    if (nombre(l.quantite) < 0 || nombre(l.prix_revient) < 0) { toast.error("La quantité et le prix de revient ne peuvent pas être négatifs"); return; }
    setConfig((c) => ({ ...c, lignes: l.id ? c.lignes.map((x) => (x.id === l.id ? l : x)) : [...c.lignes, { ...l, id: `n${Date.now()}` }] }));
    setModifie(true); setSaisie(null);
  };
  const supprimer = (l) => {
    if (!window.confirm(`Supprimer la ligne « ${l.intitule} » ?`)) return;
    setConfig((c) => ({ ...c, lignes: c.lignes.filter((x) => x.id !== l.id) })); setModifie(true);
  };

  if (erreur) return <div className="p-6 text-sm text-red-700">{erreur}</div>;

  return (
    <div className="space-y-5" data-testid="configurateur-couts">
      {/* En-tête : titre et actions */}
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold flex items-center gap-2"><Calculator className="w-6 h-6 text-[#0E1F3D]" /> Configurateur de coûts</h1>
          {/* cette mention (titre du chiffrage, formule) n'est affichée qu'en saisie, dans Paramètres */}
          {complet && config && <p className="text-sm text-muted-foreground mt-1 max-w-3xl">{config.titre}. Coût = Prix de revient × (1 + marge / 100) ; total d'une ligne = quantité × coût. Montants en FCFA.</p>}
        </div>
        <div className={graphiques || !config ? "hidden" : "boutons-distincts flex flex-wrap items-center gap-2"}>
          {modifie && <span className="text-xs font-semibold text-orange-700" data-testid="configurateur-modifie">Modifié, non enregistré</span>}
          {/* Saisie et version interne : ensemble en brouillon seulement */}
          {editable && (<>
          <Button size="sm" className="bg-[#0E1F3D] hover:bg-[#16305c] text-white" onClick={() => setSaisie({ ...LIGNE_VIDE })}><Plus className="w-4 h-4 mr-1" /> Nouvelle ligne</Button>
          <Button size="sm" variant="outline" onClick={() => setGestionCats(true)} title="Créer, renommer ou supprimer les catégories" data-testid="configurateur-categories-bouton"><Tags className="w-4 h-4 mr-1" /> Catégories</Button>
          <Button size="sm" variant="outline" disabled={!modifie || occupe} onClick={enregistrer} data-testid="configurateur-enregistrer"><Save className="w-4 h-4 mr-1" /> Enregistrer</Button>
          <Button size="sm" variant="outline" disabled={modifie} title={modifie ? "Enregistrez d'abord : la page imprime le chiffrage enregistré" : "Avec le prix de revient et la marge"} onClick={() => imprimer("interne")}><Printer className="w-4 h-4 mr-1" /> Imprimer</Button>
          </>)}
          {complet && verrouille && <Button size="sm" variant="outline" title="Avec le prix de revient et la marge" onClick={() => imprimer("interne")}><Printer className="w-4 h-4 mr-1" /> Imprimer</Button>}
          <Button size="sm" variant="outline" disabled={modifie} title={modifie ? "Enregistrez d'abord : la page imprime le chiffrage enregistré" : (complet ? "Sans le prix de revient ni la marge" : "Ouvrir la page à imprimer")} onClick={() => imprimer(complet ? "client" : "total")}><Printer className="w-4 h-4 mr-1" /> {complet ? "Imprimer la version client" : "Imprimer"}</Button>
          {/* liste « Copier vers… » : les autres scénarios (A vers B, A vers C, B vers A…) */}
          {editable && onglets.length > 1 && (
          <label className="inline-flex items-center gap-1 rounded-md border border-slate-300 bg-white px-2 h-9 text-sm" title={modifie ? "Enregistrez d'abord : la copie reprend le scénario enregistré" : "Copier ce scénario vers un autre"}>
            <Copy className="w-4 h-4 text-slate-600" />
            <select className="bg-transparent text-sm focus:outline-none disabled:opacity-50" value="" disabled={modifie || occupe} onChange={(e) => { if (e.target.value) copierVers(Number(e.target.value)); }} aria-label="Copier ce scénario vers" data-testid="configurateur-copier">
              <option value="">Copier vers…</option>
              {onglets.filter((o) => o.numero !== scenario).map((o) => <option key={o.numero} value={o.numero}>{o.nom}</option>)}
            </select>
          </label>
          )}
          {/* Pictogrammes : exporter = flèche qui sort (vers le haut), importer = flèche qui entre (vers le bas) */}
          {/* Lot 574 — export (même un devis validé) et import (brouillon seulement) : fichier commun avec ALBARKA */}
          {complet && (
          <Button size="sm" variant="outline" disabled={modifie || occupe} title={modifie ? "Enregistrez d'abord : l'export reprend le chiffrage enregistré" : "Télécharger les catégories, éléments et coûts des 3 scénarios"} onClick={exporter} data-testid="configurateur-exporter"><Upload className="w-4 h-4 mr-1" /> Exporter</Button>
          )}
          {editable && (
          <label className={`inline-flex items-center rounded-md border border-slate-300 bg-white px-3 h-9 text-sm font-medium ${modifie || occupe ? "opacity-50 pointer-events-none" : "cursor-pointer hover:bg-slate-50"}`} title={modifie ? "Enregistrez d'abord vos changements" : "Importer un fichier exporté de SAWALI ou d'ALBARKA : les lignes dont l'intitulé existe déjà sont mises à jour"}>
            <Download className="w-4 h-4 mr-1" /> Importer
            <input type="file" accept="application/json,.json" className="hidden" disabled={modifie || occupe} onChange={(e) => { const f = e.target.files[0]; e.target.value = ""; importer(f); }} data-testid="configurateur-importer" />
          </label>
          )}
          {editable && (
          <Button size="sm" variant="ghost" disabled={occupe} onClick={reinitialiser}><RotateCcw className="w-4 h-4 mr-1" /> Vider le scénario</Button>
          )}
        </div>
      </div>

      {/* Client, ensemble de scénarios, « Nouvel Ensemble » et « Valider Scénarios » */}
      <div className="rounded-xl border border-slate-200 bg-white p-4 border-l-4 border-l-[#1E90FF] flex flex-wrap items-end gap-3" data-testid="configurateur-ensembles">
        <label className="block min-w-[14rem] flex-1">
          <span className="mb-1 flex items-center gap-1 text-xs font-semibold text-slate-700"><Building2 className="h-3.5 w-3.5 text-[#1E90FF]" /> Client (destinataire du devis)</span>
          <select className="w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-[#1E90FF]" value={clientId} onChange={(e) => choisirClient(e.target.value)} data-testid="configurateur-client">
            {clients.map((c) => <option key={c.id} value={c.id}>{c.nom}</option>)}
          </select>
        </label>
        <label className="block min-w-[16rem] flex-1">
          <span className="mb-1 flex items-center gap-1 text-xs font-semibold text-slate-700"><Files className="h-3.5 w-3.5 text-[#1E90FF]" /> Ensemble de scénarios</span>
          <select className="w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-[#1E90FF]" value={ensembleId} disabled={!ensembles?.length} onChange={(e) => choisirEnsemble(e.target.value)} data-testid="configurateur-ensemble">
            {!ensembles?.length && <option value="">{ensembles ? "Aucun ensemble pour ce client" : "Patientez…"}</option>}
            {(ensembles || []).map((x) => <option key={x.id} value={x.id}>{x.numero ? `${x.numero} — validé` : "Brouillon"} · créé le {x.cree_le ? new Date(x.cree_le).toLocaleDateString("fr-FR") : ""}</option>)}
          </select>
        </label>
        <div className="boutons-distincts flex flex-wrap items-center gap-2">
          {parametrage && <Button size="sm" className="bg-[#0E1F3D] hover:bg-[#16305c] text-white" disabled={occupe} onClick={nouvelEnsemble} title="Créer 3 scénarios vides (A, B, C) pour ce client" data-testid="configurateur-nouvel-ensemble"><FolderPlus className="w-4 h-4 mr-1" /> Nouvel Ensemble</Button>}
          {/* Lot 577 — sans ensemble ouvert (ou devis validé) : importer crée un nouvel ensemble et y charge le fichier */}
          {parametrage && (!ensemble || verrouille) && (
          <label className={`inline-flex items-center rounded-md border border-slate-300 bg-white px-3 h-9 text-sm font-medium ${occupe ? "opacity-50 pointer-events-none" : "cursor-pointer hover:bg-slate-50"}`} title="Créer un nouvel ensemble et y importer un fichier exporté de SAWALI ou d'ALBARKA">
            <Download className="w-4 h-4 mr-1" /> Importer
            <input type="file" accept="application/json,.json" className="hidden" disabled={occupe} onChange={(e) => { const f = e.target.files[0]; e.target.value = ""; importerNouvel(f); }} data-testid="configurateur-importer-nouvel" />
          </label>
          )}
          {parametrage && ensemble && !verrouille && <Button size="sm" className="bg-[#1E90FF] hover:bg-[#1877d6] text-white" disabled={occupe || modifie} onClick={validerEnsemble} title={modifie ? "Enregistrez d'abord le scénario en cours" : "Enregistrer et numéroter les 3 scénarios (ils ne seront plus modifiables)"} data-testid="configurateur-valider"><BadgeCheck className="w-4 h-4 mr-1" /> Valider Scénarios</Button>}
          {parametrage && ensemble && !verrouille && <button type="button" className="p-2 rounded hover:bg-red-50 text-red-700 disabled:opacity-40" disabled={occupe} onClick={supprimerEnsemble} title="Supprimer cet ensemble en brouillon" aria-label="Supprimer cet ensemble en brouillon" data-testid="configurateur-supprimer-ensemble"><Trash2 className="w-4 h-4" /></button>}
        </div>
        {ensemble && (
          <p className="basis-full text-xs" data-testid="configurateur-statut">
            {verrouille
              ? <span className="inline-flex items-center gap-1 font-semibold text-[#0E1F3D]"><Lock className="h-3.5 w-3.5" /> Validé sous le numéro {ensemble.numero} (scénarios {ensemble.numero}A, {ensemble.numero}B, {ensemble.numero}C) — lecture seule</span>
              : <span className="text-muted-foreground">Brouillon : les numéros sont attribués par « Valider Scénarios ».</span>}
          </p>
        )}
      </div>

      {/* Aucun ensemble pour ce client : on invite à en créer un */}
      {ensembles && !ensembles.length && (
        <div className="rounded-xl border border-dashed border-slate-300 bg-white p-6 text-center text-sm text-muted-foreground" data-testid="configurateur-vide">
          Aucun ensemble de scénarios pour ce client.{parametrage ? " « Nouvel Ensemble » crée 3 scénarios vides ; « Importer » crée un ensemble à partir d'un fichier exporté (SAWALI ou ALBARKA)." : ""}
        </div>
      )}
      {ensembleId && !config && <div className="p-6 text-sm text-muted-foreground">Patientez…</div>}

      {config && (<>
      {/* onglets des scénarios (3 au plus) : chacun a sa configuration et ses coûts */}
      {onglets.length > 0 && (
        <div className="flex flex-wrap gap-1 border-b border-slate-200" role="tablist" aria-label="Scénarios" data-testid="configurateur-scenarios">
          {onglets.map((o) => (
            <button key={o.numero} type="button" role="tab" aria-selected={!graphiques && o.numero === scenario} onClick={() => ouvrirScenario(o.numero)} data-testid={`scenario-${o.numero}`}
              className={`-mb-px rounded-t-md border px-4 py-2 text-sm font-semibold ${!graphiques && o.numero === scenario ? "border-slate-200 border-b-white bg-white text-[#0E1F3D]" : "border-transparent text-slate-600 hover:bg-slate-50 hover:text-slate-900"}`}>
              {o.nom}{o.numero !== scenario && essais[o.numero] ? " •" : ""}
              {o.numero_devis && <small className="block text-[11px] font-normal opacity-80">{o.numero_devis}</small>}
            </button>
          ))}
          {/* 4e onglet : graphiques des coûts des 3 scénarios de l'ensemble */}
          <button type="button" role="tab" aria-selected={graphiques} onClick={() => setGraphiques(true)} data-testid="onglet-graphiques"
            className={`-mb-px inline-flex items-center gap-1.5 rounded-t-md border px-4 py-2 text-sm font-semibold ${graphiques ? "border-slate-200 border-b-white bg-white text-[#0E1F3D]" : "border-transparent text-slate-600 hover:bg-slate-50 hover:text-slate-900"}`}>
            <BarChart3 className="h-4 w-4" /> Graphiques
          </button>
        </div>
      )}

      {graphiques && <ConfigurateurGraphiques ensemble={ensembleId} numero={ensemble?.numero || ""} apercus={apercusEnCours} />}
      <div className={graphiques ? "hidden" : "space-y-5"}>
      {/* Paramètres du chiffrage — saisie dans Paramètres : tout le bloc, enregistré.
          Consultation (menu) : durée, agents et pièces seulement, en simulation. */}
      {complet ? (
      <div className="rounded-xl border border-slate-200 bg-white p-4 grid gap-4 md:grid-cols-3 lg:grid-cols-6 border-l-4 border-l-[#1E90FF]">
        <Champ libelle="Nom du scénario" icone={Tag} aide="Affiché sur l'onglet">
          <input disabled={verrouille} className={champ} value={config.nom ?? ""} maxLength={40} placeholder={`Scénario ${lettre(scenario)}`} onChange={(e) => changer("nom", e.target.value)} data-testid="configurateur-nom" />
        </Champ>
        <Champ libelle="Marge (%)" icone={Percent} obligatoire aide="Appliquée à toutes les lignes">
          <input disabled={verrouille} className={`${champ} text-right tabular-nums`} inputMode="decimal" value={config.marge} onChange={(e) => changer("marge", e.target.value)} data-testid="configurateur-marge" />
        </Champ>
        <Champ libelle="Durée (mois)" icone={CalendarClock} obligatoire aide="Pour le coût global">
          <input disabled={verrouille} className={`${champ} text-right tabular-nums`} inputMode="numeric" value={config.mois} onChange={(e) => changer("mois", e.target.value)} />
        </Champ>
        <Champ libelle="Agents" icone={Users} obligatoire aide="Hypothèse : lignes « par agent »">
          <input disabled={verrouille} className={`${champ} text-right tabular-nums`} inputMode="numeric" value={config.agents ?? ""} onChange={(e) => changer("agents", e.target.value)} data-testid="configurateur-agents" />
        </Champ>
        <Champ libelle="Clients" icone={Building2} aide="Hypothèse : lignes « par client »">
          <input disabled={verrouille} className={`${champ} text-right tabular-nums`} inputMode="numeric" value={config.clients ?? ""} onChange={(e) => changer("clients", e.target.value)} />
        </Champ>
        <Champ libelle="Pièces par mois" icone={Files} obligatoire aide="Hypothèse : lignes « pour 1 000 pièces »">
          <input disabled={verrouille} className={`${champ} text-right tabular-nums`} inputMode="numeric" value={config.pieces ?? ""} onChange={(e) => changer("pieces", e.target.value)} data-testid="configurateur-pieces" />
        </Champ>
      </div>
      ) : (
      <div className="rounded-xl border border-slate-200 bg-white p-4 border-l-4 border-l-[#1E90FF]" data-testid="configurateur-hypotheses">
        <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-4">
          <Champ libelle="Durée (mois)" icone={CalendarClock} obligatoire aide="Pour le coût global">
            <input className={`${champ} text-right tabular-nums`} inputMode="numeric" value={(essai || config).mois ?? ""} onChange={(e) => essayer("mois", e.target.value)} data-testid="essai-mois" />
          </Champ>
          <Champ libelle="Agents" icone={Users} obligatoire aide="Lignes comptées « par agent »">
            <input className={`${champ} text-right tabular-nums`} inputMode="numeric" value={(essai || config).agents ?? ""} onChange={(e) => essayer("agents", e.target.value)} data-testid="essai-agents" />
          </Champ>
          <Champ libelle="Clients" icone={Building2} obligatoire aide="Lignes comptées « par client »">
            <input className={`${champ} text-right tabular-nums`} inputMode="numeric" value={(essai || config).clients ?? ""} onChange={(e) => essayer("clients", e.target.value)} data-testid="essai-clients" />
          </Champ>
          <Champ libelle="Pièces par mois" icone={Files} obligatoire aide="Lignes comptées « pour 1 000 pièces »">
            <input className={`${champ} text-right tabular-nums`} inputMode="numeric" value={(essai || config).pieces ?? ""} onChange={(e) => essayer("pieces", e.target.value)} data-testid="essai-pieces" />
          </Champ>
        </div>
        <div className="mt-3 flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground">
          <span>{essai && !essaiValide(essai)
            ? <span className="font-semibold text-red-700">Valeurs attendues : 1 à 1 000 agents, 0 à 1 000 000 clients, 0 à 10 000 000 pièces, 1 à 120 mois.</span>
            : (essai ? <span className="font-semibold text-orange-700" data-testid="essai-modifie">Modifié, non enregistré</span>
              : "Changez une valeur pour voir l'impact sur les coûts de ce scénario, puis enregistrez vos réglages.")}</span>
          {essai && (
            <span className="flex flex-wrap items-center gap-3">
              <button type="button" className="inline-flex items-center gap-1 font-semibold text-slate-600 hover:underline" onClick={() => { setEssai(null); apiClient.get("/admin/configurateur-couts", { params: { ...base, vue: "consultation", scenario } }).then(({ data }) => setCalculServeur(data.calcul)).catch(() => {}); }} data-testid="essai-depart">
                <RotateCcw className="h-3.5 w-3.5" /> Annuler
              </button>
              <Button size="sm" className="bg-[#0E1F3D] hover:bg-[#16305c] text-white" disabled={occupe || verrouille || !essaiValide(essai)} title={verrouille ? "Ensemble validé : simulation seulement" : "Enregistrer ces réglages"} onClick={enregistrerEssai} data-testid="essai-enregistrer"><Save className="w-4 h-4 mr-1" /> Enregistrer</Button>
            </span>
          )}
        </div>
      </div>
      )}

      {/* Un tableau par section : investissement initial, puis coûts récurrents par mois */}
      {calcul.sections.map((s) => (
        <div key={s.periodicite} className="space-y-2">
          <h2 className="text-lg font-semibold text-[#0E1F3D]">{s.titre}</h2>
          <div className="rounded-xl border border-slate-200 bg-white overflow-x-auto">
            <table className="w-full text-sm tableau" data-testid={`configurateur-tableau-${s.periodicite}`}>
              <thead>
                <tr className="text-left border-b bg-sky-50 text-[#0E1F3D]">
                  <th className="p-3">Catégorie</th>
                  <th className="p-3">Intitulé</th>
                  <th className="p-3 text-right">Quantité</th>
                  {complet && <th className="p-3 text-right text-sky-800">Prix de revient</th>}
                  {complet && <th className="p-3 text-right text-[#0E1F3D]">Coût</th>}
                  <th className="p-3 text-right">{complet ? "Total" : "Prix total"}</th>
                  {editable && <th className="p-3 text-right">Actions</th>}
                </tr>
              </thead>
              <tbody>
                {s.lignes.map((l) => (
                  <tr key={l.id} className="border-b last:border-0">
                    <td className="p-3 text-slate-700">{l.categorie}</td>
                    <td className="p-3 font-medium">{l.intitule}</td>
                    <td className="p-3 text-right tabular-nums">{fr(complet ? l.quantite_retenue : l.quantite)}{complet && l.base && l.base !== "fixe" && <span className="block text-[11px] text-muted-foreground">{fr(l.quantite)} {BASES.find((b) => b.code === l.base)?.court}</span>}</td>
                    {complet && <td className="p-3 text-right tabular-nums text-sky-800">{fr(l.prix_revient)}</td>}
                    {complet && <td className="p-3 text-right tabular-nums text-[#0E1F3D]">{fr(l.cout)}</td>}
                    <td className="p-3 text-right tabular-nums font-semibold">{fr(l.total)}</td>
                    {editable && (
                    <td className="p-3 text-right whitespace-nowrap">
                      <button type="button" className="p-1.5 rounded hover:bg-slate-100 text-sky-700" title="Modifier la ligne" aria-label={`Modifier ${l.intitule}`} onClick={() => setSaisie({ ...l, quantite: String(l.quantite), prix_revient: String(l.prix_revient) })}><Pencil className="w-4 h-4" /></button>
                      <button type="button" className="p-1.5 rounded hover:bg-red-50 text-red-700" title="Supprimer la ligne" aria-label={`Supprimer ${l.intitule}`} onClick={() => supprimer(l)}><Trash2 className="w-4 h-4" /></button>
                    </td>
                    )}
                  </tr>
                ))}
                {s.lignes.length === 0 && <tr><td colSpan={editable ? 7 : complet ? 6 : 4} className="p-4 text-center text-muted-foreground">Aucune ligne dans cette section.</td></tr>}
              </tbody>
              <tfoot>
                <tr className="bg-orange-50 font-semibold">
                  <td className="p-3" colSpan={complet ? 5 : 3}>Total — {s.titre.toLowerCase()}</td>
                  <td className="p-3 text-right tabular-nums" data-testid={`configurateur-total-${s.periodicite}`}>{fr(s.total)}</td>
                  {editable && <td className="p-3" />}
                </tr>
              </tfoot>
            </table>
          </div>
        </div>
      ))}

      {/* Coût global */}
      <div className="space-y-2">
        <h2 className="text-lg font-semibold text-[#0E1F3D]">Coût global</h2>
        <div className="rounded-xl border border-slate-200 bg-white overflow-x-auto">
          <table className="w-full text-sm tableau" data-testid="configurateur-global">
            <tbody>
              <tr className="border-b"><td className="p-3">Investissement initial</td><td className="p-3 text-right tabular-nums">{fr(calcul.global.initial)}</td></tr>
              <tr className="border-b"><td className="p-3">Récurrent sur {calcul.mois} mois ({fr(calcul.global.mensuel)} par mois)</td><td className="p-3 text-right tabular-nums">{fr(calcul.global.recurrent)}</td></tr>
              {complet && <tr className="border-b text-sky-800"><td className="p-3">Total au prix de revient (interne)</td><td className="p-3 text-right tabular-nums">{fr(calcul.global.total_revient)}</td></tr>}
              {complet && <tr className="border-b text-sky-800"><td className="p-3">Marge dégagée (interne)</td><td className="p-3 text-right tabular-nums">{fr(calcul.global.total - calcul.global.total_revient)}</td></tr>}
            </tbody>
            <tfoot>
              <tr className="bg-orange-50 font-semibold"><td className="p-3">Coût global sur {calcul.mois} mois</td><td className="p-3 text-right tabular-nums" data-testid="configurateur-total-global">{fr(calcul.global.total)}</td></tr>
            </tfoot>
          </table>
        </div>
      </div>

      </div>
      </>)}

      {/* Fenêtre unique : créer ou modifier une ligne */}
      <Dialog open={!!saisie} onOpenChange={(ouvert) => !ouvert && setSaisie(null)}>
        <DialogContent className="max-w-xl p-0 overflow-hidden">
          {saisie && (
            <>
              <DialogHeader className="bg-sky-50 px-5 py-4 border-b">
                <DialogTitle className="flex items-center gap-3 text-[#0E1F3D]">
                  <span className="inline-flex h-9 w-9 items-center justify-center rounded-full bg-[#0E1F3D] text-white"><Calculator className="h-5 w-5" /></span>
                  {saisie.id ? "Modifier la ligne" : "Nouvelle ligne"}
                </DialogTitle>
              </DialogHeader>
              <div className="px-5 py-4 space-y-4">
                <div className="grid gap-4 md:grid-cols-2 border-l-4 border-l-[#1E90FF] pl-3">
                  <Champ libelle="Catégorie" icone={Tag} obligatoire aide="Liste gérée par le bouton « Catégories »">
                    <select className={champ} value={saisie.categorie} onChange={(e) => setSaisie({ ...saisie, categorie: e.target.value })} data-testid="ligne-categorie">
                      <option value="">— Choisir une catégorie —</option>
                      {[...new Set([...suggestions, ...(saisie.categorie ? [saisie.categorie] : [])])].map((c) => <option key={c} value={c}>{c}</option>)}
                    </select>
                  </Champ>
                  <Champ libelle="Périodicité" icone={CalendarClock} obligatoire>
                    <select className={champ} value={saisie.periodicite} onChange={(e) => setSaisie({ ...saisie, periodicite: e.target.value })}>
                      {PERIODICITES.map((p) => <option key={p.code} value={p.code}>{p.libelle}</option>)}
                    </select>
                  </Champ>
                  <div className="md:col-span-2">
                    <Champ libelle="Intitulé" icone={FileText} obligatoire>
                      <input className={champ} value={saisie.intitule} maxLength={160} placeholder="Licence annuelle" onChange={(e) => setSaisie({ ...saisie, intitule: e.target.value })} data-testid="ligne-intitule" />
                    </Champ>
                  </div>
                </div>
                <div className="grid gap-4 md:grid-cols-3 border-l-4 border-l-sky-600 pl-3">
                  <div className="md:col-span-3">
                    <Champ libelle="Quantité comptée" icone={Users} obligatoire aide="Par agent, par client ou pour 1 000 pièces : la ligne suit l'hypothèse correspondante">
                      <select className={champ} value={saisie.base || "fixe"} onChange={(e) => setSaisie({ ...saisie, base: e.target.value })} data-testid="ligne-base">
                        {BASES.map((b) => <option key={b.code} value={b.code}>{b.libelle}</option>)}
                      </select>
                    </Champ>
                  </div>
                  <Champ libelle="Quantité" icone={Hash} obligatoire>
                    <input className={`${champ} text-right tabular-nums`} inputMode="decimal" value={saisie.quantite} placeholder="1" onChange={(e) => setSaisie({ ...saisie, quantite: e.target.value })} />
                  </Champ>
                  <Champ libelle="Prix de revient" icone={Coins} obligatoire aide="Unitaire, en FCFA">
                    <input className={`${champ} text-right tabular-nums`} inputMode="decimal" value={saisie.prix_revient} placeholder="18000" onChange={(e) => setSaisie({ ...saisie, prix_revient: e.target.value })} data-testid="ligne-prix" />
                  </Champ>
                  <div>
                    <span className="text-xs font-semibold text-slate-700">Coût (marge {fr(config.marge)} %)</span>
                    <p className="mt-1 rounded-md bg-sky-50 px-3 py-2 text-right text-sm font-semibold tabular-nums text-[#0E1F3D]" data-testid="ligne-cout">{fr(cout(saisie.prix_revient, config.marge))}</p>
                    <span className="mt-1 block text-xs text-muted-foreground">Total : {fr(Math.round(nombre(saisie.quantite) * facteur(saisie.base, config.agents, config.pieces, config.clients) * cout(saisie.prix_revient, config.marge)))}</span>
                  </div>
                </div>
              </div>
              <div className="flex items-center justify-end gap-2 border-t bg-slate-50 px-5 py-3">
                <Button variant="outline" size="sm" onClick={() => setSaisie(null)}>Annuler</Button>
                <Button size="sm" className="bg-[#0E1F3D] hover:bg-[#16305c] text-white" onClick={validerLigne} data-testid="ligne-valider">Valider</Button>
              </div>
            </>
          )}
        </DialogContent>
      </Dialog>

      {/* fenêtre « Catégories » : une liste commune à tous les ensembles */}
      <Dialog open={gestionCats} onOpenChange={(ouvert) => { if (!ouvert) { setGestionCats(false); setRenommage(null); } }}>
        <DialogContent className="max-w-lg p-0 overflow-hidden">
          <DialogHeader className="bg-sky-50 px-5 py-4 border-b">
            <DialogTitle className="flex items-center gap-3 text-[#0E1F3D]">
              <span className="inline-flex h-9 w-9 items-center justify-center rounded-full bg-[#0E1F3D] text-white"><Tags className="h-5 w-5" /></span>
              Catégories du configurateur
            </DialogTitle>
          </DialogHeader>
          <div className="px-5 py-4 space-y-4">
            <div className="border-l-4 border-l-[#1E90FF] pl-3">
              <Champ libelle="Nouvelle catégorie" icone={Tag} aide="Commune à tous vos ensembles ; proposée dans la fenêtre d'une ligne">
                <input className={champ} value={nouvelleCat} maxLength={60} placeholder="Déplacements" onChange={(e) => setNouvelleCat(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") creerCategorie(); }} data-testid="categorie-nouvelle" />
              </Champ>
              <div className="mt-2 flex justify-end">
                <Button size="sm" className="bg-[#0E1F3D] hover:bg-[#16305c] text-white" disabled={occupe || !nouvelleCat.trim()} onClick={creerCategorie} data-testid="categorie-ajouter"><Plus className="w-4 h-4 mr-1" /> Ajouter</Button>
              </div>
            </div>
            <div className="max-h-80 overflow-y-auto rounded-md border">
              <table className="w-full text-sm tableau" data-testid="categories-tableau">
                <thead>
                  <tr className="text-left border-b bg-sky-50 text-[#0E1F3D]"><th className="p-2.5">Catégorie</th><th className="p-2.5 text-right">Lignes</th><th className="p-2.5 text-right">Actions</th></tr>
                </thead>
                <tbody>
                  {cats.map((c) => (
                    <tr key={c.nom} className="border-b last:border-0">
                      <td className="p-2.5">
                        {renommage?.ancien === c.nom
                          ? <input autoFocus className="w-full rounded-md border border-slate-300 px-2 py-1 text-sm focus:outline-none focus:ring-2 focus:ring-[#1E90FF]" value={renommage.nom} maxLength={60} onChange={(e) => setRenommage({ ...renommage, nom: e.target.value })} onKeyDown={(e) => { if (e.key === "Enter") renommerCategorie(); if (e.key === "Escape") setRenommage(null); }} data-testid="categorie-renommage" />
                          : <span className="font-medium">{c.nom}</span>}
                      </td>
                      <td className="p-2.5 text-right tabular-nums text-slate-600">{fr(c.lignes)}</td>
                      <td className="p-2.5 text-right whitespace-nowrap">
                        {renommage?.ancien === c.nom ? (<>
                          <button type="button" className="p-1.5 rounded hover:bg-sky-50 text-[#1E90FF]" title="Valider le nouveau nom" aria-label="Valider le nouveau nom" disabled={occupe} onClick={renommerCategorie}><Check className="w-4 h-4" /></button>
                          <button type="button" className="p-1.5 rounded hover:bg-slate-100 text-slate-600" title="Annuler" aria-label="Annuler le renommage" onClick={() => setRenommage(null)}><X className="w-4 h-4" /></button>
                        </>) : (<>
                          <button type="button" className="p-1.5 rounded hover:bg-slate-100 text-sky-700" title="Renommer (les lignes des ensembles en brouillon suivent)" aria-label={`Renommer ${c.nom}`} onClick={() => setRenommage({ ancien: c.nom, nom: c.nom })}><Pencil className="w-4 h-4" /></button>
                          <button type="button" className="p-1.5 rounded hover:bg-red-50 text-red-700 disabled:opacity-30 disabled:hover:bg-transparent" disabled={occupe || c.lignes > 0} title={c.lignes > 0 ? "Utilisée par des lignes : changez d'abord leur catégorie" : "Supprimer la catégorie"} aria-label={`Supprimer ${c.nom}`} onClick={() => supprimerCategorie(c)}><Trash2 className="w-4 h-4" /></button>
                        </>)}
                      </td>
                    </tr>
                  ))}
                  {cats.length === 0 && <tr><td colSpan={3} className="p-4 text-center text-muted-foreground">Aucune catégorie.</td></tr>}
                </tbody>
                <tfoot>
                  <tr className="bg-orange-50 font-semibold"><td className="p-2.5">{cats.length} catégorie{cats.length > 1 ? "s" : ""}</td><td className="p-2.5 text-right tabular-nums">{fr(cats.reduce((s, c) => s + nombre(c.lignes), 0))}</td><td className="p-2.5" /></tr>
                </tfoot>
              </table>
            </div>
            <p className="text-xs text-muted-foreground">« Lignes » compte les lignes enregistrées de tous les ensembles de la société émettrice. Une catégorie utilisée ne peut pas être supprimée. Les devis validés gardent leurs catégories.</p>
          </div>
          <div className="flex items-center justify-end gap-2 border-t bg-slate-50 px-5 py-3">
            <Button variant="outline" size="sm" onClick={() => { setGestionCats(false); setRenommage(null); }}>Fermer</Button>
          </div>
        </DialogContent>
      </Dialog>
    </div>
  );
}
