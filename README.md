# corpus-near-deduper

Find and remove near-duplicate paragraphs in a text corpus. The tool tokenizes each paragraph, hashes overlapping word shingles, and compares sets with Jaccard similarity. It is a single stdlib Python module with no service or model download.

## Quick start

```bash
python corpusdedupe.py corpus/ --shingle 5 --threshold 0.9
```

Sample output:

```text
kept 412 paragraphs, dropped 37 near-duplicates
- corpus/notes.md#18 ~ corpus/notes.md#4 (0.944)
- corpus/essays.md#7 ~ corpus/essays.md#2 (0.913)
```

Use `--json` for a machine-readable report.

## How it works

- paragraphs are split on blank lines
- text is lowercased and reduced to alphanumeric tokens
- every paragraph becomes a set of BLAKE2b hashes over `--shingle` token windows
- a paragraph is dropped when its best Jaccard score is at or above `--threshold`
- the first paragraph in file order wins, so sort inputs deliberately
- `--cache` stores shingle sets in SQLite for repeated runs

Short paragraphs with fewer tokens than the shingle size are hashed as one window.

## Options

| Flag | Default | Purpose |
| --- | --- | --- |
| `--shingle` | `5` | token window size used for hashing |
| `--threshold` | `0.9` | minimum Jaccard similarity to drop |
| `--cache` | unset | SQLite file for reusable shingle sets |
| `--json` | off | print the full report as JSON |

Exit codes: `0` success, `2` invalid arguments or missing corpus.

## Report format

The JSON report contains counts plus one match per dropped paragraph.

```json
{
  "kept": 2,
  "dropped": 1,
  "matches": [
    {"path": "corpus/a.md", "index": 1, "duplicate_of": "corpus/a.md", "duplicate_index": 0, "similarity": 1.0}
  ]
}
```

## Development

Run the tests with:

```bash
python -m unittest discover -s tests -v
```

The module targets Python 3.10+ and uses only the standard library. Supported inputs are `.txt` and `.md` files. Binary files and other suffixes are ignored. The cache is safe to delete at any time.

## Limitations

Similarity is lexical, so paraphrases with different vocabulary are not detected. Paragraph order matters because the first match is retained. Very large shingle sizes make short paragraphs compare as identical only when their token sets are identical.
