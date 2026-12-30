import os
import tempfile
import unittest
from unittest.mock import patch

from nux.storage import copies


class CopiesTest(unittest.TestCase):
    def test_copies_are_read_only_and_erased(self):
        with tempfile.TemporaryDirectory() as folder, \
                patch.dict(os.environ, NUX_DATA=folder):
            path = copies.write(3, "a.pdf", b"x")
            self.assertEqual(path.stat().st_mode & 0o222, 0)
            self.assertEqual(copies.write(3, "a.pdf", b"x"), path)
            other = copies.write(4, "b.pdf", b"y")
            self.assertEqual(copies.erase(3), [])
            self.assertEqual((path.exists(), other.exists()), (False, True))
            self.assertEqual(copies.erase(), [])
            self.assertFalse(other.exists())


if __name__ == "__main__":
    unittest.main()
