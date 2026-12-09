"""Control set: scans the same companies before every release and shows what changed against the previous run.

    python regression_check.py                       scan all companies, save regression/runs/<release>.json
    python regression_check.py --only lidl,colruyt   scan a few
    python regression_check.py --compare OLD.json    also compare with an earlier run (default: the newest other run)
    python regression_check.py --compare-only A.json B.json     compare two saved runs, no scans

What it is for: a change of code that moves a score, adds or removes a finding or moves a passage to "To verify" shows up here before it
is online. What it is not: a test of the live sites. A company that rewrites its website also changes the result, so look at each
difference and decide whether the code or the website caused it. Runs here use the fixed rules only (no AI reader, no external search),
because no keys are set on this computer. Nothing is sent anywhere except the page requests of the scans themselves.
"""
import argparse
import hashlib
import json
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUNS = HERE / 'regression' / 'runs'
COMPANIES = HERE / 'regression' / 'companies.json'
SCORE_JUMP = 10                      # a change of this many points or more is reported as a difference


def _fingerprint(item):
    text = re.sub(r'\W+', ' ', str(item.get('full_claim_text') or item.get('claim') or item.get('matched_phrase') or '')).strip().lower()[:160]
    return f"{item.get('dimension', '')}|{item.get('type', '')}|{hashlib.sha1(text.encode('utf-8')).hexdigest()[:10]}|{text[:70]}"


def snapshot(result, seconds):
    to_verify = result.get('to_verify') or {}
    verify_items = [x for value in to_verify.values() if isinstance(value, list) for x in value if isinstance(x, dict)]
    return {
        'scores': {k: result.get(k) for k in ('global_score', 'green_score', 'social_score', 'overall_score')},
        'risk': result.get('global_risk') or result.get('overall_risk'),
        'confidence': (result.get('confidence') or {}).get('level'),
        'findings': sorted(_fingerprint(f) for f in result.get('findings') or []),
        'to_verify': sorted(_fingerprint(f) for f in verify_items),
        'pages': ((result.get('scan_inventory') or {}).get('summary') or {}).get('website_pages_reviewed'),
        'seconds': round(seconds, 1),
        'phases': (result.get('timings') or {}).get('phases'),
    }


def run(companies, only=None):
    import app
    out = {}
    for company in companies:
        if only and company['key'] not in only:
            continue
        started = time.time()
        try:
            result = app.analyse_url(company['url'], scan_options={'country': company.get('country', 'be'), 'customers': company.get('customers', 'b2c'),
                                                                     'confirmed_name': company['name']})
            out[company['key']] = snapshot(result, time.time() - started)
            s = out[company['key']]
            print(f"{company['key']:<10} {s['seconds']:>6}s  global {s['scores']['global_score']}  findings {len(s['findings'])}  verify {len(s['to_verify'])}", flush=True)
        except Exception as error:               # one company that fails must not stop the others
            out[company['key']] = {'error': f'{type(error).__name__}: {str(error)[:160]}', 'seconds': round(time.time() - started, 1)}
            print(f"{company['key']:<10} ERROR {out[company['key']]['error']}", flush=True)
    return out


def compare(old, new):
    """Lines that describe the differences between two runs; an empty list means nothing moved."""
    lines = []
    for key in sorted(set(old) | set(new)):
        a, b = old.get(key), new.get(key)
        if a is None or b is None:
            lines.append(f'{key}: only in the {"new" if a is None else "old"} run')
            continue
        if 'error' in a or 'error' in b:
            if a.get('error') != b.get('error'):
                lines.append(f"{key}: {'now fails: ' + b['error'] if 'error' in b else 'works again (was: ' + a['error'] + ')'}")
            continue
        for name in ('global_score', 'green_score', 'social_score'):
            x, y = a['scores'].get(name), b['scores'].get(name)
            if isinstance(x, (int, float)) and isinstance(y, (int, float)) and abs(x - y) >= SCORE_JUMP:
                lines.append(f'{key}: {name} {x} -> {y}')
        if a.get('risk') != b.get('risk'):
            lines.append(f"{key}: risk band {a.get('risk')} -> {b.get('risk')}")
        if a.get('confidence') != b.get('confidence'):
            lines.append(f"{key}: confidence {a.get('confidence')} -> {b.get('confidence')}")
        for label in ('findings', 'to_verify'):
            before, after = set(a[label]), set(b[label])
            for gone in sorted(before - after):
                lines.append(f"{key}: {label} - gone: {gone.split('|', 3)[-1]} ({gone.split('|')[1]})")
            for new_item in sorted(after - before):
                lines.append(f"{key}: {label} - new: {new_item.split('|', 3)[-1]} ({new_item.split('|')[1]})")
        if isinstance(a.get('seconds'), (int, float)) and isinstance(b.get('seconds'), (int, float)) and b['seconds'] > 1.5 * a['seconds'] + 10:
            lines.append(f"{key}: much slower ({a['seconds']}s -> {b['seconds']}s)")
    return lines


def _latest_other(release):
    runs = sorted(RUNS.glob('*.json'), key=lambda p: p.stat().st_mtime, reverse=True)
    return next((p for p in runs if p.stem != release), None)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--only', help='comma-separated keys from regression/companies.json')
    parser.add_argument('--compare', help='an earlier run to compare with (default: the newest other run)')
    parser.add_argument('--compare-only', nargs=2, metavar=('OLD', 'NEW'), help='compare two saved runs without scanning')
    args = parser.parse_args(argv)
    if args.compare_only:
        old, new = (json.load(open(p, encoding='utf-8')) for p in args.compare_only)
        differences = compare(old, new)
        print('\n'.join(differences) if differences else 'No differences.')
        return 1 if differences else 0
    sys.path.insert(0, str(HERE))
    import app
    companies = json.load(open(COMPANIES, encoding='utf-8'))
    release = app.APP_RELEASE_LABEL
    new = run(companies, set(args.only.split(',')) if args.only else None)
    RUNS.mkdir(parents=True, exist_ok=True)
    target = RUNS / f'{release}.json'
    previous_same = json.load(open(target, encoding='utf-8')) if target.exists() else None
    saved = dict(previous_same or {}) if args.only else {}              # a partial run updates its companies, it never drops the others
    saved.update(new)
    json.dump(saved, open(target, 'w', encoding='utf-8'), indent=1, ensure_ascii=False)
    print(f'saved {target}')
    earlier = Path(args.compare) if args.compare else _latest_other(release)
    if earlier and earlier.exists():
        old, name = json.load(open(earlier, encoding='utf-8')), earlier.name
    elif previous_same:
        old, name = previous_same, f'the previous run of {release}'
    else:
        print('No earlier run to compare with: this run is the starting point.')
        return 0
    if args.only:
        old = {k: v for k, v in old.items() if k in new}
    differences = compare(old, new)
    print(f'\nCompared with {name}:')
    print('\n'.join(differences) if differences else 'No differences.')
    return 1 if differences else 0


if __name__ == '__main__':
    sys.exit(main())
