"""Отдельный фронт урока 23."""

from __future__ import annotations

import streamlit as st

import lesson23_page

st.set_page_config(
    page_title="AI Challenge · Реранкинг и фильтрация",
    page_icon="🧹",
    layout="wide",
    initial_sidebar_state="collapsed",
)
lesson23_page.render()
