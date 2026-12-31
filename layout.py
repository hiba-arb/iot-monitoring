"""Interface STATIQUE : tous les composants existent dès le départ, les callbacks ne modifient que
leurs valeurs (texte, figures, données de tableaux). Rien n'est reconstruit -> pas de clignotement."""
from dash import dash_table, dcc, html

import views as vw
from config import PARAM_FIELDS, SENSORS

MON_KPIS = ["m-recv", "m-kept", "m-rej", "m-alerts", "m-eps"]
Q_KPIS = ["q-recv", "q-kept", "q-rej", "q-abs", "q-zero"]
A_KPIS = ["a-total", "a-seuil", "a-var", "a-sil", "a-open"]
SENSOR_OPTIONS = [{"label": f"{k} — {m['nom']}", "value": k} for k, m in SENSORS.items()]
ANOMALY_TITLES = {**{k: f"{k} — {m['nom']}" for k, m in SENSORS.items()}, "inconnu": "Identifiants inconnus"}

_CELL = {"fontFamily": "Inter, Roboto, Arial, sans-serif", "fontSize": 13, "padding": "8px 10px", "textAlign": "left",
         "border": "none", "borderBottom": "1px solid #E2E8F0", "maxWidth": 420, "overflow": "hidden",
         "textOverflow": "ellipsis"}
_HEAD = {"backgroundColor": "#F4F6FA", "fontWeight": "600", "color": "#334155"}


def table(id_, columns, page_size=10):
    return dash_table.DataTable(
        id=id_, columns=[{"name": c, "id": c} for c in columns], data=[], page_size=page_size,
        sort_action="native", style_table={"overflowX": "auto"}, style_cell=_CELL, style_header=_HEAD,
        style_data_conditional=[{"if": {"filter_query": '{Statut} = "en cours"'}, "color": "#EF4444", "fontWeight": "600"}])


def kpi(id_, label):
    return html.Div(id=id_, className="kpi", children=[
        html.Div(label, className="kpi-label"), html.Div(id=id_ + "-v", className="kpi-value", children="—")])


def kpi_row(items):
    return html.Div(className="kpi-row", children=[kpi(i, l) for i, l in items])


def card(title, *children, title_id=None, cls=""):
    head = {"id": title_id} if title_id else {}     # Dash refuse id=None
    return html.Div(className=f"card {cls}", children=[html.Div(title, className="card-title", **head), *children])


def graph(id_):
    return dcc.Graph(id=id_, figure={}, config={"displaylogo": False, "displayModeBar": False})


def field(label, component):
    return html.Div(className="field", children=[html.Label(label), component])


def scard(sid, meta):
    return html.Div(id=f"sc-{sid}", className="scard ok", children=[
        html.Div(sid, className="scard-id"), html.Div(meta["nom"], className="scard-name"),
        html.Div(id=f"sc-{sid}-v", className="scard-val", children="—"),
        html.Div(id=f"sc-{sid}-s", className="kpi-sub"),
        html.Div(id=f"sc-{sid}-b", className="badge", children="OK")])


def tabs_for(role):
    tabs = [dcc.Tab(label="Surveillance", value="monitor"), dcc.Tab(label="Qualité des données", value="quality"),
            dcc.Tab(label="Fenêtres", value="windows"), dcc.Tab(label="Alertes", value="alerts"),
            dcc.Tab(label="Comparaison", value="compare")]
    if role == "admin":
        tabs.append(dcc.Tab(label="Administration", value="admin"))
    return tabs


# ------------------------------------------------------------------ connexion
def login_view():
    return html.Div(id="login-view", className="login-page", children=[
        html.Div(className="login-wrap", children=[
            html.H1("Surveillance des données IoT", className="login-title"),
            html.Div(className="login-card", children=[
                html.H2("Connexion"),
                field("Identifiant", dcc.Input(id="lg-user", type="text", className="input", autoComplete="username")),
                field("Mot de passe", dcc.Input(id="lg-pass", type="password", className="input",
                                                autoComplete="current-password", n_submit=0)),
                html.Button("Se connecter", id="btn-login", className="btn wide"),
                html.Div(id="lg-msg"),
                html.Details(className="register", children=[
                    html.Summary("Demander un accès"),
                    field("Identifiant souhaité", dcc.Input(id="rg-user", type="text", className="input")),
                    field("Adresse e-mail", dcc.Input(id="rg-email", type="email", className="input")),
                    field("Mot de passe", dcc.Input(id="rg-pass", type="password", className="input")),
                    html.Button("Envoyer la demande", id="btn-register", className="btn ghost wide"),
                    html.Div(id="rg-msg")])])])])


# ------------------------------------------------------------------ panneaux
def panel_monitor():
    return html.Div(id="panel-monitor", children=[
        kpi_row(list(zip(MON_KPIS, ["Mesures reçues", "Mesures retenues", "Mesures rejetées",
                                    "Alertes en cours", "Épisodes enregistrés"]))),
        html.Div(className="scards", children=[scard(s, m) for s, m in SENSORS.items()]),
        html.Div(className="card", children=[
            html.Div(className="card-head", children=[
                html.Div(id="m-detail-title", className="card-title"),
                dcc.Dropdown(id="sensor-m", clearable=False, value="TEMP-01", options=SENSOR_OPTIONS,
                             style={"width": "330px"})]),
            graph("fig-detail")]),
        card("Alertes en cours", table("tbl-active", vw.JOURNAL_COLS, 5))])


def panel_quality():
    return html.Div(id="panel-quality", children=[
        kpi_row(list(zip(Q_KPIS, ["Lignes reçues", "Retenues", "Rejetées", "Données absentes", "Vraies valeurs zéro"]))),
        card("Contrôles effectués", table("tbl-controls", vw.CONTROL_COLS, 6)),
        html.Div(className="grid g-1-1", children=[
            html.Div(id=f"anom-card-{k}", className="card", children=[
                html.Div(id=f"anom-title-{k}", className="card-title", children=ANOMALY_TITLES[k]),
                table(f"anom-tbl-{k}", vw.ANOMALY_COLS_UNKNOWN if k == "inconnu" else vw.ANOMALY_COLS, 8)])
            for k in vw.ANOMALY_KEYS])])


def panel_windows():
    return html.Div(id="panel-windows", children=[
        html.Div(className="card", children=[
            html.Div(className="card-head", children=[
                html.Div(id="w-title", className="card-title"),
                dcc.Dropdown(id="sensor-w", clearable=False, value="TEMP-01", options=SENSOR_OPTIONS,
                             style={"width": "330px"})]),
            graph("fig-windows")]),
        card("Statistiques par fenêtre", table("tbl-windows", vw.WINDOW_COLS, 10))])


def panel_alerts():
    return html.Div(id="panel-alerts", children=[
        kpi_row(list(zip(A_KPIS, ["Épisodes", "Seuil", "Variation brusque", "Silence", "En cours"]))),
        card("Journal des alertes", table("tbl-journal", vw.JOURNAL_COLS, 12)),
        card("Seuils en vigueur", table("tbl-params-ro", vw.PARAM_RO_COLS, 5))])


def panel_compare():
    return html.Div(id="panel-compare", children=[
        html.Div(className="card", children=[
            html.Div("Capteurs à comparer", className="card-title"),
            dcc.Dropdown(id="cmp-sensors", multi=True, value=["TEMP-01", "HUM-01"], options=SENSOR_OPTIONS,
                         placeholder="Choisissez les capteurs")]),
        card("Évolution comparée", graph("fig-cmp-trend")),
        card("Épisodes d'alerte par capteur", graph("fig-cmp-alerts"))])


def panel_admin():
    param_cols = [{"name": "capteur", "id": "capteur", "editable": False},
                  {"name": "nom", "id": "nom", "editable": False},
                  {"name": "unité", "id": "unite", "editable": False}] + [
        {"name": n, "id": i, "type": "numeric"} for n, i in
        (("seuil min", "seuil_min"), ("seuil max", "seuil_max"), ("variation max", "variation_max"),
         ("silence (s)", "silence_s"))]
    return html.Div(id="panel-admin", children=[
        card("Seuils et paramètres de détection",
             dash_table.DataTable(id="adm-params", editable=True, columns=param_cols, data=[],
                                  style_table={"overflowX": "auto"}, style_cell={**_CELL, "padding": "6px 10px"},
                                  style_header=_HEAD,
                                  style_data_conditional=[{"if": {"column_editable": True}, "backgroundColor": "#F0F7FF"}]),
             html.Div(className="form-grid", children=[
                 field("Taille de fenêtre (mesures)", dcc.Input(id="adm-win", type="number", min=1, max=100, step=1,
                                                                className="input")),
                 field("Mesure hors ordre temporel", dcc.Dropdown(
                     id="adm-ordre", clearable=False,
                     options=[{"label": "Conserver et réordonner", "value": "réordonner"},
                              {"label": "Rejeter", "value": "rejeter"}])),
                 field("Silence", dcc.Checklist(id="adm-abs", className="check", value=[],
                                                options=[{"label": " Une donnée absente compte comme signal", "value": "oui"}])),
                 field("E-mails", dcc.Checklist(id="adm-notif-rec", className="check", value=[],
                                                options=[{"label": " Notifier aussi le retour à la normale", "value": "oui"}]))]),
             html.Div(className="row", children=[html.Button("Enregistrer les paramètres", id="btn-save-settings", className="btn")]),
             html.Div(id="adm-settings-msg")),
        card("Utilisateurs",
             table("tbl-users", vw.USER_COLS, 8),
             html.Div(className="form-grid", children=[
                 field("Utilisateur", dcc.Dropdown(id="adm-user", options=[], placeholder="Choisir un utilisateur")),
                 field("Adresse e-mail", dcc.Input(id="adm-email", type="email", className="input")),
                 field("Reçoit les alertes e-mail des capteurs", dcc.Checklist(
                     id="adm-sensors", className="check", value=[], options=[{"label": f" {s}", "value": s} for s in SENSORS],
                     inline=True)),
                 field("Nouveau mot de passe (facultatif)", dcc.Input(id="adm-newpass", type="password", className="input"))]),
             html.Div(id="adm-user-info", className="muted"),
             html.Div(className="row", children=[
                 html.Button("Enregistrer", id="btn-user-save", className="btn"),
                 html.Button("Accepter", id="btn-user-accept", className="btn ok"),
                 html.Button("Refuser", id="btn-user-refuse", className="btn ghost"),
                 html.Button("Supprimer", id="btn-user-delete", className="btn danger")]),
             html.Div(id="adm-user-msg")),
        card("Envoi des e-mails",
             html.Div(id="adm-smtp-state", className="muted"),
             html.Div(className="form-grid", children=[
                 field("Adresse d'envoi", dcc.Input(id="adm-smtp-email", type="email", className="input")),
                 field("Mot de passe (d'application)", dcc.Input(id="adm-smtp-pass", type="password", className="input")),
                 field("Serveur SMTP", dcc.Input(id="adm-smtp-server", type="text", className="input")),
                 field("Port", dcc.Input(id="adm-smtp-port", type="number", className="input")),
                 field("E-mail de test à", dcc.Input(id="adm-test-to", type="email", className="input"))]),
             html.Div(className="row", children=[
                 html.Button("Enregistrer SMTP", id="btn-smtp-save", className="btn"),
                 html.Button("Envoyer un e-mail de test", id="btn-smtp-test", className="btn ghost")]),
             html.Div(id="adm-smtp-msg"),
             html.Div("Historique des envois", className="card-title sub"),
             table("tbl-notif", vw.NOTIF_COLS, 10))])


def main_view():
    return html.Div(id="main-view", className="page", style={"display": "none"}, children=[
        html.Div(className="header", children=[
            html.H1("Surveillance des données IoT"),
            html.Div(className="header-right", children=[
                html.Div(id="user-label", className="user-chip"),
                html.Button("Exporter le journal (CSV)", id="btn-export", className="btn ghost"),
                html.Button("Déconnexion", id="btn-logout", className="btn ghost")])]),
        html.Div(className="replay", children=[
            html.Div(id="ctl-admin", className="ctl", style={"display": "none"}, children=[
                html.Button("Rejouer", id="btn-replay", className="btn"),
                html.Button("Pause", id="btn-pause", className="btn ghost"),
                dcc.Dropdown(id="speed", clearable=False, value=3, style={"width": "170px"},
                             options=[{"label": "Lent", "value": 1}, {"label": "Normal", "value": 3},
                                      {"label": "Rapide", "value": 10}, {"label": "Très rapide", "value": 30}])]),
            html.Div(className="progress", children=[html.Div(id="progress-bar", className="progress-bar")]),
            html.Div(id="clock", className="clock")]),
        dcc.Tabs(id="tabs", value="monitor", children=[],
                 colors={"border": "#E2E8F0", "primary": "#1677FF", "background": "#F4F6FA"}),
        html.Div(className="content", children=[panel_monitor(), panel_quality(), panel_windows(),
                                                panel_alerts(), panel_compare(), panel_admin()])])


def build_layout():
    return html.Div([
        dcc.Store(id="session", storage_type="session"),   # jeton de session (validé côté serveur)
        dcc.Store(id="snap"),                              # version des données (déclenche les mises à jour)
        dcc.Store(id="ctl-ack"),
        dcc.Interval(id="tick", interval=1000),
        dcc.Download(id="download"),
        login_view(), main_view()])
