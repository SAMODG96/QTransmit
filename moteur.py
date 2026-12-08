# -*- coding: utf-8 -*-
"""
QTransmit — moteur : analyse d'un projet QGIS et création d'un paquet de transmission
(équivalent de l'eTransmit d'AutoCAD).

Principe
  1. Le projet est lu tel qu'il est enregistré sur le disque (.qgs ou .qgz) : rien n'est modifié
     dans le projet ouvert ni dans les fichiers de l'utilisateur.
  2. Toutes les chaînes du XML (attributs et textes) sont examinées : sources de couches,
     symboles SVG, images de mise en page, chemins écrits dans des expressions ou du HTML.
     Une chaîne n'est retenue que si elle désigne un fichier qui existe.
  3. Les fichiers retenus (et leurs fichiers liés : .shx/.dbf/.prj d'un shapefile, .aux.xml/.ovr
     d'un raster, .qml de style…) sont copiés dans le paquet ; le XML est réécrit avec des chemins
     relatifs (« ./donnees/… ») et le projet passe en « chemins relatifs ».
  4. Un rapport de transmission liste ce qui a été inclus, ce qui manque et ce qui ne peut pas
     être transmis (bases de données, services web).

Le module ne dépend de QGIS que pour l'enregistrement des couches temporaires et la vérification
finale ; l'analyse et la copie sont en Python pur.
"""
import datetime
import os
import re
import shutil
import sqlite3
import struct
import tempfile
import zipfile
import logging
# seuls des fichiers de projet QGIS choisis par l'utilisateur sont lus (voir _parser)
import xml.etree.ElementTree as ET  # nosec B405
from urllib.parse import quote, unquote

VERSION = "1.2.2"
JOURNAL = logging.getLogger("QTransmit")

# ------------------------------------------------------------------ catégories
CATEGORIES = [
    ("donnees", "Données"),
    ("symboles", "Symboles SVG"),
    ("images", "Images de mise en page"),
    ("styles", "Styles"),
    ("projets", "Projets liés"),
    ("polices", "Polices"),
    ("autres", "Autres fichiers"),
    ("supplementaires", "Fichiers ajoutés"),
]
LIBELLE = dict(CATEGORIES)

EXT_DONNEES = {
    "shp", "gpkg", "geojson", "json", "csv", "txt", "tsv", "tab", "mif", "mid", "kml", "kmz", "gml",
    "gpx", "sqlite", "db", "tif", "tiff", "vrt", "jp2", "ecw", "sid", "asc", "img", "nc", "dxf",
    "dwg", "xlsx", "xls", "ods", "las", "laz", "fgb", "parquet", "dem", "hgt", "bil", "mbtiles",
    "pmtiles", "osm", "pbf", "e00", "dbf", "ply", "obj", "3tz", "gdb", "zip", "grd", "xyz", "dt0",
    "dt1", "dt2", "ntf", "rst", "adf", "nc4", "h5", "hdf", "grib", "grb", "grib2", "copc",
}
EXT_IMAGES = {"png", "jpg", "jpeg", "gif", "bmp", "webp", "svg", "svgz", "ico", "tif", "tiff"}
EXT_STYLES = {"qml", "sld", "xml", "qpt", "lyr", "lyrx", "style"}
EXT_PROJETS = {"qgs", "qgz"}

# fichiers liés repérés par le même nom sans extension (x.shp → x.dbf) : liste fermée,
# pour ne pas embarquer un x.pdf ou un x.docx qui n'a rien à voir
EXT_LIEES = {
    "shp", "shx", "dbf", "prj", "cpg", "qix", "sbn", "sbx", "fix", "qmd", "qml", "sld", "ain", "aih",
    "atx", "ixs", "mxs", "tfw", "tifw", "tiffw", "tfwx", "jgw", "jpgw", "pgw", "pngw", "gfw", "bpw",
    "wld", "j2w", "ovr", "rrd", "aux", "msk", "idx", "dat", "id", "map", "ind", "tab", "mid", "mif",
    "hdr", "stx", "clr", "rdc", "ers", "lgo", "lyr", "eww", "sdw", "blw", "bqw", "prf", "met",
}
EXT_SQLITE = {"gpkg", "sqlite", "db", "mbtiles", "spatialite"}

# fournisseurs dont les couches restent liées à un serveur
FOURNISSEURS_DISTANTS = {
    "postgres", "oracle", "mssql", "hana", "db2", "wms", "wfs", "wcs", "arcgisfeatureserver",
    "arcgismapserver", "vectortile", "xyzvectortiles", "mbtilesvectortiles", "oapif", "sensorthings",
    "postgresraster", "cesiumtiles", "quantizedmesh", "tiledscene", "copc-remote", "ept-remote",
}
FOURNISSEURS_FICHIER = {"ogr", "gdal", "delimitedtext", "spatialite", "mdal", "pdal", "gpx", "spatialite",
                        "mesh_memory", "ept", "copc", "virtualraster", "tiledscene"}

POLICES_GENERIQUES = {"", "ms shell dlg 2", "ms shell dlg", "sans serif", "sans-serif", "serif",
                      "monospace", "helvetica", ".applesystemuifont", "system-ui", "default"}


def _ext(chemin):
    n = os.path.basename(chemin).lower()
    if n.endswith(".copc.laz"):
        return "copc"
    return n.rsplit(".", 1)[-1] if "." in n else ""


def _taille(chemin):
    try:
        if os.path.isdir(chemin):
            return sum(os.path.getsize(os.path.join(r, f)) for r, _, fs in os.walk(chemin) for f in fs)
        return os.path.getsize(chemin)
    except OSError:
        return 0


def taille_lisible(o):
    for u in ("o", "Ko", "Mo", "Go"):
        if o < 1024 or u == "Go":
            return ("%d %s" % (o, u)) if u == "o" else ("%.1f %s" % (o, u)).replace(".", ",")
        o /= 1024.0


def masquer_secrets(source):
    """Retire mots de passe, jetons et clés d'une source avant de l'écrire dans le rapport."""
    s = re.sub(r"(password|passwd|pwd|token|apikey|api_key|key|authcfg)\s*=\s*('[^']*'|\"[^\"]*\"|[^\s&]*)",
               r"\1=***", source, flags=re.I)
    return re.sub(r"://([^/:@\s]+):([^@/\s]+)@", r"://\1:***@", s)


# ------------------------------------------------------------------ objets
class Element:
    """Un fichier (ou un dossier .gdb) du projet à transmettre."""

    def __init__(self, chemin, categorie):
        self.chemin = chemin                    # chemin absolu d'origine
        self.categorie = categorie
        self.est_dossier = os.path.isdir(chemin)
        self.lies = []                          # fichiers liés (chemins absolus)
        self.inclus = True
        self.cible = None                       # chemin relatif dans le paquet (posix)
        self.contextes = set()                  # où il est utilisé (nom de couche, mise en page…)
        self.taille = 0

    def taille_totale(self):
        return self.taille + sum(_taille(lie) for lie in self.lies)


class Reference:
    """Une occurrence de chemin dans une chaîne du XML."""
    __slots__ = ("brut", "chemin", "forme")

    def __init__(self, brut, chemin, forme):
        self.brut = brut        # sous-chaîne telle qu'écrite dans le XML
        self.chemin = chemin    # chemin absolu résolu
        self.forme = forme      # 'brut' | 'url' | 'expr' | 'html'


class Analyse:
    def __init__(self):
        self.projet = None             # chemin du fichier projet
        self.dossier_projet = None
        self.nom = None                # nom sans extension
        self.format = None             # 'qgs' | 'qgz'
        self.racine = None             # ElementTree root
        self.entrees_qgz = {}          # autres entrées de l'archive qgz (nom → octets)
        self.elements = {}             # chemin normalisé → Element
        self.manquants = []            # (chemin écrit, contexte)
        self.distants = []             # (nom de couche, fournisseur, source masquée)
        self.temporaires = []          # (id, nom de couche)
        self.polices = {}              # famille → chemin du fichier ou None
        self.supplementaires = []      # chemins ajoutés à la main

    # ---- résumé
    def elements_par_categorie(self):
        out = {c: [] for c, _ in CATEGORIES}
        for e in self.elements.values():
            out.setdefault(e.categorie, []).append(e)
        for liste in out.values():
            liste.sort(key=lambda e: os.path.basename(e.chemin).lower())
        return out

    def taille_incluse(self):
        return sum(e.taille_totale() for e in self.elements.values() if e.inclus)


class ErreurTransmission(Exception):
    pass


# ------------------------------------------------------------------ lecture du projet
def lire_projet(chemin):
    """Renvoie (texte XML du .qgs, autres entrées de l'archive si .qgz)."""
    if not chemin or not os.path.isfile(chemin):
        raise ErreurTransmission("Le projet doit être enregistré sur le disque avant d'être transmis.")
    if chemin.lower().endswith(".qgz"):
        with zipfile.ZipFile(chemin) as z:
            noms = z.namelist()
            qgs = [n for n in noms if n.lower().endswith(".qgs")]
            if not qgs:
                raise ErreurTransmission("Archive .qgz sans fichier .qgs : %s" % chemin)
            texte = z.read(qgs[0]).decode("utf-8")
            autres = {n: z.read(n) for n in noms if n != qgs[0]}
        return texte, autres
    with open(chemin, "rb") as f:
        return f.read().decode("utf-8"), {}


def _parser(texte):
    # le DOCTYPE et la déclaration sont remis à l'écriture
    texte = re.sub(r"^\s*<\?xml[^>]*\?>", "", texte)
    texte = re.sub(r"^\s*<!DOCTYPE[^>]*>", "", texte)
    # expat (Python >= 3.7.1) refuse les entités externes ; le DOCTYPE est retiré ci-dessus
    return ET.fromstring(texte)  # nosec B314


# ------------------------------------------------------------------ repérage des chemins
_RE_DRIVER = re.compile(r"^([A-Z][A-Z0-9_]+):(.+)$")
_RE_VSI = re.compile(r"^/vsi(?:zip|gzip|tar|7z|rar)/(.+?\.(?:zip|gz|tgz|tar|7z|rar|kmz))(?=/|$)", re.I)
_RE_HTML = re.compile(r"""(?:src|href)\s*=\s*["']([^"']+)["']""", re.I)
_RE_URL_FICHIER = re.compile(r"""file://(/[^"'\s<>)|?]+)""")
_RE_LITTERAL = re.compile(r"""'((?:/|[A-Za-z]:[\\/]|\\\\)[^'\n]{1,400}?\.[A-Za-z0-9]{2,5})'""")


class Resolveur:
    def __init__(self, dossier_projet):
        self.dossier = dossier_projet
        self._cache = {}

    def resoudre(self, brut):
        """Chemin écrit → chemin absolu existant, ou None."""
        if brut in self._cache:
            return self._cache[brut]
        r = self._resoudre(brut)
        self._cache[brut] = r
        return r

    def _resoudre(self, brut):
        b = brut.strip()
        if not b or len(b) > 1000 or "\n" in b or b.startswith(("base64:", "attachment:", "localized:", "http:",
                                                               "https:", "ftp:", "memory", "dbname=")):
            return None
        if re.match(r"^/[A-Za-z]:[\\/]", b):        # « /C:/… » issu d'une URL file:///C:/…
            b = b[1:]
        b = os.path.expanduser(b)
        if os.path.isabs(b) or re.match(r"^[A-Za-z]:[\\/]", b):
            p = b
        else:
            if not (("/" in b or "\\" in b) or "." in b):
                return None
            p = os.path.join(self.dossier, b)
        p = os.path.normpath(p.replace("\\", "/") if os.sep == "/" else p)
        if os.path.isfile(p):
            return p
        if os.path.isdir(p) and p.lower().endswith(".gdb"):
            return p
        return None

    def ressemble_chemin(self, brut):
        """Chaîne qui a l'air d'un chemin de fichier (pour signaler les manquants)."""
        b = brut.strip()
        if not b or b.startswith(("http:", "https:", "base64:", "attachment:", "dbname=")):
            return False
        if not ("/" in b or "\\" in b):
            return False
        return bool(re.search(r"\.[A-Za-z0-9]{2,5}$", b))


def references_dans(chaine, resolveur):
    """Toutes les références de fichiers existants contenues dans une chaîne du XML."""
    refs = []
    if not chaine or len(chaine) < 3:
        return refs
    t = chaine.strip()
    entiere = None

    # 1) la chaîne entière est une source : « chemin|layername=x », « file://…?delimiter=… »,
    #    « /vsizip/…zip/x.shp », « GPKG:/…gpkg:table », « NETCDF:"/…nc":var »
    if t.lower().startswith("file:"):
        corps = t[5:]
        if corps.startswith("//"):
            corps = corps[2:]
        coupe = re.split(r"[?|]", corps, 1)[0]
        p = resolveur.resoudre(unquote(coupe))
        if p:
            debut = len(t) - len(corps)
            entiere = Reference(t[:debut + len(coupe)], p, "url")
    else:
        m = _RE_VSI.match(t)
        if m:
            p = resolveur.resoudre(m.group(1))
            if p:
                entiere = Reference(m.group(1), p, "brut")
        else:
            m = _RE_DRIVER.match(t)
            if m and not t.startswith(("PG:", "MSSQL:", "OCI:")):
                reste = m.group(2)
                if reste.startswith('"'):
                    fin = reste.find('"', 1)
                    cand = reste[1:fin] if fin > 0 else reste[1:]
                else:
                    mm = re.match(r"^(.+?\.[A-Za-z0-9]{2,5})(?::|$)", reste)
                    cand = mm.group(1) if mm else reste
                p = resolveur.resoudre(cand)
                if p:
                    entiere = Reference(cand, p, "brut")
            if entiere is None:
                cand = t.split("|", 1)[0]
                p = resolveur.resoudre(cand)
                if p:
                    entiere = Reference(cand, p, "brut")
    if entiere:
        return [entiere]

    # 2) chemins à l'intérieur d'un texte plus long (HTML d'étiquette, expression)
    if "src" in chaine or "href" in chaine:
        for m in _RE_HTML.finditer(chaine):
            v = m.group(1)
            vv = v[7:] if v.startswith("file://") else v
            p = resolveur.resoudre(unquote(vv))
            if p:
                refs.append(Reference(vv, p, "html"))
    if "file://" in chaine:
        for m in _RE_URL_FICHIER.finditer(chaine):
            p = resolveur.resoudre(unquote(m.group(1)))
            if p and not any(r.brut == m.group(1) for r in refs):
                refs.append(Reference(m.group(1), p, "html"))
    if "'" in chaine:
        for m in _RE_LITTERAL.finditer(chaine):
            p = resolveur.resoudre(m.group(1))
            if p:
                refs.append(Reference("'%s'" % m.group(1), p, "expr"))
    return refs


# ------------------------------------------------------------------ polices
_DOSSIERS_POLICES = [
    os.path.expanduser("~/Library/Fonts"), "/Library/Fonts", "/System/Library/Fonts",
    "/System/Library/Fonts/Supplemental", "/Network/Library/Fonts",
    os.path.join(os.environ.get("WINDIR", "C:/Windows"), "Fonts"),
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "Windows", "Fonts"),
    "/usr/share/fonts", "/usr/local/share/fonts", os.path.expanduser("~/.fonts"),
    os.path.expanduser("~/.local/share/fonts"),
]
_INDEX_POLICES = None


def _noms_police(chemin):
    """Familles déclarées dans la table « name » d'un fichier TTF/OTF/TTC (ID 1 et 16)."""
    noms = set()
    try:
        with open(chemin, "rb") as f:
            tete = f.read(12)
            decalages = [0]
            if tete[:4] == b"ttcf":
                n = struct.unpack(">I", tete[8:12])[0]
                decalages = list(struct.unpack(">%dI" % min(n, 64), f.read(4 * min(n, 64))))
            for d in decalages:
                f.seek(d)
                nb = struct.unpack(">H", f.read(6)[4:6])[0]
                f.read(6)
                for _ in range(nb):
                    tag, _, off, lg = struct.unpack(">4sIII", f.read(16))
                    if tag != b"name":
                        continue
                    pos = f.tell()
                    f.seek(off)
                    _, cnt, base = struct.unpack(">HHH", f.read(6))
                    recs = [struct.unpack(">HHHHHH", f.read(12)) for _ in range(cnt)]
                    for pid, eid, lid, nid, longueur, o in recs:
                        if nid not in (1, 16):
                            continue
                        f.seek(off + base + o)
                        brut = f.read(longueur)
                        try:
                            noms.add((brut.decode("utf-16-be") if pid in (0, 3) else brut.decode("latin-1")).strip())
                        except UnicodeDecodeError:
                            JOURNAL.debug("Nom de police illisible dans %s", chemin)
                    f.seek(pos)
                    break
    except (OSError, struct.error, ValueError) as err:
        JOURNAL.debug("Police illisible %s : %s", chemin, err)
    return noms


def index_polices():
    global _INDEX_POLICES
    if _INDEX_POLICES is not None:
        return _INDEX_POLICES
    idx = {}
    vus = set()
    for d in _DOSSIERS_POLICES:
        if not d or not os.path.isdir(d):
            continue
        for racine, _, fichiers in os.walk(d):
            for f in fichiers:
                if not f.lower().endswith((".ttf", ".otf", ".ttc")):
                    continue
                p = os.path.join(racine, f)
                if p in vus:
                    continue
                vus.add(p)
                for n in _noms_police(p):
                    idx.setdefault(n.lower(), []).append(p)
    _INDEX_POLICES = idx
    return idx


_RE_DESC_POLICE = re.compile(r"^([^,]{1,80}),-?\d+(?:\.\d+)?,-?\d+,\d+,-?\d+,\d")


def polices_du_projet(racine):
    familles = set()
    for el in racine.iter():
        for k, v in el.attrib.items():
            kl = k.lower()
            if kl in ("fontfamily", "family", "font-family", "fontname"):
                familles.add(v.strip())
            elif v and "," in v and ("font" in kl or kl in ("description", "style")):
                m = _RE_DESC_POLICE.match(v)
                if m:
                    familles.add(m.group(1).strip())
        if el.tag == "Option" and el.get("name", "").lower() in ("font", "fontfamily") and el.get("value"):
            v = el.get("value")
            familles.add((_RE_DESC_POLICE.match(v).group(1) if _RE_DESC_POLICE.match(v) else v).strip())
    return sorted(f for f in familles if f.lower() not in POLICES_GENERIQUES
                  and ":" not in f and not f[:1].isdigit())


def fichiers_police(famille):
    """Fichiers de la famille (toutes graisses) : on cherche la famille exacte."""
    idx = index_polices()
    return sorted(set(idx.get(famille.lower(), [])))


# ------------------------------------------------------------------ fichiers liés
def fichiers_lies(chemin):
    if os.path.isdir(chemin):
        return []
    dossier, nom = os.path.split(chemin)
    nl = nom.lower()
    racine = nl.rsplit(".", 1)[0] if "." in nl else nl
    ext = _ext(chemin)
    out = []
    try:
        voisins = os.listdir(dossier)
    except OSError:
        return out
    for v in voisins:
        vl = v.lower()
        if vl == nl:
            continue
        p = os.path.join(dossier, v)
        if not os.path.isfile(p):
            continue
        if ext in EXT_SQLITE and vl in (nl + "-wal", nl + "-shm", nl + "-journal"):
            continue    # repris par la copie SQLite cohérente
        if vl.startswith(nl + "."):                                  # x.tif.aux.xml, x.shp.xml
            out.append(p)
        elif "." in vl and vl.rsplit(".", 1)[0] == racine and vl.rsplit(".", 1)[1] in EXT_LIEES:
            out.append(p)                                            # x.dbf, x.prj, x.qml
    return sorted(out)


# ------------------------------------------------------------------ analyse
def _categorie(chemin, contexte):
    ext = _ext(chemin)
    if contexte == "source":
        return "donnees"
    if ext in EXT_PROJETS:
        return "projets"
    if ext in ("svg", "svgz"):
        return "images" if contexte == "mise_en_page" else "symboles"
    if ext in EXT_IMAGES and contexte in ("mise_en_page", "symbole"):
        return "images" if contexte == "mise_en_page" else "symboles"
    if ext in EXT_STYLES:
        return "styles"
    if ext in EXT_DONNEES:
        return "donnees"
    if ext in EXT_IMAGES:
        return "images"
    return "autres"


def _cle(p):
    return os.path.normcase(os.path.normpath(p))


def analyser(chemin_projet, inclure_polices=True, rappel=None):
    """Lit le projet enregistré et inventorie tout ce qu'il faut transmettre."""
    a = Analyse()
    a.projet = os.path.abspath(chemin_projet)
    a.dossier_projet = os.path.dirname(a.projet)
    a.nom, ext = os.path.splitext(os.path.basename(a.projet))
    a.format = ext.lower().lstrip(".")
    texte, a.entrees_qgz = lire_projet(a.projet)
    a.racine = _parser(texte)
    res = Resolveur(a.dossier_projet)

    def ajouter(chemin, contexte, usage):
        k = _cle(chemin)
        e = a.elements.get(k)
        if e is None:
            if _cle(chemin) == _cle(a.projet):
                return
            e = Element(chemin, _categorie(chemin, contexte))
            e.taille = _taille(chemin)
            e.lies = fichiers_lies(chemin)
            a.elements[k] = e
        elif contexte == "source" and e.categorie != "donnees":
            e.categorie = "donnees"
        if usage:
            e.contextes.add(usage)

    # parcours avec contexte : couche en cours, mise en page, symbole
    def parcourir(el, couche, contexte):
        tag = el.tag
        if tag == "maplayer":
            nom = el.findtext("layername") or el.findtext("id") or "?"
            couche = nom
            fourn = (el.findtext("provider") or "").strip().lower()
            src = (el.findtext("datasource") or "").strip()
            if fourn == "memory":
                a.temporaires.append((el.findtext("id") or "", nom))
            elif fourn == "virtual":
                pass
            elif fourn in FOURNISSEURS_DISTANTS or (fourn == "wms" or src.startswith(("http", "dbname=", "service="))):
                if not references_dans(src, res):
                    a.distants.append((nom, fourn, masquer_secrets(src)))
            elif fourn in FOURNISSEURS_FICHIER and src and not references_dans(src, res):
                cand = re.split(r"[|?]", src[5:].lstrip("/") if src.lower().startswith("file:") else src, 1)[0]
                if fourn == "gdal" and _RE_DRIVER.match(src):
                    a.manquants.append((src, "Couche « %s »" % nom))
                else:
                    a.manquants.append((cand, "Couche « %s »" % nom))
        elif tag in ("Layout", "Composer", "Layouts"):
            contexte = "mise_en_page"
        elif tag in ("symbol", "layer", "Option") and contexte != "mise_en_page":
            contexte = contexte or "symbole"

        ctx_valeur = "source" if tag in ("datasource",) else contexte
        usage = ("Couche « %s »" % couche) if couche else ("Mise en page" if contexte == "mise_en_page" else None)
        for k, v in el.attrib.items():
            c = ctx_valeur
            if tag == "layer-tree-layer" and k == "source":
                c = "source"
            refs = references_dans(v, res)
            for r in refs:
                ajouter(r.chemin, c, usage)
            if not refs and k in ("value", "file", "path", "svgFile", "pictureFile") \
                    and res.ressemble_chemin(v) and _ext(v) in (EXT_IMAGES | EXT_STYLES | EXT_DONNEES) \
                    and not v.startswith(("http", ":/")) and (os.path.isabs(v) or v.startswith(".")):
                a.manquants.append((v, usage or tag))
        if el.text and el.text.strip():
            for r in references_dans(el.text, res):
                ajouter(r.chemin, ctx_valeur, usage)
        for enf in el:
            parcourir(enf, couche, contexte)

    parcourir(a.racine, None, None)

    # projet .qgs : base auxiliaire « nom.qgd » à côté
    if a.format == "qgs":
        qgd = os.path.join(a.dossier_projet, a.nom + ".qgd")
        if os.path.isfile(qgd):
            ajouter(qgd, "autres", "Stockage auxiliaire du projet")

    # manquants : dédoublonnés
    vus, m2 = set(), []
    for chemin, ctx in a.manquants:
        if (chemin, ctx) not in vus:
            vus.add((chemin, ctx))
            m2.append((chemin, ctx))
    a.manquants = m2

    if inclure_polices:
        if rappel:
            rappel("Recherche des polices…")
        for fam in polices_du_projet(a.racine):
            fichiers = fichiers_police(fam)
            a.polices[fam] = fichiers or None
            for p in fichiers:
                k = _cle(p)
                if k not in a.elements:
                    e = Element(p, "polices")
                    e.taille = _taille(p)
                    a.elements[k] = e
                a.elements[k].contextes.add("Police « %s »" % fam)
    return a


def ajouter_supplementaire(a, chemin):
    chemin = os.path.abspath(chemin)
    k = _cle(chemin)
    if k in a.elements:
        a.elements[k].inclus = True
        return a.elements[k]
    e = Element(chemin, "supplementaires")
    e.taille = _taille(chemin)
    e.contextes.add("Ajouté à la main")
    a.elements[k] = e
    return e


# ------------------------------------------------------------------ plan de copie
STRUCTURES = [
    ("organisee", "Rangée par type (donnees, symboles, images…)"),
    ("plat", "Tout dans un seul dossier"),
    ("arborescence", "Arborescence d'origine conservée"),
]

DOSSIER_CATEGORIE = {"donnees": "donnees", "symboles": "symboles", "images": "images", "styles": "styles",
                     "projets": "projets", "polices": "polices", "autres": "autres",
                     "supplementaires": "fichiers_ajoutes"}


def _prefixe_commun(chemins):
    if not chemins:
        return ""
    try:
        return os.path.commonpath([os.path.dirname(c) for c in chemins])
    except ValueError:          # disques différents sous Windows
        return ""


def planifier(a, structure="organisee"):
    """Attribue à chaque élément inclus son chemin dans le paquet (sans collision)."""
    pris = {}

    def reserver(rel, source):
        base, ext = os.path.splitext(rel)
        if base.lower().endswith(".copc"):
            base, ext = base[:-5], ".copc" + ext
        cand, i = rel, 2
        while cand.lower() in pris and pris[cand.lower()] != source:
            cand = "%s_%d%s" % (base, i, ext)
            i += 1
        pris[cand.lower()] = source
        return cand

    # le projet lui-même
    pris[(a.nom + "." + a.format).lower()] = "__projet__"
    pris["rapport_transmission.txt"] = "__rapport__"
    pris["donnees/couches_temporaires.gpkg"] = "__temp__"

    inclus = [e for e in a.elements.values() if e.inclus]
    externes = [e.chemin for e in inclus if e.categorie not in ("polices", "supplementaires")
                and not _cle(e.chemin).startswith(_cle(a.dossier_projet) + os.sep)]
    commun = _prefixe_commun(externes)
    for e in sorted(inclus, key=lambda e: (e.categorie != "donnees", e.chemin.lower())):
        nom = os.path.basename(e.chemin.rstrip("/\\"))
        if structure == "plat":
            rel = nom
        elif structure == "arborescence" and e.categorie not in ("polices", "supplementaires"):
            k = _cle(e.chemin)
            if k.startswith(_cle(a.dossier_projet) + os.sep):
                rel = os.path.relpath(e.chemin, a.dossier_projet)
            elif commun:
                rel = os.path.join("externes", os.path.relpath(e.chemin, commun))
            else:
                rel = os.path.join("externes", nom)
        else:
            rel = os.path.join(DOSSIER_CATEGORIE.get(e.categorie, "autres"), nom)
        e.cible = reserver(rel.replace("\\", "/"), e.chemin)


def _cible_liee(e, lie):
    """Nom du fichier lié dans le paquet, renommé comme le fichier principal si besoin."""
    nom_src = os.path.basename(e.chemin)
    nom_dst = os.path.basename(e.cible)
    dossier_dst = os.path.dirname(e.cible)
    nl = os.path.basename(lie)
    if nl.lower().startswith(nom_src.lower() + "."):
        nouveau = nom_dst + nl[len(nom_src):]
    else:
        racine_src = os.path.splitext(nom_src)[0]
        racine_dst = os.path.splitext(nom_dst)[0]
        nouveau = racine_dst + nl[len(racine_src):]
    return (dossier_dst + "/" + nouveau) if dossier_dst else nouveau


# ------------------------------------------------------------------ réécriture du XML
def _relatif(cible):
    return "./" + cible


def reecrire(a):
    """Remplace dans le XML chaque chemin d'origine par son chemin relatif dans le paquet."""
    res = Resolveur(a.dossier_projet)
    cibles = {_cle(e.chemin): e.cible for e in a.elements.values() if e.inclus and e.cible}

    def nouvelle(v):
        refs = references_dans(v, res)
        if not refs:
            return v
        for r in refs:
            c = cibles.get(_cle(r.chemin))
            if not c:
                continue
            if r.forme == "url":
                v = v.replace(r.brut, "file:" + quote(_relatif(c), safe="/:._-~"), 1)
            elif r.forme == "expr":
                v = v.replace(r.brut, "@project_folder || '/%s'" % c.replace("'", "''"))
            elif r.forme == "html":
                v = v.replace(r.brut, "[% @project_folder %]/" + c)
            else:
                v = v.replace(r.brut, _relatif(c), 1)
        return v

    for el in a.racine.iter():
        for k, v in list(el.attrib.items()):
            nv = nouvelle(v)
            if nv != v:
                el.set(k, nv)
        if el.text and el.text.strip():
            nt = nouvelle(el.text)
            if nt != el.text:
                el.text = nt

    # chemins relatifs + dossier de base effacé
    props = a.racine.find("properties")
    if props is not None:
        paths = props.find("Paths")
        if paths is None:
            paths = ET.SubElement(props, "Paths")
        absolu = paths.find("Absolute")
        if absolu is None:
            absolu = ET.SubElement(paths, "Absolute", {"type": "bool"})
        absolu.text = "false"
    home = a.racine.find("homePath")
    if home is not None:
        home.set("path", "")


def _xml_final(racine):
    return ("<!DOCTYPE qgis PUBLIC 'http://mrcc.com/qgis.dtd' 'SYSTEM'>\n"
            + ET.tostring(racine, encoding="unicode"))


# ------------------------------------------------------------------ copie
class Annule(Exception):
    pass


def _copier_fichier(src, dst, progres):
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    if _ext(src) in EXT_SQLITE:
        # copie cohérente même si QGIS a le fichier ouvert (journal WAL compris)
        try:
            source = sqlite3.connect("file:%s?mode=ro" % quote(src), uri=True)
            dest = sqlite3.connect(dst)
            with dest:
                source.backup(dest)
            source.close()
            dest.close()
            progres(_taille(src))
            _copier_dates(src, dst)
            return
        except sqlite3.Error:
            if os.path.exists(dst):
                os.remove(dst)
    with open(src, "rb") as fi, open(dst, "wb") as fo:
        while True:
            bloc = fi.read(8 * 1024 * 1024)
            if not bloc:
                break
            fo.write(bloc)
            progres(len(bloc))
    _copier_dates(src, dst)


def _copier_dates(src, dst):
    # dates seulement : copystat recopie aussi les drapeaux système (refusé pour /System/Library/Fonts)
    try:
        st = os.stat(src)
        os.utime(dst, ns=(st.st_atime_ns, st.st_mtime_ns))
    except OSError as err:
        JOURNAL.debug("Dates non copiées pour %s : %s", dst, err)


def _copier(src, dst, progres):
    if os.path.isdir(src):
        for racine, _, fichiers in os.walk(src):
            for f in fichiers:
                s = os.path.join(racine, f)
                _copier_fichier(s, os.path.join(dst, os.path.relpath(s, src)), progres)
    else:
        _copier_fichier(src, dst, progres)


def enregistrer_temporaires(a, dossier_paquet, projet_qgis=None):
    """Enregistre les couches temporaires (mémoire) dans donnees/couches_temporaires.gpkg.
    Nécessite QGIS : les couches sont lues dans le projet ouvert."""
    if not a.temporaires or projet_qgis is None:
        return []
    from qgis.core import QgsVectorFileWriter, QgsCoordinateTransformContext
    dest = os.path.join(dossier_paquet, "donnees", "couches_temporaires.gpkg")
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    faites, noms = [], set()
    for lid, nom in a.temporaires:
        couche = projet_qgis.mapLayer(lid)
        if couche is None:
            continue
        base = re.sub(r"[^\w\-]+", "_", nom).strip("_") or "couche"
        n, i = base, 2
        while n.lower() in noms:
            n = "%s_%d" % (base, i)
            i += 1
        noms.add(n.lower())
        opt = QgsVectorFileWriter.SaveVectorOptions()
        opt.driverName = "GPKG"
        opt.layerName = n
        opt.fileEncoding = "UTF-8"
        opt.actionOnExistingFile = (QgsVectorFileWriter.CreateOrOverwriteLayer if os.path.exists(dest)
                                    else QgsVectorFileWriter.CreateOrOverwriteFile)
        ret = QgsVectorFileWriter.writeAsVectorFormatV3(couche, dest, QgsCoordinateTransformContext(), opt)
        if ret[0] != QgsVectorFileWriter.NoError:
            continue
        nouvelle = "./donnees/couches_temporaires.gpkg|layername=%s" % n
        for el in a.racine.iter("maplayer"):
            if (el.findtext("id") or "") == lid:
                el.find("datasource").text = nouvelle
                el.find("provider").text = "ogr"
        for el in a.racine.iter("layer-tree-layer"):
            if el.get("id") == lid:
                el.set("source", nouvelle)
                el.set("providerKey", "ogr")
        faites.append((nom, n))
    return faites


def creer_paquet(a, dossier_sortie, nom_paquet=None, structure="organisee", en_zip=False,
                 projet_qgis=None, enregistrer_memoire=True, verifier=True, rappel=None,
                 annule=lambda: False):
    """Crée le paquet. Renvoie un dict de bilan (chemins, rapport, vérification)."""
    rappel = rappel or (lambda *x: None)
    nom_paquet = nom_paquet or ("%s_transmission" % a.nom)
    planifier(a, structure)

    if en_zip:
        travail = tempfile.mkdtemp(prefix="qtransmit_")
        dossier = os.path.join(travail, nom_paquet)
    else:
        dossier = os.path.join(dossier_sortie, nom_paquet)
        if os.path.exists(dossier) and os.listdir(dossier):
            raise ErreurTransmission("Le dossier de sortie existe déjà et n'est pas vide :\n%s" % dossier)
    os.makedirs(dossier, exist_ok=True)

    inclus = [e for e in a.elements.values() if e.inclus]
    total = sum(e.taille_totale() for e in inclus) or 1
    fait = [0]

    def progres(n):
        fait[0] += n
        rappel(None, min(99, int(90 * fait[0] / total)))
        if annule():
            raise Annule()

    erreurs = []
    try:
        for e in inclus:
            rappel("Copie de %s" % os.path.basename(e.chemin), None)
            try:
                _copier(e.chemin, os.path.join(dossier, e.cible), progres)
                for lie in e.lies:
                    _copier(lie, os.path.join(dossier, _cible_liee(e, lie)), progres)
            except OSError as err:
                erreurs.append((e.chemin, str(err)))

        rappel("Réécriture des chemins du projet…", 92)
        reecrire(a)
        temporaires = []
        if enregistrer_memoire:
            temporaires = enregistrer_temporaires(a, dossier, projet_qgis)

        xml = _xml_final(a.racine)
        fichier_projet = os.path.join(dossier, a.nom + "." + a.format)
        if a.format == "qgz":
            with zipfile.ZipFile(fichier_projet, "w", zipfile.ZIP_DEFLATED) as z:
                z.writestr(a.nom + ".qgs", xml.encode("utf-8"))
                for n, octets in a.entrees_qgz.items():
                    z.writestr(n, octets)
        else:
            with open(fichier_projet, "w", encoding="utf-8") as f:
                f.write(xml)

        verif = None
        if verifier:
            rappel("Vérification du paquet…", 95)
            verif = verifier_paquet(fichier_projet, dossier, a)

        cible_zip = None
        if en_zip:
            os.makedirs(dossier_sortie, exist_ok=True)
            cible_zip = os.path.join(dossier_sortie, nom_paquet + ".zip")
            i = 2
            while os.path.exists(cible_zip):
                cible_zip = os.path.join(dossier_sortie, "%s_%d.zip" % (nom_paquet, i))
                i += 1
        bilan = {"dossier": dossier, "projet": fichier_projet, "erreurs": erreurs,
                 "temporaires": temporaires, "verification": verif, "structure": structure,
                 "zip": cible_zip}
        rapport = ecrire_rapport(a, bilan)
        bilan["rapport"] = rapport
        with open(rapport, encoding="utf-8") as f:
            bilan["rapport_texte"] = f.read()

        if en_zip:
            rappel("Compression…", 97)
            with zipfile.ZipFile(cible_zip, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as z:
                for racine, _, fichiers in os.walk(dossier):
                    for f in fichiers:
                        p = os.path.join(racine, f)
                        z.write(p, os.path.join(nom_paquet, os.path.relpath(p, dossier)))
        rappel("Terminé.", 100)
        return bilan
    finally:
        if en_zip:
            shutil.rmtree(os.path.dirname(dossier), ignore_errors=True)


# ------------------------------------------------------------------ vérification
def verifier_paquet(fichier_projet, dossier, a):
    """Contrôle statique (plus aucun chemin vers l'extérieur du paquet) puis, si QGIS est
    disponible, ouverture du projet du paquet dans un projet séparé : chaque couche doit être valide."""
    out = {"chemins_exterieurs": [], "couches_ok": None, "couches_ko": []}
    res = Resolveur(dossier)
    racine = a.racine
    dossier_k = _cle(dossier) + os.sep
    vus = set()
    for el in racine.iter():
        valeurs = list(el.attrib.values()) + ([el.text] if el.text and el.text.strip() else [])
        for v in valeurs:
            for r in references_dans(v, res):
                k = _cle(r.chemin)
                if not k.startswith(dossier_k) and k not in vus:
                    vus.add(k)
                    out["chemins_exterieurs"].append(r.chemin)
    try:
        from qgis.core import QgsProject
    except ImportError:
        return out
    p = QgsProject()
    try:
        if not p.read(fichier_projet):
            out["couches_ko"].append(("(projet)", "lecture impossible : %s" % p.error()))
            return out
        ok = 0
        for couche in p.mapLayers().values():
            fourn = couche.providerType().lower() if couche.dataProvider() or hasattr(couche, "providerType") else ""
            if fourn in FOURNISSEURS_DISTANTS:
                continue
            if couche.isValid():
                ok += 1
            else:
                out["couches_ko"].append((couche.name(), masquer_secrets(couche.source())))
        out["couches_ok"] = ok
    finally:
        p.clear()
    return out


# ------------------------------------------------------------------ rapport
def ecrire_rapport(a, bilan):
    L = []
    w = L.append
    trait = "=" * 78
    w(trait)
    w("RAPPORT DE TRANSMISSION — QTransmit %s" % VERSION)
    w(trait)
    w("Date            : %s" % datetime.datetime.now().strftime("%d/%m/%Y %H:%M"))
    w("Projet d'origine: %s" % a.projet)
    w("Paquet          : %s" % (bilan.get("zip") or bilan["dossier"]))
    w("Structure       : %s" % dict(STRUCTURES).get(bilan["structure"], bilan["structure"]))
    try:
        from qgis.core import Qgis
        w("Version de QGIS : %s" % Qgis.QGIS_VERSION)
    except ImportError:
        w("Version de QGIS : (hors QGIS)")
    w("")
    w("Pour l'ouvrir : décompresser le paquet si besoin, puis ouvrir %s.%s." % (a.nom, a.format))
    w("Les chemins sont relatifs : le dossier peut être déplacé ou copié sur un autre poste.")
    w("")

    inclus = [e for e in a.elements.values() if e.inclus]
    w("-" * 78)
    w("FICHIERS INCLUS : %d (%s, fichiers liés compris)" % (len(inclus), taille_lisible(a.taille_incluse())))
    w("-" * 78)
    par = a.elements_par_categorie()
    for cat, lib in CATEGORIES:
        liste = [e for e in par.get(cat, []) if e.inclus]
        if not liste:
            continue
        w("")
        w("%s (%d)" % (lib.upper(), len(liste)))
        for e in liste:
            w("  %s   [%s]" % (e.cible, taille_lisible(e.taille_totale())))
            w("      origine : %s" % e.chemin)
            if e.lies:
                w("      liés    : %s" % ", ".join(os.path.basename(lie) for lie in e.lies))
            if e.contextes:
                w("      utilisé : %s" % "; ".join(sorted(e.contextes))[:300])

    exclus = [e for e in a.elements.values() if not e.inclus]
    if exclus:
        w("")
        w("-" * 78)
        w("FICHIERS EXCLUS VOLONTAIREMENT : %d" % len(exclus))
        w("-" * 78)
        for e in sorted(exclus, key=lambda e: e.chemin.lower()):
            w("  %s" % e.chemin)

    if bilan.get("temporaires"):
        w("")
        w("-" * 78)
        w("COUCHES TEMPORAIRES ENREGISTRÉES dans donnees/couches_temporaires.gpkg : %d" % len(bilan["temporaires"]))
        w("-" * 78)
        for nom, table in bilan["temporaires"]:
            w("  %s  →  table %s" % (nom, table))
    perdues = [n for _, n in a.temporaires if n not in {t[0] for t in bilan.get("temporaires") or []}]
    if perdues:
        w("")
        w("ATTENTION — couches temporaires NON transmises (leur contenu sera vide) :")
        for n in perdues:
            w("  %s" % n)

    if a.manquants:
        w("")
        w("-" * 78)
        w("FICHIERS INTROUVABLES (référencés par le projet mais absents du disque) : %d" % len(a.manquants))
        w("-" * 78)
        for chemin, ctx in a.manquants:
            w("  %s" % chemin)
            w("      utilisé : %s" % ctx)

    if a.distants:
        w("")
        w("-" * 78)
        w("COUCHES NON TRANSMISES (base de données ou service web) : %d" % len(a.distants))
        w("Le destinataire doit avoir accès au même serveur et à ses identifiants.")
        w("-" * 78)
        for nom, fourn, src in a.distants:
            w("  %s  [%s]" % (nom, fourn))
            w("      source : %s" % src[:300])

    if a.polices:
        w("")
        w("-" * 78)
        w("POLICES UTILISÉES : %d" % len(a.polices))
        w("Les polices incluses sont à installer sur le poste du destinataire (vérifier leur licence).")
        w("-" * 78)
        for fam, fichiers in sorted(a.polices.items()):
            if fichiers and all(_cle(p) in a.elements and a.elements[_cle(p)].inclus for p in fichiers):
                w("  %-40s incluse (%d fichier%s)" % (fam, len(fichiers), "s" if len(fichiers) > 1 else ""))
            elif fichiers:
                w("  %-40s trouvée mais exclue" % fam)
            else:
                w("  %-40s introuvable sur ce poste" % fam)

    if bilan.get("erreurs"):
        w("")
        w("-" * 78)
        w("ERREURS DE COPIE : %d" % len(bilan["erreurs"]))
        w("-" * 78)
        for chemin, err in bilan["erreurs"]:
            w("  %s : %s" % (chemin, err))

    v = bilan.get("verification")
    if v:
        w("")
        w("-" * 78)
        w("VÉRIFICATION DU PAQUET")
        w("-" * 78)
        if v["chemins_exterieurs"]:
            w("  Chemins pointant encore hors du paquet : %d" % len(v["chemins_exterieurs"]))
            for c in v["chemins_exterieurs"]:
                w("    %s" % c)
        else:
            w("  Aucun chemin ne pointe hors du paquet.")
        if v["couches_ok"] is not None:
            w("  Couches locales valides à l'ouverture du paquet : %d" % v["couches_ok"])
        for nom, src in v["couches_ko"]:
            w("  COUCHE INVALIDE : %s  (%s)" % (nom, src[:200]))
    w("")
    chemin = os.path.join(bilan["dossier"], "rapport_transmission.txt")
    with open(chemin, "w", encoding="utf-8") as f:
        f.write("\n".join(L))
    return chemin


# ------------------------------------------------------------------ ligne de commande (tests)
if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="QTransmit : paquet de transmission d'un projet QGIS")
    ap.add_argument("projet")
    ap.add_argument("sortie")
    ap.add_argument("--structure", default="organisee", choices=[s for s, _ in STRUCTURES])
    ap.add_argument("--zip", action="store_true")
    ap.add_argument("--sans-polices", action="store_true")
    arg = ap.parse_args()
    an = analyser(arg.projet, inclure_polices=not arg.sans_polices)
    b = creer_paquet(an, arg.sortie, structure=arg.structure, en_zip=arg.zip, verifier=True,
                     rappel=lambda m, p: m and print(m))
    print(b["rapport_texte"])
