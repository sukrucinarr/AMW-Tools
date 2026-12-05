"""Lightweight tests for the MiniMax Music 3.0 ComfyUI node helpers.

These do not call the live MuAPI endpoint; they check payload construction,
validation, and response parsing in isolation.
"""

import unittest

import minimax_music_3_nodes as nodes


class TestPayloadBuilding(unittest.TestCase):
    def test_generate_rejects_short_lyrics(self):
        node = nodes.MiniMaxMusic3Generate()
        with self.assertRaises(ValueError):
            node.run(
                prompt="lofi",
                lyrics="short",
                is_instrumental=True,
                bitrate=256000,
                sample_rate=44100,
                api_key="dummy",
            )

    def test_audio_url_dict_output(self):
        result = {"status": "completed", "output": {"audio": "https://example.com/song.mp3"}}
        self.assertEqual(nodes._audio_url(result), "https://example.com/song.mp3")

    def test_audio_url_string_output(self):
        result = {"status": "completed", "output": "https://example.com/song.mp3"}
        self.assertEqual(nodes._audio_url(result), "https://example.com/song.mp3")

    def test_audio_url_missing(self):
        result = {"status": "completed", "output": {}}
        self.assertEqual(nodes._audio_url(result), "")

    def test_load_api_key_uses_input(self):
        self.assertEqual(nodes._load_api_key("  my-key  "), "my-key")


if __name__ == "__main__":
    unittest.main()
