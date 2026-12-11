"""Отдельный фронт урока 30."""

from __future__ import annotations

import streamlit as st

import lesson30_page

st.set_page_config(
    page_title="AI Challenge · Гибрид локально и облако",
    page_icon="🔀",
    layout="wide",
    initial_sidebar_state="collapsed",
)
lesson30_page.render()
