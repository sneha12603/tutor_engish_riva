import base64
import logging
import os
from io import BytesIO

import streamlit as st
from dotenv import load_dotenv
from groq import APIError, Groq
from gtts import gTTS
from gtts.tts import gTTSError

st.set_page_config(page_title="Riva", page_icon="🎙", layout="centered")

load_dotenv()
logger = logging.getLogger(__name__)

api_key = os.getenv("GROQ_API_KEY")
if not api_key:
    st.error("Set GROQ_API_KEY in your Streamlit secrets or local .env file.")
    st.stop()

client = Groq(api_key=api_key)

SYSTEM_PROMPT = """
You are Riva, a friendly AI English-speaking tutor.

If the user's English contains a grammar mistake, politely correct it.
Explain why in simple words, give the corrected sentence, and respond
naturally. If their English is correct, say "Great English!" and reply
naturally. Be encouraging and keep your response to 3 or 4 sentences.
"""

if "chat_history" not in st.session_state:
    st.session_state.chat_history = []
if "last_audio" not in st.session_state:
    st.session_state.last_audio = None
if "audio_html" not in st.session_state:
    st.session_state.audio_html = None
if "feedback" not in st.session_state:
    st.session_state.feedback = None


def get_ai_response(user_text):
    user_message = {"role": "user", "content": user_text}
    response = client.chat.completions.create(
        model="openai/gpt-oss-120b",
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            *st.session_state.chat_history,
            user_message,
        ],
        reasoning_effort="low",
        max_completion_tokens=1024,
        temperature=0.7,
    )
    return (response.choices[0].message.content or "").strip()


def transcribe_audio(audio_file):
    transcription = client.audio.transcriptions.create(
        file=audio_file,
        model="whisper-large-v3",
        language="en",
    )
    return transcription.text.strip()


def make_audio_player(text):
    buffer = BytesIO()
    gTTS(text=text, lang="en").write_to_fp(buffer)
    encoded_audio = base64.b64encode(buffer.getvalue()).decode("ascii")
    return (
        '<audio controls autoplay>'
        f'<source src="data:audio/mpeg;base64,{encoded_audio}" type="audio/mpeg">'
        "</audio>"
    )


def handle_message(user_text):
    with st.spinner("Riva is thinking..."):
        try:
            ai_reply = get_ai_response(user_text)
        except APIError as error:
            logger.warning("Groq chat request failed: %s", type(error).__name__)
            st.error("Riva couldn't get a reply. Please try again.")
            return

    if not ai_reply:
        st.warning("Riva received an empty reply. Please try again.")
        return

    st.session_state.chat_history.extend([
        {"role": "user", "content": user_text},
        {"role": "assistant", "content": ai_reply},
    ])

    try:
        st.session_state.audio_html = make_audio_player(ai_reply)
    except gTTSError:
        st.session_state.feedback = "The written reply is ready, but audio is unavailable."

    st.rerun()


st.title("🎙 Riva — AI English Tutor")
st.caption("Speak or type — Riva corrects your grammar and replies!")
st.divider()

for message in st.session_state.chat_history:
    st.chat_message(message["role"]).write(message["content"])

if st.session_state.feedback:
    st.warning(st.session_state.feedback)
    st.session_state.feedback = None

if st.session_state.audio_html:
    st.markdown(st.session_state.audio_html, unsafe_allow_html=True)
    st.session_state.audio_html = None

st.divider()

st.markdown("### 🎙 Speak to Riva")
audio = st.audio_input("Click to record, then click again to stop")

if audio is not None:
    audio_bytes = audio.getvalue()

    if audio_bytes != st.session_state.last_audio:
        st.session_state.last_audio = audio_bytes

        with st.spinner("Transcribing your voice..."):
            try:
                audio.seek(0)
                transcript = transcribe_audio(audio)
            except APIError as error:
                logger.warning(
                    "Groq transcription failed: %s", type(error).__name__
                )
                st.error("Riva couldn't transcribe the recording. Please record again.")
            else:
                if transcript:
                    handle_message(transcript)
                else:
                    st.warning("Riva couldn't detect any speech. Please record again.")

st.divider()

st.markdown("### ⌨️ Or type")
user_input = st.chat_input("Type your message here...")

if user_input and user_input.strip():
    handle_message(user_input.strip())

st.divider()

if st.button("🗑 Clear Chat", use_container_width=True):
    st.session_state.chat_history = []
    st.session_state.audio_html = None
    st.session_state.feedback = None
    st.session_state.last_audio = audio.getvalue() if audio is not None else None
    st.rerun()
