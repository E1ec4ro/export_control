import io
import json
import logging
import tempfile
import unittest
from logging.handlers import RotatingFileHandler
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from ec_core.observability import (
    RedactionFilter,
    bind_trace,
    configure_logging,
    get_trace_context,
    redact_text,
)
from ec_core.providers import OllamaProvider, OpenAICompatibleProvider


class ObservabilityLoggingTests(unittest.TestCase):
    def test_redact_text_masks_all_secret_patterns(self):
        sample = (
            "Authorization: Bearer tok_secret_12345 "
            "openai=sk-proj-abcdef1234567890 "
            "password=myStrongPass123 "
            "api_key=key_secret_999 "
            "Cookie: session=xyz; csrf=123 "
            "X-CSRF-Token: csrf_secret_token"
        )
        redacted = redact_text(sample)
        self.assertNotIn("tok_secret_12345", redacted)
        self.assertNotIn("sk-proj-abcdef1234567890", redacted)
        self.assertNotIn("myStrongPass123", redacted)
        self.assertNotIn("key_secret_999", redacted)
        self.assertNotIn("session=xyz", redacted)
        self.assertNotIn("csrf_secret_token", redacted)
        self.assertIn("[REDACTED]", redacted)

    def test_bind_trace_propagates_and_restores_context(self):
        self.assertEqual(get_trace_context(), {"request_id": None, "job_id": None, "user_id": None})
        with bind_trace(request_id="req-1", user_id="usr-42"):
            self.assertEqual(
                get_trace_context(),
                {"request_id": "req-1", "job_id": None, "user_id": "usr-42"},
            )
            with bind_trace(job_id="job-9"):
                self.assertEqual(
                    get_trace_context(),
                    {"request_id": "req-1", "job_id": "job-9", "user_id": "usr-42"},
                )
            self.assertEqual(
                get_trace_context(),
                {"request_id": "req-1", "job_id": None, "user_id": "usr-42"},
            )
        self.assertEqual(get_trace_context(), {"request_id": None, "job_id": None, "user_id": None})

    def test_configure_logging_writes_jsonl_to_stdout_and_rotating_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            stdout_buf = io.StringIO()
            with patch("sys.stdout", stdout_buf):
                logger = configure_logging("ec-core-test", log_dir=tmp)
                with bind_trace(request_id="r-100", job_id="j-200", user_id="u-300"):
                    logger.info(
                        "Bearer secret_tok_abc password=topsecret",
                        extra={"event": "unit_check", "duration_ms": 12.5},
                    )
                root = logging.getLogger()
                rotating = [h for h in root.handlers if isinstance(h, RotatingFileHandler)]
                self.assertEqual(len(rotating), 1)
                self.assertEqual(rotating[0].maxBytes, 20 * 1024 * 1024)
                self.assertEqual(rotating[0].backupCount, 10)
                for h in list(root.handlers):
                    h.flush()
                    if hasattr(h, "close"):
                        h.close()
                root.handlers.clear()

            log_file = Path(tmp) / "ec-core-test.jsonl"
            self.assertTrue(log_file.is_file())
            file_lines = log_file.read_text(encoding="utf-8").strip().splitlines()
            stdout_lines = stdout_buf.getvalue().strip().splitlines()
            self.assertEqual(len(file_lines), 1)
            self.assertEqual(len(stdout_lines), 1)
            record = json.loads(file_lines[0])
            expected_keys = {
                "ts", "level", "service", "logger", "request_id",
                "job_id", "user_id", "event", "message", "duration_ms",
            }
            self.assertTrue(expected_keys <= record.keys())
            self.assertEqual(record["service"], "ec-core-test")
            self.assertEqual(record["request_id"], "r-100")
            self.assertEqual(record["job_id"], "j-200")
            self.assertEqual(record["user_id"], "u-300")
            self.assertEqual(record["event"], "unit_check")
            self.assertEqual(record["duration_ms"], 12.5)
            self.assertNotIn("secret_tok_abc", record["message"])
            self.assertNotIn("topsecret", record["message"])

    def test_redaction_filter_strips_article_body_extra_fields(self):
        filt = RedactionFilter()
        rec = logging.LogRecord(
            name="ec_core.test",
            level=logging.INFO,
            pathname=__file__,
            lineno=1,
            msg="Bearer tok123",
            args=(),
            exc_info=None,
        )
        rec.article_text = "SENSITIVE_ARTICLE_BODY_CONTENT"
        rec.prompt = "SECRET_PROMPT_TEXT"
        self.assertTrue(filt.filter(rec))
        self.assertNotIn("tok123", rec.msg)
        self.assertEqual(rec.article_text, "[OMITTED]")
        self.assertEqual(rec.prompt, "[OMITTED]")

    def test_providers_log_structured_metrics_without_prompts_or_secrets(self):
        with tempfile.TemporaryDirectory() as tmp:
            stdout_buf = io.StringIO()
            with patch("sys.stdout", stdout_buf):
                configure_logging("ec-core-providers", log_dir=tmp)
                ollama_provider = OllamaProvider(chat=lambda **_: {
                    "message": {"content": "ok"},
                    "prompt_eval_count": 42,
                    "eval_count": 11,
                })
                ollama_provider.complete(
                    [{"role": "user", "content": "PRIVATE_ARTICLE_BODY"}],
                    model="gemma4:e4b",
                )

                client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(
                    create=lambda **_: SimpleNamespace(
                        choices=[SimpleNamespace(message=SimpleNamespace(content="ok"))],
                        usage=SimpleNamespace(prompt_tokens=15, completion_tokens=7),
                    ),
                )))
                openai_provider = OpenAICompatibleProvider(client=client, api_key="sk-secret-value-12345")
                openai_provider.complete(
                    [{"role": "user", "content": "ANOTHER_PRIVATE_PROMPT"}],
                    model="gpt-compat",
                )

                root = logging.getLogger()
                for h in list(root.handlers):
                    h.flush()
                    if hasattr(h, "close"):
                        h.close()
                root.handlers.clear()

            lines = (Path(tmp) / "ec-core-providers.jsonl").read_text(encoding="utf-8").strip().splitlines()
            self.assertGreaterEqual(len(lines), 2)
            records = [json.loads(line) for line in lines]
            joined = json.dumps(records, ensure_ascii=False)
            self.assertNotIn("PRIVATE_ARTICLE_BODY", joined)
            self.assertNotIn("ANOTHER_PRIVATE_PROMPT", joined)
            self.assertNotIn("sk-secret-value-12345", joined)
            ollama_rec = next(r for r in records if r.get("model") == "gemma4:e4b")
            self.assertEqual(ollama_rec["prompt_eval_count"], 42)
            self.assertEqual(ollama_rec["eval_count"], 11)
            self.assertEqual(ollama_rec["status"], "ok")
            self.assertIsInstance(ollama_rec["duration_ms"], (int, float))
            openai_rec = next(r for r in records if r.get("model") == "gpt-compat")
            self.assertEqual(openai_rec["prompt_eval_count"], 15)
            self.assertEqual(openai_rec["eval_count"], 7)
            self.assertEqual(openai_rec["status"], "ok")


if __name__ == "__main__":
    unittest.main()
