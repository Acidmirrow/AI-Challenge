"""Отдельный фронт урока 24."""

from __future__ import annotations

import streamlit as st

import lesson24_page

st.set_page_config(
    page_title="AI Challenge · Цитаты и анти-галлюцинации",
    page_icon="📚",
    layout="wide",
    initial_sidebar_state="collapsed",
)
lesson24_page.render()
