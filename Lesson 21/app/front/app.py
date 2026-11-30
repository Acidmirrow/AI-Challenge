"""Отдельный фронт урока 21."""

from __future__ import annotations

import streamlit as st

import lesson21_page

st.set_page_config(
    page_title="AI Challenge · Индексация документов",
    page_icon="🗂️",
    layout="wide",
    initial_sidebar_state="collapsed",
)
lesson21_page.render()
