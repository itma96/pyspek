import io
import numpy as np
import matplotlib.pyplot as plt
from scipy.fftpack import dct
from collections import namedtuple


def compute_zero_crossing_rate(y):
    """
    Compute the Zero Crossing Rate (ZCR) of a signal.

    Parameters:
    y (numpy.ndarray): The input signal.

    Returns:
    float: The Zero Crossing Rate.
    """
    zero_crossings = np.where(np.diff(np.signbit(y)))[0]
    zcr = len(zero_crossings) / len(y) if len(y) > 0 else 0
    return zcr


def compute_rms(y):
    """
    Compute the Root Mean Square (RMS) of a signal.

    Parameters:
    y (numpy.ndarray): The input signal.

    Returns:
    float: The Root Mean Square value.
    """
    return np.sqrt(np.mean(np.square(y))) if len(y) > 0 else 0.0


Frame = namedtuple('Frame', ['ts', 'data'])


def split_frames(signal, sample_rate, frame_size=1024, hop_size=512):
    """
    Splits the signal into overlapping frames and returns a list of Frame(ts, data).
    'ts' is the timestamp in milliseconds, 'data' is a NumPy array.
    """
    frames = []
    total_samples = len(signal)
    for i in range(0, total_samples - frame_size + 1, hop_size):
        frame = signal[i:i + frame_size]
        ts = (i / sample_rate) * 1000
        frames.append(Frame(ts=ts, data=frame))
    return frames


def compute_stft_frame(frame: Frame, window_fn=np.hanning):
    """
    Applies STFT (magnitude spectrum) to a single frame.
    Returns a new Frame with the STFT result.
    """
    windowed = frame.data * window_fn(len(frame.data))
    spectrum = np.abs(np.fft.rfft(windowed))
    return Frame(ts=frame.ts, data=spectrum)


def mel_filterbank(sr, n_fft, n_mels=40, fmin=0, fmax=None):
    """
    Generate a Mel filterbank matrix (triangular filters).
    Output shape: (n_mels, n_fft//2 + 1)
    """
    import librosa.filters
    if fmax is None:
        fmax = sr // 2
    return librosa.filters.mel(sr=sr, n_fft=n_fft, n_mels=n_mels, fmin=fmin, fmax=fmax)


# Pre-compute and cache the filterbank globally
MEL_FB = mel_filterbank(sr=44100, n_fft=1024)


def compute_mfcc_frame(frame: Frame, n_mfcc=13):
    """
    Computes MFCCs for a single frame.
    Returns a new Frame with the MFCC result.
    """
    # Apply Mel filterbank (dot product)
    mel_energies = np.dot(MEL_FB, frame.data)

    # Avoid log(0)
    mel_energies = np.maximum(mel_energies, 1e-10)

    # Log scale
    log_mel = np.log(mel_energies)

    # DCT to get MFCCs
    mfcc = dct(log_mel, type=2, norm='ortho')[:n_mfcc]

    return Frame(ts=frame.ts, data=mfcc)


def compute_stft_plot(stft_matrix, sample_rate, hop_size=512, title="STFT Spectrogram"):
    """
    Plot the STFT spectogram.
    """
    stft_plot_buf = io.BytesIO()

    stft_matrix_t = 10 * np.log10(np.maximum(stft_matrix.T, 1e-10))

    x_axis = np.arange(
        stft_matrix.shape[0]) * (hop_size / sample_rate * 1000)
    y_axis = np.linspace(0, sample_rate / 2, stft_matrix.shape[1])

    plt.figure(figsize=(12, 4))
    plt.imshow(
        stft_matrix_t,
        aspect='auto',
        origin='lower',
        extent=[x_axis[0], x_axis[-1], y_axis[0], y_axis[-1]],
    )
    plt.title('STFT Spectrogram')
    plt.xlabel('Time (ms)')
    plt.ylabel('Frequency (Hz)')
    plt.colorbar(format='%+2.0f dB')
    plt.tight_layout()
    plt.savefig(stft_plot_buf, format='png')
    plt.close()

    stft_plot_buf.seek(0)
    return stft_plot_buf


def compute_mfcc_plot(mfcc_matrix, sample_rate, hop_size=512, title="MFCC Spectrogram"):
    """
    Plot the MFCC spectrogram.
    """
    mfcc_plot_buf = io.BytesIO()

    mfcc_T = mfcc_matrix.T

    x_axis = np.arange(mfcc_matrix.shape[0]) * \
        (hop_size / sample_rate * 1000)  # ms
    y_axis = np.arange(mfcc_matrix.shape[1])

    plt.figure(figsize=(12, 4))
    plt.imshow(
        mfcc_T,
        origin='lower',
        aspect='auto',
        extent=[x_axis[0], x_axis[-1], y_axis[0], y_axis[-1]],
        cmap='viridis',
        vmin=-40, vmax=40
    )
    plt.title(title)
    plt.xlabel("Time (ms)")
    plt.ylabel("MFCC Coefficient Index")
    plt.colorbar(label="Value")
    plt.tight_layout()
    plt.savefig(mfcc_plot_buf, format='png')
    plt.close()

    mfcc_plot_buf.seek(0)
    return mfcc_plot_buf
