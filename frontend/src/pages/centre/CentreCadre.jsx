// CentreCadre.jsx — Lot 504 : cadre du centre de formations (portail d'accès direct /centre, comme le portail des officines).
// Barre de navigation fine en haut, pages au centre, pied de page sombre : le système visuel de GeMAO, limité au conteneur « .cf ».
// Session : celle de SAWALI (useAuth). Un visiteur sans session est envoyé à /centre/connexion.
import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { Link, NavLink, Navigate, Outlet, useLocation, useNavigate } from "react-router-dom";
import { toast } from "sonner";
import { useAuth } from "@/contexts/AuthContext";
import { titreMenu } from "@/lib/titreMenu";
import { libelleVersion } from "@/components/EtatConnexion";
import { centreApi } from "./centreApi";
import { Attente, Avatar, BoutonIcone, Pico } from "./outils";
import "./centre.css";

const Centre = createContext(null);
/** Compte, fiche d'apprenant et droits de la personne connectée : `const { moi, recharger } = useCentre()`. */
export const useCentre = () => useContext(Centre);

/** Version du site : « Version X · déployée le JJ/MM/AAAA HH:MM » (détaillée pour l'administration) — règles 1 et 2. */
export function VersionCentre({ detaille = false }) {
  const [version, setVersion] = useState(null);
  useEffect(() => {
    fetch("/api/version", { cache: "no-store" }).then((r) => (r.ok ? r.json() : null)).then(setVersion).catch(() => {});
  }, []);
  return <span className="version">{libelleVersion(version, detaille) || "Version…"}</span>;
}

/** Marque du centre (logo de la barre et de la page de connexion). */
export function MarqueCentre({ vers = "/centre" }) {
  return <Link className="logo" to={vers}><span className="marque"><Pico nom="accueil" taille={18} /></span><span>Centre <b>SAWALI</b></span></Link>;
}

/**
 * Captures d'écran DÉCOURAGÉES pendant que le centre est ouvert : contenu flouté quand la page perd le focus ou passe en arrière-plan,
 * presse-papiers vidé sur « Impr. écran », clic droit et glisser interdits sur les médias.
 * Limite à connaître : aucun site web ne peut bloquer une capture faite par le système ou une photo de l'écran.
 */
function useSecuriteEcran() {
  useEffect(() => {
    const flou = (oui) => document.documentElement.classList.toggle("cf-flou", oui);
    const touche = (e) => {
      if (e.key === "PrintScreen") { navigator.clipboard?.writeText("").catch(() => {}); flou(true); setTimeout(() => flou(false), 1500); }
    };
    const perdu = () => flou(true), repris = () => flou(false), visible = () => flou(document.hidden);
    const bloquer = (e) => { if (e.target.closest?.(".cf img, .cf video, .cf canvas, .cf .scene")) e.preventDefault(); };
    document.addEventListener("keyup", touche);
    window.addEventListener("blur", perdu);
    window.addEventListener("focus", repris);
    document.addEventListener("visibilitychange", visible);
    document.addEventListener("contextmenu", bloquer);
    document.addEventListener("dragstart", bloquer);
    return () => {
      flou(false);
      document.removeEventListener("keyup", touche);
      window.removeEventListener("blur", perdu);
      window.removeEventListener("focus", repris);
      document.removeEventListener("visibilitychange", visible);
      document.removeEventListener("contextmenu", bloquer);
      document.removeEventListener("dragstart", bloquer);
    };
  }, []);
}

export default function CentreCadre() {
  const { user, loading, logout } = useAuth();
  const [moi, setMoi] = useState(null);
  const [menuOuvert, setMenuOuvert] = useState(false);      // menu du compte (avatar)
  const [tiroirNav, setTiroirNav] = useState(false);        // navigation sur téléphone
  const zone = useRef(null);
  const nav = useNavigate();
  const lieu = useLocation();
  useSecuriteEcran();

  // Mon compte et ma fiche d'apprenant (relus après un enregistrement du profil)
  const recharger = useCallback(async () => {
    const r = await centreApi.get("/centre/moi");
    setMoi(r.data);
    return r.data;
  }, []);
  useEffect(() => {
    if (!user) return;
    recharger().catch(() => toast.error("Le centre de formations ne répond pas : réessayez dans un instant."));
  }, [user, recharger]);

  // Lot 506 — présence : signal à l'ouverture puis toutes les 60 secondes, tant que la page est visible (le super-administrateur
  // voit ainsi qui est connecté, avec le début et la fin de chaque session). Silencieux : aucune donnée personnelle envoyée.
  useEffect(() => {
    if (!user || !moi || moi.admin) return undefined;
    const signaler = () => { if (!document.hidden) centreApi.post("/centre/presence").catch(() => {}); };
    signaler();
    const minuterie = setInterval(signaler, 60000);
    document.addEventListener("visibilitychange", signaler);
    return () => { clearInterval(minuterie); document.removeEventListener("visibilitychange", signaler); };
  }, [user, moi]);

  // Ferme le menu du compte quand on clique ailleurs
  useEffect(() => {
    const hors = (e) => { if (zone.current && !zone.current.contains(e.target)) setMenuOuvert(false); };
    document.addEventListener("mousedown", hors);
    return () => document.removeEventListener("mousedown", hors);
  }, []);

  if (loading) return <div className="cf"><Attente /></div>;
  if (!user) return <Navigate to="/centre/connexion" replace />;
  if (!moi) return <div className="cf"><Attente texte="Patientez… ouverture du centre" /></div>;
  // Un compte SAWALI qui entre pour la première fois complète d'abord sa fiche d'apprenant
  if (moi.a_completer && !lieu.pathname.startsWith("/centre/compte")) return <Navigate to="/centre/compte" replace />;

  const sortir = () => { logout(); nav("/centre/connexion"); };
  // Lot 505 / 506 — accès bloqué (durée dépassée, contrat du client expiré, décision du super-administrateur) : seul « Mon compte » reste ouvert
  const blocage = !moi.admin && (moi.blocage?.bloque ? moi.blocage : moi.acces?.expire ? { motif: "duree", message: "La durée d'accès accordée par SAWALI est terminée." } : null);
  const expire = !!blocage;
  const horsCompte = !lieu.pathname.startsWith("/centre/compte");
  const aller = (a) => { setMenuOuvert(false); setTiroirNav(false); nav(a); };
  // Menu : libellés en « Majuscule À Chaque Mot » (règle 18), un pictogramme par entrée
  const entrees = [["/centre", "accueil", "accueil", true], ["/centre/compte", "mon compte", "compte", false]];
  if (moi.admin) entrees.push(["/centre/admin", "administration du centre", "admin", false]);
  const liens = entrees.map(([a, libelle, pico, fin]) => (
    <NavLink key={a} to={a} end={fin} title={titreMenu(libelle)} onClick={() => setTiroirNav(false)}><Pico nom={pico} /><span className="texte">{titreMenu(libelle)}</span></NavLink>
  ));

  return (
    <Centre.Provider value={{ moi, recharger }}>
      <div className="cf">
        <header className="barre">
          <BoutonIcone nom="menu" titre="Ouvrir le menu" className="burger" onClick={() => setTiroirNav(true)} />
          <MarqueCentre />
          <nav className="nav" aria-label="Menu du centre">{liens}</nav>
          <div className="outils">
            {moi.acces?.mode === "limite" && !moi.admin
              ? <span className="chip" title="Durée d'accès accordée par SAWALI"><Pico nom="duree" taille={14} />{moi.acces.expire ? "Accès expiré" : `Accès : ${moi.acces.jours_restants} jour(s) restant(s)`}</span>
              : <span className="chip"><Pico nom="salle" taille={14} />Formations · Démonstrations · Présentations</span>}
            <div className="relatif" ref={zone}>
              <button type="button" className="avatar" title="Mon compte" aria-label="Mon compte" aria-expanded={menuOuvert} onClick={() => setMenuOuvert((o) => !o)}>
                <Avatar id={moi.profil?.avatar} />
              </button>
              {menuOuvert && (
                <div className="menu-flottant" role="menu">
                  <div className="qui"><b>{moi.compte.full_name}</b><small>{moi.compte.email}</small></div>
                  <button type="button" className="ligne" onClick={() => aller("/centre/compte")}><Pico nom="compte" />Mon compte</button>
                  {moi.compte.role !== "apprenant" && (
                    <button type="button" className="ligne" onClick={() => aller(moi.compte.role === "admin" ? "/admin" : "/portal")}><Pico nom="retour" />Retour à SAWALI</button>
                  )}
                  <button type="button" className="ligne" onClick={sortir}><Pico nom="sortir" />Se déconnecter</button>
                </div>
              )}
            </div>
          </div>
        </header>
        {tiroirNav && (
          <>
            <div className="tiroir-fond" onClick={() => setTiroirNav(false)} />
            <nav className="tiroir" aria-label="Menu du centre">
              <div className="actions" style={{ justifyContent: "space-between", marginBottom: 8 }}><MarqueCentre /><BoutonIcone nom="fermer" titre="Fermer le menu" onClick={() => setTiroirNav(false)} /></div>
              {liens}
            </nav>
          </>
        )}
        <div className="page">
          <main className="contenu">
            {expire && horsCompte ? (
              <div className="carte surface bloc-arret">
                <span className="bi grand" style={{ background: "var(--err)", color: "#fff" }}><Pico nom={blocage.motif === "duree" ? "duree" : blocage.motif === "contrat" ? "client" : "cadenas"} taille={24} /></span>
                <h1 style={{ fontSize: "1.6rem" }}>{blocage.motif === "duree" ? "Votre accès a expiré" : blocage.motif === "contrat" ? "Accès suspendu : contrat expiré" : "Accès suspendu"}</h1>
                <p style={{ margin: 0 }}>{blocage.message} Votre parcours est conservé.</p>
                <p className="aide" style={{ margin: 0 }}>Besoin d'aide ? SAWALI SMART SYSTEMS · sawalismartsystems.com</p>
              </div>
            ) : <Outlet />}
          </main>
          <footer className="pied-site">
            <div className="pied-grille">
              <div><MarqueCentre /><p style={{ maxWidth: "38ch" }}>Apprendre, voir et comprendre les logiciels de SAWALI SMART SYSTEMS, à votre rythme.</p></div>
              <div><h4>Le Centre</h4><Link to="/centre">Les salles</Link><Link to="/centre/compte">Mon compte</Link></div>
              <div><h4>SAWALI</h4><a href="https://sawalismartsystems.com" target="_blank" rel="noreferrer">sawalismartsystems.com</a><a href="/privacy">Confidentialité</a></div>
              <div><h4>Contenus Protégés</h4><p style={{ margin: 0, fontSize: ".85rem" }}>Les contenus sont réservés aux inscrits : ils ne se téléchargent pas et portent votre nom.</p></div>
            </div>
            <div className="pied-bas"><span>© SAWALI SMART SYSTEMS · Ouagadougou</span><VersionCentre detaille={moi.admin} /></div>
          </footer>
        </div>
      </div>
    </Centre.Provider>
  );
}
