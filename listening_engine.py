"""Stateful Silero v6 speech detection using faster-whisper 1.2.1."""
import math
import time
from collections import deque
import numpy as np
import sounddevice as sd
from faster_whisper.vad import get_vad_model

SAMPLE_RATE = 16000
FRAME_SIZE = 512
CONTEXT_SIZE = 64
SPEECH_START_THRESHOLD = 0.40
SPEECH_CONTINUE_THRESHOLD = 0.25
HISTORY_SIZE = 5
MIN_SPEECH_FRAMES = 3


def frame_count(seconds):
    return math.ceil(seconds * SAMPLE_RATE / FRAME_SIZE)


class ListeningEngine:
    def __init__(self):
        self.session = get_vad_model().session
        names = {x.name for x in self.session.get_inputs()}
        if names != {'input', 'h', 'c'}:
            raise RuntimeError(f'Unexpected Silero model inputs: {names}. Expected faster-whisper 1.2.1 bundled v6.')
        self.reset_stream()
        self.process(bytes(FRAME_SIZE * 2))
        self.reset_stream()

    def reset_stream(self):
        self.h = np.zeros((1, 1, 128), dtype=np.float32)
        self.c = np.zeros((1, 1, 128), dtype=np.float32)
        self.context = np.zeros((1, CONTEXT_SIZE), dtype=np.float32)
        self.history = deque(maxlen=HISTORY_SIZE)

    def process(self, audio):
        samples = np.frombuffer(audio, dtype=np.int16).astype(np.float32).reshape(1, FRAME_SIZE) / 32768.0
        model_input = np.concatenate((self.context, samples), axis=1)
        output, self.h, self.c = self.session.run(None, {'input': model_input, 'h': self.h, 'c': self.c})
        self.context = samples[:, -CONTEXT_SIZE:].copy()
        probability = float(np.asarray(output).reshape(-1)[0])
        self.history.append(int(probability >= SPEECH_START_THRESHOLD))
        confirmed = len(self.history) == HISTORY_SIZE and sum(self.history) >= MIN_SPEECH_FRAMES
        return probability, confirmed

    def capture(self, deadline, silence_duration=0.8, min_duration=0.5,
                max_duration=30, pre_roll_seconds=1.0):
        """Capture one utterance. Deadline is an absolute monotonic idle deadline.

        Confirmed speech may finish after deadline, bounded by max_duration.
        Return None on idle expiry; return empty float32 audio on overflow.
        """
        self.reset_stream()
        pre_roll = deque(maxlen=frame_count(pre_roll_seconds))
        frames = []
        recording = False
        silence = 0
        recorded_frames = 0
        silence_limit = frame_count(silence_duration)
        min_frames = frame_count(min_duration)
        max_frames = max(1, int(max_duration * SAMPLE_RATE / FRAME_SIZE))
        if time.monotonic() >= deadline:
            return None
        with sd.RawInputStream(samplerate=SAMPLE_RATE, blocksize=FRAME_SIZE,
                               channels=1, dtype='int16') as stream:
            print('[LISTENING] Speak now.', flush=True)
            while True:
                if getattr(self, "stop_event", None) is not None and self.stop_event.is_set(): return None
                if not recording and time.monotonic() >= deadline:
                    return None
                audio, overflow = stream.read(FRAME_SIZE)
                if overflow:
                    print('[AUDIO] Buffer overflow; discarding incomplete recording.')
                    return np.empty(0, dtype=np.float32)
                audio = bytes(audio)
                probability, confirmed = self.process(audio)
                active = probability >= SPEECH_CONTINUE_THRESHOLD
                if not recording:
                    if time.monotonic() >= deadline:
                        return None
                    pre_roll.append(audio)
                    if confirmed:
                        recording = True
                        frames = list(pre_roll)
                        recorded_frames = 1
                        silence = 0 if active else 1
                        print(f'[RECORDING] Speech detected (p={probability:.2f}).', flush=True)
                else:
                    frames.append(audio)
                    recorded_frames += 1
                    silence = 0 if active else silence + 1
                if recording and (len(frames) >= max_frames or
                                  (recorded_frames >= min_frames and silence >= silence_limit)):
                    break
        return np.frombuffer(b''.join(frames), dtype=np.int16).astype(np.float32) / 32768.0
