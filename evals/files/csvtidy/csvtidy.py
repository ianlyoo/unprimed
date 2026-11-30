#!/usr/bin/env python3
"""csvtidy: trim whitespace in every cell of a CSV file."""
import argparse
import csv
import sys


def main(argv=None):
    ap = argparse.ArgumentParser(prog='csvtidy', description='Trim whitespace in every cell of a CSV file.')
    ap.add_argument('--input', required=True, help='the CSV file to read')
    ap.add_argument('--output', help='where to write the result (default: print it)')
    args = ap.parse_args(argv)
    with open(args.input, newline='', encoding='utf-8') as f:
        rows = [[cell.strip() for cell in row] for row in csv.reader(f)]
    out = open(args.output, 'w', newline='', encoding='utf-8') if args.output else sys.stdout
    csv.writer(out, lineterminator='\n').writerows(rows)
    return 0


if __name__ == '__main__':
    sys.exit(main())
