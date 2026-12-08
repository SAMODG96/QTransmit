# -*- coding: utf-8 -*-
"""QTransmit — envoi du paquet par mail (SMTP) et par WhatsApp.

Sans Qt : lecture des adresses et numéros, choix du serveur, composition et envoi du mail,
lien WhatsApp. La fenêtre s'occupe de l'affichage et du mot de passe mémorisé.
"""
import mimetypes
import os
import re
import smtplib
import socket
import ssl
import zipfile
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from urllib.parse import quote

from . import moteur as M

# Gmail, Yahoo et la plupart des messageries refusent les messages de plus de 25 Mo,
# pièce jointe encodée comprise (le base64 grossit le fichier d'environ 37 %).
TAILLE_MAX_MAIL_MO = 18

RE_MAIL = re.compile(r"^[A-Za-z0-9._%+'-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")

# domaine -> (serveur, port)
SERVEURS = {
    "gmail.com": ("smtp.gmail.com", 587),
    "googlemail.com": ("smtp.gmail.com", 587),
    "outlook.com": ("smtp-mail.outlook.com", 587),
    "outlook.fr": ("smtp-mail.outlook.com", 587),
    "hotmail.com": ("smtp-mail.outlook.com", 587),
    "hotmail.fr": ("smtp-mail.outlook.com", 587),
    "live.com": ("smtp-mail.outlook.com", 587),
    "live.fr": ("smtp-mail.outlook.com", 587),
    "msn.com": ("smtp-mail.outlook.com", 587),
    "yahoo.com": ("smtp.mail.yahoo.com", 465),
    "yahoo.fr": ("smtp.mail.yahoo.com", 465),
    "ymail.com": ("smtp.mail.yahoo.com", 465),
    "icloud.com": ("smtp.mail.me.com", 587),
    "me.com": ("smtp.mail.me.com", 587),
    "mac.com": ("smtp.mail.me.com", 587),
    "orange.fr": ("smtp.orange.fr", 465),
    "wanadoo.fr": ("smtp.orange.fr", 465),
    "free.fr": ("smtp.free.fr", 465),
    "laposte.net": ("smtp.laposte.net", 465),
    "gmx.com": ("mail.gmx.com", 587),
    "gmx.fr": ("mail.gmx.com", 587),
    "zoho.com": ("smtp.zoho.com", 465),
}


class ErreurEnvoi(Exception):
    """Erreur d'envoi, avec un message lisible par l'utilisateur."""


# ------------------------------------------------------------------ adresses et numéros
def _morceaux(texte):
    return [m.strip() for m in re.split(r"[;,\n]+", texte or "") if m.strip()]


def numero_international(texte, indicatif="225"):
    """« 07 07 07 07 07 » -> « 2250707070707 » ; « +33 6 12… » -> « 33612… ». None si invalide.

    Un numéro sans + ni 00 reçoit l'indicatif par défaut, zéro de tête compris
    (en Côte d'Ivoire, le 0 fait partie du numéro : +225 07 07 07 07 07).
    """
    t = (texte or "").strip()
    chiffres = re.sub(r"\D", "", t)
    if not chiffres or re.search(r"[A-Za-z@]", t):
        return None
    if t.startswith("+"):
        pass
    elif chiffres.startswith("00"):
        chiffres = chiffres[2:]
    else:
        ind = re.sub(r"\D", "", indicatif or "")
        if ind and not chiffres.startswith(ind):
            if ind != "225":
                chiffres = chiffres.lstrip("0")
            chiffres = ind + chiffres
    return chiffres if 8 <= len(chiffres) <= 15 else None


def lire_contacts(texte, indicatif="225"):
    """Sépare les mails et les numéros d'un champ. Renvoie (mails, numeros, invalides)."""
    mails, numeros, invalides = [], [], []
    for m in _morceaux(texte):
        if "@" in m:
            dedans = re.search(r"<([^<>]+)>", m)
            m = (dedans.group(1) if dedans else m).strip("<> ").strip()
            (mails if RE_MAIL.match(m) else invalides).append(m)
        else:
            n = numero_international(m, indicatif)
            if n:
                numeros.append(n)
            else:
                invalides.append(m)
    # sans doublons, ordre gardé
    mails = list(dict.fromkeys(m.lower() for m in mails))
    numeros = list(dict.fromkeys(numeros))
    return mails, numeros, invalides


def numero_lisible(n):
    return "+" + n


# ------------------------------------------------------------------ serveur
def serveur_pour(adresse):
    """Serveur d'envoi présumé pour une adresse : « hote:port »."""
    dom = (adresse or "").rsplit("@", 1)[-1].lower().strip()
    if not dom or "@" not in (adresse or ""):
        return ""
    if dom in SERVEURS:
        h, p = SERVEURS[dom]
    elif dom.split(".")[0] in ("yahoo", "hotmail", "outlook", "live"):
        h, p = SERVEURS[dom.split(".")[0] + ".com"]
    else:
        h, p = "smtp." + dom, 587
    return "%s:%d" % (h, p)


def lire_serveur(texte):
    """« smtp.gmail.com:587 » -> (hote, port). Port 587 par défaut."""
    t = (texte or "").strip()
    if not t:
        raise ErreurEnvoi("Indiquez le serveur d'envoi du mail (par exemple smtp.gmail.com:587).")
    if ":" in t:
        h, p = t.rsplit(":", 1)
        try:
            return h.strip(), int(p)
        except ValueError:
            raise ErreurEnvoi("Port du serveur d'envoi invalide : « %s »." % p)
    return t, 587


# ------------------------------------------------------------------ contenu
def resume_contenu(a):
    """« 12 couches de données, 3 symboles SVG… » d'après l'analyse."""
    if a is None:
        return []
    par = {}
    for e in a.elements.values():
        if e.inclus:
            par[e.categorie] = par.get(e.categorie, 0) + 1
    lignes = []
    for cat, lib in M.CATEGORIES:
        if par.get(cat):
            lignes.append("%s : %d fichier%s" % (lib, par[cat], "s" if par[cat] > 1 else ""))
    return lignes


def objet_par_defaut(nom_projet):
    return "Projet QGIS : %s" % nom_projet


def corps_mail(a, bilan, piece, expediteur_mail="", expediteur_tel="", note=""):
    """Corps du mail : mot personnel, contenu du paquet, mode d'emploi, signature."""
    nom_projet = os.path.basename(bilan["projet"]) if bilan else (a.nom if a else "")
    t = ["Bonjour,", ""]
    if note.strip():
        t += [note.strip(), ""]
    t.append("Vous trouverez ci-joint le projet QGIS « %s » avec tous les fichiers dont il dépend."
             % (a.nom if a else nom_projet))
    t.append("")
    t.append("Contenu du paquet :")
    t.append("- Projet : %s" % nom_projet)
    for l in resume_contenu(a):
        t.append("- " + l)
    if a is not None:
        n = sum(1 for e in a.elements.values() if e.inclus)
        t.append("- Total : %d fichier%s, %s" % (n, "s" if n > 1 else "", M.taille_lisible(a.taille_incluse())))
    if bilan and bilan.get("temporaires"):
        t.append("- Couches temporaires enregistrées : %d" % len(bilan["temporaires"]))
    t.append("- Pièce jointe : %s (%s)" % (os.path.basename(piece), M.taille_lisible(os.path.getsize(piece))))
    t.append("")
    t.append("Pour l'ouvrir :")
    t.append("1. Décompressez l'archive jointe.")
    t.append("2. Ouvrez le fichier %s dans QGIS." % nom_projet)
    t.append("Les chemins du projet sont relatifs : il retrouve ses couches tant que les dossiers "
             "du paquet restent ensemble.")
    if a is not None and any(e.inclus and e.categorie == "polices" for e in a.elements.values()):
        t.append("Installez les polices du dossier « polices » avant d'ouvrir le projet, "
                 "pour que les étiquettes et les mises en page s'affichent comme prévu.")
    if a is not None and a.distants:
        t.append("%d couche%s reste%s liée%s à une base de données ou à un service web : "
                 "il faut y avoir accès depuis votre poste."
                 % ((len(a.distants),) + (("s", "nt", "s") if len(a.distants) > 1 else ("", "", ""))))
    t.append("")
    t.append("Le détail du paquet figure dans le fichier rapport_transmission.txt.")
    t.append("")
    t.append("Cordialement,")
    if expediteur_mail:
        t.append(expediteur_mail)
    if expediteur_tel:
        t.append("WhatsApp : %s" % numero_lisible(expediteur_tel))
    t.append("")
    t.append("— Envoyé avec QTransmit")
    return "\n".join(t)


def texte_whatsapp(a, bilan, piece, note=""):
    nom_projet = os.path.basename(bilan["projet"]) if bilan else ""
    t = ["Bonjour,"]
    if note.strip():
        t.append(note.strip())
    t.append("Je vous envoie le projet QGIS « %s » : archive %s (%s), avec tous les fichiers dont il dépend."
             % (a.nom if a else nom_projet, os.path.basename(piece), M.taille_lisible(os.path.getsize(piece))))
    t.append("Décompressez-la puis ouvrez %s dans QGIS." % nom_projet)
    return "\n".join(t)


def lien_whatsapp(numero, texte, application=True):
    """Lien qui ouvre la conversation avec le message déjà écrit."""
    if application:
        return "whatsapp://send?phone=%s&text=%s" % (numero, quote(texte, safe=""))
    return "https://wa.me/%s?text=%s" % (numero, quote(texte, safe=""))


def archive_du_dossier(dossier, cible=None):
    """Compresse un paquet « dossier » pour l'envoyer. Renvoie le chemin du ZIP."""
    nom = os.path.basename(dossier.rstrip("/\\"))
    cible = cible or os.path.join(os.path.dirname(dossier.rstrip("/\\")), nom + ".zip")
    i = 2
    base = cible[:-4]
    while os.path.exists(cible):
        cible = "%s_%d.zip" % (base, i); i += 1
    with zipfile.ZipFile(cible, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as z:
        for racine, _, fichiers in os.walk(dossier):
            for f in fichiers:
                p = os.path.join(racine, f)
                z.write(p, os.path.join(nom, os.path.relpath(p, dossier)))
    return cible


# ------------------------------------------------------------------ mail
def composer_mail(expediteur, destinataires, objet, corps, piece):
    msg = EmailMessage()
    msg["From"] = expediteur
    msg["To"] = ", ".join(destinataires)
    msg["Subject"] = objet
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = make_msgid(domain=expediteur.rsplit("@", 1)[-1])
    msg.set_content(corps)
    if piece:
        type_mime = mimetypes.guess_type(piece)[0] or "application/octet-stream"
        principal, _, secondaire = type_mime.partition("/")
        with open(piece, "rb") as f:
            msg.add_attachment(f.read(), maintype=principal, subtype=secondaire,
                               filename=os.path.basename(piece))
    return msg


def verifier_taille(piece, limite_mo=TAILLE_MAX_MAIL_MO):
    taille = os.path.getsize(piece)
    if taille > limite_mo * 1024 * 1024:
        raise ErreurEnvoi(
            "L'archive pèse %s : c'est plus que les %d Mo qu'acceptent la plupart des messageries "
            "(25 Mo par message, pièce jointe encodée comprise).\n"
            "Décochez des fichiers volumineux (polices, rasters), envoyez-la par WhatsApp, "
            "ou déposez-la sur un espace de partage (Google Drive, WeTransfer) et envoyez le lien."
            % (M.taille_lisible(taille), limite_mo))


def envoyer_mail(msg, hote, port, identifiant, mot_de_passe, delai=60):
    """Envoie le message. Port 465 : SSL direct ; autre port : STARTTLS si le serveur le propose.

    Lève ErreurEnvoi avec un message clair. Renvoie la liste des destinataires refusés.
    """
    contexte = ssl.create_default_context()
    serveur = None
    try:
        if port == 465:
            serveur = smtplib.SMTP_SSL(hote, port, timeout=delai, context=contexte)
            serveur.ehlo()
        else:
            serveur = smtplib.SMTP(hote, port, timeout=delai)
            serveur.ehlo()
            if serveur.has_extn("starttls"):
                serveur.starttls(context=contexte)
                serveur.ehlo()
            elif mot_de_passe and hote not in ("localhost", "127.0.0.1", "::1"):
                raise ErreurEnvoi("Le serveur %s ne propose pas de connexion chiffrée : "
                                  "le mot de passe n'a pas été envoyé." % hote)
        if mot_de_passe:
            serveur.login(identifiant, mot_de_passe)
        refuses = serveur.send_message(msg)
        return sorted(refuses or {})
    except ErreurEnvoi:
        raise
    except smtplib.SMTPAuthenticationError:
        dom = identifiant.rsplit("@", 1)[-1].lower()
        aide = ""
        if "gmail" in hote or dom in ("gmail.com", "googlemail.com"):
            aide = ("\nAvec Gmail, le mot de passe habituel est refusé : créez un « mot de passe "
                    "d'application » (Compte Google › Sécurité › Validation en deux étapes › "
                    "Mots de passe des applications) et saisissez ses 16 lettres.")
        elif "yahoo" in hote:
            aide = "\nAvec Yahoo, créez un mot de passe d'application (Sécurité du compte)."
        elif "me.com" in hote:
            aide = "\nAvec iCloud, créez un mot de passe pour app sur appleid.apple.com."
        elif "outlook" in hote:
            aide = ("\nOutlook.com et Hotmail n'acceptent souvent plus l'envoi par mot de passe "
                    "depuis une application : utilisez de préférence une adresse Gmail.")
        raise ErreurEnvoi("Le serveur %s a refusé l'adresse ou le mot de passe.%s" % (hote, aide))
    except smtplib.SMTPRecipientsRefused as e:
        raise ErreurEnvoi("Le serveur a refusé les destinataires : %s" % ", ".join(e.recipients))
    except smtplib.SMTPSenderRefused as e:
        if e.smtp_code == 552:
            raise ErreurEnvoi("Le serveur refuse le message : il est trop volumineux.")
        raise ErreurEnvoi("Le serveur a refusé l'expéditeur %s : %s" % (e.sender, _txt(e.smtp_error)))
    except smtplib.SMTPDataError as e:
        if e.smtp_code == 552:
            raise ErreurEnvoi("Le serveur refuse le message : il est trop volumineux.")
        raise ErreurEnvoi("Le serveur a refusé le message : %s" % _txt(e.smtp_error))
    except socket.gaierror:
        raise ErreurEnvoi("Serveur d'envoi introuvable : %s. Vérifiez son nom et la connexion "
                          "Internet." % hote)
    except (socket.timeout, TimeoutError):
        raise ErreurEnvoi("Le serveur %s:%d ne répond pas (délai dépassé)." % (hote, port))
    except ConnectionRefusedError:
        raise ErreurEnvoi("Le serveur %s refuse la connexion sur le port %d." % (hote, port))
    except ssl.SSLError as e:
        raise ErreurEnvoi("Échec de la connexion chiffrée avec %s:%d (%s). Essayez le port 465 "
                          "ou 587." % (hote, port, e.reason or e))
    except (smtplib.SMTPException, OSError) as e:
        raise ErreurEnvoi("Échec de l'envoi du mail : %s" % e)
    finally:
        if serveur is not None:
            try:
                serveur.quit()
            except Exception:
                try:
                    serveur.close()
                except Exception:
                    pass


def _txt(o):
    return o.decode("utf-8", "replace") if isinstance(o, bytes) else str(o)
