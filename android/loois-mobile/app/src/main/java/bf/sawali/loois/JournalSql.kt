package bf.sawali.loois

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.*
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

// ================================================================================================================ lot M16.1 : journal des requêtes SQL (SAWALI lot 514.2)
// Réservé au téléphone du SUPER-ADMINISTRATEUR : les 100 dernières requêtes SQL passées chez le client de l'appareil (Loois mobile, Loois Windows, WhatsApp), la plus récente d'abord,
// avec date et heure (heure du Burkina Faso), état, machine qui a répondu et auteur. Lecture seule ; les mots de passe de connexion y sont déjà masqués par SAWALI.

/** Écran « Journal des requêtes SQL » : liste horodatée + bouton « Actualiser » (règle 17). */
@Composable
fun EcranJournalSql(e: UiEtat, vm: AppViewModel) {
    val liste = e.journalSql
    val presse = LocalClipboardManager.current
    var detail by remember { mutableStateOf<RequeteSqlJournal?>(null) }       // requête ouverte dans la fenêtre « Détails » (règle 20 : fenêtre modale)
    Column(Modifier.fillMaxSize()) {
        BarreHaut(titreAvecZone("Journal des requêtes SQL", e.statut), { vm.retour() }) {
            IconButton(onClick = { vm.chargerJournalSql() }, enabled = !e.enCours) { Icon(Icons.Filled.Refresh, "Actualiser le journal", tint = Color.White) }
        }
        if (liste == null) Box(Modifier.weight(1f).fillMaxWidth(), Alignment.Center) { Text(if (e.enCours) "Patientez…" else "Touchez Actualiser pour lire le journal.", color = Couleurs.Gris) }
        else LazyColumn(Modifier.weight(1f)) {
            itemsIndexed(liste) { _, r ->
                val echec = r.ok == false || r.etat in setOf("echec", "refusee", "expiree", "sans_reponse")
                Column(Modifier.fillMaxWidth().background(if (echec) Color(0xFFFEF2F2) else Color.White).border(0.5.dp, Color(0xFFE2E8F0)).padding(horizontal = 12.dp, vertical = 8.dp)) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text(r.quandAffiche, color = Couleurs.BleuCiel, fontWeight = FontWeight.Bold, fontSize = 13.sp, modifier = Modifier.weight(1f))
                        Text(if (echec) "✗ ${r.etat}" else "✓ ${r.etat}", color = if (echec) Couleurs.Rouge else Couleurs.Vert, fontWeight = FontWeight.SemiBold, fontSize = 12.sp)
                    }
                    // liste compacte : 2 lignes de la requête ; la requête ENTIÈRE s'ouvre avec « Détails »
                    Text(r.sql, fontFamily = FontFamily.Monospace, fontSize = 12.sp, color = Color(0xFF0F172A), maxLines = 2, overflow = TextOverflow.Ellipsis)
                    TextButton(onClick = { detail = r }, contentPadding = PaddingValues(0.dp)) { Icon(Icons.Filled.Visibility, null, Modifier.size(16.dp)); Spacer(Modifier.width(4.dp)); Text("Détails", fontSize = 12.sp) }
                    Text("Par : ${r.par}${if (r.machine.isNotBlank()) " · machine : ${r.machine}" else ""}", color = Couleurs.Gris, fontSize = 11.sp)
                    if (r.message.isNotBlank()) Text(r.message, color = Couleurs.Rouge, fontSize = 11.sp)
                }
            }
            if (liste.isEmpty()) item { Text("Aucune requête dans l'historique.", Modifier.padding(16.dp), color = Couleurs.Gris) }
        }
        Row(Modifier.fillMaxWidth().background(Color(0xFFE0F2FE)).padding(horizontal = 12.dp, vertical = 8.dp)) {
            Text("${liste?.size ?: 0} requête(s) de ce client dans les 100 dernières de SAWALI", fontWeight = FontWeight.Bold, fontSize = 13.sp)
        }
        PiedVersion()
    }
    detail?.let { d -> FenetreDetailSql(d, { presse.setText(AnnotatedString(d.sql)); vm.dire("Requête copiée") }) { detail = null } }
}

/** Fenêtre « Détails » : la requête ENTIÈRE (SELECT, FROM, WHERE, ORDER BY, LIMIT), sélectionnable, avec date, état, machine, auteur et message ; « Copier » et « Fermer ». */
@Composable
fun FenetreDetailSql(r: RequeteSqlJournal, onCopier: () -> Unit, onFermer: () -> Unit) {
    AlertDialog(
        onDismissRequest = onFermer,
        title = { Text("Requête du ${r.quandAffiche}", fontWeight = FontWeight.Bold, fontSize = 16.sp) },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                SelectionContainer { Text(r.sql, fontFamily = FontFamily.Monospace, fontSize = 12.sp, color = Color(0xFF0F172A)) }
                Text("État : ${r.etat}${if (r.ok == false) " (échec)" else ""}", fontSize = 12.sp, fontWeight = FontWeight.SemiBold)
                Text("Auteur : ${r.par}${if (r.machine.isNotBlank()) " · machine : ${r.machine}" else ""}", color = Couleurs.Gris, fontSize = 12.sp)
                if (r.message.isNotBlank()) Text("Message : ${r.message}", color = Couleurs.Rouge, fontSize = 12.sp)
            }
        },
        confirmButton = { BoutonAction("Copier", Icons.Filled.ContentCopy, true, onClick = onCopier) },
        dismissButton = { BoutonAction("Fermer", Icons.Filled.Close, true, plein = false, onClick = onFermer) },
    )
}
