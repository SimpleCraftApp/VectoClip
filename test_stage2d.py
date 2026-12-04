"""Media invariants and optional integration tests against a supplied FFmpeg build."""
from itertools import islice
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase, skipUnless
from unittest.mock import patch
import os

import av
import numpy as np

from stage2d_fixtures import generate
from vectoclip import export_queue
from vectoclip.engine import identify
from vectoclip.export_media import decoded, frame_hash, interval, run_precise, run_quick, select_tracks
from vectoclip.imaging import analysis_frame
from vectoclip.media import DecodeHealth
from vectoclip.media_backend import Backend, inspect, progress_seconds, video_stream
from vectoclip.media_preview import proxy, thumbnail


def check():
    pass


class Control:
    check = staticmethod(check)
    report = staticmethod(lambda *args, **kwargs: None)


def signal_times(path):
    sound, picture = None, None
    with av.open(str(path)) as container:
        for packet in container.demux(video=0, audio=0):
            for frame in packet.decode():
                if packet.stream.type == "audio" and sound is None:
                    samples = frame.to_ndarray()[0]
                    above = np.flatnonzero(np.abs(samples) > .2)
                    if len(above):
                        sound = frame.time + int(above[0]) / frame.sample_rate
                elif packet.stream.type == "video" and picture is None:
                    if frame.to_ndarray(format="gray").mean() > 160:
                        picture = frame.time
    return sound, picture


class MediaUnitTests(TestCase):
    def test_encoder_no_timestamp_sentinel_is_not_progress(self):
        self.assertIsNone(progress_seconds("out_time_us=9223372036851826000"))
        self.assertIsNone(progress_seconds("out_time_us=9223372036851826"))
        self.assertIsNone(progress_seconds("out_time_us=N/A"))
        self.assertEqual(progress_seconds("out_time_us=1250000"), 1.25)

    def test_theora_empty_repeat_does_not_flush_decode(self):
        skipped = SimpleNamespace(size=0, pts=2)
        packet = SimpleNamespace(size=22, pts=3, decode=lambda: ("frame",))
        eof = SimpleNamespace(size=0, pts=None, decode=lambda: ("flush",))
        stream = SimpleNamespace(codec_context=SimpleNamespace(name="theora"))
        container = SimpleNamespace(demux=lambda selected: iter((skipped, packet, eof)))
        self.assertEqual(list(DecodeHealth().frames(container, stream, check)), ["frame", "flush"])

    def test_intervals_reject_nonfinite_and_out_of_bounds(self):
        for start, end in ((-1, 2), (2, 2), (0, float("inf")), (0, 4.2)):
            with self.subTest(start=start, end=end), self.assertRaises(ValueError):
                interval(start, end, 4.)
        self.assertEqual(interval(.125, 2.375, 4.), (.125, 2.375))

    def test_publication_collision_preserves_user_file(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            stage, final = root / "stage.mp4", root / "final.mp4"
            stage.write_bytes(b"staging")
            final.write_bytes(b"user file")
            with self.assertRaises(FileExistsError):
                export_queue.no_replace(stage, final)
            self.assertEqual(final.read_bytes(), b"user file")
            self.assertEqual(stage.read_bytes(), b"staging")


@skipUnless(os.getenv("VECTOCLIP_TEST_FFMPEG") and os.getenv("VECTOCLIP_TEST_FFPROBE"),
            "Set both media executable paths to run Stage 2D integration tests")
class MediaIntegrationTests(TestCase):
    @classmethod
    def setUpClass(cls):
        folder = TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.root = Path(folder.name)
        cls.backend = Backend.load({"ffmpeg": os.environ["VECTOCLIP_TEST_FFMPEG"],
                                   "ffprobe": os.environ["VECTOCLIP_TEST_FFPROBE"],
                                   "temporary": cls.root / "temp"})
        generate(cls.backend, cls.root, small=True)

    def precise(self, name, target, start=.43, end=2.62, **options):
        source = self.root / name
        details = inspect(self.backend, source, None, check)
        profile = dict(export_queue.DEFAULT_PROFILE, **options)
        return run_precise(self.backend, source, details, start, end, select_tracks(details, "audio", profile["audio"]),
                           self.root / target, profile, check, lambda _: None)

    def test_container_matrix_and_unreadable_media(self):
        for name, codec in (("h264-tracks.mp4", "h264"), ("rotated.mov", "h264"), ("offset.ts", "h264"),
                            ("mpeg4.avi", "mpeg4"), ("vp8.webm", "vp8"), ("vp9.webm", "vp9"),
                            ("av1.webm", "av1"), ("vfr.mkv", "h264"), ("truncated.ts", "h264")):
            with self.subTest(name=name):
                details = inspect(self.backend, self.root / name, None, check)
                self.assertEqual(video_stream(details)["codec_name"], codec)
                self.assertEqual(details["decode"]["state"], "first_frame_verified")
        dual = inspect(self.backend, self.root / "two-video.mkv", 1, check)
        self.assertEqual(dual["video_stream"], 1)
        with self.assertRaises(RuntimeError):
            inspect(self.backend, self.root / "broken.mp4", None, check)

    def test_copy_reuses_frame_content_and_keeps_tracks(self):
        source = self.root / "h264-subtitle.mkv"
        info = inspect(self.backend, source, None, check)
        audios, subtitles = select_tracks(info, "audio", "all"), select_tracks(info, "subtitle", "all")
        out = self.root / "test-mux.mkv"
        result = run_quick(self.backend, source, info, 1.2, 3.2, audios, subtitles, out,
                           export_queue.DEFAULT_PROFILE, check, lambda _: None)
        self.assertEqual(result["aligned_s"], [1., 4.])
        self.assertEqual(len(result["validation"]["audio"]), 2)
        with av.open(str(source)) as original, av.open(str(out)) as copied:
            actual = [frame_hash(frame) for frame in copied.decode(video=0)]
            selected = (frame for frame in original.decode(video=0) if frame.time >= result["actual_s"][0])
            expected = [frame_hash(frame) for frame in islice(selected, len(actual))]
            self.assertEqual(actual, expected)

    def test_precise_vfr_rotation_pts_offset_and_sync(self):
        for source in ("vfr.mkv", "rotated.mov", "offset.ts"):
            with self.subTest(source=source):
                name = "clip-" + source.replace(".", "-") + ".mp4"
                result = self.precise(source, name)
                self.assertTrue(.43 <= result["actual_source_frames_s"][0] < .56)
                if source == "rotated.mov":
                    out = inspect(self.backend, self.root / name, None, check)
                    stream = video_stream(out)
                    self.assertEqual((stream["width"], stream["height"]), (180, 320))
        self.precise("sync.mp4", "sync-clipped.mp4")
        sound, picture = signal_times(self.root / "sync-clipped.mp4")
        self.assertAlmostEqual(sound, .57, delta=.033)
        self.assertAlmostEqual(picture, sound, delta=.033)
        aligned = self.precise("sync.mp4", "sync-frame-aligned.mp4", start=.5, end=2.5)
        self.assertEqual(aligned["validation"]["video"]["frames"], 60)
        sound, picture = signal_times(self.root / "sync-frame-aligned.mp4")
        self.assertAlmostEqual(sound, .5, delta=.033)
        self.assertAlmostEqual(picture, sound, delta=.033)
        self.precise("anamorphic.mkv", "anamorphic-clipped.mkv")
        out = inspect(self.backend, self.root / "anamorphic-clipped.mkv", None, check)
        self.assertEqual(video_stream(out)["sample_aspect_ratio"], "4:3")
        self.assertEqual(out["video"]["color"]["color_range"], "pc")

    def test_hdr_tags_preservation_and_display_conversion(self):
        for name, tag in (("hdr10.mkv", "hdr10-pq"), ("hlg.mkv", "hlg")):
            with self.subTest(name=name):
                source = self.root / name
                with av.open(str(source)) as container:
                    frame = next(container.decode(video=0))
                    image = analysis_frame(frame, 192, av.video.reformatter.VideoReformatter())
                    self.assertGreater(np.asarray(image).std(), 10)
                out = "kept-" + name
                self.precise(name, out, codec="hevc")
                self.assertEqual(inspect(self.backend, self.root / out, None, check)["video"]["hdr"], tag)
        self.precise("hdr10.mkv", "sdr.mp4", color="sdr")
        self.assertEqual(inspect(self.backend, self.root / "sdr.mp4", None, check)["video"]["color"]["color_transfer"],
                         "bt709")

    def test_batch_resumes_after_publication_and_montage_preserves_order(self):
        source = self.root / "h264-tracks.mp4"
        plan = {"items": [{"output": str(self.root / "test-short.mp4"), "clips": [[.5, 1.5]]},
                          {"output": str(self.root / "test-montage.mp4"), "clips": [[4., 5.], [1., 2.5]]}],
                "profile": {"audio": "all"}}
        with export_queue.queue_db(self.root / "test-queue.sqlite3") as database:
            job = export_queue.enqueue(database, self.backend, source, plan, check)
            publish = export_queue.publish

            def disconnect(db, item, check):
                if item["position"] == 1:
                    raise SystemExit("interrupted after validation")
                publish(db, item, check)

            with patch.object(export_queue, "publish", disconnect), self.assertRaises(SystemExit):
                export_queue.run(database, self.backend, job, Control())
            snapshot = export_queue.status(database, job)
            self.assertEqual([i["state"] for i in snapshot["items"]], ["complete", "ready"])
            original = (self.root / "test-short.mp4").stat().st_mtime_ns
            result = export_queue.run(database, self.backend, job, Control(), resume=True)
            self.assertEqual(result["state"], "complete")
            self.assertEqual(original, (self.root / "test-short.mp4").stat().st_mtime_ns)
            montage = result["items"][1]["result"]
            self.assertEqual(montage["requested_s"], [[4., 5.], [1., 2.5]])
            self.assertAlmostEqual(montage["validation"]["duration_s"], 2.5, delta=.05)

    def test_preview_reuse_keeps_source_clock(self):
        source = self.root / "vfr.mkv"
        params = (self.backend, source, None, .51, 1.88, 240, self.root / "proxies",
                  16 * 1048576, check, lambda _: None)
        result = proxy(*params)
        self.assertEqual(result, proxy(*params))
        self.assertGreaterEqual(result["mapping"]["source_first_s"], .51)
        self.assertEqual(result["source_sha256"], identify(source, check)[0])
        frame = thumbnail(source, None, .51, 200, self.root / "thumbnails", 16 * 1048576, check)
        self.assertEqual(frame["actual_s"], result["mapping"]["source_first_s"])
        self.assertTrue(decoded(Path(result["path"]), check)["video"]["frames"])
