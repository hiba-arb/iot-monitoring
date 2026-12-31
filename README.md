# Surveillance des données IoT

## Lancer (Windows, terminal de VS Code ouvert dans ce dossier)
```
pip install dash plotly pandas numpy
python app.py
```
Ouvrir http://127.0.0.1:8050. Les mesures arrivent automatiquement dès le démarrage du serveur.
Tests (sans Dash) : `python -m unittest -v`

## Comptes de démonstration (créés au premier lancement dans data/users.json)
| Identifiant | Mot de passe | Rôle | Reçoit les alertes de |
|---|---|---|---|
| admin | admin123 | administrateur | tous les capteurs |
| ahmed | ahmed123 | utilisateur | TEMP-01, HUM-01 |
| salma | salma123 | utilisateur | PRES-01, VIB-01, CO2-01 |

**Changez le mot de passe admin** et **les adresses e-mail** (Administration > Utilisateurs) : les adresses fournies
(@example.com) sont fictives ; renseignez vos propres adresses pour recevoir les alertes.

## Rôles
- **Utilisateur** : consulte tout (mesures, graphiques, alertes, comparaison, qualité), exporte le journal. Ne peut rien modifier.
- **Administrateur** : tout ce qui précède, plus
  - boutons Rejouer / Pause / vitesse du flux ;
  - onglet **Administration** : seuils, variation max, délai de silence, taille de fenêtre ;
  - acceptation / refus / suppression des utilisateurs (un nouveau venu fait une « Demande d'accès » depuis la page de connexion) ;
  - choix, pour chaque utilisateur, des capteurs dont il reçoit les alertes par e-mail ;
  - état réel de l'envoi et historique des e-mails (config SMTP dans `data/smtp.json`).

## E-mails automatiques
Dès qu'une alerte s'ouvre, un e-mail **réel** part tout seul aux utilisateurs acceptés abonnés à ce capteur
(et au retour à la normale si l'option est cochée). Chaque événement n'est envoyé qu'une fois.
La configuration se fait uniquement dans **`data/smtp.json`** (persistant, ignoré par Git) :
`email`, `password` (mot de passe d'application), `smtp`, `smtp_port`, puis relancer `python app.py`.
Alternativement : variables d'environnement `EMAIL_ADDRESS`, `EMAIL_PASSWORD`, `SMTP_SERVER`, `SMTP_PORT`.

L'onglet Administration affiche l'état réel (*actif* / *inactif*) et l'**historique des envois** :
« Envoyé » n'apparaît que si le serveur SMTP a effectivement accepté le message, sinon « Échec : … »
ou « Non envoyé : SMTP non configuré ».
« Rejouer » repart de zéro et renvoie les e-mails des alertes qui se reproduisent.

## Photo d'usine de la page de connexion
Une illustration est fournie (assets/usine.svg). Pour une vraie photo : remplacez `usine.svg` dans `assets/`,
ou ajoutez `url("usine.jpg")` avant `url("usine.svg")` dans `.login-page` de `assets/style.css`.
