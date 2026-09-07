import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from corpusdedupe import (
    ShingleCache,
    dedupe,
    iter_paragraphs,
    jaccard,
    main,
    normalize,
    shingle_hashes,
    tokenize,
)


class TokenTests(unittest.TestCase):
    def test_tokenize_keeps_alnum_lowercase(self):
        self.assertEqual(tokenize('Alpha, beta-2!'), ['alpha', 'beta', '2'])

    def test_normalize_collapses_punctuation(self):
        self.assertEqual(normalize('  One,\n two! '), 'one two')


class ShingleTests(unittest.TestCase):
    def test_short_paragraph_is_single_window(self):
        hashes = shingle_hashes('one two', 5)
        self.assertEqual(len(hashes), 1)

    def test_windows_overlap(self):
        hashes = shingle_hashes('a b c d', 2)
        self.assertEqual(len(hashes), 3)

    def test_empty_text_has_no_hashes(self):
        self.assertEqual(shingle_hashes('   ', 3), frozenset())

    def test_invalid_size_raises(self):
        with self.assertRaises(ValueError):
            shingle_hashes('a b', 0)


class SimilarityTests(unittest.TestCase):
    def test_identical_sets_score_one(self):
        left = frozenset({'a', 'b'})
        self.assertEqual(jaccard(left, left), 1.0)

    def test_disjoint_sets_score_zero(self):
        self.assertEqual(jaccard(frozenset({'a'}), frozenset({'b'})), 0.0)


class ParagraphTests(unittest.TestCase):
    def test_split_on_blank_lines(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'notes.md'
            path.write_text('first block\n\nsecond block\n\n\nthird', encoding='utf-8')
            paragraphs = list(iter_paragraphs(Path(tmp)))
        self.assertEqual([p.text for p in paragraphs], ['first block', 'second block', 'third'])
        self.assertEqual([p.index for p in paragraphs], [0, 1, 2])

    def test_ignores_unsupported_suffix(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'data.json'
            path.write_text('{}', encoding='utf-8')
            self.assertEqual(list(iter_paragraphs(Path(tmp))), [])


class DedupeTests(unittest.TestCase):
    def test_drops_near_duplicate(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'corpus.txt'
            path.write_text(
                'alpha beta gamma delta epsilon\n\n'
                'alpha beta gamma delta epsilon\n\n'
                'completely different words here now',
                encoding='utf-8',
            )
            kept, matches = dedupe(iter_paragraphs(path), 3, 0.8)
        self.assertEqual(len(kept), 2)
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0].similarity, 1.0)

    def test_keeps_below_threshold(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'corpus.txt'
            path.write_text('one two three four\n\none two three five', encoding='utf-8')
            kept, matches = dedupe(iter_paragraphs(path), 2, 0.95)
        self.assertEqual(len(kept), 2)
        self.assertEqual(matches, [])


class CacheTests(unittest.TestCase):
    def test_cache_returns_same_hashes(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = ShingleCache(Path(tmp) / 'cache.sqlite')
            try:
                first = cache.lookup('one two three', 2)
                second = cache.lookup('one two three', 2)
            finally:
                cache.close()
        self.assertEqual(first, second)
        self.assertEqual(len(first), 2)


class CliTests(unittest.TestCase):
    def test_json_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'corpus.md'
            path.write_text('same text here\n\nsame text here', encoding='utf-8')
            out = io.StringIO()
            with redirect_stdout(out):
                code = main([str(path), '--shingle', '2', '--json'])
        self.assertEqual(code, 0)
        report = json.loads(out.getvalue())
        self.assertEqual(report['kept'], 1)
        self.assertEqual(report['dropped'], 1)

    def test_rejects_bad_shingle(self):
        err = io.StringIO()
        with redirect_stderr(err):
            code = main(['missing', '--shingle', '0'])
        self.assertEqual(code, 2)
        self.assertIn('--shingle', err.getvalue())

    def test_rejects_bad_threshold(self):
        err = io.StringIO()
        with redirect_stderr(err):
            code = main(['missing', '--threshold', '1.5'])
        self.assertEqual(code, 2)
        self.assertIn('--threshold', err.getvalue())
