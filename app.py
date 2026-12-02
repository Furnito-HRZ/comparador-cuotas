import requests
import pandas as pd
import streamlit as st

st.set_page_config(page_title="Comparador de cuotas", page_icon="⚽", layout="wide")

LIGAS = {
    "LaLiga": "soccer_spain_la_liga",
    "Premier League": "soccer_epl",
    "Serie A": "soccer_italy_serie_a",
    "Bundesliga": "soccer_germany_bundesliga",
    "Ligue 1": "soccer_france_ligue_one",
}


# ---------- Datos ----------
@st.cache_data(ttl=3600, show_spinner="Cargando cuotas...")
def cargar_cuotas(clave_liga, nombre_liga, api_key):
    """Pide las cuotas de una liga. Se guarda 1 hora para ahorrar créditos."""
    try:
        r = requests.get(
            f"https://api.the-odds-api.com/v4/sports/{clave_liga}/odds/",
            params={
                "apiKey": api_key,
                "regions": "eu",
                "markets": "h2h",
                "oddsFormat": "decimal",
            },
            timeout=20,
        )
    except requests.RequestException:
        return pd.DataFrame(), "sin conexión", None

    if r.status_code != 200:
        return pd.DataFrame(), f"error {r.status_code}", None

    restantes = r.headers.get("x-requests-remaining")
    filas = []
    for ev in r.json():
        for casa in ev.get("bookmakers", []):
            if not casa.get("markets"):
                continue
            cuotas = {o["name"]: o["price"] for o in casa["markets"][0]["outcomes"]}
            filas.append(
                {
                    "Liga": nombre_liga,
                    "Fecha": ev["commence_time"],
                    "Partido": f'{ev["home_team"]} - {ev["away_team"]}',
                    "Casa": casa["title"],
                    "1": cuotas.get(ev["home_team"]),
                    "X": cuotas.get("Draw"),
                    "2": cuotas.get(ev["away_team"]),
                }
            )
    return pd.DataFrame(filas), "ok", restantes


# ---------- Clave API ----------
try:
    api_key = st.secrets["ODDS_API_KEY"]
except Exception:
    st.error("Falta la clave de The Odds API. Añádela en los 'Secrets' de la app.")
    st.stop()

# ---------- Barra lateral ----------
st.sidebar.header("Filtros")
ligas_sel = st.sidebar.multiselect("Ligas", list(LIGAS), default=list(LIGAS))
if st.sidebar.button("Actualizar cuotas ahora"):
    st.cache_data.clear()
    st.sidebar.caption("Cada actualización gasta unos créditos de la API.")

if not ligas_sel:
    st.info("Elige al menos una liga en la barra lateral.")
    st.stop()

tablas, avisos, creditos = [], [], None
for liga in ligas_sel:
    df, estado, restantes = cargar_cuotas(LIGAS[liga], liga, api_key)
    if estado != "ok":
        avisos.append(f"{liga}: {estado}")
    else:
        tablas.append(df)
        creditos = restantes

for a in avisos:
    st.warning(a)

if not tablas or all(t.empty for t in tablas):
    st.info("No hay cuotas disponibles ahora mismo.")
    st.stop()

odds = pd.concat(tablas, ignore_index=True).dropna(subset=["1", "X", "2"])
odds["Fecha"] = pd.to_datetime(odds["Fecha"], utc=True).dt.tz_convert("Europe/Madrid")

casas = sorted(odds["Casa"].unique())
casas_sel = st.sidebar.multiselect("Casas de apuestas", casas, default=casas)
odds = odds[odds["Casa"].isin(casas_sel)]
if odds.empty:
    st.info("Elige al menos una casa de apuestas en la barra lateral.")
    st.stop()

if creditos is not None:
    st.sidebar.caption(f"Créditos restantes de la API: {creditos}")

# ---------- Página ----------
st.title("⚽ Comparador de cuotas")
st.caption("Mejores cuotas 1X2 de las 5 grandes ligas europeas.")

tab1, tab2 = st.tabs(["Mejores cuotas", "Margen por casa"])

# --- Pestaña 1: mejores cuotas por partido ---
with tab1:
    filas = []
    for (liga, fecha, partido), g in odds.groupby(["Liga", "Fecha", "Partido"]):
        fila = {"Fecha": fecha, "Liga": liga, "Partido": partido}
        for c in ["1", "X", "2"]:
            mejor = g.loc[g[c].idxmax()]
            fila[c] = mejor[c]
            fila[f"Casa {c}"] = mejor["Casa"]
        fila["Nº casas"] = len(g)
        filas.append(fila)

    mejores = pd.DataFrame(filas).sort_values("Fecha")
    mejores["Fecha"] = mejores["Fecha"].dt.strftime("%d/%m %H:%M")
    mejores = mejores[
        ["Fecha", "Liga", "Partido", "1", "Casa 1", "X", "Casa X", "2", "Casa 2", "Nº casas"]
    ]
    st.dataframe(mejores, hide_index=True)

    st.subheader("Detalle de un partido")
    odds["Etiqueta"] = (
        odds["Fecha"].dt.strftime("%d/%m %H:%M") + " · " + odds["Liga"] + " · " + odds["Partido"]
    )
    etiquetas = (
        odds.sort_values("Fecha")["Etiqueta"].drop_duplicates().tolist()
    )
    elegido = st.selectbox("Elige un partido", etiquetas)
    detalle = odds[odds["Etiqueta"] == elegido][["Casa", "1", "X", "2"]].sort_values("Casa")
    st.dataframe(
        detalle.style.highlight_max(subset=["1", "X", "2"], color="#bbf7d0").format(
            {"1": "{:.2f}", "X": "{:.2f}", "2": "{:.2f}"}
        ),
        hide_index=True,
    )
    st.caption("En verde, la mejor cuota de cada resultado.")

# --- Pestaña 2: margen medio por casa ---
with tab2:
    odds["Margen %"] = (1 / odds["1"] + 1 / odds["X"] + 1 / odds["2"] - 1) * 100
    margenes = (
        odds.groupby("Casa")
        .agg(margen=("Margen %", "mean"), partidos=("Partido", "count"))
        .rename(columns={"margen": "Margen medio %", "partidos": "Partidos"})
        .sort_values("Margen medio %")
        .round(2)
    )
    st.write(
        "El margen es lo que se queda la casa en cada partido: "
        "**cuanto más bajo, mejores cuotas para el usuario**."
    )
    st.bar_chart(margenes["Margen medio %"])
    st.dataframe(margenes)
    st.caption(
        "Es una foto del momento actual. Los exchanges (como Betfair o Matchbook) "
        "cobran una comisión aparte que aquí no se refleja."
    )

# ---------- Pie ----------
st.divider()
st.caption(
    "Solo mayores de 18 años. El juego puede crear adicción. Juega con responsabilidad. "
    "Esta web ofrece información y comparación de cuotas; no garantiza ganancias."
)
