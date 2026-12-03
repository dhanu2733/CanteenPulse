"""Shared dashboard UI: design tokens, tray layout, status strip, chart defaults.

Design language: a steel serving counter. Two materials only — brushed steel for
surfaces and dividers, white enamel for compartments. The interface is achromatic
except where data is signalling, so colour always means something:

    quiet   green    low crowd, healthy
    steady  amber    moderate crowd, watch
    packed  red      high crowd, stale data, errors

Structure carries hierarchy, not decoration: compartments share 1px steel rules
the way a tray's divisions are the tray itself.
"""

from __future__ import annotations

import html
import json
import re
from typing import Any, Iterable

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

# --------------------------------------------------------------------------- #
# tokens
# --------------------------------------------------------------------------- #
TOKENS = {
    "counter": "#EEF0EC",   # page surface: wiped steel
    "plate": "#FFFFFF",     # compartment fill: white enamel
    "rule": "#C3C9C2",      # tray edges, dividers, axes
    "ink": "#191E1B",
    "ink_soft": "#5A6459",
    "quiet": "#2C7A57",     # 5.2:1 on white — low crowd, healthy
    "steady": "#B07419",    # 3.9:1 — moderate crowd, watch
    "steady_ink": "#8A5A12",  # text-safe amber on steady
    "packed": "#B23A2B",    # 6.0:1 — high crowd, stale data, errors
    "alert": "#F2F4F0",
    "success": "#EAF4EE",
    "warning": "#FBF3E6",
}

PALETTE = {
    "primary": TOKENS["ink"],
    "green": TOKENS["quiet"],
    "amber": TOKENS["steady_ink"],
    "red": TOKENS["packed"],
    "slate": TOKENS["ink_soft"],
    "violet": "#5F7063",
}

CROWD_COLORS = {
    "low": TOKENS["quiet"],
    "moderate": TOKENS["steady"],
    "high": TOKENS["packed"],
}

DISPLAY_FONT = "'Archivo', 'Segoe UI', system-ui, sans-serif"
TEXT_FONT = "'Source Sans 3', 'Segoe UI', system-ui, sans-serif"
HEADING_FONT = "'Archivo', 'Segoe UI', system-ui, sans-serif; font-stretch:120%"

GLOBAL_CSS = """
@import url('https://fonts.googleapis.com/css2?family=Archivo:wdth,wght@62..125,400..800&family=Source+Sans+3:wght@400;600&display=swap');

:root {
  --counter:#EEF0EC; --plate:#FFFFFF; --rule:#C3C9C2;
  --ink:#191E1B; --ink-soft:#5A6459;
  --quiet:#2C7A57; --steady:#B07419; --steady-ink:#8A5A12; --packed:#B23A2B;
  --alert:#F2F4F0; --success:#EAF4EE; --warning:#FBF3E6;
}

html, body, .stApp { background: var(--counter); color: var(--ink); }
.stApp { font-family: 'Source Sans 3','Segoe UI',system-ui,sans-serif; color: var(--ink); }
.block-container { padding-top: 1.5rem; padding-bottom: 3rem; max-width: 1380px; }

h1,h2,h3,h4 {
  font-family:'Archivo','Segoe UI',system-ui,sans-serif;
  font-stretch:115%;
  letter-spacing:-.01em;
  color:var(--ink);
  font-weight:700;
}
h2 { font-size:1.3rem; }
h3 { font-size:1.02rem; font-weight:600; margin:1.3rem 0 .5rem; }

/* ---- header: a status plate, not a hero banner ---- */
.cp-head { border-bottom:2px solid var(--ink); padding:0 0 12px; margin:0 0 8px; }
.cp-head h1 { font-size:clamp(1.45rem, 2.2vw, 1.95rem); font-weight:700; margin:0; font-stretch:120%; color:var(--ink); }
.cp-head p { margin:6px 0 0; color:var(--ink-soft); font-size:.95rem; max-width:72ch; line-height:1.45; }

/* ---- status strip ---- */
.cp-strip {
  display:flex; flex-wrap:wrap; align-items:center; gap:6px 0;
  border-bottom:1px solid var(--rule); padding:8px 0 10px; margin:0 0 18px; font-size:.86rem;
}
.cp-strip > span { padding:0 14px; color:var(--ink-soft); }
.cp-strip > span:first-child { padding-left:0; }
.cp-strip > span + span { border-left:1px solid var(--rule); }
.cp-brand { font-family:'Archivo','Segoe UI',sans-serif; font-stretch:120%; font-weight:700; color:var(--ink); }
.cp-dot { display:inline-block; width:8px; height:8px; margin-right:7px; vertical-align:1px; border-radius:50%; }

/* ---- tray: compartments sharing steel rules ---- */
.cp-tray {
  display:grid; grid-template-columns:repeat(12, minmax(0, 1fr)); gap:1px;
  background:var(--rule); border:1px solid var(--rule); margin:0 0 18px;
}
.cp-cell { background:var(--plate); padding:16px 18px; min-height:98px; min-width:0; }
.cp-label { font-size:.82rem; font-weight:600; color:var(--ink-soft); line-height:1.3; margin:0 0 8px; }
.cp-value { display:flex; align-items:baseline; gap:6px; flex-wrap:wrap; }
.cp-num {
  font-family:'Archivo','Segoe UI',sans-serif; font-stretch:118%;
  font-weight:700; font-size:clamp(1.45rem, 2.1vw, 2.25rem); line-height:1.12;
  letter-spacing:-.02em; font-variant-numeric:tabular-nums;
  white-space:nowrap; max-width:100%; overflow:hidden; text-overflow:ellipsis;
}
.cp-unit { font-size:.92rem; color:var(--ink-soft); font-weight:400; }
.cp-note { font-size:.78rem; color:var(--ink-soft); margin:8px 0 0; line-height:1.38; overflow-wrap:anywhere; }
.cp-cell--decision .cp-num { font-size:clamp(2.1rem, 3.2vw, 3.3rem); line-height:1.05; }

@media (max-width: 1100px) {
  .cp-tray { grid-template-columns:repeat(6, minmax(0, 1fr)); }
  .cp-cell { grid-column: span 3 !important; }
  .cp-cell--decision { grid-column: span 6 !important; }
}
@media (max-width: 720px) {
  .cp-tray { grid-template-columns:minmax(0, 1fr); }
  .cp-cell, .cp-cell--decision { grid-column: span 1 !important; }
}

/* ---- wait scale ---- */
.cp-scale { margin:12px 0 2px; }
.cp-scale-track { position:relative; height:8px; background:#E4E7E2; border:1px solid var(--rule); }
.cp-scale-fill { position:absolute; inset:0 auto 0 0; }
.cp-scale-mark { position:absolute; top:-4px; width:2px; height:16px; background:var(--ink); }
.cp-scale-ends { display:flex; justify-content:space-between; font-size:.72rem; color:var(--ink-soft); margin-top:5px; }

/* ---- inline notices ---- */
.cp-notice {
  border-left:3px solid var(--rule); background:var(--plate);
  padding:10px 14px; margin:0 0 12px; font-size:.88rem; line-height:1.45; color:var(--ink);
}
.cp-notice b { font-weight:600; }
.cp-notice code { background:#EEF0EC; padding:1px 5px; font-size:.82rem; color:var(--ink); }
.cp-notice--demo { border-color:var(--steady); background:var(--warning); }
.cp-notice--packed { border-color:var(--packed); background:#FCECEB; }
.cp-notice--quiet { border-color:var(--quiet); background:var(--success); }
.cp-notice .cp-dot { vertical-align:middle; }

/* ---- Streamlit widget chrome ---- */
.stButton > button, .stDownloadButton > button, .stFormSubmitButton > button {
  border-radius:0; font-family:'Source Sans 3',sans-serif; font-weight:600;
  box-shadow:none; transition:background-color .15s ease, border-color .15s ease;
}
button[kind="primary"], [data-testid="stBaseButton-primary"] {
  border:1px solid var(--ink) !important;
  background:var(--ink) !important;
  color:#FFFFFF !important;
}
button[kind="primary"]:hover, [data-testid="stBaseButton-primary"]:hover {
  background:#2E3631 !important;
  border-color:#2E3631 !important;
  color:#FFFFFF !important;
}
button[kind="secondary"], [data-testid="stBaseButton-secondary"], .stDownloadButton > button {
  border:1px solid var(--rule) !important;
  background:var(--plate) !important;
  color:var(--ink) !important;
}
button[kind="secondary"]:hover, [data-testid="stBaseButton-secondary"]:hover, .stDownloadButton > button:hover {
  border-color:var(--ink) !important;
  background:#F5F7F4 !important;
  color:var(--ink) !important;
}
.stButton > button:focus-visible, .stFormSubmitButton > button:focus-visible, .stDownloadButton > button:focus-visible {
  outline:2px solid var(--steady-ink); outline-offset:2px;
}

.stTextInput input, .stNumberInput input, .stDateInput input, .stTimeInput input,
[data-baseweb="select"] > div, .stTextArea textarea {
  border-radius:0 !important;
  border-color:var(--rule) !important;
  background:var(--plate) !important;
  color:var(--ink) !important;
}
[data-testid="stForm"] {
  border:1px solid var(--rule); border-radius:0; padding:18px; background:var(--plate);
}
[data-testid="stSidebar"] {
  background:var(--plate); border-right:1px solid var(--rule);
}
[data-testid="stSidebar"] .stRadio label { font-size:.93rem; color:var(--ink); }
[data-testid="stDataFrame"], [data-testid="stTable"] {
  border:1px solid var(--rule); background:var(--plate);
}
div[data-testid="stMetric"] {
  background:var(--plate); border:1px solid var(--rule); border-radius:0; padding:14px 16px;
}
div[data-testid="stMetricLabel"] p { font-size:.82rem; color:var(--ink-soft); }
div[data-testid="stMetricValue"] { font-family:'Archivo',sans-serif; font-stretch:115%; color:var(--ink); }

.stTabs [data-baseweb="tab-list"] { gap:4px; border-bottom:1px solid var(--rule); }
.stTabs [data-baseweb="tab"] {
  border-radius:0; font-weight:600; color:var(--ink-soft); padding:8px 14px; margin:0;
}
.stTabs [aria-selected="true"] { color:var(--ink); border-bottom:2px solid var(--ink); }

.stAlert { border-radius:0 !important; }
[data-testid="stExpander"] {
  border:1px solid var(--rule); border-radius:0; background:var(--plate);
}
.stSlider [data-baseweb="slider"] div[role="slider"] { border-radius:0; }
div[data-testid="stSidebarNav"] { display:none; }
.cp-chip {
  display:inline-block; padding:2px 9px; font-size:.76rem; font-weight:600;
  border:1px solid currentColor;
}
"""


# --------------------------------------------------------------------------- #
# theme
# --------------------------------------------------------------------------- #
def apply_theme() -> None:
    """Inject global CSS via st.html so Markdown never alters or leaks CSS text."""
    st.html(f"<style>{GLOBAL_CSS}</style>")


def _esc(value: Any) -> str:
    return html.escape("" if value is None else str(value))


def timestamp(value: Any) -> str:
    """Render an ISO timestamp compactly instead of dumping raw microseconds."""
    if not value:
        return "—"
    text = str(value).replace("Z", "").replace("T", " ").split(".")[0]
    return f"{text} UTC"


# --------------------------------------------------------------------------- #
# header and status
# --------------------------------------------------------------------------- #
def hero(title: str, subtitle: str = "") -> None:
    """Page header: a ruled plate carrying the canteen name and its state."""
    st.html(
        f'<div class="cp-head"><h1>{_esc(title)}</h1>'
        f'{f"<p>{_esc(subtitle)}</p>" if subtitle else ""}</div>'
    )


def page_title(title: str, subtitle: str = "") -> None:
    hero(title, subtitle)


def status_strip(*items: tuple[str, str | None]) -> None:
    """One line of always-visible state: brand, open/closed, data age, mode."""
    parts = []
    for index, item in enumerate(items):
        text, colour = item
        classes = "cp-brand" if index == 0 else ""
        dot = f'<i class="cp-dot" style="background:{colour}"></i>' if colour else ""
        parts.append(f'<span class="{classes}">{dot}{_esc(text)}</span>')
    st.html(f'<div class="cp-strip">{"".join(parts)}</div>')


def chip(text: str, color: str = TOKENS["ink_soft"]) -> str:
    return f'<span class="cp-chip" style="color:{color}">{_esc(text)}</span>'


# --------------------------------------------------------------------------- #
# tray compartments
# --------------------------------------------------------------------------- #
_NUMBER = re.compile(r"^(\d[\d,]*(?:\.\d+)?)\s*(.*)$")


def _split_value(value: Any) -> tuple[str, str]:
    """Split '2.6 min' into ('2.6', 'min') so the figure and its unit set distinctly."""
    text = "—" if value is None else str(value).strip()
    match = _NUMBER.match(text)
    if match:
        return match.group(1), match.group(2)
    return text, ""


def cell(
    label: str,
    value: Any,
    note: str | None = None,
    span: int = 3,
    accent: str | None = None,
    decision: bool = False,
    extra_html: str | None = None,
) -> str:
    """Build one compartment. Returned so callers can compose uneven trays."""
    number, unit = _split_value(value)
    styles = []
    if accent:
        styles.append(f"color:{accent}")
    if not unit:
        styles.append(f"font-size:{'1.08rem' if len(number) > 13 else '1.45rem'}")
    style_attr = f' style="{";".join(styles)}"' if styles else ""
    classes = "cp-cell cp-cell--decision" if decision else "cp-cell"
    note_html = f'<div class="cp-note">{_esc(note)}</div>' if note else ""
    return (
        f'<div class="{classes}" style="grid-column: span {span}">'
        f'<div class="cp-label">{_esc(label)}</div>'
        f'<div class="cp-value"><span class="cp-num"{style_attr}>{_esc(number)}</span>'
        f'{f"<span class=\"cp-unit\">{_esc(unit)}</span>" if unit else ""}</div>'
        f"{extra_html or ''}{note_html}</div>"
    )


def tray(*cells: str) -> None:
    """Render compartments as a single ruled grid."""
    st.html(f'<div class="cp-tray">{"".join(cells)}</div>')


def metric_row(items: Iterable[tuple[str, Any, str | None]]) -> None:
    """Backwards-compatible metric row, rendered as a balanced tray (max 4 per row)."""
    items = list(items)
    if not items:
        return
    per_row = min(len(items), 4)
    span = max(12 // per_row, 3)
    tray(*(cell(label, value, note=note, span=span) for label, value, note in items))


def wait_scale(minutes: float | None, maximum: float = 20.0, colour: str | None = None) -> str:
    """A horizontal scale with a marker, so a wait figure is read, not admired."""
    value = 0.0 if minutes is None else float(minutes)
    percent = max(0.0, min(100.0, value / maximum * 100.0))
    fill = colour or (TOKENS["quiet"] if value < 5 else TOKENS["steady"] if value < 10 else TOKENS["packed"])
    return (
        '<div class="cp-scale">'
        '<div class="cp-scale-track">'
        f'<div class="cp-scale-fill" style="width:{percent:.1f}%;background:{fill};opacity:.55"></div>'
        f'<div class="cp-scale-mark" style="left:calc({percent:.1f}% - 1px)"></div>'
        "</div>"
        f'<div class="cp-scale-ends"><span>0 min</span><span>{int(maximum)} min</span></div>'
        "</div>"
    )


# --------------------------------------------------------------------------- #
# notices
# --------------------------------------------------------------------------- #
def _notice_html(html_body: str, tone: str = "") -> None:
    st.html(f'<div class="cp-notice {tone}">{html_body}</div>')


def demo_banner(data_source: dict[str, Any] | None) -> None:
    if not data_source:
        return
    demo_rows = data_source.get("demo_rows", 0)
    real_rows = data_source.get("real_rows", 0)
    if demo_rows:
        _notice_html(
            f"<b>Demo data loaded.</b> {demo_rows:,} synthetic rows and {real_rows:,} real rows. "
            "Synthetic rows are flagged <code>is_demo=true</code> and are never mixed silently.",
            "cp-notice--demo",
        )


def alert_list(alerts: list[dict[str, Any]]) -> None:
    if not alerts:
        _notice_html("No operational alerts.", "cp-notice--quiet")
        return
    colours = {"warning": TOKENS["steady_ink"], "error": TOKENS["packed"], "info": TOKENS["ink_soft"]}
    for alert in alerts:
        level = alert.get("level", "info")
        colour = colours.get(level, TOKENS["ink_soft"])
        _notice_html(
            f'<span style="color:{colour};font-weight:600">{_esc(level.title())}</span> · '
            f"{_esc(alert.get('message', ''))}"
        )


def empty_state(message: str) -> None:
    st.html(f'<div class="cp-notice" style="color:{TOKENS["ink_soft"]}">{_esc(message)}</div>')


def freshness(status: dict[str, Any]) -> None:
    observation = status.get("observation")
    if not observation:
        _notice_html("No queue observation recorded yet — students see no live estimate.")
        return
    age = status.get("age_minutes")
    if status.get("is_stale"):
        _notice_html(
            f"<b>Data is stale.</b> Last observation {age:.0f} min ago "
            f"(threshold {status.get('stale_after_minutes')} min).",
            "cp-notice--packed",
        )
    else:
        _notice_html(
            f"Observation {age:.0f} min old. Source: {_esc(observation.get('source'))}, entered by staff.",
            "cp-notice--quiet",
        )


# --------------------------------------------------------------------------- #
# charts
# --------------------------------------------------------------------------- #
def base_figure(title: str = "", height: int = 320) -> go.Figure:
    """Plotly defaults matching the counter palette: steel axes, no chartjunk."""
    figure = go.Figure()
    figure.update_layout(
        height=height,
        template=None,
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        margin=dict(l=48, r=16, t=50 if title else 16, b=44),
        font=dict(family=TEXT_FONT, size=12, color=TOKENS["ink_soft"]),
        title=(
            dict(text=title, font=dict(family=DISPLAY_FONT, size=13, color=TOKENS["ink"]), x=0, xanchor="left")
            if title
            else None
        ),
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=1.02,
            x=1,
            xanchor="right",
            bgcolor="rgba(0,0,0,0)",
        ),
        hoverlabel=dict(
            bgcolor=TOKENS["plate"],
            bordercolor=TOKENS["rule"],
            font=dict(color=TOKENS["ink"], family=TEXT_FONT),
        ),
        xaxis=dict(
            showgrid=False,
            zeroline=False,
            linecolor=TOKENS["rule"],
            ticks="outside",
            tickcolor=TOKENS["rule"],
            ticklen=4,
            automargin=True,
        ),
        yaxis=dict(
            showgrid=True,
            gridcolor="rgba(195,201,194,.55)",
            zeroline=False,
            linecolor=TOKENS["rule"],
            ticks="",
            automargin=True,
        ),
    )
    return figure


def dataframe(rows: Any, **kwargs: Any) -> None:
    frame = rows if isinstance(rows, pd.DataFrame) else pd.DataFrame(rows)
    if frame.empty:
        empty_state("No rows to display for this selection.")
        return
    st.dataframe(frame, width="stretch", hide_index=True, **kwargs)


def download_json(label: str, payload: Any, filename: str) -> None:
    st.download_button(
        label,
        data=json.dumps(payload, indent=2, default=str),
        file_name=filename,
        mime="application/json",
        width="stretch",
    )
