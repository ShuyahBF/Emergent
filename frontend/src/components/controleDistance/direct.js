// =====================================================================
// Lot 707 — FICHIERS EN LIAISON DIRECTE (WebRTC) entre la console et l'appareil : les octets ne traversent plus SAWALI.
// Pour un développeur WinDev : une « seconde prise réseau », ouverte en plus du relais. Si elle ne s'ouvre pas,
// rien ne change : les fichiers passent par SAWALI comme avant.
// La « voie » rendue ici a les mêmes propriétés qu'un WebSocket (readyState, bufferedAmount, send).
// =====================================================================

export const TAILLE_TRAME_DIRECTE = 60 * 1024;   // taille qu'un canal direct accepte partout
const ENTETE = 5;                                // octet de type + identifiant du fichier (4 octets)

/** Une trame de fichier trop grosse devient plusieurs trames, chacune avec le même en-tête. */
export function decouperTrame(tampon, max = TAILLE_TRAME_DIRECTE) {
  const octets = new Uint8Array(tampon.buffer || tampon, tampon.byteOffset || 0, tampon.byteLength);
  if (octets.length <= max) return [octets];
  const entete = octets.subarray(0, ENTETE);
  const morceaux = [];
  for (let debut = ENTETE; debut < octets.length; debut += max - ENTETE) {
    const corps = octets.subarray(debut, Math.min(octets.length, debut + max - ENTETE));
    const trame = new Uint8Array(ENTETE + corps.length);
    trame.set(entete, 0); trame.set(corps, ENTETE);
    morceaux.push(trame);
  }
  return morceaux;
}

export function voieDirecte(canal) {
  return {
    get readyState() { return canal.readyState === "open" ? 1 : 3; },
    get bufferedAmount() { return canal.bufferedAmount; },
    send(donnees) {
      if (typeof donnees === "string") canal.send(donnees);
      else decouperTrame(donnees).forEach((t) => canal.send(t));
    },
  };
}

/** Attend la liste des adresses (3 s au plus) : l'offre part complète, en un seul message. */
const adressesPretes = (pc, delai) => new Promise((ok) => {
  if (pc.iceGatheringState === "complete") { ok(); return; }
  const fini = () => { clearTimeout(minuterie); pc.removeEventListener("icegatheringstatechange", surEtat); ok(); };
  const surEtat = () => { if (pc.iceGatheringState === "complete") fini(); };
  const minuterie = setTimeout(fini, delai);
  pc.addEventListener("icegatheringstatechange", surEtat);
});

/**
 * Propose la liaison directe. `signaler` envoie l'offre par le relais ; `surMessage` reçoit les données directes ;
 * `surEtat(true|false)` dit quand la liaison s'ouvre ou se perd.
 */
export function ouvrirDirect({ ice, signaler, surMessage, surEtat, delaiAdresses = 3000 }) {
  if (typeof window === "undefined" || !window.RTCPeerConnection) return null;
  let pc; let canal; let ferme = false; let ouvert = false;
  const perdre = () => { if (ouvert && !ferme) { ouvert = false; surEtat(false); } };
  try {
    pc = new window.RTCPeerConnection({ iceServers: ice || [] });
    canal = pc.createDataChannel("fichiers", { ordered: true });
  } catch { return null; }
  canal.binaryType = "arraybuffer";
  canal.onopen = () => { ouvert = true; surEtat(true); };
  canal.onclose = perdre;
  canal.onmessage = (ev) => surMessage(ev.data);
  pc.onconnectionstatechange = () => { if (["failed", "closed", "disconnected"].includes(pc.connectionState)) perdre(); };
  (async () => {
    try {
      await pc.setLocalDescription(await pc.createOffer());
      await adressesPretes(pc, delaiAdresses);
      if (!ferme) signaler({ type: "direct_offre", sdp: pc.localDescription.sdp });
    } catch { /* pas de direct : le relais reste */ }
  })();
  return {
    voie: () => (ouvert && canal.readyState === "open" ? voieDirecte(canal) : null),
    async recevoirReponse(sdp) {
      try { if (!ferme && pc.signalingState === "have-local-offer") await pc.setRemoteDescription({ type: "answer", sdp }); }
      catch { /* réponse illisible : le relais reste */ }
    },
    fermer() { ferme = true; ouvert = false; try { canal.close(); pc.close(); } catch { /* déjà fermé */ } },
  };
}
