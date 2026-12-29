// =====================================================================
// Iter38r-fix9e — Liluvine PRO : Branding (nom, avatar, couleur)
// =====================================================================
import React, { useCallback, useEffect, useState } from "react";
import { Bot, Copy, Palette, RefreshCw, Save, ImagePlus, Sparkles } from "lucide-react";
import { toast } from "sonner";
import { apiClient, API } from "@/lib/api";

const COLORS = [
  { id: "fuchsia", label: "Fuchsia", swatch: "bg-fuchsia-500" },
  { id: "violet", label: "Violet", swatch: "bg-violet-500" },
  { id: "indigo", label: "Indigo", swatch: "bg-indigo-500" },
  { id: "sky", label: "Bleu ciel", swatch: "bg-sky-500" },
  { id: "emerald", label: "Émeraude", swatch: "bg-emerald-500" },
  { id: "amber", label: "Ambre", swatch: "bg-amber-500" },
  { id: "rose", label: "Rose", swatch: "bg-rose-500" },
];

export default function LiluvineBrandingSection() {
  const [form, setForm] = useState({ name: "", avatar_url: "", color: "fuchsia", tagline: "" });
  const [saving, setSaving] = useState(false);
  const [genLoading, setGenLoading] = useState(false);
  const [genPrompt, setGenPrompt] = useState("Un robot mignon style cartoon en couleur fuchsia, fond uni, style icône, expression amicale");

  // Lot 663 — pastille des notifications : logo de SAWALI + avatar de Liluvine, fusionnés par le serveur
  const [pastille, setPastille] = useState(null);
  const [avatarCasse, setAvatarCasse] = useState(false);     // l'image de l'avatar ne se charge pas (fichier disparu)
  const adressePastille = `${API}/liluvine/pastille.png`;
  const lirePastille = useCallback(async (relire) => {
    if (relire) toast("Relecture de l'avatar et fabrication de la pastille en cours…");
    try {
      const r = relire ? await apiClient.post("/admin/liluvine-pastille/actualiser") : await apiClient.get("/admin/liluvine-pastille");
      setPastille(r.data);
      if (relire) (r.data.avatar_utilise ? toast.success : toast.warning)(r.data.message);
    } catch (e) { if (relire) toast.error(e?.response?.data?.detail || "Lecture de la pastille impossible"); }
  }, []);
  useEffect(() => { lirePastille(false); }, [lirePastille]);
  useEffect(() => { setAvatarCasse(false); }, [form.avatar_url]);
  const copierPastille = async () => {
    try { await navigator.clipboard.writeText(adressePastille); toast.success("Adresse de la pastille copiée."); } catch { toast.error("Copie impossible : sélectionnez l'adresse à la main."); }
  };

  const load = useCallback(async () => {
    try {
      const r = await apiClient.get("/admin/liluvine-pro/branding");
      setForm({
        name: r.data?.name || "Liluvine PRO",
        avatar_url: r.data?.avatar_url || "",
        color: r.data?.color || "fuchsia",
        tagline: r.data?.tagline || "",
      });
    } catch {
      toast.error("Erreur chargement branding");
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  const save = async () => {
    setSaving(true);
    try {
      await apiClient.put("/admin/liluvine-pro/branding", form);
      toast.success("Branding enregistré");
      await lirePastille(true);          // lot 663 : la pastille est refaite avec le nouvel avatar
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Erreur d'enregistrement");
    } finally {
      setSaving(false);
    }
  };

  const generateAvatar = async () => {
    if (!genPrompt?.trim()) { toast.error("Décrivez l'avatar à générer"); return; }
    setGenLoading(true);
    try {
      const r = await apiClient.post("/me/ai/generate-image", {
        prompt: genPrompt, icon_mode: true, aspect: "1:1",
      });
      const url = r.data?.url || r.data?.public_url;
      if (url) {
        setForm({ ...form, avatar_url: url });
        toast.success("Avatar généré ! Cliquez sur Enregistrer pour l'appliquer.");
      }
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Erreur génération avatar");
    } finally {
      setGenLoading(false);
    }
  };

  const uploadAvatar = async (file) => {
    if (!file) return;
    const fd = new FormData();
    fd.append("file", file);
    fd.append("label", "liluvine-avatar");
    try {
      const r = await apiClient.post("/me/media-library", fd, {
        headers: { "Content-Type": "multipart/form-data" },
      });
      const url = r.data?.public_url || r.data?.url;
      if (url) {
        setForm({ ...form, avatar_url: url });
        toast.success("Avatar uploadé. Cliquez sur Enregistrer pour l'appliquer.");
      }
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Erreur upload");
    }
  };

  return (
    <section className="rounded-xl border border-pink-200 bg-gradient-to-br from-pink-50/40 to-white p-5 space-y-4" data-testid="liluvine-branding-section">
      <header className="flex items-center gap-2">
        <Palette className="h-5 w-5 text-pink-600" />
        <h2 className="text-base font-display font-bold text-pink-900">Liluvine PRO — Personnalisation visuelle</h2>
      </header>
      <p className="text-xs text-slate-600">
        Définissez le nom, l'avatar et la couleur de votre assistant IA. Visibles dans la page Liluvine PRO et les toasts temps réel.
      </p>

      <div className="grid sm:grid-cols-3 gap-4">
        {/* Preview */}
        <div className="rounded-xl bg-white ring-1 ring-slate-200 p-4 flex flex-col items-center justify-center text-center">
          <div className={`relative h-20 w-20 rounded-full ring-4 ring-${form.color || "fuchsia"}-200 bg-${form.color || "fuchsia"}-100 overflow-hidden flex items-center justify-center`}>
            {form.avatar_url && !avatarCasse ? (
              <img src={form.avatar_url} alt="avatar" onError={() => setAvatarCasse(true)} className="absolute inset-0 h-full w-full object-cover" />
            ) : (
              <Bot className={`h-10 w-10 text-${form.color || "fuchsia"}-600`} />
            )}
          </div>
          <p className="mt-2 text-sm font-semibold text-slate-800" data-testid="liluvine-branding-preview-name">{form.name || "Liluvine PRO"}</p>
          {form.tagline && <p className="text-[10px] text-slate-500">{form.tagline}</p>}
          {form.avatar_url && avatarCasse && <p className="mt-1 text-[11px] font-semibold text-red-700" data-testid="liluvine-avatar-casse">⚠ L'image de l'avatar est introuvable : générez ou chargez de nouveau l'avatar, puis enregistrez.</p>}
        </div>

        {/* Fields */}
        <div className="sm:col-span-2 space-y-3">
          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1">Nom affiché</label>
            <input type="text" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })}
              maxLength={80} placeholder="Liluvine PRO"
              className="w-full text-sm rounded-lg border border-slate-300 px-3 py-2"
              data-testid="liluvine-branding-name" />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1">Tagline (sous le nom)</label>
            <input type="text" value={form.tagline} onChange={(e) => setForm({ ...form, tagline: e.target.value })}
              maxLength={160} placeholder="Assistant IA SAWALI · disponible 24/7"
              className="w-full text-sm rounded-lg border border-slate-300 px-3 py-2"
              data-testid="liluvine-branding-tagline" />
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1">Couleur d'accent</label>
            <div className="flex flex-wrap gap-2">
              {COLORS.map((c) => (
                <button key={c.id} type="button"
                  onClick={() => setForm({ ...form, color: c.id })}
                  className={`flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs ring-2 transition ${form.color === c.id ? "ring-slate-900" : "ring-transparent hover:ring-slate-300"}`}
                  data-testid={`liluvine-branding-color-${c.id}`}>
                  <span className={`h-4 w-4 rounded-full ${c.swatch}`} />
                  {c.label}
                </button>
              ))}
            </div>
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1">URL avatar (optionnel)</label>
            <input type="text" value={form.avatar_url} onChange={(e) => setForm({ ...form, avatar_url: e.target.value })}
              maxLength={2000} placeholder="https://… ou /api/files/…"
              className="w-full text-sm rounded-lg border border-slate-300 px-3 py-2 font-mono"
              data-testid="liluvine-branding-avatar-url" />
          </div>
        </div>
      </div>

      {/* Generate / upload */}
      <div className="rounded-lg bg-pink-50/60 ring-1 ring-pink-200 p-3 space-y-2">
        <p className="text-xs font-medium text-pink-900 flex items-center gap-1">
          <Sparkles className="h-3.5 w-3.5" /> Générer l'avatar avec l'IA Gemini Nano Banana
        </p>
        <textarea value={genPrompt} onChange={(e) => setGenPrompt(e.target.value)} rows={2}
          className="w-full text-xs rounded-lg border border-pink-300 px-3 py-2 bg-white"
          data-testid="liluvine-branding-gen-prompt" />
        <div className="flex gap-2 flex-wrap">
          <button type="button" onClick={generateAvatar} disabled={genLoading}
            className="inline-flex items-center gap-1 rounded-lg bg-pink-600 hover:bg-pink-700 text-white text-xs px-3 py-1.5 disabled:opacity-50"
            data-testid="liluvine-branding-gen-avatar">
            <Sparkles className="h-3.5 w-3.5" /> {genLoading ? "Génération…" : "Générer"}
          </button>
          <label className="inline-flex items-center gap-1 rounded-lg ring-1 ring-pink-300 hover:bg-pink-50 text-pink-700 text-xs px-3 py-1.5 cursor-pointer">
            <ImagePlus className="h-3.5 w-3.5" /> Uploader une image
            <input type="file" accept="image/*" className="hidden"
              onChange={(e) => { const f = e.target.files?.[0]; if (f) uploadAvatar(f); e.target.value = ""; }} />
          </label>
        </div>
      </div>

      {/* Lot 663 — pastille des notifications (logo SAWALI + avatar), préparée par le serveur pour toutes les applications */}
      <div className="rounded-xl border-l-4 border-sawali-blue bg-white p-3 ring-1 ring-slate-200" data-testid="liluvine-pastille">
        <h3 className="text-sm font-bold text-slate-800">Pastille Des Notifications</h3>
        <p className="text-xs text-slate-600">Image utilisée par les bulles de notification de Liluvine : le logo de SAWALI SMART SYSTEMS, avec l'avatar posé par-dessus, un peu décalé. Sans avatar valable, le logo seul.</p>
        <div className="mt-2 flex flex-wrap items-center gap-3">
          <div className="flex items-end gap-2 rounded-lg bg-slate-100 p-2">
            <img src={`${adressePastille}?taille=96&v=${pastille?.version || ""}`} alt="Pastille de Liluvine, 96 pixels" width={96} height={96} />
            <img src={`${adressePastille}?taille=48&v=${pastille?.version || ""}`} alt="Pastille de Liluvine, 48 pixels" width={48} height={48} />
          </div>
          <div className="min-w-0 flex-1 space-y-1">
            <p className={`text-xs font-semibold ${pastille?.avatar_utilise ? "text-emerald-700" : "text-amber-700"}`}>{pastille ? `${pastille.avatar_utilise ? "✓" : "⚠"} ${pastille.message}` : "Lecture en cours…"}</p>
            <code className="block break-all rounded bg-slate-100 px-2 py-1 text-[11px]">{adressePastille}?taille=192</code>
            <p className="text-[11px] text-slate-500">Tailles servies : {(pastille?.tailles || [48, 96, 192, 512]).join(", ")} pixels.</p>
          </div>
          <div className="boutons-distincts flex gap-2">
            <button type="button" onClick={() => lirePastille(true)} className="inline-flex items-center gap-1 rounded-full border border-slate-300 px-3 py-1 text-xs"><RefreshCw className="h-3 w-3" /> Actualiser</button>
            <button type="button" onClick={copierPastille} className="inline-flex items-center gap-1 rounded-full border border-slate-300 px-3 py-1 text-xs"><Copy className="h-3 w-3" /> Copier l'adresse</button>
          </div>
        </div>
      </div>

      <div className="flex justify-end">
        <button type="button" onClick={save} disabled={saving}
          className="inline-flex items-center gap-2 rounded-lg bg-pink-600 hover:bg-pink-700 text-white px-4 py-2 text-sm font-medium disabled:opacity-50"
          data-testid="liluvine-branding-save">
          <Save className="h-4 w-4" /> {saving ? "Enregistrement…" : "Enregistrer le branding"}
        </button>
      </div>
    </section>
  );
}
