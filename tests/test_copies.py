"""One compressed copy at a time."""

from gleanings import copies
from tests.support import SESSION, Sandbox


class CopyTest(Sandbox):
    def test_copy_longer_than_its_header_says_is_damaged(self) -> None:
        self.harvest()
        with self.copy().open("ab") as file:
            file.write(copies.zstd.compress(b"extra"))
        with self.assertRaises(copies.Damaged):
            self.restored(self.copy())

    def test_file_cut_short_while_read_is_reported(self) -> None:
        with (self.source / SESSION).open("rb") as file, self.assertRaisesRegex(OSError, "shorter"):
            copies.compress(file, 10**6, self.root / "copy")

    def test_two_rewrites_in_one_second_keep_both(self) -> None:
        versions = [b"first", b"second", b"third"]
        for version in versions:
            self.write(SESSION, version)
            copies.copy_file(self.source / SESSION, self.copy(), "20260101T000000")
        self.assertEqual(self.copies(), sorted(versions))
