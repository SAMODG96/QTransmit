# QTransmit

Plugin QGIS (3.22 à 4.x) qui rassemble un projet et tous les fichiers dont il dépend dans un dossier ou un ZIP, comme eTransmit d'AutoCAD. Par World Geomatic Solution.

## Fonctions
- Inventaire du projet enregistré, présenté en arborescence par catégorie, avec un interrupteur par fichier.
- Couches avec leurs fichiers liés (.shx, .dbf, .prj, .cpg, .qml, .aux.xml, .ovr…), GeoPackage, CSV, rasters.
- Symboles SVG, images et logos des mises en page, images des étiquettes HTML, chemins écrits dans des expressions.
- Polices utilisées par les étiquettes et les mises en page.
- Fichiers ajoutés à la main (modèles .qpt, notes, documents…).
- Chemins du projet réécrits en relatif : le paquet s'ouvre tel quel sur un autre poste.
- Couches temporaires enregistrées dans `donnees/couches_temporaires.gpkg`.
- Vérification : le projet du paquet est rouvert à part et chaque couche est contrôlée.
- Trois rangements : par type, tout dans un dossier, ou arborescence d'origine.
- Rapport `rapport_transmission.txt` : fichiers inclus, introuvables, couches liées à une base de données ou à un service web (mots de passe masqués).

Le projet ouvert et les fichiers d'origine ne sont jamais modifiés.

## Installation
1. Dans QGIS : **Extensions → Installer/Gérer les extensions**, rechercher « QTransmit ».
2. Ou téléchargez le ZIP depuis [Releases](https://github.com/SAMODG96/QTransmit/releases), puis **Extensions → Installer depuis un ZIP**.

QTransmit apparaît dans la barre d'outils, dans le menu Extensions et dans le menu Projet.

## À savoir
- Les polices copiées doivent être installées à la main sur le poste du destinataire (vérifiez leur licence).
- Les couches de base de données (PostGIS…) et de services web restent liées à leur serveur.

## Auteur
World Geomatic Solution (Ouedraogo Salam)  
Email : worldgeomaticsolutions@gmail.com  
Téléphone : +225 0574250158

## Licence
GNU General Public License v3.0 (voir [LICENSE](LICENSE)).  
Les polices Inter et JetBrains Mono de l'interface sont sous SIL Open Font License 1.1 (voir [charte/polices/OFL.txt](charte/polices/OFL.txt)).
