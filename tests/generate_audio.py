import numpy as np
from scipy.io.wavfile import write

duration = 3  # seconds
sample_rate = 44100  # Hz
frequency = 440  # Hz (A4 note)

t = np.linspace(0, duration, int(sample_rate * duration), endpoint=False)
audio = 0.5 * np.sin(2 * np.pi * frequency * t)
audio_int16 = np.int16(audio * 32767)

write("sinewave_mono.wav", sample_rate, audio_int16)