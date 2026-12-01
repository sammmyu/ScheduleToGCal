"""Runs the model on every schedule in tests/cases and compares its events with the hand-written answers.

    python tests/run_cases.py                       # the model in config.json
    python tests/run_cases.py --model gemma3:4b     # another model
    python tests/run_cases.py --case messiah_email --show

A case passes when the checks don't block it and the events (date, start, end, type) match exactly.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from checks import preview, review  # noqa: E402
from extract import ExtractionError, ensure_model, ensure_ollama, extract, load_config, unload  # noqa: E402

CASES = ROOT / 'tests' / 'cases'


def key(e: dict) -> tuple:
    return e['date'], e['start'], e['end'], e['type']


def run_case(name: str, model: str, show: bool) -> bool:
    text = (CASES / f'{name}.txt').read_text(encoding='utf-8')
    expected = json.loads((CASES / f'{name}.json').read_text(encoding='utf-8'))
    today = dt.date.fromisoformat(expected['today'])

    started = time.monotonic()
    try:
        result = extract(text, today, model, keep_alive='5m')
    except ExtractionError as e:
        print(f'FAIL  {name}: {e}')
        return False
    seconds = time.monotonic() - started
    result, report = review(text, result, today)

    want = Counter(key(e) for e in expected['events'])
    got = Counter(key(e.model_dump()) for e in result.events)
    missing = sorted((want - got).elements())
    extra = sorted((got - want).elements())
    passed = not missing and not extra and not report.blocks

    print(f'{"PASS" if passed else "FAIL"}  {name}  ({len(result.events)} events, '
          f'{len(report.blocks)} blocks, {len(report.warnings)} warnings, {seconds:.1f}s)')
    for k in missing:
        print(f'        missing: {" ".join(k)}')
    for k in extra:
        print(f'        extra:   {" ".join(k)}')
    for p in report.blocks:
        row = f'row {p.event + 1}: ' if p.event is not None else ''
        print(f'        blocked: {row}{p.message}')
    for want_text in expected.get('unclear_should_include', []):
        if not any(want_text.lower() in u.lower() for u in result.unclear):
            print(f'        note: expected a line with "{want_text}" in unclear; got {result.unclear}')
    if show or not passed:
        print()
        print('\n'.join('        ' + line for line in preview(result, report, width=150).splitlines()))
        print()
    return passed


def main() -> int:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--model', help='Ollama model tag (default: the one in config.json)')
    parser.add_argument('--case', action='append', help='run only this case (repeatable)')
    parser.add_argument('--show', action='store_true', help='print the preview table for passing cases too')
    args = parser.parse_args()

    model = args.model or load_config()['model']
    names = args.case or sorted(p.stem for p in CASES.glob('*.txt'))
    print(f'Model: {model}\n')
    ensure_ollama()
    ensure_model(model)
    try:
        results = [run_case(name, model, args.show) for name in names]
    finally:
        unload(model)
    print(f'\n{sum(results)}/{len(results)} cases passed with {model}')
    return 0 if all(results) else 1


if __name__ == '__main__':
    sys.exit(main())
