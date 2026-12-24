/* Lot 604 — nom du PDF de pointage : client, repère, date et heure du traitement (heure du Burkina Faso = UTC). */
export function nomPdf(client, id, quandIso) {
  const d = quandIso ? new Date(quandIso) : new Date();
  const t = d.toISOString().slice(0, 16).replace(/[-:]/g, "").replace("T", "-");
  return `pointage-${String(client || "client").replace(/[^A-Za-z0-9_-]/g, "")}-${String(id).slice(0, 6)}-${t}.pdf`;
}
