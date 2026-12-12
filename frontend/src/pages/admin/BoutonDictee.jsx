// BoutonDictee.jsx — DICTÉE VOCALE d'une consigne (transcription de la voix en texte, en français).
// Lot 554 : reconnaissance vocale du navigateur (Chrome, Edge, Safari) : gratuite, instantanée, texte visible pendant qu'on parle.
// Lot 556 : MODE MIXTE — au choix, ou en secours : transcription par l'IA Whisper (OpenAI) via la route existante POST /api/transcribe
//   (clé OpenAI dans les Paramètres) : plus précise sur les noms propres et les accents, fonctionne aussi sous Firefox ;
//   on enregistre, puis le texte arrive quelques secondes après l'arrêt. Le choix du moteur est mémorisé sur ce navigateur.
//   Secours automatique : si le navigateur n'a pas la reconnaissance vocale, ou si elle échoue (service indisponible), Whisper est proposé.
// Rien n'est envoyé à Liluvine avant le « Valider » habituel : le texte dicté arrive dans le champ, où on peut le corriger.
// Props : valeur (texte actuel du champ), onChange(nouveauTexte), disabled, testid.
import React, { useEffect, useRef, useState } from "react";
import { Loader2, Mic, Square } from "lucide-react";
import { toast } from "sonner";
import { apiClient } from "@/lib/api";

const Reconnaissance = typeof window !== "undefined" ? (window.SpeechRecognition || window.webkitSpeechRecognition) : null;
const CLE_MODE = "sawali_dictee_moteur";
// Lot 557 : moteur par défaut réglé par l'administrateur (Paramètres) ; le choix personnel mémorisé sur ce navigateur reste prioritaire.
let moteurDefautServeur = null;                       // lu une seule fois (cache de la page)
const choixPersonnel = () => { try { const m = localStorage.getItem(CLE_MODE); if (m === "navigateur" || m === "whisper") return m; } catch { /* stockage indisponible */ } return null; };
const lireMode = () => {
  const m = choixPersonnel() || moteurDefautServeur || "navigateur";
  return m === "navigateur" && !Reconnaissance ? "whisper" : m;      // navigateur sans reconnaissance vocale : Whisper
};

export default function BoutonDictee({ valeur, onChange, disabled = false, testid = "bouton-dictee" }) {
  const [mode, setMode] = useState(lireMode);          // « navigateur » ou « whisper »
  const [etat, setEtat] = useState("repos");           // repos · ecoute · transcription
  const reco = useRef(null);                           // reconnaissance du navigateur
  const enreg = useRef(null);                          // MediaRecorder (Whisper)
  const flux = useRef(null);
  const morceaux = useRef([]);
  const base = useRef("");                             // texte déjà dans le champ au moment où la dictée commence
  const valeurRef = useRef(valeur); valeurRef.current = valeur;
  const onChangeRef = useRef(onChange); onChangeRef.current = onChange;

  // Lot 557 : au premier affichage, lit le moteur par défaut des Paramètres et l'applique si la personne n'a pas fait de choix personnel
  useEffect(() => {
    if (moteurDefautServeur) return;
    apiClient.get("/admin/liluvine-dictee").then((r) => {
      moteurDefautServeur = r.data?.moteur === "whisper" ? "whisper" : "navigateur";
      if (!choixPersonnel()) setMode(lireMode());
    }).catch(() => { /* réglage illisible : on garde le comportement habituel */ });
  }, []);
  const choisir = (m) => { setMode(m); try { localStorage.setItem(CLE_MODE, m); } catch { /* stockage indisponible */ } };
  const lacher = () => { try { flux.current?.getTracks().forEach((t) => t.stop()); } catch { /* déjà libéré */ } flux.current = null; };
  // Arrêt propre si l'écran se ferme pendant la dictée
  useEffect(() => () => { try { reco.current?.stop(); } catch { /* arrêtée */ } try { enreg.current?.stop(); } catch { /* arrêté */ } lacher(); }, []);

  const poser = (dit) => {
    const avant = base.current; const sep = avant && !/\s$/.test(avant) ? " " : "";
    onChangeRef.current(`${avant}${sep}${String(dit || "").trim()}`.slice(0, 1500));
  };

  // ---- Moteur 1 : navigateur ------------------------------------------------------------------------------------------------
  const demarrerNavigateur = () => {
    const r = new Reconnaissance();
    r.lang = "fr-FR"; r.continuous = true; r.interimResults = true;
    r.onresult = (ev) => { let dit = ""; for (let i = 0; i < ev.results.length; i += 1) dit += ev.results[i][0].transcript; poser(dit); };
    r.onerror = (ev) => {
      setEtat("repos");
      if (ev?.error === "not-allowed") toast.error("Microphone refusé : autorisez-le dans le navigateur.");
      else if (ev?.error === "no-speech") toast.error("Aucune voix entendue.");
      else { choisir("whisper"); toast.error("La reconnaissance du navigateur est indisponible : le moteur IA Whisper est activé, appuyez de nouveau sur « Dicter »."); }   // secours automatique
    };
    r.onend = () => { setEtat((e) => { if (e === "ecoute") toast.success("Dictée terminée : relisez le texte, puis « Faire comprendre à Liluvine »."); return e === "ecoute" ? "repos" : e; }); };
    try { r.start(); reco.current = r; setEtat("ecoute"); } catch { toast.error("Impossible de démarrer le micro."); }
  };

  // ---- Moteur 2 : IA Whisper (enregistrement puis envoi) ------------------------------------------------------------------
  const demarrerWhisper = async () => {
    if (typeof MediaRecorder === "undefined" || !navigator.mediaDevices?.getUserMedia) { toast.error("Ce navigateur ne sait pas enregistrer le micro."); return; }
    try {
      const f = await navigator.mediaDevices.getUserMedia({ audio: true });
      flux.current = f; morceaux.current = [];
      const mr = new MediaRecorder(f);
      mr.ondataavailable = (e) => { if (e.data?.size) morceaux.current.push(e.data); };
      mr.onstop = async () => {
        lacher();
        const blob = new Blob(morceaux.current, { type: mr.mimeType || "audio/webm" });
        if (blob.size < 800) { setEtat("repos"); toast.error("Enregistrement trop court."); return; }
        setEtat("transcription"); toast("Transcription IA en cours…");
        try {
          const fd = new FormData();
          fd.append("file", blob, `consigne.${(blob.type || "").includes("mp4") ? "m4a" : "webm"}`); fd.append("language", "fr");
          const r = await apiClient.post("/transcribe", fd, { headers: { "Content-Type": "multipart/form-data" } });
          const texte = String(r.data?.text || "").trim();
          if (texte) { poser(texte); toast.success("Transcription terminée : relisez le texte, puis « Faire comprendre à Liluvine »."); } else toast.error("Aucune voix reconnue.");
        } catch (e) {
          const detail = e?.response?.data?.detail || "Transcription impossible";
          toast.error(detail);
          if (e?.response?.status === 503 && Reconnaissance) choisir("navigateur");        // clé OpenAI absente : retour au navigateur
        } finally { setEtat("repos"); }
      };
      mr.start(); enreg.current = mr; setEtat("ecoute");
    } catch { lacher(); toast.error("Microphone refusé ou introuvable : autorisez-le dans le navigateur."); }
  };

  const demarrer = () => {
    base.current = String(valeurRef.current || "");
    toast(mode === "whisper" ? "Enregistrement en cours… parlez, puis appuyez sur « Arrêter »." : "Dictée en cours… parlez maintenant.");
    if (mode === "navigateur" && Reconnaissance) demarrerNavigateur(); else demarrerWhisper();
  };
  const arreter = () => { try { reco.current?.stop(); } catch { /* arrêtée */ } try { if (enreg.current?.state === "recording") enreg.current.stop(); } catch { /* arrêté */ } };

  const occupe = etat === "transcription";
  return (
    <span className="inline-flex items-center gap-1">
      <button type="button" onClick={etat === "ecoute" ? arreter : demarrer} disabled={disabled || occupe} data-testid={testid}
        aria-label={etat === "ecoute" ? "Arrêter la dictée vocale" : "Dicter la consigne à la voix"} title={etat === "ecoute" ? "Arrêter la dictée" : "Dicter à la voix"}
        className={`inline-flex items-center gap-1 rounded-full border px-3 py-1 text-xs font-semibold disabled:opacity-50 ${etat === "ecoute" ? "border-red-300 bg-red-50 text-red-700 animate-pulse" : "border-orange-600 bg-orange-500 text-white hover:bg-orange-600"}`}>
        {etat === "ecoute" ? <Square className="w-4 h-4" /> : occupe ? <Loader2 className="w-4 h-4 animate-spin" /> : <Mic className="w-4 h-4" />}
        {etat === "ecoute" ? "Arrêter la dictée" : occupe ? "Transcription…" : "Dicter"}
      </button>
      {/* Choix du moteur (mémorisé) : navigateur = instantané et gratuit ; IA Whisper = plus précis, marche partout */}
      <select value={mode} onChange={(e) => choisir(e.target.value)} disabled={etat !== "repos"} aria-label="Moteur de dictée" title="Moteur de dictée" data-testid={`${testid}-moteur`}
        className="rounded-full border border-slate-300 bg-white px-2 py-1 text-xs text-slate-800">
        {Reconnaissance && <option value="navigateur">Navigateur (instantané)</option>}
        <option value="whisper">IA Whisper (précis)</option>
      </select>
    </span>
  );
}
