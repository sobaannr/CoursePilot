"""CoursePilot. Run with: streamlit run app.py

Starts the CoursePilot web app (live images, transcript upload, ten recommender
engines) in the background and shows it full-screen inside Streamlit. The original
Streamlit screen is still available with: streamlit run app_classic.py
"""
import os
import socket
import threading
import time
import streamlit as st
import streamlit.components.v1 as components

HOST = os.environ.get("COURSEPILOT_BIND", "127.0.0.1")
PORT = int(os.environ.get("COURSEPILOT_PORT", "8600"))

st.set_page_config(page_title="CoursePilot", page_icon="🧭", layout="wide", initial_sidebar_state="collapsed")


def _is_up():
    try:
        with socket.create_connection(("127.0.0.1", PORT), timeout=0.3):
            return True
    except OSError:
        return False


@st.cache_resource(show_spinner=False)
def start_web_app():
    """Start the FastAPI app once per Streamlit process (reuse it if already running)."""
    if _is_up():
        return "reused"
    import uvicorn
    from coursepilot.webapp import app
    server = uvicorn.Server(uvicorn.Config(app, host=HOST, port=PORT, log_level="warning"))
    threading.Thread(target=server.run, name="coursepilot-web", daemon=True).start()
    for _ in range(240):  # the recommender models take a few seconds to build
        if _is_up():
            return "started"
        time.sleep(0.25)
    raise RuntimeError(f"CoursePilot did not start on port {PORT}.")


st.markdown("""<style>
header[data-testid="stHeader"], [data-testid="stToolbar"], [data-testid="stDecoration"], #MainMenu, footer {display:none !important}
.block-container, [data-testid="stMainBlockContainer"] {padding:0 !important; max-width:100% !important}
[data-testid="stMain"], [data-testid="stAppViewContainer"] {overflow:hidden}
[data-testid="stVerticalBlock"] {gap:0 !important}
iframe {height:100vh !important; width:100% !important; border:0; display:block}
</style>""", unsafe_allow_html=True)

try:
    with st.spinner("Starting CoursePilot…"):
        start_web_app()
except Exception as exc:  # port taken by something else, missing files, etc.
    st.error(f"CoursePilot could not start: {exc}")
    st.stop()

# Use the same hostname the Streamlit page was opened with (localhost or 127.0.0.1),
# so the browser treats the embedded app as the same site.
components.html(f"""<style>html,body{{margin:0;height:100%;overflow:hidden}}iframe{{border:0;width:100%;height:100vh;display:block}}</style>
<div id="cp"></div>
<script>
  let host = "127.0.0.1", proto = "http:";
  try {{ host = window.parent.location.hostname || host; proto = window.parent.location.protocol || proto; }} catch (e) {{}}
  const f = document.createElement("iframe");
  f.src = proto + "//" + host + ":{PORT}/";
  f.title = "CoursePilot";
  f.allow = "clipboard-write";
  document.getElementById("cp").appendChild(f);
</script>""", height=900)
