import unittest

from copy_agent import (
    GenerateOptions,
    api_config_from_payload,
    build_chat_completions_url,
    build_local_script,
    estimate_segment_count,
    normalize_ai_result,
    extract_json_object,
    split_text_into_segments,
)


class CopyAgentTests(unittest.TestCase):
    def test_estimates_segments_from_seconds_and_reading_speed(self):
        text = "一二三四五六七八九十"
        self.assertEqual(estimate_segment_count(text, 2, 2.5), 2)

    def test_fixed_segment_count_controls_output_length(self):
        result = build_local_script(
            "第一句很重要。第二句继续说明。第三句给出结论。",
            GenerateOptions(seconds_per_segment=3, segment_count=3),
        )
        self.assertEqual(len(result["segments"]), 3)
        self.assertEqual(result["segments"][1]["start"], "00:03")
        self.assertEqual(result["segments"][1]["end"], "00:06")

    def test_split_repeated_sentences_keeps_requested_count(self):
        chunks = split_text_into_segments("重复内容。重复内容。重复内容。重复内容。", 4)
        self.assertEqual(len(chunks), 4)
        self.assertTrue(all(chunk for chunk in chunks))

    def test_chat_completions_url_accepts_v1_or_root(self):
        self.assertEqual(
            build_chat_completions_url("https://example.test/v1"),
            "https://example.test/v1/chat/completions",
        )
        self.assertEqual(
            build_chat_completions_url("https://example.test"),
            "https://example.test/v1/chat/completions",
        )

    def test_api_config_uses_default_model_when_hidden_from_ui(self):
        config = api_config_from_payload({"api_key": "secret"})
        self.assertIsNotNone(config)
        self.assertEqual(config.base_url, "https://api.openai.com/v1")
        self.assertEqual(config.model, "gpt-4.1-mini")

    def test_extract_json_from_markdown_wrapper(self):
        parsed = extract_json_object('```json\n{"segments": []}\n```')
        self.assertEqual(parsed, {"segments": []})

    def test_doubao_prompt_uses_image_and_tail_frame_labels(self):
        result = build_local_script(
            "第一段人物走进房间。第二段人物坐下继续讲解。",
            GenerateOptions(seconds_per_segment=5, segment_count=2),
        )

        first, second = result["segments"]
        self.assertEqual(first["image_label"], "图1")
        self.assertEqual(first["output_tail_frame_label"], "图finally1")
        self.assertIn("图1中的人物", first["doubao_prompt"])
        self.assertIn("生成无背景音乐的16：9视频。", first["doubao_prompt"].splitlines()[-1])

        self.assertEqual(second["image_label"], "图2")
        self.assertEqual(second["previous_tail_frame_label"], "图finally1")
        self.assertEqual(second["output_tail_frame_label"], "图finally2")
        self.assertIn("参考上一段尾帧图finally1", second["doubao_prompt"])
        self.assertIn("生成无背景音乐的16：9视频。", result["full_doubao_prompts"])

    def test_doubao_prompt_honors_custom_label_settings(self):
        result = build_local_script(
            "人物开始行动。人物完成动作。",
            GenerateOptions(
                seconds_per_segment=4,
                segment_count=2,
                image_label_prefix="参考图",
                image_start_index=3,
                tail_frame_prefix="尾帧图",
                video_requirement="生成无背景音乐的16:9视频。",
            ),
        )

        self.assertEqual(result["segments"][0]["image_label"], "参考图3")
        self.assertEqual(result["segments"][1]["image_label"], "参考图4")
        self.assertEqual(result["segments"][1]["previous_tail_frame_label"], "尾帧图1")
        self.assertTrue(result["segments"][0]["doubao_prompt"].endswith("生成无背景音乐的16:9视频。"))

    def test_ai_result_prompt_is_forced_to_doubao_contract(self):
        result = normalize_ai_result(
            {
                "segments": [
                    {"copy": "人物看向镜头", "doubao_prompt": "人物看向镜头"},
                    {"copy": "人物继续讲解", "doubao_prompt": "人物继续讲解"},
                ]
            },
            GenerateOptions(seconds_per_segment=5),
        )

        second_prompt = result["segments"][1]["doubao_prompt"]
        self.assertIn("图2中的人物", second_prompt)
        self.assertIn("图finally1", second_prompt)
        self.assertIn("图finally2", second_prompt)
        self.assertTrue(second_prompt.endswith("生成无背景音乐的16：9视频。"))


if __name__ == "__main__":
    unittest.main()
