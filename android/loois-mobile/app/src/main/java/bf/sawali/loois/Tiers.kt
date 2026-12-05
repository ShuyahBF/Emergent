package bf.sawali.loois

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

// ================================================================================================================ lot M15 : menu « Tiers » = tables Assurance et PreneurC (SAWALI lot 513)
// Écrans calqués sur les captures de Biolog (02/12/2026) : « Liste des Compagnies d'Assurance » / « FICHE ASSURANCE » et « Liste des Preneurs en Charge/Souscripteurs » / « FICHE d'un Preneur en charge/Souscripteur ».
// Deux onglets (Assurances / Preneurs en charge) ; un toucher ouvre la fiche (fenêtre, règle 20), le « + » crée. Le CODE est grisé : attribué automatiquement par SAWALI à l'enregistrement, comme dans Biolog.
// Réservé au superviseur de Biolog ; les écritures passent par SAWALI (Internet) et sont relues par le serveur avant d'afficher « enregistré ».

/** Écran « Tiers » : onglets, recherche, ajout (+), actualisation ; ligne de total toujours visible (règle 25). */
@Composable
fun EcranTiers(e: UiEtat, vm: AppViewModel) {
    val type = e.typeTiers
    val liste = e.tiers[type]
    val affichage = remember(liste, e.rechercheTiers) { (liste?.fiches ?: emptyList()).filter { tiersCorrespond(it, e.rechercheTiers) }.sortedBy { it.nom.lowercase() } }
    val libelleType = if (type == TYPE_ASSURANCE) "une assurance" else "un preneur en charge"
    Column(Modifier.fillMaxSize()) {
        BarreHaut(titreAvecZone(if (type == TYPE_ASSURANCE) "Compagnies d'Assurance" else "Preneurs en Charge", e.statut), { vm.retour() }) {
            IconButton(onClick = { vm.chargerTiers(type) }, enabled = !e.enCours) { Icon(Icons.Filled.Refresh, "Actualiser", tint = Color.White) }
            IconButton(onClick = { vm.ouvrirFicheTiers(null) }, enabled = !e.enCours && liste != null) { Icon(Icons.Filled.AddBusiness, "Ajouter $libelleType", tint = Color.White) }
        }
        TabRow(selectedTabIndex = if (type == TYPE_ASSURANCE) 0 else 1) {
            Tab(selected = type == TYPE_ASSURANCE, onClick = { vm.choisirTypeTiers(TYPE_ASSURANCE) }, text = { Text("Assurances${e.tiers[TYPE_ASSURANCE]?.let { " (${it.fiches.size}${if (it.aSuite) "+" else ""})" } ?: ""}", fontWeight = FontWeight.SemiBold) })
            Tab(selected = type == TYPE_PRENEUR, onClick = { vm.choisirTypeTiers(TYPE_PRENEUR) }, text = { Text("Preneurs en charge${e.tiers[TYPE_PRENEUR]?.let { " (${it.fiches.size}${if (it.aSuite) "+" else ""})" } ?: ""}", fontWeight = FontWeight.SemiBold) })
        }
        Column(Modifier.padding(horizontal = 12.dp, vertical = 6.dp)) {
            OutlinedTextField(e.rechercheTiers, { vm.changerRechercheTiers(it) }, label = { Text("Rechercher (code, nom)") }, singleLine = true,
                leadingIcon = { Icon(Icons.Filled.Search, null) }, modifier = Modifier.fillMaxWidth(),
                trailingIcon = {
                    // Recherche dans TOUTE la table (SAWALI interroge HFSQL) quand la liste lue n'est pas complète ; croix : revient à la liste complète
                    if (e.rechercheTiers.isNotBlank() && (liste?.aSuite == true || liste?.recherche?.isNotBlank() == true)) {
                        IconButton(onClick = { vm.chargerTiers(type, e.rechercheTiers) }, enabled = !e.enCours) { Icon(Icons.Filled.TravelExplore, "Chercher dans toute la liste") }
                    }
                })
            if (liste?.recherche?.isNotBlank() == true) Text("Résultat de la recherche « ${liste.recherche} » dans toute la liste. Effacez le champ puis Actualiser pour revenir à la liste complète.", color = Couleurs.Gris, fontSize = 11.sp)
        }
        if (liste == null) Box(Modifier.weight(1f).fillMaxWidth(), Alignment.Center) { Text(if (e.enCours) "Patientez…" else "Touchez Actualiser pour lire la liste.", color = Couleurs.Gris) }
        else LazyColumn(Modifier.weight(1f)) {
            items(affichage, key = { it.id.ifBlank { it.nom } }) { t ->
                val choisie = e.ficheTiers?.id == t.id && !e.ficheTiersNouveau
                if (type == TYPE_ASSURANCE) LigneAssurance(t, choisie) { vm.ouvrirFicheTiers(t) } else LignePreneur(t, choisie) { vm.ouvrirFicheTiers(t) }
            }
            if (affichage.isEmpty()) item { Text("Aucune fiche ne correspond.", Modifier.padding(16.dp), color = Couleurs.Gris) }
        }
        // Total toujours visible (règle 25) : nombre de fiches affichées (le PPC est un pourcentage ; part fixe, plafond et frais d'un preneur ne s'additionnent pas entre preneurs)
        liste?.let {
            Row(Modifier.fillMaxWidth().background(Color(0xFFE0F2FE)).padding(horizontal = 12.dp, vertical = 10.dp), verticalAlignment = Alignment.CenterVertically) {
                Text("${affichage.size} fiche(s)${if (it.aSuite) " lue(s) · d'autres suivent" else ""}", fontWeight = FontWeight.Bold, modifier = Modifier.weight(1f))
                // La liste est lue par pages de 200 : « Suite » lit les 200 suivantes ; « Toute la liste » cherche le texte saisi dans TOUTE la table (pas seulement dans les pages déjà lues)
                if (it.aSuite) {
                    TextButton(onClick = { vm.chargerTiers(type, it.recherche, suite = true) }, enabled = !e.enCours) { Icon(Icons.Filled.ExpandMore, null, Modifier.size(18.dp)); Spacer(Modifier.width(4.dp)); Text("Charger la suite") }
                }
            }
        }
        PiedVersion()
    }
    e.ficheTiers?.let { if (type == TYPE_ASSURANCE) FicheAssurance(it, e, vm) else FichePreneur(it, e, vm) }
}

/** Ligne d'assurance : colonnes de « Liste des Compagnies d'Assurance » : Code, Intitulé, Téléphone, Pénalités Retards (écrit), % PR. Sélectionnée = fond orange + texte bleu nuit (règle 3). */
@Composable
fun LigneAssurance(t: Tiers, selectionnee: Boolean, onClick: () -> Unit) {
    val texte = if (selectionnee) Couleurs.BleuNuit else Color(0xFF0F172A)
    Row(Modifier.fillMaxWidth().background(if (selectionnee) Couleurs.Orange else Color.White).border(BorderStroke(0.5.dp, Color(0xFFE2E8F0))).clickable(onClick = onClick).padding(horizontal = 12.dp, vertical = 10.dp), verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f)) {
            Text(t.id.ifBlank { "—" }, color = if (selectionnee) Couleurs.BleuNuit else Couleurs.BleuCiel, fontWeight = FontWeight.Bold)
            Text(t.nom, color = texte, fontWeight = FontWeight.Bold)
            Text(listOf(t.telephone, if (t.penalites) "Pénalités de retard : OUI" else "").filter { it.isNotBlank() }.joinToString(" · ").ifBlank { "—" }, color = if (selectionnee) Couleurs.BleuNuit else Couleurs.Gris, fontSize = 12.sp)
        }
        Text("% PR ${formaterNombreSaisi(t.pctPenalite).replace('.', ',')}", color = texte, fontSize = 12.sp, textAlign = TextAlign.End)
    }
}

/** Ligne de preneur : colonnes de « Liste des Preneurs en Charge/Souscripteurs » : Code, Nom, Phone, % PC, Traitem. Bon, Part Fixe Assuré, Plafond Cons., Lim. Bon(s), Type PPC. */
@Composable
fun LignePreneur(t: Tiers, selectionnee: Boolean, onClick: () -> Unit) {
    val texte = if (selectionnee) Couleurs.BleuNuit else Color(0xFF0F172A)
    val gris = if (selectionnee) Couleurs.BleuNuit else Couleurs.Gris
    Row(Modifier.fillMaxWidth().background(if (selectionnee) Couleurs.Orange else Color.White).border(BorderStroke(0.5.dp, Color(0xFFE2E8F0))).clickable(onClick = onClick).padding(horizontal = 12.dp, vertical = 10.dp), verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f)) {
            Text(t.id.ifBlank { "—" }, color = if (selectionnee) Couleurs.BleuNuit else Couleurs.BleuCiel, fontWeight = FontWeight.Bold)
            Text(t.nom, color = texte, fontWeight = FontWeight.Bold)
            Text(t.telephone.ifBlank { "—" }, color = gris, fontSize = 12.sp)
            Text("Traitem. Bon ${milliers(t.fraisBon)} · Part fixe ${milliers(t.partFixe)} · Plafond ${milliers(t.plafond)} · Lim. ${t.limiteBons}${if (t.typePpc.isNotBlank()) " · ${t.typePpc}" else ""}", color = gris, fontSize = 11.sp)
        }
        Text("% PC ${t.ppc}", color = texte, fontSize = 13.sp, fontWeight = FontWeight.SemiBold, textAlign = TextAlign.End)
    }
}

/** Champ grisé du code : « attribué à l'enregistrement » pour une nouvelle fiche, le code pour une fiche existante (jamais modifiable). */
@Composable
private fun ChampCode(etiquette: String, code: String, nouveau: Boolean) =
    OutlinedTextField(if (nouveau) "(attribué à l'enregistrement)" else code, {}, readOnly = true, enabled = false, label = { Text(etiquette) }, singleLine = true, modifier = Modifier.fillMaxWidth())

/** Champ texte « libellé au-dessus » avec limite de longueur. */
@Composable
private fun Champ(etiquette: String, valeur: String, limite: Int, modifier: Modifier = Modifier.fillMaxWidth(), lignes: Int = 1, clavier: KeyboardType = KeyboardType.Text, onChange: (String) -> Unit) =
    OutlinedTextField(valeur, { onChange(it.take(limite)) }, label = { Text(etiquette) }, singleLine = lignes == 1, minLines = lignes, keyboardOptions = KeyboardOptions(keyboardType = clavier), modifier = modifier)

/** « FICHE ASSURANCE » : Code (grisé), Nom, Adresse, Téléphone, Fax, RCCM, IFU, EMail, % Prise en Charge, Pénalités de Retard de Paiements (NON / OUI), Date Effet, % Pénalité Retard. « Enregistrer » actif seulement si la fiche a changé (règle 15). */
@Composable
fun FicheAssurance(origine: Tiers, e: UiEtat, vm: AppViewModel) {
    val nouveau = e.ficheTiersNouveau
    var t by remember(origine.id, nouveau) { mutableStateOf(origine) }
    val modifie = nouveau || t != origine
    val affilies = e.tiers[TYPE_ASSURANCE]?.souscripteurs?.filter { it.codeAssurance == t.id } ?: emptyList()
    AlertDialog(
        onDismissRequest = { if (!e.enCours) vm.fermerFicheTiers() },
        title = { Text(if (nouveau) "Nouvelle assurance" else "FICHE ASSURANCE", fontWeight = FontWeight.Bold) },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                ChampCode("Code", t.id, nouveau)
                Champ("Nom *", t.nom, 60) { t = t.copy(nom = it) }
                Champ("Adresse", t.adresse, 260, lignes = 3) { t = t.copy(adresse = it) }
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Champ("Téléphone", t.telephone, 15, Modifier.weight(1f), clavier = KeyboardType.Phone) { t = t.copy(telephone = it) }
                    Champ("Fax", t.fax, 10, Modifier.weight(1f), clavier = KeyboardType.Phone) { t = t.copy(fax = it) }
                }
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Champ("RCCM", t.rccm, 50, Modifier.weight(1f)) { t = t.copy(rccm = it) }
                    Champ("IFU", t.ifu, 50, Modifier.weight(1f)) { t = t.copy(ifu = it) }
                }
                Champ("E-mail", t.email, 50, clavier = KeyboardType.Email) { t = t.copy(email = it) }
                OutlinedTextField(t.ppc.toString(), { s -> t = t.copy(ppc = s.filter { c -> c.isDigit() }.take(3).toIntOrNull() ?: 0) }, label = { Text("% Prise en Charge") }, singleLine = true,
                    textStyle = androidx.compose.ui.text.TextStyle(color = Couleurs.Rouge, fontWeight = FontWeight.Bold), keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number), modifier = Modifier.fillMaxWidth())
                // Pénalités de retard de paiements : NON / OUI (interrupteur), date d'effet et % pénalité
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text("Pénalités de Retard de Paiements", color = Couleurs.Rouge, fontWeight = FontWeight.Bold, fontSize = 13.sp, modifier = Modifier.weight(1f))
                    Text(if (t.penalites) "OUI" else "NON", fontWeight = FontWeight.SemiBold, fontSize = 13.sp); Spacer(Modifier.width(6.dp))
                    Switch(t.penalites, { t = t.copy(penalites = it) })
                }
                if (t.penalites) Champ("Date Effet (AAAA-MM-JJ)", t.dateEffet, 10) { t = t.copy(dateEffet = it) }
                OutlinedTextField(formaterNombreSaisi(t.pctPenalite), { s -> t = t.copy(pctPenalite = lireNombreSaisi(s) ?: t.pctPenalite) }, label = { Text("% Pénalité Retard") }, singleLine = true,
                    textStyle = androidx.compose.ui.text.TextStyle(color = Couleurs.Rouge, fontWeight = FontWeight.Bold), keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal), modifier = Modifier.fillMaxWidth())
                // Liste des souscripteurs affiliés (lecture seule) : un preneur s'affilie depuis sa propre fiche (champ « ASSURANCE »)
                if (!nouveau) {
                    Text("Liste des Souscripteurs Affiliés (${affilies.size})", color = Couleurs.BleuCiel, fontWeight = FontWeight.Bold, fontSize = 13.sp, modifier = Modifier.padding(top = 6.dp))
                    if (affilies.isEmpty()) Text("Aucun souscripteur affilié.", color = Couleurs.Gris, fontSize = 12.sp)
                    affilies.forEach { s -> Text("${s.nom} · ${s.telephone.ifBlank { "—" }} · ${s.ppc} % · plafond ${milliers(s.plafond)}", fontSize = 12.sp) }
                }
                if (modifie) Text("● modifié, non enregistré", color = Couleurs.OrangeFonce, fontWeight = FontWeight.SemiBold, fontSize = 12.sp)
            }
        },
        confirmButton = { BoutonAction(if (nouveau) "Ajouter" else "Enregistrer", Icons.Filled.Check, !e.enCours && modifie && t.nom.isNotBlank()) { vm.enregistrerTiers(t) } },
        dismissButton = { BoutonAction("Fermer", Icons.Filled.Close, !e.enCours, plein = false) { vm.fermerFicheTiers() } },
    )
}

/** Liste de suggestions modifiable : choix dans la liste OU saisie libre (formes juridiques : valeurs déjà utilisées, jamais bloquant). */
@Composable
private fun ChampSuggestions(etiquette: String, valeur: String, suggestions: List<String>, limite: Int, onChange: (String) -> Unit) {
    var ouvert by remember { mutableStateOf(false) }
    Box(Modifier.fillMaxWidth()) {
        OutlinedTextField(valeur, { onChange(it.take(limite)) }, label = { Text(etiquette) }, singleLine = true, modifier = Modifier.fillMaxWidth(),
            trailingIcon = { if (suggestions.isNotEmpty()) IconButton(onClick = { ouvert = true }) { Icon(Icons.Filled.ArrowDropDown, "Choisir dans la liste") } })
        DropdownMenu(ouvert, { ouvert = false }) { suggestions.forEach { o -> DropdownMenuItem(text = { Text(o) }, onClick = { onChange(o); ouvert = false }) } }
    }
}

/**
 * « FICHE d'un Preneur en charge/Souscripteur » : Code de la Société (grisé), Nom/Dénomination, Type Prise en Charge (lu, non modifiable ici), bloc encadré Raison Sociale / Forme juridique / Adresse Géographique /
 * Téléphone / RCCM / IFU / Régime Fiscal / Division Fiscale, puis Fax, EMail, Pourcentage Prise/Charge et ASSURANCE (liste des assurances).
 */
@Composable
fun FichePreneur(origine: Tiers, e: UiEtat, vm: AppViewModel) {
    val nouveau = e.ficheTiersNouveau
    var t by remember(origine.id, nouveau) { mutableStateOf(origine) }
    val modifie = nouveau || t != origine
    val liste = e.tiers[TYPE_PRENEUR]
    val choixAssurances = listOf(Specialite("", "(aucune)")) + (liste?.assurances ?: emptyList())
    AlertDialog(
        onDismissRequest = { if (!e.enCours) vm.fermerFicheTiers() },
        title = { Text(if (nouveau) "Nouveau preneur en charge" else "FICHE d'un Preneur en charge/Souscripteur", fontWeight = FontWeight.Bold) },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                ChampCode("Code de la Société", t.id, nouveau)
                Champ("Nom/Dénomination *", t.nom, 60) { t = t.copy(nom = it) }
                // Type Prise en Charge : liste de Biolog (INTERNE / BON NORMAL / EXTERNE), on voit le libellé, on enregistre le code. Le bouton SANS/AVEC de Biolog n'est pas repris (rôle non confirmé).
                ListeChoix("Type Prise en Charge", t.typePpc, TYPES_PPC, Modifier.fillMaxWidth()) { t = t.copy(typePpc = it.code) }
                // Bloc encadré (informations fiscales)
                Column(Modifier.fillMaxWidth().border(BorderStroke(1.dp, Couleurs.BleuCiel)).padding(8.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    Champ("Raison Sociale", t.raisonSociale, 260, lignes = 2) { t = t.copy(raisonSociale = it) }
                    ChampSuggestions("Forme juridique", t.formeJuridique, liste?.formes ?: emptyList(), 50) { t = t.copy(formeJuridique = it) }
                    Champ("Adresse Géographique", t.adresseGeo, 500, lignes = 3) { t = t.copy(adresseGeo = it) }
                    Champ("Téléphone", t.telephone, 15, clavier = KeyboardType.Phone) { t = t.copy(telephone = it) }
                    Champ("RCCM", t.rccm, 20) { t = t.copy(rccm = it) }
                    Champ("IFU", t.ifu, 15) { t = t.copy(ifu = it) }
                    Champ("Régime Fiscal", t.regime, 50) { t = t.copy(regime = it) }
                    Champ("Division Fiscale", t.division, 100) { t = t.copy(division = it) }
                }
                Champ("Fax", t.fax, 10, clavier = KeyboardType.Phone) { t = t.copy(fax = it) }
                Champ("E-mail", t.email, 50, clavier = KeyboardType.Email) { t = t.copy(email = it) }
                OutlinedTextField(t.ppc.toString(), { s -> t = t.copy(ppc = s.filter { c -> c.isDigit() }.take(3).toIntOrNull() ?: 0) }, label = { Text("Pourcentage Prise/Charge") }, singleLine = true,
                    textStyle = androidx.compose.ui.text.TextStyle(color = Couleurs.Rouge, fontWeight = FontWeight.Bold), keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number), modifier = Modifier.fillMaxWidth())
                // ASSURANCE : liste FINIE (règle 10) : on voit le nom, on enregistre le code
                ListeChoix("ASSURANCE", t.codeAssurance, choixAssurances, Modifier.fillMaxWidth()) { t = t.copy(codeAssurance = it.code) }
                if (modifie) Text("● modifié, non enregistré", color = Couleurs.OrangeFonce, fontWeight = FontWeight.SemiBold, fontSize = 12.sp)
            }
        },
        confirmButton = { BoutonAction(if (nouveau) "Ajouter" else "Enregistrer", Icons.Filled.Check, !e.enCours && modifie && t.nom.isNotBlank()) { vm.enregistrerTiers(t) } },
        dismissButton = { BoutonAction("Fermer", Icons.Filled.Close, !e.enCours, plein = false) { vm.fermerFicheTiers() } },
    )
}
