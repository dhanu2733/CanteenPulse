"""CanteenPulse — dashboard theme re-export.

All tokens, CSS and layout helpers live in ``admin_dashboard.components.ui`` so
the app never drifts between two copies.
"""

from __future__ import annotations

from admin_dashboard.components.ui import (
    CROWD_COLORS,
    DISPLAY_FONT,
    GLOBAL_CSS,
    HEADING_FONT,
    PALETTE,
    TEXT_FONT,
    TOKENS,
    alert_list,
    apply_theme,
    base_figure,
    cell,
    chip,
    dataframe,
    demo_banner,
    download_json,
    empty_state,
    freshness,
    hero,
    metric_row,
    page_title,
    status_strip,
    timestamp,
    tray,
    wait_scale,
)

__all__ = [
    "CROWD_COLORS",
    "DISPLAY_FONT",
    "GLOBAL_CSS",
    "HEADING_FONT",
    "PALETTE",
    "TEXT_FONT",
    "TOKENS",
    "alert_list",
    "apply_theme",
    "base_figure",
    "cell",
    "chip",
    "dataframe",
    "demo_banner",
    "download_json",
    "empty_state",
    "freshness",
    "hero",
    "metric_row",
    "page_title",
    "status_strip",
    "timestamp",
    "tray",
    "wait_scale",
]
