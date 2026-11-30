"""ShopImpact navigation."""
from __future__ import annotations

from datetime import date, timedelta
from functools import lru_cache
from html import escape
from pathlib import Path
from uuid import uuid4
import streamlit as st
from .catalog import DEMO_ITEMS
from .logic import _new_purchase


def _request_scroll(section: str | None = None) -> None:
    """Move to a destination only in response to an explicit action."""
    st.session_state["_scroll_request"] = section


def _navigate_to(view: str, section: str | None = None) -> None:
    st.session_state.view = view
    _request_scroll(section)


def _browse_category(category: str) -> None:
    st.session_state.match_category = category
    st.session_state.match_budget = 800.0
    st.session_state.catalog_category_filter = category
    st.session_state.catalog_search = ""
    _navigate_to("Discover", "smart-matches")


@lru_cache(maxsize=1)
def _scroll_script() -> str:
    return Path(__file__).with_name("assets").joinpath("scroll.js").read_text(encoding="utf-8")


def _render_scroll_request(page_key: str) -> None:
    if "_scroll_request" not in st.session_state:
        return
    section = st.session_state.pop("_scroll_request")
    st.html(
        f'<span id="si-scroll-request" hidden data-request="{uuid4().hex}" '
        f'data-page="{escape(page_key, quote=True)}" data-section="{escape(section or "", quote=True)}" '
        f'data-reduce="{int(st.session_state.get("reduce_motion", False))}"></span>'
        f'<script>{_scroll_script()}</script>',
        unsafe_allow_javascript=True,
    )


def _load_demo_data() -> None:
    today = date.today()
    purchases = []
    for index, (product, category, brand, price, savings) in enumerate(DEMO_ITEMS):
        # Spread the demo ledger across the current and previous reporting periods.
        purchased_on = today - timedelta(days=index if index < 7 else 35 + index)
        baseline = _new_purchase(product, category, brand, price, purchased_on)
        factor = 0.7 if savings else 1.0
        purchases.append(_new_purchase(product, category, brand, price, purchased_on,
                                      co2_override=round(baseline["co2"] * factor, 2)))
    st.session_state.purchases = purchases
    st.session_state.last_added_id = purchases[5]["id"]
