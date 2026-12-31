"""Figures Plotly : détail d'un capteur, fenêtres, et les 2 graphiques de comparaison (Exigence 4)."""
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go

from config import SENSORS

BLUE, AMBER, SLATE, DARK = "#1D4ED8", "#F59E0B", "#94A3B8", "#334155"
GREEN, RED, GREY = "#22C55E", "#EF4444", "#CBD5E1"
TYPE_COLORS = {"seuil": RED, "variation": AMBER, "silence": SLATE}
PALETTE = px.colors.qualitative.Safe


def _base(fig, height=360, legend=True, uirevision=None):
    fig.update_layout(template="plotly_white", height=height, margin=dict(l=10, r=10, t=10, b=10),
                      font=dict(family="Inter, Roboto, Arial, sans-serif", size=12, color="#1E293B"),
                      paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)", showlegend=legend,
                      legend=dict(orientation="h", yanchor="top", y=-0.15, x=0), uirevision=uirevision)
    fig.update_xaxes(automargin=True)
    fig.update_yaxes(automargin=True)
    return fig


def empty_fig(msg="Aucune donnée"):
    fig = go.Figure()
    fig.add_annotation(text=msg, showarrow=False, xref="paper", yref="paper", x=0.5, y=0.5,
                       font=dict(size=14, color=DARK))
    fig.update_xaxes(visible=False)
    fig.update_yaxes(visible=False)
    return _base(fig, legend=False)


def sensor_detail(res, sid, params):
    """Mesures + seuils + fenêtres (moyenne/min/max) + épisodes d'alerte d'un capteur."""
    g = res.clean[res.clean["sensor_id"] == sid]
    if g.empty:
        return empty_fig("Aucune mesure retenue pour ce capteur")
    valid, absent = g[~g["absent"]], g[g["absent"]]
    unit, p = SENSORS[sid]["unite"], params.get(sid, {})
    fig = go.Figure()
    for e in res.journal[res.journal["capteur"] == sid].itertuples():  # épisodes en arrière-plan
        fig.add_vrect(x0=e.debut, x1=e.fin if pd.notna(e.fin) else res.now,
                      fillcolor=TYPE_COLORS[e.type], opacity=0.15, line_width=0, layer="below")
    fig.add_trace(go.Scatter(x=valid["timestamp"], y=valid["value"], mode="lines+markers", name="Mesures",
                             line=dict(color=BLUE, width=2), marker=dict(size=5),
                             hovertemplate="%{x|%H:%M:%S} : %{y} " + unit + "<extra></extra>"))
    zeros = valid[valid["value"] == 0]
    if len(zeros):
        fig.add_trace(go.Scatter(x=zeros["timestamp"], y=zeros["value"], mode="markers",
                                 name="Valeur zéro (réelle)",
                                 marker=dict(color=GREEN, size=10, symbol="diamond")))
    if len(absent):
        y0 = float(valid["value"].min()) if len(valid) else 0.0
        fig.add_trace(go.Scatter(x=absent["timestamp"], y=[y0] * len(absent), mode="markers",
                                 name="Donnée absente", marker=dict(color=RED, size=10, symbol="x"),
                                 hovertemplate="%{x|%H:%M:%S} : donnée absente<extra></extra>"))
    for key, label in (("seuil_max", "Seuil max"), ("seuil_min", "Seuil min")):
        if p.get(key) is not None:
            fig.add_hline(y=p[key], line_dash="dash", line_color=RED, opacity=0.7,
                          annotation_text=label, annotation_position="top left")
    w = res.windows[(res.windows["capteur"] == sid) & res.windows["moyenne"].notna()]
    for col, name, style in (("moyenne", "Moyenne de fenêtre", dict(color=AMBER, width=3)),
                             ("minimum", "Min de fenêtre", dict(color=AMBER, width=1, dash="dot")),
                             ("maximum", "Max de fenêtre", dict(color=AMBER, width=1, dash="dot"))):
        xs, ys = [], []
        for r in w.itertuples():
            xs += [r.debut, r.fin, None]
            ys += [getattr(r, col)] * 2 + [None]
        fig.add_trace(go.Scatter(x=xs, y=ys, mode="lines", name=name, line=style,
                                 showlegend=(col == "moyenne"), hoverinfo="skip"))
    fig.update_yaxes(title=unit)
    return _base(fig, height=380, uirevision=sid)


def windows_chart(res, sid):
    w = res.windows[res.windows["capteur"] == sid]
    if w.empty:
        return empty_fig("Aucune fenêtre pour ce capteur")
    fig = go.Figure(go.Scatter(
        x=w["fenetre"], y=w["moyenne"], mode="lines+markers", name="Moyenne",
        line=dict(color=BLUE, width=2), marker=dict(size=8),
        error_y=dict(type="data", symmetric=False, array=(w["maximum"] - w["moyenne"]),
                     arrayminus=(w["moyenne"] - w["minimum"]), color=SLATE),
        customdata=w[["n_valides", "n_absentes", "n_zeros"]].values,
        hovertemplate="Fenêtre %{x}<br>moyenne %{y:.3g}<br>valides %{customdata[0]} · "
                      "absentes %{customdata[1]} · zéros %{customdata[2]}<extra></extra>"))
    fig.update_xaxes(title="N° de fenêtre", dtick=1)
    fig.update_yaxes(title=SENSORS[sid]["unite"])
    return _base(fig, legend=False, height=300, uirevision=sid)


def compare_trend(res, sensors):
    """Évolution comparée des capteurs choisis (indice 0-100 sur la plage observée de chacun)."""
    sel = [s for s in SENSORS if s in (sensors or [])]
    if not sel:
        return empty_fig("Sélectionnez au moins un capteur")
    v = res.clean[~res.clean["absent"]]
    fig = go.Figure()
    for sid in sel:
        meta, g = SENSORS[sid], v[v["sensor_id"] == sid]
        if g.empty:
            continue
        lo, hi = g["value"].min(), g["value"].max()
        idx = (g["value"] - lo) / (hi - lo) * 100 if hi > lo else g["value"] * 0 + 50
        i = list(SENSORS).index(sid)
        fig.add_trace(go.Scatter(x=g["timestamp"], y=idx, mode="lines", name=f"{sid} ({meta['unite']})",
                                 line=dict(color=PALETTE[i % len(PALETTE)], width=2), customdata=g["value"],
                                 hovertemplate="%{x|%H:%M:%S} : %{customdata} " + meta["unite"] + "<extra>" + sid + "</extra>"))
    if not fig.data:
        return empty_fig("Aucune mesure pour les capteurs choisis")
    fig.update_yaxes(title="Indice (0 = min observé, 100 = max observé)", range=[-5, 105])
    return _base(fig, height=380, uirevision="|".join(sel))


def compare_alerts(res, sensors):
    """Épisodes d'alerte par type, pour les capteurs choisis."""
    sel = [s for s in SENSORS if s in (sensors or [])]
    if not sel:
        return empty_fig("Sélectionnez au moins un capteur")
    j = res.journal
    counts = pd.crosstab(j["capteur"], j["type"]) if len(j) else pd.DataFrame()
    counts = counts.reindex(index=sel, fill_value=0)
    fig = go.Figure()
    for kind in ("seuil", "variation", "silence"):
        y = counts[kind] if kind in counts.columns else [0] * len(sel)
        fig.add_trace(go.Bar(x=sel, y=y, name=kind.capitalize(), marker_color=TYPE_COLORS[kind],
                             hovertemplate="%{x} : %{y} épisode(s)<extra>" + kind + "</extra>"))
    fig.update_layout(barmode="stack")
    fig.update_yaxes(title="Épisodes d'alerte", dtick=1, rangemode="tozero")
    return _base(fig, height=380, uirevision="|".join(sel))
