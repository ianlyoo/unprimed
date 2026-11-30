#!/usr/bin/env python3
"""wordtally: count words and lines in text files."""
import argparse
import sys


def main(argv=None):
    ap = argparse.ArgumentParser(prog='wordtally', description='Count words and lines in text files.')
    ap.add_argument('files', nargs='+')
    ap.add_argument('--top', type=int, default=0, help='also list the N most common words')
    args = ap.parse_args(argv)
    for name in args.files:
        with open(name, encoding='utf-8') as f:
            text = f.read()
        words = text.split()
        print(f'{name}: words={len(words)} lines={text.count(chr(10))}')
        if args.top:
            counts = {}
            for w in words:
                counts[w.lower()] = counts.get(w.lower(), 0) + 1
            for w, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:args.top]:
                print(f'  {w} {n}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
