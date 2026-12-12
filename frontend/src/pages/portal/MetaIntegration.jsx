/*
 * Iter38h — Portail Meta (Pages + Messenger + Ads).
 * 3 tabs gated by tenant features. Connect/disconnect Facebook account,
 * publish posts/photos, view Messenger conversations, manage Ads campaigns.
 */
import React, { useCallback, useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { apiClient } from "@/lib/api";
import { MODELES, texteShuyahStore } from "@/lib/modelesPublication";
import {
  Facebook, MessageCircle, Megaphone, Loader2, RefreshCw, Send, Image as ImageIcon,
  LogOut, CheckCircle2, AlertTriangle, Plus, BarChart3,
} from "lucide-react";
import { toast } from "sonner";
import { LocalMediaImporter } from "@/components/LocalMediaImporter";

export default function MetaIntegration() {
  const [params, setParams] = useSearchParams();
  const [status, setStatus] = useState(null);
  // Lot 530 — compteur incrémenté par « Actualiser » : chaque onglet recharge ses données quand il change
  const [actualisation, setActualisation] = useState(0);
  const [loading, setLoading] = useState(true);
  const [tab, setTab] = useState("pages");

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const r = await apiClient.get("/me/meta/status");
      setStatus(r.data);
      // Pick first enabled tab
      const f = r.data.features || {};
      if (f.meta_pages) setTab("pages");
      else if (f.meta_messenger) setTab("messenger");
      else if (f.meta_ads) setTab("ads");
    } catch {
      toast.error("Erreur de chargement");
    } finally { setLoading(false); }
  }, []);

  useEffect(() => { load(); }, [load]);

  // Handle OAuth callback redirect
  useEffect(() => {
    if (params.get("cb")) {
      const s = params.get("status");
      if (s === "success") toast.success(`Connexion Meta réussie ! ${params.get("pages") || 0} Page(s), ${params.get("ads") || 0} compte(s) Ads.`);
      else if (s === "error") toast.error(`Connexion Meta échouée : ${params.get("reason") || "inconnue"} ${params.get("detail") || ""}`);
      // Clean URL
      params.delete("cb"); params.delete("status"); params.delete("pages"); params.delete("ads"); params.delete("reason"); params.delete("detail");
      setParams(params, { replace: true });
      load();
    }
  }, [params, setParams, load]);

  const connect = async () => {
    try {
      const r = await apiClient.get("/me/meta/oauth/url");
      window.location.href = r.data.auth_url;
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Impossible de générer le lien OAuth");
    }
  };

  const disconnect = async () => {
    if (!window.confirm("Déconnecter votre compte Meta ? Tous les tokens stockés seront supprimés.")) return;
    try {
      await apiClient.post("/me/meta/disconnect");
      toast.success("Compte Meta déconnecté");
      load();
    } catch {
      toast.error("Erreur");
    }
  };

  if (loading || !status) {
    return <div className="p-8 flex items-center justify-center"><Loader2 className="h-6 w-6 animate-spin text-blue-500" /></div>;
  }

  const f = status.features || {};
  const anyEnabled = f.meta_pages || f.meta_messenger || f.meta_ads;
  if (!anyEnabled) {
    return (
      <div className="p-8" data-testid="meta-disabled">
        <div className="rounded-xl border-2 border-dashed border-slate-300 bg-slate-50 p-12 text-center">
          <Facebook className="h-12 w-12 mx-auto text-slate-300 mb-3" />
          <h2 className="text-lg font-display font-semibold text-slate-700">Module Meta non activé</h2>
          <p className="mt-2 text-sm text-slate-500 max-w-md mx-auto">
            Aucune fonctionnalité Meta (Pages, Messenger, Ads) n'est activée pour votre compte.
            Contactez votre administrateur pour activer l'intégration.
          </p>
        </div>
      </div>
    );
  }

  return (
    <div className="p-6 space-y-6" data-testid="meta-page">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <Facebook className="h-7 w-7 text-blue-600" />
          <div>
            <h1 className="text-2xl font-display font-bold">Intégration Meta</h1>
            <p className="text-sm text-slate-500">
              {status.connected ? (
                <span className="inline-flex items-center gap-1 text-emerald-700">
                  <CheckCircle2 className="h-4 w-4" /> Connecté en tant que <strong>{status.user_name}</strong>
                </span>
              ) : (
                <span className="inline-flex items-center gap-1 text-amber-700">
                  <AlertTriangle className="h-4 w-4" /> Compte Meta non connecté
                </span>
              )}
            </p>
          </div>
        </div>
        <div className="flex gap-2">
          {/* Lot 530 — bouton Actualiser UNIQUE : état de la connexion + contenu de l'onglet ouvert */}
          <button onClick={() => { load(); setActualisation((n) => n + 1); }} className="inline-flex items-center gap-1 px-3 py-1.5 bg-slate-100 hover:bg-slate-200 rounded-lg text-sm" data-testid="meta-refresh-btn">
            <RefreshCw className="h-4 w-4" /> Actualiser
          </button>
          {status.connected ? (
            <button onClick={disconnect} className="inline-flex items-center gap-1 px-3 py-1.5 bg-rose-100 hover:bg-rose-200 text-rose-700 rounded-lg text-sm" data-testid="meta-disconnect-btn">
              <LogOut className="h-4 w-4" /> Déconnecter
            </button>
          ) : (
            <button onClick={connect} className="inline-flex items-center gap-2 px-4 py-1.5 bg-blue-600 hover:bg-blue-700 text-white rounded-lg text-sm font-medium" data-testid="meta-connect-btn">
              <Facebook className="h-4 w-4" /> Connecter Facebook
            </button>
          )}
        </div>
      </div>

      {/* Tabs */}
      <div className="flex gap-2 border-b border-slate-200">
        {f.meta_pages && (
          <TabBtn icon={Facebook} label="Pages" active={tab === "pages"} onClick={() => setTab("pages")} testId="meta-tab-pages" />
        )}
        {f.meta_messenger && (
          <TabBtn icon={MessageCircle} label="Messenger" active={tab === "messenger"} onClick={() => setTab("messenger")} testId="meta-tab-messenger" />
        )}
        {f.meta_ads && (
          <TabBtn icon={Megaphone} label="Ads" active={tab === "ads"} onClick={() => setTab("ads")} testId="meta-tab-ads" />
        )}
      </div>

      {/* Lot 532 — onglet Pages ouvert : sa bulle de la barre latérale repart de zéro */}
      <MarqueurVu actif={status.connected && tab === "pages" && !!f.meta_pages} />

      {/* Tab content */}
      {!status.connected ? (
        <div className="rounded-xl bg-blue-50 border border-blue-200 p-8 text-center">
          <p className="text-sm text-slate-600">Connectez votre compte Facebook pour commencer.</p>
        </div>
      ) : (
        <>
          {tab === "pages" && f.meta_pages && <PagesTab status={status} reload={load} actualisation={actualisation} />}
          {tab === "messenger" && f.meta_messenger && <MessengerTab status={status} actualisation={actualisation} />}
          {tab === "ads" && f.meta_ads && <AdsTab status={status} actualisation={actualisation} />}
        </>
      )}
    </div>
  );
}

function TabBtn({ icon: Icon, label, active, onClick, testId }) {
  return (
    <button onClick={onClick} className={`inline-flex items-center gap-2 px-4 py-2.5 text-sm font-medium border-b-2 transition ${active ? "border-blue-600 text-blue-700" : "border-transparent text-slate-500 hover:text-slate-700"}`} data-testid={testId}>
      <Icon className="h-4 w-4" /> {label}
    </button>
  );
}

// -------- Pages tab ----------
/*
 * Lot 529 — Commentaires d'un post Facebook : liste (auteur, date, texte, mentions J'aime)
 * et réponse à un commentaire au nom de la Page.
 */
function CommentairesPost({ pageId, postId }) {
  const [commentaires, setCommentaires] = useState([]);
  const [chargement, setChargement] = useState(true);
  const [erreur, setErreur] = useState("");
  const [reponses, setReponses] = useState({});      // texte de réponse saisi, par commentaire
  const [envoi, setEnvoi] = useState(null);          // commentaire dont la réponse part

  // Lecture des commentaires du post (route serveur existante)
  const charger = useCallback(async () => {
    setChargement(true);
    setErreur("");
    try {
      const r = await apiClient.get(`/me/meta/pages/${pageId}/posts/${postId}/comments?limit=50`);
      setCommentaires(r.data?.data || []);
    } catch (err) {
      setErreur(err?.response?.data?.detail || "Commentaires illisibles");
    } finally { setChargement(false); }
  }, [pageId, postId]);
  useEffect(() => { charger(); }, [charger]);

  // Réponse publiée sous le commentaire, au nom de la Page
  const repondre = async (idCommentaire) => {
    const texte = (reponses[idCommentaire] || "").trim();
    if (!texte) return toast.warning("Saisissez une réponse");
    setEnvoi(idCommentaire);
    try {
      await apiClient.post(`/me/meta/pages/${pageId}/comments/${idCommentaire}/reply`, { message: texte });
      toast.success("Réponse publiée");
      setReponses((r) => ({ ...r, [idCommentaire]: "" }));
      charger();
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Réponse non publiée");
    } finally { setEnvoi(null); }
  };

  if (chargement) return <Loader2 className="mt-2 h-4 w-4 animate-spin text-blue-500" />;
  if (erreur) {
    return (
      <div className="mt-2 flex items-start gap-2 p-2 rounded-lg border border-red-600 bg-red-50 text-xs text-red-800">
        <AlertTriangle className="h-4 w-4 shrink-0" /><span>{erreur}</span>
      </div>
    );
  }
  if (!commentaires.length) return <p className="mt-2 text-xs text-slate-400 italic">Aucun commentaire.</p>;
  return (
    <div className="mt-2 space-y-2 border-t border-slate-200 pt-2" data-testid={`meta-commentaires-${postId}`}>
      {commentaires.map((c) => (
        <div key={c.id} className="rounded-lg border border-slate-200 bg-slate-50 p-2 text-xs">
          <div className="flex items-center gap-2 text-slate-500">
            <strong className="text-slate-700">{c.from?.name || "Utilisateur Facebook"}</strong>
            {c.created_time && <span>{new Date(c.created_time).toLocaleString("fr-FR")}</span>}
            {c.like_count > 0 && <span>👍 {c.like_count}</span>}
            {c.comment_count > 0 && <span>↩ {c.comment_count} réponse(s)</span>}
          </div>
          <p className="mt-1 whitespace-pre-wrap text-slate-800">{c.message || <em className="text-slate-400">(sans texte)</em>}</p>
          <div className="mt-2 flex gap-2">
            <input
              type="text"
              value={reponses[c.id] || ""}
              onChange={(e) => setReponses((r) => ({ ...r, [c.id]: e.target.value }))}
              onKeyDown={(e) => { if (e.key === "Enter") repondre(c.id); }}
              placeholder="Répondre au nom de la Page…"
              className="flex-1 px-2 py-1 border border-slate-300 rounded-lg text-xs"
            />
            <button
              type="button"
              onClick={() => repondre(c.id)}
              disabled={envoi === c.id}
              className="inline-flex items-center gap-1 bg-blue-600 hover:bg-blue-700 disabled:opacity-50 text-white px-2 py-1 rounded-lg"
            >
              <Send className="h-3 w-3" /> Répondre
            </button>
          </div>
        </div>
      ))}
    </div>
  );
}

function PagesTab({ status, reload, actualisation }) {
  const [selPage, setSelPage] = useState(status.pages?.[0]?.page_id || "");
  const [posts, setPosts] = useState([]);
  const [busy, setBusy] = useState(false);
  // Lot 529 — message de Facebook quand la liste des posts ne peut pas être lue (ex. connexion expirée)
  const [erreurPosts, setErreurPosts] = useState("");
  // Lot 529 — post dont les commentaires sont ouverts
  const [postOuvert, setPostOuvert] = useState(null);
  const [composer, setComposer] = useState({ message: "", link: "", published: true });
  const [photo, setPhoto] = useState({ image_url: "", caption: "", published: true });

  const loadPosts = useCallback(async () => {
    if (!selPage) return;
    setBusy(true);
    setErreurPosts("");
    try {
      const r = await apiClient.get(`/me/meta/pages/${selPage}/posts?limit=10`);
      setPosts(r.data?.data || []);
    } catch (err) {
      const msg = err?.response?.data?.detail || "Erreur chargement posts";
      setPosts([]);
      setErreurPosts(msg);          // affiché dans la page à la place de « Aucun post. »
      toast.error(msg);
    } finally { setBusy(false); }
  }, [selPage]);
  useEffect(() => { loadPosts(); }, [loadPosts, actualisation]);

  // Lot 562 — modèles de publication, confirmation avant d'écrire sur la Page, copie du texte pour un profil personnel
  const [modele, setModele] = useState(MODELES[0].id);
  const [aConfirmer, setAConfirmer] = useState(false);
  const nomPage = status.pages?.find((p) => p.page_id === selPage)?.name || "cette Page";
  const utiliserModele = () => {
    const m = MODELES.find((x) => x.id === modele);
    if (m) { setComposer({ ...composer, ...m.appliquer(), published: true }); toast.success("Modèle chargé : relisez le texte puis publiez."); }
  };
  const copierPourProfil = async () => {
    // Facebook ne laisse plus une application publier sur un profil personnel : on copie le texte (lien marqué « profil »), à coller à la main
    try { await navigator.clipboard.writeText(texteShuyahStore("profil")); toast.success("Texte copié pour votre profil personnel : ouvrez Facebook et collez-le dans « Quoi de neuf ? »."); }
    catch { toast.error("Copie impossible : sélectionnez le texte à la main."); }
  };

  const publish = async () => {
    if (!composer.message.trim()) return toast.warning("Saisissez un message");
    setAConfirmer(false);
    setBusy(true);
    try {
      await apiClient.post(`/me/meta/pages/${selPage}/posts`, composer);
      toast.success("Post publié");
      setComposer({ message: "", link: "", published: true });
      loadPosts();
    } catch (err) { toast.error(err?.response?.data?.detail || "Erreur publication"); }
    finally { setBusy(false); }
  };

  const uploadPhoto = async () => {
    if (!photo.image_url.trim()) return toast.warning("URL d'image requise");
    setBusy(true);
    try {
      await apiClient.post(`/me/meta/pages/${selPage}/photos`, photo);
      toast.success("Photo publiée");
      setPhoto({ image_url: "", caption: "", published: true });
      loadPosts();
    } catch (err) { toast.error(err?.response?.data?.detail || "Erreur photo"); }
    finally { setBusy(false); }
  };

  if (!status.pages?.length) {
    return <div className="p-6 text-sm text-slate-500 text-center bg-slate-50 rounded-lg">Aucune Page Facebook trouvée sur ce compte.</div>;
  }

  return (
    <div className="space-y-4" data-testid="meta-pages-tab">
      <div className="flex items-center gap-2">
        <label className="text-sm text-slate-600">Page :</label>
        <select value={selPage} onChange={(e) => setSelPage(e.target.value)} className="px-3 py-1.5 border border-slate-300 rounded-lg text-sm" data-testid="meta-page-select">
          {status.pages.map((p) => <option key={p.page_id} value={p.page_id}>{p.name}</option>)}
        </select>
      </div>

      <div className="grid lg:grid-cols-2 gap-4">
        {/* Composer */}
        <div className="bg-white border border-slate-200 rounded-lg p-4 space-y-3">
          <h3 className="text-sm font-semibold flex items-center gap-2"><Plus className="h-4 w-4" /> Nouveau post</h3>
          <div className="flex flex-wrap items-center gap-2 rounded-lg border border-slate-200 bg-slate-50 p-2" data-testid="meta-modeles">
            <select value={modele} onChange={(e) => setModele(e.target.value)} className="min-w-0 flex-1 rounded-lg border border-slate-300 px-2 py-1.5 text-sm" aria-label="Modèle de publication">
              {MODELES.map((m) => <option key={m.id} value={m.id}>{m.nom}</option>)}
            </select>
            <button type="button" onClick={utiliserModele} className="rounded-lg border border-blue-400 px-3 py-1.5 text-sm text-blue-800" data-testid="meta-modele-utiliser">Utiliser le modèle</button>
            <button type="button" onClick={copierPourProfil} className="rounded-lg border border-slate-300 px-3 py-1.5 text-sm" title="Facebook ne permet pas de publier sur un profil personnel depuis une application : copiez le texte puis collez-le vous-même" data-testid="meta-copier-profil">Copier pour mon profil</button>
          </div>
          <textarea
            value={composer.message} onChange={(e) => setComposer({ ...composer, message: e.target.value })}
            placeholder="Quoi de neuf ?" rows={4}
            className="w-full px-3 py-2 border border-slate-300 rounded-lg text-sm"
            data-testid="meta-post-message"
          />
          <input
            type="url" value={composer.link} onChange={(e) => setComposer({ ...composer, link: e.target.value })}
            placeholder="Lien (optionnel)"
            className="w-full px-3 py-2 border border-slate-300 rounded-lg text-sm"
          />
          <label className="flex items-center gap-2 text-xs text-slate-600">
            <input type="checkbox" checked={composer.published} onChange={(e) => setComposer({ ...composer, published: e.target.checked })} />
            Publier immédiatement (sinon brouillon)
          </label>
          {/* Lot 562 — l'action d'écriture sur la Page demande TOUJOURS une confirmation qui nomme la Page */}
          {!aConfirmer ? (
            <button type="button" onClick={() => (composer.message.trim() ? setAConfirmer(true) : toast.warning("Saisissez un message"))} disabled={busy} className="w-full inline-flex items-center justify-center gap-2 bg-blue-600 hover:bg-blue-700 disabled:opacity-50 text-white px-4 py-2 rounded-lg text-sm font-medium" data-testid="meta-post-publish">
              <Send className="h-4 w-4" /> Publier sur la Page
            </button>
          ) : (
            <div className="rounded-lg border border-amber-500 bg-amber-50 p-3 space-y-2" role="alertdialog" aria-label="Confirmer la publication" data-testid="meta-post-confirmation">
              <p className="text-sm text-amber-900">{composer.published ? <>Vous allez publier <b>maintenant et publiquement</b> sur la Page <b>« {nomPage} »</b> :</> : <>Vous allez enregistrer un <b>brouillon</b> sur la Page <b>« {nomPage} »</b> :</>}</p>
              <pre className="max-h-40 overflow-auto whitespace-pre-wrap rounded bg-white p-2 text-xs text-slate-800">{composer.message}</pre>
              <div className="flex gap-2">
                <button type="button" onClick={publish} disabled={busy} className="flex-1 inline-flex items-center justify-center gap-2 bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white px-3 py-2 rounded-lg text-sm font-medium" data-testid="meta-post-confirmer"><Send className="h-4 w-4" /> Confirmer et publier</button>
                <button type="button" onClick={() => setAConfirmer(false)} className="flex-1 rounded-lg border border-slate-300 px-3 py-2 text-sm">Annuler</button>
              </div>
            </div>
          )}
        </div>

        {/* Photo uploader */}
        <div className="bg-white border border-slate-200 rounded-lg p-4 space-y-3">
          <h3 className="text-sm font-semibold flex items-center gap-2"><ImageIcon className="h-4 w-4" /> Publier une photo</h3>
          {/* Iter43-fix24az-l retest — Local media import (image only for FB photo endpoint) */}
          <LocalMediaImporter
            accept="image"
            maxSizeMb={20}
            label="Importer une image locale"
            testIdPrefix="meta-photo-local-import"
            onImported={(m) => setPhoto((p) => ({ ...p, image_url: m.public_url }))}
          />
          <input
            type="url" value={photo.image_url} onChange={(e) => setPhoto({ ...photo, image_url: e.target.value })}
            placeholder="… ou coller une URL publique d'image (https://…)"
            className="w-full px-3 py-2 border border-slate-300 rounded-lg text-sm"
            data-testid="meta-photo-image-url"
          />
          <input
            type="text" value={photo.caption} onChange={(e) => setPhoto({ ...photo, caption: e.target.value })}
            placeholder="Légende (optionnel)"
            className="w-full px-3 py-2 border border-slate-300 rounded-lg text-sm"
          />
          <button onClick={uploadPhoto} disabled={busy} className="w-full inline-flex items-center justify-center gap-2 bg-violet-600 hover:bg-violet-700 disabled:opacity-50 text-white px-4 py-2 rounded-lg text-sm font-medium">
            <Send className="h-4 w-4" /> Téléverser
          </button>
        </div>
      </div>

      {/* Recent posts */}
      <div>
        <h3 className="text-sm font-semibold mb-2 flex items-center justify-between">
          <span>Derniers posts</span>
        </h3>
        {busy ? <Loader2 className="h-5 w-5 animate-spin text-blue-500" /> : erreurPosts ? (
          <div className="flex items-start gap-2 p-3 rounded-lg border border-red-600 bg-red-50 text-xs text-red-800" data-testid="meta-posts-erreur">
            <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5" />
            <span>{erreurPosts}</span>
          </div>
        ) : posts.length === 0 ? (
          <p className="text-xs text-slate-400 italic">Aucun post.</p>
        ) : (
          <div className="space-y-2">
            {posts.map((p) => (
              <div key={p.id} className="bg-white border border-slate-200 rounded-lg p-3 text-sm" data-testid={`meta-post-${p.id}`}>
                <div className="flex items-center gap-2 text-xs text-slate-500 mb-1">
                  <span>{new Date(p.created_time).toLocaleString("fr-FR")}</span>
                  {!p.is_published && <span className="px-1.5 py-0.5 bg-amber-100 text-amber-700 rounded">Brouillon</span>}
                </div>
                <p className="whitespace-pre-wrap">{p.message || <em className="text-slate-400">(sans texte)</em>}</p>
                <div className="mt-2 flex items-center gap-3 text-xs text-slate-500">
                  {p.reactions?.summary && <span>👍 {p.reactions.summary.total_count}</span>}
                  {/* Lot 529 — le nombre de commentaires ouvre la liste (lecture + réponse) */}
                  <button
                    type="button"
                    onClick={() => setPostOuvert(postOuvert === p.id ? null : p.id)}
                    className="text-blue-600 hover:underline"
                    data-testid={`meta-post-commentaires-${p.id}`}
                  >
                    💬 {p.comments?.summary?.total_count ?? 0} commentaire(s) {postOuvert === p.id ? "▲" : "▼"}
                  </button>
                  {p.permalink_url && <a href={p.permalink_url} target="_blank" rel="noreferrer" className="text-blue-600 hover:underline">Voir sur Facebook</a>}
                </div>
                {postOuvert === p.id && <CommentairesPost pageId={selPage} postId={p.id} />}
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

// -------- Messenger tab ----------
/*
 * Lot 530 — Messenger : liste des conversations de la Page choisie ; un clic ouvre le fil
 * (messages du plus ancien au plus récent) avec une zone de réponse au nom de la Page.
 * Règle Facebook : une réponse standard n'est possible que dans les 24 h qui suivent le
 * dernier message de la personne (le serveur affiche alors un message clair).
 */
function MessengerTab({ status, actualisation }) {
  const [selPage, setSelPage] = useState(status.pages?.[0]?.page_id || "");
  const [convos, setConvos] = useState([]);
  const [busy, setBusy] = useState(false);
  const [erreur, setErreur] = useState("");
  const [ouverte, setOuverte] = useState(null);      // conversation dont le fil est affiché

  const load = useCallback(async () => {
    if (!selPage) return;
    setBusy(true);
    setErreur("");
    try {
      const r = await apiClient.get(`/me/meta/messenger/conversations?page_id=${selPage}&limit=20`);
      setConvos(r.data?.data || []);
    } catch (err) {
      setConvos([]);
      setErreur(err?.response?.data?.detail || "Erreur conversations");
    } finally { setBusy(false); }
  }, [selPage]);
  useEffect(() => { load(); }, [load, actualisation]);
  useEffect(() => { setOuverte(null); }, [selPage]);

  // Lot 532 — ouvrir une conversation : si des messages reçus n'étaient pas lus, « vu » est envoyé à Facebook
  // (la personne voit « Vu » dans Messenger) et le compteur « à lire » disparaît, ici et dans la barre latérale.
  const ouvrir = (c, participant) => {
    setOuverte({ id: c.id, participant, pageId: selPage, accuses: c.accuses || {} });
    if (c.unread_count > 0 && participant?.id) {
      setConvos((liste) => liste.map((x) => (x.id === c.id ? { ...x, unread_count: 0 } : x)));
      apiClient.post("/me/meta/messenger/vu", { page_id: selPage, psid: participant.id })
        .then(() => window.dispatchEvent(new Event("sawali:meta-vu")))
        .catch(() => {});                       // simple affichage : un refus n'empêche pas de lire
    }
  };

  if (!status.pages?.length) {
    return <div className="p-6 text-sm text-slate-500 text-center bg-slate-50 rounded-lg">Aucune Page connectée — pas d'inbox Messenger disponible.</div>;
  }

  return (
    <div className="space-y-4" data-testid="meta-messenger-tab">
      <div className="flex items-center gap-2">
        <label className="text-sm text-slate-600">Page :</label>
        <select value={selPage} onChange={(e) => setSelPage(e.target.value)} className="px-3 py-1.5 border border-slate-300 rounded-lg text-sm font-semibold text-blue-950">
          {status.pages.map((p) => <option key={p.page_id} value={p.page_id}>{p.name}</option>)}
        </select>
      </div>
      {busy ? <Loader2 className="h-5 w-5 animate-spin text-blue-500" /> : erreur ? (
        <BlocErreur texte={erreur} />
      ) : convos.length === 0 ? (
        <p className="text-sm text-slate-400 italic">Aucune conversation récente.</p>
      ) : (
        <div className="grid lg:grid-cols-[minmax(0,1fr)_minmax(0,1.4fr)] gap-4">
          {/* Liste des conversations */}
          <div className="space-y-2">
            {convos.map((c) => {
              const lastMsg = c.messages?.data?.[0];
              // L'interlocuteur est le participant qui n'est pas la Page elle-même
              const participant = (c.participants?.data || []).find((p) => p.id !== selPage) || c.participants?.data?.[0];
              const active = ouverte?.id === c.id;
              // Lot 531 — dernier message envoyé PAR la Page (sortant) ou reçu (entrant)
              const sortant = lastMsg?.from?.id === selPage;
              return (
                <button
                  key={c.id} type="button"
                  onClick={() => ouvrir(c, participant)}
                  className={`w-full text-left bg-white border rounded-lg p-3 ${active ? "border-blue-600 ring-1 ring-blue-600" : "border-slate-200 hover:border-blue-400"}`}
                  data-testid={`meta-convo-${c.id}`}
                >
                  <div className="flex items-center justify-between text-xs">
                    <span className="font-medium text-slate-800">{participant?.name || "Inconnu"}</span>
                    <span className="text-slate-500">{c.updated_time ? new Date(c.updated_time).toLocaleString("fr-FR") : ""}</span>
                  </div>
                  {lastMsg && (
                    <p className="mt-1 flex items-center gap-1 text-sm text-slate-600" data-testid={`meta-convo-sens-${c.id}`}>
                      <span className={`shrink-0 text-xs font-bold ${sortant ? "text-blue-700" : "text-emerald-700"}`} title={sortant ? "Message envoyé par la Page" : "Message reçu"}>
                        {sortant ? "↗" : "↙"}
                      </span>
                      {sortant && <span className="shrink-0 text-xs font-semibold text-blue-700">Vous :</span>}
                      <span className="truncate">{lastMsg.message || <em>(média)</em>}</span>
                      {sortant && <Coches date={lastMsg.created_time} accuses={c.accuses} />}
                    </p>
                  )}
                  <p className="text-[10px] text-slate-400 mt-1 flex items-center gap-2">
                    {c.message_count || 0} message(s)
                    {/* Lot 532 — messages REÇUS que la Page n'a pas encore lus (pas l'état d'un message envoyé) */}
                    {c.unread_count > 0 && (
                      <span className="rounded-full bg-emerald-600 text-white px-1.5 font-semibold" title="Messages reçus pas encore lus par la Page" data-testid={`meta-convo-a-lire-${c.id}`}>
                        ↙ {c.unread_count} reçu{c.unread_count > 1 ? "s" : ""} à lire
                      </span>
                    )}
                  </p>
                </button>
              );
            })}
          </div>
          {/* Fil de la conversation choisie */}
          {ouverte ? (
            <FilMessenger key={ouverte.id} pageId={ouverte.pageId} conversation={ouverte} actualisation={actualisation} onEnvoye={load} />
          ) : (
            <div className="rounded-lg border border-dashed border-slate-400 p-6 text-sm text-slate-500 text-center">
              Choisissez une conversation pour lire les messages et répondre.
            </div>
          )}
        </div>
      )}
    </div>
  );
}

/* Lot 530 — Fil d'une conversation Messenger + réponse au nom de la Page */
function FilMessenger({ pageId, conversation, actualisation, onEnvoye }) {
  const [messages, setMessages] = useState([]);
  const [chargement, setChargement] = useState(true);
  const [erreur, setErreur] = useState("");
  const [texte, setTexte] = useState("");
  const [envoi, setEnvoi] = useState(false);

  const charger = useCallback(async () => {
    setChargement(true);
    setErreur("");
    try {
      const r = await apiClient.get(`/me/meta/messenger/conversations/${conversation.id}/messages?page_id=${pageId}&limit=30`);
      // Meta renvoie les plus récents d'abord : on les remet dans l'ordre de lecture
      setMessages([...(r.data?.data || [])].reverse());
    } catch (err) {
      setErreur(err?.response?.data?.detail || "Messages illisibles");
    } finally { setChargement(false); }
  }, [conversation.id, pageId]);
  useEffect(() => { charger(); }, [charger, actualisation]);

  const envoyer = async () => {
    const t = texte.trim();
    if (!t) return toast.warning("Saisissez un message");
    if (!conversation.participant?.id) return toast.error("Destinataire introuvable");
    setEnvoi(true);
    try {
      await apiClient.post("/me/meta/messenger/send", { page_id: pageId, recipient_id: conversation.participant.id, text: t });
      toast.success("Message envoyé");
      setTexte("");
      charger();
      onEnvoye?.();
    } catch (err) {
      toast.error(err?.response?.data?.detail || "Message non envoyé");
    } finally { setEnvoi(false); }
  };

  return (
    <div className="bg-white border border-slate-200 rounded-lg p-3 flex flex-col gap-3" data-testid="meta-fil-messenger">
      <p className="text-sm font-semibold text-slate-800">{conversation.participant?.name || "Conversation"}</p>
      {chargement ? <Loader2 className="h-5 w-5 animate-spin text-blue-500" /> : erreur ? <BlocErreur texte={erreur} /> : (
        <div className="max-h-96 overflow-y-auto space-y-2 pr-1">
          {messages.map((m) => {
            const dePage = m.from?.id === pageId;      // message envoyé par la Page → aligné à droite
            return (
              <div key={m.id} className={`flex ${dePage ? "justify-end" : "justify-start"}`}>
                <div className={`max-w-[80%] rounded-lg px-3 py-2 text-sm border ${dePage ? "bg-blue-600 text-white border-blue-700" : "bg-slate-50 text-slate-800 border-slate-300"}`}>
                  <p className="whitespace-pre-wrap">{m.message || <em className="opacity-70">(pièce jointe)</em>}</p>
                  <p className={`mt-1 flex items-center gap-1 text-[10px] ${dePage ? "text-blue-100" : "text-slate-400"}`}>
                    {m.from?.name} · {m.created_time ? new Date(m.created_time).toLocaleString("fr-FR") : ""}
                    {dePage && <Coches date={m.created_time} accuses={conversation.accuses} clair />}
                  </p>
                </div>
              </div>
            );
          })}
          {!messages.length && <p className="text-xs text-slate-400 italic">Aucun message.</p>}
        </div>
      )}
      <div className="flex gap-2">
        <textarea
          value={texte} onChange={(e) => setTexte(e.target.value)} rows={2}
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); envoyer(); } }}
          placeholder="Répondre au nom de la Page… (Entrée pour envoyer, Maj+Entrée pour aller à la ligne)"
          className="flex-1 px-3 py-2 border border-slate-300 rounded-lg text-sm"
          data-testid="meta-messenger-reponse"
        />
        <button type="button" onClick={envoyer} disabled={envoi} className="self-end inline-flex items-center gap-1 bg-blue-600 hover:bg-blue-700 disabled:opacity-50 text-white px-3 py-2 rounded-lg text-sm" data-testid="meta-messenger-envoyer">
          <Send className="h-4 w-4" /> Envoyer
        </button>
      </div>
    </div>
  );
}

/*
 * Lot 531 — Coches d'un message envoyé par la Page, comme sur WhatsApp :
 *   ✓ envoyé ; ✓✓ distribué ; ✓✓ en bleu (ou vert sur fond bleu) lu.
 * Messenger ne donne pas l'heure exacte par message : il envoie un « filigrane » (tous les messages
 * antérieurs à cet instant sont distribués / lus) ; l'heure du filigrane est indiquée au survol.
 */
function Coches({ date, accuses, clair = false }) {
  const t = date ? new Date(date).getTime() : 0;
  const lu = accuses?.lu_jusqu && t && t <= accuses.lu_jusqu;
  const livre = lu || (accuses?.livre_jusqu && t && t <= accuses.livre_jusqu);
  const heure = (ms) => new Date(ms).toLocaleString("fr-FR");
  const titre = lu ? `Lu (vu avant le ${heure(accuses.lu_jusqu)})` : livre ? `Distribué (avant le ${heure(accuses.livre_jusqu)})` : "Envoyé";
  const couleur = lu ? (clair ? "text-emerald-300" : "text-sky-500") : (clair ? "text-blue-100" : "text-slate-400");
  return <span className={`shrink-0 font-bold ${couleur}`} title={titre} data-testid="meta-coches">{livre ? "✓✓" : "✓"}</span>;
}

/* Lot 532 — Signale au serveur que l'onglet Pages est ouvert (bulle « nouveaux commentaires » remise à zéro) */
function MarqueurVu({ actif }) {
  useEffect(() => {
    if (!actif) return;
    apiClient.post("/me/meta/compteurs/vu", { module: "pages" })
      .then(() => window.dispatchEvent(new Event("sawali:meta-vu")))   // la barre latérale se met à jour
      .catch(() => {});
  }, [actif]);
  return null;
}

/* Lot 532 — Liens vers le Gestionnaire de publicités de Facebook (Meta Ads Manager).
   niveau : "campaigns", "adsets" ou "ads" ; l'objet est présélectionné dans la liste ouverte. */
const PARAM_SELECTION = { campaigns: "selected_campaign_ids", adsets: "selected_adset_ids", ads: "selected_ad_ids" };
function lienGestionnaireAds(compte, niveau, id) {
  const act = String(compte || "").replace(/^act_/, "");
  const sel = id ? `&${PARAM_SELECTION[niveau]}=${id}` : "";
  return `https://adsmanager.facebook.com/adsmanager/manage/${niveau}?act=${act}${sel}`;
}
// Rôles et accès du compte publicitaire (Paramètres de l'entreprise de Meta).
// Lot 534 : avec l'identifiant de l'entreprise, le lien ouvre DIRECTEMENT la fiche du compte (sans choisir l'entreprise).
function lienRolesCompte(compte, businessId) {
  const act = String(compte || "").replace(/^act_/, "");
  return businessId
    ? `https://business.facebook.com/latest/settings/ad_accounts?business_id=${businessId}&selected_asset_id=${act}`
    : `https://business.facebook.com/settings/ad-accounts/${act}`;
}
// Lot 534 — moyens de paiement / ajout de fonds du compte publicitaire
const lienFacturation = (compte) => `https://business.facebook.com/billing_hub/payment_settings/?asset_id=${String(compte || "").replace(/^act_/, "")}`;

/* Lot 534 — campagne créée par « Booster la publication » (même règle que le serveur : meta_ads_outils.py) */
const PREFIXES_BOOST = ["publication :", "publication:", "post:", "post :", "boosted", "booster"];
// Lot 535 — Facebook écrit « Publication : » avec une espace INSÉCABLE : toutes les espaces sont ramenées à une espace simple
const nomNormalise = (nom) => String(nom || "").replace(/[\u00a0\u202f\s]+/g, " ").trim().toLowerCase();
const estBoostee = (c) => !!c.boosted_object_id || PREFIXES_BOOST.some((p) => nomNormalise(c.name).startsWith(p));

/* Lot 533 — texte sans majuscules ni accents, pour comparer « Campagne Été » et « campagne ete » */
const sansAccents = (t) => String(t || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();

/* Lot 533 — la campagne correspond-elle à la recherche ? (numéro, même partiel, ou texte du nom) */
function correspondRecherche(c, recherche) {
  const q = sansAccents(recherche).trim();
  if (!q) return true;
  const chiffres = q.replace(/\s/g, "");
  if (/^\d+$/.test(chiffres) && String(c.id || "").includes(chiffres)) return true;
  return sansAccents(c.name).includes(q);
}

/* Lot 533 — numéro Facebook de l'objet (campagne, ensemble, publicité), copiable d'un clic */
function NumeroObjet({ id }) {
  const copier = () => {
    navigator.clipboard?.writeText(String(id)).then(() => toast.success("Numéro copié")).catch(() => {});
  };
  return (
    <button type="button" onClick={copier} title="Copier le numéro" data-testid={`meta-numero-${id}`}
      className="text-[11px] font-mono text-slate-700 bg-slate-100 border border-slate-400 rounded px-1.5 py-0.5 hover:bg-slate-200">
      N° {id}
    </button>
  );
}

/* Lot 532 — Lien « Ouvrir sur Facebook » d'une campagne, d'un ensemble ou d'une publicité */
function LienFacebook({ compte, niveau, id }) {
  return (
    <a href={lienGestionnaireAds(compte, niveau, id)} target="_blank" rel="noopener noreferrer"
      className="text-[11px] text-blue-700 hover:underline whitespace-nowrap" title="Ouvrir dans le Gestionnaire de publicités de Facebook">
      Ouvrir sur Facebook ↗
    </a>
  );
}

/* Lot 532 — Refus de Facebook lors d'un changement de statut, avec les liens pour régler le problème */
function ErreurStatut({ texte, compte, businessId, niveau, id, onFermer }) {
  return (
    <div className="mt-2 flex items-start gap-2 p-3 rounded-lg border border-red-600 bg-red-50 text-xs text-red-800" data-testid="meta-erreur-statut">
      <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5" />
      <div className="space-y-1">
        <p>{texte}</p>
        <p className="flex flex-wrap gap-3 font-semibold">
          <a href={lienGestionnaireAds(compte, niveau, id)} target="_blank" rel="noopener noreferrer" className="text-blue-800 underline">
            Ouvrir dans le Gestionnaire de publicités ↗
          </a>
          <a href={lienRolesCompte(compte, businessId)} target="_blank" rel="noopener noreferrer" className="text-blue-800 underline">
            Rôles et accès du compte publicitaire ↗
          </a>
        </p>
      </div>
      <button type="button" onClick={onFermer} className="ml-auto text-red-700 hover:text-red-900" title="Fermer">✕</button>
    </div>
  );
}

/* Bloc d'erreur rouge commun (message de Facebook traduit par le serveur) */
function BlocErreur({ texte }) {
  return (
    <div className="flex items-start gap-2 p-3 rounded-lg border border-red-600 bg-red-50 text-xs text-red-800">
      <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5" /><span>{texte}</span>
    </div>
  );
}

// -------- Ads tab ----------
// Lot 530 — formats d'affichage des montants (devise du compte + équivalent FCFA)
const fmtNombre = (n, dec = 2) => (n === null || n === undefined || n === "" ? "-" : Number(n).toLocaleString("fr-FR", { maximumFractionDigits: dec }));
const fmtFcfa = (n) => (n === null || n === undefined ? "" : `≈ ${Number(n).toLocaleString("fr-FR")} FCFA`);
// Montant Meta en plus petite unité (centimes) -> unités de la devise (FCFA et devises sans décimales : offset 1)
const SANS_DECIMALES = ["XOF", "XAF", "JPY", "KRW", "CLP", "COP", "CRC", "HUF", "ISK", "IDR", "PYG", "TWD", "VND"];
const depuisMeta = (v, devise) => (v === undefined || v === null || v === "" ? null : Number(v) / (SANS_DECIMALES.includes((devise || "").toUpperCase()) ? 1 : 100));
const OBJECTIFS = [
  { v: "OUTCOME_TRAFFIC", l: "Trafic (visites du site / lien)" },
  { v: "OUTCOME_AWARENESS", l: "Notoriété (portée)" },
  { v: "OUTCOME_ENGAGEMENT", l: "Interactions (J'aime, commentaires)" },
];
const BOUTONS_ACTION = [
  ["LEARN_MORE", "En savoir plus"], ["SHOP_NOW", "Acheter"], ["CONTACT_US", "Nous contacter"],
  ["SIGN_UP", "S'inscrire"], ["BOOK_TRAVEL", "Réserver"], ["CALL_NOW", "Appeler"], ["MESSAGE_PAGE", "Envoyer un message"],
];
const COULEUR_STATUT = { ACTIVE: "bg-emerald-100 text-emerald-800 border-emerald-600", PAUSED: "bg-amber-100 text-amber-800 border-amber-600" };

function AdsTab({ status, actualisation }) {
  const [selAcc, setSelAcc] = useState(status.ads_accounts?.[0]?.id || "");
  const [insights, setInsights] = useState(null);
  const [resume, setResume] = useState(null);
  const [erreurResume, setErreurResume] = useState("");
  const [busy, setBusy] = useState(false);
  const [datePreset, setDatePreset] = useState("last_7d");
  const compte = status.ads_accounts.find((a) => a.id === selAcc) || {};
  const devise = resume?.devise || compte.currency || "";

  const load = useCallback(async () => {
    if (!selAcc) return;
    setBusy(true);
    setErreurResume("");
    // Solde, dépenses, incidents de paiement (lot 530) et statistiques de la période, en parallèle
    const [rRes, rIns] = await Promise.allSettled([
      apiClient.get(`/me/meta/ads/accounts/${selAcc}/resume`),
      apiClient.get(`/me/meta/ads/accounts/${selAcc}/insights?date_preset=${datePreset}`),
    ]);
    if (rRes.status === "fulfilled") setResume(rRes.value.data);
    else { setResume(null); setErreurResume(rRes.reason?.response?.data?.detail || "Compte illisible"); }
    setInsights(rIns.status === "fulfilled" ? (rIns.value.data?.data?.[0] || {}) : {});
    setBusy(false);
  }, [selAcc, datePreset]);
  useEffect(() => { load(); }, [load, actualisation]);

  if (!status.ads_accounts?.length) {
    return <div className="p-6 text-sm text-slate-500 text-center bg-slate-50 rounded-lg">Aucun compte publicitaire trouvé.</div>;
  }

  const taux = resume?.taux_fcfa;
  const enFcfa = (v) => (v === null || v === undefined || !taux ? null : Math.round(v * taux));

  return (
    <div className="space-y-4" data-testid="meta-ads-tab">
      <div className="flex flex-wrap items-center gap-2">
        <label className="text-sm text-slate-600">Compte Ads :</label>
        {/* Lot 531 — liste personnalisée : seul le NOM du compte est en bleu nuit et gras (devise, « Read-Only » en noir) */}
        <ListeComptesAds comptes={status.ads_accounts} valeur={selAcc} onChange={setSelAcc} />
        <select value={datePreset} onChange={(e) => setDatePreset(e.target.value)} className="px-3 py-1.5 border border-slate-300 rounded-lg text-sm">
          <option value="today">Aujourd'hui</option>
          <option value="yesterday">Hier</option>
          <option value="last_7d">7 derniers jours</option>
          <option value="last_30d">30 derniers jours</option>
          <option value="this_month">Ce mois</option>
        </select>
      </div>

      {busy ? <Loader2 className="h-5 w-5 animate-spin text-blue-500" /> : (
        <>
          {/* Lot 530 — Solde du compte et incidents de paiement */}
          {erreurResume ? <BlocErreur texte={erreurResume} /> : resume && (
            <div className={`rounded-lg border p-4 ${resume.statut?.incident ? "border-red-600 bg-red-50" : "border-emerald-600 bg-emerald-50"}`} data-testid="meta-ads-resume">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="text-sm font-bold text-blue-950">{resume.nom}</p>
                <span className={`text-xs font-semibold px-2 py-0.5 rounded border ${resume.statut?.incident ? "bg-red-100 text-red-800 border-red-600" : "bg-emerald-100 text-emerald-800 border-emerald-600"}`}>
                  {resume.statut?.libelle}
                </span>
              </div>
              {resume.statut?.incident && (
                <p className="mt-2 flex items-start gap-2 text-sm text-red-800" data-testid="meta-ads-incident">
                  <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5" />
                  <span>
                    {resume.statut.paiement ? "Incident de paiement : " : "Attention : "}
                    {resume.statut.libelle}{resume.statut.raison ? ` — ${resume.statut.raison}` : ""}.
                    {resume.statut.paiement && " Régularisez le moyen de paiement dans Meta Business Suite → Facturation."}
                  </span>
                </p>
              )}
              {/* Lot 561 — limite de dépense du compte atteinte (ou presque) : Meta arrête la diffusion de TOUTES les campagnes */}
              {(resume.plafond_atteint || resume.plafond_proche) && (
                <p className={`mt-2 flex items-start gap-2 rounded-md border p-2 text-sm ${resume.plafond_atteint ? "border-red-600 bg-red-100 text-red-900" : "border-amber-500 bg-amber-50 text-amber-900"}`} role="alert" data-testid="meta-ads-plafond">
                  <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5" />
                  <span>
                    {resume.plafond_atteint
                      ? "Limite de dépense atteinte : Meta a ARRÊTÉ la diffusion de toutes les campagnes de ce compte, même payé. Augmentez ou retirez la limite de dépense du compte pour que les publicités diffusent de nouveau."
                      : "Limite de dépense presque atteinte (90 % ou plus) : Meta arrêtera la diffusion quand elle sera atteinte."}
                    {" "}Plafond : {fmtNombre(resume.plafond?.valeur, 2)} {resume.devise}, dépensé : {fmtNombre(resume.depense_totale?.valeur, 2)} {resume.devise}.{" "}
                    <a href={lienFacturation(selAcc)} target="_blank" rel="noopener noreferrer" className="font-semibold underline text-blue-800">Changer la limite dans Meta ↗</a>
                  </span>
                </p>
              )}
              {/* Lot 534 — compte prépayé sans fonds : Facebook affiche « Erreur de paiement » sur les campagnes */}
              {resume.fonds_epuises && (
                <p className="mt-2 flex items-start gap-2 text-sm text-red-800" data-testid="meta-ads-fonds">
                  <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5" />
                  <span>
                    Compte prépayé sans fonds (solde disponible à 0) : les campagnes ne diffusent pas et Facebook les marque « Erreur de paiement ».{" "}
                    <a href={lienFacturation(selAcc)} target="_blank" rel="noopener noreferrer" className="font-semibold underline text-blue-800">Ajouter des fonds ↗</a>
                  </span>
                </p>
              )}
              {/* Lot 534 — le compte Facebook connecté ne peut que consulter ce compte publicitaire */}
              {resume.lecture_seule && (
                <p className="mt-2 flex items-start gap-2 text-sm text-amber-900" data-testid="meta-ads-lecture-seule">
                  <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5" />
                  <span>
                    Accès en lecture seule : le compte Facebook connecté à SAWALI peut consulter ce compte publicitaire mais pas modifier ses campagnes.
                    Donnez-lui l'accès « Gérer les campagnes » (« Affecter des personnes »), puis Déconnecter / reconnecter Facebook.{" "}
                    <a href={lienRolesCompte(selAcc, resume.business_id)} target="_blank" rel="noopener noreferrer" className="font-semibold underline text-blue-800">Rôles et accès du compte ↗</a>
                  </span>
                </p>
              )}
              <div className="mt-3 grid sm:grid-cols-2 lg:grid-cols-4 gap-3">
                <MontantCompte libelle="Solde en cours (dû, non facturé)" m={resume.solde} devise={resume.devise} />
                <MontantCompte libelle="Dépensé depuis l'ouverture" m={resume.depense_totale} devise={resume.devise} />
                <MontantCompte libelle="Plafond de dépenses" m={resume.plafond} devise={resume.devise} vide="Aucun plafond" />
                <MontantCompte libelle="Reste avant le plafond" m={resume.reste_plafond} devise={resume.devise} vide="-" />
              </div>
              <p className="mt-2 text-[11px] text-slate-500">
                {resume.prepaye ? "Compte prépayé. " : ""}
                {resume.moyen_paiement ? `Moyen de paiement : ${resume.moyen_paiement}. ` : ""}
                {resume.taux_fcfa && resume.devise !== "XOF" ? `Conversion : 1 ${resume.devise} = ${fmtNombre(resume.taux_fcfa, 3)} FCFA (taux réglé dans Paramètres → Services à renouveler).` : ""}
                {!resume.taux_fcfa ? `Pas de taux de conversion pour ${resume.devise} : à ajouter dans Paramètres → Services à renouveler.` : ""}
              </p>
            </div>
          )}

          {insights && (
            <div className="grid sm:grid-cols-2 lg:grid-cols-4 gap-3">
              <Stat label="Impressions" value={insights.impressions} />
              <Stat label="Clics" value={insights.clicks} />
              <Stat label="Dépenses" value={insights.spend ? `${fmtNombre(insights.spend)} ${devise}` : "-"} sous={fmtFcfa(enFcfa(insights.spend))} />
              <Stat label="Portée" value={insights.reach} />
              <Stat label="CTR" value={insights.ctr ? `${parseFloat(insights.ctr).toFixed(2)}%` : "-"} />
              <Stat label="CPC" value={insights.cpc ? `${parseFloat(insights.cpc).toFixed(2)} ${devise}` : "-"} sous={fmtFcfa(enFcfa(insights.cpc))} />
            </div>
          )}

          <CampagnesAds compte={selAcc} businessId={resume?.business_id} devise={devise} datePreset={datePreset} pages={status.pages || []} enFcfa={enFcfa} actualisation={actualisation} />
        </>
      )}
    </div>
  );
}

/* Lot 531 — Nom affiché d'un compte : « Sawali (Read-Only) » -> nom « Sawali » + mention « Read-Only » */
function decouperNomCompte(nom) {
  const m = /^(.*?)\s*\((Read-Only)\)\s*$/i.exec(nom || "");
  return m ? { nom: m[1], mention: m[2] } : { nom: nom || "", mention: "" };
}

function LibelleCompte({ compte }) {
  const { nom, mention } = decouperNomCompte(compte.name || compte.id);
  return (
    <span className="text-sm text-black">
      <strong className="font-bold text-blue-950">{nom}</strong>
      {mention && <span> ({mention})</span>}
      <span> ({compte.currency})</span>
    </span>
  );
}

/* Lot 531 — Liste déroulante des comptes Ads (un <select> ne permet pas deux styles dans une même ligne) */
function ListeComptesAds({ comptes, valeur, onChange }) {
  const [ouverte, setOuverte] = useState(false);
  const choisi = comptes.find((c) => c.id === valeur) || comptes[0];
  useEffect(() => {
    if (!ouverte) return undefined;
    const fermer = (e) => { if (!e.target.closest?.("[data-liste-comptes]")) setOuverte(false); };
    const echap = (e) => { if (e.key === "Escape") setOuverte(false); };
    document.addEventListener("mousedown", fermer);
    document.addEventListener("keydown", echap);
    return () => { document.removeEventListener("mousedown", fermer); document.removeEventListener("keydown", echap); };
  }, [ouverte]);
  return (
    <div className="relative" data-liste-comptes data-testid="meta-ads-account-select">
      <button type="button" onClick={() => setOuverte(!ouverte)} className="min-w-[18rem] flex items-center justify-between gap-2 px-3 py-1.5 bg-white border border-slate-400 rounded-lg" aria-haspopup="listbox" aria-expanded={ouverte}>
        {choisi && <LibelleCompte compte={choisi} />}
        <span className="text-xs text-slate-600">▼</span>
      </button>
      {ouverte && (
        <ul role="listbox" className="absolute z-30 mt-1 max-h-80 w-max min-w-full overflow-y-auto bg-white border border-slate-500 rounded-lg shadow-lg py-1">
          {comptes.map((c) => (
            <li key={c.id} role="option" aria-selected={c.id === valeur}>
              <button type="button" onClick={() => { onChange(c.id); setOuverte(false); }} className={`w-full text-left px-3 py-1.5 hover:bg-blue-50 ${c.id === valeur ? "bg-blue-100" : ""}`}>
                <LibelleCompte compte={c} />
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function MontantCompte({ libelle, m, devise, vide = "-" }) {
  return (
    <div className="bg-white border border-slate-300 rounded-lg p-3">
      <p className="text-[11px] text-slate-500 uppercase tracking-wider">{libelle}</p>
      <p className="text-lg font-bold text-slate-800 tabular-nums">{m && m.valeur !== null && m.valeur !== undefined ? `${fmtNombre(m.valeur)} ${devise}` : vide}</p>
      {m?.fcfa !== null && m?.fcfa !== undefined && <p className="text-xs text-slate-600 tabular-nums">{fmtFcfa(m.fcfa)}</p>}
    </div>
  );
}

/* Statistiques d'un objet (campagne, ensemble, pub) sur la période choisie */
function StatsLigne({ ins, devise, enFcfa }) {
  const i = ins?.data?.[0];
  if (!i) return <span className="text-slate-400">Aucune diffusion sur la période</span>;
  return (
    <span className="tabular-nums">
      {fmtNombre(i.spend)} {devise} {enFcfa(Number(i.spend)) !== null && <span className="text-slate-500">({fmtFcfa(enFcfa(Number(i.spend)))})</span>}
      {" · "}{fmtNombre(i.impressions, 0)} impr. · {fmtNombre(i.clicks, 0)} clics · portée {fmtNombre(i.reach, 0)}
    </span>
  );
}

/* Bouton Activer / Mettre en pause commun aux campagnes, ensembles et publicités */
function BoutonStatut({ objet, onChange, onErreur }) {
  const [envoi, setEnvoi] = useState(false);
  const actif = objet.status === "ACTIVE";
  const basculer = async () => {
    const cible = actif ? "PAUSED" : "ACTIVE";
    if (cible === "ACTIVE" && !window.confirm(`Activer « ${objet.name} » ? La diffusion (et la dépense) commencera.`)) return;
    setEnvoi(true);
    try {
      await apiClient.post(`/me/meta/ads/objets/${objet.id}/status`, { status: cible });
      toast.success(cible === "ACTIVE" ? "Activé" : "Mis en pause");
      onErreur?.(objet.id, "");                 // efface une ancienne erreur de cette ligne
      onChange?.();
    } catch (err) {
      const detail = err?.response?.data?.detail || "Statut non modifié";
      // Lot 532 — erreur affichée sous la ligne, avec les liens vers Facebook pour corriger
      if (onErreur) onErreur(objet.id, detail); else toast.error(detail);
    }
    finally { setEnvoi(false); }
  };
  return (
    <button type="button" onClick={basculer} disabled={envoi} className={`text-xs px-2 py-0.5 rounded border font-medium disabled:opacity-50 ${actif ? "border-amber-600 text-amber-800 hover:bg-amber-50" : "border-emerald-600 text-emerald-800 hover:bg-emerald-50"}`}>
      {actif ? "Mettre en pause" : "Activer"}
    </button>
  );
}

function Pastille({ statut }) {
  return <span className={`text-[10px] font-semibold px-1.5 py-0.5 rounded border ${COULEUR_STATUT[statut] || "bg-slate-100 text-slate-700 border-slate-500"}`}>{statut || "?"}</span>;
}

/* Lot 530 — Campagnes du compte : liste + création ; chaque campagne s'ouvre sur ses ensembles de publicités */
// Lot 531 — familles de statut des campagnes (comme les onglets de ShuyahStore)
function familleCampagne(c) {
  const st = c.effective_status || c.status;
  if (st === "ARCHIVED" || st === "DELETED") return "archivees";
  if (st === "WITH_ISSUES" || st === "DISAPPROVED") return "problemes";
  if (c.stop_time && new Date(c.stop_time).getTime() < Date.now()) return "terminees";
  if (st === "ACTIVE" || st === "IN_PROCESS") return "actives";
  if (st === "PAUSED" || st === "CAMPAIGN_PAUSED") return "pause";
  return "autres";
}
const FILTRES_CAMPAGNES = [
  ["actives", "Actives"], ["pause", "En pause"], ["terminees", "Terminées"],
  ["problemes", "Problèmes"], ["archivees", "Archivées"], ["toutes", "Toutes"],
];

function CampagnesAds({ compte, businessId, devise, datePreset, pages, enFcfa, actualisation }) {
  const [campagnes, setCampagnes] = useState([]);
  const [filtre, setFiltre] = useState("toutes");
  const [chargement, setChargement] = useState(false);
  const [erreur, setErreur] = useState("");
  const [ouverte, setOuverte] = useState(null);
  const [form, setForm] = useState(null);           // formulaire « Nouvelle campagne » (null = fermé)
  // Lot 532 — campagnes cochées, envoi groupé en cours, et refus de Facebook par campagne ({id: message})
  const [coches, setCoches] = useState([]);
  const [envoiGroupe, setEnvoiGroupe] = useState(false);
  const [erreursStatut, setErreursStatut] = useState({});
  const noterErreur = (id, detail) => setErreursStatut((e) => ({ ...e, [id]: detail }));
  // Lot 533 — recherche par numéro de campagne ou par texte du nom
  const [recherche, setRecherche] = useState("");

  const charger = useCallback(async () => {
    if (!compte) return;
    setChargement(true);
    setErreur("");
    try {
      const r = await apiClient.get(`/me/meta/ads/accounts/${compte}/campaigns?date_preset=${datePreset}`);
      setCampagnes(r.data?.data || []);
    } catch (err) {
      setCampagnes([]);
      setErreur(err?.response?.data?.detail || "Campagnes illisibles");
    } finally { setChargement(false); }
  }, [compte, datePreset]);
  useEffect(() => { charger(); }, [charger, actualisation]);
  // Changement de compte ou de filtre : la sélection repart de zéro
  useEffect(() => { setCoches([]); }, [compte, filtre, recherche]);

  // Lot 533 — campagnes qui correspondent à la recherche (numéro ou nom, sans tenir compte des majuscules ni accents)
  const trouvees = campagnes.filter((c) => correspondRecherche(c, recherche));
  // Lot 532 — campagnes visibles avec le filtre choisi (les cases « Tout cocher » ne portent que sur elles)
  const visibles = trouvees.filter((c) => filtre === "toutes" || familleCampagne(c) === filtre);
  const toutCoche = visibles.length > 0 && visibles.every((c) => coches.includes(c.id));
  const basculerTout = () => setCoches(toutCoche ? [] : visibles.map((c) => c.id));
  const basculerUne = (id) => setCoches((l) => (l.includes(id) ? l.filter((x) => x !== id) : [...l, id]));

  // Lot 532 — mettre en pause ou activer toutes les campagnes cochées ; chaque refus s'affiche sous sa campagne
  const statutGroupe = async (status) => {
    if (!coches.length) return;
    if (status === "ACTIVE" && !window.confirm(`Activer ${coches.length} campagne(s) ? La diffusion (et la dépense) commencera.`)) return;
    setEnvoiGroupe(true);
    try {
      const r = await apiClient.post("/me/meta/ads/objets/statut-groupe", { ids: coches, status });
      const { reussis = [], erreurs = [] } = r.data || {};
      const nouvelles = { ...erreursStatut };
      reussis.forEach((id) => { delete nouvelles[id]; });
      erreurs.forEach((e) => { nouvelles[e.id] = e.detail; });
      setErreursStatut(nouvelles);
      if (reussis.length) toast.success(`${reussis.length} campagne(s) ${status === "ACTIVE" ? "activée(s)" : "mise(s) en pause"}`);
      if (erreurs.length) toast.error(`${erreurs.length} campagne(s) refusée(s) par Facebook : voir le détail sous chacune`);
      setCoches(erreurs.map((e) => e.id));       // seules les refusées restent cochées
      charger();
    } catch (err) { toast.error(err?.response?.data?.detail || "Statuts non modifiés"); }
    finally { setEnvoiGroupe(false); }
  };

  const creer = async () => {
    if (!form.name.trim()) return toast.warning("Nom de la campagne requis");
    try {
      await apiClient.post("/me/meta/ads/campaigns", { ad_account_id: compte, name: form.name.trim(), objective: form.objective, status: "PAUSED" });
      toast.success("Campagne créée (en pause) : ajoutez-lui un ensemble de publicités");
      setForm(null);
      charger();
    } catch (err) { toast.error(err?.response?.data?.detail || "Campagne non créée"); }
  };

  return (
    <div className="space-y-3" data-testid="meta-ads-campagnes">
      <div className="flex items-center justify-between">
        <h3 className="text-sm font-semibold">Campagnes</h3>
        <button type="button" onClick={() => setForm(form ? null : { name: "", objective: "OUTCOME_TRAFFIC" })} className="inline-flex items-center gap-1 text-sm bg-blue-600 hover:bg-blue-700 text-white px-3 py-1.5 rounded-lg" data-testid="meta-ads-nouvelle-campagne">
          <Plus className="h-4 w-4" /> Nouvelle campagne
        </button>
      </div>
      {form && (
        <div className="bg-white border border-blue-600 rounded-lg p-3 grid sm:grid-cols-[1fr_1fr_auto] gap-2">
          <input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="Nom de la campagne" className="px-3 py-1.5 border border-slate-300 rounded-lg text-sm" />
          <select value={form.objective} onChange={(e) => setForm({ ...form, objective: e.target.value })} className="px-3 py-1.5 border border-slate-300 rounded-lg text-sm">
            {OBJECTIFS.map((o) => <option key={o.v} value={o.v}>{o.l}</option>)}
          </select>
          <button type="button" onClick={creer} className="bg-blue-600 hover:bg-blue-700 text-white px-3 py-1.5 rounded-lg text-sm">Créer</button>
          <p className="sm:col-span-3 text-[11px] text-slate-500">La campagne est créée en pause. Le budget se règle dans ses ensembles de publicités.</p>
        </div>
      )}
      {/* Lot 533 — recherche par numéro de campagne ou texte du nom */}
      {!chargement && !erreur && campagnes.length > 0 && (
        <div className="flex items-center gap-2">
          <input
            type="search" value={recherche} onChange={(e) => setRecherche(e.target.value)}
            placeholder="Rechercher une campagne : numéro ou texte du nom…"
            className="w-full sm:max-w-md px-3 py-1.5 border border-slate-400 rounded-lg text-sm"
            data-testid="meta-ads-recherche"
          />
          {recherche && <span className="text-xs text-slate-500 whitespace-nowrap">{trouvees.length} / {campagnes.length} campagne(s)</span>}
        </div>
      )}
      {/* Lot 531 — onglets de filtre par statut, avec le nombre de campagnes de chaque famille */}
      {!chargement && !erreur && campagnes.length > 0 && (
        <div className="flex flex-wrap gap-1 border-b border-slate-300" data-testid="meta-ads-filtres">
          {FILTRES_CAMPAGNES.map(([cle, libelle]) => {
            const n = cle === "toutes" ? trouvees.length : trouvees.filter((c) => familleCampagne(c) === cle).length;
            const actif = filtre === cle;
            return (
              <button key={cle} type="button" onClick={() => setFiltre(cle)}
                className={`inline-flex items-center gap-1.5 px-3 py-1.5 text-sm border-b-2 -mb-px ${actif ? "border-orange-600 font-semibold text-slate-900" : "border-transparent text-slate-600 hover:text-slate-900"}`}>
                {libelle}
                <span className={`text-[11px] rounded-full px-1.5 ${actif ? "bg-orange-600 text-white" : "bg-slate-200 text-slate-700"}`}>{n}</span>
              </button>
            );
          })}
        </div>
      )}
      {chargement ? <Loader2 className="h-5 w-5 animate-spin text-blue-500" /> : erreur ? <BlocErreur texte={erreur} /> : campagnes.length === 0 ? (
        <p className="text-xs text-slate-400 italic">Aucune campagne sur ce compte.</p>
      ) : visibles.length === 0 ? (
        <p className="text-xs text-slate-400 italic">{recherche ? `Aucune campagne ne correspond à « ${recherche} » dans cette catégorie.` : "Aucune campagne dans cette catégorie."}</p>
      ) : (
        /* Lot 532 — barre de sélection : Tout cocher / décocher, puis pause ou activation groupée */
        <div className="flex flex-wrap items-center gap-3 bg-slate-50 border border-slate-400 rounded-lg px-3 py-2 text-sm" data-testid="meta-ads-selection">
          <label className="inline-flex items-center gap-2 cursor-pointer font-medium">
            <input type="checkbox" checked={toutCoche} onChange={basculerTout} className="h-4 w-4" data-testid="meta-ads-tout-cocher" />
            {toutCoche ? "Tout décocher" : "Tout cocher"}
          </label>
          <span className="text-xs text-slate-500">{coches.length} sélectionnée(s)</span>
          <button type="button" onClick={() => statutGroupe("PAUSED")} disabled={!coches.length || envoiGroupe}
            className="ml-auto text-xs px-2 py-1 rounded border border-amber-600 text-amber-800 hover:bg-amber-50 font-medium disabled:opacity-40" data-testid="meta-ads-pause-groupe">
            Mettre en pause la sélection
          </button>
          <button type="button" onClick={() => statutGroupe("ACTIVE")} disabled={!coches.length || envoiGroupe}
            className="text-xs px-2 py-1 rounded border border-emerald-600 text-emerald-800 hover:bg-emerald-50 font-medium disabled:opacity-40" data-testid="meta-ads-activer-groupe">
            Activer la sélection
          </button>
          {envoiGroupe && <Loader2 className="h-4 w-4 animate-spin text-blue-500" />}
        </div>
      )}
      {!chargement && !erreur && visibles.map((c) => (
        <div key={c.id} className={`bg-white border rounded-lg p-3 text-sm ${coches.includes(c.id) ? "border-blue-600" : "border-slate-300"}`}>
          <div className="flex flex-wrap items-center gap-2">
            <input type="checkbox" checked={coches.includes(c.id)} onChange={() => basculerUne(c.id)} className="h-4 w-4" title="Sélectionner" data-testid={`meta-ads-coche-${c.id}`} />
            <button type="button" onClick={() => setOuverte(ouverte === c.id ? null : c.id)} className="font-semibold text-blue-950 hover:underline text-left">
              {ouverte === c.id ? "▲" : "▼"} {c.name}
            </button>
            <Pastille statut={c.effective_status || c.status} />
            <span className="text-xs text-slate-500">{OBJECTIFS.find((o) => o.v === c.objective)?.l || c.objective}</span>
            <NumeroObjet id={c.id} />
            {/* Lot 534 — campagne née d'un « Booster la publication » : modifiable seulement sur Facebook */}
            {estBoostee(c) && (
              <span className="text-[10px] font-semibold px-1.5 py-0.5 rounded border border-violet-600 bg-violet-50 text-violet-800"
                title="Publication boostée depuis la Page : Facebook n'autorise sa pause ou sa relance que depuis Facebook" data-testid={`meta-boost-${c.id}`}>
                Publication boostée
              </span>
            )}
            <span className="ml-auto inline-flex items-center gap-3">
              <LienFacebook compte={compte} niveau="campaigns" id={c.id} />
              <BoutonStatut objet={c} onChange={charger} onErreur={noterErreur} />
            </span>
          </div>
          <p className="mt-1 text-xs text-slate-600"><StatsLigne ins={c.insights} devise={devise} enFcfa={enFcfa} /></p>
          {erreursStatut[c.id] && <ErreurStatut texte={erreursStatut[c.id]} compte={compte} businessId={businessId} niveau="campaigns" id={c.id} onFermer={() => noterErreur(c.id, "")} />}
          {ouverte === c.id && <EnsemblesAds compte={compte} campagne={c} devise={devise} datePreset={datePreset} pages={pages} enFcfa={enFcfa} />}
        </div>
      ))}
    </div>
  );
}

/* Lot 530 — Ensembles de publicités d'une campagne : liste + création (budget quotidien, pays, âges, dates) */
function EnsemblesAds({ compte, campagne, devise, datePreset, pages, enFcfa }) {
  const [ensembles, setEnsembles] = useState([]);
  const [chargement, setChargement] = useState(true);
  const [erreur, setErreur] = useState("");
  const [ouvert, setOuvert] = useState(null);
  const [form, setForm] = useState(null);
  const [erreursStatut, setErreursStatut] = useState({});        // lot 532 : refus de Facebook par ensemble
  const noterErreur = (id, detail) => setErreursStatut((e) => ({ ...e, [id]: detail }));

  const charger = useCallback(async () => {
    setChargement(true);
    setErreur("");
    try {
      const r = await apiClient.get(`/me/meta/ads/campaigns/${campagne.id}/adsets?date_preset=${datePreset}`);
      setEnsembles(r.data?.data || []);
    } catch (err) { setErreur(err?.response?.data?.detail || "Ensembles illisibles"); }
    finally { setChargement(false); }
  }, [campagne.id, datePreset]);
  useEffect(() => { charger(); }, [charger]);

  const creer = async () => {
    const budget = parseFloat(String(form.daily_budget).replace(",", "."));
    if (!form.name.trim() || !(budget > 0)) return toast.warning("Nom et budget quotidien requis");
    try {
      await apiClient.post("/me/meta/ads/adsets", {
        ad_account_id: compte, campaign_id: campagne.id, objective: campagne.objective, name: form.name.trim(),
        daily_budget: budget, currency: devise,
        countries: form.countries.split(/[ ,;]+/).filter(Boolean),
        age_min: Number(form.age_min) || 18, age_max: Number(form.age_max) || 65,
        start_time: form.start_time ? new Date(form.start_time).toISOString() : null,
        end_time: form.end_time ? new Date(form.end_time).toISOString() : null,
        status: "PAUSED",
      });
      toast.success("Ensemble créé (en pause) : ajoutez-lui une publicité");
      setForm(null);
      charger();
    } catch (err) { toast.error(err?.response?.data?.detail || "Ensemble non créé"); }
  };

  return (
    <div className="mt-3 ml-3 pl-3 border-l-2 border-blue-600 space-y-2">
      <div className="flex items-center justify-between">
        <p className="text-xs font-semibold text-slate-700">Ensembles de publicités</p>
        <button type="button" onClick={() => setForm(form ? null : { name: "", daily_budget: "", countries: "BF", age_min: 18, age_max: 65, start_time: "", end_time: "" })} className="text-xs text-blue-700 hover:underline">
          <Plus className="inline h-3 w-3" /> Nouvel ensemble
        </button>
      </div>
      {form && (
        <div className="bg-slate-50 border border-blue-600 rounded-lg p-3 grid sm:grid-cols-2 gap-2 text-xs">
          <input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="Nom de l'ensemble" className="px-2 py-1 border border-slate-300 rounded-lg" />
          <input value={form.daily_budget} onChange={(e) => setForm({ ...form, daily_budget: e.target.value })} placeholder={`Budget quotidien (${devise})`} inputMode="decimal" className="px-2 py-1 border border-slate-300 rounded-lg" />
          <input value={form.countries} onChange={(e) => setForm({ ...form, countries: e.target.value })} placeholder="Pays (codes : BF, CI, ML…)" className="px-2 py-1 border border-slate-300 rounded-lg" />
          <div className="flex items-center gap-1">
            Âge <input type="number" min={13} max={65} value={form.age_min} onChange={(e) => setForm({ ...form, age_min: e.target.value })} className="w-16 px-2 py-1 border border-slate-300 rounded-lg" />
            à <input type="number" min={13} max={65} value={form.age_max} onChange={(e) => setForm({ ...form, age_max: e.target.value })} className="w-16 px-2 py-1 border border-slate-300 rounded-lg" /> ans
          </div>
          <label className="flex items-center gap-1">Début <input type="datetime-local" value={form.start_time} onChange={(e) => setForm({ ...form, start_time: e.target.value })} className="flex-1 px-2 py-1 border border-slate-300 rounded-lg" /></label>
          <label className="flex items-center gap-1">Fin <input type="datetime-local" value={form.end_time} onChange={(e) => setForm({ ...form, end_time: e.target.value })} className="flex-1 px-2 py-1 border border-slate-300 rounded-lg" /></label>
          <button type="button" onClick={creer} className="sm:col-span-2 bg-blue-600 hover:bg-blue-700 text-white px-3 py-1.5 rounded-lg">Créer l'ensemble (en pause)</button>
        </div>
      )}
      {chargement ? <Loader2 className="h-4 w-4 animate-spin text-blue-500" /> : erreur ? <BlocErreur texte={erreur} /> : ensembles.length === 0 ? (
        <p className="text-xs text-slate-400 italic">Aucun ensemble de publicités.</p>
      ) : ensembles.map((e) => (
        <div key={e.id} className="bg-white border border-slate-300 rounded-lg p-2 text-xs">
          <div className="flex flex-wrap items-center gap-2">
            <button type="button" onClick={() => setOuvert(ouvert === e.id ? null : e.id)} className="font-semibold text-blue-950 hover:underline">
              {ouvert === e.id ? "▲" : "▼"} {e.name}
            </button>
            <Pastille statut={e.effective_status || e.status} />
            {e.daily_budget && <span className="text-slate-500">Budget/jour : {fmtNombre(depuisMeta(e.daily_budget, devise))} {devise} {fmtFcfa(enFcfa(depuisMeta(e.daily_budget, devise)))}</span>}
            <span className="ml-auto inline-flex items-center gap-3">
              <NumeroObjet id={e.id} />
              <LienFacebook compte={compte} niveau="adsets" id={e.id} />
              <BoutonStatut objet={e} onChange={charger} onErreur={noterErreur} />
            </span>
          </div>
          <p className="mt-1 text-slate-600"><StatsLigne ins={e.insights} devise={devise} enFcfa={enFcfa} /></p>
          {erreursStatut[e.id] && <ErreurStatut texte={erreursStatut[e.id]} compte={compte} niveau="adsets" id={e.id} onFermer={() => noterErreur(e.id, "")} />}
          {ouvert === e.id && <PublicitesAds compte={compte} ensemble={e} devise={devise} datePreset={datePreset} pages={pages} enFcfa={enFcfa} />}
        </div>
      ))}
    </div>
  );
}

/* Lot 530 — Publicités d'un ensemble : liste + création (Page, texte, lien, image, bouton d'action) */
function PublicitesAds({ compte, ensemble, devise, datePreset, pages, enFcfa }) {
  const [pubs, setPubs] = useState([]);
  const [chargement, setChargement] = useState(true);
  const [erreur, setErreur] = useState("");
  const [form, setForm] = useState(null);
  const [envoi, setEnvoi] = useState(false);
  const [erreursStatut, setErreursStatut] = useState({});        // lot 532 : refus de Facebook par publicité
  const noterErreur = (id, detail) => setErreursStatut((e) => ({ ...e, [id]: detail }));

  const charger = useCallback(async () => {
    setChargement(true);
    setErreur("");
    try {
      const r = await apiClient.get(`/me/meta/ads/adsets/${ensemble.id}/ads?date_preset=${datePreset}`);
      setPubs(r.data?.data || []);
    } catch (err) { setErreur(err?.response?.data?.detail || "Publicités illisibles"); }
    finally { setChargement(false); }
  }, [ensemble.id, datePreset]);
  useEffect(() => { charger(); }, [charger]);

  const creer = async () => {
    if (!form.name.trim() || !form.message.trim() || !form.link.trim()) return toast.warning("Nom, texte et lien requis");
    setEnvoi(true);
    try {
      await apiClient.post("/me/meta/ads/ads", {
        ad_account_id: compte, adset_id: ensemble.id, page_id: form.page_id, name: form.name.trim(),
        message: form.message.trim(), link: form.link.trim(), image_url: form.image_url.trim() || null,
        call_to_action: form.call_to_action, status: "PAUSED",
      });
      toast.success("Publicité créée (en pause) : activez-la quand elle est prête");
      setForm(null);
      charger();
    } catch (err) { toast.error(err?.response?.data?.detail || "Publicité non créée"); }
    finally { setEnvoi(false); }
  };

  return (
    <div className="mt-2 ml-3 pl-3 border-l-2 border-emerald-600 space-y-2">
      <div className="flex items-center justify-between">
        <p className="font-semibold text-slate-700">Publicités</p>
        <button type="button" onClick={() => setForm(form ? null : { name: "", page_id: pages[0]?.page_id || "", message: "", link: "", image_url: "", call_to_action: "LEARN_MORE" })} className="text-blue-700 hover:underline">
          <Plus className="inline h-3 w-3" /> Nouvelle publicité
        </button>
      </div>
      {form && (
        <div className="bg-slate-50 border border-emerald-600 rounded-lg p-3 grid gap-2">
          <div className="grid sm:grid-cols-2 gap-2">
            <input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="Nom de la publicité" className="px-2 py-1 border border-slate-300 rounded-lg" />
            <select value={form.page_id} onChange={(e) => setForm({ ...form, page_id: e.target.value })} className="px-2 py-1 border border-slate-300 rounded-lg font-semibold text-blue-950">
              {pages.map((p) => <option key={p.page_id} value={p.page_id}>{p.name}</option>)}
            </select>
          </div>
          <textarea value={form.message} onChange={(e) => setForm({ ...form, message: e.target.value })} rows={3} placeholder="Texte de la publicité" className="px-2 py-1 border border-slate-300 rounded-lg" />
          <div className="grid sm:grid-cols-2 gap-2">
            <input value={form.link} onChange={(e) => setForm({ ...form, link: e.target.value })} placeholder="Lien de destination (https://…)" className="px-2 py-1 border border-slate-300 rounded-lg" />
            <select value={form.call_to_action} onChange={(e) => setForm({ ...form, call_to_action: e.target.value })} className="px-2 py-1 border border-slate-300 rounded-lg">
              {BOUTONS_ACTION.map(([v, l]) => <option key={v} value={v}>Bouton : {l}</option>)}
            </select>
          </div>
          <LocalMediaImporter accept="image" maxSizeMb={20} label="Importer une image locale" testIdPrefix="meta-ad-image-import"
            onImported={(m) => setForm((f) => ({ ...f, image_url: m.public_url }))} />
          <input value={form.image_url} onChange={(e) => setForm({ ...form, image_url: e.target.value })} placeholder="… ou URL publique de l'image (https://…)" className="px-2 py-1 border border-slate-300 rounded-lg" />
          <button type="button" onClick={creer} disabled={envoi} className="bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white px-3 py-1.5 rounded-lg">Créer la publicité (en pause)</button>
        </div>
      )}
      {chargement ? <Loader2 className="h-4 w-4 animate-spin text-blue-500" /> : erreur ? <BlocErreur texte={erreur} /> : pubs.length === 0 ? (
        <p className="text-slate-400 italic">Aucune publicité.</p>
      ) : pubs.map((a) => (
        <div key={a.id} className="bg-white border border-slate-300 rounded-lg p-2">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-semibold text-slate-800">{a.name}</span>
            <Pastille statut={a.effective_status || a.status} />
            <span className="ml-auto inline-flex items-center gap-3">
              <NumeroObjet id={a.id} />
              <LienFacebook compte={compte} niveau="ads" id={a.id} />
              <BoutonStatut objet={a} onChange={charger} onErreur={noterErreur} />
            </span>
          </div>
          <p className="mt-1 text-slate-600"><StatsLigne ins={a.insights} devise={devise} enFcfa={enFcfa} /></p>
          {erreursStatut[a.id] && <ErreurStatut texte={erreursStatut[a.id]} compte={compte} niveau="ads" id={a.id} onFermer={() => noterErreur(a.id, "")} />}
        </div>
      ))}
    </div>
  );
}

function Stat({ label, value, sous }) {
  return (
    <div className="bg-white border border-slate-200 rounded-lg p-4">
      <p className="text-xs text-slate-500 uppercase tracking-wider">{label}</p>
      <p className="text-2xl font-display font-bold text-slate-800 mt-1 flex items-center gap-1">
        <BarChart3 className="h-5 w-5 text-blue-600" /> {value ?? "-"}
      </p>
      {/* Lot 530 — équivalent en FCFA sous les montants */}
      {sous && <p className="text-xs text-slate-600 mt-0.5 tabular-nums">{sous}</p>}
    </div>
  );
}
