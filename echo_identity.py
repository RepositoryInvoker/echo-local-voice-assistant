from pathlib import Path
import re
ROOT = Path(__file__).resolve().parent / 'assets' / 'identity'
def introduction():
    return (ROOT/'introduction.txt').read_text(encoding='utf-8').strip()
def is_introduction(text):
    text = re.sub(r'[^a-z0-9\s]', '', text.lower())
    text = ' '.join(text.split())
    text = re.sub(r'^(hey echo|echo)\s+', '', text)
    return text in {'who are you','introduce yourself','can you introduce yourself','please introduce yourself','tell me about yourself','what is your name','whats your name','who are you echo','introduce yourself please'}
def play_cached(listener, stop_event):
    import time, wave
    from collections import deque
    import numpy as np
    import sounddevice as sd
    from listening_engine import SAMPLE_RATE, FRAME_SIZE, frame_count, SPEECH_CONTINUE_THRESHOLD
    with wave.open(str(ROOT/'introduction.wav'), 'rb') as f:
        if f.getsampwidth()!=2 or f.getnchannels()!=1: raise ValueError('Expected mono PCM16 introduction WAV')
        sr=f.getframerate(); samples=np.frombuffer(f.readframes(f.getnframes()),dtype='<i2').astype(np.float32)/32768
    listener.reset_stream(); pre=deque(maxlen=frame_count(1)); votes=deque(maxlen=6)
    sd.play(samples,sr,blocking=False)
    try:
        with sd.RawInputStream(samplerate=SAMPLE_RATE,blocksize=FRAME_SIZE,channels=1,dtype='int16') as mic:
            while not stop_event.is_set() and sd.get_stream().active:
                data,overflow=mic.read(FRAME_SIZE)
                if overflow: pre.clear(); votes.clear(); listener.reset_stream(); continue
                data=bytes(data); pre.append(data); probability,_=listener.process(data); votes.append(probability>=.5)
                if len(votes)==6 and sum(votes)>=4:
                    sd.stop(); frames=list(pre); silence=0
                    while not stop_event.is_set() and len(frames)<frame_count(30):
                        data,overflow=mic.read(FRAME_SIZE)
                        if overflow: return True,None
                        frames.append(bytes(data)); probability,_=listener.process(data)
                        silence=0 if probability>=SPEECH_CONTINUE_THRESHOLD else silence+1
                        if silence>=frame_count(.8): break
                    return True,np.frombuffer(b''.join(frames),dtype=np.int16).astype(np.float32)/32768
        return stop_event.is_set(),None
    finally: sd.stop()
