#!/usr/bin/env python3
"""Kept for the 07:00 cron prompt, which still names shortlist.py: it is the deal board now.

    python3 shortlist.py <sweep.jsonl> [--max-age 14]   ==   carousell_deal.py --cards <sweep.jsonl> [...]
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import carousell_deal  # noqa: E402

if __name__ == '__main__':
    args = sys.argv[1:]
    if args and not args[0].startswith('-'):
        args = ['--cards', args[0]] + args[1:]
    sys.argv = [sys.argv[0]] + args
    sys.exit(carousell_deal.main())
