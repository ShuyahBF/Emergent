// Tiroir.jsx — Lot 504 : un tiroir (un logiciel, un site, un produit) vu par l'apprenant.
// Il choisit par où commencer : les CONTENUS, l'ÉVALUATION ou les RÉPONSES (le corrigé). Il peut aussi lire les explications et les
// points d'attention préparés par Liluvine, et lui poser une question. Tout parcours s'interrompt et se reprend à volonté.
import { useCallback, useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { toast } from "sonner";
import { centreApi, dateHeure, messageErreur } from "./centreApi";
import Lecteur from "./Lecteur";
import { Attente, BarreAvancement, Bouton, BoutonIcone, Etat, Pico } from "./outils";

const LIBELLE_TYPE = { video: "Vidéo", audio: "Son", image: "Image", pdf: "Document", texte: "Texte" };

/** Une question, en mode « je réponds » (sans corrigé) ou « corrigé » (bonne réponse en vert, mauvaise en rouge, explication). */
function QuestionVue({ q, numero, choisi, choisir, corrige }) {
  return (
    <div className="question">
      <h3><span className="num">{numero}.</span>{q.enonce}</h3>
      {q.choix.map((c, i) => {
        let classe = choisi === i ? "pris" : "";
        if (corrige) classe = i === q.bonne ? "juste" : choisi === i ? "faux" : "";
        return (
          <label key={i} className={`choix ${classe}`}>
            {!corrige && <input type="radio" name={`q-${q.id}`} checked={choisi === i} onChange={() => choisir(q.id, i)} />}
            {corrige && <Pico nom={i === q.bonne ? "ok" : choisi === i ? "non" : "rond"} taille={18} style={{ opacity: i === q.bonne || choisi === i ? 1 : 0.25 }} />}
            <span>{c}{corrige && i === q.bonne && " — bonne réponse"}{corrige && choisi === i && i !== q.bonne && " — votre réponse"}</span>
          </label>
        );
      })}
      {corrige && q.explication && <p className="explication"><Pico nom="attention" taille={14} /> {q.explication}</p>}
    </div>
  );
}

export default function Tiroir() {
  const { id } = useParams();
  const nav = useNavigate();
  const [d, setD] = useState(null);                         // tiroir, contenus, bilan, explications, tentatives
  const [onglet, setOnglet] = useState("contenus");
  const [lecture, setLecture] = useState(null);             // contenu ouvert dans le lecteur
  const [sujet, setSujet] = useState(null);                 // questions de l'évaluation (sans réponses)
  const [examen, setExamen] = useState(null);               // lot 506 : situation devant l'examen programmé (libre, à venir, ouvert…)
  const [maintenant, setMaintenant] = useState(Date.now()); // horloge du compte à rebours de l'examen
  const [reponses, setReponses] = useState({});             // mes réponses en cours
  const [note, setNote] = useState(null);                   // résultat de l'évaluation que je viens de passer
  const [corrige, setCorrige] = useState(null);             // le corrigé (onglet « Réponses »)
  const [attente, setAttente] = useState(false);
  const [fil, setFil] = useState([]);                       // échange avec Liluvine (le temps de la visite)
  const [question, setQuestion] = useState("");

  const charger = useCallback(async () => {
    const r = await centreApi.get(`/centre/tiroirs/${id}`);
    setD(r.data);
    return r.data;
  }, [id]);
  useEffect(() => {
    charger().catch((e) => { toast.error(messageErreur(e, "Tiroir introuvable.")); nav("/centre", { replace: true }); });
  }, [charger, nav]);

  // Fermeture du lecteur : l'avancement affiché est relu
  const fermerLecteur = useCallback((relire) => { setLecture(null); if (relire) charger().catch(() => {}); }, [charger]);

  const actualiser = async () => {
    toast("Actualisation du tiroir en cours…");
    try { const x = await charger(); toast.success(`Tiroir : ${x.contenus.length} contenu(s), ${x.questions} question(s) relu(s).`); }
    catch (e) { toast.error(`Échec de l'actualisation : ${messageErreur(e)}`); }
  };

  // Ouvre un onglet ; l'évaluation et le corrigé sont chargés à la demande
  const ouvrir = async (o) => {
    setOnglet(o);
    try {
      if (o === "evaluation" && !sujet) await chargerSujet();
      if (o === "reponses" && !corrige) setCorrige((await centreApi.get(`/centre/tiroirs/${id}/reponses`)).data.questions);
    } catch (e) { toast.error(messageErreur(e)); }
  };

  // Lot 506 — l'évaluation peut être un EXAMEN programmé : questions remises seulement pendant la plage d'entrée
  const chargerSujet = async () => {
    const x = (await centreApi.get(`/centre/tiroirs/${id}/evaluation`)).data;
    setSujet(x.questions);
    setExamen(x.examen);
    return x;
  };
  useEffect(() => {
    if (examen?.mode !== "examen" || !["ouvert", "a_venir"].includes(examen.etat)) return undefined;
    const minuterie = setInterval(() => setMaintenant(Date.now()), 1000);
    return () => clearInterval(minuterie);
  }, [examen]);
  // Examen terminé pendant que la copie est ouverte : la copie part toute seule (rien n'est perdu)
  const finExamen = examen?.etat === "ouvert" ? examen.examen.fin_s * 1000 : null;
  useEffect(() => {
    if (finExamen && maintenant >= finExamen && !note && !attente && Object.keys(reponses).length > 0) { toast("L'examen est terminé : votre copie est remise automatiquement."); remettre(); }
  }, [finExamen, maintenant]); // eslint-disable-line react-hooks/exhaustive-deps

  const remettre = async () => {
    setAttente(true);
    toast("Patientez… correction de votre évaluation");
    try {
      const r = await centreApi.post(`/centre/tiroirs/${id}/evaluation`, { reponses });
      setNote(r.data);
      if (r.data.examen) setExamen((x) => ({ ...x, etat: "rendu", message: r.data.message }));
      toast.success(r.data.examen ? `Copie rendue : ${r.data.score} / ${r.data.total}.` : `Évaluation corrigée : ${r.data.score} / ${r.data.total}.`);
      charger().catch(() => {});
      window.scrollTo({ top: 0, behavior: "smooth" });
    } catch (e) { toast.error(messageErreur(e)); } finally { setAttente(false); }
  };
  const recommencer = () => { setNote(null); setReponses({}); };

  // Lot 633 — mon attestation : le PDF est demandé avec ma session puis ouvert dans un nouvel onglet
  const ouvrirAttestation = async () => {
    toast("Préparation de votre attestation en cours…");
    try {
      const r = await centreApi.get(`/centre/tiroirs/${id}/attestation`, { responseType: "blob" });
      // Navigateur intégré : un fichier « blob » ne se télécharge pas, l'application l'enregistre elle-même
      if (window.CentreAndroid?.enregistrerPdf) {
        const lecteur = new FileReader();
        lecteur.onload = () => window.CentreAndroid.enregistrerPdf(String(lecteur.result).split(",")[1], "attestation.pdf");
        lecteur.readAsDataURL(r.data);
        return;
      }
      if (/; wv\)/.test(navigator.userAgent)) { toast.error("Pour enregistrer le PDF, ouvrez le Centre avec l'application « Centre » ou le navigateur."); return; }
      const url = URL.createObjectURL(r.data);
      const lien = document.createElement("a");
      lien.href = url; lien.download = "attestation.pdf"; document.body.appendChild(lien); lien.click(); lien.remove();
      setTimeout(() => URL.revokeObjectURL(url), 60000);
      toast.success("Attestation téléchargée.");
    } catch (e) {
      let detail = "Attestation indisponible pour le moment.";
      try { detail = JSON.parse(await e.response.data.text()).detail || detail; } catch { /* réponse illisible */ }
      toast.error(detail);
    }
  };

  const demander = async (e) => {
    e.preventDefault();
    const q = question.trim();
    if (q.length < 3) return;
    setQuestion("");
    setFil((f) => [...f, { moi: true, texte: q }]);
    setAttente(true);
    try {
      const r = await centreApi.post(`/centre/tiroirs/${id}/liluvine`, { question: q });
      setFil((f) => [...f, { moi: false, texte: r.data.reponse }]);
    } catch (err) { setFil((f) => [...f, { moi: false, texte: messageErreur(err, "Liluvine n'est pas disponible pour le moment.") }]); } finally { setAttente(false); }
  };

  if (!d) return <Attente texte="Patientez… ouverture du tiroir" />;
  const { tiroir, contenus, bilan } = d;
  const reprise = contenus.find((c) => c.id === bilan.reprendre);
  const derniere = d.tentatives[0];
  const repondu = sujet ? sujet.filter((q) => reponses[q.id] !== undefined).length : 0;
  const reste = (fin_s) => { const s_ = Math.max(0, Math.round(fin_s - maintenant / 1000)); const h = Math.floor(s_ / 3600); const m = Math.floor((s_ % 3600) / 60);
    return h > 24 ? `${Math.floor(h / 24)} j ${h % 24} h` : `${h ? `${h} h ` : ""}${String(m).padStart(2, "0")} min ${String(s_ % 60).padStart(2, "0")} s`; };
  const heure = (s_) => new Date(s_ * 1000).toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" });
  // Bandeau de l'examen programmé (en haut de l'onglet : règle « écrans importants en haut »)
  const bandeauExamen = examen?.mode === "examen" && (
    <div className={`carte surface ${examen.etat === "trop_tard" ? "erreur" : ""}`} style={{ marginBottom: 16 }}>
      <h3 style={{ margin: 0 }}><Pico nom={examen.etat === "ouvert" ? "duree" : examen.etat === "a_venir" ? "attente" : examen.etat === "rendu" ? "valide" : "alerte"} /> {examen.examen.titre}</h3>
      <p style={{ margin: "6px 0 0" }}>Début {heure(examen.examen.debut_s)} · durée {examen.examen.duree_min} min · entrée possible jusqu'à {heure(examen.examen.entree_jusqu_s).slice(-5)} (tolérance {examen.examen.tolerance_min} min)</p>
      {examen.etat === "ouvert" && <p className="alerte-texte" style={{ margin: "6px 0 0", fontWeight: 700 }}><Pico nom="duree" taille={15} /> Temps restant : {reste(examen.examen.fin_s)} — une seule copie, remise automatiquement à la fin.</p>}
      {examen.etat === "a_venir" && <p style={{ margin: "6px 0 0" }}><Pico nom="attente" taille={15} /> Ouverture dans {reste(examen.examen.debut_s)}. Revenez à l'heure : l'entrée ferme {examen.examen.tolerance_min} min après le début.</p>}
      {examen.message && examen.etat !== "a_venir" && <p style={{ margin: "6px 0 0" }}>{examen.message}</p>}
      {examen.etat === "a_venir" && maintenant / 1000 >= examen.examen.debut_s && <div className="actions"><Bouton nom="lire" variante="accent" onClick={() => chargerSujet().catch((e) => toast.error(messageErreur(e)))}>Commencer l'examen</Bouton></div>}
    </div>
  );
  const ONGLETS = [["contenus", "Contenus", "contenus", contenus.length], ["attention", "À Retenir", "attention", d.explications?.points.length || 0],
                   ["evaluation", "Évaluation", "evaluation", d.questions], ["reponses", "Réponses", "reponses", d.questions], ["liluvine", "Liluvine", "liluvine", null]];

  return (
    <>
      <div className="entete-page">
        <div>
          <div className="surtitre">{tiroir.salle?.nom || "Salle"} · Tiroir</div>
          <h1>{tiroir.nom}</h1>
          {tiroir.description && <p className="aide" style={{ marginTop: 6 }}>{tiroir.description}</p>}
        </div>
        <div className="actions">
          <BoutonIcone nom="retour" titre="Retour aux salles" variante="contour" onClick={() => nav("/centre")} />
          {d.attestation && <Bouton nom="valide" variante="accent" onClick={ouvrirAttestation}>Mon Attestation</Bouton>}
          <BoutonIcone nom="actualiser" titre="Actualiser" variante="contour" onClick={actualiser} />
        </div>
      </div>

      <div className="kpis" style={{ marginBottom: 22 }}>
        <div className="kpi"><Pico nom="contenus" taille={22} /><b>{bilan.pourcentage} %</b><span>Mon avancement</span><div style={{ marginTop: 8 }}><BarreAvancement pourcentage={bilan.pourcentage} /></div></div>
        <div className="kpi"><Pico nom="ok" taille={22} /><b>{bilan.termines}/{bilan.total}</b><span>Contenus terminés</span></div>
        <div className={`kpi ${derniere && !derniere.reussie ? "alerte" : ""}`}><Pico nom="evaluation" taille={22} /><b>{derniere ? `${derniere.pourcentage} %` : "—"}</b><span>Dernière évaluation</span></div>
        <div className="kpi"><Pico nom="lire" taille={22} /><b style={{ fontSize: "1.1rem", paddingTop: 12 }}><Etat etat={bilan.etat} /></b><span>{bilan.vu_le ? `Vu le ${dateHeure(bilan.vu_le)}` : "Jamais ouvert"}</span></div>
      </div>

      {/* Par où commencer ? Les trois entrées voulues par le propriétaire : contenus, évaluation, réponses */}
      <div className="choix-depart">
        <button type="button" onClick={() => (reprise ? setLecture(reprise) : setOnglet("contenus"))} disabled={!contenus.length}>
          <span className="bi accent grand"><Pico nom="lire" taille={22} /></span>
          <span><b>{bilan.etat === "en cours" ? "Reprendre le parcours" : bilan.etat === "terminé" ? "Revoir les contenus" : "Commencer par les contenus"}</b><small>{reprise ? reprise.titre : `${contenus.length} contenu(s)`}</small></span>
        </button>
        <button type="button" onClick={() => ouvrir("evaluation")} disabled={!d.questions}>
          <span className="bi bleu grand"><Pico nom="evaluation" taille={22} /></span>
          <span><b>Commencer par l'évaluation</b><small>{d.questions ? `${d.questions} question(s) · réussite à ${d.seuil_reussite} %` : "Pas encore d'évaluation"}</small></span>
        </button>
        <button type="button" onClick={() => ouvrir("reponses")} disabled={!d.questions}>
          <span className="bi vert grand"><Pico nom="reponses" taille={22} /></span>
          <span><b>Commencer par les réponses</b><small>{d.questions ? "Le corrigé, avec les explications" : "Pas encore de corrigé"}</small></span>
        </button>
      </div>

      <div className="onglets" role="tablist">
        {ONGLETS.map(([cle, libelle, pico, n]) => (
          <button type="button" role="tab" key={cle} aria-selected={onglet === cle} className={`onglet ${onglet === cle ? "actif" : ""}`} onClick={() => ouvrir(cle)}>
            <Pico nom={pico} taille={16} />{libelle}{n !== null && <span className="pastille">{n}</span>}
          </button>
        ))}
      </div>

      {onglet === "contenus" && (contenus.length === 0 ? <p className="vide">Ce tiroir n'a pas encore de contenu.</p> : (
        <div className="liste-contenus">
          {contenus.map((c) => (
            <div className="ligne-contenu" key={c.id}>
              <span className={`type t-${c.type}`} title={LIBELLE_TYPE[c.type]}><Pico nom={c.type} taille={22} /></span>
              <div>
                <b>{c.titre}</b>
                <small>{LIBELLE_TYPE[c.type]}{c.pages ? ` · ${c.pages} page(s)` : ""}{c.vu_le ? ` · vu le ${dateHeure(c.vu_le)}` : " · jamais ouvert"}{c.description ? ` · ${c.description}` : ""}</small>
                <BarreAvancement pourcentage={c.avancement} />
              </div>
              <BoutonIcone nom={c.termine ? "ok" : "lire"} variante={c.termine ? "vert" : c.avancement ? "accent" : "primaire"}
                           titre={c.termine ? "Terminé — revoir ce contenu" : c.avancement ? `Reprendre (${c.avancement} %)` : "Ouvrir ce contenu"} onClick={() => setLecture(c)} />
            </div>
          ))}
        </div>
      ))}

      {onglet === "attention" && (!d.explications ? <p className="vide">Les explications et les points d'attention de ce tiroir ne sont pas encore publiés.</p> : (
        <div className="carte surface">
          <h3><Pico nom="liluvine" /> L'explication de Liluvine</h3>
          <p style={{ margin: 0, whiteSpace: "pre-wrap" }}>{d.explications.resume}</p>
          {d.explications.points.length > 0 && (<><h3><Pico nom="attention" /> Les points d'attention à retenir</h3><ul className="points">{d.explications.points.map((p, i) => <li key={i}><Pico nom="attention" taille={16} />{p}</li>)}</ul></>)}
        </div>
      ))}

      {onglet === "evaluation" && bandeauExamen}
      {onglet === "evaluation" && (!sujet ? <Attente /> : sujet.length === 0 ? (examen?.mode === "examen" ? null : <p className="vide">Ce tiroir n'a pas encore d'évaluation.</p>) : note ? (
        <div style={{ display: "grid", gap: 16 }}>
          <div className="carte surface">
            <div className="note">
              <div className="cercle" style={{ "--p": note.pourcentage, "--c": note.reussie ? "var(--ok)" : "var(--err)" }}><span>{note.pourcentage} %</span></div>
              <div>
                <h3 className={note.reussie ? "ok-texte" : "alerte-texte"}><Pico nom={note.reussie ? "valide" : "alerte"} /> {note.reussie ? "Évaluation réussie" : "À retravailler"}</h3>
                <p style={{ margin: "6px 0 0" }}>{note.score} bonne(s) réponse(s) sur {note.total} · réussite à partir de {note.seuil_reussite} %.</p>
              </div>
            </div>
            {note.a_revoir.length > 0 && (
              <>
                <h3><Pico nom="difficulte" /> Liluvine vous conseille de revoir</h3>
                <div className="actions">{note.a_revoir.map((c) => { const cible = contenus.find((x) => x.id === c.id); return cible && <Bouton key={c.id} nom="lire" onClick={() => setLecture(cible)}>{c.titre}</Bouton>; })}</div>
              </>
            )}
            {!note.examen && <div className="actions"><Bouton nom="actualiser" variante="primaire" onClick={recommencer}>Repasser l'évaluation</Bouton></div>}
          </div>
          {note.questions.map((q, i) => <QuestionVue key={q.id} q={q} numero={i + 1} choisi={note.details.find((x) => x.question_id === q.id)?.choisi} corrige />)}
        </div>
      ) : (
        <div style={{ display: "grid", gap: 16 }}>
          {sujet.map((q, i) => <QuestionVue key={q.id} q={q} numero={i + 1} choisi={reponses[q.id]} choisir={(qid, c) => setReponses((r) => ({ ...r, [qid]: c }))} />)}
          {attente ? <Attente /> : (
            <div className="actions">
              <Bouton nom="envoyer" variante="accent" onClick={remettre} disabled={repondu === 0}>Remettre mon évaluation</Bouton>
              <span className="aide" style={{ margin: 0 }}>{repondu} / {sujet.length} réponse(s) — une question sans réponse compte comme fausse.</span>
            </div>
          )}
        </div>
      ))}

      {onglet === "reponses" && (!corrige ? <Attente /> : corrige.length === 0 ? <p className="vide">Ce tiroir n'a pas encore de corrigé.</p> : (
        <div style={{ display: "grid", gap: 16 }}>
          <p className="aide">Le corrigé de l'évaluation : la bonne réponse de chaque question et son explication.</p>
          {corrige.map((q, i) => <QuestionVue key={q.id} q={q} numero={i + 1} corrige />)}
        </div>
      ))}

      {onglet === "liluvine" && (
        <div className="carte">
          <h3><Pico nom="liluvine" /> Posez votre question à Liluvine</h3>
          <p className="aide">Liluvine répond à partir des contenus de ce tiroir. Elle explique les notions ; elle ne donne pas les réponses de l'évaluation.</p>
          <div className="fil">{fil.map((m, i) => <div key={i} className={`bulle ${m.moi ? "moi" : ""}`}>{m.texte}</div>)}{attente && <Attente texte="Patientez… Liluvine réfléchit" />}</div>
          <form className="ligne-form" style={{ marginBottom: 0 }} onSubmit={demander}>
            <input value={question} onChange={(e) => setQuestion(e.target.value)} maxLength={600} placeholder="Par exemple : comment corriger une vente ?" aria-label="Ma question" />
            <BoutonIcone nom="envoyer" titre="Envoyer ma question" variante="accent" type="submit" disabled={attente || question.trim().length < 3} />
          </form>
        </div>
      )}

      {lecture && <Lecteur contenu={lecture} fermer={fermerLecteur} />}
    </>
  );
}
