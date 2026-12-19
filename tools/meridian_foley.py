"""Recreate the optional stereo effects mix for Meridian's listening take."""

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DURATION = 14.4


def render_effects(path):
    """Render the 48 kHz effects stem. NumPy and SciPy are only used offline."""
    import numpy as np
    from scipy.io import wavfile
    from scipy.signal import butter, fftconvolve, sosfilt

    rng = np.random.default_rng(15642)
    rate = 48000
    N = round(DURATION * rate)
    t = np.arange(N) / rate
    mix = np.zeros((2, N))
    wet = np.zeros(N)

    def bandpass(x, lo, hi, order=2):
        return sosfilt(butter(order, [lo, hi], btype="bandpass", fs=rate, output="sos"), x)

    def noise(n, lo, hi, order=2):
        x = bandpass(rng.normal(size=n), lo, hi, order)
        return x / max(1e-8, np.std(x))

    def put(time, x, pan=0, echo=0.36):
        i = round(time * rate)
        j = min(N, i + len(x))
        if j <= i:
            return
        x = x[: j - i]
        mix[:, i:j] += np.sqrt(np.array([1 - pan, 1 + pan])[:, None]) * x
        wet[i:j] += echo * x

    def transient(at, gain, lo, hi, tail, pan=0, echo=0.36, attack=0.0006):
        f = np.arange(round((tail * 6 + attack) * rate)) / rate
        x = noise(len(f), lo, hi) * np.exp(-f / tail) * (1 - np.exp(-f / attack))
        put(at, x * gain, pan, echo)

    def swish(at, gain, dur, lo, hi, pan=0, echo=0.28):
        f = np.arange(round(dur * rate)) / rate
        x = noise(len(f), lo, hi) * np.sin(np.pi * f / dur) ** 1.8
        grit = np.interp(
            f,
            np.arange(0, dur + 0.018, 0.018),
            rng.uniform(0.3, 1.1, len(np.arange(0, dur + 0.018, 0.018))),
        )
        put(at, x * grit * gain * 0.48, pan, echo)

    def metal(at, gain, pan, echo=0.42, tail=0.036):
        # Short, inharmonic rattles from the bail moving against its sockets.
        f = np.arange(round(tail * 6 * rate)) / rate
        x = sum(
            np.exp(-f / (tail * rng.uniform(0.4, 1.2)))
            * np.sin(f * np.pi * 2 * rng.uniform(1670, 9300) + rng.uniform(0, 6.28))
            for j in range(17)
        )
        put(at, x * (1 - np.exp(-f / 0.00034)) * gain / 3, pan, echo)
        transient(at, gain * 1.3, 550, 6700, 0.008, pan, echo)

    def shoe(at, g, pan, rev=0.44):
        swish(at - 0.24, 0.044 * g, 0.33, 180, 1200, pan)
        swish(at - 0.13, 0.032 * g, 0.17, 1100, 3800, pan)
        # Layers of heel, boot body, then the sole arriving on stone.
        transient(at, 0.134 * g, 390, 3100, 0.016, pan, rev)
        transient(at + 0.002, 0.148 * g, 151, 650, 0.024, pan, rev)
        transient(at + 0.001, 0.214 * g, 62, 156, 0.052, pan, rev, 0.003)
        transient(at + 0.008, 0.085 * g, 39, 92, 0.066, pan, rev, 0.006)
        delay = rng.uniform(0.047, 0.081)
        transient(at + delay, 0.077 * g, 174, 1450, 0.025, pan, rev)
        transient(at + delay, 0.068 * g, 100, 345, 0.045, pan, rev)
        swish(at + delay - 0.028, 0.031 * g, 0.181, 450, 5100, pan)
        metal(at + 0.072, 0.012 * g, pan)
        metal(at + 0.109, 0.008 * g, pan)
        swish(at + 0.11, 0.019 * g, 0.33, 340, 2400, pan)

    # Quiet room air, open stone stairwell, intermittent flame texture.
    air = noise(N, 45, 265) * 0.0068 + noise(N, 200, 1100) * 0.0021
    for channel in mix:
        channel += air + 0.0052 * noise(N, 70, 550) + 0.0011 * noise(N, 700, 3600)
        wind = np.interp(
            t,
            [0, 2, 4.25, 5, 6.5, 7.9, 8.4, 9.6, 10.7, 13, 14.4],
            [0.004, 0.007, 0.004, 0.003, 0.007, 0.009, 0.007, 0.005, 0.004, 0.005, 0.003],
        )
        channel += wind * (noise(N, 70, 240) + 0.22 * noise(N, 270, 720))
    close = np.interp(t, [0, 4.4, 5.85, 6.1, 9.4, 11, 14.4], [0.22, 0.58, 0.8, 1, 1, 0.68, 0.17])
    put(0, close * (0.0082 * noise(N, 72, 420) + 0.0019 * noise(N, 750, 3400)), 0, 0.06)
    for i in rng.uniform(0.2, 14, 55):
        transient(
            i,
            close[int(i * rate)] * rng.uniform(0.002, 0.010),
            700,
            8600,
            rng.uniform(0.002, 0.012),
            0.23 if i > 6 else -0.25,
            0.1,
        )
    for args in [
        (1.067, 0.71, -0.07),
        (2.133, 0.81, 0.01),
        (3.20, 0.89, -0.13),
        (4.36, 0.58, -0.02),
        (12.0, 0.79, 0.08),
        (13.067, 0.67, -0.03),
        (14.13, 0.25, 0.12),
    ]:
        shoe(*args)
    # A single unexplained clatter from off screen, with falling debris and a long room return.
    swish(3.72, 0.016, 0.31, 420, 3200, 0.61, 1.12)
    for at, g in [(3.945, 0.109), (4.041, 0.048), (4.099, 0.027), (4.178, 0.012)]:
        transient(at, g, 460, 1850, 0.024, 0.64, 1.43)
        transient(at + 0.004, g * 0.86, 1430, 6100, 0.023, 0.61, 1.2)
        transient(at + 0.001, g * 0.76, 120, 470, 0.045, 0.67, 1.14)
        metal(at + 0.004, g * 0.41, 0.67, 1.6, 0.076)
    # Mail settles. The arm lifts and the brass cage rocks into place.
    for at, g, dur in [
        (4.38, 0.051, 0.30),
        (4.68, 0.019, 0.39),
        (5.00, 0.031, 0.52),
        (5.32, 0.031, 0.67),
        (6.13, 0.013, 0.31),
        (6.46, 0.013, 0.44),
        (8.02, 0.015, 0.52),
        (9.22, 0.021, 0.40),
        (9.54, 0.032, 0.75),
        (10.53, 0.025, 0.49),
        (11.04, 0.017, 0.59),
    ]:
        swish(at, g, dur, 385, 2400, -0.12)
        swish(at + 0.025, g * 0.36, dur, 2200, 7200, -0.05)
    for at, g in [
        (4.48, 0.02),
        (4.509, 0.012),
        (5.135, 0.013),
        (5.239, 0.021),
        (5.308, 0.009),
        (5.83, 0.012),
        (6.032, 0.026),
        (6.108, 0.018),
        (6.153, 0.009),
        (7.27, 0.004),
        (8.52, 0.009),
        (9.46, 0.013),
        (9.549, 0.009),
        (10.174, 0.024),
        (10.236, 0.011),
        (10.381, 0.009),
    ]:
        metal(at, g * 0.77, -0.36 if at < 6 else 0.38)
    # A gravel scuff at the new push-off after the long hold.
    swish(10.67, 0.048, 0.284, 241, 1370, 0.21)
    swish(10.85, 0.029, 0.235, 820, 3700, 0.16)
    # Stereo early reflections and a long, progressively darker diffuse tail.
    for idx in range(2):
        h = np.arange(int(2.6 * rate)) / rate
        ir = noise(len(h), 94, 5600) * np.exp(-h / 0.193) + noise(len(h), 68, 1290) * np.exp(-h / 0.396)
        ir *= np.clip((h - 0.028) / 0.037, 0, 1)
        ir = 0.53 * ir / np.linalg.norm(ir)
        for ms, gain in [(21, 0.23), (43, 0.21), (59, 0.15), (83, 0.12), (117, 0.067), (158, 0.047)]:
            ir[round((ms + rng.uniform(-3, 3)) * rate / 1000)] += gain
        mix[idx] += fftconvolve(wet, ir)[:N]
    mix = bandpass(mix, 34, 15000)
    mix *= np.interp(t, [0, 0.38, 13.82, 14.4], [0, 1, 1, 0])
    mix = np.tanh(mix * 1.8) * 0.9
    wavfile.write(path, rate, np.int16(mix.T * 32767))


def render_movie(capture, output):
    """Copy the camera take unchanged and add the synchronized effects stem."""
    if not capture.is_file():
        raise FileNotFoundError("Run python tools/meridian_tour.py --patrol listen first")
    output.mkdir(parents=True, exist_ok=True)
    stem = output / "listening-foley.wav"
    movie = output / "Meridian-Listening.mp4"
    render_effects(stem)
    subprocess.run(
        [
            "ffmpeg",
            "-loglevel",
            "error",
            "-y",
            "-i",
            capture,
            "-i",
            stem,
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-b:a",
            "224k",
            "-metadata",
            "title=Meridian | The Listening Watchman",
            "-movflags",
            "+faststart",
            movie,
        ],
        check=True,
    )
    return movie


if __name__ == "__main__":
    print(
        render_movie(
            ROOT / "build/lantern-study/meridian/patrol-listen-midnight/Patrol-listen.mp4",
            ROOT / "build/listen",
        )
    )
