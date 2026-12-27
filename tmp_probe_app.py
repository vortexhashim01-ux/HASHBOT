"""Temporary probe page: bordered container, form, expander, tabs, table."""

import streamlit as st

st.set_page_config(layout="wide")
st.title("Probe")

with st.container(border=True):
    st.write("card body")
    st.button("inside card")

with st.form("probe_form"):
    st.text_input("field")
    st.form_submit_button("Save")

with st.expander("Expander"):
    st.write("expanded body")

st.tabs(["One", "Two"])
st.dataframe([{"Status": "green", "Name": "row"}], width="stretch", hide_index=True)
