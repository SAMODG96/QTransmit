#!/bin/sh
# Construit le ZIP à déposer sur plugins.qgis.org : QTransmit/ à la racine,
# sans fichiers cachés, outils ni __pycache__ (voir .gitattributes).
set -e
cd "$(dirname "$0")/.."
VERSION=$(sed -n 's/^version=//p' metadata.txt)
mkdir -p dist
git archive --format=zip --prefix=QTransmit/ -o "dist/QTransmit-$VERSION.zip" HEAD
echo "dist/QTransmit-$VERSION.zip"
