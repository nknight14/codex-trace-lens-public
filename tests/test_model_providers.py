import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from codex_trace_lens import providers


class ModelProviderTests(unittest.TestCase):
    def test_configure_local_stores_key_paths_not_key_values(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            key_file = Path(tmp) / "deepseek-key.txt"
            key_file.write_text("secret-value", encoding="utf-8")

            config_path = providers.write_local_config(home, deepseek_key_file=key_file)
            raw = config_path.read_text(encoding="utf-8")
            data = json.loads(raw)

            self.assertNotIn("secret-value", raw)
            self.assertEqual(data["providers"]["deepseek"]["api_key_file"], str(key_file.resolve()))

    def test_generic_provider_key_file_config_is_redacted(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            key_file = Path(tmp) / "custom-key.txt"
            key_file.write_text("custom-secret", encoding="utf-8")

            config_path = providers.write_local_config(home, provider_key_files={"LocalAI": key_file})
            raw = config_path.read_text(encoding="utf-8")
            data = json.loads(raw)

            self.assertIn("localai", data["providers"])
            self.assertEqual(data["providers"]["localai"]["api_key_file"], str(key_file.resolve()))
            self.assertNotIn("custom-secret", raw)
            summary = providers.provider_summary(home)
            localai = next(item for item in summary if item["name"] == "localai")
            self.assertEqual(localai["api_key_file"], "[configured]")
            self.assertEqual(localai["api_key_file_name"], "custom-key.txt")

    def test_probe_custom_provider_with_missing_base_url_reports_config_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            key_file = Path(tmp) / "custom-key.txt"
            key_file.write_text("custom-secret", encoding="utf-8")
            providers.write_local_config(home, provider_key_files={"LocalAI": key_file})

            result = providers.probe_provider("localai", home)

            self.assertEqual(result["status"], "config_error")
            self.assertIn("base_url", result["config_error"])

    def test_provider_summary_redacts_key_file_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            key_file = Path(tmp) / "deepseek-key.txt"
            key_file.write_text("secret-value", encoding="utf-8")
            providers.write_local_config(home, deepseek_key_file=key_file)

            summary = providers.provider_summary(home)
            deepseek = next(item for item in summary if item["name"] == "deepseek")

            self.assertEqual(deepseek["api_key_file"], "[configured]")
            self.assertEqual(deepseek["api_key_file_name"], "deepseek-key.txt")
            self.assertNotIn(str(key_file.parent), json.dumps(deepseek))

    def test_load_api_key_prefers_environment_without_touching_file(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"DEEPSEEK_API_KEY": "env-secret"}):
            home = Path(tmp)
            key_file = Path(tmp) / "deepseek-key.txt"
            key_file.write_text("file-secret", encoding="utf-8")
            providers.write_local_config(home, deepseek_key_file=key_file)

            key, source = providers.load_api_key(providers.resolve_provider("deepseek", home))

            self.assertEqual(key, "env-secret")
            self.assertEqual(source, "env:DEEPSEEK_API_KEY")

    def test_deepseek_call_uses_chat_completions_endpoint(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            key_file = Path(tmp) / "deepseek-key.txt"
            key_file.write_text("secret-value", encoding="utf-8")
            providers.write_local_config(home, deepseek_key_file=key_file)

            def fake_request(method, url, api_key, payload=None):
                self.assertEqual(method, "POST")
                self.assertEqual(url, "https://api.deepseek.com/chat/completions")
                self.assertEqual(api_key, "secret-value")
                self.assertEqual(payload["model"], "deepseek-chat")
                return {
                    "status": 200,
                    "body": {
                        "choices": [{"message": {"content": "OK"}}],
                        "usage": {"prompt_tokens": 3, "completion_tokens": 1},
                    },
                }

            with mock.patch.object(providers, "request_json", side_effect=fake_request):
                result = providers.call_provider("deepseek", home, "Reply OK.", max_output_tokens=8)

            self.assertEqual(result["output_text"], "OK")
            self.assertEqual(result["wire_api"], "chat_completions")

    def test_openai_call_uses_responses_endpoint(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            key_file = Path(tmp) / "openai-key.txt"
            key_file.write_text("secret-value", encoding="utf-8")
            providers.write_local_config(home, openai_key_file=key_file)

            def fake_request(method, url, api_key, payload=None):
                self.assertEqual(method, "POST")
                self.assertEqual(url, "https://api.openai.com/v1/responses")
                self.assertEqual(api_key, "secret-value")
                self.assertEqual(payload["model"], "gpt-5.5")
                self.assertEqual(payload["max_output_tokens"], 16)
                return {"status": 200, "body": {"output_text": "OK", "usage": {"input_tokens": 3}}}

            with mock.patch.object(providers, "request_json", side_effect=fake_request):
                result = providers.call_provider("openai", home, "Reply OK.", max_output_tokens=8)

            self.assertEqual(result["output_text"], "OK")
            self.assertEqual(result["wire_api"], "responses")

    def test_call_provider_uses_wire_api_adapter_registry(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            key_file = Path(tmp) / "deepseek-key.txt"
            key_file.write_text("secret-value", encoding="utf-8")
            providers.write_local_config(home, deepseek_key_file=key_file)

            def fake_adapter(provider, model, auth_source, api_key, prompt, max_output_tokens):
                return {
                    "provider": provider["name"],
                    "model": model,
                    "wire_api": provider["wire_api"],
                    "status": 200,
                    "auth": auth_source,
                    "usage": {},
                    "output_text": f"{api_key}:{prompt}:{max_output_tokens}",
                }

            with mock.patch.dict(providers.WIRE_API_ADAPTERS, {"chat_completions": fake_adapter}):
                result = providers.call_provider("deepseek", home, "Reply OK.", max_output_tokens=8)

            self.assertEqual(result["output_text"], "secret-value:Reply OK.:8")


if __name__ == "__main__":
    unittest.main()
