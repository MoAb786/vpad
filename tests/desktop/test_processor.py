import unittest
from apps.desktop.processor import process


class TestProcessor(unittest.TestCase):
    def test_capitalise(self):
        self.assertEqual(process("hello world"), "Hello world ")

    def test_strips_whitespace(self):
        self.assertEqual(process("  hi there  "), "Hi there ")

    def test_trailing_space(self):
        result = process("done")
        self.assertTrue(result.endswith(" "))

    def test_empty_string(self):
        self.assertEqual(process(""), "")

    def test_collapses_spaces(self):
        self.assertEqual(process("too   many   spaces"), "Too many spaces ")


if __name__ == "__main__":
    unittest.main()
