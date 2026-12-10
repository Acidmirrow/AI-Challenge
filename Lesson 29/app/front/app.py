"""Отдельный фронт урока 29."""

from __future__ import annotations

import streamlit as st

import lesson29_page

st.set_page_config(
    page_title="AI Challenge · Оптимизация локальной LLM",
    page_icon="⚙️",
    layout="wide",
    initial_sidebar_state="collapsed",
)
lesson29_page.render()
