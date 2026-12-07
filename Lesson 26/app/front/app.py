"""Отдельный фронт урока 26."""

from __future__ import annotations

import streamlit as st

import lesson26_page

st.set_page_config(
    page_title="AI Challenge · Local LLM",
    page_icon="🧪",
    layout="wide",
    initial_sidebar_state="collapsed",
)
lesson26_page.render()
