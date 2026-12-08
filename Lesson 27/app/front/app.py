"""Отдельный фронт урока 27."""

from __future__ import annotations

import streamlit as st

import lesson27_page

st.set_page_config(
    page_title="AI Challenge · Local LLM Integration",
    page_icon="🔌",
    layout="wide",
    initial_sidebar_state="collapsed",
)
lesson27_page.render()
