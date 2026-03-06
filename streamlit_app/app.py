"""AIOps Chat — Streamlit UI."""

import os
import uuid

import httpx
import streamlit as st

API_URL = os.environ.get("API_URL", "http://api:8000")

st.set_page_config(page_title="AIOps Chat", layout="centered")

# Session defaults
if "token" not in st.session_state:
    st.session_state.token = None
if "session_id" not in st.session_state:
    st.session_state.session_id = str(uuid.uuid4())
if "messages" not in st.session_state:
    st.session_state.messages = []


def _headers():
    return {"Authorization": f"Bearer {st.session_state.token}"}


def _post(path, **kwargs):
    return httpx.post(f"{API_URL}{path}", headers=_headers(), timeout=120, **kwargs)


def _get(path, **kwargs):
    return httpx.get(f"{API_URL}{path}", headers=_headers(), timeout=15, **kwargs)


# ── Login ──────────────────────────────────────────────────────────────────
if not st.session_state.token:
    st.title("AIOps Chat")
    with st.form("login"):
        user = st.text_input("Username")
        pw = st.text_input("Password", type="password")
        if st.form_submit_button("Sign in"):
            try:
                r = httpx.post(
                    f"{API_URL}/auth/token",
                    json={"username": user, "password": pw},
                    timeout=10,
                )
                if r.status_code == 200:
                    st.session_state.token = r.json()["access_token"]
                    st.rerun()
                else:
                    st.error("Invalid credentials.")
            except httpx.ConnectError:
                st.error("Cannot reach API server.")
    st.stop()


# ── Sidebar ────────────────────────────────────────────────────────────────
with st.sidebar:
    st.header("Build Context")

    # Fetch ingested builds from PostgreSQL
    try:
        resp = _get("/api/v1/builds/ingested", params={"limit": 100})
        builds = resp.json() if resp.status_code == 200 else []
    except Exception:
        builds = []

    if builds:
        options = {
            f"{b['job_name']} #{b['build_number']}  "
            f"[{b.get('total_chunks', 0)} chunks]": (b["job_name"], b["build_number"], b.get("total_chunks", 0))
            for b in builds
        }
        selected_label = st.selectbox("Select ingested build", list(options.keys()))
        job_name, build_number, chunk_count = options[selected_label]

        if chunk_count == 0:
            st.warning("No log chunks for this build. Collect it first.")
        else:
            st.success(f"{chunk_count} log chunks available")
    else:
        st.info("No processed builds yet.")
        job_name = st.text_input("Job name", value="demo-failure-maven")
        build_number = int(st.number_input("Build number", min_value=1, value=1, step=1))
        chunk_count = 0

    # Collect button
    with st.expander("Collect a build"):
        c_job = st.text_input("Job name", key="c_job", value="demo-failure-maven")
        c_build = st.number_input("Build number", key="c_build", min_value=1, value=1, step=1)
        if st.button("Collect & Process"):
            with st.spinner("Queuing log collection..."):
                r = _post(f"/api/v1/builds/{c_job}/{int(c_build)}/collect")
            if r.status_code == 200:
                st.success("Queued. Wait ~15s then refresh.")
            else:
                st.error(r.text)

    st.divider()
    if st.button("New chat"):
        st.session_state.messages = []
        st.session_state.session_id = str(uuid.uuid4())
        st.rerun()
    if st.button("Logout"):
        st.session_state.token = None
        st.rerun()


# ── Chat UI ────────────────────────────────────────────────────────────────
st.title("AIOps Chat")

if chunk_count == 0 and not st.session_state.messages:
    st.warning(
        "No log chunks are loaded for the selected build. "
        "Use **Collect a build** in the sidebar to ingest logs first, "
        "then refresh this page."
    )

for msg in st.session_state.messages:
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"])

if prompt := st.chat_input("Ask about a build failure ..."):
    st.session_state.messages.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)

    with st.chat_message("assistant"):
        with st.spinner("Thinking ..."):
            try:
                resp = _post(
                    "/api/v1/chat/",
                    json={
                        "message": prompt,
                        "session_id": st.session_state.session_id,
                        "job_name": job_name,
                        "build_number": int(build_number),
                    },
                )
                if resp.status_code == 200:
                    answer = resp.json().get("response", "")
                    st.markdown(answer)
                    st.session_state.messages.append(
                        {"role": "assistant", "content": answer}
                    )
                else:
                    st.error(f"Error: {resp.text}")
            except httpx.ConnectError:
                st.error("Cannot reach API server.")
