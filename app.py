# -*- coding: utf-8 -*-
"""
WindCumbuco — previsão de vento estilo Windguru para Cumbuco/CE
Fonte de dados: Open-Meteo (forecast + marine), gratuita e sem API key.
"""

import datetime as dt

import altair as alt
import pandas as pd
import requests
import streamlit as st

# ----------------------------------------------------------------------------
# Config
# ----------------------------------------------------------------------------
SPOTS = {
    "Cumbuco": {
        "lat": -3.6258, "lon": -38.7237,
        "mar": (-3.60, -38.75), "lagoa": False,
        "desc": "Praia do Cumbuco, Caucaia/CE",
    },
    "Taíba": {
        "lat": -3.5019, "lon": -38.9086,
        "mar": (-3.47, -38.93), "lagoa": False,
        "desc": "Praia da Taíba, São Gonçalo do Amarante/CE",
    },
    "Paracuru": {
        "lat": -3.3986, "lon": -39.0311,
        "mar": (-3.37, -39.05), "lagoa": False,
        "desc": "Paracuru/CE",
    },
    "Cauípe": {
        "lat": -3.5906, "lon": -38.7726,
        "mar": None, "lagoa": True,
        "desc": "Lagoa do Cauípe, Caucaia/CE — flat water",
    },
}
TZ = "America/Fortaleza"
DIAS = 7

st.set_page_config(
    page_title="WindCumbuco — Previsão de vento",
    page_icon="🪁",
    layout="wide",
)

# ----------------------------------------------------------------------------
# Dados (Open-Meteo)
# ----------------------------------------------------------------------------
@st.cache_data(ttl=1800, show_spinner="Buscando previsão na Open-Meteo…")
def carregar_previsao(lat: float, lon: float) -> pd.DataFrame:
    r = requests.get(
        "https://api.open-meteo.com/v1/forecast",
        params={
            "latitude": lat,
            "longitude": lon,
            "hourly": ",".join([
                "temperature_2m",
                "precipitation",
                "cloudcover",
                "windspeed_10m",
                "windgusts_10m",
                "winddirection_10m",
            ]),
            "windspeed_unit": "kn",
            "timezone": TZ,
            "forecast_days": DIAS,
        },
        timeout=20,
    )
    r.raise_for_status()
    h = r.json()["hourly"]
    df = pd.DataFrame(h)
    df["time"] = pd.to_datetime(df["time"])
    return df


@st.cache_data(ttl=1800, show_spinner=False)
def carregar_ondas(lat: float, lon: float) -> pd.DataFrame | None:
    try:
        r = requests.get(
            "https://marine-api.open-meteo.com/v1/marine",
            params={
                "latitude": lat,
                "longitude": lon,
                "hourly": "wave_height,wave_period,wave_direction",
                "timezone": TZ,
                "forecast_days": DIAS,
            },
            timeout=20,
        )
        r.raise_for_status()
        h = r.json()["hourly"]
        df = pd.DataFrame(h)
        df["time"] = pd.to_datetime(df["time"])
        return df
    except Exception:
        return None  # ondas são opcionais; app segue sem elas


# ----------------------------------------------------------------------------
# Escalas de cor (estilo Windguru)
# ----------------------------------------------------------------------------
def cor_vento(kt: float) -> str:
    """Azul (fraco) -> verde -> amarelo -> laranja -> vermelho -> roxo."""
    if pd.isna(kt):
        return "#1c2733"
    paradas = [
        (0, (120, 180, 240)),
        (8, (140, 210, 250)),
        (12, (120, 220, 140)),
        (17, (250, 230, 100)),
        (22, (255, 180, 60)),
        (28, (255, 100, 60)),
        (35, (220, 40, 90)),
        (45, (160, 40, 200)),
    ]
    kt = max(0.0, min(float(kt), 45.0))
    for (k1, c1), (k2, c2) in zip(paradas, paradas[1:]):
        if k1 <= kt <= k2:
            f = (kt - k1) / (k2 - k1) if k2 > k1 else 0
            r, g, b = (round(a + (b_ - a) * f) for a, b_ in zip(c1, c2))
            return f"rgb({r},{g},{b})"
    return "rgb(160,40,200)"


def cor_temp(t: float) -> str:
    if pd.isna(t):
        return "#1c2733"
    t = max(20.0, min(float(t), 34.0))
    f = (t - 20.0) / 14.0
    r = round(120 + f * 135)
    g = round(200 - f * 60)
    b = round(240 - f * 180)
    return f"rgb({r},{g},{b})"


def cor_nuvem(pct: float) -> str:
    if pd.isna(pct):
        return "#1c2733"
    f = float(pct) / 100.0
    v = round(235 - f * 130)
    return f"rgb({v},{v},{round(v * 1.05)})"


def cor_onda(m: float) -> str:
    if pd.isna(m):
        return "#16202b"
    f = max(0.0, min(float(m), 3.0)) / 3.0
    r = round(150 - f * 110)
    g = round(215 - f * 90)
    b = 250
    return f"rgb({r},{g},{b})"


def seta(direcao_graus: float) -> str:
    """Seta apontando para onde o vento VAI (meteorológico = de onde vem)."""
    if pd.isna(direcao_graus):
        return ""
    rot = (float(direcao_graus) + 180.0) % 360.0
    return (
        f'<span style="display:inline-block;transform:rotate({rot:.0f}deg);'
        f'font-size:14px;">↑</span>'
    )


# ----------------------------------------------------------------------------
# Tabela estilo Windguru (HTML)
# ----------------------------------------------------------------------------
DIAS_PT = ["Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom"]


def montar_tabela(df: pd.DataFrame, ondas: pd.DataFrame | None) -> str:
    if ondas is not None:
        df = df.merge(ondas, on="time", how="left")

    # células escuras: texto claro só quando o fundo é escuro
    def td(valor, cor_fundo, escuro=False, extra=""):
        cor_txt = "#e8eef4" if escuro else "#10151c"
        return (
            f'<td style="background:{cor_fundo};color:{cor_txt};'
            f'text-align:center;padding:3px 2px;min-width:26px;'
            f'font-size:11.5px;{extra}">{valor}</td>'
        )

    # cabeçalho de dias (colspan) + horas
    linha_dias, linha_horas = [], []
    for dia, grupo in df.groupby(df["time"].dt.date, sort=False):
        nome = DIAS_PT[pd.Timestamp(dia).weekday()]
        linha_dias.append(
            f'<th colspan="{len(grupo)}" style="background:#0e3a5c;color:#fff;'
            f'padding:4px;font-size:12px;border-left:2px solid #071e30;">'
            f'{nome} {dia.strftime("%d/%m")}</th>'
        )
    for _, r in df.iterrows():
        borda = "border-left:2px solid #071e30;" if r["time"].hour == 0 else ""
        linha_horas.append(
            f'<th style="background:#155a8a;color:#dce9f5;padding:2px;'
            f'font-size:10.5px;{borda}">{r["time"].hour:02d}</th>'
        )

    def linha(rotulo, celulas):
        return (
            f'<tr><th style="background:#0b2b45;color:#cfe3f5;text-align:left;'
            f'padding:3px 8px;font-size:11px;white-space:nowrap;position:sticky;'
            f'left:0;">{rotulo}</th>{"".join(celulas)}</tr>'
        )

    linhas = [
        linha("Vento (nós)", [
            td(f'{r.windspeed_10m:.0f}', cor_vento(r.windspeed_10m))
            for r in df.itertuples()
        ]),
        linha("Rajadas (nós)", [
            td(f'{r.windgusts_10m:.0f}', cor_vento(r.windgusts_10m))
            for r in df.itertuples()
        ]),
        linha("Direção", [
            td(seta(r.winddirection_10m), "#12202e", escuro=True)
            for r in df.itertuples()
        ]),
        linha("Temp. (°C)", [
            td(f'{r.temperature_2m:.0f}', cor_temp(r.temperature_2m))
            for r in df.itertuples()
        ]),
        linha("Nuvens (%)", [
            td(f'{r.cloudcover:.0f}', cor_nuvem(r.cloudcover))
            for r in df.itertuples()
        ]),
        linha("Chuva (mm)", [
            td(f'{r.precipitation:.1f}'.rstrip("0").rstrip("."),
               "#9fc3e8" if r.precipitation > 0 else "#e9eef3")
            for r in df.itertuples()
        ]),
    ]

    if ondas is not None:
        linhas += [
            linha("Onda (m)", [
                td("" if pd.isna(r.wave_height) else f'{r.wave_height:.1f}',
                   cor_onda(r.wave_height))
                for r in df.itertuples()
            ]),
            linha("Período (s)", [
                td("" if pd.isna(r.wave_period) else f'{r.wave_period:.0f}',
                   "#dfe8f0")
                for r in df.itertuples()
            ]),
            linha("Dir. onda", [
                td("" if pd.isna(r.wave_direction) else seta(r.wave_direction),
                   "#12202e", escuro=True)
                for r in df.itertuples()
            ]),
        ]

    return (
        '<div style="overflow-x:auto;border:1px solid #071e30;'
        'border-radius:8px;">'
        '<table style="border-collapse:collapse;width:max-content;">'
        f'<tr>{"".join(linha_dias)}</tr>'
        f'<tr>{"".join(linha_horas)}</tr>'
        f'{"".join(linhas)}'
        "</table></div>"
    )


# ----------------------------------------------------------------------------
# UI
# ----------------------------------------------------------------------------
st.markdown(
    """
    <style>
      .stApp { background:#0a1620; }
      h1, h2, h3, p, span, label { color:#e8eef4 !important; }
      [data-testid="stMetricValue"] { color:#7fd4ff !important; }
      [data-testid="stMetricLabel"] { color:#9db4c8 !important; }
    </style>
    """,
    unsafe_allow_html=True,
)

col_titulo, col_spot = st.columns([3, 1], vertical_alignment="bottom")
with col_titulo:
    st.title("🪁 WindCeará")
with col_spot:
    nome_spot = st.selectbox("Spot", list(SPOTS.keys()), label_visibility="collapsed")

spot = SPOTS[nome_spot]
st.caption(f"Previsão de vento — {spot['desc']} "
           f"({spot['lat']}, {spot['lon']}) · dados Open-Meteo, "
           f"atualização a cada 30 min")

try:
    df = carregar_previsao(spot["lat"], spot["lon"])
except Exception as e:
    st.error(f"Falha ao consultar a Open-Meteo: {e}")
    st.stop()

ondas = None
if spot["mar"] is not None:
    ondas = carregar_ondas(*spot["mar"])

# --- condições agora ---------------------------------------------------------
agora = dt.datetime.now()
idx = (df["time"] - agora).abs().idxmin()
atual = df.loc[idx]

c1, c2, c3, c4 = st.columns(4)
c1.metric("Vento agora", f"{atual.windspeed_10m:.0f} nós")
c2.metric("Rajada", f"{atual.windgusts_10m:.0f} nós")
c3.metric("Direção", f"{atual.winddirection_10m:.0f}°")
c4.metric("Temperatura", f"{atual.temperature_2m:.0f} °C")

# --- filtro de horário -------------------------------------------------------
so_dia = st.toggle("Mostrar só horário de sessão (7h–18h)", value=True)
df_tab = df[df["time"].dt.hour.between(7, 18)] if so_dia else df
ondas_tab = None
if ondas is not None:
    ondas_tab = ondas[ondas["time"].isin(df_tab["time"])]

# --- tabela windguru ---------------------------------------------------------
st.markdown(montar_tabela(df_tab.reset_index(drop=True), ondas_tab),
            unsafe_allow_html=True)

# --- gráfico vento x rajada --------------------------------------------------
st.subheader("Vento × Rajadas (7 dias)")
base = df.melt(
    id_vars="time",
    value_vars=["windspeed_10m", "windgusts_10m"],
    var_name="serie",
    value_name="nos",
)
base["serie"] = base["serie"].map(
    {"windspeed_10m": "Vento", "windgusts_10m": "Rajada"}
)
grafico = (
    alt.Chart(base)
    .mark_line(interpolate="monotone")
    .encode(
        x=alt.X("time:T", title=None, axis=alt.Axis(format="%d/%m %Hh")),
        y=alt.Y("nos:Q", title="nós"),
        color=alt.Color(
            "serie:N", title=None,
            scale=alt.Scale(range=["#37b6ff", "#ff8c42"]),
        ),
        tooltip=[
            alt.Tooltip("time:T", title="Hora", format="%d/%m %H:%M"),
            alt.Tooltip("serie:N", title=""),
            alt.Tooltip("nos:Q", title="nós", format=".0f"),
        ],
    )
    .properties(height=280)
)
st.altair_chart(grafico, use_container_width=True)

st.caption("Setas indicam para onde o vento sopra. Escala de cor: "
           "azul < 8 nós · verde 12 · amarelo 17 · laranja 22 · "
           "vermelho 28 · roxo 35+.")
