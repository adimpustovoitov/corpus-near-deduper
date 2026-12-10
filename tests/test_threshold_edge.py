import tempfile
import unittest
from pathlib import Path

from corpusdedupe import dedupe, iter_paragraphs


class ThresholdEdgeTest(unittest.TestCase):
    def test_exact_duplicate_drops_at_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'corpus.txt'
            path.write_text('alpha beta gamma\n\nalpha beta gamma', encoding='utf-8')
            kept, matches = dedupe(iter_paragraphs(path), 2, 1.0)
        self.assertEqual(len(kept), 1)
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0].similarity, 1.0)

    def test_distinct_paragraphs_stay_below_threshold(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'corpus.txt'
            path.write_text('alpha beta gamma\n\ndelta epsilon zeta', encoding='utf-8')
            kept, matches = dedupe(iter_paragraphs(path), 2, 0.5)
        self.assertEqual(len(kept), 2)
        self.assertEqual(matches, [])
