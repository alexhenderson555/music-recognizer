#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Минимальные тесты ядра (без захвата аудио)."""

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from music_recognizer import (  # noqa: E402
    MusicDatabase,
    MusicRecognizer,
    compute_track_dedupe_key,
    parse_shazam_track_meta,
)


class TestDedupe(unittest.TestCase):
    def test_dedupe_key_stable(self):
        a = compute_track_dedupe_key("  Hello ", " World ")
        b = compute_track_dedupe_key("hello", "world")
        self.assertEqual(a, b)

    def test_fingerprint_similar(self):
        import numpy as np

        x = np.random.randn(16000).astype("float32")
        a = MusicRecognizer.compute_audio_hash(x)
        b = MusicRecognizer.compute_audio_hash(x.copy())
        self.assertIsNotNone(a)
        self.assertEqual(a, b)
        self.assertTrue(MusicRecognizer._fingerprints_similar(a, b))


class TestExport(unittest.TestCase):
    def test_csv_json_m3u(self):
        fd, path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        try:
            db = MusicDatabase(db_path=path)
            db.add_track(
                {
                    "title": "T",
                    "artist": "A",
                    "album": "",
                    "spotify_url": "",
                    "soundcloud_url": "",
                    "youtube_music_url": "https://example.com/y",
                    "monochrome_url": "",
                    "cover_art_url": "",
                }
            )
            pcsv = path + ".csv"
            pjson = path + ".json"
            pm3u = path + ".m3u"
            self.assertEqual(db.export_csv(pcsv), 1)
            self.assertEqual(db.export_json(pjson), 1)
            self.assertEqual(db.export_m3u(pm3u), 1)
            self.assertTrue(os.path.getsize(pcsv) > 10)
        finally:
            for p in (path, path + ".csv", path + ".json", path + ".m3u"):
                try:
                    os.unlink(p)
                except OSError:
                    pass


class TestShazamMeta(unittest.TestCase):
    def test_parse_cover(self):
        album, cover = parse_shazam_track_meta(
            {
                "sections": [
                    {
                        "type": "SONG",
                        "metadata": [{"title": "Album", "text": "My Album"}],
                    }
                ],
                "images": {"coverart": "https://example.com/c.jpg"},
            }
        )
        self.assertEqual(album, "My Album")
        self.assertIn("example.com", cover)


if __name__ == "__main__":
    unittest.main()
