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
  - état de l'envoi et historique des e-mails (config SMTP dans `data/smtp.json`).

## E-mails automatiques
Dès qu'une alerte s'ouvre, un e-mail part aux utilisateurs acceptés abonnés à ce capteur
(et au retour à la normale si l'option est cochée), une seule fois par événement.
Pour activer l'envoi, remplir `data/smtp.json` (ignoré par Git) : `email`, `password`
(mot de passe d'application), `smtp`, `smtp_port`, puis relancer `python app.py`.
On peut aussi utiliser les variables `EMAIL_ADDRESS`, `EMAIL_PASSWORD`, `SMTP_SERVER`, `SMTP_PORT`.

L'onglet Administration affiche l'état de l'envoi et l'historique (Envoyé, Échec, Non envoyé).
« Rejouer » repart de zéro et renvoie les alertes qui se reproduisent.

## Photo de la page de connexion
Une illustration est fournie (`assets/usine.svg`). Pour utiliser une photo, remplacez ce fichier par votre image.
