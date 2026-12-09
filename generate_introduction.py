import os, wave
from pathlib import Path
ROOT=Path(__file__).resolve().parent
cache=ROOT/'models'/'chatterbox'
os.environ.update(HF_HOME=str(cache),HF_HUB_CACHE=str(cache/'hub'))
import torch
import numpy as np
from chatterbox.tts_turbo import ChatterboxTurboTTS
from echo_identity import ROOT as ASSETS, introduction
if __name__=='__main__':
    torch.set_num_threads(int(os.getenv('ECHO_TTS_THREADS','6')))
    model=ChatterboxTurboTTS.from_pretrained(device='cpu',nano=True)
    with torch.inference_mode(): audio=model.generate(introduction())
    pcm=(audio.detach().cpu().numpy().reshape(-1).clip(-1,1)*32767).astype('<i2')
    path=ASSETS/'introduction.wav'; temp=path.with_suffix('.tmp')
    with wave.open(str(temp),'wb') as f:
        f.setnchannels(1); f.setsampwidth(2); f.setframerate(int(model.sr)); f.writeframes(pcm.tobytes())
    temp.replace(path); print('Saved:',path)
