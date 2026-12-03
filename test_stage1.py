from fractions import Fraction
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

import av
import numpy as np

from fixture import create, draw_scene
from vectoclip.audio import AudioWindows, RATE
from vectoclip.engine import analyze, rerank
from vectoclip.media import SECOND
from vectoclip.scoring import categories
from vectoclip.storage import project
from vectoclip.temporal import motion_features


class TestProvider:
    """Deterministic embeddings for storage integration tests only."""

    signature = {"model": "test", "dimension": 2}
    setup_s = 0.

    def __init__(self):
        self.images_seen = 0
        self.texts_seen = 0

    def images(self, images):
        self.images_seen += len(images)
        return np.tile([1., 0.], (len(images), 1)), 0., 0.

    def texts(self, prompts):
        self.texts_seen += len(prompts)
        return np.array([[1., 0.] if "highlight" in prompt else [0., 1.] for prompt in prompts])

    def evidence(self):
        return {"backend": "test"}


CONFIG = dict(interval_us=500_000, min_interval_us=250_000, batch=3,
              max_edge=224, cut_threshold=.22, video_stream=None)
SEARCH = categories("custom", ["highlight"]), "full", 20, 1., 1.5


def noop(*_, **__):
    pass


def run(db, media, output, provider, report=noop, check=noop, config=CONFIG):
    with project(db) as connection:
        return analyze(connection, media, config, provider, True, SEARCH, output, check, report)


def fail_after_checkpoint(stage, *_args, **details):
    if stage == "video" and details["samples"] == 3:
        os._exit(91)


def make_vfr_audio(destination):
    with av.open(str(destination), "w") as output:
        video = output.add_stream("mpeg4", rate=20)
        video.width, video.height, video.pix_fmt = 320, 180, "yuv420p"
        video.codec_context.time_base = Fraction(1, 1000)
        audio = output.add_stream("pcm_s16le", rate=RATE, layout="mono")
        times = (0, 50, 200, 450, 500, 750, 1000, 1250, 1500)
        for time in times:
            frame = av.VideoFrame.from_image(draw_scene(0 if time < 500 else 2, 0))
            frame.pts, frame.time_base = time, Fraction(1, 1000)
            output.mux(video.encode(frame))
        output.mux(video.encode(None))
        data = np.zeros((1, RATE), dtype=np.int16)
        data[0, 3200:] = (np.sin(np.arange(RATE - 3200) * .2) * 20_000).astype(np.int16)
        frame = av.AudioFrame.from_ndarray(data, format="s16", layout="mono")
        frame.pts, frame.time_base, frame.sample_rate = 1600, Fraction(1, RATE), RATE
        output.mux(audio.encode(frame))
        output.mux(audio.encode(None))


class Stage1Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.media = self.root / "original.mp4"
        self.db = self.root / "project.sqlite3"
        self.output = self.root / "result.json"
        self.provider = TestProvider()

    def test_crash_recovery_matches_clean_pass_and_reranks_offline(self):
        create(self.media, cycles=2)
        process = subprocess.run(
            [sys.executable, __file__, "--crash", str(self.db), str(self.media), str(self.output)],
            cwd=Path(__file__).resolve().parent, timeout=20)
        self.assertEqual(process.returncode, 91)
        self.assertFalse(self.output.exists())
        with project(self.db, writable=False) as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM frames").fetchone()[0], 3)
        resumed = run(self.db, self.media, self.output, self.provider)
        clean = run(self.root / "clean.sqlite3", self.media, self.root / "clean.json", TestProvider())
        self.assertTrue(resumed["run"]["resumed"])
        self.assertEqual(resumed["run"]["new_visual_samples"], clean["samples"] - 3)
        self.assertEqual(resumed["candidates"], clean["candidates"])
        self.media.unlink()
        query = (categories("custom", ["another highlight"]), "visual", 20, 1., 1.5)
        provider = TestProvider()
        with project(self.db) as connection:
            result = rerank(connection, resumed["job_id"], lambda _: provider,
                            query, self.output, noop, noop)
        self.assertEqual(result["run"]["new_visual_samples"], 0)
        self.assertEqual(provider.images_seen, 0)
        self.assertEqual(provider.texts_seen, 1)

    def test_cooperative_cancellation_keeps_previous_output(self):
        create(self.media)
        self.output.write_text("previous")
        canceled = False

        def progress(stage, *_args, **_kwargs):
            nonlocal canceled
            if stage == "video":
                canceled = True

        def check():
            if canceled:
                raise KeyboardInterrupt

        with self.assertRaises(KeyboardInterrupt):
            run(self.db, self.media, self.output, self.provider, progress, check)
        self.assertEqual(self.output.read_text(), "previous")
        with project(self.db, writable=False) as connection:
            self.assertEqual(connection.execute("SELECT state FROM jobs").fetchone()[0], "canceled")
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM frames").fetchone()[0], 3)

    def test_vfr_preserves_exact_source_pts_and_audio_alignment(self):
        path = self.root / "vfr.mkv"
        make_vfr_audio(path)
        result = run(self.db, path, self.output, self.provider,
                     config=dict(CONFIG, interval_us=100_000, min_interval_us=100_000))
        self.assertEqual(result["media"]["origin_us"], 0)
        self.assertEqual(result["audio"]["state"], "available")
        with project(self.db, writable=False) as connection:
            frames = connection.execute("SELECT time,pts,time_base FROM frames ORDER BY time").fetchall()
            times = [row["time"] for row in frames]
            self.assertIn(200_000, times)
            self.assertIn(450_000, times)
            for time, pts, base in frames:
                self.assertEqual(time, round(pts * Fraction(base) * SECOND))
            audio = connection.execute("SELECT bin,rms,coverage FROM audio ORDER BY bin").fetchall()
            self.assertEqual(audio[0]["bin"], 0)
            self.assertAlmostEqual(audio[0]["coverage"], .6, places=2)
            self.assertLess(audio[0]["rms"], audio[1]["rms"])

    def test_corrupt_embedding_and_source_change_invalidate_cache(self):
        create(self.media)
        original = run(self.db, self.media, self.output, self.provider)
        with project(self.db) as connection, connection:
            connection.execute("UPDATE frames SET embedding=X'0000' WHERE time=0")
        repaired = run(self.db, self.media, self.output, self.provider)
        self.assertTrue(repaired["run"]["rebuilt_cache"])
        self.assertEqual(original["candidates"], repaired["candidates"])
        variant = self.root / "alternate.mp4"
        create(variant, cycles=2)
        shutil.copyfile(variant, self.media)
        changed = run(self.db, self.media, self.output, self.provider)
        self.assertNotEqual(original["job_id"], changed["job_id"])
        self.assertFalse(changed["run"]["video_cache_hit"])

    def test_rejects_invalid_media_and_allows_subsequent_job(self):
        self.media.write_bytes(b"INVALID VIDEO")
        with self.assertRaises(av.FFmpegError):
            run(self.db, self.media, self.output, self.provider)
        create(self.media)
        self.assertEqual(run(self.db, self.media, self.output, self.provider)["media"]["partial"], False)

    def test_truncated_container_reports_partial_result(self):
        complete = self.root / "complete.mkv"
        damaged = self.root / "truncated.mkv"
        create(complete, cycles=4)
        data = complete.read_bytes()
        damaged.write_bytes(data[:len(data) // 2])
        result = run(self.db, damaged, self.output, self.provider)
        self.assertTrue(result["media"]["partial"])
        self.assertGreater(result["samples"], 0)
        self.assertLess(result["media"]["duration_s"], 47.)

    def test_different_sampling_parameters_use_different_cache_keys(self):
        create(self.media)
        original = run(self.db, self.media, self.output, self.provider)
        changed = run(self.db, self.media, self.output, self.provider,
                      config=dict(CONFIG, interval_us=1_000_000))
        self.assertNotEqual(original["job_id"], changed["job_id"])
        self.assertFalse(changed["run"]["video_cache_hit"])

    def test_motion_translation_and_audio_onset(self):
        image = np.zeros((27, 48), dtype=np.int16)
        image[4:20, 10:23] = 200
        change, residual, translation = motion_features(image, np.roll(image, 2, axis=1))
        self.assertGreater(change, 0.)
        self.assertEqual(residual, 0.)
        self.assertAlmostEqual(change, translation)
        windows = AudioWindows()
        signal = np.r_[np.zeros(4000), np.ones(4000) * .3].astype(np.float32)
        first, = list(windows.add(0, signal))
        second = windows.finish()
        self.assertEqual(first[5], 1.)
        self.assertGreater(second[4], .25)


if __name__ == "__main__":
    if len(sys.argv) == 5 and sys.argv[1] == "--crash":
        run(*(Path(value) for value in sys.argv[2:]), TestProvider(), fail_after_checkpoint)
    else:
        unittest.main()
