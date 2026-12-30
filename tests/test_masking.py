"""Text that masking must leave alone. test_database.py has what it must hide."""

import time
import unittest

from gleanings.masking import mask


class MaskingTest(unittest.TestCase):
    def test_ordinary_text_is_not_masked(self) -> None:
        for text in (
            "max_tokens: 1000000000000",
            "token = read_token_from(path)",
            "git clone git@github.com:someone/something.git",
            "https://example.com:8080/a@b",
            "the secret: be patient and disciplined",
            "task-management-and-other-long-names",
            "https://example.com/funds/some-global-bond-factsheet-2026.pdf",
            "a key starts with -----BEGIN PRIVATE KEY----- and then its own text",
            '{"url":"http://localhost:8080","email":"someone@example.com"}',
            "commit 0123456789abcdef0123456789abcdef01234567",
            'privateKeyPath = "keys/server-2026.pem"',
        ):
            self.assertEqual(mask(text), text)

    def test_key_that_is_cut_short_is_masked_to_its_end(self) -> None:
        start = "-----BEGIN " + "RSA PRIVATE KEY-----"
        lines = ["Proc-Type: 4,ENCRYPTED", "DEK-Info: AES-128-CBC,0123", "", "Q7" * 32, "Q7" * 32]
        for end in ("\n", "\\n", "\r\n", "\r", " "):
            with self.subTest(end):
                self.assertEqual(mask(end.join([start, *lines])), "[masked]")

    def test_named_value_with_escaped_slashes_is_masked_to_its_end(self) -> None:
        for name in ("privateKey", "client_secret"):
            # Before the first slash: no digit, no letter, a few of both, and many of both.
            for start in ("Zxy", "999", "Zx9", "MIIEvQIBADANBgkqhkiG9w0BAQEFAASC"):
                for slash in ("/", "\\/", "\\\\\\/"):
                    with self.subTest(name=name, start=start, slash=slash):
                        value = slash.join([start, *["Zx9"] * 20]) + "=="
                        self.assertEqual(
                            mask(f'{{"{name}":"{value}","id":"kept"}}'),
                            f'{{"{name}":"[masked]","id":"kept"}}',
                        )

    def test_password_in_a_url_does_not_hide_what_follows_the_url(self) -> None:
        self.assertEqual(
            mask('{"db":"postgres://u:p@s\'w@host","email":"someone@example.com"}'),
            '{"db":"postgres://u:[masked]@host","email":"someone@example.com"}',
        )

    def test_awkward_text_is_quick(self) -> None:
        begin = "-----BEGIN PRIVATE KEY-----\n"
        texts = [
            text * (240_000 // len(text))
            for text in (
                "token_",
                "sk-",
                "eyJ-",
                "eyJa.",
                "://a:",
                "token\\",
                "token=\\/",
                begin,
                begin + "a: b\n",
                begin + "a:",
            )
        ]
        texts += [
            begin + line * 5_000 + "end."
            for line in ("a: ", "a: \\n", "level: info: x\n", "x\r\n", " ", "\\n", "Q7Q7 ")
        ]
        texts += [start + "\\" * 240_000 for start in ("token", "token=", "token=a1/")]
        for text in texts:
            with self.subTest(text[:50]):
                started = time.process_time()  # not counting time that other programs take
                mask(text)
                self.assertLess(time.process_time() - started, 1)
