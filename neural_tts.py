"""Echo-side adapter for the persistent Chatterbox subprocess."""
import json
import os
import queue
import subprocess
import threading
import time
from collections import deque
from pathlib import Path
import numpy as np
import sounddevice as sd
from listening_engine import SAMPLE_RATE, FRAME_SIZE, frame_count, SPEECH_CONTINUE_THRESHOLD

ROOT = Path(__file__).resolve().parent

class NeuralTTS:
    def __init__(self, listener):
        self.listener = listener
        self.events = queue.Queue()
        self.rid = 0
        self.active = None
        exe = ROOT / 'venv_chatterbox' / 'Scripts' / 'python.exe'
        if not exe.is_file():
            raise FileNotFoundError(f'Chatterbox environment missing: {exe}')
        self.child = subprocess.Popen([str(exe), '-u', str(ROOT / 'neural_voice_worker.py')],
            cwd=str(ROOT), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            text=True, encoding='utf-8', errors='replace', bufsize=1,
            env={**os.environ, 'PYTHONIOENCODING':'utf-8'})
        threading.Thread(target=self._read, daemon=True).start()
        print('[INIT] Loading and warming Chatterbox Nano...', flush=True)
        try:
            deadline = time.monotonic() + 300
            while True:
                ev = self._get(max(0, deadline-time.monotonic()))
                if ev['event'] == 'ready': break
                if ev['event'] == 'error': raise RuntimeError(ev.get('message'))
        except BaseException:
            self.close()
            raise
        print('[INIT] Neural voice ready.', flush=True)

    def _read(self):
        try:
            for line in self.child.stdout:
                try: self.events.put(json.loads(line))
                except ValueError: print('[VOICE LOG]', line.strip(), flush=True)
        finally: self.events.put({'event':'worker_exit'})

    def _get(self, timeout):
        ev = self.events.get(timeout=timeout)
        if ev['event'] == 'worker_exit': raise RuntimeError('Neural voice worker exited')
        return ev

    def _send(self, action, **kw):
        if self.child.poll() is not None: raise RuntimeError('Neural voice worker is not running')
        self.child.stdin.write(json.dumps(dict(action=action, **kw))+'\n')
        self.child.stdin.flush()

    def stop(self):
        if self.active is not None:
            self._send('cancel', id=self.active)

    def close(self):
        if self.child.poll() is None:
            try:
                self.stop()
                self._send('exit')
                self.child.wait(timeout=5)
            except Exception:
                self.child.kill(); self.child.wait()
        for pipe in (self.child.stdin,self.child.stdout):
            if pipe: pipe.close()

    def _status(self, ev, rid):
        if ev.get('id') != rid:
            if ev['event']=='error' and 'id' not in ev: raise RuntimeError(ev.get('message'))
            return False
        kind=ev['event']
        if kind=='error': raise RuntimeError(ev.get('message','Voice synthesis failed'))
        if kind=='generating' and ev.get('chunk')==1: print('[STATE] Generating voice',flush=True)
        if kind=='playing': print('[STATE] Speaking',flush=True)
        if kind=='playback_stopped': raise RuntimeError('Unexpected voice cancellation')
        return kind=='complete'

    def speak(self, text, monitor=True, silence_duration=.8, max_duration=30):
        self.rid += 1
        rid=self.rid
        self.active=rid
        deadline=time.monotonic()+300
        complete=False; interrupted=False; cancelled=False
        try:
            if not monitor:
                self._send('speak',id=rid,text=text)
                while not complete:
                    complete=self._status(self._get(max(0,deadline-time.monotonic())),rid)
                return False,None
            self.listener.reset_stream()
            pre=deque(maxlen=frame_count(1)); votes=deque(maxlen=6)
            frames=[]; silence=0
            with sd.RawInputStream(samplerate=SAMPLE_RATE,blocksize=FRAME_SIZE,channels=1,dtype='int16') as mic:
                self._send('speak',id=rid,text=text)
                while time.monotonic()<deadline:
                    if getattr(self.listener, "stop_event", None) is not None and self.listener.stop_event.is_set(): return True,None
                    audio,overflow=mic.read(FRAME_SIZE)
                    while not self.events.empty():
                        ev=self._get(0)
                        if not interrupted:
                            complete=self._status(ev,rid) or complete
                        elif ev.get('id')==rid and ev['event']=='error':
                            print('[VOICE]',ev.get('message'),flush=True)
                    if complete and not interrupted: return False,None
                    if overflow:
                        self.listener.reset_stream(); pre.clear(); votes.clear()
                        if interrupted: return True,None
                        continue
                    audio=bytes(audio)
                    probability,_=self.listener.process(audio)
                    if not interrupted:
                        pre.append(audio); votes.append(probability>=.50)
                        if len(votes)==6 and sum(votes)>=4:
                            interrupted=True; frames=list(pre)
                            self.stop(); cancelled=True
                            deadline=time.monotonic()+max_duration+2
                            print('[INTERRUPTED] Continue speaking.',flush=True)
                    else:
                        frames.append(audio)
                        silence=0 if probability>=SPEECH_CONTINUE_THRESHOLD else silence+1
                        if silence>=frame_count(silence_duration) or len(frames)>=frame_count(max_duration):
                            return True,np.frombuffer(b''.join(frames),dtype=np.int16).astype(np.float32)/32768.0
            if interrupted and frames:
                return True,np.frombuffer(b''.join(frames),dtype=np.int16).astype(np.float32)/32768.0
            raise TimeoutError('Neural voice request timed out')
        finally:
            try:
                if not complete and not cancelled and self.child.poll() is None: self.stop()
            finally: self.active=None
