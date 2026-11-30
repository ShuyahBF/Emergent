// outils.jsx — Lot 504 : briques d'interface du centre de formations (même vocabulaire visuel que GeMAO).
// Pictogrammes (règle 15), boutons ronds à pictogramme seul (règle du 27/11/2026), fenêtre modale dimensionnée (règle 11),
// champ secret avec œil (règle 22), en-tête de colonne triable (règle 19), avatars proposés, jauge d'attente.
import { useEffect, useState } from "react";
import {
  ArrowLeft, ArrowDown, ArrowUp, ArrowUpDown, AudioLines, BadgeCheck, Banknote, BookOpen, Bot, Brain, Building2, CalendarClock, Check, ChevronLeft, ChevronRight, CircleCheck, CircleUser, CircleX,
  ClipboardCheck, Cloud, Cog, Compass, DoorOpen, Eye, EyeOff, FileText, Film, Fingerprint, Flame, Flower2, FolderOpen, Gem, GraduationCap, Heart, Hourglass,
  Image as ImageIcone, KeyRound, Leaf, Lightbulb, Link2, ListChecks, Lock, LogIn, LogOut, Mail, Menu, MessageCircle, Moon, Mountain, Pencil, Play, Plus, Presentation,
  RefreshCw, Rocket, Mic, Volume2, ImagePlus, Wifi, Route, Ban, CalendarPlus, Download, ChartColumnBig, Activity, UserCheck, Hand, Pause, PenTool, MoveUpRight, Square, Hash, Save, Send, Settings, ShieldCheck, Smartphone, Search, Sparkles, Star, Sun, Trash2, TreePalm, TriangleAlert, Upload, UserPlus, Users, X, Zap, Circle, Type,
} from "lucide-react";

// Un nom français par pictogramme : les écrans disent « reprendre », « evaluation », jamais le nom technique de l'icône
const ICONES = {
  accueil: GraduationCap, salle: DoorOpen, tiroir: FolderOpen, compte: CircleUser, admin: Settings, retour: ArrowLeft, ok: CircleCheck, non: CircleX, valide: BadgeCheck,
  voir: Eye, masquer: EyeOff, empreinte: Fingerprint, cle: KeyRound, lien: Link2, entrer: LogIn, sortir: LogOut, courrier: Mail, menu: Menu, whatsapp: MessageCircle,
  lire: Play, ajouter: Plus, actualiser: RefreshCw, enregistrer: Save, envoyer: Send, bouclier: ShieldCheck, telephone: Smartphone, supprimer: Trash2, fermer: X,
  video: Film, audio: AudioLines, image: ImageIcone, pdf: FileText, texte: Type, evaluation: ClipboardCheck, reponses: ListChecks, liluvine: Bot, ia: Sparkles,
  attention: Lightbulb, modifier: Pencil, deposer: Upload, apprenants: Users, inscrire: UserPlus, alerte: TriangleAlert, contenus: BookOpen, precedent: ChevronLeft,
  suivant: ChevronRight, coche: Check, attente: Hourglass, formation: GraduationCap, demonstration: Compass, presentation: Presentation, difficulte: Brain, reglage: Cog,
  cadenas: Lock, paiement: Banknote, client: Building2, duree: CalendarClock,
  // Lot 506 : statistiques, vocal, voix clonée, illustration IA, présence, parcours, décisions d'accès, export
  stats: ChartColumnBig, micro: Mic, voix: Volume2, illustration: ImagePlus, enligne: Wifi, parcours: Route, revoquer: Ban,
  prolonger: CalendarPlus, exporter: Download, activite: Activity, retablir: UserCheck,
  chercher: Search,
  annoter: PenTool, fleche: MoveUpRight, cadre: Square, cercle: Circle, numero: Hash, main: Hand, pause: Pause,
};

export function Pico({ nom, taille = 18, ...reste }) {
  const Icone = ICONES[nom] || Circle;
  return <Icone size={taille} strokeWidth={1.75} aria-hidden="true" {...reste} />;
}

/** Bouton ROND à pictogramme seul : info-bulle (title) et libellé d'accessibilité (aria-label) obligatoires. */
export function BoutonIcone({ nom, titre, variante = "", className = "", type = "button", taille = 18, ...reste }) {
  return <button type={type} className={`bi ${variante} ${className}`.trim()} title={titre} aria-label={titre} {...reste}><Pico nom={nom} taille={taille} /></button>;
}

/** Bouton « pilule » compact (pictogramme + libellé court), pour les actions qui demandent une légende. */
export function Bouton({ nom, children, variante = "", type = "button", ...reste }) {
  return <button type={type} className={`btn ${variante}`} {...reste}>{nom && <Pico nom={nom} taille={16} />}{children}</button>;
}

/** Jauge circulaire « Patientez… » (règle « Attentes et chargements »). */
export function Attente({ texte = "Patientez…" }) {
  return <div className="attente" role="status" aria-live="polite"><span className="jauge" />{texte}</div>;
}

/** Fenêtre modale UNIQUE du centre : 28 rem (36 rem si `large`), 85 % de la hauteur au plus, défilement dedans, « Fermer » toujours présent. */
export function Modale({ titre, large = false, fermer, children }) {
  // Touche Échap = fermer
  useEffect(() => {
    const touche = (e) => { if (e.key === "Escape") fermer(); };
    document.addEventListener("keydown", touche);
    return () => document.removeEventListener("keydown", touche);
  }, [fermer]);
  return (
    <div className="fenetre" role="dialog" aria-modal="true" aria-label={titre} onMouseDown={(e) => { if (e.target === e.currentTarget) fermer(); }}>
      <div className={`modale ${large ? "large" : ""}`}>
        <BoutonIcone nom="fermer" titre="Fermer" className="fermer" onClick={fermer} />
        <div className="carte"><h3>{titre}</h3>{children}</div>
      </div>
    </div>
  );
}

/** Saisie secrète (mot de passe) : masquée par défaut, pictogramme œil dans le champ (règle 22). */
export function ChampSecret({ value, onChange, placeholder = "Mot de passe", autoComplete = "current-password", ...reste }) {
  const [visible, setVisible] = useState(false);
  return (
    <div className="champ-secret">
      <input type={visible ? "text" : "password"} value={value} onChange={onChange} placeholder={placeholder} autoComplete={autoComplete} {...reste} />
      <BoutonIcone nom={visible ? "masquer" : "voir"} titre={visible ? "Masquer la saisie" : "Afficher la saisie"} onClick={() => setVisible((v) => !v)} />
    </div>
  );
}

/** En-tête de colonne TRIABLE : ▲ croissant, ▼ décroissant, ⇅ non triée (règle 19). `tri` et `basculer` viennent de useTri (lib/tri.js). */
export function ThTri({ cle, tri, basculer, nombre = false, children }) {
  const actif = tri?.cle === cle;
  const Fleche = !actif ? ArrowUpDown : tri.sens === "asc" ? ArrowUp : ArrowDown;
  return (
    <th className={`triable ${actif ? "actif" : ""} ${nombre ? "nombre" : ""}`} onClick={() => basculer(cle)} aria-sort={actif ? (tri.sens === "asc" ? "ascending" : "descending") : "none"}>
      {children} <Fleche size={12} aria-hidden="true" style={{ verticalAlign: "middle", opacity: actif ? 1 : .45 }} />
    </th>
  );
}

// ---------------------------------------------------------------------------------------------------------------------------
// Avatars proposés : une couleur + un pictogramme (dessinés par le site, aucun fichier à charger). Mêmes identifiants que le serveur.
// ---------------------------------------------------------------------------------------------------------------------------
const DESSINS = [
  ["#e8710a", Sun], ["#1d63c4", Rocket], ["#12805c", Leaf], ["#6d3fc4", Star], ["#c0392b", Flame], ["#0e7490", Cloud], ["#b7791f", Zap], ["#be185d", Heart],
  ["#374151", Moon], ["#15803d", TreePalm], ["#7c2d12", Mountain], ["#4338ca", Gem], ["#a21caf", Flower2], ["#0f766e", Compass], ["#b45309", Lightbulb], ["#1e3a8a", Sparkles],
];

export function Avatar({ id, taille = 38 }) {
  const n = Math.max(1, Math.min(DESSINS.length, parseInt(String(id || "").replace(/\D/g, ""), 10) || 1));
  const [couleur, Dessin] = DESSINS[n - 1];
  return (
    <span style={{ width: taille, height: taille, borderRadius: "50%", background: couleur, color: "#fff", display: "grid", placeItems: "center" }} aria-hidden="true">
      <Dessin size={Math.round(taille * 0.52)} strokeWidth={1.75} />
    </span>
  );
}

/** Choix d'un avatar parmi ceux proposés. */
export function ChoixAvatar({ avatars, valeur, choisir }) {
  return (
    <div className="choix-avatars" role="group" aria-label="Choisir un avatar">
      {avatars.map((a, i) => (
        <button type="button" key={a} aria-pressed={valeur === a} title={`Avatar ${i + 1}`} aria-label={`Avatar ${i + 1}`} onClick={() => choisir(a)}><Avatar id={a} taille={50} /></button>
      ))}
    </div>
  );
}

/** Choix de plusieurs logiciels : LISTE DÉROULANTE (la liste peut dépasser dix éléments) + puces des éléments retenus, retirables. */
export function ChoixLogiciels({ libelle, options, valeurs, changer }) {
  const restants = options.filter((o) => !valeurs.includes(o));
  return (
    <label className="champ">{libelle}
      <select value="" onChange={(e) => { if (e.target.value) changer([...valeurs, e.target.value]); }} disabled={!restants.length}>
        <option value="">{options.length ? (restants.length ? "Choisir dans la liste…" : "Tous les logiciels sont choisis") : "Aucun logiciel publié pour le moment"}</option>
        {restants.map((o) => <option key={o} value={o}>{o}</option>)}
      </select>
      {valeurs.length > 0 && (
        <span className="puces">
          {valeurs.map((v) => (
            <span className="puce" key={v}>{v}<button type="button" title={`Retirer ${v}`} aria-label={`Retirer ${v}`} onClick={(e) => { e.preventDefault(); changer(valeurs.filter((x) => x !== v)); }}><X size={13} /></button></span>
          ))}
        </span>
      )}
    </label>
  );
}

/** Barre d'avancement d'un contenu ou d'un tiroir (0 à 100). */
export function BarreAvancement({ pourcentage }) {
  return <div className={`barre-av ${pourcentage >= 100 ? "fini" : ""}`} role="progressbar" aria-valuenow={pourcentage} aria-valuemin={0} aria-valuemax={100}><i style={{ width: `${pourcentage}%` }} /></div>;
}

/** Badge d'état d'un parcours : texte + couleur (jamais la couleur seule). */
export function Etat({ etat }) {
  const classe = etat === "terminé" ? "e-fini" : etat === "en cours" ? "e-cours" : "e-non";
  const nom = etat === "terminé" ? "ok" : etat === "en cours" ? "lire" : "attente";
  return <span className={`badge ${classe}`}><Pico nom={nom} taille={12} />{etat.charAt(0).toUpperCase() + etat.slice(1)}</span>;
}
