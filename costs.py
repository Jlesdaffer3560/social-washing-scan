"""What each scan costs in paid services. Shown on /history only.

While a request runs, every paid call adds a line to its meter (a context variable, also carried into the thread pools). At the end the
totals go to the database: one row per scan or company check and one per step. No page text, documents or answers are kept. Recording
never breaks a scan: a write that fails is reported in one log line and otherwise ignored.
"""
import contextvars
import csv
import hashlib
import io
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from html import escape


def _price(name, default):
    try:
        return float(os.environ.get(name, '') or default)
    except ValueError:
        return default


# US$, list prices checked 2026-12-20; each can be changed with an environment variable of the same name. The AI prices are in ai_layer.PRICES.
TAVILY_USD_PER_CREDIT = _price('TAVILY_USD_PER_CREDIT', 0.008)        # pay-as-you-go
SERPER_USD_PER_CREDIT = _price('SERPER_USD_PER_CREDIT', 0.001)        # US$50 for 50,000
JINA_USD_PER_MTOKEN = _price('JINA_USD_PER_MTOKEN', 0.05)             # only with a key; without one Jina Reader is free

_current = contextvars.ContextVar('cost_meter', default=None)
_connect = None
_redact = str
_ready = False

SCHEMA = (
    '''CREATE TABLE IF NOT EXISTS cost_scans (
        id SERIAL PRIMARY KEY, made_at TIMESTAMPTZ NOT NULL DEFAULT now(), kind TEXT NOT NULL, scan_type TEXT, company TEXT, host TEXT,
        code TEXT, client TEXT, state TEXT, seconds INTEGER, parent INTEGER)''',
    '''CREATE TABLE IF NOT EXISTS cost_lines (
        scan_id INTEGER NOT NULL, step TEXT NOT NULL, model TEXT, calls INTEGER NOT NULL, tokens_in BIGINT NOT NULL,
        tokens_out BIGINT NOT NULL, searches INTEGER NOT NULL, credits DOUBLE PRECISION NOT NULL, usd DOUBLE PRECISION NOT NULL)''',
    'CREATE INDEX IF NOT EXISTS cost_lines_scan ON cost_lines(scan_id)',
    'CREATE INDEX IF NOT EXISTS cost_scans_at ON cost_scans(made_at DESC)',
)


class ContextPool(ThreadPoolExecutor):
    """A thread pool whose tasks see the meter of the request that started them."""

    def submit(self, fn, /, *args, **kwargs):
        return super().submit(contextvars.copy_context().run, fn, *args, **kwargs)


def configure(connect, redact=str):
    """connect() gives a database connection, or None when there is no database. redact() takes connection details out of an error text."""
    global _connect, _redact, _ready
    _connect, _redact, _ready = connect, redact, False


class Meter:
    def __init__(self, kind, client='', code=''):
        self.kind, self.code = kind, str(code or '')
        self.client = hashlib.sha256(str(client or '').encode()).hexdigest()[:12]
        self.scan_type, self.company, self.host, self.state = '', '', '', 'Failed'
        self.started = time.time()
        self.lines, self.lock = {}, threading.Lock()
        self.row, self.saved, self.writing = None, False, threading.Lock()       # its row in the database, once it has been written

    def add(self, step, model='', tokens_in=0, tokens_out=0, searches=0, credits=0.0, usd=0.0):
        with self.lock:
            line = self.lines.setdefault((step, model), [0, 0, 0, 0, 0.0, 0.0])
            for i, value in enumerate((1, tokens_in, tokens_out, searches, credits, usd)):
                line[i] += value or 0
            late = self.saved
        if late:                                        # a call that finished after the scan did is paid for too
            save(self)

    def total(self):
        with self.lock:
            return sum(line[5] for line in self.lines.values())


def add(step, **values):
    meter = _current.get()
    if meter:
        meter.add(step, **values)


def tavily_search(depth='basic'):
    credits = 2 if depth == 'advanced' else 1
    add('Web search (Tavily)', searches=1, credits=credits, usd=credits * TAVILY_USD_PER_CREDIT)


def tavily_extract():
    add('Page reading (Tavily Extract)', credits=0.2, usd=0.2 * TAVILY_USD_PER_CREDIT)        # one credit per five pages


def serper_search(results=10):
    credits = 2 if results > 10 else 1
    add('Web search (Serper)', searches=1, credits=credits, usd=credits * SERPER_USD_PER_CREDIT)


def jina_read(text, with_key):
    tokens = len(text or '') // 4                                       # an estimate: the answer does not report it
    add('Page reading (Jina Reader)', tokens_in=tokens, usd=tokens * JINA_USD_PER_MTOKEN / 1e6 if with_key else 0.0)


def ai(step, model, tokens_in, tokens_out, prices):
    price_in, price_out = prices.get(model, (0.0, 0.0))
    add(step, model=model, tokens_in=tokens_in, tokens_out=tokens_out, usd=(tokens_in * price_in + tokens_out * price_out) / 1e6)


@contextmanager
def meter(kind, client='', code=''):
    """Surrounds one scan ('scan') or company check ('lookup'). The caller sets company, host and state."""
    current = Meter(kind, client, code)
    mark = _current.set(current)
    try:
        yield current
    finally:
        _current.reset(mark)
        save(current)


@contextmanager
def _database():
    global _ready
    conn = _connect() if _connect else None
    if conn is None:
        yield None
        return
    try:
        with conn.cursor() as cur:
            if not _ready:
                for statement in SCHEMA:
                    cur.execute(statement)
            yield cur
        conn.commit()
        _ready = True
    finally:
        conn.close()


def save(current):
    """Writes the meter; called again for calls that finish after the scan did."""
    with current.writing:
        with current.lock:
            current.saved = True
            lines = {key: list(line) for key, line in current.lines.items()}
        if current.kind == 'lookup' and not lines:
            return
        try:
            with _database() as cur:
                if cur is None:
                    return
                row = current.row
                if row is None:
                    cur.execute('INSERT INTO cost_scans (kind,scan_type,company,host,code,client,state,seconds) VALUES (%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id',
                                (current.kind, current.scan_type, current.company[:200], current.host[:200], current.code[:80], current.client,
                                 current.state, int(time.time() - current.started)))
                    row = cur.fetchone()[0]
                else:
                    cur.execute('DELETE FROM cost_lines WHERE scan_id=%s', (row,))
                for (step, model), (calls, tokens_in, tokens_out, searches, credits, usd) in lines.items():
                    cur.execute('INSERT INTO cost_lines VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)',
                                (row, step, model, calls, tokens_in, tokens_out, searches, credits, usd))
            current.row = row                           # only after the commit
        except Exception as exc:
            print(f'[costs] not recorded ({type(exc).__name__}: {str(_redact(str(exc)))[:120]})', file=sys.stderr, flush=True)


# The company check just before a scan belongs to it: same access code, same company or website, scan within two hours. Matched when
# the page is read, not by IP address alone: behind the host's proxies that can differ from one request to the next. When two people
# scan the same company with one code, the scan from the same address goes first.
ROWS_SQL = (
    "SELECT l.id, to_char(l.made_at AT TIME ZONE 'Europe/Brussels','DD Mon YYYY HH24:MI'), to_char(l.made_at AT TIME ZONE 'Europe/Brussels','YYYY-MM'), "
    "l.kind, l.scan_type, l.company, l.code, l.state, l.seconds, "
    "CASE WHEN l.kind='lookup' THEN (SELECT s.id FROM cost_scans s WHERE s.kind='scan' AND s.code=l.code "
    "AND s.made_at >= l.made_at AND s.made_at < l.made_at + interval '2 hours' "
    "AND ((l.host <> '' AND s.host=l.host) OR (l.company <> '' AND lower(s.company)=lower(l.company))) ORDER BY (s.client=l.client) DESC NULLS LAST, s.id LIMIT 1) END "
    "FROM cost_scans l ORDER BY l.made_at DESC")


def overview():
    """(rows, lines) of everything kept, or None without a database."""
    try:
        with _database() as cur:
            if cur is None:
                return None
            cur.execute(ROWS_SQL)
            keys = ('id', 'when', 'month', 'kind', 'scan_type', 'company', 'code', 'state', 'seconds', 'parent')
            rows = [dict(zip(keys, row)) for row in cur.fetchall()]
            cur.execute('SELECT scan_id, step, model, calls, tokens_in, tokens_out, searches, credits, usd FROM cost_lines')
            keys = ('scan_id', 'step', 'model', 'calls', 'tokens_in', 'tokens_out', 'searches', 'credits', 'usd')
            return rows, [dict(zip(keys, row)) for row in cur.fetchall()]
    except Exception as exc:
        print(f'[costs] could not be read ({type(exc).__name__}: {str(_redact(str(exc)))[:120]})', file=sys.stderr, flush=True)
        return None


def summarise(rows, lines, now_month=None):
    """One entry per scan (with its company check) and per company check without a scan, and the totals."""
    by_id = {}
    for line in lines:
        by_id.setdefault(line['scan_id'], []).append(line)
    entries = {row['id']: dict(row, steps=list(by_id.get(row['id'], []))) for row in rows if not row['parent']}
    for row in rows:
        if row['parent'] in entries:
            entries[row['parent']]['steps'] += by_id.get(row['id'], [])
    out = list(entries.values())
    for entry in out:
        for field in ('usd', 'tokens_in', 'tokens_out', 'searches'):
            entry[field] = sum(step[field] for step in entry['steps'])
    months = {}
    for entry in out:
        month = months.setdefault(entry['month'], dict(month=entry['month'], scans=0, checks=0, usd=0.0))
        month['scans' if entry['kind'] == 'scan' else 'checks'] += 1
        month['usd'] += entry['usd']
    companies = {}
    for entry in out:                                   # newest first, so the first one seen is the latest
        company = companies.setdefault((entry['company'] or '').strip().lower(),
                                       dict(company=entry['company'] or 'Not given', scans=0, usd=0.0, scan_usd=0.0, last='', entries=[]))
        company['entries'].append(entry)
        company['usd'] += entry['usd']
        if entry['kind'] == 'scan':
            company['scans'] += 1
            company['scan_usd'] += entry['usd']
            company['last'] = company['last'] or entry['when']
    finished = [e['usd'] for e in out if e['kind'] == 'scan' and e['state'] == 'Ready']
    now_month = now_month or time.strftime('%Y-%m')
    return dict(entries=out, companies=list(companies.values()), months=sorted(months.values(), key=lambda m: m['month'], reverse=True),
                total=sum(e['usd'] for e in out), this_month=months.get(now_month, {}).get('usd', 0.0),
                scans=sum(1 for e in out if e['kind'] == 'scan'), average=sum(finished) / len(finished) if finished else None)


def _usd(value):
    return 'US$ 0.00' if not value else f'US$ {value:.3f}' if value < 0.1 else f'US$ {value:.2f}'


def _what(entry):
    if entry['kind'] != 'scan':
        return 'Company check, no scan'
    return 'Document scan' if entry['scan_type'] == 'document' else 'Website scan'


def _minutes(seconds):
    return f'{seconds // 60}:{seconds % 60:02d}' if seconds is not None else ''


def _entry_html(entry):
    """One scan (or a company check that no scan followed) with what each step of it cost."""
    steps = ''.join(
        f"<li>{escape(s['step'])}{' (' + str(s['calls']) + '&times;)' if s['calls'] > 1 else ''}: {_usd(s['usd'])}"
        + (f" &middot; {s['tokens_in']:,} read &middot; {s['tokens_out']:,} written" if s['tokens_in'] or s['tokens_out'] else '')
        + (f" &middot; {s['credits']:g} credit(s)" if s['credits'] else '') + (f" &middot; {escape(s['model'])}" if s['model'] else '') + '</li>'
        for s in entry['steps'])
    facts = [escape(entry['when']), _what(entry), escape(entry['code'] or ''),
             _minutes(entry['seconds']) + ' min' if entry['kind'] == 'scan' else '',
             'not finished' if entry['kind'] == 'scan' and entry['state'] != 'Ready' else '']
    return (f"<li><strong>{_usd(entry['usd'])}</strong> &middot; " + ' &middot; '.join(f for f in facts if f)
            + (f'<ul style="padding-left:18px">{steps}</ul>' if steps else '') + '</li>')


def section_html(shown=50):
    """The card on /history."""
    head = '<div class="card"><h2 style="margin:0 0 8px;font-size:18px">Scan costs</h2>'
    data = overview()
    if data is None:
        return head + '<p class="small" style="margin:0">The costs cannot be shown: the database is not available.</p></div>'
    summary = summarise(*data)
    if not summary['entries']:
        return head + '<p class="small" style="margin:0">No costs recorded yet. They are recorded from the moment this feature went live.</p></div>'
    tile = lambda label, value: (f'<div style="border:1px solid #dbe2ea;border-radius:8px;padding:10px 16px;min-width:180px">'
                                 f'<div class="small">{label}</div><div style="font-size:22px;font-weight:700">{value}</div></div>')
    tiles = ('<div style="display:flex;gap:12px;flex-wrap:wrap;margin-bottom:14px">' + tile('This month', _usd(summary['this_month']))
             + tile('Average per finished scan', _usd(summary['average']) if summary['average'] is not None else '&mdash;')
             + tile(f"All recorded scans ({summary['scans']})", _usd(summary['total'])) + '</div>')
    months = ''.join(f"<tr><td>{escape(m['month'])}</td><td>{m['scans']}</td><td nowrap><strong>{_usd(m['usd'])}</strong></td></tr>"
                     for m in summary['months'])
    body = ''
    for company in summary['companies'][:shown]:
        each = ''.join(_entry_html(entry) for entry in company['entries'])
        per_scan = _usd(company['scan_usd'] / company['scans']) if company['scans'] else '&mdash;'
        body += (f"<tr><td>{escape(company['company'])}<details><summary class=\"small\">Details</summary>"
                 f"<ul class=\"small\" style=\"margin:4px 0 0;padding-left:18px\">{each}</ul></details></td>"
                 f"<td>{company['scans']}</td><td>{escape(company['last']) or '&mdash;'}</td><td nowrap>{per_scan}</td>"
                 f"<td nowrap><strong>{_usd(company['usd'])}</strong></td></tr>")
    count = len(summary['companies'])
    more = f'<p class="small">The {shown} most recent of {count} companies are shown; the download has all of them.</p>' if count > shown else ''
    return (head + tiles
            + '<p style="margin:0 0 6px"><strong>Cost per company</strong></p>'
            + '<div style="overflow-x:auto"><table><thead><tr><th>Company</th><th>Scans</th><th>Last scan</th><th>Cost per scan</th><th>Total cost</th></tr></thead>'
              f'<tbody>{body}</tbody></table></div>{more}'
            + '<p style="margin:16px 0 6px"><strong>Cost per month</strong></p>'
            + f'<table><thead><tr><th>Month</th><th>Scans</th><th>Cost</th></tr></thead><tbody>{months}</tbody></table>'
            + '<p style="margin:14px 0 0"><a class="btn secondary" href="/history/costs.csv">Download costs (CSV)</a></p>'
            + f'<p class="small" style="margin:10px 0 0">Calculated at list prices from the use each service reports (Jina Reader: estimated): the AI model, Tavily '
              f'US$ {TAVILY_USD_PER_CREDIT:g} per credit, Serper US$ {SERPER_USD_PER_CREDIT:g} per credit. A call that broke off is not included and free '
              'allowances are not deducted, so an invoice can differ. Fixed costs such as hosting are not included.</p></div>')


def export_csv():
    data = overview()
    out = io.StringIO()
    writer = csv.writer(out, delimiter=';')
    writer.writerow(['date', 'company', 'type', 'access_code', 'result', 'seconds', 'step', 'model', 'calls', 'tokens_read', 'tokens_written', 'searches', 'credits', 'cost_usd'])

    def safe(value):                                    # a company name is user input: never a spreadsheet formula
        text = str(value or '')
        return "'" + text if text[:1] in ('\t', '\r', '\n') or text.lstrip()[:1] in ('=', '+', '-', '@') else text

    for entry in summarise(*data)['entries'] if data else []:
        for s in entry['steps'] or [dict(step='', model='', calls=0, tokens_in=0, tokens_out=0, searches=0, credits=0, usd=0.0)]:
            writer.writerow([entry['when'], safe(entry['company']), _what(entry), safe(entry['code']), entry['state'] if entry['kind'] == 'scan' else '',
                             entry['seconds'], s['step'], s['model'], s['calls'], s['tokens_in'], s['tokens_out'], s['searches'], f"{s['credits']:g}".replace('.', ','),
                             f"{s['usd']:.5f}".replace('.', ',')])
    return out.getvalue()
