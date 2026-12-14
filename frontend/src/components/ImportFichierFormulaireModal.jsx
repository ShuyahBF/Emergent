/*
  Lot 566 — « Importer un formulaire (fichier) » (page Formulaires).

  On choisit un fichier .json qui DÉCRIT un formulaire (titre, pages, champs). La fenêtre le lit dans le
  navigateur, montre un aperçu (titre, pages, nombre de champs), puis l'envoie au serveur
  (POST /me/form-imports-fichier) qui le contrôle et crée un BROUILLON privé, ouvert ensuite dans l'éditeur habituel.
  Aucune analyse par IA : le fichier est repris tel quel. Un fichier incorrect est refusé avec la raison, rien n'est créé.
*/
import React, { useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { toast } from "sonner";
import { CheckCircle2, FileJson, FolderOpen, Loader2, Upload, X } from "lucide-react";
import { apiClient } from "@/lib/api";

const TAILLE_MAX = 500_000;   // même plafond que le serveur (500 Ko)

// Lit le texte du fichier et en tire l'aperçu. Lève une erreur en français si le fichier n'est pas exploitable.
export function lireDefinition(texte) {
  let definition;
  try {
    definition = JSON.parse(texte);
  } catch {
    throw new Error("Ce fichier n'est pas un fichier JSON lisible.");
  }
  if (!definition || typeof definition !== "object" || Array.isArray(definition) || !Array.isArray(definition.pages)) {
    throw new Error("Ce fichier ne décrit pas un formulaire (il faut un titre et des pages).");
  }
  // Aperçu : une ligne par page avec son nombre de champs
  const pages = definition.pages.map((p, i) => ({
    titre: String((p && p.title) || `Page ${i + 1}`),
    champs: Array.isArray(p && p.fields) ? p.fields.length : 0,
  }));
  return {
    definition,
    apercu: { titre: String(definition.title || "(sans titre)"), pages, champs: pages.reduce((s, p) => s + p.champs, 0) },
  };
}

// Message d'erreur lisible à partir de la réponse du serveur (le détail est déjà en français)
function messageErreur(e) {
  const detail = e?.response?.data?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail) && detail[0]?.msg) return detail[0].msg;
  return "Import impossible. Vérifiez la connexion puis réessayez.";
}

export default function ImportFichierFormulaireModal({ onClose }) {
  const navigate = useNavigate();
  const inputRef = useRef(null);
  const [nomFichier, setNomFichier] = useState("");
  const [lu, setLu] = useState(null);            // { definition, apercu } une fois le fichier lu
  const [erreur, setErreur] = useState("");
  const [envoi, setEnvoi] = useState(false);
  const [cree, setCree] = useState(null);        // réponse du serveur après création

  // Choix du fichier : lecture locale et aperçu, rien n'est encore envoyé
  const choisir = async (fichier) => {
    setLu(null); setErreur(""); setCree(null);
    if (!fichier) return;
    setNomFichier(fichier.name);
    if (fichier.size > TAILLE_MAX) { setErreur("Fichier trop volumineux (500 Ko au maximum)."); return; }
    try {
      setLu(lireDefinition(await fichier.text()));
    } catch (e) {
      setErreur(e.message);
    }
  };

  // Envoi au serveur : toast « en cours » puis toast de résultat (règle 17)
  const importer = async () => {
    if (!lu || envoi) return;
    setEnvoi(true); setErreur("");
    const idToast = toast.loading("Import du formulaire en cours…");
    try {
      const { data } = await apiClient.post("/me/form-imports-fichier", lu.definition);
      setCree(data);
      toast.success(`Formulaire ${data.number} créé en brouillon : ${data.compte_rendu.pages} page(s), ${data.compte_rendu.champs} champ(s).`, { id: idToast });
    } catch (e) {
      const msg = messageErreur(e);
      setErreur(msg);
      toast.error(`Import refusé : ${msg}`, { id: idToast });
    } finally {
      setEnvoi(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-slate-900/40 flex items-center justify-center p-4" data-testid="import-fichier-modal">
      <div className="bg-white rounded-2xl shadow-2xl w-full max-w-lg max-h-[90vh] overflow-y-auto p-5 space-y-4">
        {/* En-tête : pastille de pictogramme et titre */}
        <div className="flex items-center gap-3">
          <span className="h-10 w-10 rounded-xl bg-sawali-blue/10 text-sawali-blue flex items-center justify-center shrink-0">
            <FileJson className="h-5 w-5" />
          </span>
          <div className="flex-1 min-w-0">
            <h2 className="text-lg font-display font-bold">Importer un formulaire (fichier)</h2>
            <p className="text-xs text-slate-500">Fichier .json décrivant le formulaire : il est repris tel quel, en brouillon privé.</p>
          </div>
          <button onClick={onClose} aria-label="Fermer" className="p-2 rounded-lg hover:bg-slate-100"><X className="h-4 w-4" /></button>
        </div>

        {!cree && (<>
          {/* Choix du fichier */}
          <div className="flex items-center gap-3 text-sm">
            <input ref={inputRef} type="file" accept=".json,application/json" className="hidden" data-testid="import-fichier-input"
              onChange={(e) => choisir((e.target.files || [])[0])} />
            <button type="button" onClick={() => inputRef.current?.click()} data-testid="import-fichier-choisir"
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-100 text-slate-700 hover:bg-slate-200">
              <FolderOpen className="h-4 w-4" /> Choisir le fichier
            </button>
            <span className="text-slate-500 truncate">{nomFichier || "Aucun fichier choisi"}</span>
          </div>

          {/* Aperçu de ce qui sera créé */}
          {lu && (
            <div className="bg-slate-50 ring-1 ring-slate-200 rounded-lg p-3 text-sm space-y-2" data-testid="import-fichier-apercu">
              <p className="font-semibold text-slate-800 [overflow-wrap:anywhere]">{lu.apercu.titre}</p>
              <p className="text-xs text-slate-600">{lu.apercu.pages.length} page(s) · {lu.apercu.champs} champ(s)</p>
              <ol className="text-xs text-slate-600 list-decimal pl-5 max-h-40 overflow-y-auto">
                {lu.apercu.pages.map((p, i) => <li key={i} className="truncate">{p.titre} — {p.champs} champ(s)</li>)}
              </ol>
            </div>
          )}

          {erreur && (
            <p className="text-sm text-rose-700 bg-rose-50 ring-1 ring-rose-200 rounded-lg p-3 [overflow-wrap:anywhere]" data-testid="import-fichier-erreur">{erreur}</p>
          )}

          <div className="flex justify-end gap-2 pt-1">
            <button onClick={onClose} className="inline-flex items-center gap-1 px-3 py-1.5 text-sm rounded-lg ring-1 ring-slate-300 hover:bg-slate-50">
              <X className="h-4 w-4" /> Annuler
            </button>
            <button onClick={importer} disabled={!lu || envoi} data-testid="import-fichier-importer"
              className="inline-flex items-center gap-1.5 px-4 py-1.5 text-sm font-semibold rounded-lg bg-sawali-blue text-white hover:bg-sawali-blue-light disabled:opacity-50">
              {envoi ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Upload className="h-3.5 w-3.5" />} Importer
            </button>
          </div>
        </>)}

        {/* Résultat : formulaire créé, à ouvrir dans l'éditeur */}
        {cree && (<>
          <p className="text-sm font-semibold text-emerald-700 flex items-center gap-2" data-testid="import-fichier-cree">
            <CheckCircle2 className="h-4 w-4 shrink-0" /> « {cree.title} » créé en brouillon ({cree.number})
          </p>
          <p className="text-sm text-slate-700 bg-slate-50 ring-1 ring-slate-200 rounded-lg p-3">
            {cree.compte_rendu.pages} page(s), {cree.compte_rendu.champs} champ(s) repris. Le formulaire est privé : relisez-le dans l'éditeur, puis envoyez-le.
          </p>
          <div className="flex justify-end gap-2">
            <button onClick={onClose} className="inline-flex items-center gap-1 px-3 py-1.5 text-sm rounded-lg ring-1 ring-slate-300 hover:bg-slate-50">
              <X className="h-4 w-4" /> Fermer
            </button>
            <button onClick={() => navigate(`/portal/forms/${cree.id}/edit`)} data-testid="import-fichier-ouvrir"
              className="inline-flex items-center gap-1 px-4 py-1.5 text-sm font-semibold rounded-lg bg-sawali-blue text-white hover:bg-sawali-blue-light">
              <FolderOpen className="h-4 w-4" /> Ouvrir dans l'éditeur
            </button>
          </div>
        </>)}
      </div>
    </div>
  );
}
