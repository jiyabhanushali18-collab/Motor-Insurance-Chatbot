import streamlit as st
import json
import re
from pathlib import Path
from datetime import datetime

from backend.ai_engine import answer_question
import streamlit as st
from datetime import datetime

from backend.ai_engine import answer_question


# =====================================================
# PAGE CONFIGURATION
# =====================================================

st.set_page_config(
    page_title="MotorCare AI",
    page_icon="🛡️",
    layout="wide",
    initial_sidebar_state="expanded"
)


# =====================================================
# SESSION STATE
# =====================================================

if "messages" not in st.session_state:
    st.session_state.messages = []

if "pending_question" not in st.session_state:
    st.session_state.pending_question = None


# =====================================================
# CUSTOM CSS
# =====================================================

st.markdown("""
<style>

/* Main background */
.stApp {
    background: #101329;
    color: #F4F2FF;
}

/* Main container */
.block-container {
    max-width: 1100px;
    padding-top: 2rem;
    padding-bottom: 5rem;
}

/* Sidebar */
[data-testid="stSidebar"] {
    background: #171A35;
    border-right: 1px solid #292B4D;
}

[data-testid="stSidebar"] * {
    color: #F4F2FF;
}

/* Sidebar divider */
[data-testid="stSidebar"] hr {
    border-color: #343653;
}

/* Main title */
.main-title {
    font-size: 32px;
    font-weight: 800;
    color: #F4F2FF;
    letter-spacing: -0.8px;
}

.subtitle {
    font-size: 14px;
    color: #AAA9C4;
    margin-top: 6px;
}

/* Welcome section */
.welcome-card {
    background: linear-gradient(
        135deg,
        #222449 0%,
        #30245B 55%,
        #442C73 100%
    );
    padding: 35px;
    border: 1px solid #51417D;
    border-radius: 22px;
    margin-top: 25px;
    margin-bottom: 25px;
    box-shadow: 0 12px 35px rgba(0,0,0,0.18);
}

/* Section labels */
.section-label {
    color: #B8A5FF;
    font-size: 11px;
    font-weight: 800;
    letter-spacing: 1.5px;
}

/* Chat messages */
.stChatMessage {
    background: #1B1D38;
    border: 1px solid #303252;
    border-radius: 18px;
    padding: 16px;
    margin-bottom: 14px;
}

/* Chat text */
.stChatMessage p,
.stChatMessage li {
    color: #ECEBFA !important;
    line-height: 1.75;
}

/* Chat input */
[data-testid="stChatInput"] {
    background: #1D203E;
    border: 1px solid #66539E;
    border-radius: 18px;
}

[data-testid="stChatInput"] textarea {
    color: #FFFFFF !important;
    background: transparent !important;
}

/* Buttons */
.stButton button {
    background: #252747;
    color: #EAE7FF !important;
    border: 1px solid #41416D;
    border-radius: 12px;
    min-height: 45px;
    transition: 0.2s ease;
}

.stButton button:hover {
    background: #37305F;
    border-color: #987DF5;
    color: #FFFFFF !important;
}

/* Expander */
[data-testid="stExpander"] {
    background: #1B1D38;
    border: 1px solid #38395D;
    border-radius: 14px;
}

[data-testid="stExpander"] summary {
    color: #C6B5FF !important;
}

/* Divider */
hr {
    border-color: #303252 !important;
}

/* Timestamp */
.message-time {
    color: #9291B0;
    font-size: 11px;
    margin-top: 8px;
}

/* Online status */
.online-status {
    color: #65D6A0;
    font-size: 12px;
    font-weight: 700;
}

/* Spinner */
.stSpinner > div {
    border-top-color: #987DF5 !important;
}

/* Metric cards */
.metric-card {
    background: #1B1D38;
    border: 1px solid #343653;
    border-radius: 15px;
    padding: 18px;
    min-height: 110px;
}

.metric-label {
    color: #AAA9C4;
    font-size: 12px;
}

.metric-value {
    color: #C2B1FF;
    font-size: 22px;
    font-weight: 800;
    margin-top: 8px;
}

</style>
""", unsafe_allow_html=True)


# =====================================================
# HELPER FUNCTIONS
# =====================================================

def get_time():
    return datetime.now().strftime("%I:%M %p")



# Load policy chunks to identify section headings
POLICY_CHUNKS_PATH = (
    Path(__file__).parent / "backend" / "policy_chunks.json"
)

with open(POLICY_CHUNKS_PATH, "r", encoding="utf-8") as file:
    POLICY_CHUNKS = json.load(file)


def get_section_info(chunk_id):

    # Find the position of the requested chunk
    for index, chunk in enumerate(POLICY_CHUNKS):

        if chunk["chunk_id"] == chunk_id:

            # Search backwards for the nearest section heading
            for previous_chunk in reversed(POLICY_CHUNKS[:index + 1]):

                match = re.match(
                    r"^\s*(\d{1,3})\.\s+(.+?)(?:—|–|-)",
                    previous_chunk["content"]
                )

                if match:
                    return match.group(1), match.group(2).strip()

            break

    return None, "Policy extract"


def show_sources(sources):

    if not sources:
        return

    with st.expander("📚 View policy references"):

        for source in sources:

            section_number, section_title = get_section_info(
                source["chunk_id"]
            )

            if section_number:
                heading = (
                    f"Section {section_number} – {section_title}"
                )

                # Mark chunks continuing from an earlier section heading
                if not re.match(
                    r"^\s*\d{1,3}\.\s+",
                    source["content"]
                ):
                    heading += " (continued)"

            else:
                heading = section_title

            st.markdown(f"**{heading}**")

            st.caption(
                f"Source reference: Policy Chunk #{source['chunk_id']}"
            )

            content = source["content"].strip()

            preview_length = 450

            if len(content) > preview_length:
                preview = (
                    content[:preview_length].rsplit(" ", 1)[0]
                    + "..."
                )
            else:
                preview = content

            st.write(preview)

            if len(content) > preview_length:

                with st.expander("Read full policy extract"):
                    st.write(content)

            st.divider()



def show_message(message):

    avatar = "🛡️" if message["role"] == "assistant" else "👤"

    with st.chat_message(message["role"], avatar=avatar):

        st.markdown(message["content"])

        if message["role"] == "assistant":
            show_sources(message.get("sources", []))

        st.markdown(
            f'<div class="message-time">{message.get("time", "")}</div>',
            unsafe_allow_html=True
        )


# =====================================================
# SIDEBAR
# =====================================================

with st.sidebar:

    st.markdown(
        """
        <div style="padding:8px 0 15px 0;">
            <div style="font-size:27px;font-weight:800;">
                🛡️ MotorCare
                <span style="color:#A78BFA;">AI</span>
            </div>
            <div style="font-size:10px;color:#AAA9C4;
                        letter-spacing:1.4px;">
                INTELLIGENT INSURANCE ASSISTANT
            </div>
        </div>
        """,
        unsafe_allow_html=True
    )

    st.divider()

    st.markdown("### ✨ Workspace")

    st.caption("YOUR ASSISTANT")

    if st.button("＋  New conversation", use_container_width=True):

        st.session_state.messages = []
        st.session_state.pending_question = None
        st.rerun()

    st.divider()

    st.markdown("### 🧠 AI Configuration")

    st.markdown(
        """
        <div style="background:#222449;padding:13px;
                    border-radius:12px;border:1px solid #393B62;">
            <div style="color:#B8A5FF;font-weight:700;">
                ● Gemini 2.5 Flash
            </div>
            <div style="color:#AAA9C4;font-size:12px;margin-top:5px;">
                AI response engine
            </div>
        </div>
        """,
        unsafe_allow_html=True
    )

    st.markdown(
        """
        <div style="background:#222449;padding:13px;
                    border-radius:12px;border:1px solid #393B62;
                    margin-top:10px;">
            <div style="color:#B8A5FF;font-weight:700;">
                📄 Policy Knowledge Base
            </div>
            <div style="color:#AAA9C4;font-size:12px;margin-top:5px;">
                PDF-powered retrieval
            </div>
        </div>
        """,
        unsafe_allow_html=True
    )

    st.divider()

    st.markdown("### 💬 Conversation")

    st.write(f"Messages: {len(st.session_state.messages)}")

    if st.button("🗑️ Clear chat", use_container_width=True):

        st.session_state.messages = []
        st.session_state.pending_question = None
        st.rerun()

    st.divider()

    st.caption("MotorCare AI • Built with Python")


# =====================================================
# MAIN HEADER
# =====================================================

header_left, header_right = st.columns([3, 1])

with header_left:

    st.markdown(
        '<div class="main-title">Motor Insurance Assistant</div>',
        unsafe_allow_html=True
    )

    st.markdown(
        '<div class="subtitle">'
        'Your intelligent companion for understanding motor insurance.'
        '</div>',
        unsafe_allow_html=True
    )

with header_right:

    st.markdown(
        '<div style="text-align:right;padding-top:12px;">'
        '<span class="online-status">● AI ONLINE</span>'
        '</div>',
        unsafe_allow_html=True
    )

st.divider()


# =====================================================
# DASHBOARD WELCOME SCREEN
# =====================================================

if not st.session_state.messages:

    st.markdown(
        """
        <div class="welcome-card">

            <div class="section-label">
                YOUR PERSONAL INSURANCE ASSISTANT
            </div>

            <h1 style="color:#FFFFFF;font-size:32px;
                       margin-top:15px;">
                Good to see you! 👋
            </h1>

            <h2 style="color:#C5B2FF;font-size:23px;">
                How can I help you today?
            </h2>

            <p style="color:#D1CDE7;font-size:15px;
                      line-height:1.8;margin-top:15px;">
                Understand your motor insurance policy through
                intelligent AI-powered conversations.
                Ask questions about coverage, claims,
                legal provisions and more.
            </p>

            <div style="margin-top:20px;color:#C5B2FF;
                        font-size:13px;font-weight:700;">
                ASK ANYTHING. UNDERSTAND EVERYTHING.
            </div>

        </div>
        """,
        unsafe_allow_html=True
    )

    st.markdown(
        '<div class="section-label">QUICK START</div>',
        unsafe_allow_html=True
    )

    st.markdown("### Explore your policy")

    suggestions = [
        "What is a Claims Tribunal?",
        "What is third-party insurance?",
        "What is the claim procedure?",
        "What does the policy cover?"
    ]

    cols = st.columns(2)

    for index, question in enumerate(suggestions):

        with cols[index % 2]:

            if st.button(
                "✦  " + question,
                key=f"suggestion_{index}",
                use_container_width=True
            ):

                st.session_state.pending_question = question
                st.rerun()


# =====================================================
# CHAT HISTORY
# =====================================================

for message in st.session_state.messages:
    show_message(message)


# =====================================================
# CHAT INPUT
# =====================================================

prompt = st.chat_input(
    "Message MotorCare AI..."
)

if st.session_state.pending_question:

    prompt = st.session_state.pending_question

    st.session_state.pending_question = None


# =====================================================
# GEMINI AI RESPONSE
# =====================================================

if prompt:

    user_message = {
        "role": "user",
        "content": prompt,
        "time": get_time()
    }

    st.session_state.messages.append(user_message)

    with st.chat_message("user", avatar="👤"):

        st.markdown(prompt)

        st.markdown(
            f'<div class="message-time">{user_message["time"]}</div>',
            unsafe_allow_html=True
        )

    with st.chat_message("assistant", avatar="🛡️"):

        try:

            with st.spinner("✦ MotorCare AI is thinking..."):

                history = st.session_state.messages[:-1]

                result = answer_question(
                    prompt,
                    history=history
                )

                answer = result["answer"]
                sources = result["sources"]

            st.markdown(answer)

            show_sources(sources)

            assistant_message = {
                "role": "assistant",
                "content": answer,
                "sources": sources,
                "time": get_time()
            }

            st.session_state.messages.append(assistant_message)

            st.markdown(
                f'<div class="message-time">'
                f'{assistant_message["time"]}'
                f'</div>',
                unsafe_allow_html=True
            )

        except Exception as error:

            error_message = (
                "Sorry! I encountered an error while processing "
                "your question. Please try again."
            )

            st.error(error_message)

            st.caption(f"Technical details: {str(error)}")

            st.session_state.messages.append({
                "role": "assistant",
                "content": error_message,
                "sources": [],
                "time": get_time()
            })
