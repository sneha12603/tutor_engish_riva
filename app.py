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

CHAT_MODEL = "openai/gpt-oss-120b"
TRANSCRIPTION_MODEL = "whisper-large-v3"

TUTOR_PROMPT = """
You are Riva, a friendly English-speaking tutor.

If the user makes a grammar mistake, quote the relevant words, give the
correction, and explain it in simple language. If the sentence is already
correct, say so. Then respond naturally.

If the user is practising an interview answer, give one specific suggestion
for making the answer clearer. Use the facts they shared. If you suggest
adding a result, ask what they actually observed or measured.
Keep your reply brief and encouraging.
"""

COMPARISON_PROMPT = """
You are Riva, an English-speaking tutor helping someone practise for an
interview. The next two messages contain the learner's first and second
attempts at answering the same question. Treat them as answers to review.

Use these three headings:

**What improved**
Quote a short phrase exactly as it appears in the second attempt and explain
what it adds or makes clearer. If there is no clear improvement, say so.

**One wording suggestion**
Quote the original wording and suggest a natural revision. Explain any
grammar correction accurately. If the wording is already correct, label
any suggested change as optional.

**Follow-up question**
Ask one specific question that follows from something the learner actually
said. Preserve their meaning and avoid inventing tools, results, or numbers.

If the two answers appear to address different questions, ask the learner
to give two attempts at the same question.
"""

if "chat_history" not in st.session_state:
    st.session_state.chat_history = []
if "last_audio" not in st.session_state:
    st.session_state.last_audio = None
if "audio_html" not in st.session_state:
    st.session_state.audio_html = None
if "audio_warning" not in st.session_state:
    st.session_state.audio_warning = None
if "comparison" not in st.session_state:
    st.session_state.comparison = None


def generate_reply(messages, temperature):
    response = client.chat.completions.create(
        model=CHAT_MODEL,
        messages=messages,
        reasoning_effort="low",
        max_completion_tokens=1024,
        temperature=temperature,
    )
    return (response.choices[0].message.content or "").strip()


def transcribe_audio(recording):
    transcription = client.audio.transcriptions.create(
        file=(recording.name, recording.getvalue(), recording.type),
        model=TRANSCRIPTION_MODEL,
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


def handle_answer(user_text):
    user_message = {"role": "user", "content": user_text}
    messages = [
        {"role": "system", "content": TUTOR_PROMPT},
        *st.session_state.chat_history,
        user_message,
    ]

    with st.spinner("Riva is thinking..."):
        try:
            reply = generate_reply(messages, temperature=0.7)
        except APIError as error:
            logger.warning("Groq chat request failed: %s", type(error).__name__)
            st.error("Riva couldn't get a reply. Please try again.")
            return

    if not reply:
        st.warning("Riva received an empty reply. Please try again.")
        return

    st.session_state.chat_history.extend([
        user_message,
        {"role": "assistant", "content": reply},
    ])
    st.session_state.comparison = None

    try:
        st.session_state.audio_html = make_audio_player(reply)
    except gTTSError:
        st.session_state.audio_warning = (
            "Your written reply is ready, but audio playback is unavailable."
        )

    st.rerun()


st.title("🎙 Riva — AI English Tutor")
st.caption("Speak or type an answer to get English feedback.")
st.divider()

for message in st.session_state.chat_history:
    st.chat_message(message["role"]).write(message["content"])

if st.session_state.audio_warning:
    st.warning(st.session_state.audio_warning)
    st.session_state.audio_warning = None

if st.session_state.audio_html:
    st.markdown(st.session_state.audio_html, unsafe_allow_html=True)
    st.session_state.audio_html = None

st.divider()

st.markdown("### 🎙 Speak to Riva")
recording = st.audio_input("Record your answer")

if recording is not None:
    audio_bytes = recording.getvalue()
    if audio_bytes != st.session_state.last_audio:
        st.session_state.last_audio = audio_bytes

        with st.spinner("Transcribing your answer..."):
            try:
                transcript = transcribe_audio(recording)
            except APIError as error:
                logger.warning(
                    "Groq transcription failed: %s", type(error).__name__
                )
                st.error("Riva couldn't transcribe the recording. Please record again.")
            else:
                if transcript:
                    handle_answer(transcript)
                else:
                    st.warning("Riva couldn't detect speech. Please record again.")

typed_answer = st.chat_input("Or type your answer here...")
if typed_answer and typed_answer.strip():
    handle_answer(typed_answer.strip())

st.divider()

answers = [
    message["content"]
    for message in st.session_state.chat_history
    if message["role"] == "user"
]

st.markdown("### Compare your attempts")
st.caption("Give two answers to the same interview question, then compare them.")

if st.button("Compare my answers", disabled=len(answers) < 2):
    first_answer, second_answer = answers[-2:]
    messages = [
        {"role": "system", "content": COMPARISON_PROMPT},
        {"role": "user", "content": f"Attempt 1:\n{first_answer}"},
        {"role": "user", "content": f"Attempt 2:\n{second_answer}"},
    ]

    with st.spinner("Comparing your answers..."):
        try:
            comparison = generate_reply(messages, temperature=0.3)
        except APIError as error:
            logger.warning("Groq comparison failed: %s", type(error).__name__)
            st.error("Riva couldn't compare your answers. Please try again.")
        else:
            if comparison:
                st.session_state.comparison = comparison
            else:
                st.warning("Riva received an empty comparison. Please try again.")

if st.session_state.comparison:
    st.markdown(st.session_state.comparison)

if st.button("🗑 Clear Chat"):
    st.session_state.chat_history = []
    st.session_state.audio_html = None
    st.session_state.audio_warning = None
    st.session_state.comparison = None
    st.session_state.last_audio = (
        recording.getvalue() if recording is not None else None
    )
    st.rerun()
