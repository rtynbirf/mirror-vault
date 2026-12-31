#!/usr/bin/env python3
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from avtpilot.s3_config import load_s3_config


class S3ConfigTests(unittest.TestCase):
    def valid_env(self):
        return {
            "OBJECT_ENDPOINT": "https://account.r2.cloudflarestorage.com",
            "OBJECT_BUCKET": "account-snapshots",
            "OBJECT_ACCESS_KEY_ID": "access-secret",
            "OBJECT_SECRET_ACCESS_KEY": "do-not-log-this",
        }

    def test_missing_endpoint_is_named_without_secret_leak(self):
        env = self.valid_env()
        env["OBJECT_ENDPOINT"] = ""
        with self.assertRaisesRegex(ValueError, "OBJECT_ENDPOINT"):
            load_s3_config(env)

    def test_all_missing_settings_are_reported(self):
        with self.assertRaises(ValueError) as raised:
            load_s3_config({})
        message = str(raised.exception)
        for name in ("OBJECT_ENDPOINT", "OBJECT_BUCKET", "OBJECT_ACCESS_KEY_ID", "OBJECT_SECRET_ACCESS_KEY"):
            self.assertIn(name, message)
        self.assertNotIn("do-not-log-this", message)

    def test_https_endpoint_is_normalized(self):
        cfg = load_s3_config(self.valid_env())
        self.assertEqual(cfg["endpoint"], "https://account.r2.cloudflarestorage.com")
        self.assertEqual(cfg["bucket"], "account-snapshots")

    def test_http_endpoint_is_rejected(self):
        env = self.valid_env()
        env["OBJECT_ENDPOINT"] = "http://account.r2.cloudflarestorage.com"
        with self.assertRaisesRegex(ValueError, "absolute HTTPS"):
            load_s3_config(env)

    def test_endpoint_with_embedded_credentials_is_rejected(self):
        env = self.valid_env()
        env["OBJECT_ENDPOINT"] = "https://user:pass@account.r2.cloudflarestorage.com"
        with self.assertRaisesRegex(ValueError, "without embedded credentials"):
            load_s3_config(env)


if __name__ == "__main__":
    unittest.main(verbosity=2)
