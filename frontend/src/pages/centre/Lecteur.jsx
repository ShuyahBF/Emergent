// Lecteur.jsx — Lot 504 : lecteur PROTÉGÉ d'un contenu (vidéo, son, image, PDF page par page, texte).
//   - REPRISE : le lecteur rouvre le contenu là où l'apprenant s'était arrêté ; il enregistre la position toutes les 10 secondes,
//     à chaque pause, à chaque page et à la fermeture (même si l'onglet est fermé d'un coup).
//   - PROTECTION : pas de bouton de téléchargement, pas de clic droit, pas d'image dans l'image ; filigrane au nom de l'apprenant sur
//     toute la scène ; lecture suspendue et contenu masqué dès que la page n'est plus au premier plan ; rien n'est imprimé.
//     Un PDF n'arrive jamais comme fichier : chaque page est une image servie à un jeton court.
//     Limite à connaître : aucun site ne peut empêcher de photographier l'écran ; le filigrane rend la copie attribuable.
//   - LOT 506 : explication audio (la voix clonée du formateur lit la transcription, sinon son vocal d'origine), illustration
//     (image ou vidéo générée par IA) affichable à la place du contenu, transcription dans « À retenir ».
import { useCallback, useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { adresseMedia, centreApi, duree, messageErreur, progressionEnPartant } from "./centreApi";
import { Attente, BoutonIcone, Modale, Pico } from "./outils";
import { MediaAnnote } from "./Annotations";

export default function Lecteur({ contenu, fermer }) {
  const [acces, setAcces] = useState(null);                 // jeton de lecture, position de reprise, filigrane
  const [page, setPage] = useState(1);                      // page affichée d'un PDF
  const [masque, setMasque] = useState(false);              // vrai quand la page n'est plus au premier plan
  const [notes, setNotes] = useState(false);                // fenêtre « points d'attention » de ce contenu
  const [illustration, setIllustration] = useState(false);  // vrai : la scène montre l'illustration au lieu du contenu
  const media = useRef(null);                               // balise <video> ou <audio>
  const etat = useRef({ position: 0, duree: 0, termine: false, sale: false });   // dernière progression connue (pour la fermeture)
  const media_type = contenu.type === "video" || contenu.type === "audio";

  // Envoie la progression au serveur (silencieux : c'est un enregistrement automatique, annoncé dans la barre du lecteur)
  const enregistrer = useCallback(async (corps) => {
    etat.current = { ...etat.current, ...corps, sale: false };
    try { await centreApi.post(`/centre/contenus/${contenu.id}/progression`, corps); } catch { etat.current.sale = true; }
  }, [contenu.id]);

  // Ouverture : jeton de lecture + endroit où l'on s'était arrêté
  useEffect(() => {
    let annule = false;
    centreApi.get(`/centre/contenus/${contenu.id}/acces`).then((r) => {
      if (annule) return;
      setAcces(r.data);
      if (contenu.type === "pdf") {
        const p = Math.max(1, Math.min(r.data.pages || 1, Math.round(r.data.position) || 1));
        setPage(p);
        enregistrer({ position: p, duree: r.data.pages, termine: false });
        if (p > 1) toast(`Reprise à la page ${p}.`);
      } else if (contenu.type === "image" || contenu.type === "texte") {
        enregistrer({ position: 1, duree: 1, termine: true });      // vu = terminé
      }
    }).catch((e) => { toast.error(messageErreur(e, "Ce contenu ne s'ouvre pas.")); fermer(false); });
    return () => { annule = true; };
  }, [contenu.id, contenu.type, enregistrer, fermer]);

  // Vidéo / son : position notée toutes les 10 secondes pendant la lecture
  useEffect(() => {
    if (!media_type || !acces) return undefined;
    const minuterie = setInterval(() => {
      const m = media.current;
      if (m && !m.paused && !m.ended) enregistrer({ position: m.currentTime, duree: m.duration || 0, termine: false });
    }, 10000);
    return () => clearInterval(minuterie);
  }, [media_type, acces, enregistrer]);

  // Page qui passe en arrière-plan ou perd le focus : lecture suspendue, contenu masqué
  useEffect(() => {
    const suspendre = () => { setMasque(true); media.current?.pause(); };
    const reprendre = () => { if (!document.hidden) setMasque(false); };
    const visible = () => (document.hidden ? suspendre() : reprendre());
    window.addEventListener("blur", suspendre);
    window.addEventListener("focus", reprendre);
    document.addEventListener("visibilitychange", visible);
    return () => {
      window.removeEventListener("blur", suspendre);
      window.removeEventListener("focus", reprendre);
      document.removeEventListener("visibilitychange", visible);
    };
  }, []);

  // Fermeture de l'onglet ou du lecteur : la dernière position part quand même
  useEffect(() => {
    const partir = () => {
      const m = media.current;
      if (m && m.currentTime > 0) progressionEnPartant(contenu.id, { position: m.currentTime, duree: m.duration || 0, termine: m.ended });
    };
    window.addEventListener("pagehide", partir);
    return () => { window.removeEventListener("pagehide", partir); partir(); };
  }, [contenu.id]);

  // Vidéo / son prêt : on se replace où l'on s'était arrêté
  const pret = () => {
    const m = media.current;
    if (!m || !acces) return;
    const p = Number(acces.position) || 0;
    if (p > 5 && (!m.duration || p < m.duration - 3)) {
      m.currentTime = p;
      toast(`Reprise à ${duree(p)}.`);
    }
  };
  const noter = (termine = false) => {
    const m = media.current;
    if (m) enregistrer({ position: m.currentTime, duree: m.duration || 0, termine });
  };
  const allerPage = (p) => {
    const cible = Math.max(1, Math.min(acces.pages, p));
    setPage(cible);
    enregistrer({ position: cible, duree: acces.pages, termine: cible >= acces.pages });
  };
  const quitter = () => { if (media_type) noter(media.current?.ended); fermer(true); };

  const aDesNotes = !!(contenu.explication || contenu.points?.length || acces?.transcription);
  const adresse = acces && contenu.type !== "texte" ? adresseMedia(contenu.id, acces.jeton, contenu.type === "pdf" ? page : 0) : "";
  const interdire = (e) => e.preventDefault();

  return (
    <div className={`lecteur ${masque ? "masque" : ""}`} role="dialog" aria-modal="true" aria-label={contenu.titre}>
      <div className="lecteur-barre">
        <BoutonIcone nom="retour" titre="Fermer le lecteur (votre progression est enregistrée)" onClick={quitter} />
        <b>{contenu.titre}</b>
        <span className="info"><Pico nom="enregistrer" taille={13} /> progression enregistrée automatiquement</span>
        {acces?.illustration && <BoutonIcone nom={illustration ? contenu.type : "illustration"} titre={illustration ? "Revenir au contenu" : "Voir l'illustration de ce contenu"} variante={illustration ? "" : "violet"}
                                             onClick={() => { media.current?.pause(); setIllustration((x) => !x); }} />}
        {aDesNotes && <BoutonIcone nom="attention" titre="Explication et points d'attention de ce contenu" onClick={() => setNotes(true)} />}
      </div>
      <div className="scene" onContextMenu={interdire} onDragStart={interdire} onCopy={interdire}>
        {!acces ? <Attente texte="Patientez… ouverture du contenu" /> : illustration ? (
          <>
            {acces.illustration === "video"
              ? <video src={adresseMedia(contenu.id, acces.jeton, 0, "illustration")} controls autoPlay playsInline controlsList="nodownload noremoteplayback" disablePictureInPicture disableRemotePlayback />
              : <img src={adresseMedia(contenu.id, acces.jeton, 0, "illustration")} alt={`Illustration : ${contenu.titre}`} draggable={false} />}
            <div className="filigrane" aria-hidden="true">{Array.from({ length: 40 }, (_, i) => <span key={i}>{acces.filigrane}</span>)}</div>
          </>
        ) : (
          <>
            {contenu.type === "video" && (
              // Lot 506 : les annotations du formateur (flèches, cadres, numéros…) apparaissent par-dessus, au moment prévu
              <MediaAnnote type="video" mediaRef={media} src={adresse} annotations={acces.annotations} controls playsInline preload="metadata" controlsList="nodownload noremoteplayback"
                           disablePictureInPicture disableRemotePlayback onLoadedMetadata={pret} onPause={() => noter(false)} onEnded={() => noter(true)} />
            )}
            {contenu.type === "audio" && (
              <audio ref={media} src={adresse} controls preload="metadata" controlsList="nodownload noremoteplayback" onLoadedMetadata={pret} onPause={() => noter(false)} onEnded={() => noter(true)} />
            )}
            {contenu.type === "image" && <MediaAnnote type="image" src={adresse} annotations={acces.annotations} alt={contenu.titre} />}
            {contenu.type === "pdf" && <img src={adresse} alt={`Page ${page}`} draggable={false} />}
            {contenu.type === "texte" && <div className="texte-contenu">{acces.texte}</div>}
            {/* Filigrane : nom de l'apprenant et numéro masqué, répétés sur toute la scène */}
            <div className="filigrane" aria-hidden="true">{Array.from({ length: 40 }, (_, i) => <span key={i}>{acces.filigrane}</span>)}</div>
          </>
        )}
        {masque && <div className="voile"><div><Pico nom="bouclier" taille={34} /><p>Lecture suspendue : revenez sur cette page pour continuer.</p></div></div>}
      </div>
      {acces?.audio && (
        <div className="lecteur-pied">
          <Pico nom="voix" /><span>{acces.audio === "narration" ? "Explication lue par le formateur" : "Explication audio du formateur"}</span>
          <audio src={adresseMedia(contenu.id, acces.jeton, 0, acces.audio)} controls preload="none" controlsList="nodownload noremoteplayback" style={{ height: 36, maxWidth: "60vw" }} />
        </div>
      )}
      {acces && contenu.type === "pdf" && !illustration && (
        <div className="lecteur-pied">
          <BoutonIcone nom="precedent" titre="Page précédente" onClick={() => allerPage(page - 1)} disabled={page <= 1} style={{ color: "#fff" }} />
          <span>Page {page} / {acces.pages}</span>
          <BoutonIcone nom="suivant" titre="Page suivante" onClick={() => allerPage(page + 1)} disabled={page >= acces.pages} style={{ color: "#fff" }} />
        </div>
      )}
      {notes && (
        <Modale titre="À retenir de ce contenu" fermer={() => setNotes(false)}>
          {contenu.explication && <p style={{ margin: 0 }}>{contenu.explication}</p>}
          {contenu.points?.length > 0 && <ul className="points">{contenu.points.map((p, i) => <li key={i}><Pico nom="attention" taille={16} />{p}</li>)}</ul>}
          {acces?.transcription && <><h3 style={{ margin: "8px 0 0" }}><Pico nom="micro" /> Ce qui est dit</h3><p style={{ margin: 0, whiteSpace: "pre-wrap", maxHeight: "40dvh", overflow: "auto" }}>{acces.transcription}</p></>}
        </Modale>
      )}
    </div>
  );
}
