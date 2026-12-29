"""Text that masking must leave alone. test_database.py has what it must hide."""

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
            "commit 0123456789abcdef0123456789abcdef01234567",
        ):
            self.assertEqual(mask(text), text)
