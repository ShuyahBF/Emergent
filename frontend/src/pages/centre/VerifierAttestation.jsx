// Lot 633 — page PUBLIQUE de vérification d'une attestation du centre de formations (adresse imprimée sur le PDF, avec son QR code).
import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import { centreApi, messageErreur } from "./centreApi";
import { Attente, Pico } from "./outils";
import "./centre.css";

export default function VerifierAttestation() {
  const { code } = useParams();
  const [a, setA] = useState(null);
  const [erreur, setErreur] = useState("");
  useEffect(() => {
    centreApi.get(`/centre/public/attestations/${encodeURIComponent(code)}`).then((r) => setA(r.data))
      .catch((e) => setErreur(messageErreur(e, "Vérification impossible pour le moment.")));
  }, [code]);
  return (
    <div className="cf" style={{ minHeight: "100vh", display: "grid", placeItems: "center", padding: 16 }}>
      <div className="carte" style={{ maxWidth: "28rem", width: "100%" }}>
        <h3><Pico nom="bouclier" /> Vérification d'une attestation</h3>
        {erreur ? <p className="alerte-texte"><Pico nom="non" /> {erreur}</p> : !a ? <Attente /> : (
          <>
            <p className="ok-texte" style={{ fontWeight: 700 }}><Pico nom="valide" /> Attestation authentique</p>
            <p style={{ fontSize: "1.3rem", fontWeight: 700, margin: 0 }}>{a.nom}</p>
            <p style={{ margin: 0 }}>a réussi « {a.tiroir} »{a.salle ? ` (${a.salle})` : ""} avec {a.pourcentage} %, le {a.date}.</p>
            <p className="aide">{a.condition} {a.numero_verifie ? "Nom déclaré par l'apprenant ; numéro WhatsApp vérifié." : "Nom déclaré par l'apprenant."}</p>
            <p className="aide">Code : {a.code}</p>
          </>
        )}
      </div>
    </div>
  );
}
