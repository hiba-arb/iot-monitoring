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
(@example.com) sont fictives.

## Rôles
- **Utilisateur** : consulte tout (mesures, graphiques, alertes, comparaison, qualité), exporte le journal. Ne peut rien modifier.
- **Administrateur** : tout ce qui précède, plus
  - boutons Rejouer / Pause / vitesse du flux ;
  - onglet **Administration** : seuils, variation max, délai de silence, taille de fenêtre ;
  - acceptation / refus / suppression des utilisateurs (un nouveau venu fait une « Demande d'accès » depuis la page de connexion) ;
  - choix, pour chaque utilisateur, des capteurs dont il reçoit les alertes par e-mail ;
  - configuration de l'envoi (SMTP), e-mail de test et historique des envois.

## E-mails automatiques
Dès qu'une alerte s'ouvre, un e-mail part tout seul aux utilisateurs acceptés abonnés à ce capteur
(et au retour à la normale si l'option est cochée). Chaque événement n'est envoyé qu'une fois.
1. Administration > Envoi des e-mails : adresse d'envoi, mot de passe d'application, serveur (smtp.gmail.com), port 587.
   (ou variables d'environnement EMAIL_ADDRESS, EMAIL_PASSWORD, SMTP_SERVER, SMTP_PORT)
2. « Envoyer un e-mail de test », puis surveiller l'historique des envois.
Sans SMTP configuré, rien n'est envoyé et l'historique indique « SMTP non configuré ».
Le mot de passe SMTP saisi dans l'interface reste en mémoire et disparaît à l'arrêt du serveur.
« Rejouer » repart de zéro et renvoie les e-mails des alertes qui se reproduisent.

## Photo d'usine de la page de connexion
Une illustration est fournie (assets/usine.svg). Pour une vraie photo : copiez-la dans `assets/` sous le nom `usine.jpg`.
