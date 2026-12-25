import os
import re
import secrets
import uuid
from contextlib import contextmanager

import psycopg
from psycopg.rows import dict_row

from flask import Flask, render_template, request, redirect, url_for, flash, abort, Response
from flask_wtf import CSRFProtect
from PIL import Image, ImageOps
from io import BytesIO

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY") or secrets.token_hex(32)

app.config["MAX_CONTENT_LENGTH"] = 8 * 1024 * 1024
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


def preparer_photo(photo):
    """Retourne (octets, type) de la photo réduite, ou (None, None)."""
    if not photo or not photo.filename:
        return None, None
    extension = os.path.splitext(photo.filename)[1].lower()
    if extension not in EXTENSIONS_AUTORISEES:
        raise ValueError("Format accepté : JPG, PNG ou WEBP.")
    try:
        image = ImageOps.exif_transpose(Image.open(photo.stream))  # bon sens
        image.thumbnail((800, 800))
        tampon = BytesIO()
        image.convert("RGB").save(tampon, "JPEG", quality=80)
    except Exception:
        raise ValueError("Le fichier n'est pas une image valide.")
    return tampon.getvalue(), "image/jpeg"


def ajouter_colonnes_photo():
    with curseur_bd() as curseur:
        curseur.execute("ALTER TABLE profils ADD COLUMN IF NOT EXISTS photo_data BYTEA")
        curseur.execute("ALTER TABLE profils ADD COLUMN IF NOT EXISTS photo_type VARCHAR(30)")


ajouter_colonnes_photo()


@app.route("/photo/<int:profil_id>")
def photo_profil(profil_id):
    with curseur_bd() as curseur:
        curseur.execute("SELECT photo_data, photo_type FROM profils WHERE id = %s",
                        (profil_id,))
        ligne = curseur.fetchone()
    if not ligne or ligne[0] is None:
        abort(404)
    return Response(bytes(ligne[0]), mimetype=ligne[1])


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
                "SELECT id, nom, metier, telephone, ville, description, photo, photo_data IS NOT NULL AS a_photo FROM profils ORDER BY date_inscription DESC"
            )

        else:

            curseur.execute(
                "SELECT id, nom, metier, telephone, ville, description, photo, photo_data IS NOT NULL AS a_photo FROM profils WHERE metier = %s "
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
        photo_data, photo_type = preparer_photo(
            request.files.get("photo")
        )

    except ValueError as erreur:

        flash(str(erreur), "erreur")
        return render_template("ajouter.html"), 400

    with curseur_bd() as curseur:

        curseur.execute(
            """
            INSERT INTO profils
            (nom, metier, telephone, ville, description, photo, photo_data, photo_type)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                *[donnees[c] for c in champs],
                "", photo_data, photo_type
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
        "La photo ne doit pas dépasser 8 Mo.",
        "erreur"
    )

    return redirect(url_for("ajouter"))


from flask import render_template_string

PAGE_ADMIN = """
<!DOCTYPE html>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Administration</title>
<h1>Administration des profils</h1>
<p><a href="{{ url_for('accueil') }}">Retour au site</a></p>
{% for p in profils %}
  <p><strong>{{ p.nom }}</strong> ({{ p.metier }})</p>
  {% if p.a_photo %}
    <img src="{{ url_for('photo_profil', profil_id=p.id) }}" width="120" alt="">
  {% endif %}
  <form method="POST" action="{{ url_for('supprimer', profil_id=p.id) }}"
        onsubmit="return confirm('Confirmer la suppression ?')">
    <input type="hidden" name="csrf_token" value="{{ csrf_token() }}">
    <button name="cible" value="photo">Supprimer la photo</button>
    <button name="cible" value="profil">Supprimer le profil</button>
  </form>
  <hr>
{% endfor %}
"""


@app.route("/admin")
def admin():
    exiger_admin()
    with curseur_bd(dictionnaire=True) as curseur:
        curseur.execute(
            "SELECT id, nom, metier, photo_data IS NOT NULL AS a_photo "
            "FROM profils ORDER BY id DESC"
        )
        profils = curseur.fetchall()
    return render_template_string(PAGE_ADMIN, profils=profils)


@app.route("/admin/supprimer/<int:profil_id>", methods=["POST"])
def supprimer(profil_id):
    exiger_admin()
    cible = request.form.get("cible")
    if cible not in ("photo", "profil"):
        abort(400)
    with curseur_bd() as curseur:
        if cible == "photo":
            curseur.execute(
                "UPDATE profils SET photo = '', photo_data = NULL, photo_type = NULL "
                "WHERE id = %s", (profil_id,))
        else:
            curseur.execute("DELETE FROM livraisons WHERE livreur_id = %s", (profil_id,))
            curseur.execute("DELETE FROM profils WHERE id = %s", (profil_id,))
    return redirect(url_for("admin"))


if __name__ == "__main__":

    app.run(
        debug=os.environ.get("FLASK_DEBUG") == "1"
    )
