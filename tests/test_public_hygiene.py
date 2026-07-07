import importlib.util
import pathlib
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "check_public_hygiene.py"
SPEC = importlib.util.spec_from_file_location("check_public_hygiene", SCRIPT)
hygiene = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(hygiene)


class PublicHygieneTests(unittest.TestCase):
    def test_path_violations_include_high_risk_secret_files(self):
        violations = hygiene.path_violations(
            [
                ".env",
                "config/.env.local",
                "keys/provider.pem",
                "keys/provider.key",
                "docs/guide.md",
            ]
        )

        self.assertIn(".env", violations)
        self.assertIn("config/.env.local", violations)
        self.assertIn("keys/provider.pem", violations)
        self.assertIn("keys/provider.key", violations)
        self.assertNotIn("docs/guide.md", violations)

    def test_text_violations_scan_env_dockerfile_and_suffixless_files(self):
        old_root = hygiene.ROOT
        with tempfile.TemporaryDirectory() as tmp:
            try:
                hygiene.ROOT = pathlib.Path(tmp)
                (hygiene.ROOT / ".env").write_text(
                    "OPENAI_" + "API_KEY=sk-" + "abcdefghijklmnopqrstuvwxyz\n",
                    encoding="utf-8",
                )
                (hygiene.ROOT / "Dockerfile").write_text(
                    "COPY " + "deepseek" + "_token.txt /tmp/token\n",
                    encoding="utf-8",
                )
                (hygiene.ROOT / "CONFIG").write_text(
                    "DEEPSEEK_" + "API_KEY=abcdefghijklmnopqrstuvwxyz\n",
                    encoding="utf-8",
                )

                violations = hygiene.text_violations([".env", "Dockerfile", "CONFIG"])
            finally:
                hygiene.ROOT = old_root

        joined = "\n".join(violations)
        self.assertIn(".env", joined)
        self.assertIn("Dockerfile", joined)
        self.assertIn("CONFIG", joined)


if __name__ == "__main__":
    unittest.main()
