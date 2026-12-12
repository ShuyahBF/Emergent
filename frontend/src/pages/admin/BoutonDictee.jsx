// BoutonDictee.jsx — lot 554 : DICTÉE VOCALE d'une consigne (transcription de la voix en texte, en français).
// Utilise la reconnaissance vocale du navigateur (Chrome, Edge, Safari ; absente de Firefox) : rien n'est envoyé à SAWALI avant le « Valider » habituel,
// le texte dicté arrive dans le champ, où on peut le corriger au clavier. Un deuxième appui arrête la dictée.
// Props : valeur (texte actuel du champ), onChange(nouveauTexte), disabled, testid.
import React, { useEffect, useRef, useState } from "react";
import { Mic, Square } from "lucide-react";
import { toast } from "sonner";

const Reconnaissance = typeof window !== "undefined" ? (window.SpeechRecognition || window.webkitSpeechRecognition) : null;

export default function BoutonDictee({ valeur, onChange, disabled = false, testid = "bouton-dictee" }) {
  const [ecoute, setEcoute] = useState(false);
  const reco = useRef(null);
  const base = useRef("");                 // texte déjà dans le champ au moment où la dictée commence
  const valeurRef = useRef(valeur); valeurRef.current = valeur;
  const onChangeRef = useRef(onChange); onChangeRef.current = onChange;

  // Arrêt propre si l'écran se ferme pendant la dictée
  useEffect(() => () => { try { reco.current?.stop(); } catch { /* déjà arrêtée */ } }, []);

  const demarrer = () => {
    if (!Reconnaissance) { toast.error("La dictée vocale n'est pas disponible dans ce navigateur : utilisez Chrome ou Edge."); return; }
    toast("Dictée en cours… parlez maintenant.");
    base.current = String(valeurRef.current || "");
    const r = new Reconnaissance();
    r.lang = "fr-FR"; r.continuous = true; r.interimResults = true;
    r.onresult = (ev) => {
      let dit = "";
      for (let i = 0; i < ev.results.length; i += 1) dit += ev.results[i][0].transcript;
      const avant = base.current;
      const sep = avant && !/\s$/.test(avant) ? " " : "";
      onChangeRef.current(`${avant}${sep}${dit.trim()}`.slice(0, 1500));
    };
    r.onerror = (ev) => {
      setEcoute(false);
      toast.error(ev?.error === "not-allowed" ? "Microphone refusé : autorisez-le dans le navigateur." : ev?.error === "no-speech" ? "Aucune voix entendue." : "Dictée interrompue.");
    };
    r.onend = () => { setEcoute(false); toast.success("Dictée terminée : relisez le texte, puis « Faire comprendre à Liluvine »."); };
    try { r.start(); reco.current = r; setEcoute(true); } catch { toast.error("Impossible de démarrer le micro."); }
  };
  const arreter = () => { try { reco.current?.stop(); } catch { /* déjà arrêtée */ } };

  if (!Reconnaissance) return null;       // navigateur sans reconnaissance vocale : pas de bouton inutile
  return (
    <button type="button" onClick={ecoute ? arreter : demarrer} disabled={disabled} data-testid={testid}
      aria-label={ecoute ? "Arrêter la dictée vocale" : "Dicter la consigne à la voix"} title={ecoute ? "Arrêter la dictée" : "Dicter à la voix"}
      className={`inline-flex items-center gap-1 rounded-full border px-3 py-1 text-xs font-semibold disabled:opacity-50 ${ecoute ? "border-red-300 bg-red-50 text-red-700 animate-pulse" : "border-violet-300 bg-violet-50 text-violet-800 hover:bg-violet-100"}`}>
      {ecoute ? <Square className="w-4 h-4" /> : <Mic className="w-4 h-4" />}
      {ecoute ? "Arrêter la dictée" : "Dicter"}
    </button>
  );
}
