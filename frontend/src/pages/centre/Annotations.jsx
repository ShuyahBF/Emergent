// Annotations.jsx — Lot 506 : annotations posées sur une vidéo ou une image du centre de formations.
//   - CoucheAnnotations : dessine les formes PAR-DESSUS le média (le fichier n'est jamais modifié). Coordonnées de 0 à 1 dans
//     l'image ; sur une vidéo, une forme n'apparaît qu'entre son « début » et sa « fin » (en secondes).
//   - EditeurAnnotations : le super-administrateur pose flèches, cadres, cercles, numéros et textes, comme dans l'annotateur
//     d'images du Centre de Messagerie ; sur une vidéo, chaque forme part du moment affiché et dure 5 secondes (modifiable).
// Souris, doigt et stylet (événements « pointer »). Aucune dépendance : un calque SVG au-dessus du média.
import { useCallback, useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { adresseMedia, centreApi, duree as dureeLisible, messageErreur } from "./centreApi";
import { Attente, Bouton, BoutonIcone, Pico } from "./outils";

export const COULEURS = ["#ef4444", "#facc15", "#22c55e", "#3b82f6", "#111827", "#ffffff"];
// Facteurs de taille du texte des annotations (1 petit … 4 très grand ; 2 = taille d'origine)
export const FACTEURS_TEXTE = { 1: 0.7, 2: 1, 3: 1.6, 4: 2.4 };
export const OUTILS = [["fleche", "Flèche", "fleche"], ["cadre", "Cadre", "cadre"], ["cercle", "Cercle", "cercle"], ["numero", "Numéro", "numero"], ["texte", "Texte", "texte"]];

/** Mesure la taille affichée d'un élément (le calque suit le média : chargement de l'image, fenêtre redimensionnée).
 *  Rend [référence à poser sur l'élément, { l, h }] ; l'élément peut n'apparaître qu'après le chargement. */
function useTaille() {
  const [el, setEl] = useState(null);
  const [t, setT] = useState({ l: 0, h: 0 });
  useEffect(() => {
    if (!el) return undefined;
    const mesurer = () => setT({ l: el.clientWidth, h: el.clientHeight });
    mesurer();
    const obs = new ResizeObserver(mesurer);
    obs.observe(el);
    return () => obs.disconnect();
  }, [el]);
  return [setEl, t, el];
}

/** Une forme, en pixels du média affiché. `unite` = épaisseur de base proportionnelle à la taille du média. */
function Forme({ a, l, h, unite, choisie }) {
  const x1 = a.x1 * l, y1 = a.y1 * h, x2 = a.x2 * l, y2 = a.y2 * h;
  const ep = unite * (a.epaisseur || 2);
  const halo = { stroke: "rgba(0,0,0,.45)", strokeWidth: ep + unite * 1.4, fill: "none", strokeLinecap: "round", strokeLinejoin: "round" };
  const trait = { stroke: a.couleur, strokeWidth: ep, fill: "none", strokeLinecap: "round", strokeLinejoin: "round" };
  const marque = choisie ? <rect x={Math.min(x1, x2) - 6} y={Math.min(y1, y2) - 6} width={Math.abs(x2 - x1) + 12} height={Math.abs(y2 - y1) + 12} fill="none" stroke="#f6a35b" strokeDasharray="6 4" strokeWidth={2} /> : null;
  if (a.forme === "fleche") {
    const ang = Math.atan2(y2 - y1, x2 - x1), pointe = ep * 4 + 8;
    const p1 = [x2 - pointe * Math.cos(ang - 0.45), y2 - pointe * Math.sin(ang - 0.45)];
    const p2 = [x2 - pointe * Math.cos(ang + 0.45), y2 - pointe * Math.sin(ang + 0.45)];
    const d = `M${x1},${y1} L${x2},${y2} M${p1[0]},${p1[1]} L${x2},${y2} L${p2[0]},${p2[1]}`;
    return <g><path d={d} {...halo} /><path d={d} {...trait} />{marque}</g>;
  }
  if (a.forme === "cadre") {
    const r = { x: Math.min(x1, x2), y: Math.min(y1, y2), width: Math.abs(x2 - x1), height: Math.abs(y2 - y1), rx: unite * 2 };
    return <g><rect {...r} {...halo} /><rect {...r} {...trait} />{marque}</g>;
  }
  if (a.forme === "cercle") {
    const e = { cx: (x1 + x2) / 2, cy: (y1 + y2) / 2, rx: Math.abs(x2 - x1) / 2, ry: Math.abs(y2 - y1) / 2 };
    return <g><ellipse {...e} {...halo} /><ellipse {...e} {...trait} />{marque}</g>;
  }
  if (a.forme === "numero") {
    const r = unite * 9;
    const sombre = a.couleur === "#ffffff" || a.couleur === "#facc15";
    return <g><circle cx={x1} cy={y1} r={r} fill={a.couleur} stroke="rgba(0,0,0,.5)" strokeWidth={unite} />
      <text x={x1} y={y1} textAnchor="middle" dominantBaseline="central" fontSize={r * 1.15} fontWeight="700" fill={sombre ? "#111827" : "#fff"} fontFamily="Montserrat, Arial, sans-serif">{a.numero}</text>
      {choisie && <circle cx={x1} cy={y1} r={r + 6} fill="none" stroke="#f6a35b" strokeDasharray="6 4" strokeWidth={2} />}</g>;
  }
  // texte : étiquette lisible (fond sombre transparent sous le texte de couleur)
  // taille du texte : 1 petit, 2 moyen (défaut), 3 grand, 4 très grand
  const taille = unite * 9 * (FACTEURS_TEXTE[a.taille] || 1);
  const largeur = (a.texte || "").length * taille * 0.58 + taille;
  return <g><rect x={x1 - taille * 0.5} y={y1 - taille * 0.95} width={largeur} height={taille * 1.5} rx={taille * 0.3} fill="rgba(17,24,39,.72)" />
    <text x={x1} y={y1} fontSize={taille} fontWeight="700" fill={a.couleur === "#111827" ? "#fff" : a.couleur} fontFamily="Montserrat, Arial, sans-serif" dominantBaseline="middle" dy={-taille * 0.2}>{a.texte}</text>
    {choisie && <rect x={x1 - taille * 0.5 - 4} y={y1 - taille * 0.95 - 4} width={largeur + 8} height={taille * 1.5 + 8} fill="none" stroke="#f6a35b" strokeDasharray="6 4" strokeWidth={2} />}</g>;
}

/** Calque SVG posé exactement sur le média. `temps` = position de la vidéo (null pour une image : tout est montré). */
export function CoucheAnnotations({ annotations, temps = null, l, h, choisie = null, enfant = null, ...reste }) {
  if (!l || !h) return null;
  const unite = Math.max(1.2, Math.min(l, h) / 260);
  const visibles = (annotations || []).filter((a) => temps === null || a.debut === undefined || (temps >= a.debut && temps < a.fin));
  return (
    <svg className="couche-annotations" width={l} height={h} viewBox={`0 0 ${l} ${h}`} aria-hidden="true" {...reste}>
      {visibles.map((a) => <Forme key={a.id} a={a} l={l} h={h} unite={unite} choisie={choisie === a.id} />)}
      {enfant}
    </svg>
  );
}

/** Média (vidéo ou image) avec son calque d'annotations, pour le lecteur de l'apprenant. */
export function MediaAnnote({ type, src, annotations, mediaRef, filigrane, ...proprietes }) {
  const [boite, taille] = useTaille();
  const [temps, setTemps] = useState(0);
  const a = annotations?.length ? annotations : null;
  return (
    <div className="media-annote" ref={boite}>
      {type === "video"
        ? <video ref={mediaRef} src={src} {...proprietes} onTimeUpdate={(e) => { setTemps(e.currentTarget.currentTime); proprietes.onTimeUpdate?.(e); }} onSeeked={(e) => setTemps(e.currentTarget.currentTime)} />
        : <img src={src} draggable={false} {...proprietes} alt={proprietes.alt || ""} />}
      {a && <CoucheAnnotations annotations={a} temps={type === "video" ? temps : null} l={taille.l} h={taille.h} />}
    </div>
  );
}

const nouvelId = () => Math.random().toString(36).slice(2, 10);

/** Éditeur plein écran du super-administrateur. */
export function EditeurAnnotations({ contenu, fermer }) {
  const [acces, setAcces] = useState(null);
  const [liste, setListe] = useState([]);                   // formes en cours d'édition
  const [outil, setOutil] = useState("fleche");             // outil actif ; "" = aucun (la vidéo se manipule normalement)
  const [couleur, setCouleur] = useState(COULEURS[0]);
  const [epaisseur, setEpaisseur] = useState(2);
  const [tailleTexte, setTailleTexte] = useState(2);       // taille du texte (1 à 4)
  const [choisie, setChoisie] = useState(null);             // forme sélectionnée (liste ou clic)
  const [trace, setTrace] = useState(null);                 // forme en train d'être dessinée
  const [temps, setTemps] = useState(0);
  const [dureeVideo, setDureeVideo] = useState(0);
  const [modifie, setModifie] = useState(false);
  const [envoi, setEnvoi] = useState(false);
  const [boite, taille, boiteEl] = useTaille();
  const video = useRef(null);
  const estVideo = contenu.type === "video";

  useEffect(() => {
    centreApi.get(`/centre/contenus/${contenu.id}/acces`).then((r) => { setAcces(r.data); setListe(r.data.annotations || []); })
      .catch((e) => { toast.error(messageErreur(e, "Ce contenu ne s'ouvre pas.")); fermer(); });
  }, [contenu.id, fermer]);

  const changer = useCallback((f) => { setListe(f); setModifie(true); }, []);
  const position = (e) => {
    const r = boiteEl.getBoundingClientRect();
    return { x: Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)), y: Math.min(1, Math.max(0, (e.clientY - r.top) / r.height)) };
  };
  const moment = () => (estVideo ? { debut: Math.round((video.current?.currentTime || 0) * 10) / 10, fin: Math.round(((video.current?.currentTime || 0) + 5) * 10) / 10 } : {});

  const appuyer = (e) => {
    if (!outil) return;
    e.preventDefault();
    video.current?.pause();
    const p = position(e);
    const base = { id: nouvelId(), forme: outil, x1: p.x, y1: p.y, x2: p.x, y2: p.y, couleur, epaisseur, ...moment() };
    if (outil === "numero") {
      const n = liste.filter((a) => a.forme === "numero").reduce((m, a) => Math.max(m, a.numero || 0), 0) + 1;
      changer([...liste, { ...base, numero: n }]);
      setChoisie(base.id);
      return;
    }
    if (outil === "texte") {
      const t = window.prompt("Texte à afficher (120 caractères au plus) :", "");
      if (t && t.trim()) { changer([...liste, { ...base, taille: tailleTexte, texte: t.trim().slice(0, 120) }]); setChoisie(base.id); }
      return;
    }
    e.currentTarget.setPointerCapture?.(e.pointerId);
    setTrace(base);
  };
  const glisser = (e) => { if (trace) { const p = position(e); setTrace((t) => ({ ...t, x2: p.x, y2: p.y })); } };
  const lacher = () => {
    if (!trace) return;
    const assez = Math.abs(trace.x2 - trace.x1) + Math.abs(trace.y2 - trace.y1) > 0.015;   // un simple clic ne crée pas de forme
    if (assez) { changer([...liste, trace]); setChoisie(trace.id); }
    setTrace(null);
  };

  const corriger = (id, morceau) => changer(liste.map((a) => (a.id === id ? { ...a, ...morceau } : a)));
  const retirer = (id) => { changer(liste.filter((a) => a.id !== id)); if (choisie === id) setChoisie(null); };
  const aller = (s_) => { if (video.current) { video.current.currentTime = s_; setTemps(s_); } };

  const enregistrer = async () => {
    setEnvoi(true);
    toast("Enregistrement des annotations en cours…");
    try {
      const r = await centreApi.put(`/centre/admin/contenus/${contenu.id}/annotations`, { annotations: liste, duree: dureeVideo || null });
      setListe(r.data.annotations);
      setModifie(false);
      toast.success(`${r.data.nombre} annotation(s) enregistrée(s) : les apprenants les verront ${estVideo ? "au moment prévu" : "sur l'image"}.`);
    } catch (e) { toast.error(messageErreur(e)); } finally { setEnvoi(false); }
  };
  const quitter = () => { if (!modifie || window.confirm("Des annotations sont modifiées et non enregistrées. Fermer quand même ?")) fermer(); };

  const visibles = estVideo ? liste.filter((a) => temps >= a.debut && temps < a.fin) : liste;
  const adresse = acces ? adresseMedia(contenu.id, acces.jeton) : "";
  const choix = liste.find((a) => a.id === choisie);

  return (
    <div className="lecteur editeur-annotations" role="dialog" aria-modal="true" aria-label={`Annoter ${contenu.titre}`}>
      <div className="lecteur-barre">
        <BoutonIcone nom="retour" titre="Fermer l'éditeur d'annotations" onClick={quitter} />
        <b>Annoter : {contenu.titre}</b>
        <span className="info">{modifie ? <><Pico nom="alerte" taille={13} /> modifié, non enregistré</> : <><Pico nom="ok" taille={13} /> enregistré</>}</span>
        <BoutonIcone nom="enregistrer" titre="Enregistrer les annotations" variante="vert" onClick={enregistrer} disabled={!modifie || envoi} />
      </div>
      {/* Outils : formes, couleurs, épaisseur (pictogrammes avec info-bulle) */}
      <div className="barre-outils" role="toolbar" aria-label="Outils d'annotation">
        <BoutonIcone nom="main" titre="Aucun outil : manipuler la vidéo" variante={!outil ? "accent" : ""} onClick={() => setOutil("")} />
        {OUTILS.map(([cle, libelle, pico]) => <BoutonIcone key={cle} nom={pico} titre={libelle} variante={outil === cle ? "accent" : ""} onClick={() => setOutil(cle)} />)}
        <span className="separateur" />
        {COULEURS.map((c) => <button key={c} type="button" className={`pastille-couleur ${couleur === c ? "active" : ""}`} style={{ background: c }} title={`Couleur ${c}`} aria-label={`Couleur ${c}`}
                                     onClick={() => { setCouleur(c); if (choix) corriger(choix.id, { couleur: c }); }} />)}
        <span className="separateur" />
        <select value={epaisseur} onChange={(e) => { const v = Number(e.target.value); setEpaisseur(v); if (choix) corriger(choix.id, { epaisseur: v }); }} aria-label="Épaisseur du trait">
          <option value={1}>Trait fin</option><option value={2}>Trait moyen</option><option value={3}>Trait épais</option>
        </select>
        {/* Taille du texte : s'applique aux nouveaux textes et au texte sélectionné */}
        <select value={choix?.forme === "texte" ? (choix.taille || 2) : tailleTexte}
                onChange={(e) => { const v = Number(e.target.value); setTailleTexte(v); if (choix?.forme === "texte") corriger(choix.id, { taille: v }); }}
                aria-label="Taille du texte" title="Taille du texte">
          <option value={1}>Texte petit</option><option value={2}>Texte moyen</option><option value={3}>Texte grand</option><option value={4}>Texte très grand</option>
        </select>
      </div>
      <div className="editeur-corps">
        <div className="scene">
          {!acces ? <Attente texte="Patientez… ouverture du média" /> : (
            <div className="media-annote" ref={boite}>
              {estVideo
                ? <video ref={video} src={adresse} controls={!outil} playsInline preload="metadata" controlsList="nodownload noremoteplayback" disablePictureInPicture
                         onLoadedMetadata={(e) => setDureeVideo(e.currentTarget.duration || 0)} onTimeUpdate={(e) => setTemps(e.currentTarget.currentTime)} onSeeked={(e) => setTemps(e.currentTarget.currentTime)} />
                : <img src={adresse} alt={contenu.titre} draggable={false} />}
              <CoucheAnnotations annotations={trace ? [...visibles, trace] : visibles} l={taille.l} h={taille.h} choisie={choisie}
                                 style={{ pointerEvents: outil ? "auto" : "none", cursor: outil ? "crosshair" : "default", touchAction: "none" }}
                                 onPointerDown={appuyer} onPointerMove={glisser} onPointerUp={lacher} onPointerCancel={() => setTrace(null)} />
            </div>
          )}
        </div>
        <aside className="liste-annotations">
          {estVideo && (
            <div className="actions" style={{ justifyContent: "center" }}>
              <BoutonIcone nom="precedent" titre="Reculer de 5 secondes" onClick={() => aller(Math.max(0, temps - 5))} />
              <span className="chip">{dureeLisible(temps)} / {dureeLisible(dureeVideo)}</span>
              <BoutonIcone nom={video.current?.paused === false ? "pause" : "lire"} titre="Lecture / pause" onClick={() => (video.current?.paused ? video.current.play() : video.current?.pause())} />
              <BoutonIcone nom="suivant" titre="Avancer de 5 secondes" onClick={() => aller(Math.min(dureeVideo || 0, temps + 5))} />
            </div>
          )}
          <p className="aide" style={{ margin: 0 }}>{estVideo ? "Placez la vidéo au bon moment, choisissez un outil puis dessinez : la forme apparaît à ce moment pendant 5 secondes (modifiable ci-dessous)." : "Choisissez un outil puis dessinez sur l'image."}</p>
          {liste.length === 0 ? <p className="vide" style={{ padding: 8 }}>Aucune annotation.</p> : liste.map((a) => (
            <div key={a.id} className={`ligne-annotation ${choisie === a.id ? "ligne-selectionnee" : ""}`} onClick={() => { setChoisie(a.id); if (estVideo) aller(a.debut); }}>
              <span className="pastille-couleur" style={{ background: a.couleur }} />
              <span style={{ flex: 1, minWidth: 0 }}><b>{OUTILS.find((o) => o[0] === a.forme)?.[1]}{a.forme === "numero" ? ` ${a.numero}` : ""}</b>{a.forme === "texte" ? ` · ${a.texte}` : ""}
                {estVideo && (
                  <span className="moments" onClick={(e) => e.stopPropagation()}>
                    de <input type="number" min={0} step={0.5} value={a.debut} aria-label="Apparition (secondes)" onChange={(e) => corriger(a.id, { debut: Math.max(0, Number(e.target.value) || 0) })} />
                    à <input type="number" min={0} step={0.5} value={a.fin} aria-label="Disparition (secondes)" onChange={(e) => corriger(a.id, { fin: Math.max(0, Number(e.target.value) || 0) })} /> s
                    <BoutonIcone nom="duree" titre="Faire apparaître à partir du moment affiché" taille={14} onClick={() => corriger(a.id, { debut: Math.round(temps * 10) / 10, fin: Math.round((temps + Math.max(0.5, a.fin - a.debut)) * 10) / 10 })} />
                  </span>
                )}
              </span>
              <BoutonIcone nom="supprimer" titre="Supprimer cette annotation" variante="danger" taille={15} onClick={(e) => { e.stopPropagation(); retirer(a.id); }} />
            </div>
          ))}
          <div className="actions boutons-distincts">
            <Bouton nom="enregistrer" variante="primaire" onClick={enregistrer} disabled={!modifie || envoi}>Enregistrer</Bouton>
            {liste.length > 0 && <Bouton nom="supprimer" variante="danger" onClick={() => window.confirm("Effacer toutes les annotations ?") && changer([])}>Tout effacer</Bouton>}
            <Bouton nom="fermer" onClick={quitter}>Fermer</Bouton>
          </div>
        </aside>
      </div>
    </div>
  );
}
