// Accueil.jsx — Lot 504 : page d'accueil de l'apprenant.
// Il y voit ce qu'il a déjà consulté, là où il s'est arrêté (« Reprendre »), ses chiffres clés, puis les salles et leurs tiroirs.
import { useCallback, useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { toast } from "sonner";
import { API } from "@/lib/api";
import { centreApi, dateHeure, messageErreur } from "./centreApi";
import { useCentre } from "./CentreCadre";
import { Attente, BarreAvancement, Bouton, BoutonIcone, Etat, Modale, Pico } from "./outils";

/** Montant lisible : « 10 000 FCFA ». */
const montant = (n, devise) => `${Number(n || 0).toLocaleString("fr-FR")} ${devise || "FCFA"}`;

/** Badge d'une salle : gratuite, payante (coût), payée, ou reste à payer. Texte + pictogramme, jamais la couleur seule. */
export function BadgeSalle({ p }) {
  if (p?.en_attente && !p.ouvert) return <span className="badge e-cours"><Pico nom="attente" taille={12} />Paiement à vérifier</span>;
  if (!p?.payant) return <span className="badge e-fini"><Pico nom="ok" taille={12} />Gratuit</span>;
  if (p.ouvert && p.paye >= p.cout) return <span className="badge e-fini"><Pico nom="valide" taille={12} />Payé</span>;
  if (p.paye > 0 && !p.ouvert) return <span className="badge e-payant"><Pico nom="paiement" taille={12} />Reste {montant(p.reste, p.devise)}</span>;
  return <span className="badge e-payant"><Pico nom="paiement" taille={12} />Payant · {montant(p.cout, p.devise)}</span>;
}

/** Carte d'un tiroir : nom du logiciel, avancement, état, nombre de contenus et de questions, dernière évaluation. */
function CarteTiroir({ t, ouvrir }) {
  const classe = t.etat === "terminé" ? "termine" : t.etat === "en cours" ? "en-cours" : "";
  return (
    <button type="button" className={`carte-tiroir ${classe} ${t.verrou ? "verrou" : ""}`} onClick={() => ouvrir(t.id, t.verrou)} title={t.verrou ? `Tiroir ${t.nom} : Abonnement Requis ou Payant pour accéder à cette ressource` : `Ouvrir le tiroir ${t.nom}`}>
      <div className="actions" style={{ justifyContent: "space-between" }}>
        {t.verrou ? <span className="badge e-alerte"><Pico nom="cadenas" taille={12} />Accès non ouvert</span> : <Etat etat={t.etat} />}
        {!t.publie && <span className="badge e-brouillon"><Pico nom="masquer" taille={12} />Non publié</span>}
      </div>
      <h3>{t.nom}</h3>
      {t.description && <p>{t.description}</p>}
      <BarreAvancement pourcentage={t.pourcentage} />
      <div className="bas">
        <span><Pico nom="contenus" taille={13} /> {t.termines}/{t.total} contenu(s) · {t.pourcentage} %</span>
        {t.evaluation
          ? <span className={t.evaluation.reussie ? "ok-texte" : "alerte-texte"}><Pico nom="evaluation" taille={13} /> {t.evaluation.pourcentage} %</span>
          : t.questions > 0 && <span><Pico nom="evaluation" taille={13} /> {t.questions} question(s)</span>}
      </div>
      {t.etat === "en cours" && t.reprendre_titre && <p><Pico nom="lire" taille={13} /> Reprendre : <b>{t.reprendre_titre}</b></p>}
    </button>
  );
}

export default function Accueil() {
  const { moi } = useCentre();
  const nav = useNavigate();
  const [donnees, setDonnees] = useState(null);
  const [salle, setSalle] = useState("");                   // salle affichée (onglet)
  const [filtre, setFiltre] = useState("");                 // recherche d'un tiroir par son nom
  const [ferme, setFerme] = useState(false);                // fenêtre « salle payante : accès non ouvert »
  const [declare, setDeclare] = useState(null);             // lot 634 : formulaire « J'ai payé »
  const [envoi, setEnvoi] = useState(false);

  const charger = useCallback(async () => {
    const r = await centreApi.get("/centre/accueil");
    setDonnees(r.data);
    setSalle((s) => (r.data.salles.some((x) => x.id === s) ? s : r.data.salles[0]?.id || ""));
    return r.data;
  }, []);
  useEffect(() => { charger().catch((e) => toast.error(messageErreur(e))); }, [charger]);

  // Bouton « Actualiser » : toast « en cours » puis résultat chiffré (règle 17)
  const actualiser = async () => {
    toast("Actualisation de l'accueil en cours…");
    try {
      const d = await charger();
      toast.success(`Accueil : ${d.salles.length} salle(s), ${d.salles.reduce((n, s) => n + s.tiroirs.length, 0)} tiroir(s) relu(s).`);
    } catch (e) { toast.error(`Échec de l'actualisation : ${messageErreur(e)}`); }
  };

  // Lot 634 — je déclare mon paiement ; la référence est comparée au SMS de paiement reçu par SAWALI
  const declarer = async (e) => {
    e.preventDefault();
    setEnvoi(true);
    toast("Enregistrement de votre paiement en cours…");
    try {
      const r = await centreApi.post(`/centre/salles/${declare.salle}/paiements`, { date: declare.date, montant: Number(declare.montant) || 0, moyen: declare.moyen, reference: declare.reference });
      toast.success(r.data.statut === "valide" ? "Paiement vérifié : la salle est à jour." : "Paiement noté : SAWALI va le vérifier.");
      setDeclare(null); setFerme(false);
      await charger();
    } catch (err) { toast.error(messageErreur(err)); } finally { setEnvoi(false); }
  };
  const ouvrirDeclaration = (s) => setDeclare({ salle: s.id, nom: s.nom, date: new Date().toISOString().slice(0, 10), montant: s.paiement.echeance?.montant || s.paiement.reste, moyen: "orange_money", reference: "" });

  const ouvrir = (id, verrou) => (verrou ? setFerme(true) : nav(`/centre/tiroir/${id}`));
  const courante = donnees?.salles.find((s) => s.id === salle);
  const tiroirs = useMemo(() => {
    const mot = filtre.trim().toLowerCase();
    return (courante?.tiroirs || []).filter((t) => !mot || t.nom.toLowerCase().includes(mot));
  }, [courante, filtre]);

  if (!donnees) return <Attente texte="Patientez… chargement de vos salles" />;
  const b = donnees.bilan;
  const prenom = (moi.compte.full_name || "").trim().split(/\s+/).slice(-1)[0] || "";

  return (
    <>
      <section className="hero">
        <div className="surtitre">Centre de formations SAWALI</div>
        <h1>Bonjour {prenom}</h1>
        <p>{donnees.reprendre.length ? "Reprenez là où vous vous êtes arrêté, ou ouvrez une nouvelle salle." : "Choisissez une salle, ouvrez un tiroir et commencez par où vous voulez : les contenus, l'évaluation ou les réponses."}</p>
        <div className="hero-chiffres">
          <div><b>{b.contenus_termines}</b><span>Contenus terminés</span></div>
          <div><b>{b.contenus_ouverts}</b><span>Contenus consultés</span></div>
          <div><b>{b.evaluations}</b><span>Évaluations passées</span></div>
          <div><b>{b.moyenne === null ? "—" : `${b.moyenne} %`}</b><span>Moyenne</span></div>
        </div>
        <div className="actions"><BoutonIcone nom="actualiser" titre="Actualiser" onClick={actualiser} /></div>
      </section>

      {donnees.reprendre.length > 0 && (
        <section>
          <h2><Pico nom="lire" /> Reprendre Où Je Me Suis Arrêté</h2>
          <div className="grille-tiroirs">
            {donnees.reprendre.map((t) => (
              <button type="button" key={t.id} className="carte-tiroir en-cours" onClick={() => ouvrir(t.id)}>
                <h3>{t.nom}</h3>
                <p>{t.reprendre_titre ? <>Arrêté à : <b>{t.reprendre_titre}</b></> : "Parcours en cours"}</p>
                <BarreAvancement pourcentage={t.pourcentage} />
                <div className="bas"><span>{t.pourcentage} % · vu le {dateHeure(t.vu_le)}</span><span className="ref"><Pico nom="lire" taille={13} /> Continuer</span></div>
              </button>
            ))}
          </div>
        </section>
      )}

      <section>
        <h2><Pico nom="salle" /> Les Salles</h2>
        {donnees.salles.length === 0 ? (
          <p className="vide">Aucune salle n'est encore ouverte.{moi.admin && " Créez la première dans « Administration Du Centre »."}</p>
        ) : (
          <>
            {/* Lot 505 — chaque salle est une VIGNETTE : son image de présentation, son nom, sa description, gratuite ou payante */}
            <div className="grille-salles" role="tablist">
              {donnees.salles.map((s) => (
                <button type="button" role="tab" key={s.id} aria-selected={s.id === salle} className="vignette-salle" onClick={() => { setSalle(s.id); setFiltre(""); }} title={`Voir les tiroirs de la salle ${s.nom}`}>
                  <span className="visuel">
                    <BadgeSalle p={s.paiement} />
                    {s.image ? <img src={`${API}/centre/public/salles/${s.id}/image?v=${s.image}`} alt="" loading="lazy" /> : <Pico nom={s.type} taille={44} />}
                  </span>
                  <span className="texte">
                    <h3>{s.nom}</h3>
                    {s.description && <p>{s.description}</p>}
                    <small><Pico nom={s.type} taille={13} /> {s.tiroirs.length} tiroir(s){!s.publie && " · non publiée"}</small>
                  </span>
                </button>
              ))}
            </div>
            {courante && <h2 style={{ marginTop: 0 }}><Pico nom="tiroir" /> Tiroirs De « {courante.nom} »</h2>}
            {courante?.paiement?.payant && !courante.paiement.ouvert && (
              <p className="carte surface" style={{ marginBottom: 16 }}><span><Pico nom="cadenas" /> Salle payante : {montant(courante.paiement.cout, courante.paiement.devise)}
                {courante.paiement.paye > 0 && <> · déjà réglé {montant(courante.paiement.paye, courante.paiement.devise)}, reste <b>{montant(courante.paiement.reste, courante.paiement.devise)}</b></>}.
                <b> Abonnement Requis ou Payant pour accéder à cette ressource.</b></span></p>
            )}
            {courante?.paiement?.payant && courante.paiement.reste > 0 && (
              <p className="carte surface" style={{ marginBottom: 16 }}>
                {courante.paiement.echeance && <span><Pico nom="duree" /> Prochaine échéance : <b>{montant(courante.paiement.echeance.montant, courante.paiement.devise)}</b> avant le {new Date(courante.paiement.echeance.date).toLocaleDateString("fr-FR")} inclus. </span>}
                {courante.paiement.en_attente ? <span><Pico nom="attente" /> {montant(courante.paiement.en_attente, courante.paiement.devise)} déclaré(s), en cours de vérification. </span> : null}
                <Bouton nom="paiement" variante="accent" onClick={() => ouvrirDeclaration(courante)}>J'ai Payé</Bouton>
              </p>
            )}
            {(courante?.tiroirs.length || 0) > 8 && (
              <div className="ligne-form"><input className="recherche" type="search" placeholder="Chercher un logiciel…" value={filtre} onChange={(e) => setFiltre(e.target.value)} aria-label="Chercher un tiroir" /></div>
            )}
            {tiroirs.length === 0
              ? <p className="vide">{filtre ? "Aucun tiroir ne correspond à cette recherche." : "Cette salle n'a pas encore de tiroir."}</p>
              : <div className="grille-tiroirs">{tiroirs.map((t) => <CarteTiroir key={t.id} t={t} ouvrir={ouvrir} />)}</div>}
          </>
        )}
      </section>
      {ferme && (
        <Modale titre="Salle payante" fermer={() => setFerme(false)}>
          <p style={{ margin: 0 }}><Pico nom="cadenas" /> <b>Abonnement Requis ou Payant pour accéder à cette ressource</b></p>
          {courante?.paiement && <p style={{ margin: 0 }}>Coût : <b>{montant(courante.paiement.cout, courante.paiement.devise)}</b>{courante.paiement.paye > 0 && <> · reste à régler : <b className="alerte-texte">{montant(courante.paiement.reste, courante.paiement.devise)}</b></>}</p>}
          <p className="aide" style={{ margin: 0 }}>Réglez auprès de SAWALI SMART SYSTEMS : dès que votre paiement est enregistré, les tiroirs de la salle s'ouvrent.</p>
          <div className="actions"><Bouton nom="fermer" onClick={() => setFerme(false)}>Fermer</Bouton></div>
        </Modale>
      )}
      {declare && (
        <Modale titre={`Déclarer un paiement — ${declare.nom}`} fermer={() => setDeclare(null)}>
          <form onSubmit={declarer} style={{ display: "grid", gap: 12 }}>
            <label className="champ">Date du paiement<input type="date" value={declare.date} max={new Date().toISOString().slice(0, 10)} onChange={(e) => setDeclare({ ...declare, date: e.target.value })} required /></label>
            <label className="champ">Montant (FCFA)<input type="number" min={1} step={1} inputMode="numeric" value={declare.montant} onChange={(e) => setDeclare({ ...declare, montant: e.target.value })} required /></label>
            <label className="champ">Moyen de paiement<select value={declare.moyen} onChange={(e) => setDeclare({ ...declare, moyen: e.target.value })}>
              {[["orange_money", "Orange Money"], ["moov_money", "Moov Money"], ["wave", "Wave"], ["sank_money", "Sank Money"], ["coris_money", "Coris Money"], ["especes", "Espèces"], ["virement", "Virement bancaire"], ["cheque", "Chèque"], ["autre", "Autre"]].map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select></label>
            <label className="champ">Référence de la transaction (ou numéro du reçu)<input value={declare.reference} minLength={6} maxLength={60} placeholder="PP261130.1234.A12345" onChange={(e) => setDeclare({ ...declare, reference: e.target.value })} required /></label>
            {envoi ? <Attente /> : <div className="actions"><Bouton nom="envoyer" variante="primaire" type="submit">Envoyer</Bouton><Bouton nom="fermer" onClick={() => setDeclare(null)}>Annuler</Bouton></div>}
          </form>
        </Modale>
      )}
      {moi.admin && <p style={{ marginTop: 24 }}><Bouton nom="admin" onClick={() => nav("/centre/admin")}>Administrer le centre</Bouton></p>}
    </>
  );
}
