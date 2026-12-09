"""Persistent Nano worker. JSON lines on stdout; model logs on stderr."""
import os, sys, json, time, threading, queue, re
from pathlib import Path
ROOT = Path(__file__).resolve().parent
CACHE = ROOT / 'models' / 'chatterbox'
THREADS = int(os.getenv('ECHO_TTS_THREADS', '6'))
FADE_MS = max(0, min(500, int(os.getenv('ECHO_TTS_FADE_MS', '250'))))
os.environ.update(HF_HOME=str(CACHE), HF_HUB_CACHE=str(CACHE/'hub'), OMP_NUM_THREADS=str(THREADS), MKL_NUM_THREADS=str(THREADS))
protocol = sys.stdout
sys.stdout = sys.stderr
import numpy as np
import psutil
import sounddevice as sd
import torch
from chatterbox.tts_turbo import ChatterboxTurboTTS
lock = threading.Lock()
def emit(event, **kw):
    with lock:
        print(json.dumps(dict(event=event, **kw)), file=protocol, flush=True)

def groups(text):
    # Preserve words; group short sentences, split overly long ones at word boundaries.
    parts = re.split(r'(?<=[.!?])\s+', text.strip())
    result=[]; pending=[]
    for part in parts:
        words=part.split()
        if not words: continue
        if pending and len(pending)+len(words)>24:
            result.append(' '.join(pending)); pending=[]
        while len(words)>24:
            cut=next((i+1 for i in range(23,11,-1) if words[i].endswith((',', ';', ':'))),24)
            result.append(' '.join(words[:cut])); words=words[cut:]
        pending.extend(words)
        if len(pending)>=10:
            result.append(' '.join(pending)); pending=[]
    if pending: result.append(' '.join(pending))
    return result

class Worker:
    def __init__(self, model):
        self.model=model; self.jobs=queue.Queue(); self.cancelled={}; self.guard=threading.Lock()
        self.thread=threading.Thread(target=self.run, daemon=True); self.thread.start()
    def submit(self, rid, text):
        with self.guard:
            if rid in self.cancelled: raise ValueError('Duplicate request ID')
            event=threading.Event(); self.cancelled[rid]=event
        self.jobs.put((rid,text,event))
    def cancel(self,rid):
        with self.guard:
            event=self.cancelled.get(rid)
            if event: event.set()
    def run(self):
        while True:
            rid,text,stop=self.jobs.get()
            try: self.speak(rid,text,stop)
            except Exception as e: emit('error',id=rid,message=str(e))
            finally:
                with self.guard: self.cancelled.pop(rid,None)
                emit('idle',id=rid)
    def speak(self,rid,text,stop):
        chunks=groups(text); audio=queue.Queue(); done=threading.Event(); errors=[]
        sr=int(self.model.sr)
        def generate():
            try:
                for i,chunk in enumerate(chunks):
                    if stop.is_set(): break
                    if psutil.virtual_memory().available < 2*1024**3: raise RuntimeError('Less than 2 GiB available RAM')
                    emit('generating',id=rid,chunk=i+1,text=chunk)
                    with torch.inference_mode(): wav=self.model.generate(chunk)
                    arr=np.ascontiguousarray(wav.detach().cpu().numpy().reshape(-1),dtype=np.float32)
                    if stop.is_set(): break
                    if not len(arr) or not np.isfinite(arr).all(): raise RuntimeError('Invalid waveform')
                    audio.put(arr)
                    emit('queued',id=rid,chunk=i+1,seconds=len(arr)/sr)
            except Exception as e: errors.append(str(e))
            finally: done.set()
        producer=threading.Thread(target=generate); producer.start()
        current=None; offset=0; finished=threading.Event(); first=threading.Event()
        fade_total=int(sr*FADE_MS/1000); fade_left=fade_total
        def callback(out,frames,timing,status):
            nonlocal current,offset,fade_left
            out.fill(0)
            if stop.is_set():
                # Never fetch another queued group after cancellation.
                if current is None or fade_left <= 0: raise sd.CallbackStop
                n=min(frames, len(current)-offset, fade_left)
                out[:n,0]=current[offset:offset+n]*(np.arange(fade_left,fade_left-n,-1,dtype=np.float32)/max(1,fade_total))
                offset+=n; fade_left-=n
                if fade_left<=0 or offset==len(current): raise sd.CallbackStop
                return
            pos=0
            while pos<frames:
                if current is None:
                    try: current=audio.get_nowait(); offset=0
                    except queue.Empty:
                        if done.is_set(): raise sd.CallbackStop
                        return
                n=min(frames-pos,len(current)-offset)
                out[pos:pos+n,0]=current[offset:offset+n]; first.set()
                pos+=n; offset+=n
                if offset==len(current): current=None
        failed=False
        try:
            # Buffer threshold: start with one complete sentence group.
            while audio.empty() and not done.is_set() and not stop.wait(.02): pass
            if not stop.is_set() and not audio.empty():
                with sd.OutputStream(samplerate=sr,channels=1,dtype='float32',callback=callback,finished_callback=finished.set) as stream:
                    announced=False
                    while not finished.wait(.02):
                        if first.is_set() and not announced:
                            emit('playing',id=rid); announced=True
                    if first.is_set() and not announced: emit('playing',id=rid)
        except BaseException:
            failed=True
            stop.set()
            raise
        finally:
            if not done.is_set() and not stop.is_set(): stop.set()
            if not failed:
                if errors and not stop.is_set(): emit('error',id=rid,message=errors[0])
                else: emit('playback_stopped' if stop.is_set() else 'complete',id=rid)
            # Do not allow another generate() call until the old one returns.
            producer.join()


def main():
    torch.set_num_threads(THREADS); torch.set_num_interop_threads(1)
    if os.name=='nt' and os.getenv('ECHO_TTS_LOW_PRIORITY','1')=='1':
        psutil.Process().nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)
    model=ChatterboxTurboTTS.from_pretrained(device='cpu',nano=True)
    time.sleep(5)
    with torch.inference_mode(): model.generate('Hello!')
    time.sleep(5)
    worker=Worker(model); emit('ready',sample_rate=int(model.sr))
    for line in sys.stdin:
        try:
            cmd=json.loads(line); action=cmd['action']
            if action=='speak': worker.submit(cmd['id'],cmd['text'])
            elif action=='cancel': worker.cancel(cmd['id'])
            elif action=='exit': break
        except Exception as e: emit('error',message=str(e))
if __name__=='__main__': main()
