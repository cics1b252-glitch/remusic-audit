"""Measured evidence; chord/key estimates are not a transcription guarantee."""
import numpy as np
import librosa
from .audio import resample

PCS = ['C','C#','D','D#','E','F','F#','G','G#','A','A#','B']

def tempo(y, sr):
    hop = 256
    env = librosa.onset.onset_strength(y=y, sr=sr, hop_length=hop)
    bpm, beats = librosa.beat.beat_track(onset_envelope=env, sr=sr, hop_length=hop, trim=False)
    times = librosa.frames_to_time(beats, sr=sr, hop_length=hop)
    if len(times) < 8:
        raise ValueError('STOP: insufficient beat evidence to fit a reliable tempo grid')
    intervals = np.diff(times)
    interior = times[2:-2]
    indices = np.arange(len(times))[2:-2]
    slope, intercept = np.polyfit(indices, interior, 1)
    residuals = interior-(slope*indices+intercept)
    # Report multiple periodicities instead of hiding half/double-time ambiguity.
    ac = librosa.autocorrelate(env, max_size=int(sr/hop*2))
    from scipy.signal import find_peaks
    peaks, _ = find_peaks(ac)
    candidates = sorted([(float(ac[p]), float(60*sr/hop/p)) for p in peaks if p and 55 <= 60*sr/hop/p <= 190], reverse=True)[:6]
    onset_frames = librosa.onset.onset_detect(onset_envelope=env, sr=sr, hop_length=hop)
    return dict(bpm=float(60/slope), autocorrelation_bin_bpm=float(np.asarray(bpm).item()),
                grid_fit=dict(seconds_per_beat=float(slope),first_beat_extrapolated_relative_seconds=float(intercept),
                              rms_residual_ms=float(np.sqrt(np.mean(residuals**2))*1000),
                              max_abs_residual_ms=float(np.max(np.abs(residuals)))*1000,
                              note='Least-squares fit to interior tracked beats; edge beats excluded. Beats in musical reductions may be interpolated by the tracker. Not a downbeat estimate.'),
                beat_times_relative_seconds=times.tolist(),
                median_beat_interval_seconds=float(np.median(intervals)),
                autocorrelation_candidates=[dict(bpm=b, strength=s) for s,b in candidates],
                transients_relative_seconds=librosa.frames_to_time(onset_frames,sr=sr,hop_length=hop).tolist())

def chroma(y, sr):
    # Harmonic filtering reduces drum contamination; use the original as independent evidence.
    harmonic = librosa.effects.harmonic(y)
    return librosa.feature.chroma_stft(y=harmonic, sr=sr, n_fft=4096, hop_length=512)

def key_scores(c):
    v = c.mean(axis=1)
    profiles = {'major': np.array([6.35,2.23,3.48,2.33,4.38,4.09,2.52,5.19,2.39,3.66,2.29,2.88]),
                'minor': np.array([6.33,2.68,3.52,5.38,2.60,3.53,2.54,4.75,3.98,2.69,3.34,3.17])}
    scores = [dict(key=f'{PCS[root]} {mode}', correlation=float(np.corrcoef(v,np.roll(profile,root))[0,1]))
              for mode,profile in profiles.items() for root in range(12)]
    return sorted(scores,key=lambda x:x['correlation'],reverse=True)

def chord_scores(c, start, end, sr):
    lo = max(0,int(start*sr/512)); hi = min(c.shape[1],int(end*sr/512)+1)
    v = c[:,lo:hi].mean(axis=1)
    v = v/max(np.linalg.norm(v),1e-12)
    scores = []
    for root in range(12):
        for suffix,intervals in [('',[0,4,7]),('m',[0,3,7])]:
            template = np.zeros(12); template[[(root+i)%12 for i in intervals]]=1/np.sqrt(3)
            scores.append(dict(chord=PCS[root]+suffix,score=float(v@template)))
    return sorted(scores,key=lambda x:x['score'],reverse=True)

def energy(y, sr):
    block = round(sr*.1)
    mono = y.mean(axis=1) if y.ndim == 2 else y
    rms = np.sqrt(np.mean(mono[:len(mono)//block*block].reshape(-1,block)**2,axis=1))
    db = 20*np.log10(np.maximum(rms,1e-9))
    return dict(step_seconds=.1, rms_dbfs=db.tolist(), peak_dbfs=float(20*np.log10(max(np.max(np.abs(y)),1e-9))))
