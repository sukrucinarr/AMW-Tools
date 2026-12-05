import unittest
from unittest.mock import patch

try:
    import torch
except ModuleNotFoundError:
    torch = None


if torch is None:

    @unittest.skip("Contract tests require the PyTorch runtime bundled with ComfyUI.")
    class Flux3NodeContractTests(unittest.TestCase):
        def test_comfyui_runtime_is_available(self):
            pass

else:
    from flux_3_nodes import (
        Flux3Dev,
        Flux3ImageToImage,
        Flux3ImageToVideo,
        Flux3StartEndToVideo,
        Flux3TextToImage,
        Flux3TextToVideo,
        Flux3TextToVideoDraft,
        Flux3VideoExtend,
        Flux3VideoExtendDraft,
        Flux3VideoUpscaler,
        _output_value,
    )

    _IMAGE = torch.zeros(1, 2, 2, 3)
    _OUTPUT_IMAGE = torch.zeros(1, 2, 2, 3)
    _OUTPUT_FRAME = torch.zeros(1, 2, 2, 3)

    class Flux3NodeContractTests(unittest.TestCase):
        def test_polling_envelope_url_is_not_treated_as_media(self):
            self.assertIsNone(
                _output_value(
                    {
                        "status": "processing",
                        "output": {"urls": {"get": "https://api.test/prediction"}},
                    }
                )
            )
            self.assertEqual(
                _output_value(
                    {"status": "completed", "output": {"outputs": ["https://cdn.test/image.png"]}}
                ),
                "https://cdn.test/image.png",
            )

        @patch("flux_3_nodes._download_image", return_value=_OUTPUT_IMAGE)
        @patch("flux_3_nodes._poll", return_value={"outputs": ["https://image.test/t2i.png"]})
        @patch("flux_3_nodes._submit", return_value="t2i-request")
        def test_text_to_image_uses_current_endpoint_and_payload(self, submit, _poll, _download):
            result = Flux3TextToImage().run(
                "A cinematic sunrise",
                "16:9",
                "4k",
                api_key="test-key",
            )

            self.assertIs(result[0], _OUTPUT_IMAGE)
            self.assertEqual(result[1], "https://image.test/t2i.png")
            self.assertEqual(submit.call_args.args[0], "test-key")
            self.assertEqual(submit.call_args.args[1], "flux-3-text-to-image")
            self.assertEqual(
                submit.call_args.args[2],
                {
                    "prompt": "A cinematic sunrise",
                    "aspect_ratio": "16:9",
                    "resolution": "4k",
                },
            )

        @patch("flux_3_nodes._download_image", return_value=_OUTPUT_IMAGE)
        @patch("flux_3_nodes._poll", return_value={"output": {"image": "https://image.test/dev.png"}})
        @patch("flux_3_nodes._submit", return_value="dev-request")
        def test_dev_uses_the_dedicated_endpoint(self, submit, _poll, _download):
            Flux3Dev().run("Fast product draft", "1:1", "1k", api_key="test-key")

            self.assertEqual(submit.call_args.args[1], "flux-3-dev")
            self.assertEqual(
                submit.call_args.args[2],
                {
                    "prompt": "Fast product draft",
                    "aspect_ratio": "1:1",
                    "resolution": "1k",
                },
            )

        @patch("flux_3_nodes._download_image", return_value=_OUTPUT_IMAGE)
        @patch("flux_3_nodes._poll", return_value={"outputs": ["https://image.test/i2i.png"]})
        @patch("flux_3_nodes._submit", return_value="i2i-request")
        @patch("flux_3_nodes._upload_image", side_effect=["https://image.test/ref-1.png"])
        def test_image_to_image_sends_images_list(self, upload, submit, _poll, _download):
            Flux3ImageToImage().run(
                "Keep the subject and change the background",
                "3:2",
                "2k",
                api_key="test-key",
                image_1=_IMAGE,
                image_url_2="https://image.test/ref-2.png",
            )

            upload.assert_called_once_with("test-key", _IMAGE)
            self.assertEqual(submit.call_args.args[1], "flux-3-image-to-image")
            self.assertEqual(
                submit.call_args.args[2],
                {
                    "prompt": "Keep the subject and change the background",
                    "images_list": [
                        "https://image.test/ref-1.png",
                        "https://image.test/ref-2.png",
                    ],
                    "aspect_ratio": "3:2",
                    "resolution": "2k",
                },
            )

        @patch("flux_3_nodes._first_frame", return_value=_OUTPUT_FRAME)
        @patch("flux_3_nodes._poll", return_value={"outputs": ["https://video.test/t2v.mp4"]})
        @patch("flux_3_nodes._submit", return_value="t2v-request")
        def test_text_to_video_sends_native_audio_toggle(self, submit, _poll, _frame):
            result = Flux3TextToVideo().run(
                "A drone shot over a glowing forest",
                "21:9",
                "1080p",
                10,
                False,
                api_key="test-key",
            )

            self.assertEqual(result[0], "https://video.test/t2v.mp4")
            self.assertEqual(submit.call_args.args[1], "flux-3-text-to-video")
            self.assertEqual(
                submit.call_args.args[2],
                {
                    "prompt": "A drone shot over a glowing forest",
                    "aspect_ratio": "21:9",
                    "resolution": "1080p",
                    "duration": 10,
                    "generate_audio": False,
                },
            )

        @patch("flux_3_nodes._first_frame", return_value=_OUTPUT_FRAME)
        @patch("flux_3_nodes._poll", return_value={"output": {"video": "https://video.test/i2v.mp4"}})
        @patch("flux_3_nodes._submit", return_value="i2v-request")
        @patch("flux_3_nodes._upload_image", return_value="https://image.test/start.png")
        def test_image_to_video_sends_a_single_image_url(self, upload, submit, _poll, _frame):
            Flux3ImageToVideo().run(
                "The camera slowly pushes in",
                "16:9",
                "720p",
                5,
                True,
                api_key="test-key",
                image=_IMAGE,
            )

            upload.assert_called_once_with("test-key", _IMAGE)
            self.assertEqual(submit.call_args.args[1], "flux-3-image-to-video")
            self.assertEqual(
                submit.call_args.args[2],
                {
                    "prompt": "The camera slowly pushes in",
                    "image_url": "https://image.test/start.png",
                    "aspect_ratio": "16:9",
                    "resolution": "720p",
                    "duration": 5,
                    "generate_audio": True,
                },
            )

        @patch("flux_3_nodes._first_frame", return_value=_OUTPUT_FRAME)
        @patch("flux_3_nodes._poll", return_value={"outputs": ["https://video.test/t2v-draft.mp4"]})
        @patch("flux_3_nodes._submit", return_value="t2v-draft-request")
        def test_text_to_video_draft_has_no_resolution_field(self, submit, _poll, _frame):
            Flux3TextToVideoDraft().run(
                "A quick handheld pan across a night market",
                "9:16",
                5,
                True,
                api_key="test-key",
            )

            self.assertEqual(submit.call_args.args[1], "flux-3-text-to-video-draft")
            self.assertEqual(
                submit.call_args.args[2],
                {
                    "prompt": "A quick handheld pan across a night market",
                    "aspect_ratio": "9:16",
                    "duration": 5,
                    "generate_audio": True,
                },
            )

        @patch("flux_3_nodes._first_frame", return_value=_OUTPUT_FRAME)
        @patch("flux_3_nodes._poll", return_value={"outputs": ["https://video.test/se.mp4"]})
        @patch("flux_3_nodes._submit", return_value="se-request")
        @patch(
            "flux_3_nodes._upload_image",
            side_effect=["https://image.test/start.png", "https://image.test/end.png"],
        )
        def test_start_end_to_video_sends_both_keyframes(self, upload, submit, _poll, _frame):
            Flux3StartEndToVideo().run(
                "The character walks from shadow into golden light",
                "16:9",
                "1080p",
                8,
                False,
                api_key="test-key",
                start_image=_IMAGE,
                end_image=_IMAGE,
            )

            self.assertEqual(upload.call_count, 2)
            self.assertEqual(submit.call_args.args[1], "flux-3-start-end-to-video")
            self.assertEqual(
                submit.call_args.args[2],
                {
                    "prompt": "The character walks from shadow into golden light",
                    "image_url": "https://image.test/start.png",
                    "end_image_url": "https://image.test/end.png",
                    "aspect_ratio": "16:9",
                    "resolution": "1080p",
                    "duration": 8,
                    "generate_audio": False,
                },
            )

        @patch("flux_3_nodes._first_frame", return_value=_OUTPUT_FRAME)
        @patch("flux_3_nodes._poll", return_value={"outputs": ["https://video.test/extend.mp4"]})
        @patch("flux_3_nodes._submit", return_value="extend-request")
        @patch("flux_3_nodes._resolve_video_ref", return_value="https://video.test/source.mp4")
        def test_video_extend_sends_source_video_url(self, resolve, submit, _poll, _frame):
            Flux3VideoExtend().run(
                "The car keeps driving into the tunnel",
                "16:9",
                "https://video.test/source.mp4",
                5,
                True,
                api_key="test-key",
            )

            self.assertEqual(submit.call_args.args[1], "flux-3-video-extend")
            self.assertEqual(
                submit.call_args.args[2],
                {
                    "prompt": "The car keeps driving into the tunnel",
                    "video_url": "https://video.test/source.mp4",
                    "aspect_ratio": "16:9",
                    "duration": 5,
                    "generate_audio": True,
                    "resolution": "720p",
                },
            )

        @patch("flux_3_nodes._first_frame", return_value=_OUTPUT_FRAME)
        @patch("flux_3_nodes._poll", return_value={"outputs": ["https://video.test/extend-draft.mp4"]})
        @patch("flux_3_nodes._submit", return_value="extend-draft-request")
        @patch("flux_3_nodes._resolve_video_ref", return_value="https://video.test/source.mp4")
        def test_video_extend_draft_has_no_resolution_field(self, resolve, submit, _poll, _frame):
            Flux3VideoExtendDraft().run(
                "The car keeps driving into the tunnel",
                "16:9",
                "https://video.test/source.mp4",
                5,
                True,
                api_key="test-key",
            )

            self.assertEqual(submit.call_args.args[1], "flux-3-video-extend-draft")
            self.assertEqual(
                submit.call_args.args[2],
                {
                    "prompt": "The car keeps driving into the tunnel",
                    "video_url": "https://video.test/source.mp4",
                    "aspect_ratio": "16:9",
                    "duration": 5,
                    "generate_audio": True,
                },
            )

        @patch("flux_3_nodes._first_frame", return_value=_OUTPUT_FRAME)
        @patch("flux_3_nodes._poll", return_value={"outputs": ["https://video.test/upscaled.mp4"]})
        @patch("flux_3_nodes._submit", return_value="upscale-request")
        @patch("flux_3_nodes._resolve_video_ref", return_value="https://video.test/source.mp4")
        def test_video_upscaler_uses_factor_and_creativity(self, resolve, submit, _poll, _frame):
            Flux3VideoUpscaler().run(
                "https://video.test/source.mp4",
                2.0,
                1,
                prompt="Sharpen fine detail",
                api_key="test-key",
            )

            self.assertEqual(submit.call_args.args[1], "flux-3-video-upscaler")
            self.assertEqual(
                submit.call_args.args[2],
                {
                    "video_url": "https://video.test/source.mp4",
                    "upscale_factor": 2.0,
                    "creativity": 1,
                    "prompt": "Sharpen fine detail",
                },
            )


if __name__ == "__main__":
    unittest.main()
