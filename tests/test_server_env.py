import os
import tempfile
import unittest
from pathlib import Path

from server import load_env_file


class ServerEnvTests(unittest.TestCase):
    def test_load_env_file_sets_missing_values(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / ".env"
            path.write_text(
                "\n".join(
                    [
                        "OPENAI_BASE_URL=https://api.openai.com/v1",
                        "OPENAI_API_KEY='secret-value'",
                        'OPENAI_MODEL="gpt-4.1-mini"',
                    ]
                ),
                encoding="utf-8",
            )

            old_values = {key: os.environ.get(key) for key in ("OPENAI_BASE_URL", "OPENAI_API_KEY", "OPENAI_MODEL")}
            try:
                for key in old_values:
                    os.environ.pop(key, None)
                load_env_file(path)
                self.assertEqual(os.environ["OPENAI_BASE_URL"], "https://api.openai.com/v1")
                self.assertEqual(os.environ["OPENAI_API_KEY"], "secret-value")
                self.assertEqual(os.environ["OPENAI_MODEL"], "gpt-4.1-mini")
            finally:
                for key, value in old_values.items():
                    if value is None:
                        os.environ.pop(key, None)
                    else:
                        os.environ[key] = value

    def test_load_env_file_does_not_override_existing_environment(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / ".env"
            path.write_text("OPENAI_MODEL=gpt-4.1-mini", encoding="utf-8")

            old_value = os.environ.get("OPENAI_MODEL")
            try:
                os.environ["OPENAI_MODEL"] = "already-set"
                load_env_file(path)
                self.assertEqual(os.environ["OPENAI_MODEL"], "already-set")
            finally:
                if old_value is None:
                    os.environ.pop("OPENAI_MODEL", None)
                else:
                    os.environ["OPENAI_MODEL"] = old_value

    def test_load_env_file_overrides_blank_environment_value(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / ".env"
            path.write_text("OPENAI_API_KEY=secret-value", encoding="utf-8")

            old_value = os.environ.get("OPENAI_API_KEY")
            try:
                os.environ["OPENAI_API_KEY"] = ""
                load_env_file(path)
                self.assertEqual(os.environ["OPENAI_API_KEY"], "secret-value")
            finally:
                if old_value is None:
                    os.environ.pop("OPENAI_API_KEY", None)
                else:
                    os.environ["OPENAI_API_KEY"] = old_value


if __name__ == "__main__":
    unittest.main()
