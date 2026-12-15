// ConfigurateurGraphiques.jsx — lot 570 : onglet « Graphiques » du configurateur de coûts (porté d'ALBARKA, lots 133 et 134).
// Il dessine les 3 scénarios de l'ENSEMBLE ouvert (`ensemble` = son identifiant).
//
// Ce que fait l'onglet :
//   - il dessine les coûts des 3 scénarios : coût initial, récurrent par mois et coût global ;
//   - une liste déroulante choisit le graphe (vue d'ensemble sur UN graphique, barres, barres empilées, lignes, aires, camemberts) ;
//   - « Imprimer » ouvre une page à imprimer avec le graphe affiché, la légende et le tableau des valeurs ;
//   - chaque scénario garde SA couleur, la même dans tous les graphes ;
//   - il se met à jour tout seul : relevé du serveur toutes les 5 secondes, et les réglages en cours de saisie
//     dans un scénario (pas encore enregistrés) sont repris tout de suite (`apercus`).
// Il ne reçoit que des totaux : ni prix de revient, ni marge.
import React, { useEffect, useMemo, useRef, useState } from "react";
import { BarChart, Bar, LineChart, Line, AreaChart, Area, PieChart, Pie, Cell, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, LabelList } from "recharts";
import { BarChart3, Printer } from "lucide-react";
import { apiClient } from "@/lib/api";
// Message d'erreur du serveur (texte de `detail`), sinon le message par défaut
const extractError = (e, defaut) => (typeof e?.response?.data?.detail === "string" ? e.response.data.detail : defaut);
import { fr, lettre, nombre } from "@/lib/configurateurCouts";

// Une couleur par scénario (vert, orange, bleu) : contrôlées pour rester distinctes, y compris pour les daltoniens
export const COULEURS_SCENARIOS = { 1: "#109A5F", 2: "#E8590C", 3: "#2563EB" };
// Liste des graphes proposés (liste finie = liste déroulante)
export const GRAPHES = [
  { id: "ensemble", libelle: "Vue d'ensemble — tous les coûts sur un même graphique" },
  { id: "barres", libelle: "Barres — les trois coûts côte à côte" },
  { id: "empile", libelle: "Barres empilées — initial + récurrent = global" },
  { id: "lignes", libelle: "Lignes — coût cumulé mois par mois" },
  { id: "aires", libelle: "Aires — coût cumulé mois par mois" },
  { id: "camembert", libelle: "Camemberts — part de chaque scénario" },
];
// Les trois coûts à distinguer
const MESURES = [
  { cle: "initial", titre: "Coût initial" },
  { cle: "mensuel", titre: "Récurrent par mois" },
  { cle: "total", titre: "Coût global" },
];
const ACTUALISATION_MS = 5000;

// Montant abrégé pour les axes (1,2 M ; 350 k) : la valeur exacte est dans l'infobulle et le tableau
const court = (v) => (Math.abs(v) >= 1e6 ? `${(v / 1e6).toLocaleString("fr-FR", { maximumFractionDigits: 1 })} M` : Math.abs(v) >= 1e3 ? `${Math.round(v / 1e3)} k` : `${v}`);
// Valeur exacte au-dessus d'une barre, sur UNE ligne (texte gris ardoise : la couleur reste réservée aux barres)
const etiquette = ({ x, y, width, value }) => <text x={x + width / 2} y={y - 6} textAnchor="middle" fontSize={11} fill="#334155">{fr(value)}</text>;
// Pourcentage à côté d'une part de camembert, même encre que le reste du texte
const part = ({ x, y, textAnchor, percent }) => <text x={x} y={y} textAnchor={textAnchor} dominantBaseline="central" fontSize={12} fill="#334155">{`${Math.round(percent * 100)} %`}</text>;
const infobulle = { formatter: (v, nom) => [`${fr(v)} FCFA`, nom], contentStyle: { fontSize: 12, borderRadius: 8 } };

export default function ConfigurateurGraphiques({ ensemble: ensembleId, numero = "", apercus = {} }) {
  const [serveur, setServeur] = useState(null);        // coûts ENREGISTRÉS des 3 scénarios
  const [erreur, setErreur] = useState("");
  const [graphe, setGraphe] = useState("ensemble");
  const [releve, setReleve] = useState(null);          // heure du dernier relevé réussi

  // Relevé à l'ouverture, puis toutes les 5 secondes et au retour sur la page (arrêté quand l'onglet est fermé)
  useEffect(() => {
    let actif = true;
    setServeur(null);                                  // autre ensemble : on repart d'un relevé neuf
    const lire = () => apiClient.get("/admin/configurateur-couts/graphique", { params: { ensemble: ensembleId } })
      .then(({ data }) => { if (actif) { setServeur(data.scenarios || []); setReleve(new Date()); setErreur(""); } })
      .catch((e) => { if (actif) setErreur(extractError(e, "Lecture des coûts impossible")); });
    lire();
    const minuteur = setInterval(() => { if (!document.hidden) lire(); }, ACTUALISATION_MS);
    window.addEventListener("focus", lire);
    return () => { actif = false; clearInterval(minuteur); window.removeEventListener("focus", lire); };
  }, [ensembleId]);

  // Données dessinées : le relevé du serveur, remplacé par l'aperçu d'un scénario en cours de modification
  const scenarios = useMemo(() => (serveur || []).map((s) => {
    const a = apercus[s.numero];
    const v = a ? { ...s, ...a } : s;
    const mois = Math.max(1, Math.round(nombre(v.mois)));
    return { numero: s.numero, nom: v.nom || `Scénario ${lettre(s.numero)}`, mois, initial: nombre(v.initial), mensuel: nombre(v.mensuel),
      recurrent: nombre(v.mensuel) * mois, total: nombre(v.initial) + nombre(v.mensuel) * mois, enCours: !!a, couleur: COULEURS_SCENARIOS[s.numero] || "#64748b" };
  }), [serveur, apercus]);

  // Courbes : coût cumulé de chaque scénario, du mois 0 (coût initial) à la fin de sa durée (coût global)
  const cumul = useMemo(() => {
    const fin = Math.max(1, ...scenarios.map((s) => s.mois));
    return Array.from({ length: fin + 1 }, (_, m) => {
      const point = { mois: m };
      scenarios.forEach((s) => { if (m <= s.mois) point[`s${s.numero}`] = s.initial + s.mensuel * m; });
      return point;
    });
  }, [scenarios]);

  // vue d'ensemble : UN graphique, un groupe de barres par coût, une barre par scénario (même échelle pour comparer)
  const ensembleDonnees = useMemo(() => [["initial", "Coût initial"], ["mensuel", "Récurrent par mois"], ["recurrent", "Récurrent sur la durée"], ["total", "Coût global"]]
    .map(([cle, titre]) => Object.fromEntries([["mesure", titre], ...scenarios.map((s) => [`s${s.numero}`, s[cle]])])), [scenarios]);

  // impression : une page à part reçoit le graphe AFFICHÉ (dessin recopié tel quel), la légende des couleurs
  // et le tableau des valeurs ; la fenêtre d'impression du navigateur s'ouvre aussitôt
  const zone = useRef(null);
  const imprimer = () => {
    const echapper = (t) => String(t).replace(/[&<>]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" }[c]));
    const cartes = [...(zone.current ? zone.current.querySelectorAll("[data-graphe]") : [])].map((carte) => {
      const dessin = carte.querySelector("svg.recharts-surface");
      return `<section><h2>${echapper(carte.getAttribute("data-graphe"))}</h2>${dessin ? dessin.outerHTML : ""}</section>`;
    }).join("");
    const legende = scenarios.map((s) => `<span class="pastille" style="background:${s.couleur}"></span>${echapper(s.nom)}`).join(" &nbsp; ");
    const lignes = scenarios.map((s) => `<tr><td><span class="pastille" style="background:${s.couleur}"></span>${echapper(s.nom)}</td><td class="d">${fr(s.initial)}</td><td class="d">${fr(s.mensuel)}</td><td class="d">${s.mois}</td><td class="d">${fr(s.recurrent)}</td><td class="d"><b>${fr(s.total)}</b></td></tr>`).join("");
    const titre = (GRAPHES.find((g) => g.id === graphe) || {}).libelle || "";
    const page = window.open("", "_blank");
    if (!page) return;
    page.document.write(`<!doctype html><html lang="fr"><head><meta charset="utf-8"><title>Graphiques des coûts — SAWALI</title><style>
      body{font-family:Arial,Helvetica,sans-serif;color:#1f2937;margin:24px}h1{color:#0E1F3D;font-size:20px;margin:0 0 4px}h2{color:#0E1F3D;font-size:14px;margin:0 0 4px}
      p{margin:0 0 12px;font-size:12px;color:#475569}.cartes{display:flex;flex-wrap:wrap;gap:12px}section{flex:1 1 30%;border:1px solid #cbd5e1;border-radius:8px;padding:10px;break-inside:avoid}
      svg{max-width:100%;height:auto}.pastille{display:inline-block;width:11px;height:11px;border-radius:2px;margin-right:6px;vertical-align:middle}
      table{border-collapse:collapse;width:100%;margin-top:16px;font-size:12px}th,td{border:1px solid #cbd5e1;padding:6px 8px;text-align:left}th{background:#e0f2fe}.d{text-align:right}
      @media print{@page{size:A4 landscape;margin:12mm}}</style></head><body>
      <h1>Configurateur de coûts — graphiques des scénarios</h1><p>${echapper(numero || "Brouillon (non numéroté)")} · ${echapper(titre)} · imprimé le ${new Date().toLocaleString("fr-FR")} · montants en FCFA</p>
      <p>${legende}</p><div class="cartes">${cartes}</div>
      <table><thead><tr><th>Scénario</th><th class="d">Coût initial</th><th class="d">Récurrent par mois</th><th class="d">Durée (mois)</th><th class="d">Récurrent sur la durée</th><th class="d">Coût global</th></tr></thead><tbody>${lignes}</tbody></table>
      </body></html>`);
    page.document.close();
    page.focus();
    setTimeout(() => page.print(), 300);
  };

  if (erreur && !serveur) return <div className="rounded-xl border border-slate-200 bg-white p-4 text-sm text-red-700">{erreur}</div>;
  if (!serveur) return <div className="rounded-xl border border-slate-200 bg-white p-4 text-sm text-muted-foreground">Patientez…</div>;

  // Petit graphe en barres d'UNE mesure (chaque mesure a sa propre échelle : un coût mensuel resterait invisible à côté du global)
  const barresMesure = (m) => (
    <div key={m.cle} className="rounded-xl border border-slate-200 bg-white p-3" data-graphe={m.titre} data-testid={`graphe-${m.cle}`}>
      <h3 className="text-sm font-semibold text-[#0E1F3D] mb-1">{m.titre}</h3>
      <ResponsiveContainer width="100%" height={260}>
        <BarChart data={scenarios} margin={{ top: 22, right: 8, left: 0, bottom: 0 }} barCategoryGap="28%">
          <CartesianGrid stroke="#e2e8f0" vertical={false} />
          <XAxis dataKey="nom" tick={{ fontSize: 12, fill: "#475569" }} tickLine={false} axisLine={{ stroke: "#cbd5e1" }} />
          <YAxis tickFormatter={court} tick={{ fontSize: 11, fill: "#64748b" }} tickLine={false} axisLine={false} width={48} />
          <Tooltip {...infobulle} cursor={{ fill: "rgba(56, 189, 248, 0.16)" }} />
          <Bar dataKey={m.cle} name={m.titre} radius={[4, 4, 0, 0]} maxBarSize={56} isAnimationActive={false}>
            {scenarios.map((s) => <Cell key={s.numero} fill={s.couleur} />)}
            <LabelList dataKey={m.cle} content={etiquette} />
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  );

  // Camembert d'UNE mesure : part de chaque scénario
  const camembertMesure = (m) => (
    <div key={m.cle} className="rounded-xl border border-slate-200 bg-white p-3" data-graphe={m.titre} data-testid={`graphe-${m.cle}`}>
      <h3 className="text-sm font-semibold text-[#0E1F3D] mb-1">{m.titre}</h3>
      <ResponsiveContainer width="100%" height={260}>
        <PieChart>
          <Pie data={scenarios} dataKey={m.cle} nameKey="nom" outerRadius={88} stroke="#ffffff" strokeWidth={2} isAnimationActive={false}
            label={part} labelLine={false}>
            {scenarios.map((s) => <Cell key={s.numero} fill={s.couleur} />)}
          </Pie>
          <Tooltip {...infobulle} />
        </PieChart>
      </ResponsiveContainer>
    </div>
  );

  // Courbes ou aires du coût cumulé : départ = coût initial, pente = récurrent par mois, arrivée = coût global
  const Courbes = graphe === "aires" ? AreaChart : LineChart;
  const cumulatif = (
    <div className="rounded-xl border border-slate-200 bg-white p-3" data-graphe="Coût cumulé mois par mois" data-testid="graphe-cumul">
      <h3 className="text-sm font-semibold text-[#0E1F3D]">Coût cumulé mois par mois</h3>
      <p className="text-xs text-muted-foreground mb-1">Départ de la courbe = coût initial ; pente = récurrent par mois ; arrivée = coût global.</p>
      <ResponsiveContainer width="100%" height={360}>
        <Courbes data={cumul} margin={{ top: 10, right: 16, left: 0, bottom: 4 }}>
          <CartesianGrid stroke="#e2e8f0" vertical={false} />
          <XAxis dataKey="mois" tick={{ fontSize: 11, fill: "#64748b" }} tickLine={false} axisLine={{ stroke: "#cbd5e1" }} tickFormatter={(m) => `M${m}`} />
          <YAxis tickFormatter={court} tick={{ fontSize: 11, fill: "#64748b" }} tickLine={false} axisLine={false} width={48} />
          <Tooltip {...infobulle} labelFormatter={(m) => (m === 0 ? "Départ (coût initial)" : `Mois ${m}`)} />
          {scenarios.map((s) => (graphe === "aires"
            ? <Area key={s.numero} type="linear" dataKey={`s${s.numero}`} name={s.nom} stroke={s.couleur} strokeWidth={2} fill={s.couleur} fillOpacity={0.12} dot={false} isAnimationActive={false} />
            : <Line key={s.numero} type="linear" dataKey={`s${s.numero}`} name={s.nom} stroke={s.couleur} strokeWidth={2} dot={false} activeDot={{ r: 5 }} isAnimationActive={false} />))}
        </Courbes>
      </ResponsiveContainer>
    </div>
  );

  // Barres empilées : une barre par scénario, coût initial (couleur pleine) + récurrent sur la durée (couleur claire) = global
  const empile = (
    <div className="rounded-xl border border-slate-200 bg-white p-3" data-graphe="Coût global = coût initial + récurrent sur la durée" data-testid="graphe-empile">
      <h3 className="text-sm font-semibold text-[#0E1F3D]">Coût global = coût initial + récurrent sur la durée</h3>
      <p className="text-xs text-muted-foreground mb-1">Bas de la barre, couleur pleine : coût initial. Haut, couleur claire : récurrent sur la durée. Hauteur totale : coût global.</p>
      <ResponsiveContainer width="100%" height={360}>
        <BarChart data={scenarios} margin={{ top: 22, right: 8, left: 0, bottom: 0 }} barCategoryGap="30%">
          <CartesianGrid stroke="#e2e8f0" vertical={false} />
          <XAxis dataKey="nom" tick={{ fontSize: 12, fill: "#475569" }} tickLine={false} axisLine={{ stroke: "#cbd5e1" }} />
          <YAxis tickFormatter={court} tick={{ fontSize: 11, fill: "#64748b" }} tickLine={false} axisLine={false} width={48} />
          <Tooltip {...infobulle} cursor={{ fill: "rgba(56, 189, 248, 0.16)" }} />
          <Bar dataKey="initial" name="Coût initial" stackId="g" maxBarSize={72} stroke="#ffffff" strokeWidth={2} isAnimationActive={false}>
            {scenarios.map((s) => <Cell key={s.numero} fill={s.couleur} />)}
          </Bar>
          <Bar dataKey="recurrent" name="Récurrent sur la durée" stackId="g" maxBarSize={72} radius={[4, 4, 0, 0]} stroke="#ffffff" strokeWidth={2} isAnimationActive={false}>
            {scenarios.map((s) => <Cell key={s.numero} fill={s.couleur} fillOpacity={0.45} />)}
            <LabelList dataKey="total" content={etiquette} />
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  );

  // vue d'ensemble : les trois scénarios et tous les coûts sur UN seul graphique
  const ensemble = (
    <div className="rounded-xl border border-slate-200 bg-white p-3" data-graphe="Tous les coûts des trois scénarios" data-testid="graphe-ensemble">
      <h3 className="text-sm font-semibold text-[#0E1F3D]">Tous les coûts des trois scénarios</h3>
      <p className="text-xs text-muted-foreground mb-1">Une même échelle pour tout comparer : coût global = coût initial + récurrent sur la durée.</p>
      <ResponsiveContainer width="100%" height={400}>
        <BarChart data={ensembleDonnees} margin={{ top: 22, right: 8, left: 0, bottom: 0 }} barCategoryGap="18%" barGap={6}>
          <CartesianGrid stroke="#e2e8f0" vertical={false} />
          <XAxis dataKey="mesure" tick={{ fontSize: 12, fill: "#475569" }} tickLine={false} axisLine={{ stroke: "#cbd5e1" }} />
          <YAxis tickFormatter={court} tick={{ fontSize: 11, fill: "#64748b" }} tickLine={false} axisLine={false} width={48} />
          <Tooltip {...infobulle} cursor={{ fill: "rgba(56, 189, 248, 0.16)" }} />
          {scenarios.map((s) => (
            <Bar key={s.numero} dataKey={`s${s.numero}`} name={s.nom} fill={s.couleur} radius={[4, 4, 0, 0]} maxBarSize={64} isAnimationActive={false}>
              <LabelList dataKey={`s${s.numero}`} content={etiquette} />
            </Bar>
          ))}
        </BarChart>
      </ResponsiveContainer>
    </div>
  );

  return (
    <div className="space-y-4" data-testid="configurateur-graphiques" ref={zone}>
      {/* Choix du graphe, légende des couleurs et état de l'actualisation */}
      <div className="rounded-xl border border-slate-200 bg-white p-4 border-l-4 border-l-[#1E90FF] flex flex-wrap items-end justify-between gap-3">
        <label className="block">
          <span className="mb-1 flex items-center gap-1 text-xs font-semibold text-slate-700"><BarChart3 className="h-3.5 w-3.5 text-[#1E90FF]" /> Graphe</span>
          <select className="rounded-md border border-slate-300 bg-white px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-[#1E90FF]" value={graphe} onChange={(e) => setGraphe(e.target.value)} data-testid="graphe-choix">
            {GRAPHES.map((g) => <option key={g.id} value={g.id}>{g.libelle}</option>)}
          </select>
        </label>
        <div className="flex flex-wrap items-center gap-4 text-sm" data-testid="graphe-legende">
          {scenarios.map((s) => (
            <span key={s.numero} className="inline-flex items-center gap-1.5 text-slate-700">
              <span className="inline-block h-3 w-3 rounded-sm" style={{ background: s.couleur }} /> {s.nom}
            </span>
          ))}
        </div>
        <button type="button" className="inline-flex items-center gap-1 rounded-md border border-slate-300 bg-white px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50" onClick={imprimer} title="Imprimer le graphe affiché, la légende et le tableau des valeurs" data-testid="graphe-imprimer">
          <Printer className="h-4 w-4" /> Imprimer
        </button>
        <p className="text-xs text-muted-foreground" data-testid="graphe-releve">
          <span className="mr-1 inline-block h-2 w-2 rounded-full bg-[#1E90FF] align-middle" />
          Actualisé automatiquement{releve ? ` · ${releve.toLocaleTimeString("fr-FR")}` : ""}{erreur ? " · serveur injoignable, dernier relevé affiché" : ""}
        </p>
      </div>

      {/* Le graphe choisi */}
      {graphe === "ensemble" && ensemble}
      {graphe === "barres" && <div className="grid gap-4 md:grid-cols-3">{MESURES.map(barresMesure)}</div>}
      {graphe === "camembert" && <div className="grid gap-4 md:grid-cols-3">{MESURES.map(camembertMesure)}</div>}
      {graphe === "empile" && empile}
      {(graphe === "lignes" || graphe === "aires") && cumulatif}

      {/* Les mêmes valeurs en tableau (valeurs exactes) */}
      <div className="rounded-xl border border-slate-200 bg-white overflow-x-auto">
        <table className="w-full text-sm tableau" data-testid="graphe-tableau">
          <thead>
            <tr className="border-b bg-slate-50 text-left">
              <th className="p-3">Scénario</th><th className="p-3 text-right">Coût initial</th><th className="p-3 text-right">Récurrent par mois</th>
              <th className="p-3 text-right">Durée (mois)</th><th className="p-3 text-right">Coût global</th>
            </tr>
          </thead>
          <tbody>
            {scenarios.map((s) => (
              <tr key={s.numero} className="border-b" data-testid={`graphe-ligne-${s.numero}`}>
                <td className="p-3"><span className="mr-2 inline-block h-3 w-3 rounded-sm align-middle" style={{ background: s.couleur }} />{s.nom}
                  {s.enCours && <span className="ml-2 text-xs font-semibold text-orange-700">Modifié, non enregistré</span>}</td>
                <td className="p-3 text-right tabular-nums">{fr(s.initial)}</td>
                <td className="p-3 text-right tabular-nums">{fr(s.mensuel)}</td>
                <td className="p-3 text-right tabular-nums">{s.mois}</td>
                <td className="p-3 text-right tabular-nums font-semibold">{fr(s.total)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
