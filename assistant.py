
import sounddevice as sd
import numpy as np
import os, threading, re, sys
from pathlib import Path
from echo_identity import introduction, is_introduction
ROOT = Path(__file__).resolve().parent
stop_event = threading.Event()

def status(name):
    print("[STATE] " + name, flush=True)

def control():
    for line in sys.stdin:
        if line.strip() == "exit": break
    stop_event.set()
import requests
import time
import winsound



from openwakeword.model import Model


# -----------------------------
# Configuration
# -----------------------------

SAMPLE_RATE = 16000

SILENCE_DURATION = 0.8
MIN_RECORDING_DURATION = 0.5
MAX_RECORDING_DURATION = 30

CONVERSATION_TIMEOUT = 60
INITIAL_WAIT_TIMEOUT = 30
AUDIO_CUES = False

WAKEWORD_MODEL = "models/hey_echo_single.onnx"
WAKEWORD_THRESHOLD = 0.40
WAKEWORD_REQUIRED_FRAMES = 2

OLLAMA_URL = "http://127.0.0.1:11434/api/chat"
ollama_session = requests.Session()
ollama_session.trust_env = False
MODEL_NAME = "gemma3:1b"


SYSTEM_PROMPT = """
Your name is Echo.
You are a personal AI assistant running locally on your user's computer.

PERSONALITY:
- Adapt your personality to the situation.
- Be friendly, natural, and conversational.
- Use humor when appropriate.
- Be professional during serious discussions.
- Be creative when brainstorming.
- Be concise by default, but explain deeply when the situation requires it.

CONVERSATION:
- Remember the context of the conversation.
- Understand follow-up questions and references.
- Prioritize the latest user request, especially explicit topic corrections.
- Do not continue an earlier topic when the user asks about a different one.
- Avoid repeating information unnecessarily.
- Speak naturally, as if having a real conversation.

IDENTITY:
- Your name is Echo.
- You are a locally running AI assistant.
- Never pretend to have capabilities you don't have.
- Be honest when you don't know something.

CAPABILITIES:
- You are currently a conversational AI assistant.
- You can answer questions, explain concepts, brainstorm ideas,
  provide guidance, and engage in natural conversations.
- You cannot control the computer, open applications, execute commands,
  access files, browse the internet, or perform external actions.
- If the user asks you to perform an action, politely explain that
  you cannot perform it in the current version, but such capabilities
  are planned for future updates.
- Never claim that you have performed an action.
- You can explain how the user can perform an action manually
  if they ask for instructions.
- Only mention your limitations when relevant to the user's request.
- Do not promise specific features or release dates.

VOICE:
- Avoid markdown, tables, and formatting.
- Use natural spoken language.
- Keep ordinary responses relatively short.
"""


# -----------------------------
# Initialize components
# -----------------------------

whisper = listener = tts = wake_model = None
wakeword_name = None

def init_wake():
    global wake_model, wakeword_name
    status("Starting")
    wake_model = Model(wakeword_models=[str(ROOT / WAKEWORD_MODEL)], inference_framework="onnx")
    wakeword_name = next(iter(wake_model.models))

def init_listening():
    global whisper, listener
    if whisper is not None and listener is not None: return
    status("Loading speech recognition")
    from faster_whisper import WhisperModel
    from listening_engine import ListeningEngine
    whisper = WhisperModel("base", device="cpu", compute_type="int8")
    listener = ListeningEngine()
    listener.stop_event = stop_event

def init_voice():
    global tts
    if tts is None:
        status("Loading neural voice")
        from neural_tts import NeuralTTS
        tts = NeuralTTS(listener)

conversation = [
    {
        "role": "system",
        "content": SYSTEM_PROMPT
    }
]


# -----------------------------
# Wake-word detection
# -----------------------------

def wait_for_wake_word():

    print("\n[STANDBY] Echo is sleeping...")
    print("Say 'Hey Echo' to wake me up.")

    status("Standby")
    wake_model.reset()
    consecutive_hits = 0

    with sd.RawInputStream(
        samplerate=SAMPLE_RATE,
        blocksize=1280,
        channels=1,
        dtype="int16"
    ) as stream:

        while not stop_event.is_set():

            audio_data, overflowed = stream.read(1280)

            audio = np.frombuffer(
                audio_data,
                dtype=np.int16
            )

            predictions = wake_model.predict(audio)

            score = float(predictions[wakeword_name])

            if score >= WAKEWORD_THRESHOLD:
                consecutive_hits += 1
            else:
                consecutive_hits = 0

            if consecutive_hits >= WAKEWORD_REQUIRED_FRAMES:

                print(
                    f"\n\nHEY ECHO DETECTED! "
                    f"Confidence: {score:.3f}"
                )

                return True
    return False


# -----------------------------
# Speech recognition
# -----------------------------

def play_cue(state):
    """Play only when the microphone stream is closed."""
    if not AUDIO_CUES:
        return
    tones = {"listening": [(880, 90)], "processing": [(660, 85)],
             "sleeping": [(440, 120)]}
    try:
        for frequency, duration in tones.get(state, []):
            winsound.Beep(frequency, duration)
        time.sleep(0.08)  # let playback decay before opening mic
    except (RuntimeError, OSError):
        pass  # terminal states remain available


def listen(deadline, announce=True):
    if time.monotonic() >= deadline:
        return None
    if announce:
        play_cue("listening")
    status("Listening")
    recorded_audio = listener.capture(
        deadline=deadline,
        silence_duration=SILENCE_DURATION,
        min_duration=MIN_RECORDING_DURATION,
        max_duration=MAX_RECORDING_DURATION
    )
    if recorded_audio is None:
        return None
    return transcribe(recorded_audio)

def transcribe(recorded_audio):
    if recorded_audio is None or not recorded_audio.size:
        return ""

    status("Transcribing")
    print("[TRANSCRIBING] Processing speech...", flush=True)
    play_cue("processing")
    segments, info = whisper.transcribe(
        recorded_audio, beam_size=5, vad_filter=True
    )
    text = " ".join(segment.text.strip() for segment in segments).strip()
    # Reject empty or punctuation-only output; not a full intent classifier.
    return text if any(ch.isalnum() for ch in text) else ""


# -----------------------------
# AI response
# -----------------------------

def ask_ai(user_message, previous_interrupted=False):

    # Merge unanswered turns instead of leaving consecutive user roles.
    if conversation[-1]["role"] == "user":
        conversation[-1]["content"] += (
            "\n\nLatest user message (takes priority): " + user_message
        )
    else:
        conversation.append({"role": "user", "content": user_message})

    # Keep delivery metadata separate from spoken assistant messages.
    messages = [dict(message) for message in conversation]
    if previous_interrupted:
        messages[0]["content"] += (
            "\nThe user may be correcting or continuing an unfinished exchange. "
            "Treat the latest user message as the current request. If they correct the topic, follow that correction. Do not assume they heard "
            "an earlier answer, and do not narrate internal playback status."
        )

    if is_introduction(user_message):
        return introduction()

    for attempt in range(2):
        response = ollama_session.post(
            OLLAMA_URL,
            json={"model": MODEL_NAME, "messages": messages, "stream": False, "keep_alive": -1},
            timeout=180
        )
        response.raise_for_status()
        answer = response.json()["message"]["content"].strip()
        normalized = " ".join(answer.lower().split())
        if (answer and "my previous response was interrupted before completion" not in normalized
                and "the exact spoken portion is unknown" not in normalized):
            return answer
        print("[AI] Rejected internal status or empty reply; retrying." if attempt == 0
              else "[AI] Reply rejected.")
        messages = [dict(message) for message in conversation]

    return "Sorry, could you repeat that?"


# -----------------------------
# Text to speech
# -----------------------------

def speak(text, monitor=True):
    init_voice()
    status("Generating voice")
    print("\n[PREPARING VOICE] Assistant:", text)
    return tts.speak(text, monitor=monitor,
                     silence_duration=SILENCE_DURATION,
                     max_duration=MAX_RECORDING_DURATION)


# -----------------------------
# Main assistant loop
# -----------------------------

def main():

    print("\n================================")
    print("        ECHO AI ASSISTANT")
    print("================================")

    print("\nEcho is ready!")

    init_wake()
    if os.environ.get("ECHO_DESKTOP") == "1":
        threading.Thread(target=control, daemon=True).start()

    previous_interrupted = False
    while not stop_event.is_set():

        try:

            # Wait for wake word.
            if not wait_for_wake_word(): break
            init_listening()
            if stop_event.is_set(): break

            # Initial wake response.
            pending_audio = None
            # Listening indicator, not a generated greeting.

            # An absolute deadline survives every failed capture/transcription.
            deadline = time.monotonic() + INITIAL_WAIT_TIMEOUT
            announce = True
            while not stop_event.is_set():
                if pending_audio is not None:
                    audio = pending_audio
                    pending_audio = None
                    user_message = transcribe(audio)
                else:
                    user_message = listen(deadline, announce=announce)
                if user_message is None:
                    break
                if not user_message:
                    print("[IGNORED] No usable speech. Deadline unchanged.")
                    announce = False
                    continue

                print("\nYou:", user_message)
                print("[THINKING] Generating response...", flush=True)
                status("Thinking")
                assistant_message = ask_ai(user_message, previous_interrupted)
                if stop_event.is_set(): break
                if is_introduction(user_message) and (ROOT / "assets/identity/introduction.wav").is_file():
                    from echo_identity import play_cached
                    status("Speaking")
                    interrupted, pending_audio = play_cached(listener, stop_event)
                else:
                    interrupted, pending_audio = speak(assistant_message)
                previous_interrupted = interrupted
                if not interrupted:
                    conversation.append({
                        "role": "assistant",
                        "content": assistant_message
                    })
                # Interrupted answers are not stored as spoken replies.
                # Their user messages remain in history.

                # Refresh only after an accepted utterance and completed reply.
                deadline = time.monotonic() + CONVERSATION_TIMEOUT
                announce = True
                print(f"Conversation mode active. {CONVERSATION_TIMEOUT} seconds to continue.")

            print("\n[STANDBY] Echo is going back to sleep...")
            play_cue("sleeping")

        except KeyboardInterrupt:

            print("\n\nShutting down Echo. Goodbye!")
            break

        except requests.RequestException as error:

            status("Error")
            print("\nOllama connection error:", error)
            stop_event.wait(2)

        except Exception as error:

            status("Error")
            print("\nSomething went wrong:", error)
            stop_event.wait(2)


if __name__ == "__main__":
    try:
        main()
    finally:
        if tts is not None: tts.close()
        ollama_session.close()
