// Description du projet Gradle « File D'Attente » (application Android TV : l'écran de file d'attente de SAWALI).
pluginManagement {
    repositories { google(); mavenCentral(); gradlePluginPortal() }
}
dependencyResolutionManagement {
    repositoriesMode.set(RepositoriesMode.FAIL_ON_PROJECT_REPOS)
    repositories { google(); mavenCentral() }
}
rootProject.name = "File-Attente-Tele"
include(":app")
