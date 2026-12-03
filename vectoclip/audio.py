"""Timestamp-aligned, streaming, non-speech audio features."""
from math import sqrt
from time import perf_counter

import av
import numpy as np

from .media import DecodeHealth, SECOND, timestamp
from .storage import json_string

RATE = 8_000
WINDOW = RATE // 2
WINDOW_US = SECOND // 2
SILENT_RMS = 0.008


class AudioWindows:
    def __init__(self):
        self.data = np.zeros(WINDOW, dtype=np.float32)
        self.valid = np.zeros(WINDOW, dtype=bool)
        self.taper = np.hanning(WINDOW)
        self.bin = None
        self.previous = None

    def finish(self):
        if self.bin is None:
            return None
        count = int(self.valid.sum())
        signal = self.data
        rms = sqrt(float(signal @ signal) / count)
        peak = float(np.abs(signal).max())
        spectrum = np.abs(np.fft.rfft(signal * self.taper))
        spectrum /= max(float(spectrum.sum()), 1e-9)
        sub = signal.reshape(10, -1)
        sub_rms = np.sqrt(np.mean(sub * sub, axis=1))
        onset = float(np.maximum(np.diff(sub_rms), 0).max(initial=0))
        flux = 0.
        if self.previous is not None and self.bin == self.previous[0] + 1:
            _, old_rms, old_spectrum = self.previous
            onset = max(onset, rms - old_rms)
            flux = float(np.maximum(spectrum - old_spectrum, 0).sum())
        self.previous = self.bin, rms, spectrum
        return (self.bin, rms, peak, flux, onset, float((sub_rms < SILENT_RMS).mean()),
                count / WINDOW)

    def add(self, sample, data):
        offset = max(0, -sample)
        while offset < len(data):
            position = sample + offset
            index, slot = divmod(position, WINDOW)
            size = min(len(data) - offset, WINDOW - slot)
            if self.bin is not None and index < self.bin:
                offset += size
                continue
            if index != self.bin:
                finished = self.finish()
                self.data.fill(0)
                self.valid.fill(False)
                self.bin = index
                if finished is not None:
                    yield finished
            self.data[slot:slot + size] = data[offset:offset + size]
            self.valid[slot:slot + size] = True
            offset += size


def analyze_audio(connection, job_id, path, media, duration, check, report):
    start = perf_counter()
    index = media["audio_stream"]
    with connection:
        connection.execute("DELETE FROM audio WHERE job=?", (job_id,))
    if index is None:
        info = {"state": "missing", "windows": 0, "processing_s": 0}
    else:
        health = DecodeHealth()
        windows = AudioWindows()
        queued = []
        count = 0

        def commit():
            nonlocal count
            check()
            if queued:
                with connection:
                    connection.executemany("INSERT INTO audio VALUES (?, ?, ?, ?, ?, ?, ?, ?)", queued)
                count += len(queued)
                report("audio", (queued[-1][1] + 1) * WINDOW_US, duration, windows=count)
                queued.clear()

        def add(frame):
            time = timestamp(frame)
            if time is None:
                health.bad_timestamps += 1
                return
            sample = round((time - media["origin_us"]) * RATE / SECOND)
            length = min(frame.samples, round(duration * RATE / SECOND) - sample)
            data = frame.to_ndarray().reshape(-1)[:max(0, length)]
            if not np.isfinite(data).all():
                health.errors += 1
                return
            for row in windows.add(sample, data):
                queued.append((job_id, *row))
                if len(queued) >= 64:
                    commit()

        with av.open(str(path)) as container:
            stream = container.streams[index]
            resampler = av.AudioResampler(format="fltp", layout="mono", rate=RATE)
            try:
                for frame in health.frames(container, stream, check):
                    check()
                    for output in resampler.resample(frame):
                        add(output)
                for output in resampler.resample(None):
                    add(output)
            except av.FFmpegError as error:
                health.terminal_error = str(error)
        last = windows.finish()
        if last is not None:
            queued.append((job_id, *last))
        commit()
        info = {"state": ("partial" if health.errors or health.bad_timestamps or health.terminal_error
                          else "available" if count else "unreadable"),
                "windows": count, "processing_s": perf_counter() - start,
                "invalid_timestamps": health.bad_timestamps, "decode_errors": health.errors,
                "decode_failure": health.terminal_error}
    with connection:
        connection.execute("UPDATE jobs SET audio_done=1, audio_info=? WHERE id=?",
                           (json_string(info), job_id))
