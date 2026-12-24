import os
import re
import secrets
import uuid
from contextlib import contextmanager

import psycopg
from psycopg.rows import dict_row

from flask import Flask, render_template, request, redirect, url_for, flash, abort, Response
from flask_wtf import CSRFProtect
from PIL import Image

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY") or secrets.token_hex(32)

app.config["MAX_CONTENT_LENGTH"] = 2 * 1024 * 1024
app.config["UPLOAD_FOLDER"] = os.path.join(
    app.root_path, "static", "images", "profils"
)

os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

csrf = CSRFProtect(app)

EXTENSIONS_AUTORISEES = {".jpg", ".jpeg", ".png", ".webp"}
FORMAT_TELEPHONE = r"(\+221)?[37]\d{8}"
STATUTS = ["en_attente", "acceptee", "livree", "annulee"]


@contextmanager
def curseur_bd(dictionnaire=False):

    database_url = os.environ.get("DATABASE_URL")

    if not database_url:
        raise RuntimeError("La variable DATABASE_URL est absente.")

    connexion = psycopg.connect(database_url)

    curseur = connexion.cursor(
        row_factory=dict_row if dictionnaire else None
    )

    try:
        yield curseur
        connexion.commit()

    except Exception:
        connexion.rollback()
        raise

    finally:
        curseur.close()
        connexion.close()


def enregistrer_photo(photo):

    if not photo or not photo.filename:
        return ""

    extension = os.path.splitext(photo.filename)[1].lower()

    if extension not in EXTENSIONS_AUTORISEES:
        raise ValueError("Format accepté : JPG, PNG ou WEBP.")

    try:
        Image.open(photo.stream).verify()
    except Exception:
        raise ValueError("Le fichier n'est pas une image valide.")

    photo.stream.seek(0)

    nom_fichier = uuid.uuid4().hex + extension

    photo.save(
        os.path.join(app.config["UPLOAD_FOLDER"], nom_fichier)
    )

    return "profils/" + nom_fichier


def lire_formulaire(champs):

    donnees = {
        c: request.form.get(c, "").strip()
        for c in champs
    }

    for c in donnees:
        if c.startswith("telephone"):
            donnees[c] = donnees[c].replace(" ", "")

    return donnees


@app.route("/")
def accueil():

    metier_filtre = request.args.get("metier", "Tous")

    with curseur_bd(dictionnaire=True) as curseur:

        if metier_filtre == "Tous":

            curseur.execute(
                "SELECT * FROM profils ORDER BY date_inscription DESC"
            )

        else:

            curseur.execute(
                "SELECT * FROM profils WHERE metier = %s "
                "ORDER BY date_inscription DESC",
                (metier_filtre,)
            )

        profils = curseur.fetchall()

        curseur.execute(
            "SELECT DISTINCT metier FROM profils ORDER BY metier"
        )

        metiers = [
            ligne["metier"]
            for ligne in curseur.fetchall()
        ]

    return render_template(
        "index.html",
        profils=profils,
        metiers=metiers,
        metier_actif=metier_filtre
    )


@app.route("/ajouter", methods=["GET", "POST"])
def ajouter():

    if request.method == "GET":
        return render_template("ajouter.html")

    champs = [
        "nom",
        "metier",
        "telephone",
        "ville",
        "description"
    ]

    donnees = lire_formulaire(champs)

    if not all(
        donnees[c]
        for c in ["nom", "metier", "telephone", "ville"]
    ):

        flash("Remplis tous les champs obligatoires.", "erreur")
        return render_template("ajouter.html"), 400

    if not re.fullmatch(
        FORMAT_TELEPHONE,
        donnees["telephone"]
    ):

        flash("Numéro de téléphone invalide.", "erreur")
        return render_template("ajouter.html"), 400

    try:
        chemin_photo = enregistrer_photo(
            request.files.get("photo")
        )

    except ValueError as erreur:

        flash(str(erreur), "erreur")
        return render_template("ajouter.html"), 400

    with curseur_bd() as curseur:

        curseur.execute(
            """
            INSERT INTO profils
            (nom, metier, telephone, ville, description, photo)
            VALUES (%s, %s, %s, %s, %s, %s)
            """,
            (
                *[donnees[c] for c in champs],
                chemin_photo
            )
        )

    flash("Profil ajouté avec succès !", "succes")

    return redirect(url_for("accueil"))


@app.route("/demander/<int:livreur_id>", methods=["GET", "POST"])
def demander(livreur_id):

    with curseur_bd(dictionnaire=True) as curseur:

        curseur.execute(
            """
            SELECT id, nom, ville
            FROM profils
            WHERE id = %s AND metier = 'Livreur'
            """,
            (livreur_id,)
        )

        livreur = curseur.fetchone()

    if livreur is None:
        abort(404)

    if request.method == "GET":

        return render_template(
            "demander.html",
            livreur=livreur
        )

    champs = [
        "nom_client",
        "telephone_client",
        "adresse_depart",
        "adresse_arrivee"
    ]

    donnees = lire_formulaire(champs)

    if not all(donnees.values()):

        flash("Remplis tous les champs.", "erreur")

        return render_template(
            "demander.html",
            livreur=livreur
        ), 400

    if not re.fullmatch(
        FORMAT_TELEPHONE,
        donnees["telephone_client"]
    ):

        flash("Numéro de téléphone invalide.", "erreur")

        return render_template(
            "demander.html",
            livreur=livreur
        ), 400

    with curseur_bd() as curseur:

        curseur.execute(
            """
            INSERT INTO livraisons
            (
                livreur_id,
                nom_client,
                telephone_client,
                adresse_depart,
                adresse_arrivee
            )
            VALUES (%s, %s, %s, %s, %s)
            """,
            (
                livreur_id,
                *[donnees[c] for c in champs]
            )
        )

    flash("Demande de livraison envoyée.", "succes")

    return redirect(url_for("accueil"))


def exiger_admin():

    mot_de_passe = os.environ.get("ADMIN_PASSWORD")

    if not mot_de_passe:
        abort(
            503,
            "Définis la variable ADMIN_PASSWORD puis relance l'application."
        )

    auth = request.authorization

    if (
        not auth
        or auth.username != "admin"
        or not secrets.compare_digest(
            (auth.password or "").encode(),
            mot_de_passe.encode()
        )
    ):

        abort(
            Response(
                "Accès réservé.",
                401,
                {
                    "WWW-Authenticate":
                    'Basic realm="Pro Senegal"'
                }
            )
        )


@app.route("/livraisons")
def livraisons():

    exiger_admin()

    with curseur_bd(dictionnaire=True) as curseur:

        curseur.execute(
            """
            SELECT l.*, p.nom AS livreur
            FROM livraisons l
            JOIN profils p ON p.id = l.livreur_id
            ORDER BY l.date_demande DESC
            """
        )

        courses = curseur.fetchall()

    return render_template(
        "livraisons.html",
        courses=courses,
        statuts=STATUTS
    )


@app.route("/livraisons/<int:course_id>/statut", methods=["POST"])
def changer_statut(course_id):

    exiger_admin()

    statut = request.form.get("statut")

    if statut not in STATUTS:
        abort(400)

    with curseur_bd() as curseur:

        curseur.execute(
            """
            UPDATE livraisons
            SET statut = %s
            WHERE id = %s
            """,
            (statut, course_id)
        )

    return redirect(url_for("livraisons"))


@app.errorhandler(413)
def fichier_trop_gros(erreur):

    flash(
        "La photo ne doit pas dépasser 2 Mo.",
        "erreur"
    )

    return redirect(url_for("ajouter"))


if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 5000)),
        debug=os.environ.get("FLASK_DEBUG") == "1"
    )
