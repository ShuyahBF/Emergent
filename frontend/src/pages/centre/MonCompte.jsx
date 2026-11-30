// MonCompte.jsx — Lot 504 : « Mon compte » de l'apprenant.
//   - Ma fiche : secteur d'activité, logiciels à apprendre, logiciels déjà utilisés, avatar (bouton « Enregistrer », jamais d'enregistrement deviné : règle 15) ;
//   - Connexion sécurisée : clés d'accès / biométrie (empreinte, visage, clé de sécurité) et compte Google, les mêmes que sur SAWALI.
import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { apiClient } from "@/lib/api";
import { enregistrerPasskey, messageErreurPasskey, passkeysSupportees } from "@/lib/passkeys";
import { centreApi, dateHeure, messageErreur } from "./centreApi";
import { useCentre } from "./CentreCadre";
import { Attente, Bouton, BoutonIcone, ChoixAvatar, ChoixLogiciels, Pico } from "./outils";

export default function MonCompte() {
  const { moi, recharger } = useCentre();
  const depart = moi.profil || { secteur: "", a_apprendre: [], utilises: [], avatar: "avatar-01" };
  const dansListe = !depart.secteur || moi.listes.secteurs.includes(depart.secteur);
  const [f, setF] = useState({ ...depart, secteur: dansListe ? depart.secteur : "Autre" });
  const [secteurLibre, setSecteurLibre] = useState(dansListe ? "" : depart.secteur);
  const [modifie, setModifie] = useState(false);
  const [attente, setAttente] = useState(false);
  const [cles, setCles] = useState(null);                   // { enabled, max, passkeys }
  const [google, setGoogle] = useState(null);               // { disponible, lie, email }
  const changer = (morceau) => { setF((v) => ({ ...v, ...morceau })); setModifie(true); };

  const chargerSecurite = useCallback(async () => {
    const [c, g] = await Promise.all([
      apiClient.get("/auth/passkeys").then((r) => r.data).catch(() => ({ enabled: false, passkeys: [] })),
      apiClient.get("/auth/google/etat").then((r) => r.data).catch(() => ({ disponible: false })),
    ]);
    setCles(c);
    setGoogle(g);
    return c;
  }, []);
  useEffect(() => { chargerSecurite(); }, [chargerSecurite]);

  const enregistrer = async (e) => {
    e.preventDefault();
    const secteur = f.secteur === "Autre" ? secteurLibre.trim() : f.secteur;
    if (secteur.length < 2) { toast.error("Choisissez votre secteur d'activité."); return; }
    setAttente(true);
    try {
      await centreApi.put("/centre/moi", { ...f, secteur });
      await recharger();
      setModifie(false);
      toast.success("Fiche enregistrée.");
    } catch (err) { toast.error(messageErreur(err)); } finally { setAttente(false); }
  };

  // Clé d'accès : le système demande l'empreinte, le visage ou le code du téléphone ; le serveur ne reçoit qu'une signature
  const ajouterCle = async () => {
    toast("Patientez… validez avec votre empreinte, votre visage ou votre clé de sécurité.");
    try {
      const liste = await enregistrerPasskey(`Centre de formations — ${new Date().toLocaleDateString("fr-FR")}`);
      setCles((c) => ({ ...c, passkeys: liste }));
      toast.success("Clé d'accès enregistrée : vous pouvez vous connecter sans mot de passe.");
    } catch (err) { toast.error(messageErreurPasskey(err)); }
  };
  const retirerCle = async (id) => {
    try { await apiClient.delete(`/auth/passkeys/${encodeURIComponent(id)}`); await chargerSecurite(); toast.success("Clé d'accès retirée."); }
    catch (err) { toast.error(messageErreur(err)); }
  };
  // Compte Google : Google confirme l'identité puis renvoie ici (le retour passe par la page /connexion-google de SAWALI)
  const lierGoogle = async () => {
    toast("Ouverture de Google en cours…");
    try {
      const r = await apiClient.post("/auth/google/lier-url", { cible: "web" });
      try { sessionStorage.setItem("sawali_retour_google", "/centre/compte"); } catch { /* le retour se fera sur SAWALI */ }
      window.location.href = r.data.url;
    } catch (err) { toast.error(messageErreur(err, "La connexion par Google n'est pas disponible.")); }
  };
  const actualiser = async () => {
    toast("Actualisation de la connexion sécurisée en cours…");
    try { const c = await chargerSecurite(); toast.success(`Connexion sécurisée : ${c.passkeys?.length || 0} clé(s) d'accès relue(s).`); }
    catch (err) { toast.error(`Échec de l'actualisation : ${messageErreur(err)}`); }
  };

  return (
    <>
      <div className="entete-page">
        <div><div className="surtitre">Centre de formations SAWALI</div><h1>Mon Compte</h1></div>
        <div className="actions"><BoutonIcone nom="actualiser" titre="Actualiser" variante="contour" onClick={actualiser} /></div>
      </div>
      {moi.a_completer && <p className="carte surface" style={{ marginBottom: 18 }}><span><Pico nom="attention" /> Bienvenue ! Complétez votre fiche d'apprenant pour entrer dans les salles.</span></p>}

      <div className="compte-grille">
        <form className="carte" onSubmit={enregistrer}>
          <h3><Pico nom="compte" /> Ma fiche d'apprenant</h3>
          <div className="compte-ligne"><div><b>{moi.compte.full_name}</b><small>{moi.compte.email}</small></div><span className="badge e-info"><Pico nom="whatsapp" taille={12} />{moi.compte.whatsapp}</span></div>
          {/* Lot 505 — client (tenant) renseigné par le super-administrateur, avec l'état de son contrat ; durée d'accès accordée */}
          {moi.client && (
            <div className="compte-ligne"><div><b><Pico nom="client" taille={15} /> {moi.client.nom}</b><small>Mon client{moi.client.contrat.numero ? ` · contrat ${moi.client.contrat.numero}` : ""}{moi.client.contrat.echeance ? ` · échéance ${new Date(moi.client.contrat.echeance).toLocaleDateString("fr-FR")}` : ""}</small></div>
              <span className={`badge ${moi.client.contrat.statut === "actif" ? "e-fini" : moi.client.contrat.statut === "sans_contrat" ? "e-non" : "e-alerte"}`}><Pico nom={moi.client.contrat.statut === "actif" ? "ok" : "alerte"} taille={12} />{moi.client.contrat.libelle}</span></div>
          )}
          {moi.blocage?.bloque && <div className="compte-ligne"><div><b><Pico nom="cadenas" taille={15} /> Accès aux salles</b><small>{moi.blocage.message}</small></div>
            <span className="badge e-alerte"><Pico nom="alerte" taille={12} />Suspendu</span></div>}
          <div className="compte-ligne"><div><b><Pico nom="duree" taille={15} /> Mon accès au centre</b><small>{moi.acces?.mode === "limite" ? `${moi.acces.jours} jour(s) accordé(s), jusqu'au ${dateHeure(moi.acces.fin)}` : "Sans limite de durée"}</small></div>
            <span className={`badge ${moi.acces?.expire ? "e-alerte" : "e-fini"}`}><Pico nom={moi.acces?.expire ? "alerte" : "ok"} taille={12} />{moi.acces?.mode !== "limite" ? "Illimité" : moi.acces.expire ? "Expiré" : `${moi.acces.jours_restants} jour(s) restant(s)`}</span></div>
          <label className="champ">Secteur d'activité
            <select value={f.secteur} onChange={(e) => changer({ secteur: e.target.value })} required>
              <option value="">Choisir…</option>
              {moi.listes.secteurs.map((s) => <option key={s} value={s}>{s === "Autre" ? "Autre…" : s}</option>)}
            </select>
          </label>
          {f.secteur === "Autre" && (
            <label className="champ">Précisez votre secteur
              <input value={secteurLibre} onChange={(e) => { setSecteurLibre(e.target.value); setModifie(true); }} maxLength={80} required />
            </label>
          )}
          <ChoixLogiciels libelle="Logiciels que je souhaite apprendre" options={moi.listes.logiciels} valeurs={f.a_apprendre} changer={(v) => changer({ a_apprendre: v })} />
          <ChoixLogiciels libelle="Logiciels que j'utilise déjà" options={moi.listes.logiciels} valeurs={f.utilises} changer={(v) => changer({ utilises: v })} />
          <div style={{ display: "grid", gap: 8, fontSize: ".8rem", color: "var(--doux)", fontWeight: 600 }}>Mon avatar
            <ChoixAvatar avatars={moi.listes.avatars} valeur={f.avatar} choisir={(a) => changer({ avatar: a })} />
          </div>
          {attente ? <Attente /> : (
            <div className="actions">
              <Bouton nom="enregistrer" variante="primaire" type="submit" disabled={!modifie && !moi.a_completer}>Enregistrer</Bouton>
              {modifie && <span className="etiquette-modif">modifié, non enregistré</span>}
            </div>
          )}
        </form>

        <div className="carte">
          <h3><Pico nom="bouclier" /> Connexion sécurisée</h3>
          {!cles || !google ? <Attente /> : (
            <>
              {moi.compte.role === "apprenant" && (
                <div className="compte-ligne">
                  <div><b><Pico nom="whatsapp" taille={15} /> Code WhatsApp</b><small>Toujours disponible : un code à 6 chiffres sur votre numéro vérifié.</small></div>
                  <span className="badge e-fini"><Pico nom="ok" taille={12} />Actif</span>
                </div>
              )}
              <div className="compte-ligne">
                <div><b><Pico nom="empreinte" taille={15} /> Clés d'accès / biométrie</b>
                  <small>{!cles.enabled ? "Non activées sur SAWALI pour le moment." : !passkeysSupportees() ? "Ce navigateur ne gère pas les clés d'accès." : "Empreinte, visage, code du téléphone ou clé de sécurité."}</small></div>
                {cles.enabled && passkeysSupportees() && <BoutonIcone nom="ajouter" titre="Enregistrer une clé d'accès sur cet appareil" variante="violet" onClick={ajouterCle} />}
              </div>
              {(cles.passkeys || []).map((p) => (
                <div className="compte-ligne" key={p.id}>
                  <div><b className="ref">{p.nom}</b><small>Créée le {dateHeure(p.cree_le)}{p.dernier_usage ? ` · utilisée le ${dateHeure(p.dernier_usage)}` : " · jamais utilisée"}</small></div>
                  <BoutonIcone nom="supprimer" titre={`Retirer la clé « ${p.nom} »`} variante="danger" onClick={() => retirerCle(p.id)} />
                </div>
              ))}
              <div className="compte-ligne">
                <div><b><Pico nom="lien" taille={15} /> Compte Google</b>
                  <small>{!google.disponible ? "Non activé sur SAWALI pour le moment." : google.lie ? `Lié à ${google.email}. Google remplace le mot de passe ; le code de vérification reste demandé.` : "Liez votre compte Google pour vous connecter sans mot de passe."}</small></div>
                {google.disponible && (google.lie ? <span className="badge e-fini"><Pico nom="ok" taille={12} />Lié</span> : <BoutonIcone nom="lien" titre="Lier mon compte Google" variante="bleu" onClick={lierGoogle} />)}
              </div>
              <div className="compte-ligne">
                <div><b><Pico nom="courrier" taille={15} /> E-mail et mot de passe</b><small>Votre mot de passe, puis un code reçu par e-mail.</small></div>
                <span className="badge e-fini"><Pico nom="ok" taille={12} />Actif</span>
              </div>
            </>
          )}
        </div>
      </div>
    </>
  );
}
