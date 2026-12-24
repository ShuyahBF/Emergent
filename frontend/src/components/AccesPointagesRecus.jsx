/*
  Lot 602 / 603 — « Correspondants Autorisés » des pointages, en trois onglets :
    Accès               : par client, numéros WhatsApp autorisés et lien ; envoyer le lien par Liluvine, copier, modifier, révoquer.
    Messages            : suivi de remise (envoyé, remis, lu, non remis) et renvoi du lien.
    Journal Et Blocages : chaque accès (lien ouvert, code, connexion, photos, PDF) ; blocage d'adresses IP et de numéros.
  API : /admin/correspondants-pointages… (backend/routes/pointage_correspondants.py).
*/
import React, { useCallback, useEffect, useState } from "react";
import { Ban, Copy, Download, Eraser, History, MessageCircle, Pencil, RefreshCw, Save, ScrollText, Send, Unlock, UserPlus, Users, X, Image as ImageIcon } from "lucide-react";
import { PhotosPointage } from "@/components/PreuvesPointage";
import { toast } from "sonner";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { apiClient } from "@/lib/api";
import ThTri from "@/components/ThTri";
import { useTri } from "@/lib/tri";
import { nomPdf } from "@/lib/pointagePdf";

const API = "/admin/correspondants-pointages";
const erreurDe = (e, defaut) => (typeof e?.response?.data?.detail === "string" ? e.response.data.detail : defaut);
const jour = (iso) => (iso ? iso.slice(0, 10).split("-").reverse().join("/") : "");
const quand = (iso) => (iso ? new Date(iso).toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" }) : "");
const heure = (iso) => (iso ? new Date(iso).toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" }) : "");
const saisie = "w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-[#1E90FF]";
const bouton = "inline-flex items-center gap-2 rounded-md px-3 py-2 text-sm font-semibold disabled:opacity-40";

const ONGLETS = [["acces", "Accès", Users], ["messages", "Messages", MessageCircle], ["journal", "Journal Et Blocages", ScrollText], ["traitements", "Traitements", History]];
const EVENEMENTS = {
  acces_cree: "Accès créé", acces_modifie: "Accès modifié", acces_revoque: "Accès révoqué", lien_envoye: "Lien envoyé", lien_ouvert: "Lien ouvert",
  code_envoye: "Code envoyé", code_echec_envoi: "Échec d'envoi du code", code_refuse: "Code refusé", code_refuse_numero_non_autorise: "Numéro non autorisé",
  connexion: "Connexion", photos_lien: "Photos reçues (lien)", photos_whatsapp: "Photos reçues (WhatsApp)", pdf_envoye: "PDF envoyé", pdf_echec: "Échec d'envoi du PDF",
  pdf_telecharge: "PDF téléchargé", journal_purge: "Journal purgé", refus_bloque: "Refus (blocage)", blocage_ajoute: "Blocage ajouté", blocage_retire: "Blocage retiré",
};
const COULEUR_ETAT = { lu: "text-emerald-700", remis: "text-emerald-700", envoye: "text-[#1E90FF]", accepte: "text-[#1E90FF]", en_cours: "text-orange-700", refuse: "text-red-700", echec: "text-red-700", bloque: "text-red-700" };

const ORIGINES = { admin: "Écran", lien: "Lien", whatsapp: "WhatsApp" };
const ETATS_TRAITEMENT = { en_cours: "En cours", termine: "Terminé", erreur: "Erreur" };

// Détail d'une ligne du journal : le texte noté, puis l'état du PDF de l'envoi concerné.
const detailDe = (l) => {
  const p = l.pdf;
  const etat = !p ? "" : !p.pret ? "PDF pas encore prêt" : p.telecharge_le ? `PDF téléchargé le ${quand(p.telecharge_le)}` : "PDF non téléchargé";
  const wa = p?.whatsapp === true ? "envoyé sur WhatsApp" : p?.whatsapp === false ? "échec de l'envoi WhatsApp" : "";
  return [l.detail, etat, wa].filter(Boolean).join(" · ");
};

/** Bouton d'une ligne : pictogramme seul, avec info-bulle. */
function Picto({ icone: Icone, titre, couleur, ...reste }) {
  return <button type="button" title={titre} aria-label={titre} className={`rounded p-1.5 disabled:opacity-40 ${couleur}`} {...reste}><Icone className="h-4 w-4" aria-hidden="true" /></button>;
}

function Tableau({ colonnes, tri, vide, nb, children }) {
  return (
    <div className="mt-2 overflow-x-auto">
      <table className="w-full min-w-[40rem] text-sm">
        <thead className="bg-slate-100 text-left">
          <tr>{colonnes.map(([c, l]) => (c ? <ThTri key={c} cle={c} tri={tri.tri} onTri={tri.basculer}>{l}</ThTri> : <th key={l} className="p-2">{l}</th>))}</tr>
        </thead>
        <tbody>{nb ? children : <tr><td colSpan={colonnes.length} className="p-4 text-center text-slate-500">{vide}</td></tr>}</tbody>
      </table>
    </div>
  );
}

export default function AccesPointagesRecus({ clients, relire = 0 }) {
  const [onglet, setOnglet] = useState("acces");
  const [acces, setAcces] = useState([]);
  const [messages, setMessages] = useState([]);
  const [modele, setModele] = useState("");
  const [journal, setJournal] = useState([]);
  const [blocages, setBlocages] = useState([]);
  const [photos, setPhotos] = useState(null);          // lot 615 : envoi dont les photos sont affichées
  const [traitements, setTraitements] = useState([]);   // lot 604 : historique des envois de photos
  const [fiche, setFiche] = useState(null);          // fenêtre créer / modifier
  const [initiale, setInitiale] = useState("");
  const [envoi, setEnvoi] = useState(null);          // fenêtre message : { a, choix: Set, texte }
  const [purge, setPurge] = useState(null);          // lot 606 : fenêtre de purge du journal { jours }
  const [blocage, setBlocage] = useState(null);      // fenêtre blocage : { nature, valeur, motif }

  const lire = useCallback(async (avecToast = false) => {
    const t = avecToast ? toast.loading("Actualisation en cours…") : null;
    try {
      const [a, m, j, h] = await Promise.all([apiClient.get(API), apiClient.get(`${API}-messages`), apiClient.get(`${API}-journal`), apiClient.get("/admin/pointage-traitements")]);
      setTraitements(h.data.traitements);
      setAcces(a.data.acces); setMessages(m.data.messages); setModele(m.data.modele_defaut); setJournal(j.data.lignes); setBlocages(j.data.blocages);
      if (t) toast.success(`${a.data.acces.length} accès, ${m.data.messages.length} message(s), ${j.data.lignes.length} ligne(s) de journal`, { id: t });
    } catch (e) { toast.error(erreurDe(e, "Accès illisibles"), { id: t || undefined }); }
  }, []);
  // Lot 603.1 — « relire » change quand on clique sur le bouton Actualiser de la page ; les onglets de suivi se relisent aussi tout seuls
  // (toutes les 10 secondes et au retour sur la page) : l'état « remis » ou « lu » arrive sans rien faire.
  useEffect(() => { lire(); }, [lire, relire]);
  useEffect(() => {
    if (onglet === "acces") return undefined;
    const tour = () => { if (document.visibilityState === "visible") lire(); };
    const minuteur = window.setInterval(tour, 10000);
    document.addEventListener("visibilitychange", tour);
    return () => { window.clearInterval(minuteur); document.removeEventListener("visibilitychange", tour); };
  }, [onglet, lire]);

  const ouvrir = (a) => {
    const f = a ? { id: a.id, client: a.client, numeros: a.numeros.map((n) => `+${n}`).join("\n"), duree_jours: 30, libelle: a.libelle || "" }
      : { client: "", numeros: "", duree_jours: 30, libelle: "" };
    setFiche(f);
    setInitiale(JSON.stringify(f));
  };
  const enregistrer = async () => {
    const corps = { client: fiche.client, libelle: fiche.libelle, duree_jours: Number(fiche.duree_jours), numeros: fiche.numeros.split(/[\n;,]+/).map((x) => x.trim()).filter(Boolean) };
    const t = toast.loading("Enregistrement en cours…");
    try {
      await (fiche.id ? apiClient.put(`${API}/${fiche.id}`, corps) : apiClient.post(API, corps));
      toast.success(fiche.id ? "Accès modifié : envoyez le NOUVEAU lien" : "Accès créé : envoyez le lien au correspondant", { id: t });
      setFiche(null);
      lire();
    } catch (e) { toast.error(erreurDe(e, "Enregistrement impossible"), { id: t }); }
  };
  const copier = async (a) => {
    try {
      await navigator.clipboard.writeText(`${window.location.origin}${a.lien}`);
      toast.success("Lien copié");
    } catch { window.prompt("Copiez le lien :", `${window.location.origin}${a.lien}`); }
  };
  const revoquer = async (a) => {
    if (!window.confirm(`Révoquer l'accès du client ${a.client} ? Ses numéros ne pourront plus envoyer de photos.`)) return;
    try { await apiClient.post(`${API}/${a.id}/revoquer`); toast.success("Accès révoqué"); lire(); } catch (e) { toast.error(erreurDe(e, "Révocation impossible")); }
  };

  const preparerEnvoi = (a, numeros) => setEnvoi({ a, choix: new Set(numeros || a.numeros), texte: a.modele_message || modele });
  const envoyer = async () => {
    const t = toast.loading("Envoi en cours…");
    try {
      const { data } = await apiClient.post(`${API}/${envoi.a.id}/messages`, { numeros: [...envoi.choix], texte: envoi.texte });
      toast.success(`${data.nb - data.bloques} message(s) en cours d'envoi${data.bloques ? `, ${data.bloques} numéro(s) bloqué(s)` : ""} : suivez la remise dans « Messages »`, { id: t });
      setEnvoi(null);
      setOnglet("messages");
      lire();
    } catch (e) { toast.error(erreurDe(e, "Envoi impossible"), { id: t }); }
  };
  const renvoyer = (m) => {
    const a = acces.find((x) => x.id === m.acces);
    if (!a || !a.actif) return toast.error("Cet accès est révoqué ou expiré : modifiez-le pour le renouveler.");
    return preparerEnvoi(a, [m.numero]);
  };

  const purger = async () => {
    const t = toast.loading("Purge en cours…");
    try {
      const { data } = await apiClient.delete(`${API}-journal?jours=${purge.jours}`);
      toast.success(`${data.effacees} ligne(s) effacée(s)`, { id: t });
      setPurge(null);
      lire();
    } catch (e) { toast.error(erreurDe(e, "Purge impossible"), { id: t }); }
  };
  // PDF d'un envoi, depuis le journal ou l'historique des traitements.
  const telecharger = async (id, client, quandIso) => {
    const t = toast.loading("Préparation du PDF…");
    try {
      const { data } = await apiClient.get(`/admin/pointage-consultations/${id}/pdf`, { responseType: "blob" });
      const a = document.createElement("a");
      a.href = URL.createObjectURL(data);
      a.download = nomPdf(client, id, quandIso);
      a.click();
      toast.success("PDF téléchargé", { id: t });
    } catch (e) { toast.error(erreurDe(e, "PDF indisponible (lecture supprimée ?)"), { id: t }); }
  };

  const bloquer = async () => {
    try {
      await apiClient.post(`${API}-blocages`, blocage);
      toast.success(`${blocage.nature === "ip" ? "Adresse IP" : "Numéro"} bloqué`);
      setBlocage(null);
      lire();
    } catch (e) { toast.error(erreurDe(e, "Blocage impossible")); }
  };
  const debloquer = async (b) => {
    if (!window.confirm(`Débloquer ${b.valeur} ?`)) return;
    try { await apiClient.delete(`${API}-blocages/${b.id}`); toast.success("Débloqué"); lire(); } catch (e) { toast.error(erreurDe(e, "Déblocage impossible")); }
  };

  const tTraitements = useTri(traitements, { le: (h) => h.le, origine: (h) => ORIGINES[h.origine] || "", client: (h) => h.client || "", numero: (h) => h.numero || "",
    photos: (h) => h.photos ?? "", lignes: (h) => h.lignes ?? "", trouves: (h) => h.trouves ?? "", duree: (h) => h.duree_s ?? "", etat: (h) => ETATS_TRAITEMENT[h.etat] || "", motif: (h) => h.motif || "" });
  const total = (cle) => tTraitements.lignes.reduce((s, h) => s + (Number(h[cle]) || 0), 0);
  const tAcces = useTri(acces, { client: (a) => a.client, numeros: (a) => a.numeros[0] || "", libelle: (a) => a.libelle, expire: (a) => a.expire_le });
  const tMessages = useTri(messages, { le: (m) => m.cree_le, numero: (m) => m.numero, client: (m) => m.client, etat: (m) => m.libelle_etat, detail: (m) => m.erreur });
  const tJournal = useTri(journal, { le: (l) => l.le, evenement: (l) => EVENEMENTS[l.evenement] || l.evenement, client: (l) => l.client || "", numero: (l) => l.numero || "", ip: (l) => l.ip || "", detail: (l) => detailDe(l) });

  return (
    <section className="rounded-md border border-slate-200 bg-white p-3" data-testid="acces-pointages">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-sm font-bold text-[#0E1F3D]">Correspondants Autorisés (WhatsApp Et Lien)</h2>
        <div className="boutons-distincts flex flex-wrap gap-2">
          <button type="button" onClick={() => ouvrir(null)} className={`${bouton} bg-red-600 text-white`}><UserPlus className="h-4 w-4" aria-hidden="true" />Nouvel Accès</button>
          <button type="button" onClick={() => lire(true)} className={`${bouton} border border-slate-300 bg-white`}><RefreshCw className="h-4 w-4" aria-hidden="true" />Actualiser</button>
        </div>
      </div>

      <div role="tablist" className="mt-2 flex flex-wrap gap-1 border-b border-slate-200">
        {ONGLETS.map(([id, libelle, Icone]) => (
          <button key={id} type="button" role="tab" aria-selected={onglet === id} onClick={() => setOnglet(id)} data-testid={`pointage-onglet-${id}`}
                  className={`inline-flex items-center gap-2 rounded-t-md px-4 py-2 text-sm ${onglet === id ? "bg-[#0A1E3D] font-bold text-white" : "text-slate-700 hover:bg-slate-100"}`}>
            <Icone className="h-4 w-4" aria-hidden="true" /><span className={onglet === id ? "border-b-2 border-[#1E90FF]" : ""}>{libelle}</span>
          </button>
        ))}
      </div>

      {onglet === "acces" && (
        <Tableau tri={tAcces} nb={acces.length} vide="Aucun accès : créez-en un pour qu'un correspondant envoie les pages à Liluvine."
                 colonnes={[["client", "Client"], ["numeros", "Numéros autorisés"], ["libelle", "Libellé"], ["expire", "Valable jusqu'au"], [null, "Actions"]]}>
          {tAcces.lignes.map((a) => (
            <tr key={a.id} className="border-t border-slate-200">
              <td className="p-2 font-semibold text-[#1E90FF]">{a.client}</td>
              <td className="p-2">{a.numeros.map((n) => `+${n}`).join(", ")}</td>
              <td className="p-2">{a.libelle}</td>
              <td className={`p-2 ${a.actif ? "text-emerald-700" : "text-red-700"}`}>{jour(a.expire_le)}{a.revoque ? " · révoqué" : a.actif ? "" : " · expiré"}</td>
              <td className="whitespace-nowrap p-2">
                <Picto icone={Send} titre="Envoyer le lien par Liluvine (WhatsApp)" disabled={!a.actif} onClick={() => preparerEnvoi(a)} couleur="text-emerald-700 hover:bg-emerald-50" />
                <Picto icone={Copy} titre="Copier le lien à partager" disabled={!a.actif} onClick={() => copier(a)} couleur="text-[#1E90FF] hover:bg-sky-100" />
                <Picto icone={Pencil} titre="Modifier ou renouveler" onClick={() => ouvrir(a)} couleur="text-orange-700 hover:bg-orange-50" />
                <Picto icone={Ban} titre="Révoquer" disabled={!a.actif} onClick={() => revoquer(a)} couleur="text-red-700 hover:bg-red-50" />
              </td>
            </tr>
          ))}
        </Tableau>
      )}

      {onglet !== "acces" && <p className="mt-2 flex items-center gap-1 text-xs text-slate-500"><RefreshCw className="h-3 w-3" aria-hidden="true" />Mis à jour automatiquement toutes les 10 secondes.</p>}

      {onglet === "messages" && (
        <Tableau tri={tMessages} nb={messages.length} vide="Aucun message : envoyez un lien depuis l'onglet Accès."
                 colonnes={[["le", "Envoyé le"], ["numero", "Numéro"], ["client", "Client"], ["etat", "État de remise"], ["detail", "Détail"], [null, "Actions"]]}>
          {tMessages.lignes.map((m) => (
            <tr key={m.id} className="border-t border-slate-200">
              <td className="p-2">{quand(m.cree_le)}</td>
              <td className="p-2">+{m.numero}</td>
              <td className="p-2 font-semibold text-[#1E90FF]">{m.client}</td>
              <td className={`p-2 font-semibold ${COULEUR_ETAT[m.etat] || ""}`}>{m.libelle_etat}</td>
              <td className="p-2 text-red-700">{m.erreur}</td>
              <td className="p-2"><Picto icone={Send} titre="Renvoyer le lien" onClick={() => renvoyer(m)} couleur="text-emerald-700 hover:bg-emerald-50" /></td>
            </tr>
          ))}
        </Tableau>
      )}

      {onglet === "journal" && (
        <>
          <div className="mt-2 flex flex-wrap items-center gap-2">
            <button type="button" className={`${bouton} border border-red-300 text-red-700`} onClick={() => setBlocage({ nature: "numero", valeur: "", motif: "" })}><Ban className="h-4 w-4" aria-hidden="true" />Bloquer Un Numéro Ou Une IP</button>
            <button type="button" className={`${bouton} border border-slate-300 bg-white`} onClick={() => setPurge({ jours: 30 })}><Eraser className="h-4 w-4" aria-hidden="true" />Purger Le Journal</button>
            {blocages.map((b) => (
              <span key={b.id} className="inline-flex items-center gap-1 rounded-full border border-red-300 bg-red-50 px-3 py-1 text-xs font-semibold text-red-700">
                {b.nature === "ip" ? "IP" : "Numéro"} {b.valeur}{b.motif ? ` · ${b.motif}` : ""}
                <Picto icone={Unlock} titre={`Débloquer ${b.valeur}`} onClick={() => debloquer(b)} couleur="text-emerald-700 hover:bg-emerald-100" />
              </span>
            ))}
          </div>
          <Tableau tri={tJournal} nb={journal.length} vide="Aucun accès pour le moment."
                   colonnes={[["le", "Date et heure"], ["evenement", "Événement"], ["client", "Client"], ["numero", "Numéro"], ["ip", "Adresse IP"], [null, "Code envoyé"], ["detail", "Détail"], [null, "Actions"]]}>
            {tJournal.lignes.map((l) => (
              <tr key={l.id} className="border-t border-slate-200">
                <td className="p-2">{quand(l.le)}</td>
                <td className={`p-2 font-semibold ${l.ok ? "text-emerald-700" : "text-red-700"}`}>{EVENEMENTS[l.evenement] || l.evenement}</td>
                <td className="p-2 text-[#1E90FF]">{l.client}</td>
                <td className="p-2">{l.numero ? `+${l.numero}` : ""}</td>
                <td className="p-2">{l.ip}</td>
                <td className="whitespace-nowrap p-2">
                  {l.code ? (
                    <span className="inline-flex items-center gap-1">
                      <span className="rounded bg-orange-100 px-2 py-0.5 font-mono text-base font-bold tracking-widest text-orange-800" data-testid="code-visible">{l.code}</span>
                      <Picto icone={Copy} titre="Copier le code" onClick={() => navigator.clipboard.writeText(l.code).then(() => toast.success("Code copié"), () => toast.error("Copie impossible"))} couleur="text-[#1E90FF] hover:bg-sky-100" />
                      <span className="text-xs text-slate-500">jusqu'à {heure(l.code_expire_le)}{l.code_etat ? ` · ${l.code_etat}` : ""}</span>
                    </span>
                  ) : <span className="text-xs text-slate-500">{l.code_etat}</span>}
                </td>
                <td className={`p-2 ${l.pdf?.telecharge_le ? "text-emerald-700" : ""}`}>{detailDe(l)}</td>
                <td className="whitespace-nowrap p-2">
                  {l.pdf?.pret && <Picto icone={Download} titre="Télécharger le PDF" onClick={() => telecharger(l.envoi, l.client, l.le)} couleur="text-[#1E90FF] hover:bg-sky-100" />}
                  {l.numero && <Picto icone={Ban} titre={`Bloquer le numéro +${l.numero}`} onClick={() => setBlocage({ nature: "numero", valeur: l.numero, motif: "" })} couleur="text-red-700 hover:bg-red-50" />}
                  {l.ip && <Picto icone={Ban} titre={`Bloquer l'adresse IP ${l.ip}`} onClick={() => setBlocage({ nature: "ip", valeur: l.ip, motif: "" })} couleur="text-orange-700 hover:bg-orange-50" />}
                </td>
              </tr>
            ))}
          </Tableau>
        </>
      )}

      {onglet === "traitements" && (
        <div className="mt-2 overflow-x-auto">
          <table className="w-full min-w-[60rem] text-sm">
            <thead className="bg-slate-100 text-left">
              <tr>
                {[["le", "Date et heure"], ["origine", "Origine"], ["client", "Client"], ["numero", "Numéro"], ["photos", "Photos", true], ["lignes", "Lignes", true], ["trouves", "Reçus trouvés", true], ["duree", "Durée (s)", true], ["etat", "État"], ["motif", "Motif"]]
                  .map(([c, l, droite]) => <ThTri key={c} cle={c} tri={tTraitements.tri} onTri={tTraitements.basculer} droite={droite}>{l}</ThTri>)}
                <th className="p-2">Photos · PDF</th>
              </tr>
            </thead>
            <tbody>
              {tTraitements.lignes.map((h) => (
                <tr key={h.id} className="border-t border-slate-200 align-top">
                  <td className="p-2">{quand(h.le)}</td>
                  <td className="p-2">{ORIGINES[h.origine] || ""}</td>
                  <td className="p-2 font-semibold text-[#1E90FF]">{h.client}</td>
                  <td className="p-2">{h.numero ? `+${h.numero}` : ""}</td>
                  <td className="p-2 text-right tabular-nums">{h.photos ?? ""}</td>
                  <td className="p-2 text-right tabular-nums">{h.lignes ?? ""}</td>
                  <td className="p-2 text-right tabular-nums text-emerald-700">{h.trouves ?? ""}</td>
                  <td className="p-2 text-right tabular-nums">{h.duree_s ?? ""}</td>
                  <td className={`p-2 font-semibold ${h.etat === "erreur" ? "text-red-700" : h.etat === "termine" ? "text-emerald-700" : "text-orange-700"}`}>{ETATS_TRAITEMENT[h.etat] || ""}</td>
                  <td className="p-2 text-red-700">{h.motif}</td>
                  <td className="whitespace-nowrap p-1">
                    <Picto icone={ImageIcon} titre="Voir les photos envoyées" onClick={() => setPhotos(h.id)} couleur="text-violet-700 hover:bg-violet-50" />
                    {h.lignes > 0 && <Picto icone={Download} titre="Télécharger le PDF" onClick={() => telecharger(h.id, h.client, h.termine_le || h.le)} couleur="text-[#1E90FF] hover:bg-sky-100" />}
                  </td>
                </tr>
              ))}
              {!traitements.length && <tr><td colSpan={11} className="p-4 text-center text-slate-500">Aucun traitement pour le moment.</td></tr>}
            </tbody>
            <tfoot className="border-t-2 border-slate-300 bg-slate-50 font-semibold">
              <tr>
                <td className="p-2" colSpan={4}>{traitements.length} traitement(s)</td>
                <td className="p-2 text-right tabular-nums">{total("photos")}</td>
                <td className="p-2 text-right tabular-nums">{total("lignes")}</td>
                <td className="p-2 text-right tabular-nums">{total("trouves")}</td>
                <td className="p-2 text-right tabular-nums">{Math.round(total("duree_s"))}</td>
                <td colSpan={3} />
              </tr>
            </tfoot>
          </table>
        </div>
      )}

      <PhotosPointage envoi={photos} onClose={() => setPhotos(null)} />

      <Dialog open={!!fiche} onOpenChange={(o) => !o && setFiche(null)}>
        <DialogContent className="max-h-[85dvh] max-w-md overflow-y-auto">
          <DialogHeader><DialogTitle>{fiche?.id ? "Modifier L'Accès" : "Nouvel Accès"}</DialogTitle></DialogHeader>
          {fiche && (
            <div className="space-y-3 text-sm">
              <label className="block"><span className="text-xs font-semibold">Client (base Biolog) *</span>
                <select className={saisie} value={fiche.client} onChange={(e) => setFiche({ ...fiche, client: e.target.value })}>
                  <option value="">— Choisir —</option>
                  {fiche.client && !clients.some((c) => c.code === fiche.client) && <option value={fiche.client}>{fiche.client}</option>}
                  {clients.map((c) => <option key={c.code} value={c.code}>{c.code}</option>)}
                </select></label>
              <label className="block"><span className="text-xs font-semibold">Numéros WhatsApp autorisés * (un par ligne)</span>
                <textarea className={saisie} rows={3} value={fiche.numeros} placeholder="+226 70 00 00 00" onChange={(e) => setFiche({ ...fiche, numeros: e.target.value })} /></label>
              <label className="block"><span className="text-xs font-semibold">Durée du lien *</span>
                <select className={saisie} value={fiche.duree_jours} onChange={(e) => setFiche({ ...fiche, duree_jours: e.target.value })}>
                  {[7, 10, 30, 60, 90].map((n) => <option key={n} value={n}>{n} jours</option>)}
                </select></label>
              <label className="block"><span className="text-xs font-semibold">Libellé</span>
                <input className={saisie} value={fiche.libelle} placeholder="Secrétariat de la clinique" onChange={(e) => setFiche({ ...fiche, libelle: e.target.value })} /></label>
              <div className="flex flex-wrap items-center justify-end gap-2">
                {JSON.stringify(fiche) !== initiale && <span className="mr-auto font-semibold text-orange-700">Modifié, non enregistré</span>}
                <button type="button" onClick={() => setFiche(null)} className={`${bouton} border border-slate-300`}><X className="h-4 w-4" aria-hidden="true" />Fermer</button>
                <button type="button" onClick={enregistrer} disabled={!fiche.client || !fiche.numeros.trim()} className={`${bouton} bg-[#1E90FF] text-white`}><Save className="h-4 w-4" aria-hidden="true" />Enregistrer</button>
              </div>
            </div>
          )}
        </DialogContent>
      </Dialog>

      <Dialog open={!!envoi} onOpenChange={(o) => !o && setEnvoi(null)}>
        <DialogContent className="max-h-[85dvh] max-w-md overflow-y-auto">
          <DialogHeader><DialogTitle>Envoyer Le Lien Par Liluvine</DialogTitle></DialogHeader>
          {envoi && (
            <div className="space-y-3 text-sm">
              <fieldset>
                <legend className="text-xs font-semibold">Destinataires (numéros autorisés de {envoi.a.client}) *</legend>
                {envoi.a.numeros.map((n) => (
                  <label key={n} className="mt-1 flex items-center gap-2">
                    <input type="checkbox" checked={envoi.choix.has(n)} onChange={() => { const c = new Set(envoi.choix); if (c.has(n)) c.delete(n); else c.add(n); setEnvoi({ ...envoi, choix: c }); }} />+{n}
                  </label>
                ))}
              </fieldset>
              <label className="block"><span className="text-xs font-semibold">Message</span>
                <textarea className={`${saisie} min-h-[120px]`} maxLength={900} value={envoi.texte} onChange={(e) => setEnvoi({ ...envoi, texte: e.target.value })} />
                <span className="text-xs text-slate-500">%l = lien sécurisé (obligatoire), %e = client. {envoi.texte.length} / 900</span></label>
              <div className="flex justify-end gap-2">
                <button type="button" onClick={() => setEnvoi(null)} className={`${bouton} border border-slate-300`}><X className="h-4 w-4" aria-hidden="true" />Fermer</button>
                <button type="button" onClick={envoyer} disabled={!envoi.choix.size || !/%l/i.test(envoi.texte)} className={`${bouton} bg-emerald-600 text-white`}><Send className="h-4 w-4" aria-hidden="true" />Envoyer</button>
              </div>
            </div>
          )}
        </DialogContent>
      </Dialog>

      <Dialog open={!!purge} onOpenChange={(o) => !o && setPurge(null)}>
        <DialogContent className="max-h-[85dvh] max-w-md overflow-y-auto">
          <DialogHeader><DialogTitle>Purger Le Journal Des Accès</DialogTitle></DialogHeader>
          {purge && (
            <div className="space-y-3 text-sm">
              <label className="block"><span className="text-xs font-semibold">Effacer *</span>
                <select className={saisie} value={purge.jours} onChange={(e) => setPurge({ jours: Number(e.target.value) })}>
                  <option value={30}>Les lignes de plus de 30 jours</option><option value={7}>Les lignes de plus de 7 jours</option><option value={1}>Les lignes de plus d'un jour</option><option value={0}>Tout le journal</option>
                </select></label>
              <p className="font-semibold text-red-700">Les lignes effacées ne peuvent pas être récupérées. Les blocages et les traitements sont gardés.</p>
              <div className="flex justify-end gap-2">
                <button type="button" onClick={() => setPurge(null)} className={`${bouton} border border-slate-300`}><X className="h-4 w-4" aria-hidden="true" />Fermer</button>
                <button type="button" onClick={purger} className={`${bouton} bg-red-600 text-white`}><Eraser className="h-4 w-4" aria-hidden="true" />Purger</button>
              </div>
            </div>
          )}
        </DialogContent>
      </Dialog>

      <Dialog open={!!blocage} onOpenChange={(o) => !o && setBlocage(null)}>
        <DialogContent className="max-h-[85dvh] max-w-md overflow-y-auto">
          <DialogHeader><DialogTitle>Bloquer Un Accès</DialogTitle></DialogHeader>
          {blocage && (
            <div className="space-y-3 text-sm">
              <label className="block"><span className="text-xs font-semibold">Quoi *</span>
                <select className={saisie} value={blocage.nature} onChange={(e) => setBlocage({ ...blocage, nature: e.target.value })}>
                  <option value="numero">Numéro WhatsApp</option><option value="ip">Adresse IP</option>
                </select></label>
              <label className="block"><span className="text-xs font-semibold">Valeur *</span><input className={saisie} value={blocage.valeur} onChange={(e) => setBlocage({ ...blocage, valeur: e.target.value })} /></label>
              <label className="block"><span className="text-xs font-semibold">Motif</span><input className={saisie} value={blocage.motif} onChange={(e) => setBlocage({ ...blocage, motif: e.target.value })} /></label>
              <div className="flex justify-end gap-2">
                <button type="button" onClick={() => setBlocage(null)} className={`${bouton} border border-slate-300`}><X className="h-4 w-4" aria-hidden="true" />Fermer</button>
                <button type="button" onClick={bloquer} disabled={blocage.valeur.trim().length < 3} className={`${bouton} bg-red-600 text-white`}><Ban className="h-4 w-4" aria-hidden="true" />Bloquer</button>
              </div>
            </div>
          )}
        </DialogContent>
      </Dialog>
    </section>
  );
}
