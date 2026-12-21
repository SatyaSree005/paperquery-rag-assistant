import streamlit as st
from utils.api import upload_pdfs_api


def render_uploader():
    st.sidebar.header("Upload Research Papers (.PDFs)")
    uploaded_files=st.sidebar.file_uploader("Upload multiple PDFs",type="pdf",accept_multiple_files=True)
    if st.sidebar.button("Upload DB") and uploaded_files:
        response=upload_pdfs_api(uploaded_files)
        if response.status_code==200:
            result=response.json()
            for name in result["indexed"]:
                st.sidebar.success(f"Uploaded: {name}")
            for item in result["rejected"]:
                st.sidebar.warning(f"Not added: {item['file']}. {item['reason']}")
        else:
            st.sidebar.error(f"Error:{response.text}")