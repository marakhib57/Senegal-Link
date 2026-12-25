// 1. Aperçu de la photo avant l'envoi
const inputPhoto = document.getElementById('photo');
const apercu = document.getElementById('apercu-photo');

if (inputPhoto && apercu) {
    inputPhoto.addEventListener('change', function () {
        const fichier = this.files[0];
        if (!fichier) {
            apercu.style.display = 'none';
            return;
        }
        const lecteur = new FileReader();
        lecteur.onload = function (e) {
            apercu.src = e.target.result;
            apercu.style.display = 'block';
        };
        lecteur.readAsDataURL(fichier);
    });
}

// 2. Recherche instantanée dans la liste des profils
const champRecherche = document.getElementById('recherche');
if (champRecherche) {
    champRecherche.addEventListener('input', function () {
        const texte = this.value.toLowerCase().trim();
        document.querySelectorAll('.carte-profil').forEach(function (carte) {
            const contenu = ['h3', '.metier', '.ville']
                .map(s => carte.querySelector(s).textContent.toLowerCase())
                .join(' ');
            carte.style.display = contenu.includes(texte) ? '' : 'none';
        });
    });
}

// 3. Saisie du numéro de téléphone sénégalais
const champTel = document.getElementById('telephone');
if (champTel) {
    champTel.addEventListener('input', function () {
        let valeur = this.value.replace(/\D/g, '');
        if (valeur.startsWith('221')) valeur = valeur.slice(3); // retire l'indicatif
        this.value = valeur.slice(0, 9);
    });
}

// 4. Contact WhatsApp depuis chaque carte
document.querySelectorAll('.telephone').forEach(function (el) {
    el.title = 'Cliquer pour contacter sur WhatsApp';
    el.addEventListener('click', function () {
        let numero = this.textContent.replace(/\D/g, '');
        if (numero.length === 12 && numero.startsWith('221')) numero = numero.slice(3);
        if (numero.length === 9) {
            window.open(`https://wa.me/221${768103627}`, '_blank', 'noopener');
        }
    });
});
