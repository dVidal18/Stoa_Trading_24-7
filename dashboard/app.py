"""
dashboard/app.py — Monitor en tiempo real del STOA Global Trading Agent
Ejecutar: python3 -m streamlit run dashboard/app.py --server.headless true
"""
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

# Rutas
ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))
AUDIT_LOG  = ROOT / "logs" / "trading_audit.jsonl"
AGENT_LOG  = ROOT / "logs" / "agent.log"
AGENT_PID  = ROOT / "logs" / "agent.pid"

# ── Helpers ────────────────────────────────────────────────────────────────────
def load_audit() -> pd.DataFrame:
    if not AUDIT_LOG.exists():
        return pd.DataFrame()
    rows = []
    with open(AUDIT_LOG) as f:
        for line in f:
            try:
                rows.append(json.loads(line))
            except Exception:
                pass
    if not rows:
        return pd.DataFrame()
    df = pd.DataFrame(rows)
    df["timestamp"] = pd.to_datetime(df["timestamp"])
    return df.sort_values("timestamp", ascending=False)


def agent_is_running() -> bool:
    """Detecta si el agente está corriendo por nombre de proceso (más robusto que PID file)."""
    import subprocess
    try:
        result = subprocess.run(
            ["pgrep", "-f", "main_scheduler.py"],
            capture_output=True, text=True
        )
        return result.returncode == 0
    except Exception:
        # Fallback: intentar con PID file
        if not AGENT_PID.exists():
            return False
        try:
            pid = int(AGENT_PID.read_text().strip())
            os.kill(pid, 0)
            return True
        except Exception:
            return False


def market_status() -> dict:
    from market_router import get_active_markets
    return get_active_markets()


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%H:%M:%S UTC")


# ── Layout ─────────────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="STOA Trading Agent",
    page_icon="🤖",
    layout="wide",
    initial_sidebar_state="collapsed",
)

st.title("🤖 STOA Global Trading Agent")
st.caption(f"Actualizado: {utc_now()} — se refresca cada 30 s")

# ── Estado del agente ──────────────────────────────────────────────────────────
col_status, col_usa, col_asia, col_eu, col_crypto, col_forex = st.columns(6)

running = agent_is_running()
col_status.metric(
    "Agente",
    "🟢 Corriendo" if running else "🔴 Detenido",
    delta=None,
)

try:
    markets = market_status()
    icons = {
        "usa":    "🇺🇸 USA",
        "asia":   "🌏 Asia",
        "europe": "🇪🇺 Europa",
        "crypto": "₿ Crypto",
        "forex":  "💱 Forex",
    }
    cols = [col_usa, col_asia, col_eu, col_crypto, col_forex]
    for col, (mkt, active) in zip(cols, markets.items()):
        col.metric(icons.get(mkt, mkt.upper()), "ABIERTO" if active else "cerrado")
except Exception:
    pass

st.divider()

# ── Cargar datos ───────────────────────────────────────────────────────────────
df = load_audit()

if df.empty:
    st.info("Esperando datos... El agente aún no ha registrado eventos.")
    st.stop()

# ── KPIs resumen ──────────────────────────────────────────────────────────────
decisions  = df[df["event_type"] == "DECISION"]
executed   = df[df["event_type"] == "ORDER_EXECUTED"]
blocked    = df[df["event_type"] == "ORDER_BLOCKED"]
cbs        = df[df["event_type"] == "CIRCUIT_BREAKER"]

k1, k2, k3, k4, k5 = st.columns(5)
k1.metric("Decisiones totales",  len(decisions))
k2.metric("Órdenes ejecutadas",  len(executed))
k3.metric("Órdenes bloqueadas",  len(blocked))
k4.metric("Circuit breakers",    len(cbs))

buy_count  = len(decisions[decisions.get("action", pd.Series()) == "BUY"]) if "action" in decisions.columns else 0
sell_count = len(decisions[decisions.get("action", pd.Series()) == "SELL"]) if "action" in decisions.columns else 0
hold_count = len(decisions[decisions.get("action", pd.Series()) == "HOLD"]) if "action" in decisions.columns else 0
k5.metric("BUY / SELL / HOLD", f"{buy_count} / {sell_count} / {hold_count}")

st.divider()

# ── Tabs ───────────────────────────────────────────────────────────────────────
tab1, tab2, tab3, tab4 = st.tabs(["📋 Decisiones", "✅ Órdenes", "📊 Gráficos", "📜 Log bruto"])

# Tab 1 — Decisiones
with tab1:
    if "action" in decisions.columns:
        show_dec = decisions[["timestamp", "market", "symbol", "action", "confidence", "price", "reason"]].copy()
        show_dec["timestamp"] = show_dec["timestamp"].dt.strftime("%m-%d %H:%M")
        show_dec["confidence"] = show_dec["confidence"].apply(lambda x: f"{float(x):.0%}" if pd.notna(x) else "")

        def color_action(val):
            colors = {"BUY": "background-color:#1a4a1a;color:#4ade80",
                      "SELL": "background-color:#4a1a1a;color:#f87171",
                      "HOLD": "background-color:#2a2a2a;color:#94a3b8"}
            return colors.get(val, "")

        st.dataframe(
            show_dec.style.map(color_action, subset=["action"]),
            width="stretch",
            height=400,
        )
    else:
        st.info("Sin decisiones aún.")

# Tab 2 — Órdenes ejecutadas
with tab2:
    if not executed.empty:
        cols_show = [c for c in ["timestamp", "market", "symbol", "action", "qty", "price", "value_usd", "order_id"] if c in executed.columns]
        show_exec = executed[cols_show].copy()
        show_exec["timestamp"] = show_exec["timestamp"].dt.strftime("%m-%d %H:%M:%S")
        if "value_usd" in show_exec.columns:
            show_exec["value_usd"] = show_exec["value_usd"].apply(lambda x: f"${float(x):,.2f}" if pd.notna(x) else "")
        st.dataframe(show_exec, width="stretch", height=400)
    else:
        st.info("Sin órdenes ejecutadas aún.")

# Tab 3 — Gráficos
with tab3:
    col_g1, col_g2 = st.columns(2)

    # Donut: distribución de acciones
    with col_g1:
        if "action" in decisions.columns and not decisions.empty:
            action_counts = decisions["action"].value_counts().reset_index()
            action_counts.columns = ["action", "count"]
            fig = px.pie(
                action_counts, names="action", values="count",
                title="Distribución BUY / SELL / HOLD",
                color="action",
                color_discrete_map={"BUY": "#4ade80", "SELL": "#f87171", "HOLD": "#94a3b8"},
                hole=0.4,
            )
            fig.update_layout(paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
            st.plotly_chart(fig, width="stretch")

    # Bar: eventos por mercado
    with col_g2:
        if "market" in decisions.columns and not decisions.empty:
            mkt_counts = decisions.groupby(["market", "action"]).size().reset_index(name="count")
            fig2 = px.bar(
                mkt_counts, x="market", y="count", color="action",
                title="Decisiones por mercado",
                color_discrete_map={"BUY": "#4ade80", "SELL": "#f87171", "HOLD": "#94a3b8"},
                barmode="group",
            )
            fig2.update_layout(paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
            st.plotly_chart(fig2, width="stretch")

    # Timeline de confianza
    if "confidence" in decisions.columns and not decisions.empty:
        timeline = decisions[["timestamp", "symbol", "action", "confidence", "market"]].dropna().copy()
        timeline["confidence"] = timeline["confidence"].astype(float)
        fig3 = px.scatter(
            timeline, x="timestamp", y="confidence",
            color="action", symbol="market",
            hover_data=["symbol"],
            title="Confianza de Haiku a lo largo del tiempo",
            color_discrete_map={"BUY": "#4ade80", "SELL": "#f87171", "HOLD": "#94a3b8"},
        )
        fig3.add_hline(y=0.65, line_dash="dash", line_color="orange", annotation_text="Mínimo 65%")
        fig3.update_layout(paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
        st.plotly_chart(fig3, width="stretch")

# Tab 4 — Log bruto del agente
with tab4:
    if AGENT_LOG.exists():
        lines = AGENT_LOG.read_text().splitlines()
        clean = [l for l in lines if "NotOpenSSL" not in l and "warnings.warn" not in l]
        st.code("\n".join(clean[-100:]), language="bash")
    else:
        st.info("Log del agente no encontrado.")

# ── Auto-refresh via meta tag HTML (no bloquea el renderizado) ─────────────────
st.divider()
st.caption("🔄 Refrescando automáticamente cada 30 segundos")
st.html('<meta http-equiv="refresh" content="30">')
