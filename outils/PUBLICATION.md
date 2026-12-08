# Publier QTransmit sur le dépôt officiel de QGIS

Le dépôt officiel est https://plugins.qgis.org. Le dépôt se fait à la main, avec votre compte OSGeo.

## 1. Construire le ZIP
```
outils/construire_zip.sh
```
Le script produit `dist/QTransmit-<version>.zip`. Ce ZIP contient un seul dossier `QTransmit/`, avec `metadata.txt`, `__init__.py`, `LICENSE` et `icon.svg`. Il ne contient ni fichier caché, ni `__pycache__`, ni le dossier `outils/`.

Vérifications faites sur la version 1.2.1 :
- Bandit : aucun problème ;
- detect-secrets : aucun secret ;
- flake8 : aucune remarque (lignes de 120 caractères maximum).

## 2. Déposer
1. Connectez-vous sur https://plugins.qgis.org avec votre compte OSGeo (le même que pour WGS CoordConverter).
2. Ouvrez **Plugins › Upload a plugin**.
3. Choisissez `dist/QTransmit-1.2.1.zip` et validez.
4. Si besoin, cochez **QGIS 4 / Qt6 compatible**. Pour WGS CoordConverter, la compatibilité venait de `qgisMaximumVersion=4.99`.
5. L'analyse de sécurité se lance automatiquement après le dépôt. Bandit et detect-secrets bloquent la validation en cas de problème ; flake8 et la détection de fichiers suspects ne la bloquent pas. Les polices `.ttf` du dossier `charte/polices` peuvent être signalées, mais ce n'est pas bloquant.
6. Un modérateur QGIS valide la première version. Cela prend souvent quelques jours. Les versions suivantes sont publiées sans attendre.

## 3. Versions suivantes
1. Augmentez `version=` dans `metadata.txt` et `VERSION` dans `moteur.py` : un numéro ne peut être déposé qu'une fois.
2. Complétez `changelog=`.
3. Faites le commit, ajoutez l'étiquette `vX.Y.Z` et poussez sur GitHub.
4. Lancez `outils/construire_zip.sh`.
5. Sur la page du plugin, cliquez sur **Add version** et déposez le ZIP.
