import sys
import sounddevice as sd
import numpy as np
import tempfile
import wave
from faster_whisper import WhisperModel

model = WhisperModel("small", device="cpu")

def record_audio(seconds=5, samplerate=16000):
    print("Listening...", file=sys.stderr)  # send to stderr
    audio = sd.rec(int(seconds * samplerate), samplerate=samplerate, channels=1, dtype="int16")
    sd.wait()
    
    temp_file = tempfile.NamedTemporaryFile(delete=False, suffix=".wav")
    with wave.open(temp_file.name, "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(samplerate)
        f.writeframes(audio.tobytes())
    return temp_file.name

def transcribe(seconds: int = 5):
    audio_path = record_audio(seconds)  # record N seconds
    segments, _ = model.transcribe(audio_path)
    transcript = " ".join([seg.text for seg in segments])
    print("You said:", transcript, file=sys.stderr)  # also send this to stderr
    return transcript
