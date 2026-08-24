'''Remove near-duplicate paragraphs from text corpora with shingle hashes.'''
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sqlite3
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Iterable

SUPPORTED_SUFFIXES = {'.txt', '.md'}
TOKEN_RE = re.compile(r'[a-z0-9]+')


@dataclass(frozen=True)
class Paragraph:
    path: str
    index: int
    text: str


@dataclass(frozen=True)
class Match:
    path: str
    index: int
    duplicate_of: str
    duplicate_index: int
    similarity: float


def tokenize(text: str) -> list[str]:
    return TOKEN_RE.findall(text.lower())


def normalize(text: str) -> str:
    return ' '.join(tokenize(text))


def shingle_hashes(text: str, size: int) -> frozenset[str]:
    if size < 1:
        raise ValueError('shingle size must be at least 1')
    tokens = tokenize(text)
    if not tokens:
        return frozenset()
    if len(tokens) <= size:
        windows = [tokens]
    else:
        windows = [tokens[i : i + size] for i in range(len(tokens) - size + 1)]
    return frozenset(
        hashlib.blake2b(' '.join(window).encode('utf-8'), digest_size=8).hexdigest()
        for window in windows
    )


def jaccard(left: frozenset[str], right: frozenset[str]) -> float:
    if not left and not right:
        return 1.0
    union = left | right
    if not union:
        return 1.0
    return len(left & right) / len(union)


def iter_paragraphs(root: Path) -> Iterable[Paragraph]:
    if root.is_file():
        paths = [root]
    else:
        paths = sorted(
            path
            for path in root.rglob('*')
            if path.is_file() and path.suffix.lower() in SUPPORTED_SUFFIXES
        )
    for path in paths:
        if path.suffix.lower() not in SUPPORTED_SUFFIXES:
            continue
        try:
            text = path.read_text(encoding='utf-8', errors='replace')
        except OSError as exc:
            print(f'skip {path}: {exc}', file=sys.stderr)
            continue
        for index, block in enumerate(re.split(r'\n\s*\n', text)):
            paragraph = block.strip()
            if paragraph:
                yield Paragraph(str(path), index, paragraph)


class ShingleCache:
    '''Small SQLite cache for paragraph shingle sets.'''

    def __init__(self, path: Path | None) -> None:
        self.connection: sqlite3.Connection | None = None
        if path is None:
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(path)
        self.connection.execute(
            'CREATE TABLE IF NOT EXISTS shingles (digest TEXT PRIMARY KEY, hashes TEXT NOT NULL)'
        )

    def lookup(self, text: str, size: int) -> frozenset[str]:
        if self.connection is None:
            return shingle_hashes(text, size)
        digest = hashlib.sha256(f'{size}:{normalize(text)}'.encode('utf-8')).hexdigest()
        row = self.connection.execute(
            'SELECT hashes FROM shingles WHERE digest = ?', (digest,)
        ).fetchone()
        if row is not None:
            return frozenset(json.loads(row[0]))
        hashes = shingle_hashes(text, size)
        self.connection.execute(
            'INSERT OR REPLACE INTO shingles (digest, hashes) VALUES (?, ?)',
            (digest, json.dumps(sorted(hashes))),
        )
        self.connection.commit()
        return hashes

    def close(self) -> None:
        if self.connection is not None:
            self.connection.close()
            self.connection = None


def dedupe(
    paragraphs: Iterable[Paragraph],
    shingle_size: int,
    threshold: float,
    cache: ShingleCache | None = None,
) -> tuple[list[Paragraph], list[Match]]:
    kept: list[Paragraph] = []
    kept_hashes: list[frozenset[str]] = []
    matches: list[Match] = []
    for paragraph in paragraphs:
        if cache is not None:
            hashes = cache.lookup(paragraph.text, shingle_size)
        else:
            hashes = shingle_hashes(paragraph.text, shingle_size)
        best_index = -1
        best_score = 0.0
        for index, existing in enumerate(kept_hashes):
            score = jaccard(hashes, existing)
            if score > best_score:
                best_score = score
                best_index = index
        if best_index >= 0 and best_score >= threshold:
            original = kept[best_index]
            matches.append(
                Match(
                    path=paragraph.path,
                    index=paragraph.index,
                    duplicate_of=original.path,
                    duplicate_index=original.index,
                    similarity=round(best_score, 4),
                )
            )
            continue
        kept.append(paragraph)
        kept_hashes.append(hashes)
    return kept, matches


def build_report(
    root: Path,
    kept: list[Paragraph],
    matches: list[Match],
    shingle_size: int,
    threshold: float,
) -> dict[str, object]:
    return {
        'root': str(root),
        'shingle_size': shingle_size,
        'threshold': threshold,
        'kept': len(kept),
        'dropped': len(matches),
        'matches': [asdict(match) for match in matches],
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog='corpusdedupe',
        description='Drop near-duplicate paragraphs from .txt and .md corpora.',
    )
    parser.add_argument('corpus', type=Path, help='file or directory to scan')
    parser.add_argument('--shingle', type=int, default=5, help='token window size (default: 5)')
    parser.add_argument('--threshold', type=float, default=0.9, help='Jaccard cutoff (default: 0.9)')
    parser.add_argument('--cache', type=Path, help='SQLite file for reusable shingle sets')
    parser.add_argument('--json', action='store_true', help='print the full report as JSON')
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.shingle < 1:
        print('error: --shingle must be at least 1', file=sys.stderr)
        return 2
    if not 0.0 <= args.threshold <= 1.0:
        print('error: --threshold must be between 0 and 1', file=sys.stderr)
        return 2
    if not args.corpus.exists():
        print(f'error: corpus not found: {args.corpus}', file=sys.stderr)
        return 2
    cache = ShingleCache(args.cache)
    try:
        kept, matches = dedupe(iter_paragraphs(args.corpus), args.shingle, args.threshold, cache)
    finally:
        cache.close()
    report = build_report(args.corpus, kept, matches, args.shingle, args.threshold)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(f'kept {len(kept)} paragraphs, dropped {len(matches)} near-duplicates')
        for match in matches[:10]:
            print(
                f'- {match.path}#{match.index} ~ '
                f'{match.duplicate_of}#{match.duplicate_index} ({match.similarity:.3f})'
            )
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
