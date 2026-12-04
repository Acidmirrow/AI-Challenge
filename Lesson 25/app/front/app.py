"""Отдельный фронт урока 25."""

from __future__ import annotations

import streamlit as st

import lesson25_page

st.set_page_config(
    page_title="AI Challenge · RAG-чат с памятью",
    page_icon="💬",
    layout="wide",
    initial_sidebar_state="collapsed",
)
lesson25_page.render()
