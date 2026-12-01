"""Отдельный фронт урока 22."""

from __future__ import annotations

import streamlit as st

import lesson22_page

st.set_page_config(
    page_title="AI Challenge · Первый RAG-запрос",
    page_icon="🔎",
    layout="wide",
    initial_sidebar_state="collapsed",
)
lesson22_page.render()
