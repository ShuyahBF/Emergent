// Accueil.jsx — Lot 504 : page d'accueil de l'apprenant.
// Il y voit ce qu'il a déjà consulté, là où il s'est arrêté (« Reprendre »), ses chiffres clés, puis les salles et leurs tiroirs.
import { useCallback, useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { toast } from "sonner";
import { centreApi, dateHeure, messageErreur } from "./centreApi";
import { useCentre } from "./CentreCadre";
import { Attente, BarreAvancement, Bouton, BoutonIcone, Etat, Pico } from "./outils";

/** Carte d'un tiroir : nom du logiciel, avancement, état, nombre de contenus et de questions, dernière évaluation. */
function CarteTiroir({ t, ouvrir }) {
  const classe = t.etat === "terminé" ? "termine" : t.etat === "en cours" ? "en-cours" : "";
  return (
    <button type="button" className={`carte-tiroir ${classe}`} onClick={() => ouvrir(t.id)} title={`Ouvrir le tiroir ${t.nom}`}>
      <div className="actions" style={{ justifyContent: "space-between" }}>
        <Etat etat={t.etat} />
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

  const ouvrir = (id) => nav(`/centre/tiroir/${id}`);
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
            <div className="onglets" role="tablist">
              {donnees.salles.map((s) => (
                <button type="button" role="tab" key={s.id} aria-selected={s.id === salle} className={`onglet ${s.id === salle ? "actif" : ""}`} onClick={() => { setSalle(s.id); setFiltre(""); }}>
                  <Pico nom={s.type} taille={16} />{s.nom}<span className="pastille" aria-label={`${s.tiroirs.length} tiroir(s)`}>{s.tiroirs.length}</span>
                </button>
              ))}
            </div>
            {courante?.description && <p className="aide">{courante.description}</p>}
            {(courante?.tiroirs.length || 0) > 8 && (
              <div className="ligne-form"><input className="recherche" type="search" placeholder="Chercher un logiciel…" value={filtre} onChange={(e) => setFiltre(e.target.value)} aria-label="Chercher un tiroir" /></div>
            )}
            {tiroirs.length === 0
              ? <p className="vide">{filtre ? "Aucun tiroir ne correspond à cette recherche." : "Cette salle n'a pas encore de tiroir."}</p>
              : <div className="grille-tiroirs">{tiroirs.map((t) => <CarteTiroir key={t.id} t={t} ouvrir={ouvrir} />)}</div>}
          </>
        )}
      </section>
      {moi.admin && <p style={{ marginTop: 24 }}><Bouton nom="admin" onClick={() => nav("/centre/admin")}>Administrer le centre</Bouton></p>}
    </>
  );
}
