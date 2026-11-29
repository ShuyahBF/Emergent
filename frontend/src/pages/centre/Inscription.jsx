// Inscription.jsx — Lot 504 : création du compte d'un apprenant du centre de formations.
// La personne saisit son nom, son e-mail, son mot de passe, son numéro WhatsApp, son secteur d'activité, les logiciels qu'elle veut
// apprendre et ceux qu'elle utilise déjà, et choisit un avatar. Le numéro WhatsApp est PROUVÉ par un code avant la création du compte.
import { useEffect, useState } from "react";
import { Link, Navigate, useLocation, useNavigate } from "react-router-dom";
import { toast } from "sonner";
import { useAuth } from "@/contexts/AuthContext";
import { EXEMPLE_EMAIL, EXEMPLE_NOM } from "@/lib/exemplesIdentite";
import { centreApi, INDICATIFS, messageErreur } from "./centreApi";
import { Vitrine } from "./Connexion";
import { VersionCentre } from "./CentreCadre";
import { Attente, Bouton, ChampSecret, ChoixAvatar, ChoixLogiciels, Pico } from "./outils";
import "./centre.css";

export default function Inscription() {
  const { user, loading, login } = useAuth();
  const nav = useNavigate();
  const [listes, setListes] = useState(null);               // secteurs, avatars, logiciels (venus du serveur)
  const [etape, setEtape] = useState("fiche");              // fiche | code
  const [attente, setAttente] = useState(false);
  const [code, setCode] = useState("");
  const [secteurLibre, setSecteurLibre] = useState("");     // saisie libre quand le secteur est « Autre »
  const venu = useLocation().state || {};                   // numéro déjà saisi sur la page de connexion (lot 504.1)
  const [f, setF] = useState({ full_name: "", email: "", password: "", indicatif: venu.indicatif || "226", whatsapp: venu.whatsapp || "", secteur: "", a_apprendre: [], utilises: [], avatar: "avatar-01" });
  const champ = (cle) => (e) => setF((v) => ({ ...v, [cle]: e.target.value }));

  useEffect(() => {
    centreApi.get("/centre/public/config").then((r) => setListes(r.data)).catch(() => toast.error("Le centre de formations ne répond pas : réessayez dans un instant."));
  }, []);

  if (loading) return <div className="cf"><Attente /></div>;
  if (user) return <Navigate to="/centre" replace />;

  // Étape 1 : la fiche est contrôlée, puis le code part sur WhatsApp
  const demanderCode = async (e) => {
    e?.preventDefault();
    if (f.password.length < 8) { toast.error("Mot de passe trop court : 8 caractères au moins."); return; }
    if (f.secteur === "Autre" && secteurLibre.trim().length < 2) { toast.error("Précisez votre secteur d'activité."); return; }
    setAttente(true);
    toast("Patientez… envoi du code sur WhatsApp");
    try {
      const r = await centreApi.post("/centre/public/code", { whatsapp: f.whatsapp, indicatif: f.indicatif, usage: "inscription" });
      toast.success(`${r.data.message} (${r.data.numero})`);
      setEtape("code");
    } catch (err) { toast.error(messageErreur(err)); } finally { setAttente(false); }
  };

  // Étape 2 : le code prouve le numéro, le compte est créé et la session ouverte
  const creer = async (e) => {
    e.preventDefault();
    setAttente(true);
    try {
      const r = await centreApi.post("/centre/public/inscription", { ...f, code, secteur: f.secteur === "Autre" ? secteurLibre.trim() : f.secteur });
      login(r.data.access_token, r.data.user);
      toast.success("Bienvenue au centre de formations !");
      nav("/centre", { replace: true });
    } catch (err) { toast.error(messageErreur(err, "Inscription impossible.")); } finally { setAttente(false); }
  };

  return (
    <div className="cf">
      <div className="acces">
        <Vitrine />
        <section className="formulaire-acces">
          <div style={{ width: "min(560px, 100%)" }}>
            <div className="surtitre">Centre de formations SAWALI</div>
            <h1>Créer mon compte</h1>
            <p className="sous">Gratuit, en deux étapes : votre fiche, puis le code reçu sur WhatsApp.</p>
          </div>
          {!listes ? <Attente /> : etape === "fiche" ? (
            <form className="large" onSubmit={demanderCode}>
              <div className="grille2">
                <label className="champ">Nom et prénom
                  <input autoComplete="name" placeholder={EXEMPLE_NOM} value={f.full_name} onChange={champ("full_name")} minLength={3} maxLength={80} required />
                </label>
                <label className="champ">E-mail
                  <input type="email" autoComplete="email" placeholder={EXEMPLE_EMAIL} value={f.email} onChange={champ("email")} required />
                </label>
                <label className="champ">Mot de passe (8 caractères au moins)
                  <ChampSecret value={f.password} onChange={champ("password")} autoComplete="new-password" placeholder="Choisir un mot de passe" minLength={8} required />
                </label>
                <label className="champ">Secteur d'activité
                  <select value={f.secteur} onChange={champ("secteur")} required>
                    <option value="">Choisir…</option>
                    {listes.secteurs.map((s) => <option key={s} value={s}>{s === "Autre" ? "Autre…" : s}</option>)}
                  </select>
                </label>
                {f.secteur === "Autre" && (
                  <label className="champ">Précisez votre secteur
                    <input value={secteurLibre} onChange={(e) => setSecteurLibre(e.target.value)} maxLength={80} required />
                  </label>
                )}
                <label className="champ">Pays
                  <select value={f.indicatif} onChange={champ("indicatif")}>
                    {INDICATIFS.map(([i, pays]) => <option key={i} value={i}>{pays} (+{i})</option>)}
                  </select>
                </label>
                <label className="champ">Numéro WhatsApp (il recevra un code)
                  <input type="tel" inputMode="tel" autoComplete="tel" placeholder="70 12 34 56" value={f.whatsapp} onChange={champ("whatsapp")} required />
                </label>
              </div>
              <ChoixLogiciels libelle="Logiciels que je souhaite apprendre" options={listes.logiciels} valeurs={f.a_apprendre} changer={(v) => setF((x) => ({ ...x, a_apprendre: v }))} />
              <ChoixLogiciels libelle="Logiciels que j'utilise déjà" options={listes.logiciels} valeurs={f.utilises} changer={(v) => setF((x) => ({ ...x, utilises: v }))} />
              <div className="champ" style={{ display: "grid", gap: 8, fontSize: ".8rem", color: "var(--doux)", fontWeight: 600 }}>Mon avatar
                <ChoixAvatar avatars={listes.avatars} valeur={f.avatar} choisir={(a) => setF((x) => ({ ...x, avatar: a }))} />
              </div>
              {!listes.whatsapp && <p className="erreur"><Pico nom="alerte" taille={15} /> L'envoi de codes par WhatsApp n'est pas configuré sur SAWALI : l'inscription est momentanément fermée.</p>}
              {attente ? <Attente /> : <Bouton nom="whatsapp" variante="primaire" type="submit" disabled={!listes.whatsapp}>Recevoir mon code sur WhatsApp</Bouton>}
            </form>
          ) : (
            <form onSubmit={creer}>
              <p className="aide">Saisissez le code à 6 chiffres reçu sur WhatsApp (valable 5 minutes) : il prouve que ce numéro est le vôtre.</p>
              <input inputMode="numeric" autoComplete="one-time-code" placeholder="Code à 6 chiffres" maxLength={6} value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} autoFocus required />
              {attente ? <Attente /> : (
                <div className="actions">
                  <Bouton nom="valide" variante="primaire" type="submit" disabled={code.length < 6}>Créer mon compte</Bouton>
                  <Bouton nom="retour" onClick={() => { setEtape("fiche"); setCode(""); }}>Corriger ma fiche</Bouton>
                </div>
              )}
            </form>
          )}
          <p className="etat-serveur" style={{ margin: 0 }}>Déjà inscrit ? <Link className="lien" to="/centre/connexion"><Pico nom="entrer" taille={15} />Me connecter</Link></p>
          <p className="etat-serveur" style={{ margin: 0 }}><VersionCentre /></p>
        </section>
      </div>
    </div>
  );
}
