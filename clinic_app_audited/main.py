"""Responsive bilingual Streamlit UI for the University Clinic Chatbot."""
from __future__ import annotations
import logging
import sqlite3
import streamlit as st
from clinic_bot import config
from clinic_bot.chatbot import ClinicBot
from clinic_bot.data import connect, ensure_database, validate_schema
from clinic_bot.retrieval import FaqIndex, build_index

log = logging.getLogger(__name__)


def robot_svg(mood: str = "happy") -> str:
    """Inline SVG mascot: happy welcome, thinking, or calm safety response."""
    faces = {
        "happy": '<ellipse cx="103" cy="99" rx="9" ry="13" fill="#7cf2ff"/><ellipse cx="157" cy="99" rx="9" ry="13" fill="#7cf2ff"/><path d="M112 121q18 18 36 0" fill="none" stroke="#8ff4ff" stroke-width="6" stroke-linecap="round"/>',
        "thinking": '<ellipse cx="103" cy="99" rx="8" ry="11" fill="#7cf2ff"/><circle cx="157" cy="98" r="8" fill="#7cf2ff"/><path d="M117 125q13 -7 26 0" fill="none" stroke="#8ff4ff" stroke-width="5" stroke-linecap="round"/>',
        "calm": '<path d="M94 99h18m36 0h18" stroke="#7cf2ff" stroke-width="7" stroke-linecap="round"/><path d="M116 125h28" fill="none" stroke="#8ff4ff" stroke-width="5" stroke-linecap="round"/>',
    }
    face = faces.get(mood, faces["happy"])
    return ('<svg class="robot" viewBox="0 0 260 240" role="img" aria-label="Friendly clinic chatbot robot">'
      '<defs><linearGradient id="robotBody" x1="0" y1="0" x2="1" y2="1"><stop stop-color="#8edcff"/><stop offset="1" stop-color="#6475f5"/></linearGradient>'
      '<linearGradient id="robotFace" x1="0" y1="0" x2="0" y2="1"><stop stop-color="#263b9b"/><stop offset="1" stop-color="#171d69"/></linearGradient>'
      '<filter id="robotShadow" x="-30%" y="-30%" width="160%" height="170%"><feGaussianBlur stdDeviation="7"/></filter></defs>'
      '<ellipse cx="130" cy="218" rx="66" ry="10" fill="#4b49c8" opacity=".18" filter="url(#robotShadow)"/>'
      '<path d="M130 25V12" stroke="#7182f4" stroke-width="6" stroke-linecap="round"/><circle cx="130" cy="9" r="7" fill="#9ce8ff"/>'
      '<path d="M55 88C55 49 86 27 130 27s75 22 75 61v35c0 39-31 64-75 64s-75-25-75-64Z" fill="url(#robotBody)"/>'
      '<rect x="69" y="58" width="122" height="91" rx="34" fill="url(#robotFace)"/>' + face +
      '<circle cx="47" cy="105" r="12" fill="#7785f7"/><circle cx="213" cy="105" r="12" fill="#7785f7"/>'
      '<path d="M92 177l-12 22m88-22 12 22" stroke="#7887f5" stroke-width="13" stroke-linecap="round"/>'
      '<path d="M115 183v20m30-20v20" stroke="#8fe8ff" stroke-width="8" stroke-linecap="round"/><circle cx="130" cy="204" r="7" fill="#7cf2ff"/></svg>')


CSS = """<style>
@import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700;800&family=Cairo:wght@400;500;600;700;800&display=swap');
.stApp{background:radial-gradient(ellipse at 12% 0%,#f8eaff 0,transparent 38%),radial-gradient(ellipse at 95% 20%,#e1f5ff 0,transparent 38%),#f8f9ff;color:#20265f}
.block-container{max-width:980px;padding:1.3rem .9rem 5rem}header[data-testid="stHeader"]{background:transparent}#MainMenu,footer{visibility:hidden}
section[data-testid="stSidebar"]{background:linear-gradient(180deg,#f0eaff,#e8f6ff);border-right:1px solid #e7e8fb}
.brand{display:flex;align-items:center;gap:10px;font-weight:800;color:#20265f;font-size:1.05rem}.brand-mark{width:38px;height:38px;border-radius:13px;background:linear-gradient(140deg,#6e7af3,#9c8cf5);display:grid;place-items:center;color:white;font-size:20px}
.hero{background:linear-gradient(120deg,#f1eaff,#e7f5ff);border:1px solid white;border-radius:28px;padding:26px 30px;display:flex;align-items:center;justify-content:space-between;gap:20px;box-shadow:0 15px 40px #5969e91a;margin:12px 0 20px;overflow:hidden}.hero-copy{max-width:540px}.eyebrow{color:#6470df;font-size:.78rem;font-weight:800;letter-spacing:.12em}.hero h1{color:#252b70;font-size:clamp(1.8rem,4vw,2.65rem);line-height:1.12;margin:.45rem 0 .65rem;font-weight:800}.hero p{color:#6c719e;font-size:1rem;line-height:1.65;margin:0}.robot-wrap{width:205px;min-width:150px;display:flex;justify-content:center;filter:drop-shadow(0 12px 12px #5969e933);animation:floaty 4s ease-in-out infinite}.robot{width:100%;max-width:210px;height:auto}@keyframes floaty{0%,100%{transform:translateY(0)}50%{transform:translateY(-9px)}}
.pill{display:inline-block;background:#ffffffb8;border:1px solid white;border-radius:99px;padding:7px 12px;color:#626bba;font-size:.78rem;font-weight:700;margin-top:14px}.section-title{font-weight:800;color:#30366f;font-size:1.05rem;margin:20px 0 10px}.quick-card{background:white;border:1px solid #e7e8fb;border-radius:18px;padding:14px 15px;min-height:76px;box-shadow:0 5px 18px #414c9810}.quick-card b{color:#353b7a}.quick-card span{color:#8589ad;font-size:.82rem}
div[data-testid="stChatMessage"]{background:white;border:1px solid #e9eafd;border-radius:18px;padding:14px 16px;box-shadow:0 5px 18px #414c980b;margin-bottom:10px}div[data-testid="stChatInput"]{border-color:#dfe2fb;background:white;border-radius:18px}.stButton>button{border-radius:14px;border:1px solid #e2e4fb;background:white;color:#4c55b1;font-weight:700;min-height:43px}.stButton>button:hover{border-color:#8790f2;background:#f3f3ff;color:#303b9b}
.notice{background:#fff8e9;border:1px solid #f6e6bd;color:#806a3d;padding:12px 15px;border-radius:14px;font-size:.84rem;line-height:1.6;margin:12px 0}.mood-line{display:flex;align-items:center;gap:12px;background:#ffffffb8;border:1px solid #e9eafd;border-radius:16px;padding:8px 14px;margin:10px 0 14px;color:#646b9c;font-size:.9rem}.mood-line .robot{width:58px;max-width:58px}.footer-note{text-align:center;color:#999dbb;font-size:.75rem;padding:20px 0 4px}
@media(max-width:640px){.block-container{padding:.65rem .85rem 5rem}.hero{padding:20px 16px;border-radius:22px;gap:4px}.robot-wrap{width:112px;min-width:100px}.hero h1{font-size:1.55rem}.hero p{font-size:.86rem}.eyebrow{font-size:.65rem}.quick-card{min-height:72px;padding:11px}div[data-testid="stChatMessage"]{padding:11px 12px}}@media(prefers-reduced-motion:reduce){.robot-wrap{animation:none}}
</style>"""
NOTE = "مساعد لمعلومات العيادة الجامعية فقط؛ لا يشخّص الحالات ولا يصف علاجًا أو جرعات. في الطوارئ اتصل بالإسعاف 123 في مصر."
QUICK_PROMPTS = [("🕒", "مواعيد العيادة", "What are the clinic opening hours?"), ("📍", "مكان العيادة", "Where is the university clinic located?"), ("🩺", "الخدمات المتاحة", "What services does the clinic provide?"), ("🧰", "الأجهزة المتاحة", "What equipment is available at the clinic?")]

@st.cache_resource(show_spinner=False)
def load_index(db_path: str, modified_ns: int) -> FaqIndex:
    con = connect(db_path, read_only=True)
    try:
        validate_schema(con)
        return build_index(con)
    finally:
        con.close()


def open_knowledge_base() -> tuple[sqlite3.Connection | None, FaqIndex | None]:
    try:
        db_path = ensure_database(config.resolve_data_dir())
        index = load_index(str(db_path), db_path.stat().st_mtime_ns)
        return connect(db_path, read_only=True), index
    except Exception:
        log.exception("Knowledge base failed to load")
        st.error("تعذر تحميل قاعدة المعرفة. / The knowledge base could not be loaded.")
        return None, None


def render_sidebar() -> None:
    with st.sidebar:
        st.markdown('<div class="brand"><span class="brand-mark">✚</span> University Clinic</div>', unsafe_allow_html=True)
        st.markdown("### Your clinic companion")
        st.caption("اسأل عن معلومات العيادة وخدماتها باللغتين العربية والإنجليزية.")
        if st.button("↻  Start a new conversation", use_container_width=True):
            st.session_state.chat_history = []
            st.session_state.bot_mood = "happy"
            st.rerun()
        st.markdown("---")
        st.markdown("**What I can help with**\n- Clinic hours and location\n- Available services\n- Clinic equipment\n- Verified clinic FAQs")
        st.markdown("---")
        st.caption("Medical safety is always the priority.")


def render_hero(mood: str = "happy", compact: bool = False) -> None:
    if compact:
        label = {"thinking": "Thinking about your question…", "calm": "Here is a safe response.", "happy": "I'm here to help."}.get(mood, "I'm here to help.")
        st.markdown(f'<div class="mood-line"><div>{robot_svg(mood)}</div><b>{label}</b></div>', unsafe_allow_html=True)
    else:
        st.markdown('<div class="hero"><div class="hero-copy"><div class="eyebrow">YOUR CAMPUS HEALTH COMPANION</div><h1>Hello! I\'m your<br>Clinic Assistant.</h1><p>Here to help you find trusted information about your university clinic. Ask me about services, opening hours, location and more.</p><span class="pill">✦ Friendly · Simple · Here to help</span></div><div class="robot-wrap">' + robot_svg(mood) + '</div></div>', unsafe_allow_html=True)


def render_welcome() -> None:
    render_hero("happy")
    st.markdown('<div class="section-title">✨ Quick questions</div>', unsafe_allow_html=True)
    cols = st.columns(2, gap="medium")
    for i, (icon, label, prompt) in enumerate(QUICK_PROMPTS):
        with cols[i % 2]:
            st.markdown(f'<div class="quick-card"><b>{icon} &nbsp;{label}</b><br><span>اضغط لبدء السؤال</span></div>', unsafe_allow_html=True)
            if st.button(f"Ask · {label}", key=f"quick_{i}", use_container_width=True):
                st.session_state.pending_prompt = prompt
                st.rerun()


def render() -> None:
    st.set_page_config(page_title="University Clinic Assistant", page_icon="🏥", layout="centered", initial_sidebar_state="collapsed")
    st.markdown(CSS, unsafe_allow_html=True)
    render_sidebar()
    st.markdown('<div class="brand"><span class="brand-mark">✚</span>University Clinic <span style="color:#8b8fb4;font-weight:500">· AI Assistant</span></div>', unsafe_allow_html=True)
    history = st.session_state.setdefault("chat_history", [])
    st.session_state.setdefault("bot_mood", "happy")
    if not history:
        render_welcome()
    else:
        st.markdown("### 💬 Your conversation")
        render_hero(st.session_state.bot_mood, compact=True)
    st.markdown(f'<div class="notice">🛡️ {NOTE}</div>', unsafe_allow_html=True)
    pending = st.session_state.pop("pending_prompt", None)
    typed = st.chat_input("اكتب سؤالك هنا... / Ask your question...")
    query = pending or typed
    if query:
        st.session_state.bot_mood = "thinking"
        render_hero("thinking", compact=True)
        with st.spinner("I'm checking verified clinic information… / جارٍ البحث في معلومات العيادة..."):
            con, index = open_knowledge_base()
            try:
                reply = ClinicBot(con, index).respond(query)
            finally:
                if con is not None:
                    con.close()
        history.extend([("user", query), ("assistant", reply.text)])
        st.session_state.bot_mood = "happy" if reply.route in {"faq", "medication"} else "calm"
        st.rerun()
    for role, message in history:
        with st.chat_message(role, avatar="🧑‍🎓" if role == "user" else "🤖"):
            st.markdown(message)
    st.markdown('<div class="footer-note">University Clinic Assistant · Information support, not medical diagnosis</div>', unsafe_allow_html=True)

if __name__ == "__main__":
    render()
