# `analytics_viz` — Data Visualization & Analytics Package (Team C)

Pure-Python, Tkinter-free, Streamlit-state-free visualization and KPI package consuming real outputs from:
- **Levels 1–3 (SimPy):** `simulation/engine.py`, `analysis/metrics.py`, `integration/export_results.py`.
- **Level 4 (X-Junction):** `visualization/level4_network.py`, `visualization/level4_export.py` (`level4.v1`).

## Streamlit Integration Example (Team B)

```python
import streamlit as st
from analytics_viz import charts, kpis, level4_charts

# 1. KPI Cards (Levels 1-3 or Level 4)
cards = kpis.build_level4_kpi_cards(sim4.summary_metrics(time_min), scope="so_far")
cols = st.columns(len(cards))
for col, card in zip(cols, cards):
    col.metric(card.label, card.value_display, delta=card.delta_display)

# 2. Charts (always check res.available before calling st.pyplot)
res = level4_charts.plot_level4_headways(sim4_headways)
if res.available and res.figure is not None:
    st.pyplot(res.figure)
else:
    st.info(res.unavailable_reason or "Data unavailable.")
```
