"""Отдельный фронт урока 28."""

from __future__ import annotations

import streamlit as st

import lesson28_page

st.set_page_config(
    page_title="AI Challenge · Локальная LLM + RAG",
    page_icon="🔎",
    layout="wide",
    initial_sidebar_state="collapsed",
)
lesson28_page.render()
