from __future__ import annotations

import json
from django.test import SimpleTestCase

from functions.providers import build_provider_request, normalize_provider_response


class ProviderAdapterTests(SimpleTestCase):
    def test_build_openai_and_openrouter_request(self):
        url, headers, body = build_provider_request(
            provider="openrouter",
            url="https://openrouter.ai/api/v1/chat/completions",
            api_key="sk-or-test",
            kind="ocr",
            image_bytes=b"img",
            width=800,
            height=600,
        )
        self.assertEqual(url, "https://openrouter.ai/api/v1/chat/completions")
        self.assertEqual(headers["Authorization"], "Bearer sk-or-test")
        parsed = json.loads(body.decode("utf-8"))
        self.assertEqual(parsed["model"], "openai/gpt-4o-mini")
        self.assertEqual(parsed["messages"][0]["content"][1]["type"], "image_url")

    def test_build_anthropic_azure_gemini_bedrock_requests(self):
        _, ant_headers, _ = build_provider_request(
            provider="anthropic",
            url="https://api.anthropic.com/v1/messages",
            api_key="sk-ant",
            kind="ocr",
            image_bytes=b"img",
            width=100,
            height=100,
        )
        self.assertEqual(ant_headers["x-api-key"], "sk-ant")
        self.assertEqual(ant_headers["anthropic-version"], "2023-06-01")

        _, az_headers, _ = build_provider_request(
            provider="azure",
            url="https://my-res.openai.azure.com/openai/deployments/gpt4o/chat/completions",
            api_key="az-key",
            kind="ocr",
            image_bytes=b"img",
            width=100,
            height=100,
        )
        self.assertEqual(az_headers["api-key"], "az-key")

        _, gem_headers, _ = build_provider_request(
            provider="gemini",
            url="https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent",
            api_key="gem-key",
            kind="ocr",
            image_bytes=b"img",
            width=100,
            height=100,
        )
        self.assertEqual(gem_headers["x-goog-api-key"], "gem-key")

        _, bed_headers, bed_body = build_provider_request(
            provider="bedrock",
            url="https://bedrock-runtime.us-east-1.amazonaws.com/model/anthropic.claude-3-5-sonnet/converse",
            api_key="aws-token",
            kind="ocr",
            image_bytes=b"img",
            width=100,
            height=100,
        )
        self.assertEqual(bed_headers["Authorization"], "Bearer aws-token")
        self.assertIn("image", json.loads(bed_body.decode("utf-8"))["messages"][0]["content"][1])

    def test_normalize_vlm_responses(self):
        openai_payload = {
            "choices": [
                {
                    "message": {
                        "content": '```json\n{"annotations":[{"kind":"ocr","shape":"rectangle","points":[[1,2],[30,40]],"transcription":"Xin chào","confidence":0.98}]}\n```'
                    }
                }
            ]
        }
        items = normalize_provider_response(openai_payload, "ocr")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["transcription"], "Xin chào")

        gemini_payload = {
            "candidates": [{"content": {"parts": [{"text": "Plain text fallback"}]}}]
        }
        fallback = normalize_provider_response(gemini_payload, "ocr", width=500, height=300)
        self.assertEqual(fallback[0]["transcription"], "Plain text fallback")
        self.assertEqual(fallback[0]["points"], [[0, 0], [500, 300]])
