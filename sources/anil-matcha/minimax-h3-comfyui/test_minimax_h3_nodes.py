import unittest
from unittest.mock import patch

try:
    import torch
except ModuleNotFoundError:
    torch = None


if torch is None:

    @unittest.skip("Contract tests require the PyTorch runtime bundled with ComfyUI.")
    class MiniMaxH3NodeContractTests(unittest.TestCase):
        def test_comfyui_runtime_is_available(self):
            pass

else:
    from minimax_h3_nodes import (
        MiniMaxH3ImageToVideo,
        MiniMaxH3ReferenceToVideo,
        MiniMaxH3TextToVideo,
    )


    class MiniMaxH3NodeContractTests(unittest.TestCase):
        @patch("minimax_h3_nodes._first_frame", return_value=torch.zeros(1, 2, 2, 3))
        @patch("minimax_h3_nodes._poll", return_value={"video": "https://video.test/t2v.mp4"})
        @patch("minimax_h3_nodes._submit", return_value="t2v-request")
        def test_text_to_video_uses_current_endpoint_and_payload(self, submit, _poll, _frame):
            result = MiniMaxH3TextToVideo().run(
                "A cinematic sunrise",
                "9:16",
                "2k",
                10,
                api_key="test-key",
            )

            self.assertEqual(result[0], "https://video.test/t2v.mp4")
            key, endpoint, payload = submit.call_args.args
            self.assertEqual(key, "test-key")
            self.assertEqual(endpoint, "minimax-h3-text-to-video")
            self.assertEqual(
                payload,
                {
                    "prompt": "A cinematic sunrise",
                    "aspect_ratio": "9:16",
                    "resolution": "2k",
                    "duration": 10,
                },
            )

        @patch("minimax_h3_nodes._upload_image", return_value="https://image.test/source.jpg")
        @patch("minimax_h3_nodes._first_frame", return_value=torch.zeros(1, 2, 2, 3))
        @patch("minimax_h3_nodes._poll", return_value={"outputs": ["https://video.test/i2v.mp4"]})
        @patch("minimax_h3_nodes._submit", return_value="i2v-request")
        def test_image_to_video_uploads_one_source_image(self, submit, _poll, _frame, upload):
            image = torch.zeros(1, 2, 2, 3)
            MiniMaxH3ImageToVideo().run(
                "Animate the image",
                "2k",
                5,
                api_key="test-key",
                image=image,
            )

            upload.assert_called_once_with("test-key", image)
            self.assertEqual(submit.call_args.args[1], "minimax-h3-image-to-video")
            self.assertEqual(
                submit.call_args.args[2],
                {
                    "prompt": "Animate the image",
                    "image_url": "https://image.test/source.jpg",
                    "resolution": "2k",
                    "duration": 5,
                },
            )

        @patch("minimax_h3_nodes._first_frame", return_value=torch.zeros(1, 2, 2, 3))
        @patch("minimax_h3_nodes._poll", return_value={"outputs": ["https://video.test/r2v.mp4"]})
        @patch("minimax_h3_nodes._submit", return_value="r2v-request")
        def test_reference_to_video_uses_reference_field_names(self, submit, _poll, _frame):
            MiniMaxH3ReferenceToVideo().run(
                "Create a cinematic product reveal",
                "16:9",
                "2k",
                15,
                api_key="test-key",
                image_url_1="https://image.test/product.jpg",
                video_url_1="https://video.test/motion.mp4",
                audio_url_1="https://audio.test/atmosphere.mp3",
            )

            self.assertEqual(submit.call_args.args[0], "test-key")
            self.assertEqual(submit.call_args.args[1], "minimax-h3-reference-to-video")
            self.assertEqual(
                submit.call_args.args[2],
                {
                    "prompt": "Create a cinematic product reveal",
                    "reference_images": ["https://image.test/product.jpg"],
                    "reference_videos": ["https://video.test/motion.mp4"],
                    "reference_audios": ["https://audio.test/atmosphere.mp3"],
                    "aspect_ratio": "16:9",
                    "resolution": "2k",
                    "duration": 15,
                },
            )

        @patch("minimax_h3_nodes._submit")
        def test_reference_to_video_requires_visual_reference(self, submit):
            with self.assertRaisesRegex(ValueError, "at least one reference IMAGE"):
                MiniMaxH3ReferenceToVideo().run(
                    "Create a video",
                    "16:9",
                    "2k",
                    5,
                    api_key="test-key",
                    audio_url_1="https://audio.test/only.mp3",
                )
            submit.assert_not_called()


if __name__ == "__main__":
    unittest.main()
