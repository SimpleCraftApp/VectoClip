"""Persistent editor state, local feedback, naming and bounded waveform contracts."""
import sqlite3
import unittest

from vectoclip.editorial_project import editor_state, envelope, feedback, output_name


class EditingTests(unittest.TestCase):
    def test_old_edits_upgrade_without_replacing_proposals(self):
        edit = {"id": "edited", "origin_id": "raw", "start_s": .531829, "end_s": 1.81, "category": "action",
                "decision": "useful", "name": "Edited", "notes": "Preserve the take."}
        original = {"id": "raw", "start_s": .4, "end_s": 2, "category": "cinematic"}
        state = editor_state({"edits": [edit], "order": ["edited"], "inPoint": .25}, 3)
        record = feedback({"source": "C:/Test/movie.mp4", "source_sha256": "source", "probe": {"video_stream": 0},
                           "editor": state}, {"ranked": [original]}, {"model": {"name": "CLIP"}})
        self.assertEqual(record["decisions"][0]["start_s"], .531829)
        self.assertEqual(record["decisions"][0]["proposal"], original)
        self.assertEqual(record["source_sha256"], "source")
        self.assertEqual(state["order"], ["edited"])
        with self.assertRaises(ValueError):
            editor_state({"edits": [edit, edit]})

    def test_waveform_buckets_are_local_and_bounded(self):
        with sqlite3.connect(":memory:") as connection:
            connection.execute("CREATE TABLE audio(job, bin INTEGER, peak REAL, PRIMARY KEY(job,bin))")
            connection.executemany("INSERT INTO audio VALUES('known',?,?)", ((i, .25) for i in range(24_000)))
            result = envelope(connection, "known", 0, 12_000)
            self.assertLessEqual(len(result["peaks"]), 192)
            self.assertTrue(all(peak == .25 for peak in result["peaks"]))
            self.assertEqual(envelope(connection, "another", 0, 100)["peaks"], [])

    def test_filename_templates_do_not_create_nested_paths(self):
        self.assertEqual(output_name("{project}-{index}-{clip}", "星", "旅/先", 3, "unused"), "星-03-旅_先")
        for template in ("{project.foo}", "{clip!r}", "CON"):
            with self.assertRaises(ValueError):
                output_name(template, "Project", "Clip", 1, "unused")
