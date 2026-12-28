// Connexion.jsx — Lot 504 : page de connexion du centre de formations (vitrine à gauche, formulaire à droite, comme GeMAO).
// Quatre façons d'entrer, celles de SAWALI : code WhatsApp, clé d'accès / biométrie, compte Google, e-mail + mot de passe.
// Toutes ouvrent une session SAWALI (les sessions sont celles de SAWALI : limite d'appareils, journal des connexions).
import { useEffect, useRef, useState } from "react";
import { Link, Navigate, useNavigate } from "react-router-dom";
import { toast } from "sonner";
import { apiClient } from "@/lib/api";
import { useAuth } from "@/contexts/AuthContext";
import { EXEMPLE_EMAIL } from "@/lib/exemplesIdentite";
import { connexionParPasskey, messageErreurPasskey, passkeysActivees, passkeysSupportees } from "@/lib/passkeys";
import { googleDisponible, urlConnexionGoogle } from "@/lib/googleConnexion";
import { centreApi, INDICATIFS, messageErreur } from "./centreApi";
import { MarqueCentre, VersionCentre } from "./CentreCadre";
import { Attente, Bouton, BoutonIcone, ChampSecret, Modale, Pico } from "./outils";
import "./centre.css";

/** Vitrine commune à la connexion et à l'inscription. */
export function Vitrine() {
  return (
    <section className="vitrine">
      <MarqueCentre vers="/centre/connexion" />
      <h2>Apprenez nos logiciels<br /><b>à votre rythme.</b></h2>
      <ul>
        <li><span><Pico nom="salle" taille={20} /></span>Des salles : formations, démonstrations, présentations</li>
        <li><span><Pico nom="lire" taille={20} /></span>Reprenez exactement là où vous vous êtes arrêté</li>
        <li><span><Pico nom="evaluation" taille={20} /></span>Évaluez-vous, consultez le corrigé quand vous voulez</li>
        <li><span><Pico nom="liluvine" taille={20} /></span>Liluvine vous explique et marque les points à retenir</li>
      </ul>
    </section>
  );
}

/** Logo Google du bouton « Se connecter avec Google » (tracé simplifié). */
function LogoGoogle({ taille = 20 }) {
  return (
    <svg width={taille} height={taille} viewBox="0 0 48 48" aria-hidden="true">
      <path fill="#FFC107" d="M43.6 20.1H42V20H24v8h11.3C33.7 32.7 29.3 36 24 36c-6.6 0-12-5.4-12-12s5.4-12 12-12c3.1 0 5.8 1.2 8 3l5.7-5.7C34 6.1 29.3 4 24 4 13 4 4 13 4 24s9 20 20 20 20-9 20-20c0-1.3-.1-2.6-.4-3.9z" />
      <path fill="#FF3D00" d="M6.3 14.7l6.6 4.8C14.7 15.1 19 12 24 12c3.1 0 5.8 1.2 8 3l5.7-5.7C34 6.1 29.3 4 24 4 16.3 4 9.7 8.3 6.3 14.7z" />
      <path fill="#4CAF50" d="M24 44c5.2 0 9.9-2 13.4-5.2l-6.2-5.2C29.2 35.1 26.7 36 24 36c-5.2 0-9.6-3.3-11.3-8l-6.5 5C9.5 39.6 16.2 44 24 44z" />
      <path fill="#1976D2" d="M43.6 20.1H42V20H24v8h11.3c-.8 2.2-2.2 4.2-4.1 5.6l6.2 5.2C37 39.2 44 34 44 24c0-1.3-.1-2.6-.4-3.9z" />
    </svg>
  );
}

export default function Connexion() {
  const { user, loading, login } = useAuth();
  const nav = useNavigate();
  const [mode, setMode] = useState("whatsapp");             // whatsapp | motdepasse
  const [etape, setEtape] = useState("saisie");             // saisie | code
  const [indicatif, setIndicatif] = useState("226");
  const [numero, setNumero] = useState("");
  const [email, setEmail] = useState("");
  const [motDePasse, setMotDePasse] = useState("");
  const [code, setCode] = useState("");
  const [session, setSession] = useState("");               // session du code e-mail (mot de passe)
  const [codeAffiche, setCodeAffiche] = useState("");       // code montré par le serveur quand l'e-mail ne part pas
  const [attente, setAttente] = useState(false);
  const [cles, setCles] = useState(false);                  // clés d'accès activées par l'administrateur ET navigateur compatible
  const [google, setGoogle] = useState(false);
  const [captcha, setCaptcha] = useState({ enabled: false, site_key: null });
  const [jetonCaptcha, setJetonCaptcha] = useState(null);
  const zoneCaptcha = useRef(null);
  const [sansCompte, setSansCompte] = useState(null);       // réponse « compte_absent » du serveur : fenêtre d'invitation à s'inscrire

  // Moyens de connexion disponibles sur ce serveur (lus une fois)
  useEffect(() => {
    if (passkeysSupportees()) passkeysActivees().then(setCles);
    // Google refuse sa page dans un navigateur intégré (applications Centre et Pollen-i) : bouton masqué
    if (!/; wv\)/.test(navigator.userAgent)) googleDisponible().then(setGoogle);
    apiClient.get("/auth/captcha-config").then((r) => setCaptcha(r.data)).catch(() => {});
  }, []);

  // reCAPTCHA de SAWALI (s'il est activé) pour la connexion par mot de passe
  useEffect(() => {
    if (mode !== "motdepasse" || etape !== "saisie" || !captcha.enabled || !captcha.site_key) return;
    const dessiner = () => { try { window.grecaptcha?.render(zoneCaptcha.current, { sitekey: captcha.site_key, callback: setJetonCaptcha }); } catch { /* déjà dessiné */ } };
    if (document.getElementById("recaptcha-script")) { window.grecaptcha?.ready ? window.grecaptcha.ready(dessiner) : dessiner(); return; }
    const s = document.createElement("script");
    s.id = "recaptcha-script";
    s.src = "https://www.google.com/recaptcha/api.js?render=explicit";
    s.async = true;
    s.onload = () => window.grecaptcha?.ready(dessiner);
    document.body.appendChild(s);
  }, [mode, etape, captcha]);

  if (loading) return <div className="cf"><Attente /></div>;
  if (user) return <Navigate to="/centre" replace />;       // déjà connecté : droit au centre

  const entrer = (jeton, compte) => { login(jeton, compte); toast.success("Connexion réussie"); nav("/centre", { replace: true }); };
  const changerMode = (m) => { setMode(m); setEtape("saisie"); setCode(""); };

  // ---- 1) Code WhatsApp ----
  const demanderCode = async (e) => {
    e?.preventDefault();
    setAttente(true);
    toast("Patientez… vérification de votre numéro");
    try {
      const r = await centreApi.post("/centre/public/code", { whatsapp: numero, indicatif, usage: "connexion" });
      toast.success(r.data.message);
      setEtape("code");
    } catch (err) {
      // Lot 504.1 — numéro sans compte : on reste sur cette page et une fenêtre invite à créer son compte (pas d'écran de code)
      if (err?.response?.data?.code === "compte_absent") setSansCompte(err.response.data);
      else toast.error(messageErreur(err));
    } finally { setAttente(false); }
  };
  const validerCodeWhatsApp = async (e) => {
    e.preventDefault();
    setAttente(true);
    try {
      const r = await centreApi.post("/centre/public/connexion", { whatsapp: numero, indicatif, code });
      entrer(r.data.access_token, r.data.user);
    } catch (err) { toast.error(messageErreur(err, "Code refusé.")); } finally { setAttente(false); }
  };

  // ---- 2) E-mail + mot de passe, puis code reçu par e-mail (connexion SAWALI habituelle) ----
  const envoyerMotDePasse = async (e) => {
    e.preventDefault();
    setAttente(true);
    try {
      const r = await apiClient.post("/auth/login", { email, password: motDePasse, captcha_token: jetonCaptcha });
      setSession(r.data.session_token);
      setCodeAffiche(r.data.dev_otp || "");
      toast.success(r.data.message);
      setEtape("code");
    } catch (err) { toast.error(messageErreur(err, "Identifiants invalides")); } finally { setAttente(false); }
  };
  const validerCodeEmail = async (e) => {
    e.preventDefault();
    setAttente(true);
    try {
      const r = await apiClient.post("/auth/verify-otp", { session_token: session, code });
      entrer(r.data.access_token, r.data.user);
    } catch (err) { toast.error(messageErreur(err, "Code refusé.")); } finally { setAttente(false); }
  };

  // ---- 3) Clé d'accès / biométrie : le système demande l'empreinte, le visage ou le code du téléphone ----
  const parCle = async () => {
    setAttente(true);
    toast("Patientez… validez avec votre empreinte, votre visage ou votre clé de sécurité.");
    try {
      const r = await connexionParPasskey();
      entrer(r.access_token, r.user);
    } catch (err) { toast.error(messageErreurPasskey(err)); } finally { setAttente(false); }
  };

  return (
    <div className="cf">
      <div className="acces">
        <Vitrine />
        <section className="formulaire-acces">
          <div style={{ width: "min(420px, 100%)" }}>
            <div className="surtitre">Centre de formations SAWALI</div>
            <h1>Connexion</h1>
            <p className="sous">Formations, démonstrations et présentations de nos logiciels.</p>
          </div>

          {mode === "whatsapp" && etape === "saisie" && (
            <form onSubmit={demanderCode}>
              <label className="champ">Pays
                <select value={indicatif} onChange={(e) => setIndicatif(e.target.value)}>
                  {INDICATIFS.map(([i, pays]) => <option key={i} value={i}>{pays} (+{i})</option>)}
                </select>
              </label>
              <label className="champ">Mon numéro WhatsApp
                <input type="tel" inputMode="tel" autoComplete="tel" placeholder="70 12 34 56" value={numero} onChange={(e) => setNumero(e.target.value)} required />
              </label>
              {attente ? <Attente /> : <Bouton nom="whatsapp" variante="primaire" type="submit">Recevoir mon code</Bouton>}
            </form>
          )}
          {mode === "whatsapp" && etape === "code" && (
            <form onSubmit={validerCodeWhatsApp}>
              <p className="aide">Saisissez le code à 6 chiffres reçu sur WhatsApp (valable 5 minutes).</p>
              <input inputMode="numeric" autoComplete="one-time-code" placeholder="Code à 6 chiffres" maxLength={6} value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} autoFocus required />
              {attente ? <Attente /> : (
                <div className="actions">
                  <Bouton nom="entrer" variante="primaire" type="submit" disabled={code.length < 6}>Entrer</Bouton>
                  <Bouton nom="retour" onClick={() => { setEtape("saisie"); setCode(""); }}>Changer de numéro</Bouton>
                </div>
              )}
            </form>
          )}

          {mode === "motdepasse" && etape === "saisie" && (
            <form onSubmit={envoyerMotDePasse}>
              <label className="champ">E-mail
                <input type="email" autoComplete="username" placeholder={EXEMPLE_EMAIL} value={email} onChange={(e) => setEmail(e.target.value)} required />
              </label>
              <label className="champ">Mot de passe
                <ChampSecret value={motDePasse} onChange={(e) => setMotDePasse(e.target.value)} required />
              </label>
              {captcha.enabled && captcha.site_key && <div ref={zoneCaptcha} />}
              {attente ? <Attente /> : <Bouton nom="entrer" variante="primaire" type="submit">Continuer</Bouton>}
            </form>
          )}
          {mode === "motdepasse" && etape === "code" && (
            <form onSubmit={validerCodeEmail}>
              <p className="aide">Saisissez le code de vérification reçu par e-mail (valable 10 minutes).</p>
              {codeAffiche && <p className="cle" title="Le service d'e-mail est indisponible : code affiché ici">{codeAffiche}</p>}
              <input inputMode="numeric" autoComplete="one-time-code" placeholder="Code à 6 chiffres" maxLength={6} value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} autoFocus required />
              {attente ? <Attente /> : (
                <div className="actions">
                  <Bouton nom="entrer" variante="primaire" type="submit" disabled={code.length < 6}>Entrer</Bouton>
                  <Bouton nom="retour" onClick={() => { setEtape("saisie"); setCode(""); }}>Recommencer</Bouton>
                </div>
              )}
            </form>
          )}

          <div style={{ width: "min(420px, 100%)", display: "grid", gap: 16 }}>
            <div className="separateur">Autres façons d'entrer</div>
            <div className="modes">
              {mode !== "whatsapp" && <div><BoutonIcone nom="whatsapp" titre="Se connecter par code WhatsApp" variante="vert grand" onClick={() => changerMode("whatsapp")} />Code WhatsApp</div>}
              {cles && <div><BoutonIcone nom="empreinte" titre="Se connecter avec une clé d'accès (empreinte, visage, clé de sécurité)" variante="violet grand" onClick={parCle} disabled={attente} />Clé d'accès</div>}
              {google && <div><a className="bi contour grand" href={urlConnexionGoogle()} title="Se connecter avec Google" aria-label="Se connecter avec Google"><LogoGoogle /></a>Google</div>}
              {mode !== "motdepasse" && <div><BoutonIcone nom="courrier" titre="Se connecter par e-mail et mot de passe" variante="bleu grand" onClick={() => changerMode("motdepasse")} />Mot de passe</div>}
            </div>
            <p className="etat-serveur" style={{ margin: 0 }}>Pas encore inscrit ? <Link className="lien" to="/centre/inscription"><Pico nom="inscrire" taille={15} />Créer mon compte</Link></p>
            <p className="etat-serveur" style={{ margin: 0 }}><VersionCentre /></p>
          </div>
        </section>
      </div>
      {sansCompte && (
        <Modale titre="Aucun compte avec ce numéro" fermer={() => setSansCompte(null)}>
          <p className="alerte-texte" style={{ margin: 0 }}><Pico nom="alerte" /> {sansCompte.numero}</p>
          <p style={{ margin: 0 }}>Ce numéro WhatsApp n'a pas encore de compte au centre de formations. Créez d'abord votre compte : c'est gratuit et cela prend une minute.</p>
          <div className="actions">
            <Bouton nom="inscrire" variante="accent" onClick={() => nav("/centre/inscription", { state: { indicatif, whatsapp: numero } })}>Créer mon compte</Bouton>
            <Bouton nom="fermer" onClick={() => setSansCompte(null)}>Corriger le numéro</Bouton>
          </div>
        </Modale>
      )}
    </div>
  );
}
