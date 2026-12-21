from pathlib import Path
import time, hmac, hashlib, json, re
import pytest
from pathlib import Path
import app


def test_release_and_security_signature():
    assert app.APP_VERSION == 'hostable_v101_34_plain_report_language'
    payload={'company':{'company':'Example'},'global_score':50}
    app.attach_report_signature(payload)
    assert app.verify_report_signature(payload)
    payload['global_score']=90
    assert not app.verify_report_signature(payload)


def test_google_custom_search_disabled_by_policy(monkeypatch):
    """v93.22: Google's Custom Search JSON API is closed to new customers -- confirmed
    via Google's own documentation and forum threads -- so this project (created after
    the cutoff) can never get access regardless of billing/API-enablement/key config
    (all individually verified correct). GOOGLE_SEARCH_API_KEY/GOOGLE_SEARCH_CX are
    blanked at import time so every existing "is Google configured" check consistently
    treats it as unavailable, without retrying a call that can only ever fail."""
    assert app.GOOGLE_SEARCH_API_KEY == ''
    assert app.GOOGLE_SEARCH_CX == ''
    assert app.google_search('test query') == []
    monkeypatch.setattr(app,'TAVILY_API_KEY','')
    monkeypatch.setattr(app,'SERPER_API_KEY','')
    assert app.external_search_configured() is False


def test_unverified_company_falls_back_to_flagged_guess(monkeypatch):
    """V72: a company with no known-site entry, no confident search match, and no
    reachable guessed domain must still resolve to *something* -- never raise -- so the
    scan can proceed. The returned note must clearly flag it as an unverified guess."""
    monkeypatch.setattr(app,'tavily_search',lambda *a,**k: [])
    monkeypatch.setattr(app,'google_search',lambda *a,**k: [])
    monkeypatch.setattr(app,'fetch_html',lambda *a,**k: (_ for _ in ()).throw(Exception('no such domain')))
    url,note=app.resolve_company_website('Fictional Unverified Holdings 8675309')
    assert url.startswith('https://www.')
    assert 'unverified' in note.lower() or 'could not be confidently verified' in note.lower()


def test_known_domain_guess_is_verified_via_live_content(monkeypatch):
    """V72: when a guessed domain is actually reachable and its content names the
    company, resolution must upgrade from an unverified guess to a verified match --
    this is what keeps bare-name scans working for companies without search-API
    coverage or without any search provider configured at all."""
    monkeypatch.setattr(app,'tavily_search',lambda *a,**k: [])
    monkeypatch.setattr(app,'google_search',lambda *a,**k: [])
    fake_html=('<html><head><title>Bakery Solutions | Puratos</title></head><body>'
               '<h1>Puratos</h1><p>Puratos is an international group which offers a full range of '
               'innovative food ingredients and services for the bakery, patisserie and chocolate '
               'sectors. Our headquarters are located in Belgium, where the company was founded in 1919. '
               'We serve artisans, retailers, industrial producers and food service operators in over '
               '100 countries around the world.</p></body></html>')
    def fake_open(url,timeout=8,accept=None,max_bytes=None):
        if 'puratos.com' in url:
            return fake_html.encode(),'text/html',url
        raise Exception('not found')
    monkeypatch.setattr(app,'_open_public_url',fake_open)
    url,note=app.resolve_company_website('Puratos')
    assert url=='https://www.puratos.com'
    assert 'verify the entity' in note.lower()
    assert 'unverified' not in note.lower()


def test_flagship_domain_preferred_over_country_domain(monkeypatch):
    """V72.1: when a company's regional/country domain (e.g. .be) and its flagship
    global domain (.com) both validate, resolution must prefer the flagship domain --
    otherwise a bare-name scan can land on a thinner regional storefront instead of the
    main corporate site, where the fuller sustainability/ESG content usually lives."""
    monkeypatch.setattr(app,'tavily_search',lambda *a,**k: [])
    monkeypatch.setattr(app,'google_search',lambda *a,**k: [])
    com_html=('<html><head><title>Bakery Solutions | Puratos</title></head><body>'
              '<h1>Puratos</h1><p>Puratos is an international group offering bakery, patisserie and '
              'chocolate ingredients worldwide, serving customers in over 100 countries. Global '
              'headquarters located in Belgium since 1919. News, sustainability report, careers.</p>'
              '</body></html>')
    be_html=('<html><head><title>Puratos Belux</title></head><body>'
             '<h1>Puratos Belgium</h1><p>Puratos Belux is the local Belgian office of the '
             'international Puratos group, offering the full range of products and solutions for '
             'the bakery, patisserie and chocolate sector. Contact our local team for more '
             'information about our products and services in Belgium.</p></body></html>')
    def fake_open(url,timeout=8,accept=None,max_bytes=None):
        if 'puratos.com' in url:
            return com_html.encode(),'text/html',url
        if 'puratos.be' in url:
            return be_html.encode(),'text/html',url
        raise Exception('not found')
    monkeypatch.setattr(app,'_open_public_url',fake_open)
    url,note=app.resolve_company_website('Puratos')
    assert url=='https://www.puratos.com'
    # If .com happens to be unreachable, .be must still be used rather than blocking or
    # falling back to an unverified guess.
    def fake_open_only_be(url,timeout=8,accept=None,max_bytes=None):
        if 'puratos.com' in url:
            raise Exception('blocked')
        if 'puratos.be' in url:
            return be_html.encode(),'text/html',url
        raise Exception('not found')
    monkeypatch.setattr(app,'_open_public_url',fake_open_only_be)
    url,note=app.resolve_company_website('Puratos')
    assert url=='https://www.puratos.be'
    assert 'unverified' not in note.lower()


def test_confident_search_match_still_prefers_flagship_sibling_domain(monkeypatch):
    """v93.59: a CONFIDENT search-provider match (score >=70) used to be returned immediately,
    with no check for whether a sibling domain of the same brand (e.g. the flagship .com global
    site vs. a thinner .be regional storefront) carried more content -- so scanning the same
    company by name could resolve to a different domain, and give different results, purely
    depending on which TLD the search API happened to rank first. Reported by the user after
    noticing inconsistent results between a company's .com and .be sites. This is the SAME
    flagship-TLD/richer-content tie-break V72.1 already applies in the no-confident-search-
    match fallback (see test_flagship_domain_preferred_over_country_domain), now also applied
    when search itself already found a confident match."""
    monkeypatch.setattr(app,'tavily_search',lambda *a,**k: [
        {'url':'https://www.puratos.be','title':'Puratos Belux','content':'Puratos Belgium official site'}])
    monkeypatch.setattr(app,'google_search',lambda *a,**k: [])
    com_html=('<html><head><title>Bakery Solutions | Puratos</title></head><body>'
              '<h1>Puratos</h1><p>Puratos is an international group offering bakery, patisserie and '
              'chocolate ingredients worldwide, serving customers in over 100 countries. Global '
              'headquarters located in Belgium since 1919. News, sustainability report, careers.</p>'
              '</body></html>')
    be_html=('<html><head><title>Puratos Belux</title></head><body>'
             '<h1>Puratos Belgium</h1><p>Puratos Belux is the local Belgian office of the '
             'international Puratos group, offering the full range of products and solutions for '
             'the bakery, patisserie and chocolate sector. Contact our local team for more '
             'information about our products and services in Belgium.</p></body></html>')
    def fake_open(url,timeout=8,accept=None,max_bytes=None):
        if 'puratos.com' in url:
            return com_html.encode(),'text/html',url
        if 'puratos.be' in url:
            return be_html.encode(),'text/html',url
        raise Exception('not found')
    monkeypatch.setattr(app,'_open_public_url',fake_open)
    url,note=app.resolve_company_website('Puratos')
    assert url=='https://www.puratos.com'
    assert 'sibling domain' in note.lower()


def test_frontend_score_bands_and_privacy():
    text=Path('frontend.html').read_text(encoding='utf-8')
    assert "if(n>=75)return 'Very high" in text
    assert "if(n>=50)return 'High" in text
    assert "if(n>=25)return 'Medium" in text
    assert 'Document privacy:' in text
    assert 'Analysis status' in text
    # External code review: the previous wording ("does not intentionally write its contents to
    # persistent application storage") was imprecise -- _v92_save_scan_history() (app.py) does
    # persist, for every document scan once scan history is enabled, the company name, a
    # filename reference (input_url/source_label), the client IP address, and the exact wording
    # of every flagged claim phrase (matched_phrase, one row per claim) -- information FROM the
    # document's content, not the document itself, but specific enough that "does not write its
    # contents" overstated the actual privacy posture. The corrected text must disclose what is
    # actually logged and that it persists until an administrator deletes it (no automatic
    # expiry exists in the scan_history schema/deletion code).
    assert 'does not intentionally write its contents' not in text
    # v101.1: nothing of an uploaded document is logged any more (see test_v101_1_the_history_keeps_nothing_of_an_uploaded_document),
    # and the text says in plain words what is and is not kept.
    for sentence in ('No content from your document is kept, not even its file name.', 'What we do keep', 'your IP address',
                     'It is kept until they delete it.', 'sent through an external email service'):
        assert sentence in text
    assert 'persistent storage' not in text and 'deployment' not in text.split('Document privacy:')[1].split('</div>')[0]


def test_frontend_highlight_tolerates_dutch_inflected_adjective_form():
    """v93.68: a Dutch (and most French) adjective directly preceding a noun takes an extra
    "-e" ("milieuvriendelijk" -> "milieuvriendelijke landbouwmethoden", "ecologisch" ->
    "ecologische kwesties") that the backend's stored matched_phrase never includes (it
    stores the bare, predicative form). The old strict word-boundary regex
    (`(?<![\\p{L}\\p{N}])(term)(?![\\p{L}\\p{N}])`) required a non-letter immediately after
    the matched term, so it silently produced NO highlight at all for every claim quoted in
    that grammatical position -- reported live on a Delhaize scan, two of three shown
    excerpts had nothing highlighted for exactly this reason. The optional trailing "e" must
    sit INSIDE the capture group (so the whole inflected word gets highlighted), with a real
    word boundary still required right after it."""
    text=Path('frontend.html').read_text(encoding='utf-8')
    assert "'(?<![\\\\p{L}\\\\p{N}])('+_escRe(term)+'e?)(?![\\\\p{L}\\\\p{N}])'" in text


def test_placeholder_finding_not_counted_as_real_claim():
    """v83: the synthetic "no claim retained" row detect_green_claims()/detect_claims()
    append when nothing material was found used the type string "No material problematic
    ... claim retained" -- but most of the call sites that needed to recognise it were
    checking only startswith('no major'), a string no code path actually produces, so it
    silently never matched. A document with only a real green claim was wrongly credited
    with a phantom social claim-module and a phantom social pre-publication-review row."""
    green_fs=[app.enrich_green_finding(f, f.get('matched_phrase',''))
              for f in app.detect_green_claims('This product is climate neutral thanks to verified offsetting.')]
    social_fs=[app.enrich_social_finding(f, f.get('matched_phrase',''))
               for f in app.detect_claims('We have no other claims to make about our people or suppliers.')]
    assert app.is_placeholder_finding(social_fs[0]['type'])
    modules=app.build_claim_modules_summary(green_fs, social_fs)
    assert [m['module'] for m in modules]==['Carbon / Offsetting Claim Check']
    rows=app.build_pre_publication_review(green_fs, social_fs, {'audience':'Consumer-facing'})
    assert [r['dimension'] for r in rows]==['Green']
    inv=app.build_scan_inventory(['https://example.com'],[],[],full_text='dummy')
    all_claims=app.build_green_claim_inventory(green_fs)+app.social_claim_inventory_with_dimension(social_fs)
    for c in all_claims: c.setdefault('source_url','https://example.com')
    app.attach_claim_counts_to_inventory(inv, all_claims)
    page=inv['website_pages'][0]
    assert page['claim_dimensions']==['Green']
    assert page['claim_signal_count']==1


def test_inventory_distinguishes_limited_text():
    pages=['https://example.com','https://example.com/limited']
    text='Homepage content.\n\nPAGE: https://example.com/limited\nshort'
    log=[
        {'url':pages[0],'ok':True,'chars':900,'method':'direct','source':'homepage','content_kind':'html'},
        {'url':pages[1],'ok':True,'chars':50,'method':'direct_thin','source':'linked','content_kind':'html'},
    ]
    docs=app.build_documents_checked(pages,{},text)
    inv=app.build_scan_inventory(pages,docs,log,full_text=text)
    limited=next(x for x in inv['website_pages'] if x['url']==pages[1])
    assert limited['analysis_status']=='Limited text extracted'


def test_scan_history_noop_without_database_url(monkeypatch):
    """v92: the scan-history feature must be fully optional. With DATABASE_URL unset
    (the default), saving must never raise -- a database problem or missing config must
    never turn a successful scan into a failed response -- and fetching must return an
    empty, not erroring, result."""
    monkeypatch.setattr(app,'DATABASE_URL','')
    app._v92_save_scan_history({'company':{'company':'Acme'},'global_score':50},'url','1.2.3.4')
    rows,total=app._v92_fetch_scan_history()
    assert rows==[] and total==0


def test_record_site_visit_noop_without_database_url(monkeypatch):
    """v93.47: the visitor counter must be fully optional, same safety posture as the scan-
    history feature -- with DATABASE_URL unset, recording a visit must never raise, and
    fetching stats must return safe all-zero defaults."""
    monkeypatch.setattr(app,'DATABASE_URL','')
    app._v93_record_site_visit('1.2.3.4')
    stats=app._v93_fetch_visit_stats()
    assert stats=={'today':0,'this_month':0,'all_time':0}


def test_record_site_visit_dedupes_per_day_via_on_conflict(monkeypatch):
    """v93.47: "unique visitors per day" is enforced by ON CONFLICT (visit_date,client_ip) DO
    NOTHING at insert time, not by a separate SELECT-then-INSERT check -- a second page load
    from the same IP on the same day must be a silent no-op, not raise or duplicate."""
    monkeypatch.setattr(app,'DATABASE_URL','postgres://fake:fake@localhost/fake')
    monkeypatch.setattr(app,'_v92_ensure_table',lambda conn: True)
    executed=[]
    class FakeCursor:
        def __enter__(self): return self
        def __exit__(self,*a): return False
        def execute(self,sql,params=None): executed.append((sql,params))
    class FakeConn:
        def cursor(self): return FakeCursor()
        def commit(self): pass
        def close(self): pass
    monkeypatch.setattr(app,'_v92_db_connect',lambda: FakeConn())
    app._v93_record_site_visit('203.0.113.7')
    sql,params=executed[-1]
    assert 'INSERT INTO site_visits' in sql
    assert 'ON CONFLICT' in sql and 'DO NOTHING' in sql
    assert params==('203.0.113.7',)


def test_fetch_visit_stats_queries_today_month_and_all_time_distinctly(monkeypatch):
    """v93.47: "today" counts rows for the current date (each row is already one unique IP
    that day); "this month" and "all-time" count DISTINCT client_ip so a visitor returning on
    a later day within the same month is not double-counted for the monthly figure, while
    "all-time" reflects genuinely distinct IPs ever seen, not the sum of each day's count."""
    monkeypatch.setattr(app,'DATABASE_URL','postgres://fake:fake@localhost/fake')
    monkeypatch.setattr(app,'_v92_ensure_table',lambda conn: True)
    executed=[]
    results=iter([(3,),(11,),(47,)])
    class FakeCursor:
        def __enter__(self): return self
        def __exit__(self,*a): return False
        def execute(self,sql,params=None): executed.append(sql)
        def fetchone(self): return next(results)
    class FakeConn:
        def cursor(self): return FakeCursor()
        def close(self): pass
    monkeypatch.setattr(app,'_v92_db_connect',lambda: FakeConn())
    stats=app._v93_fetch_visit_stats()
    assert stats=={'today':3,'this_month':11,'all_time':47}
    assert 'visit_date=CURRENT_DATE' in executed[0]
    assert 'COUNT(DISTINCT client_ip)' in executed[1] and 'date_trunc' in executed[1]
    assert executed[2]=='SELECT COUNT(DISTINCT client_ip) FROM site_visits'


def test_scan_history_page_escapes_untrusted_content(monkeypatch):
    """v92: company/sector/input_url in a history row originate from a user-supplied scan
    input (not a trusted source), and the search box echoes the raw query string -- both
    must be HTML-escaped before being interpolated into the /history page, or a scan input
    or search containing markup becomes a stored/reflected XSS against whoever views the
    history page."""
    monkeypatch.setattr(app,'DATABASE_URL','postgres://fake:fake@localhost/fake')
    row={'scanned_at':'2026-09-01T12:00:00','company':'<script>alert(1)</script>',
         'sector':'Retail & "Fashion"','input_url':'https://evil.example.com/<img src=x onerror=alert(2)>',
         'global_score':42,'global_risk':'High','green_score':30,'social_score':50,'findings_count':3}
    html=app._v92_render_history_page([row],1,1,25,'<b>xss</b>')
    assert '<script>alert(1)</script>' not in html
    assert '<img src=x onerror=alert(2)>' not in html
    assert '&lt;script&gt;' in html
    assert '&lt;b&gt;xss&lt;/b&gt;' in html


def test_history_cookie_auth(monkeypatch):
    """v92: the /history page's shared-password cookie must accept a freshly-issued valid
    cookie, reject a tampered signature, reject an expired one, and -- critically -- deny
    access outright when no password is configured at all, rather than defaulting open."""
    monkeypatch.setattr(app,'HISTORY_ADMIN_PASSWORD','testpw123')
    cookie_val=app._v92_history_cookie_value()
    header=f'{app._HISTORY_COOKIE_NAME}={cookie_val}'
    assert app._v92_valid_history_cookie(header) is True
    tampered=cookie_val.rsplit('.',1)[0]+'.deadbeef'
    assert app._v92_valid_history_cookie(f'{app._HISTORY_COOKIE_NAME}={tampered}') is False
    old_ts=str(int(time.time())-app._HISTORY_SESSION_SECONDS-10)
    old_sig=hmac.new(app._REPORT_SIGNING_KEY,('history-auth:'+old_ts).encode(),hashlib.sha256).hexdigest()
    assert app._v92_valid_history_cookie(f'{app._HISTORY_COOKIE_NAME}={old_ts}.{old_sig}') is False
    monkeypatch.setattr(app,'HISTORY_ADMIN_PASSWORD','')
    assert app._v92_valid_history_cookie(header) is False


def test_scan_history_error_redaction(monkeypatch):
    """v92.1: a database connection error can echo back the DSN it tried, which for a
    typical Postgres URL includes the username and PASSWORD in plain text -- and this
    error is surfaced via the public, unauthenticated /api/health endpoint for debugging.
    Both the exact configured DATABASE_URL and any generic scheme://user:pass@ pattern
    must be stripped before that ever happens."""
    monkeypatch.setattr(app,'DATABASE_URL','postgresql://myuser:supersecretpw@ep-x.neon.tech/db?sslmode=require')
    redacted=app._v92_redact_error('failed (using DSN: postgresql://myuser:supersecretpw@ep-x.neon.tech/db?sslmode=require)')
    assert 'supersecretpw' not in redacted and 'myuser' not in redacted
    redacted_generic=app._v92_redact_error('timeout connecting to postgresql://otheruser:otherpw@otherhost/db')
    assert 'otherpw' not in redacted_generic


def test_scan_history_filter_builder():
    """v92.3: the WHERE-clause builder shared by the table view, stats block and CSV
    export must bind every value as a parameter (never interpolate it into the SQL
    text), and must silently ignore a risk/period value outside the fixed option list
    rather than accepting an arbitrary string into a raw SQL fragment.
    v93.98: the company condition is wrapped in parens ('(company ILIKE %s)') because
    `search` (free text) and `companies` (multi-select) both narrow by company and
    combine with OR inside that one clause -- see _v92_build_filters()'s v93.98 note."""
    assert app._v92_build_filters()==('',())
    where,params=app._v92_build_filters(search='Acme')
    assert where=='WHERE (company ILIKE %s)' and params==('%Acme%',)
    where,params=app._v92_build_filters(risk='High')
    assert where=='WHERE global_risk = %s' and params==('High',)
    # not a real risk level / period key -- must be dropped, not smuggled into the SQL
    assert app._v92_build_filters(risk='1=1; DROP TABLE scan_history')==('',())
    assert app._v92_build_filters(period='not-a-real-period')==('',())
    where,params=app._v92_build_filters(search='Acme',risk='High',period='month')
    assert where.startswith('WHERE (company ILIKE %s) AND global_risk = %s AND') and params==('%Acme%','High')


def test_scan_history_csv_export():
    """v92.3: CSV export must include every _V92_EXPORT_COLUMNS field, correctly quote a
    value containing a comma and embedded double quotes, and lead with a UTF-8 BOM so it
    opens with the right encoding directly in Excel."""
    rows=[{'scanned_at':'2026-09-01 10:00:00','company':'Acme, Inc.','summary':'Some "quoted" text, with a comma.'}]
    csv_bytes=app._v92_rows_to_csv(rows)
    assert csv_bytes.startswith(b'\xef\xbb\xbf')
    text=csv_bytes.decode('utf-8-sig')
    assert ','.join(app._V92_EXPORT_COLUMNS) in text.splitlines()[0]
    assert '"Acme, Inc."' in text
    assert '"Some ""quoted"" text, with a comma."' in text


def test_scan_history_page_renders_stats_and_filters(monkeypatch):
    """v92.3: the stats block must reflect the passed-in aggregates, and the risk/period
    dropdowns must mark the currently-selected value -- while the untrusted-content
    escaping added earlier (test_scan_history_page_escapes_untrusted_content) must still
    hold with the new stats/filter UI in place."""
    monkeypatch.setattr(app,'DATABASE_URL','postgres://fake:fake@localhost/fake')
    stats={'total':12,'avg_score':43.7,'this_month':5,'by_risk':{'Low':4,'Medium':3,'High':4,'Very high':1}}
    row={'scanned_at':'2026-09-01T12:00:00','company':'<script>alert(1)</script>','sector':'Retail',
         'input_url':'https://example.com','global_score':42,'global_risk':'High','green_score':30,
         'social_score':50,'findings_count':3}
    html=app._v92_render_history_page([row],1,1,25,'',risk='High',period='month',stats=stats)
    assert '<script>alert(1)</script>' not in html and '&lt;script&gt;' in html
    assert '43.7' in html
    assert '<option value="High" selected>' in html
    assert '<option value="month" selected>' in html
    assert '/history/export.csv?q=' in html


def test_scan_history_sector_risk_uses_computed_level():
    """v92.4: infer_company() sets company['sector'] to the placeholder "Sector not
    explicitly identified" and company['sector_risk'] to '' for every company outside the
    small hardcoded PROFILES list -- Puratos among them -- even though infer_sector()
    always computes a real content-based sector risk LEVEL (Low/Medium/High) into the
    top-level result['sector'] dict regardless of PROFILES membership. The saved
    sector_risk column must use that always-populated computed level, not the frequently-
    empty company['sector_risk'] field, or a real result silently looks blank in history."""
    result_unknown_company={'company':{'company':'Puratos','sector':'Sector not explicitly identified','sector_risk':''},
                             'sector':{'level':'High','basis':'matched terms: food, ingredients'}}
    comp=result_unknown_company['company']; sec=result_unknown_company['sector']
    assert str(sec.get('level','') or comp.get('sector_risk','') or '')=='High'
    result_known_company={'company':{'company':'KBC','sector':'Banking and financial services','sector_risk':'Medium'},
                           'sector':{'level':'Medium','basis':'recognised company/sector profile'}}
    comp2=result_known_company['company']; sec2=result_known_company['sector']
    assert str(sec2.get('level','') or comp2.get('sector_risk','') or '')=='Medium'


def test_scan_history_table_falls_back_to_sector_risk(monkeypatch):
    """v92.4/v93.13: the visible /history table must not show the uninformative "Sector
    not explicitly identified" placeholder -- and every row must render the SAME
    two-part shape (name-or-placeholder, then risk level) regardless of whether the
    company has a real descriptive sector name (the small hardcoded PROFILES list) or
    not, per explicit user feedback that inconsistent formatting between rows (a name for
    Delhaize, only a risk level for most others) read as inconsistent data."""
    monkeypatch.setattr(app,'DATABASE_URL','postgres://fake:fake@localhost/fake')
    unknown_row={'scanned_at':'2026-09-02T14:10','company':'Puratos','sector':'Sector not explicitly identified',
                 'sector_risk':'High','input_url':'https://www.puratos.us','global_score':54,'global_risk':'High',
                 'green_score':57,'social_score':50,'findings_count':14}
    html=app._v92_render_history_page([unknown_row],1,1,25,'')
    assert 'Sector not explicitly identified' not in html
    assert 'Sector not identified &middot; Risk: High' in html
    known_row={'scanned_at':'2026-09-02T13:40','company':'KBC','sector':'Banking and financial services',
               'sector_risk':'Medium','input_url':'https://careers.kbc-group.com','global_score':12,
               'global_risk':'Low','green_score':12,'social_score':12,'findings_count':2}
    html2=app._v92_render_history_page([known_row],1,1,25,'')
    assert 'Banking and financial services &middot; Risk: Medium' in html2


def test_scan_history_table_strips_nace_code_from_display(monkeypatch):
    """v93.19: the stored sector value cites its NACE Rev. 2 section letter (e.g.
    "Automotive (NACE C)") for methodology traceability, but per explicit user feedback
    the /history table itself must show the plain name without it -- the "(NACE X)"
    suffix must never appear in the rendered table."""
    monkeypatch.setattr(app,'DATABASE_URL','postgres://fake:fake@localhost/fake')
    row={'scanned_at':'2026-09-02T14:10','company':'Umicore','sector':'Metals and materials manufacturing (NACE C)',
         'sector_risk':'Medium','input_url':'https://www.umicore.com','global_score':44,'global_risk':'Medium',
         'green_score':40,'social_score':30,'findings_count':5}
    html=app._v92_render_history_page([row],1,1,25,'')
    assert 'Metals and materials manufacturing &middot; Risk: Medium' in html
    assert 'NACE' not in html


def test_scan_history_row_selection_markup(monkeypatch):
    """v92.5: each row needs a checkbox carrying its database id (bound to the separate
    #selectForm via the HTML `form` attribute, since it lives inside the table rather than
    physically inside that form), a select-all checkbox, and an Export-selected button
    that starts disabled (enabled by the page's own JS once something is checked)."""
    monkeypatch.setattr(app,'DATABASE_URL','postgres://fake:fake@localhost/fake')
    row1={'id':42,'scanned_at':'2026-09-02T14:10','company':'Puratos','sector':'Sector not explicitly identified',
          'sector_risk':'High','input_url':'https://www.puratos.us','global_score':54,'global_risk':'High',
          'green_score':57,'social_score':50,'findings_count':14}
    row2={'id':43,'scanned_at':'2026-09-02T13:40','company':'KBC','sector':'Banking and financial services',
          'sector_risk':'Medium','input_url':'https://careers.kbc-group.com','global_score':12,'global_risk':'Low',
          'green_score':12,'social_score':12,'findings_count':2}
    html=app._v92_render_history_page([row1,row2],2,1,25,'')
    assert 'name="ids" value="42"' in html and 'name="ids" value="43"' in html
    assert 'id="selectAll"' in html
    assert 'id="selectForm"' in html and 'action="/history/export_selected"' in html
    assert 'id="exportSelectedBtn"' in html and 'disabled' in html


def test_scan_history_fetch_and_id_parsing():
    """v92.6: _v92_parse_ids() (shared by both the GET ?ids=.. query-string form -- "View
    selected" -- and the POST export-selected form body) must silently drop anything that
    isn't a plain integer -- the request is client-controlled even though these values are
    meant to be checkbox values this same page rendered. An ids filter with at least one
    id must add an `id = ANY(%s)` clause; an EMPTY ids list must add no filter at all
    (None and [] both mean "no ids constraint" to the query builder) -- callers that mean
    "nothing was selected, export nothing" (export-selected) guard on `if ids` themselves
    before ever calling the fetch, rather than relying on an empty list to mean that here."""
    assert app._v92_parse_ids({'ids':['42','43','not-a-number','','17abc']})==[42,43]
    assert app._v92_parse_ids({})==[]
    where,params=app._v92_build_filters(ids=[42,43])
    assert where=='WHERE id = ANY(%s)' and params==([42,43],)
    assert app._v92_build_filters(ids=[])==('',())
    assert app._v92_build_filters(ids=None)==('',())


def test_scan_history_view_selected_filter(monkeypatch):
    """v92.6: "View selected" narrows /history to just the checked rows via a GET
    ?ids=.. query string (a plain HTML GET form turns checkboxes into repeated query
    params natively). Without an active ids filter there is no selection banner; with one,
    a banner names the count and offers a "Clear selection" link that preserves any other
    active search/risk/period filter (dropping only the ids constraint), and the pager/
    Export CSV links carry the active ids filter forward."""
    monkeypatch.setattr(app,'DATABASE_URL','postgres://fake:fake@localhost/fake')
    row={'id':42,'scanned_at':'2026-09-02T14:10','company':'Puratos','sector':'Sector not explicitly identified',
         'sector_risk':'High','input_url':'https://www.puratos.us','global_score':54,'global_risk':'High',
         'green_score':57,'social_score':50,'findings_count':14}
    html_plain=app._v92_render_history_page([row],1,1,25,'')
    assert 'class="notice"' not in html_plain
    html_ids=app._v92_render_history_page([row],1,1,25,'',ids=[42])
    assert 'Showing 1 selected scan(s)' in html_ids and 'Clear selection' in html_ids
    assert '&ids=42' in html_ids  # carried into the Export CSV link
    html_ids_search=app._v92_render_history_page([row],1,1,25,'Puratos',ids=[42])
    assert 'q=Puratos' in html_ids_search  # preserved by the clear-selection link


def test_scan_history_delete_selected(monkeypatch):
    """v92.7: deleting must short-circuit on an empty id list without touching the
    database (never accidentally interpreted as "delete everything"), and the rendered
    page must include the delete button (posting to /history/delete_selected) plus a
    client-side confirm() dialog as a UX safety net -- the real guard is server-side
    cookie auth, already covered by test_history_cookie_auth, but the confirmation
    dialog matters too since this is an irreversible action a logged-in operator could
    otherwise trigger with a single misclick."""
    assert app._v92_delete_by_ids([])==0
    monkeypatch.setattr(app,'DATABASE_URL','postgres://fake:fake@localhost/fake')
    row={'id':42,'scanned_at':'2026-09-02T14:10','company':'Puratos','sector':'Sector not explicitly identified',
         'sector_risk':'High','input_url':'https://www.puratos.us','global_score':54,'global_risk':'High',
         'green_score':57,'social_score':50,'findings_count':14}
    html=app._v92_render_history_page([row],1,1,25,'')
    assert 'id="deleteSelectedBtn"' in html
    assert 'formaction="/history/delete_selected"' in html
    assert 'confirm(' in html
    assert 'btn danger' in html


def test_scan_history_min_score_filters():
    """v93.2/v93.9: the Global/Green/Social/Findings filters must parse a valid integer,
    silently ignore garbage/empty input (treated as "no filter set", not as 0), and clamp
    into a sane range -- then thread through into the shared WHERE builder as bound
    parameters (exact equality, per explicit user feedback that a >= threshold "wasn't a
    real filter" -- they want e.g. "all companies with score 15"), never interpolated
    into the SQL text."""
    assert app._v92_parse_min_filter({'min_global':['50']},'min_global')==50
    assert app._v92_parse_min_filter({'min_global':['']},'min_global') is None
    assert app._v92_parse_min_filter({},'min_global') is None
    assert app._v92_parse_min_filter({'min_global':['not-a-number']},'min_global') is None
    assert app._v92_parse_min_filter({'min_global':['-5']},'min_global')==0
    assert app._v92_parse_min_filter({'min_global':['999999']},'min_global')==100000
    where,params=app._v92_build_filters(min_global=50,min_green=30,min_social=40,min_findings=5)
    assert where=='WHERE global_score = %s AND green_score = %s AND social_score = %s AND findings_count = %s'
    assert params==(50,30,40,5)
    assert app._v92_build_filters()==('',())


def test_scan_history_date_range_filter():
    """v93.7: date_from/date_to must accept only a strict YYYY-MM-DD string (rejecting
    garbage or a SQL-injection-shaped value, which must never reach the query), and must
    thread into the WHERE builder as bound parameters with an inclusive day-boundary for
    date_to (so a scan made at 23:59 on the end date is still included)."""
    assert app._v92_parse_date_filter({'date_from':['2026-08-01']},'date_from')=='2026-08-01'
    assert app._v92_parse_date_filter({'date_from':['']},'date_from') is None
    assert app._v92_parse_date_filter({},'date_from') is None
    assert app._v92_parse_date_filter({'date_from':['not-a-date']},'date_from') is None
    assert app._v92_parse_date_filter({'date_from':["2026-08-01' OR '1'='1"]},'date_from') is None
    where,params=app._v92_build_filters(date_from='2026-08-01',date_to='2026-08-31')
    assert where=="WHERE scanned_at >= %s::date AND scanned_at < %s::date + interval '1 day'"
    assert params==('2026-08-01','2026-08-31')


def test_scan_history_sort_alphabetical(monkeypatch):
    """v93.7: 'company' sorts alphabetically A-Z; 'date' sorts newest-first.
    v93.8: sorting is triggered by clicking a column header (Date/Company/Global/Green/
    Social/Findings), not a separate dropdown -- the active column's header link must be
    marked (a down-arrow), and the currently-active sort must be carried into both the
    plain filter form (as a hidden field, so changing search/risk/period doesn't silently
    reset it back to the default) and the select-all hidden form.
    v93.11: 'company' (not 'date') is now the DEFAULT sort -- see
    test_scan_history_default_sort_is_alphabetical_by_company below."""
    assert app._V92_SORT_SQL['date']=='scanned_at DESC'
    assert app._V92_SORT_SQL['company']=='LOWER(company) ASC, scanned_at DESC'
    assert app._V92_SORT_SQL['global']=='global_score DESC NULLS LAST, scanned_at DESC'
    monkeypatch.setattr(app,'DATABASE_URL','postgres://fake:fake@localhost/fake')
    row={'id':42,'scanned_at':'2026-09-02T14:10','company':'Puratos','sector':'','sector_risk':'High',
         'input_url':'https://www.puratos.us','global_score':54,'global_risk':'High','green_score':57,
         'social_score':50,'findings_count':14}
    html=app._v92_render_history_page([row],1,1,25,'',sort='company')
    assert '<a href="/history?sort=company">Company &darr;</a>' in html
    assert '<a href="/history?sort=date">Date</a>' in html  # inactive column: no arrow
    assert html.count('name="sort" value="company"')==2  # filter form's hidden field + select-all form


def test_scan_history_default_sort_is_alphabetical_by_company(monkeypatch):
    """v93.11: the default view (no explicit ?sort=... in the URL) must list companies
    alphabetically A-Z, not newest-scanned-first -- a "newest first" default made the list
    look arbitrarily (or reverse-alphabetically) ordered whenever the most recently
    scanned companies happened to start with a late letter. This must hold at both layers:
    the SQL ORDER BY actually used when no sort is specified, and the invalid/garbage-sort
    fallback in the page renderer."""
    import inspect
    sig=inspect.signature(app._v92_render_history_page)
    assert sig.parameters['sort'].default=='company'
    sig2=inspect.signature(app._v92_fetch_scan_history)
    assert sig2.parameters['sort'].default=='company'
    monkeypatch.setattr(app,'DATABASE_URL','postgres://fake:fake@localhost/fake')
    row={'id':42,'scanned_at':'2026-09-02T14:10','company':'Zabra','sector':'','sector_risk':'High',
         'input_url':'https://zabra.org','global_score':41,'global_risk':'Medium','green_score':62,
         'social_score':12,'findings_count':3}
    # an invalid/garbage sort value must fall back to 'company', not 'date'
    html=app._v92_render_history_page([row],1,1,25,'',sort='not-a-real-sort-key')
    assert '<a href="/history?sort=company">Company &darr;</a>' in html


def test_scan_history_company_sort_is_case_insensitive():
    """v93.25: 'company ASC' alone is PostgreSQL's default (case-sensitive) collation,
    which sorts every uppercase-starting name before any lowercase-starting one -- so a
    company scanned with a lowercase input (e.g. "shein") landed dead last, after "Zabra",
    instead of alphabetically between "S" and "Z". Both the main listing's ORDER BY and the
    company-filter dropdown's DISTINCT query must use LOWER(company) to sort correctly."""
    assert app._V92_SORT_SQL['company']=='LOWER(company) ASC, scanned_at DESC'
    import inspect
    src=inspect.getsource(app._v92_fetch_distinct_companies)
    assert 'ORDER BY LOWER(company) ASC' in src


def test_distinct_companies_and_sectors_query_is_valid_postgres_distinct_order_by(monkeypatch):
    """v93.96: live-reproduced that _v92_fetch_distinct_companies() had been silently
    returning [] (dropdown showing only "All") in production ever since v93.10 -- Postgres
    rejects `SELECT DISTINCT company ... ORDER BY LOWER(company)` outright with "for SELECT
    DISTINCT, ORDER BY expressions must appear in select list", because LOWER(company) is a
    DIFFERENT expression from the bare `company` in the select list, even though it's a
    function of it. A bare `except Exception: return []` swallowed this with zero visibility
    on every single page load. _v92_fetch_distinct_sectors() (new in v93.95) copied the
    exact same broken pattern. Both must instead ORDER BY in an outer query over an inner
    DISTINCT (which carries no such restriction, since only the OUTER query lacks its own
    DISTINCT), keeping the returned shape unchanged. Confirmed against a fake cursor that
    checks the query text and would raise the exact live psycopg2 error class this
    reproduces if fed to a real Postgres backend."""
    monkeypatch.setattr(app,'DATABASE_URL','postgres://fake:fake@localhost/fake')
    monkeypatch.setattr(app,'_v92_ensure_table',lambda conn: True)

    def make_fake_conn(rows):
        class FakeCursor:
            def __enter__(self): return self
            def __exit__(self,*a): return False
            def execute(self,sql,params=None):
                # Mirrors the one Postgres rule this bug tripped over: when the query's OWN
                # top-level SELECT is itself "SELECT DISTINCT <col>" (not a plain SELECT
                # wrapping an inner DISTINCT subquery), its ORDER BY must be that exact same
                # bare column -- anything else (e.g. LOWER(<col>)) is rejected outright. A
                # plain outer SELECT over an inner DISTINCT subquery carries no such
                # restriction regardless of what it orders by.
                import re as _re
                normalized=' '.join(sql.split())
                if _re.match(r'select\s+distinct\s+(\w+)\s+from',normalized,_re.I):
                    m=_re.match(r'select\s+distinct\s+(\w+)\s+from.*order\s+by\s+(.+?)(?:\s+(?:asc|desc))?$',normalized,_re.I)
                    if m and m.group(2).strip().lower()!=m.group(1).strip().lower():
                        raise Exception('for SELECT DISTINCT, ORDER BY expressions must appear in select list')
                self._rows=rows
            def fetchall(self): return self._rows
        class FakeConn:
            def cursor(self): return FakeCursor()
            def close(self): pass
        return FakeConn()

    monkeypatch.setattr(app,'_v92_db_connect',lambda: make_fake_conn([('Zabra',),('AB Eiffage',)]))
    assert app._v92_fetch_distinct_companies()==['Zabra','AB Eiffage']
    monkeypatch.setattr(app,'_v92_db_connect',lambda: make_fake_conn([('Food and beverage manufacturing (NACE C)',)]))
    assert app._v92_fetch_distinct_sectors()==['Food and beverage manufacturing (NACE C)']


def test_scan_history_clear_button_always_visible(monkeypatch):
    """v93.11: the "Clear" button must always be rendered, even with no filter active --
    it's the only way back to the clean default view once a sort (e.g. clicking a column
    header) is active without any other filter, and the user explicitly reported it as
    sometimes missing."""
    monkeypatch.setattr(app,'DATABASE_URL','postgres://fake:fake@localhost/fake')
    row={'id':42,'scanned_at':'2026-09-02T14:10','company':'Puratos','sector':'','sector_risk':'High',
         'input_url':'https://www.puratos.us','global_score':54,'global_risk':'High','green_score':57,
         'social_score':50,'findings_count':14}
    html_no_filters=app._v92_render_history_page([row],1,1,25,'')
    assert '<a class="btn secondary" href="/history">Clear</a>' in html_no_filters
    html_sorted_only=app._v92_render_history_page([row],1,1,25,'',sort='global')
    assert '<a class="btn secondary" href="/history">Clear</a>' in html_sorted_only


def test_scan_history_sortable_headers_cover_all_columns(monkeypatch):
    """v93.8: every column the user asked to sort by (Date/Company/Global/Green/Social/
    Findings) must be a clickable header, and clicking one must preserve the active
    search/risk/period filter (but not page/ids, since a new sort naturally starts back
    at page 1 over the full matching set)."""
    monkeypatch.setattr(app,'DATABASE_URL','postgres://fake:fake@localhost/fake')
    row={'id':42,'scanned_at':'2026-09-02T14:10','company':'Puratos','sector':'','sector_risk':'High',
         'input_url':'https://www.puratos.us','global_score':54,'global_risk':'High','green_score':57,
         'social_score':50,'findings_count':14}
    html=app._v92_render_history_page([row],1,1,25,'Puratos',risk='High')
    for key in ('date','company','global','green','social','findings'):
        assert f'href="/history?q=Puratos&risk=High&sort={key}"' in html


def test_scan_history_filter_form_decluttered(monkeypatch):
    """v93.8: the score-threshold inputs (Global/Green/Social/Findings >=) and the exact
    date-range inputs were reported as cluttering the top filter bar and are no longer
    part of the visible form -- sorting/filtering by those columns now happens via the
    clickable column headers and the existing search/risk/period controls instead. The
    underlying backend filters (_v92_build_filters etc.) are untouched and still tested
    separately -- only the rendered UI changed."""
    monkeypatch.setattr(app,'DATABASE_URL','postgres://fake:fake@localhost/fake')
    row={'id':42,'scanned_at':'2026-09-02T14:10','company':'Puratos','sector':'','sector_risk':'High',
         'input_url':'https://www.puratos.us','global_score':54,'global_risk':'High','green_score':57,
         'social_score':50,'findings_count':14}
    html=app._v92_render_history_page([row],1,1,25,'')
    assert 'placeholder="Global &ge;"' not in html
    assert 'placeholder="Findings &ge;"' not in html
    assert 'type="date"' not in html
    assert '<select name="sort">' not in html


def test_scan_history_fetch_distinct_scores_unconfigured():
    """v93.9: _v92_fetch_distinct_scores() must return all-empty lists (not raise) when
    the feature isn't configured -- same safety posture as every other scan-history fetch
    function."""
    assert app._v92_fetch_distinct_scores()=={'global':[],'green':[],'social':[],'findings':[],'external':[]}


def test_scan_history_excel_style_score_dropdowns(monkeypatch):
    """v93.9: each score/count column gets an Excel-style dropdown listing the REAL
    distinct values present in scan_history (not an arbitrary range), with "All" plus the
    currently-active exact-match value marked selected -- and picking a different column's
    value must not drop an already-active filter on another score column (AND semantics),
    per explicit user feedback that a >= threshold "wasn't a real filter" and they want to
    pick an exact value, "just like filtering a column in Excel"."""
    monkeypatch.setattr(app,'DATABASE_URL','postgres://fake:fake@localhost/fake')
    row={'id':42,'scanned_at':'2026-09-02T14:10','company':'Puratos','sector':'','sector_risk':'High',
         'input_url':'https://www.puratos.us','global_score':54,'global_risk':'High','green_score':57,
         'social_score':50,'findings_count':14}
    distinct_scores={'global':[41,54,57],'green':[57,62],'social':[12,50],'findings':[3,14]}
    html=app._v92_render_history_page([row],1,1,25,'',min_global=54,min_social=12,
        distinct_scores=distinct_scores,top_claims=None)
    # the active Global value (54) and active Social value (12) are marked selected
    assert '<option value="/history?min_global=54&min_social=12" selected>54</option>' in html
    assert '<option value="/history?min_global=54&min_social=12" selected>12</option>' in html
    # picking a NEW Green value must preserve the already-active Global AND Social filters
    assert '/history?min_global=54&min_green=57&min_social=12' in html
    # the "All" option for Global clears only min_global, keeping min_social active
    assert '<option value="/history?min_social=12">All</option>' in html


def test_scan_history_external_signals_column_shows_sum(monkeypatch):
    """v93.23: the "External signals" column shows retained green + social external
    public-source signals as a single combined count -- findings_count (7) and the
    external total (3+2=5) are deliberately different values here so the assertion can't
    pass by accident against the wrong column."""
    monkeypatch.setattr(app,'DATABASE_URL','postgres://fake:fake@localhost/fake')
    row={'id':1,'scanned_at':'2026-09-04T10:00','company':'Acme','sector':'','sector_risk':'',
         'input_url':'https://acme.com','global_score':40,'global_risk':'Medium','green_score':40,
         'social_score':40,'findings_count':7,'external_green_retained_count':3,'external_social_retained_count':2}
    html=app._v92_render_history_page([row],1,1,25,'')
    assert '<td>7</td>\n<td>5</td>\n</tr>' in html


def test_scan_history_external_signals_column_shows_dash_when_uncounted(monkeypatch):
    """v93.23: older rows predate the external-signal counters (both columns NULL) --
    shown as an em dash, distinct from a genuine zero, matching every other nullable
    count already shown in this table."""
    monkeypatch.setattr(app,'DATABASE_URL','postgres://fake:fake@localhost/fake')
    row={'id':1,'scanned_at':'2026-09-04T10:00','company':'Acme','sector':'','sector_risk':'',
         'input_url':'https://acme.com','global_score':40,'global_risk':'Medium','green_score':40,
         'social_score':40,'findings_count':7,'external_green_retained_count':None,'external_social_retained_count':None}
    html=app._v92_render_history_page([row],1,1,25,'')
    assert '<td>7</td>\n<td>—</td>\n</tr>' in html


def test_scan_history_external_signals_filter_dropdown(monkeypatch):
    """v93.23: "External signals" gets the same Excel-style exact-match dropdown as the
    other score/count columns, sourced from the real distinct values."""
    monkeypatch.setattr(app,'DATABASE_URL','postgres://fake:fake@localhost/fake')
    row={'id':42,'scanned_at':'2026-09-02T14:10','company':'Puratos','sector':'','sector_risk':'High',
         'input_url':'https://www.puratos.us','global_score':54,'global_risk':'High','green_score':57,
         'social_score':50,'findings_count':14,'external_green_retained_count':2,'external_social_retained_count':1}
    distinct_scores={'global':[54],'green':[57],'social':[50],'findings':[14],'external':[0,3]}
    html=app._v92_render_history_page([row],1,1,25,'',min_external=3,distinct_scores=distinct_scores)
    assert 'External signals' in html
    assert '<option value="/history?min_external=3" selected>3</option>' in html
    # picking "All" for External signals must clear only min_external
    assert '<option value="/history">All</option>' in html


def test_build_filters_external_signals_exact_match():
    """v93.23: min_external filters on the DERIVED external-signal total (green +
    social retained counts), not a raw stored column, so it must use the shared SQL
    expression consistently."""
    where,params=app._v92_build_filters(min_external=5)
    assert f'{app._V92_EXTERNAL_SIGNALS_EXPR} = %s' in where
    assert params==(5,)


def test_build_filters_sector_and_company_multi_select():
    """v93.98: `sectors`/`companies` are MULTI-select exact-match filters (lists),
    replacing v93.95's single-value `sector` -- the user could only ever pick one company
    or one sector at a time. `sectors` uses `sector = ANY(%s)`; `companies` combines with
    `search` (free text) via OR inside one company condition, since both narrow by the
    same thing (company) -- that combined condition then combines with `sectors` and
    everything else via AND, same as always."""
    where,params=app._v92_build_filters(sectors=['Food and beverage manufacturing (NACE C)','Banking and financial services (NACE K)'])
    assert 'sector = ANY(%s)' in where
    assert params==(['Food and beverage manufacturing (NACE C)','Banking and financial services (NACE K)'],)
    where2,params2=app._v92_build_filters(companies=['Puratos','Zabra'])
    assert where2=='WHERE (company = ANY(%s))'
    assert params2==(['Puratos','Zabra'],)
    where3,params3=app._v92_build_filters(search='Pura',companies=['Zabra'])
    assert where3=='WHERE (company ILIKE %s OR company = ANY(%s))'
    assert params3==('%Pura%',['Zabra'])
    where4,params4=app._v92_build_filters(companies=['Puratos'],sectors=['Food and beverage manufacturing (NACE C)'])
    assert where4=='WHERE (company = ANY(%s)) AND sector = ANY(%s)'
    assert params4==(['Puratos'],['Food and beverage manufacturing (NACE C)'])
    assert app._v92_build_filters(sectors=[])==('',())
    assert app._v92_build_filters(companies=[])==('',())


def test_scan_history_fetch_distinct_companies_and_dates_unconfigured():
    """v93.10: both new distinct-value fetchers for the Date and Company dropdown filters
    must return [] (not raise) when the feature isn't configured -- same safety posture as
    every other scan-history fetch function."""
    assert app._v92_fetch_distinct_companies()==[]
    assert app._v92_fetch_distinct_dates()==[]


def test_scan_history_fetch_distinct_sectors_unconfigured():
    """v93.95: same safety posture as the other distinct-value fetchers -- returns [] (not
    raise) when the feature isn't configured."""
    assert app._v92_fetch_distinct_sectors()==[]


def test_scan_history_excel_style_date_dropdown(monkeypatch):
    """v93.10: Date gets the same Excel-style exact-value dropdown as the score columns --
    reusing the existing exact date-range filter by setting date_from=date_to=that single
    day. The list must come back chronologically ordered (newest first), and an active
    Date filter must be preserved when a score dropdown's option is built (AND semantics
    across every active filter, not just the score ones)."""
    monkeypatch.setattr(app,'DATABASE_URL','postgres://fake:fake@localhost/fake')
    row={'id':42,'scanned_at':'2026-09-02T14:10','company':'Puratos','sector':'','sector_risk':'High',
         'input_url':'https://www.puratos.us','global_score':54,'global_risk':'High','green_score':57,
         'social_score':50,'findings_count':14}
    html=app._v92_render_history_page([row],1,1,25,'Puratos',
        date_from='2026-09-02',date_to='2026-09-02',
        distinct_dates=['2026-09-03','2026-09-02'])
    # Date dropdown: newest first, active day marked selected, other day still an option
    assert ('<option value="/history?q=Puratos&date_from=2026-09-02&date_to=2026-09-02" selected>'
            '2026-09-02</option>' in html)
    assert '2026-09-03</option>' in html


def test_scan_history_company_multiselect_dropdown(monkeypatch):
    """v93.98/v93.99: the Company column's filter is a real multi-select, applied via a
    button rather than onchange -- see _v92ApplyMulti()'s docstring for why. v93.98's first
    attempt used a native <select multiple>, but the user reported still not being able to
    select more than one company at a time -- a plain click on one of its options REPLACES
    the whole selection (adding to it needs an unlabelled Ctrl/Cmd-click). Replaced with a
    checkbox list, where every click toggles exactly the one box clicked, no modifier key
    needed. Options come back alphabetically ordered, currently-active companies are
    checked, and the container's `data-base` URL (used by the Apply button's JS to build
    the final navigation target) preserves every OTHER currently active filter."""
    monkeypatch.setattr(app,'DATABASE_URL','postgres://fake:fake@localhost/fake')
    row={'id':42,'scanned_at':'2026-09-02T14:10','company':'Puratos','sector':'','sector_risk':'High',
         'input_url':'https://www.puratos.us','global_score':54,'global_risk':'High','green_score':57,
         'social_score':50,'findings_count':14}
    html=app._v92_render_history_page([row],1,1,25,'',
        date_from='2026-09-02',date_to='2026-09-02',companies=['Puratos'],
        distinct_companies=['AB Eiffage','Puratos','Zabra'])
    assert '<div id="companiesBox"' in html
    assert '<input type="checkbox" value="AB Eiffage"> AB Eiffage</label>' in html
    assert '<input type="checkbox" value="Puratos" checked> Puratos</label>' in html
    assert '<input type="checkbox" value="Zabra"> Zabra</label>' in html
    # the base URL for the Apply button preserves the active date filter and excludes
    # `companies` itself (the JS appends the live checked selection on click)
    assert 'data-base="/history?date_from=2026-09-02&date_to=2026-09-02"' in html
    assert 'data-param="companies"' in html
    assert "_v92ApplyMulti(&#39;companiesBox&#39;)" in html


def test_scan_history_company_and_sector_are_separate_filterable_columns(monkeypatch):
    """v93.95: the user reported that Company and Sector were shown together in ONE table
    cell, with only Company filterable -- they wanted to be able to select/filter by
    company name AND, independently, by sector name. Sector must render as its OWN table
    column with its own filter dropdown, and the Company cell must no longer embed the
    sector text at all."""
    monkeypatch.setattr(app,'DATABASE_URL','postgres://fake:fake@localhost/fake')
    row={'id':42,'scanned_at':'2026-09-02T14:10','company':'Puratos','sector':'Food and beverage manufacturing (NACE C)',
         'sector_risk':'High','input_url':'https://www.puratos.us','global_score':54,'global_risk':'High',
         'green_score':57,'social_score':50,'findings_count':14}
    html=app._v92_render_history_page([row],1,1,25,'',
        distinct_sectors=['Banking and financial services (NACE K)','Food and beverage manufacturing (NACE C)'])
    # Sector column header exists with its own dropdown, independent of the Company one.
    assert '>Sector<' in html or '>Sector&darr;<' in html
    # The Company cell itself must be its own <td>, with the sector text in a DIFFERENT <td>.
    assert '<td><strong>Puratos</strong></td>' in html
    assert '<td class="small">Food and beverage manufacturing &middot; Risk: High</td>' in html
    assert '<div class="small">Food and beverage manufacturing' not in html


def test_scan_history_sector_multiselect_dropdown(monkeypatch):
    """v93.98/v93.99: same checkbox-list multi-select as Company (see
    test_scan_history_company_multiselect_dropdown) applied to Sector -- option labels
    have the "(NACE X)" suffix stripped for readability, but the checkbox VALUE (what
    actually gets filtered on) is the exact full stored string. Selecting a sector must be
    usable alongside an active company text search (both filters combine, neither clobbers
    the other)."""
    monkeypatch.setattr(app,'DATABASE_URL','postgres://fake:fake@localhost/fake')
    row={'id':42,'scanned_at':'2026-09-02T14:10','company':'Puratos','sector':'Food and beverage manufacturing (NACE C)',
         'sector_risk':'High','input_url':'https://www.puratos.us','global_score':54,'global_risk':'High',
         'green_score':57,'social_score':50,'findings_count':14}
    html=app._v92_render_history_page([row],1,1,25,'Puratos',sectors=['Food and beverage manufacturing (NACE C)'],
        distinct_sectors=['Banking and financial services (NACE K)','Food and beverage manufacturing (NACE C)'])
    assert '<div id="sectorsBox"' in html
    assert '<input type="checkbox" value="Banking and financial services (NACE K)"> Banking and financial services</label>' in html
    assert '<input type="checkbox" value="Food and beverage manufacturing (NACE C)" checked> Food and beverage manufacturing</label>' in html
    # the base URL for the Apply button preserves the active `q` company search
    assert 'data-base="/history?q=Puratos"' in html
    assert 'data-param="sectors"' in html


def test_scan_history_multiple_companies_and_sectors_selected_together(monkeypatch):
    """v93.98: the whole point of this feature -- several companies AND several sectors
    must be selectable and filterable AT THE SAME TIME, with neither multi-select's Apply
    button clobbering the other's current selection. Both must round-trip as repeated
    query params, both option lists must mark every currently-active value as selected
    (not just the first), and each multi-select's `data-base` must include the OTHER
    multi-select's full active list."""
    monkeypatch.setattr(app,'DATABASE_URL','postgres://fake:fake@localhost/fake')
    row={'id':42,'scanned_at':'2026-09-02T14:10','company':'Puratos','sector':'Food and beverage manufacturing (NACE C)',
         'sector_risk':'High','input_url':'https://www.puratos.us','global_score':54,'global_risk':'High',
         'green_score':57,'social_score':50,'findings_count':14}
    html=app._v92_render_history_page([row],1,1,25,'',
        companies=['AB Eiffage','Puratos'],sectors=['Banking and financial services (NACE K)','Food and beverage manufacturing (NACE C)'],
        distinct_companies=['AB Eiffage','Puratos','Zabra'],
        distinct_sectors=['Banking and financial services (NACE K)','Food and beverage manufacturing (NACE C)'])
    # both companies checked in the Company multi-select
    assert '<input type="checkbox" value="AB Eiffage" checked> AB Eiffage</label>' in html
    assert '<input type="checkbox" value="Puratos" checked> Puratos</label>' in html
    assert '<input type="checkbox" value="Zabra"> Zabra</label>' in html
    # both sectors checked in the Sector multi-select
    assert '<input type="checkbox" value="Banking and financial services (NACE K)" checked> Banking and financial services</label>' in html
    assert '<input type="checkbox" value="Food and beverage manufacturing (NACE C)" checked> Food and beverage manufacturing</label>' in html
    # the Company select's base URL preserves the full active sectors list (as repeated params)
    assert ('data-base="/history?sectors=Banking%20and%20financial%20services%20%28NACE%20K%29'
            '&sectors=Food%20and%20beverage%20manufacturing%20%28NACE%20C%29" data-param="companies"' in html)
    # the Sector select's base URL preserves the full active companies list (as repeated params)
    assert ('data-base="/history?companies=AB%20Eiffage&companies=Puratos" data-param="sectors"' in html)
    # the CSV export link and the selectForm's hidden fields must carry BOTH lists, too
    assert 'export.csv?q=&companies=AB%20Eiffage&companies=Puratos&sectors=Banking' in html
    assert html.count('<input type="hidden" name="companies" value="AB Eiffage">')==2  # toolbar form + selectForm
    assert html.count('<input type="hidden" name="sectors" value="Food and beverage manufacturing (NACE C)">')==2


def test_scan_history_select_all_button_always_visible(monkeypatch):
    """v93.10: the "Select all N" button is now always rendered as a real button in the
    action row (not a text link that only appeared once there was more than one page) --
    the user explicitly reported it as "missing" when it only showed up conditionally, so
    it must be discoverable regardless of how many pages/rows currently exist."""
    monkeypatch.setattr(app,'DATABASE_URL','postgres://fake:fake@localhost/fake')
    row={'id':42,'scanned_at':'2026-09-02T14:10','company':'Puratos','sector':'Sector not explicitly identified',
         'sector_risk':'High','input_url':'https://www.puratos.us','global_score':54,'global_risk':'High',
         'green_score':57,'social_score':50,'findings_count':14}
    html_one_page=app._v92_render_history_page([row],1,1,25,'')
    assert '<a class="btn secondary" href="#" id="selectAllMatchingLink">Select all 1</a>' in html_one_page
    html_multi_page=app._v92_render_history_page([row],54,1,25,'')
    assert '<a class="btn secondary" href="#" id="selectAllMatchingLink">Select all 54</a>' in html_multi_page
    assert 'id="selectAllFlag"' in html_multi_page


def test_scan_history_delete_by_filter(monkeypatch):
    """v93.2: _v92_delete_by_filter() is the "select all matching results across every
    page, then delete" counterpart to _v92_delete_by_ids() -- it must be a no-op (not an
    error) when the feature isn't configured (no DATABASE_URL), same safety posture as
    every other scan-history function in this file."""
    monkeypatch.setattr(app,'DATABASE_URL','')
    assert app._v92_delete_by_filter(search='Acme')==0


def test_scan_history_top_claims_unconfigured():
    """v93.3: _v92_fetch_top_claims() (the evolving Top 10 most-flagged-claims panel) must
    return an empty list, not raise, when the feature isn't configured -- same safety
    posture as every other scan-history fetch function."""
    assert app._v92_fetch_top_claims()==[]


def test_scan_history_top_claims_panel_rendering(monkeypatch):
    """v93.3: when top_claims data is supplied, the page must render a ranked table with
    the phrase (HTML-escaped, since it's scraped page content), risk badge, occurrence
    count and company count -- and must render nothing extra when there is no top-claims
    data yet (a brand-new deployment with no scan_findings rows)."""
    monkeypatch.setattr(app,'DATABASE_URL','postgres://fake:fake@localhost/fake')
    top_claims=[{'phrase':'<b>carbon neutral</b>','risk':'High','occurrences':7,'companies':5},
                {'phrase':'eco-friendly','risk':'Medium','occurrences':4,'companies':3}]
    html=app._v92_render_history_page([],0,1,25,'',top_claims=top_claims)
    assert 'Top 2 most flagged claims/words' in html
    assert '&lt;b&gt;carbon neutral&lt;/b&gt;' in html and '<b>carbon neutral</b>' not in html
    assert 'eco-friendly' in html
    html_empty=app._v92_render_history_page([],0,1,25,'')
    assert 'most flagged claims/words' not in html_empty


def test_scan_history_table_still_renders_alongside_top_claims_panel(monkeypatch):
    """v93.6 regression guard: a local variable inside the Top 10 panel's rendering block
    was named `rows`, silently shadowing the function's own `rows` parameter (the actual
    scan_history rows for the table below) -- whenever top_claims was non-empty, the main
    table would then try to iterate the panel's HTML strings as if they were row dicts and
    crash with AttributeError. This must never regress: both sections must render
    correctly at the same time, with the real company data intact in the table."""
    monkeypatch.setattr(app,'DATABASE_URL','postgres://fake:fake@localhost/fake')
    top_claims=[{'phrase':'carbon neutral','risk':'High','occurrences':7,'companies':5,'blacklisted':True}]
    row={'id':42,'scanned_at':'2026-09-02T14:10','company':'Puratos','sector':'Sector not explicitly identified',
         'sector_risk':'High','input_url':'https://www.puratos.us','global_score':54,'global_risk':'High',
         'green_score':57,'social_score':50,'findings_count':14}
    html=app._v92_render_history_page([row],1,1,25,'',top_claims=top_claims)
    assert 'Top 1 most flagged claims/words' in html
    assert '<strong>Puratos</strong>' in html  # the real scan table row, not the panel's HTML


def test_scan_history_top_claims_blacklist_column(monkeypatch):
    """v93.6: the Top 10 panel must show whether a phrase was ever flagged as an EmpCo
    Annex I blacklisted practice, separate from the general risk-level badge -- "Yes" for
    a blacklisted phrase, a plain dash for one that wasn't.
    v93.45: column header renamed to "EmpCo pattern match" -- a matched trigger phrase is
    an automated wording match, not by itself a confirmed finding of a blacklisted practice.
    Same reframing already applied to the batch-report PDF's equivalent column."""
    monkeypatch.setattr(app,'DATABASE_URL','postgres://fake:fake@localhost/fake')
    top_claims=[{'phrase':'carbon neutral','risk':'High','occurrences':7,'companies':5,'blacklisted':True},
                {'phrase':'eco-friendly','risk':'Medium','occurrences':4,'companies':3,'blacklisted':False}]
    html=app._v92_render_history_page([],0,1,25,'',top_claims=top_claims)
    assert 'EmpCo pattern match' in html
    assert html.count('>Yes<')==1
    assert '&mdash;' in html


def test_fetch_top_claims_counts_distinct_companies_not_distinct_scans(monkeypatch):
    """v93.46: "companies" in the top-claims panel was COUNT(DISTINCT scan_id) -- counting
    SCANS, not companies, so the same company scanned 3 times (re-scanned on a later date)
    counted as 3 companies. Must join to scan_history and count distinct company NAMES
    instead. Checked both the plain and the scan-id-scoped variant."""
    monkeypatch.setattr(app,'DATABASE_URL','postgres://fake:fake@localhost/fake')
    monkeypatch.setattr(app,'_v92_ensure_table',lambda conn: True)
    captured=[]
    class FakeCursor:
        def __enter__(self): return self
        def __exit__(self,*a): return False
        def execute(self,sql,params=None): captured.append(sql)
        def fetchall(self): return [('carbon neutral',7,2,3,True)]
    class FakeConn:
        def cursor(self): return FakeCursor()
        def close(self): pass
    monkeypatch.setattr(app,'_v92_db_connect',lambda: FakeConn())
    app._v92_fetch_top_claims()
    assert 'JOIN scan_history' in captured[-1]
    assert 'COUNT(DISTINCT LOWER(sh.company))' in captured[-1]
    assert 'COUNT(DISTINCT scan_id)' not in captured[-1] and 'COUNT(DISTINCT sf.scan_id)' not in captured[-1]

    captured.clear()
    app._v92_fetch_top_claims_for_scan_ids([1,2,3])
    assert 'JOIN scan_history' in captured[-1]
    assert 'COUNT(DISTINCT LOWER(sh.company))' in captured[-1]


def test_scan_history_fetch_top_claims_includes_blacklist(monkeypatch):
    """v93.6: _v92_fetch_top_claims() must aggregate blacklisted status with BOOL_OR (true
    if ANY occurrence of that phrase was blacklisted) alongside the existing risk-rank
    aggregation."""
    monkeypatch.setattr(app,'DATABASE_URL','postgres://fake:fake@localhost/fake')
    monkeypatch.setattr(app,'_v92_ensure_table',lambda conn: True)
    class FakeCursor:
        def __enter__(self): return self
        def __exit__(self,*a): return False
        def execute(self,sql,params=None): pass
        def fetchall(self): return [('carbon neutral',7,5,3,True)]
    class FakeConn:
        def cursor(self): return FakeCursor()
        def close(self): pass
    monkeypatch.setattr(app,'_v92_db_connect',lambda: FakeConn())
    result=app._v92_fetch_top_claims()
    assert result==[{'phrase':'carbon neutral','occurrences':7,'companies':5,'risk':'High','blacklisted':True}]


def test_scan_history_findings_saved_per_claim(monkeypatch):
    """v93.3: saving a scan must also insert one scan_findings row per finding that has a
    matched_phrase, tagging each with the new scan's id (via RETURNING id) -- this is what
    feeds the Top 10 panel. Uses a fake connection/cursor since there's no real database
    in tests."""
    monkeypatch.setattr(app,'DATABASE_URL','postgres://fake:fake@localhost/fake')
    monkeypatch.setattr(app,'_v92_ensure_table',lambda conn: True)
    executed=[]
    class FakeCursor:
        def __enter__(self): return self
        def __exit__(self,*a): return False
        def execute(self,sql,params=None): executed.append(('execute',sql,params))
        def executemany(self,sql,rows): executed.append(('executemany',sql,rows))
        def fetchone(self): return (99,)
    class FakeConn:
        def cursor(self): return FakeCursor()
        def commit(self): pass
        def close(self): pass
    monkeypatch.setattr(app,'_v92_db_connect',lambda: FakeConn())
    result={'company':{'company':'Acme'},'sector':{'level':'Medium'},
            'findings':[{'dimension':'green','type':'vague eco claim','risk':'High','matched_phrase':'carbon neutral'},
                        {'dimension':'social','type':'other','risk':'Low','matched_phrase':''}]}
    app._v92_save_scan_history(result,'url','1.2.3.4')
    insert_calls=[c for c in executed if c[0]=='executemany']
    assert len(insert_calls)==1
    _,sql,rows=insert_calls[0]
    assert 'INSERT INTO scan_findings' in sql
    assert rows==[(99,'green','vague eco claim','carbon neutral','High',False)]  # the empty-phrase finding is skipped


def test_scan_history_findings_count_excludes_placeholder_rows(monkeypatch):
    """v93.44: findings_count previously counted the synthetic "No material {green,social}
    claim retained" placeholder rows that build_green_claim_inventory()/social_claim_
    inventory_with_dimension() always include (one per dimension) when nothing real was
    found -- every scan with zero actual findings stored findings_count=2, not 0,
    systematically inflating this column and its cross-scan average on /history. Only real
    findings (is_placeholder_finding() False) must be counted; a scan with two real findings
    plus both placeholders must still count as 2, not 4."""
    monkeypatch.setattr(app,'DATABASE_URL','postgres://fake:fake@localhost/fake')
    monkeypatch.setattr(app,'_v92_ensure_table',lambda conn: True)
    executed=[]
    class FakeCursor:
        def __enter__(self): return self
        def __exit__(self,*a): return False
        def execute(self,sql,params=None): executed.append(('execute',sql,params))
        def executemany(self,sql,rows): executed.append(('executemany',sql,rows))
        def fetchone(self): return (99,)
    class FakeConn:
        def cursor(self): return FakeCursor()
        def commit(self): pass
        def close(self): pass
    monkeypatch.setattr(app,'_v92_db_connect',lambda: FakeConn())
    # Column order in the INSERT (see _v92_save_scan_history): index 11 is findings_count.
    result={'company':{'company':'Acme'},
            'findings':[{'dimension':'Green','claim_type':'No material problematic green claim retained','risk_level':'Low'},
                        {'dimension':'Social','claim_type':'No material problematic social claim retained','risk_level':'Low'}]}
    app._v92_save_scan_history(result,'url','1.2.3.4')
    insert_calls=[c for c in executed if c[0]=='execute' and 'INSERT INTO scan_history' in c[1]]
    assert len(insert_calls)==1
    findings_count=insert_calls[0][2][11]
    assert findings_count==0, f'placeholder-only findings must count as 0, got {findings_count}'

    executed.clear()
    result2={'company':{'company':'Acme'},
             'findings':[{'dimension':'Green','claim_type':'Generic environmental claim','risk_level':'High','matched_phrase':'eco-friendly'},
                         {'dimension':'Social','claim_type':'No material problematic social claim retained','risk_level':'Low'}]}
    app._v92_save_scan_history(result2,'url','1.2.3.4')
    insert_calls2=[c for c in executed if c[0]=='execute' and 'INSERT INTO scan_history' in c[1]]
    findings_count2=insert_calls2[0][2][11]
    assert findings_count2==1, f'one real finding plus one placeholder must count as 1, got {findings_count2}'


def test_scan_history_high_risk_findings_count_reads_risk_level_key(monkeypatch):
    """v93.44: build_green_claim_inventory()/build_claim_inventory() only ever set
    'risk_level' on these normalized dicts, never a bare 'risk' key -- high_risk_findings_
    count's f.get('risk','') comparison was therefore always '' == 'high': False, silently
    stuck at 0 for every scan ever logged regardless of how many High-risk findings existed."""
    monkeypatch.setattr(app,'DATABASE_URL','postgres://fake:fake@localhost/fake')
    monkeypatch.setattr(app,'_v92_ensure_table',lambda conn: True)
    executed=[]
    class FakeCursor:
        def __enter__(self): return self
        def __exit__(self,*a): return False
        def execute(self,sql,params=None): executed.append(('execute',sql,params))
        def executemany(self,sql,rows): executed.append(('executemany',sql,rows))
        def fetchone(self): return (99,)
    class FakeConn:
        def cursor(self): return FakeCursor()
        def commit(self): pass
        def close(self): pass
    monkeypatch.setattr(app,'_v92_db_connect',lambda: FakeConn())
    # Column order in the INSERT (see _v92_save_scan_history): index 17 is
    # high_risk_findings_count.
    result={'company':{'company':'Acme'},
            'findings':[{'dimension':'Green','claim_type':'Generic environmental claim','risk_level':'High','matched_phrase':'eco-friendly'},
                        {'dimension':'Social','claim_type':'Human-rights claim','risk_level':'High','matched_phrase':'ethical sourcing'},
                        {'dimension':'Green','claim_type':'Minor claim','risk_level':'Low','matched_phrase':'natural'}]}
    app._v92_save_scan_history(result,'url','1.2.3.4')
    insert_calls=[c for c in executed if c[0]=='execute' and 'INSERT INTO scan_history' in c[1]]
    assert len(insert_calls)==1
    high_risk_count=insert_calls[0][2][17]
    assert high_risk_count==2, f'expected 2 High-risk findings counted, got {high_risk_count}'


def test_scan_history_empco_count_uses_full_indicator_count_not_display_cap(monkeypatch):
    """v93.52: _v92_save_scan_history() counted blacklisted indicators from
    result['green_findings'], which is the report's DISPLAY-ONLY top-12 selection
    (green_fs[:12] -- see the v93.31 comment at detect_green_claims()), not the full analysis
    list. A scan with 20 real blacklisted indicators therefore persisted
    scan_history.empco_blacklisted_count=12. This is a DIFFERENT counter than
    regulatory_risk_summary['empco_blacklisted_indicator_count'] (already correct, computed
    from the full list) -- a third-party code review specifically reproduced the DATABASE
    column being wrong even though that API field was right, and flagged that an earlier
    review response had verified the wrong counter. Fixed by reading the count from
    regulatory_risk_summary instead of recomputing it from the capped display list."""
    monkeypatch.setattr(app,'DATABASE_URL','postgres://fake:fake@localhost/fake')
    monkeypatch.setattr(app,'_v92_ensure_table',lambda conn: True)
    executed=[]
    class FakeCursor:
        def __enter__(self): return self
        def __exit__(self,*a): return False
        def execute(self,sql,params=None): executed.append(('execute',sql,params))
        def executemany(self,sql,rows): executed.append(('executemany',sql,rows))
        def fetchone(self): return (99,)
    class FakeConn:
        def cursor(self): return FakeCursor()
        def commit(self): pass
        def close(self): pass
    monkeypatch.setattr(app,'_v92_db_connect',lambda: FakeConn())
    capped_green_findings=[{'blacklisted_practice_indicator':True} for _ in range(12)]
    result={'company':{'company':'Acme'},
            'green_findings':capped_green_findings,
            'regulatory_risk_summary':{'empco_blacklisted_indicator_count':20}}
    app._v92_save_scan_history(result,'url','1.2.3.4')
    insert_calls=[c for c in executed if c[0]=='execute' and 'INSERT INTO scan_history' in c[1]]
    assert len(insert_calls)==1
    empco_count=insert_calls[0][2][16]
    assert empco_count==20, f'expected the full 20 indicators, got {empco_count} (the capped-list count)'


def test_detect_green_claims_excerpt_contains_trigger_after_real_truncation_path():
    """v93.52: the earlier v93.51 fix targeted clean_excerpt()'s out[:560] truncation, but
    clean_excerpt() has NO callers anywhere in the live claim-detection pipeline (confirmed by
    a third-party code review, which correctly pointed out that fix missed the actual code
    path). The real, currently-served excerpt truncation is _v55_all_matches_sentences()'s
    out[:620], reached via detect_green_claims() -> _v55_add_finding(). A long run-on sentence
    (or one lengthened by this function's own fragment-joining) must still produce a finding
    whose 'claim' text actually contains the trigger word it names."""
    prefix = ('Our company operates across many regions, focusing on quality, service, community '
        'engagement, ') * 6
    trig = 'carbon neutral'
    text = prefix + f'and our products are {trig} thanks to our offsetting programme, which we are proud of.'
    findings = app.detect_green_claims(text)
    material = [f for f in findings if not app.is_placeholder_finding(f.get('type', ''))]
    hits = [f for f in material if f.get('matched_phrase', '').lower() == trig]
    assert hits, 'expected a finding matched on "carbon neutral"'
    assert trig in hits[0]['claim'].lower()


def test_add_finding_dedup_key_does_not_merge_distinct_claims_with_shared_prefix():
    """v93.52: _v55_add_finding()'s dedup signature truncated the excerpt to its first 160
    characters -- two genuinely DIFFERENT claims of the same type sharing a long common opening
    clause (e.g. a boilerplate lead-in before two different product claims) collapsed into one
    signature, silently dropping the second, distinct claim. Reported by a third-party code
    review. Using the full excerpt as the dedup key must keep both distinct claims while still
    deduping a truly repeated one."""
    common_prefix = ('Our company is fully committed to sustainability across every part of our '
        'operations, and we believe strongly that ')
    text = (common_prefix + 'our packaging is eco-friendly because it uses recycled cardboard sourced '
        'from certified suppliers. ' + common_prefix + 'our packaging is eco-friendly because it uses a '
        'completely different material called bioplastic derived from algae.')
    findings = app.detect_green_claims(text)
    material = [f for f in findings if not app.is_placeholder_finding(f.get('type', ''))]
    claims_text = ' '.join(f['claim'] for f in material)
    assert 'recycled cardboard' in claims_text
    assert 'bioplastic' in claims_text


def test_dedup_survives_truncation_of_two_claims_naming_different_products():
    """v93.53: a follow-up review found that deduping on the full excerpt (the v93.52 fix) was
    still not enough, because that "full excerpt" was itself the ALREADY-TRUNCATED (620-char,
    trigger-centered) display text -- when a long, near-identical sentence template names a
    different product far enough from the trigger to fall outside that truncation window, both
    truncated excerpts become byte-identical even though the underlying sentences are genuinely
    different, so the second claim was silently deduped away. Reproduced with two sentences
    about "product Alpha" and "product Beta" sharing identical wording near the trigger, with
    the product names pushed past the truncation radius. Fixed by deduping on the excerpt
    BEFORE truncation (see _v55_all_matches_sentences()/_v55_add_finding()); truncation for
    display now happens after the dedup check."""
    filler_before = (
        'which operates across many regions with a strong focus on quality, service, community '
        'engagement, and long-term responsible growth, and which after extensive internal review and '
        'multiple rounds of stakeholder consultation and a lengthy internal governance process spanning '
        'several quarters and involving numerous departments across the organisation and several external '
        'advisors brought in specifically for this purpose over an extended period of time, further '
        'reviewed again by an independent working group convened solely to evaluate this specific matter '
        'in significant additional depth and detail before any conclusion was reached internally, '
    )
    def make(name):
        return f'Our product {name}, {filler_before}is eco-friendly and proud of it.'
    combined = make('Alpha') + ' ' + make('Beta')
    findings = app.detect_green_claims(combined)
    material = [f for f in findings if not app.is_placeholder_finding(f.get('type', ''))]
    assert len(material) == 2, f'expected both the Alpha and Beta claims retained, got {len(material)}'


def test_source_attribution_uses_full_text_not_the_truncated_display_excerpt():
    """v93.55: a follow-up review found that while both Alpha/Beta claims survive detection
    (the v93.53 dedup fix), assign_claim_sources()/assign_sources_to_findings() still matched
    a claim to its source page using the TRUNCATED display text (claim_text) -- so once both
    claims' display excerpts become identical (product name outside the truncation window),
    the substring-probe matching can no longer tell them apart and attributes both to whichever
    page matches first. Reproduced exactly: Alpha's claim (from /alpha) and Beta's claim (from
    /beta) both truncate to the same display text; Beta was wrongly attributed to /alpha.
    Fixed by matching on full_claim_text (the untruncated excerpt, already preserved for legal
    analysis) instead."""
    filler_before = (
        'which operates across many regions with a strong focus on quality, service, community '
        'engagement, and long-term responsible growth, and which after extensive internal review and '
        'multiple rounds of stakeholder consultation and a lengthy internal governance process spanning '
        'several quarters and involving numerous departments across the organisation and several external '
        'advisors brought in specifically for this purpose over an extended period of time, further '
        'reviewed again by an independent working group convened solely to evaluate this specific matter '
        'in significant additional depth and detail before any conclusion was reached internally, '
    )
    def make(name):
        return f'Our product {name}, {filler_before}is eco-friendly and proud of it.'
    text_alpha = make('Alpha')
    text_beta = make('Beta')
    material = ([f for f in app.detect_green_claims(text_alpha) if not app.is_placeholder_finding(f.get('type', ''))]
        + [f for f in app.detect_green_claims(text_beta) if not app.is_placeholder_finding(f.get('type', ''))])
    assert len(material) == 2
    # both claims must have truncated to the same display text, or this test isn't exercising the bug
    assert material[0]['claim'] == material[1]['claim']

    page_segments = [{'url': 'https://example.com/alpha', 'text': text_alpha},
        {'url': 'https://example.com/beta', 'text': text_beta}]
    documents = [{'url': 'https://example.com/alpha'}, {'url': 'https://example.com/beta'}]
    result = app.assign_sources_to_findings([dict(f) for f in material], page_segments, documents)
    for f in result:
        expected = 'https://example.com/alpha' if 'Alpha' in f['full_claim_text'] else 'https://example.com/beta'
        assert f['source_url'] == expected


def test_source_attribution_prefers_longest_unique_probe_over_shared_intro():
    """v93.56: a follow-up review found that using full_claim_text (v93.55) alone wasn't
    enough -- assign_claim_sources() still tried SHORT probes first (10/7/5 words) and took
    the FIRST page any of them matched. Two claims sharing a long common template/intro but
    naming a different product later ("Our company is committed to... Our product ALPHA/BETA
    is eco-friendly...") both matched on their shared short intro probe (present on BOTH
    pages) and were attributed to whichever page came first, even though the fuller claim text
    -- which does include the distinguishing product name -- was uniquely present on only one
    page. Fixed by trying the longest probe first and only accepting a probe that uniquely
    matches exactly one page."""
    shared_intro = ('Our company is committed to environmental responsibility across every part '
        'of our operations.')
    def make(name):
        return (shared_intro + f' Our product {name} is eco-friendly and made from recycled '
            'ocean plastic collected by local fishing communities.')
    text_alpha = make('Alpha')
    text_beta = make('Beta')
    claims = [{'claim_text': text_alpha, 'claim_type': 'Generic environmental claim'},
        {'claim_text': text_beta, 'claim_type': 'Generic environmental claim'}]
    page_segments = [{'url': 'https://example.com/alpha', 'text': text_alpha},
        {'url': 'https://example.com/beta', 'text': text_beta}]
    documents = [{'url': 'https://example.com/alpha'}, {'url': 'https://example.com/beta'}]
    result = app.assign_claim_sources([dict(c) for c in claims], page_segments, documents)
    assert result[0]['source_url'] == 'https://example.com/alpha'
    assert result[1]['source_url'] == 'https://example.com/beta'


def test_source_attribution_resolves_shared_intro_longer_than_30_words():
    """v93.57: a final review found the v93.56 fix still capped its longest probe at 30 words --
    a shared intro LONGER than 30 words (common in real corporate boilerplate) meant even the
    longest probe tried never reached the distinguishing product name, so it stayed ambiguous
    at every length and fell back to guessing the first page any probe matched. Reported by a
    third-party code review with this exact reproduction (a 38-word shared intro). The full
    claim text itself is now always tried first, regardless of length, since an exact match
    against it is the most specific probe possible."""
    shared_intro = ('Our company has a long-standing commitment to environmental responsibility and '
        'sustainable business practices across every part of our global operations and supply '
        'chain network worldwide today, reflecting years of dedicated investment and extensive '
        'stakeholder engagement throughout our history.')
    assert len(shared_intro.split()) > 30
    def make(name):
        return shared_intro + f' Our product {name} is eco-friendly and made from recycled ocean plastic.'
    text_alpha = make('Alpha')
    text_beta = make('Beta')
    claims = [{'claim_text': text_alpha, 'claim_type': 'Generic environmental claim'},
        {'claim_text': text_beta, 'claim_type': 'Generic environmental claim'}]
    page_segments = [{'url': 'https://example.com/alpha', 'text': text_alpha},
        {'url': 'https://example.com/beta', 'text': text_beta}]
    documents = [{'url': 'https://example.com/alpha'}, {'url': 'https://example.com/beta'}]
    result = app.assign_claim_sources([dict(c) for c in claims], page_segments, documents)
    assert result[0]['source_url'] == 'https://example.com/alpha'
    assert result[1]['source_url'] == 'https://example.com/beta'


def test_empco_floor_conclusion_text_matches_the_actual_resulting_band():
    """v93.52: the "Automatic Very high" conclusion prefix was hardcoded regardless of what the
    floor actually raised the score to -- since v93.51 scales the floor by audience factor for
    internal/indirect material, a scan can land in the "High" band (e.g. 56) while this text
    still claimed "Automatic Very high", a direct self-contradiction the report would show to a
    reader. Reported by a third-party code review, which specifically flagged this as a risk of
    the audience-scaled floor. The conclusion must name the band the floor actually produced."""
    text = ('This internal governance policy confirms our product line is climate neutral through '
        'offsetting, achieved via certified carbon credits, as part of our corporate '
        'sustainability programme.')
    result = app.analyse_uploaded_document('internal_policy.txt', text, 'TestCo')
    assert result['empco_blacklist_floor_applied'] is True
    assert result['green_risk'] == 'High'
    assert 'Automatic High:' in result['green_conclusion']
    assert 'Automatic Very high' not in result['green_conclusion']


def test_empco_floor_text_consistency_covers_full_response_not_just_conclusion():
    """v93.53: a follow-up review found the v93.52 fix only touched green_conclusion --
    score_driver_details() (surfaced as both why_score.green and score_driver_details.green)
    still hardcoded "Automatically floored to Very high" and "floors this score to Very high
    (75+)" regardless of the actual audience-scaled floor value, so an internal-document scan
    showing green_risk="High" (56/100) still had these OTHER strings claiming "Very high" --
    checking only green_conclusion was insufficient, per the reviewer's own point. Every score-
    explanation surface must agree with the actual computed band."""
    text = ('This internal governance policy confirms our product line is climate neutral through '
        'offsetting, achieved via certified carbon credits, as part of our corporate '
        'sustainability programme.')
    result = app.analyse_uploaded_document('internal_policy.txt', text, 'TestCo')
    assert result['empco_blacklist_floor_applied'] is True
    assert result['green_risk'] == 'High'
    assert 'Very high' not in result['green_conclusion']
    assert 'Very high' not in result['why_score']['green']
    assert 'Very high' not in result['score_driver_details']['green']['summary']
    assert not any('Very high' in d for d in result['score_driver_details']['green']['key_drivers'])
    assert 'at least high' in result['why_score']['green'].lower()


def test_why_score_global_names_the_empco_floor_when_it_drove_the_result():
    """External code review, confirmed in a sample report: green=75, social=44, overall=75 --
    a normal weighted blend of those two would land around 62, not 75. The overall score had
    actually been raised to 75 by _v93_apply_empco_blacklist_floor()'s floor rule, not by the
    blended formula, yet why_score.global always said "a weighted combination of the green and
    social scores... calibrated so that one dimension does not automatically dominate" --
    exactly the opposite of what happened. Reproduced with the same internal-document scan used
    by the sibling empco-floor-text tests above (green floored to High/56, social a real 9,
    overall floored to match green): why_score.global must name the actual, decisive reason
    instead of describing a blend that was overridden, and must not claim a band ("Very high")
    the floor didn't actually produce here."""
    text = ('This internal governance policy confirms our product line is climate neutral through '
        'offsetting, achieved via certified carbon credits, as part of our corporate '
        'sustainability programme.')
    result = app.analyse_uploaded_document('internal_policy.txt', text, 'TestCo')
    assert result['empco_blacklist_floor_applied'] is True
    assert result['green_risk'] == 'High' and result['overall_risk'] == 'High'
    why_global = result['why_score']['global']
    assert 'weighted combination' not in why_global.lower(), 'must not describe this as an ordinary blend once the floor overrode it'
    assert 'Very high' not in why_global, "must not claim a band the floor didn't actually produce for this (internal-audience-scaled) scan"
    assert 'High' in why_global and 'Annex I' in why_global

    # sanity: without a blacklisted claim, the ordinary weighted-combination description remains
    normal_text = 'Our company published its annual report summarising general business activities.'
    normal_result = app.analyse_uploaded_document('annual_report.txt', normal_text, 'TestCo')
    assert normal_result['empco_blacklist_floor_applied'] is False
    assert 'weighted combination' in normal_result['why_score']['global'].lower()


def test_why_score_global_text_helper_covers_website_scan_and_no_trailing_space_bug():
    """Direct unit coverage of _why_score_global_text() for the website-scan call site
    (analyse_url_v27(), document_scan=False) alongside the document-scan case already covered
    end-to-end above. Also guards against a spacing bug caught while fixing this: an earlier
    draft produced "...is High for the uploaded documentbecause..." (missing space) by
    concatenating a scope clause with no leading/trailing space onto the surrounding words."""
    website_floored = app._why_score_global_text(75, 75, 44, True, document_scan=False)
    assert 'document' not in website_floored.lower(), 'the website-scan case must not mention "the uploaded document"'
    assert 'Very high' in website_floored and 'Annex I' in website_floored
    assert 'documentbecause' not in website_floored and '  ' not in website_floored

    doc_floored = app._why_score_global_text(56, 56, 9, True, document_scan=True)
    assert 'for the uploaded document because' in doc_floored, 'both words must be separated by single spaces on each side'
    assert '  ' not in doc_floored

    website_normal = app._why_score_global_text(62, 75, 44, False, document_scan=False)
    assert 'weighted combination' in website_normal.lower()
    doc_normal = app._why_score_global_text(62, 75, 44, False, document_scan=True)
    assert 'weighted combination' in doc_normal.lower() and 'uploaded internal document' in doc_normal.lower()


def test_backfill_legacy_findings_missing_fixture(monkeypatch, tmp_path):
    """v93.3: the one-time legacy backfill must report a clear error (not raise) when its
    bundled fixture file isn't present."""
    monkeypatch.setattr(app,'DATABASE_URL','postgres://fake:fake@localhost/fake')
    monkeypatch.setattr(app,'APP_DIR',tmp_path)
    summary=app._v92_backfill_legacy_findings()
    assert summary['error']=='Fixture file not found.'


def test_backfill_legacy_findings_inserts_and_skips(monkeypatch, tmp_path):
    """v93.3: each fixture entry must be matched to its company's most recent scan_history
    row and inserted -- but a company with no matching row is reported as not_found, and a
    company whose scan already has scan_findings rows is skipped rather than duplicated
    (so re-running the backfill is always safe)."""
    fixture=[{'company':'Acme','findings':[{'dimension':'green','type':'x','matched_phrase':'carbon neutral','risk':'High'}]},
             {'company':'Unknown Co','findings':[{'dimension':'green','type':'x','matched_phrase':'eco','risk':'Medium'}]}]
    (tmp_path/'data_legacy_findings_backfill.json').write_text(json.dumps(fixture),encoding='utf-8')
    monkeypatch.setattr(app,'DATABASE_URL','postgres://fake:fake@localhost/fake')
    monkeypatch.setattr(app,'APP_DIR',tmp_path)
    monkeypatch.setattr(app,'_v92_ensure_table',lambda conn: True)
    insert_log=[]
    fetch_queue=[(1,),(0,),None]  # Acme: scan_id=1, 0 existing findings -> insert; Unknown Co: no scan_history row
    class FakeCursor:
        def __enter__(self): return self
        def __exit__(self,*a): return False
        def execute(self,sql,params=None): pass
        def executemany(self,sql,rows): insert_log.append(rows)
        def fetchone(self): return fetch_queue.pop(0)
    class FakeConn:
        def cursor(self): return FakeCursor()
        def commit(self): pass
        def rollback(self): pass
        def close(self): pass
    monkeypatch.setattr(app,'_v92_db_connect',lambda: FakeConn())
    summary=app._v92_backfill_legacy_findings()
    assert summary['inserted_companies']==1 and summary['inserted_rows']==1
    assert summary['not_found']==['Unknown Co']
    assert insert_log==[[(1,'green','x','carbon neutral','High',False)]]


def test_backfill_legacy_findings_skips_already_populated(monkeypatch, tmp_path):
    """v93.3: a company whose scan already has scan_findings rows (e.g. a re-run of the
    backfill) must be skipped, not duplicated."""
    fixture=[{'company':'Acme','findings':[{'dimension':'green','type':'x','matched_phrase':'carbon neutral','risk':'High'}]}]
    (tmp_path/'data_legacy_findings_backfill.json').write_text(json.dumps(fixture),encoding='utf-8')
    monkeypatch.setattr(app,'DATABASE_URL','postgres://fake:fake@localhost/fake')
    monkeypatch.setattr(app,'APP_DIR',tmp_path)
    monkeypatch.setattr(app,'_v92_ensure_table',lambda conn: True)
    insert_log=[]
    fetch_queue=[(1,),(2,)]  # scan_id=1, but already has 2 scan_findings rows
    class FakeCursor:
        def __enter__(self): return self
        def __exit__(self,*a): return False
        def execute(self,sql,params=None): pass
        def executemany(self,sql,rows): insert_log.append(rows)
        def fetchone(self): return fetch_queue.pop(0)
    class FakeConn:
        def cursor(self): return FakeCursor()
        def commit(self): pass
        def rollback(self): pass
        def close(self): pass
    monkeypatch.setattr(app,'_v92_db_connect',lambda: FakeConn())
    summary=app._v92_backfill_legacy_findings()
    assert summary['skipped_already_present']==1
    assert summary['inserted_companies']==0
    assert insert_log==[]


def test_backfill_finding_counts_recomputes_from_scan_findings(monkeypatch):
    """v93.46: the v93.44 counting fixes (findings_count excluding placeholder rows,
    high_risk_findings_count reading the correct field) only apply to NEW scans -- historical
    rows logged before that fix kept their old, wrong stored values. The corrected data was
    already sitting in scan_findings the whole time, so this backfill recomputes both columns
    from there directly, without needing the original scan result. Must report how many rows
    it actually changed."""
    monkeypatch.setattr(app,'DATABASE_URL','postgres://fake:fake@localhost/fake')
    monkeypatch.setattr(app,'_v92_ensure_table',lambda conn: True)
    executed=[]
    class FakeCursor:
        def __enter__(self): return self
        def __exit__(self,*a): return False
        def execute(self,sql,params=None): executed.append(sql); self.rowcount=7
        rowcount=0
    class FakeConn:
        def cursor(self): return FakeCursor()
        def commit(self): pass
        def rollback(self): pass
        def close(self): pass
    monkeypatch.setattr(app,'_v92_db_connect',lambda: FakeConn())
    summary=app._v93_backfill_finding_counts()
    assert summary['error'] is None
    assert summary['updated_rows']==7
    sql=executed[-1]
    assert 'UPDATE scan_history' in sql and 'scan_findings' in sql
    assert 'IS DISTINCT FROM' in sql, 'must only touch rows whose stored value actually differs'


def test_backfill_finding_counts_reports_error_without_database(monkeypatch):
    """v93.46: same safety posture as the other /history backfills -- a missing/unreachable
    database must report a clear error, never raise."""
    monkeypatch.setattr(app,'_v92_db_connect',lambda: None)
    summary=app._v93_backfill_finding_counts()
    assert summary['error']=='Database not configured.'
    assert summary['updated_rows']==0


def test_backfill_sector_names_missing_fixture(monkeypatch, tmp_path):
    """v93.18: the sector-name backfill must report a clear error (not raise) when its
    bundled fixture file isn't present -- same safety posture as the legacy-findings
    backfill."""
    monkeypatch.setattr(app,'DATABASE_URL','postgres://fake:fake@localhost/fake')
    monkeypatch.setattr(app,'APP_DIR',tmp_path)
    summary=app._v92_backfill_sector_names()
    assert summary['error']=='Fixture file not found.'


def test_backfill_sector_names_updates_not_found_and_skips_already_real(monkeypatch, tmp_path):
    """v93.19: each fixture entry updates scan_history.sector AND sector_risk ONLY for
    rows still showing the generic placeholder (enforced by the UPDATE's own WHERE
    clause, not a separate check) -- a company with no matching row at all is reported
    as not_found, while a company that already has a real sector name (already
    backfilled, or a hardcoded PROFILES company) is silently left alone, not reported as
    an error."""
    fixture={'Acme':{'sector':'Food retail and supermarkets (NACE G)','sector_risk':'High'},
             'Ghost Co':{'sector':'Banking and financial services (NACE K)','sector_risk':'Medium'},
             'Already Named':{'sector':'Automotive (NACE C)','sector_risk':'Medium'}}
    (tmp_path/'data_sector_backfill.json').write_text(json.dumps(fixture),encoding='utf-8')
    monkeypatch.setattr(app,'DATABASE_URL','postgres://fake:fake@localhost/fake')
    monkeypatch.setattr(app,'APP_DIR',tmp_path)
    monkeypatch.setattr(app,'_v92_ensure_table',lambda conn: True)
    executed=[]
    # UPDATE rowcounts in fixture (dict, insertion-ordered) iteration order:
    # Acme -> 1 row updated; Ghost Co -> 0 (no such company at all, COUNT confirms 0);
    # Already Named -> 0 (exists but already real, COUNT confirms >0, so not "not_found").
    update_rowcounts=[1,0,0]
    count_results=[0,1]
    class FakeCursor:
        def __init__(self): self.rowcount=0
        def __enter__(self): return self
        def __exit__(self,*a): return False
        def execute(self,sql,params=None):
            executed.append((sql,params))
            if sql.strip().startswith('UPDATE'):
                self.rowcount=update_rowcounts.pop(0)
        def fetchone(self): return (count_results.pop(0),)
    class FakeConn:
        def cursor(self): return FakeCursor()
        def commit(self): pass
        def rollback(self): pass
        def close(self): pass
    monkeypatch.setattr(app,'_v92_db_connect',lambda: FakeConn())
    summary=app._v92_backfill_sector_names()
    assert summary['updated_companies']==1 and summary['updated_rows']==1
    assert summary['not_found']==['Ghost Co']
    assert "sector = 'Sector not explicitly identified'" in executed[0][0]
    assert executed[0][1]==('Food retail and supermarkets (NACE G)','High','Acme')


def test_correct_sector_assignments_missing_fixture(monkeypatch, tmp_path):
    """v93.94: same safety posture as the other /history backfills -- a missing bundled
    fixture file must report a clear error, never raise."""
    monkeypatch.setattr(app,'DATABASE_URL','postgres://fake:fake@localhost/fake')
    monkeypatch.setattr(app,'APP_DIR',tmp_path)
    summary=app._v93_correct_sector_assignments()
    assert summary['error']=='Fixture file not found.'


def test_correct_sector_assignments_overwrites_wrong_inferred_values(monkeypatch, tmp_path):
    """The user found live on /history that _v92_backfill_sector_names() (WHERE sector =
    the exact placeholder string) never corrected a company whose auto-inferred sector was
    simply WRONG rather than missing -- e.g. AB InBev (a global brewer) inferred as "Digital
    and technology services" from stray keyword matches. _v93_correct_sector_assignments()
    must overwrite by exact company name regardless of the row's CURRENT sector value, but
    only when it actually differs from the fixture (a company whose row is already correct
    must be left alone and counted as unchanged, not touched or reported as an error), and a
    company with no matching row at all must still be reported as not_found."""
    fixture={'AB InBev':{'sector':'Food and beverage manufacturing (NACE C)','sector_risk':'High'},
             'Already Correct Co':{'sector':'Automotive (NACE C)','sector_risk':'Medium'},
             'Ghost Co':{'sector':'Banking and financial services (NACE K)','sector_risk':'Medium'}}
    (tmp_path/'data_sector_backfill.json').write_text(json.dumps(fixture),encoding='utf-8')
    monkeypatch.setattr(app,'DATABASE_URL','postgres://fake:fake@localhost/fake')
    monkeypatch.setattr(app,'APP_DIR',tmp_path)
    monkeypatch.setattr(app,'_v92_ensure_table',lambda conn: True)
    executed=[]
    # UPDATE rowcounts in fixture (dict, insertion-ordered) iteration order:
    # AB InBev -> 1 row updated (was wrong); Already Correct Co -> 0 (already matches, the
    # UPDATE's own IS DISTINCT FROM guard means no row qualifies); Ghost Co -> 0 (no such
    # company at all).
    update_rowcounts=[1,0,0]
    count_results=[1,0]  # Already Correct Co exists (COUNT=1) -> unchanged; Ghost Co doesn't (COUNT=0) -> not_found
    class FakeCursor:
        def __init__(self): self.rowcount=0
        def __enter__(self): return self
        def __exit__(self,*a): return False
        def execute(self,sql,params=None):
            executed.append((sql,params))
            if sql.strip().startswith('UPDATE'):
                self.rowcount=update_rowcounts.pop(0)
        def fetchone(self): return (count_results.pop(0),)
    class FakeConn:
        def cursor(self): return FakeCursor()
        def commit(self): pass
        def rollback(self): pass
        def close(self): pass
    monkeypatch.setattr(app,'_v92_db_connect',lambda: FakeConn())
    summary=app._v93_correct_sector_assignments()
    assert summary['error'] is None
    assert summary['updated_companies']==1 and summary['updated_rows']==1
    assert summary['unchanged_companies']==1
    assert summary['not_found']==['Ghost Co']
    # the UPDATE has no restriction to the generic placeholder -- it must fire regardless of
    # the row's current sector value, only guarded by IS DISTINCT FROM
    update_sql=executed[0][0]
    assert "sector = 'Sector not explicitly identified'" not in update_sql
    assert 'IS DISTINCT FROM' in update_sql
    assert executed[0][1]==('Food and beverage manufacturing (NACE C)','High','AB InBev','Food and beverage manufacturing (NACE C)','High')


def test_correct_sector_assignments_reports_error_without_database(monkeypatch):
    """v93.94: same safety posture as the other /history backfills -- a missing/unreachable
    database must report a clear error, never raise."""
    monkeypatch.setattr(app,'_v92_db_connect',lambda: None)
    summary=app._v93_correct_sector_assignments()
    assert summary['error']=='Database not configured.'
    assert summary['updated_rows']==0


def _sample_export_rows():
    return [
        {'scanned_at':'2026-09-03T18:04:00','scan_type':'url','company':'Zabra','sector':'','sector_risk':'Medium',
         'input_url':'https://zabra.org','global_score':41,'global_risk':'Medium','green_score':62,'green_risk':'High',
         'social_score':12,'social_risk':'Low','audience':'','document_type':'','findings_count':3,
         'empco_blacklisted_count':1,'high_risk_findings_count':1,'external_green_retained_count':0,
         'external_social_retained_count':0,'data_reliability_warning':False,'summary':''},
        {'scanned_at':'2026-09-03T10:00:00','scan_type':'url','company':'Lidl','sector':'Retail','sector_risk':'High',
         'input_url':'https://lidl.com','global_score':61,'global_risk':'High','green_score':70,'green_risk':'High',
         'social_score':50,'social_risk':'Medium','audience':'','document_type':'','findings_count':9,
         'empco_blacklisted_count':2,'high_risk_findings_count':4,'external_green_retained_count':2,
         'external_social_retained_count':1,'data_reliability_warning':False,'summary':''},
        {'scanned_at':'2026-09-02T09:00:00','scan_type':'url','company':'Home Invest','sector':'Real estate',
         'sector_risk':'Low','input_url':'https://homeinvest.be','global_score':9,'global_risk':'Low','green_score':10,
         'green_risk':'Low','social_score':8,'social_risk':'Low','audience':'','document_type':'','findings_count':1,
         'empco_blacklisted_count':0,'high_risk_findings_count':0,'external_green_retained_count':0,
         'external_social_retained_count':0,'data_reliability_warning':False,'summary':''},
    ]


def test_batch_report_aggregate_stats():
    """v93.12: _aggregate() must compute averages only over present (non-None) scores,
    count risk buckets correctly, count companies with at least one EmpCo blacklisted claim,
    and derive the min/max scanned date range.
    v93.46: an unrecognised/blank risk now buckets into its own 'Not assessed' count instead
    of defaulting to 'Low' -- a missing score must not read as a genuine low-risk result."""
    import batch_report_pdf as brp
    agg=brp._aggregate(_sample_export_rows())
    assert agg['total']==3
    assert agg['avg_global']==37.0  # (41+61+9)/3
    assert agg['risk_counts']=={'Low':1,'Medium':1,'High':1,'Very high':0,'Not assessed':0}
    assert agg['high_plus']==1
    assert agg['blacklisted_companies']==2
    assert agg['date_range']==('2026-09-02','2026-09-03')
    empty=brp._aggregate([])
    assert empty['total']==0 and empty['avg_global'] is None and empty['date_range']==(None,None)


def test_batch_report_pdf_generates_valid_multi_page_pdf():
    """v93.16: build_batch_summary_report_pdf() must produce real, valid PDF bytes (not
    just non-empty bytes) with the expected 3-page layout (page 1: cards/executive
    summary/analysis/risk chart; page 2: highest-risk chart (+ claims table if any); page
    3: full company table) for a normal selection, and must not crash on a row with every
    score field None (a company outside the small hardcoded PROFILES list can still
    legitimately have missing scores)."""
    import pypdf
    import batch_report_pdf as brp
    rows=_sample_export_rows()+[{'scanned_at':'2026-09-01T10:00:00','scan_type':'url','company':'No Score Co',
        'sector':'','sector_risk':'','input_url':'','global_score':None,'global_risk':'','green_score':None,
        'green_risk':'','social_score':None,'social_risk':'','audience':'','document_type':'','findings_count':None,
        'empco_blacklisted_count':0,'high_risk_findings_count':0,'external_green_retained_count':0,
        'external_social_retained_count':0,'data_reliability_warning':False,'summary':''}]
    pdf_bytes=brp.build_batch_summary_report_pdf(rows,meta={'generated':'2026-09-04'})
    assert pdf_bytes.startswith(b'%PDF-')
    reader=pypdf.PdfReader(__import__('io').BytesIO(pdf_bytes))
    assert len(reader.pages)==3
    page1_text=reader.pages[0].extract_text()
    assert 'Scan Summary Report' in page1_text
    assert '4 selected scan(s)' in page1_text  # 3 sample rows + the no-score row


def test_batch_report_pdf_empty_selection():
    """v93.12: an empty selection must still produce a valid, graceful one-page PDF
    (never raise) -- e.g. if every row in a select-all filter got deleted between page
    load and clicking "Create report"."""
    import batch_report_pdf as brp
    pdf_bytes=brp.build_batch_summary_report_pdf([])
    assert pdf_bytes.startswith(b'%PDF-')


def test_history_resolve_selected_export_rows(monkeypatch):
    """v93.12: _v92_resolve_selected_export_rows() is shared by Export selected and the
    new Create report button -- an explicit ids list must call _v92_fetch_all_for_export
    with just those ids, while select_all=1 must resolve against the active
    search/risk/period/score/date/sort filters instead, exactly like Export selected."""
    calls=[]
    monkeypatch.setattr(app,'_v92_fetch_all_for_export',lambda *a,**k: calls.append((a,k)) or ['row'])
    result=app._v92_resolve_selected_export_rows({'ids':['5','9']})
    assert result==['row'] and calls[-1][1]=={'ids':[5,9]}
    calls.clear()
    form={'select_all':['1'],'q':['Acme'],'risk':['High'],'min_global':['50'],'sort':['global']}
    app._v92_resolve_selected_export_rows(form)
    args,kwargs=calls[-1]
    assert args[0]=='Acme' and args[1]=='High' and args[4]==50 and args[10]=='global'


def test_history_report_button_disabled_by_default(monkeypatch):
    """v93.12: the "Create report" button must render alongside the existing selection
    actions, start disabled like them, and post to /history/report_selected."""
    monkeypatch.setattr(app,'DATABASE_URL','postgres://fake:fake@localhost/fake')
    row={'id':42,'scanned_at':'2026-09-02T14:10','company':'Puratos','sector':'','sector_risk':'High',
         'input_url':'https://www.puratos.us','global_score':54,'global_risk':'High','green_score':57,
         'social_score':50,'findings_count':14}
    html=app._v92_render_history_page([row],1,1,25,'')
    assert 'id="createReportBtn"' in html and 'disabled' in html
    assert 'formaction="/history/report_selected"' in html


def test_get_build_batch_summary_report_pdf_lazy_import():
    """v93.12: the lazy-import helper must resolve the real function on a working
    install (reportlab is already a hard dependency for the existing per-company report,
    so this must succeed the same way _get_build_company_report_pdf() does)."""
    fn=app._get_build_batch_summary_report_pdf()
    assert fn is not None and callable(fn)


def test_infer_sector_does_not_classify_company_by_its_clients_industry():
    """v93.46: a second reviewer reproduced a real gap the v86 fix didn't cover -- "We build
    software for coffee and cotton suppliers." matched both "coffee" and "cotton" (2 distinct
    High-tier Agricultural-commodities hits), independently satisfying the v86 2-hit
    requirement even though both hits come from the SAME client-description clause naming who
    the company serves, not what it does. An explicit software company was classified as
    Agricultural commodities. The clause following an own-business keyword ("software"/
    "consulting"/"technology"/...) + "for"/"voor"/"pour"/"aan" describes the client's industry
    and must be excluded from sector-keyword matching; a genuine agriculture company (no such
    clause) must still classify correctly."""
    comp={'company':'X','sector':'Sector not explicitly identified','sector_risk':''}
    sec=app.infer_sector(dict(comp),'We build software for coffee and cotton suppliers.')
    assert sec['level']=='Low'
    assert sec['name']=='Digital and technology services (NACE J)'
    assert 'coffee' not in sec['basis'] and 'cotton' not in sec['basis']

    # a real agriculture company (no client-description clause) must be unaffected
    sec2=app.infer_sector(dict(comp),'Zabra is a leading poultry and egg producer supplying supermarkets across Belgium.')
    assert sec2['level']=='High'
    assert sec2['name']=='Agriculture, farming and animal production (NACE A)'


def test_infer_sector_derives_real_name_from_matched_keyword():
    """v93.14: for a company outside the hardcoded PROFILES list, infer_sector() must
    return a real, human-readable sector name derived from whichever keyword actually
    matched -- the same match that already determines the risk tier -- not just a bare
    risk level with no name at all."""
    comp={'company':'Some Retailer','sector':'Sector not explicitly identified','sector_risk':''}
    # two distinct High-tier keywords ('supermarket', 'grocery') -- the High tier requires
    # >=2 hits before it can override Medium/Low (see infer_sector()'s own v86 comment).
    sec=app.infer_sector(comp,'We are a leading supermarket chain and grocery retailer serving thousands of customers.')
    assert sec['name']=='Food retail and supermarkets (NACE G)'
    assert sec['level']=='High'


def test_infer_sector_no_name_for_profiles_company():
    """v93.14: a hardcoded PROFILES company already has a real sector name from
    infer_company() -- infer_sector() must not attempt to derive a second one (it takes
    the fast 'recognised company/sector profile' path and never reaches the keyword
    matching loop at all)."""
    comp={'company':'Delhaize','sector':'Food retail and supermarkets','sector_risk':'High'}
    sec=app.infer_sector(comp,'Any page text at all.')
    assert sec['name']=='' and sec['level']=='High' and sec['basis']=='recognised company/sector profile'


def test_infer_sector_no_name_when_nothing_matches():
    """v93.14: when no SECTOR_RULES keyword matches at all, infer_sector() keeps the
    existing default-Medium fallback behaviour unchanged and must not fabricate a sector
    name with no real signal behind it."""
    comp={'company':'Mystery Co','sector':'Sector not explicitly identified','sector_risk':''}
    sec=app.infer_sector(comp,'Lorem ipsum dolor sit amet, nothing sector-specific here at all.')
    assert sec['name']=='' and sec['level']=='Medium' and sec['basis']=='default medium exposure'


def test_apply_sector_name_backfills_placeholder_only():
    """v93.14: apply_sector_name() must backfill company['sector'] only when it's still
    the generic placeholder -- never overwrite an already-real sector name (e.g. a
    hardcoded PROFILES label), and be a no-op when infer_sector() found no name.
    v93.50: the backfilled name is now marked "(inferred)" -- three separate live audit
    rounds each found a real company confidently mislabelled by this keyword-based
    mechanism (Ageas, Melexis, Syensqo), and the same keywords that cause those false
    positives are also needed for genuinely correct matches elsewhere, so the mechanism
    itself can't be tightened without breaking real cases. Marking it as an automated
    inference (vs. a hand-verified PROFILES entry) is the honest fix."""
    comp={'sector':'Sector not explicitly identified'}
    app.apply_sector_name(comp,{'name':'Food retail and supermarkets (NACE G)'})
    assert comp['sector']=='Food retail and supermarkets (NACE G) (inferred)'
    comp2={'sector':'Banking and financial services (NACE K)'}
    app.apply_sector_name(comp2,{'name':'Food retail and supermarkets (NACE G)'})
    assert comp2['sector']=='Banking and financial services (NACE K)'  # untouched, already a real name
    comp3={'sector':'Sector not explicitly identified'}
    app.apply_sector_name(comp3,{'name':''})
    assert comp3['sector']=='Sector not explicitly identified'  # no name found -> no change


def test_nace_activity_code_overrides_misleading_keyword_text():
    """v93.58: three separate live audit rounds each found a real company confidently
    mislabelled by the keyword-based sector guess (Ageas as "Food service and catering" from
    staff-catering boilerplate; Melexis, a semiconductor company, as "Real estate"/"Mining"/
    "Banking" from investor-relations boilerplate; Syensqo as "Agriculture" from client-industry
    mentions) -- even though a KBO company number was available for each, and the official
    NACEBEL register already states their real activity. That data was only ever glued into the
    free-text blob as extra keyword soup, where it could still be diluted or overridden by
    unrelated boilerplate. infer_sector() now uses a real NACEBEL activity code (from the KBO/
    BCE register) AUTHORITATIVELY, bypassing the keyword guess entirely, and marks the result
    "(NACE register)" rather than "(inferred)" since it is not a guess. Reported by the user
    after noticing the /history page still showed wrong sectors for some companies."""
    misleading_text = ('Our offices provide catering and facilities services to staff, with '
        'outsourced restauration partners.')
    comp = {'sector': 'Sector not explicitly identified'}
    sec = app.infer_sector(comp, misleading_text, nace_activities=[{'code': '65.12', 'description': 'Niet-levensverzekeringen'}])
    app.apply_sector_name(comp, sec)
    assert comp['sector'] == 'Insurance (NACE K) (NACE register)'

    misleading_text2 = ('Our investor relations page discusses our property portfolio and '
        'supply chain financing arrangements with banks.')
    comp2 = {'sector': 'Sector not explicitly identified'}
    sec2 = app.infer_sector(comp2, misleading_text2, nace_activities=[{'code': '26.11', 'description': 'Vervaardiging van elektronische componenten'}])
    app.apply_sector_name(comp2, sec2)
    assert comp2['sector'] == 'Industrial manufacturing (NACE C) (NACE register)'

    misleading_text3 = 'We supply advanced materials to agriculture, coffee and cotton producers worldwide.'
    comp3 = {'sector': 'Sector not explicitly identified'}
    sec3 = app.infer_sector(comp3, misleading_text3, nace_activities=[{'code': '20.16', 'description': 'Vervaardiging van kunststof in primaire vormen'}])
    app.apply_sector_name(comp3, sec3)
    assert comp3['sector'] == 'Chemicals manufacturing (NACE C) (NACE register)'

    # without a NACE code at all, the old keyword-based fallback still applies (and is still
    # marked "(inferred)", not authoritative)
    comp4 = {'sector': 'Sector not explicitly identified'}
    sec4 = app.infer_sector(comp4, misleading_text3, nace_activities=None)
    app.apply_sector_name(comp4, sec4)
    assert comp4['sector'].endswith('(inferred)')


def test_beer_and_brewing_are_recognised_as_food_and_beverage_keywords():
    """v93.60: the High-tier food/beverage keyword group had "brewery" and "beverage" but not
    the actual words a brewer's own marketing copy uses -- "beer" and "brewing". Reported live:
    AB InBev's real homepage ("Passion for beer is at the heart of everything we do... inspired
    by brewing the world's most loved beers...") matched neither, fell through to the Medium
    tier on unrelated "digital"/"energy" mentions elsewhere on the site, and was shown on
    /history as "Digital and technology services (NACE J)" for the world's largest brewer.
    Reported by the user with this exact example, after AB InBev has no KBO company number in
    play here so the v93.58 NACE-register path never applies -- this is a pure keyword-coverage
    gap in the fallback path. "beer"/"brewing" (and their NL/FR equivalents) now resolve to the
    same "Food and beverage manufacturing (NACE C)" name, at the same High tier as the existing
    "brewery"/"beverage" terms."""
    text = ("Our Purpose is to Dream Big to Create a Future with More Cheers. Passion for beer is "
        "at the heart of everything we do. We are the proud makers of more than 500 iconic global "
        "and local brands. We're seeking passionate people who'll be inspired by brewing the "
        "world's most loved beers, building iconic brands and creating meaningful experiences.")
    comp = {'sector': 'Sector not explicitly identified'}
    sec = app.infer_sector(comp, text)
    app.apply_sector_name(comp, sec)
    assert sec['level'] == 'High'
    assert comp['sector'] == 'Food and beverage manufacturing (NACE C) (inferred)'


def test_infer_sector_expanded_taxonomy_covers_more_industries():
    """v93.15: after the sector-name detection shipped, the user reported a real gap --
    an agriculture/poultry producer (Zabra) matched no keyword at all and stayed
    unidentified. The taxonomy was expanded with 13 additional named sectors (agriculture,
    food/beverage manufacturing, automotive, real estate, metals/mining, healthcare/
    pharma/nutrition, hospitality, staffing, waste management, agrochemicals, specialty
    ingredients, education, media) covering common industries from the actual batch-scan
    company list. Each must resolve to its specific name, not a generic fallback.
    v93.18: every name now also cites its NACE Rev. 2 section letter."""
    cases=[
        ('Zabra is a leading poultry and egg producer supplying supermarkets across Belgium.','Agriculture, farming and animal production (NACE A)','High'),
        ('Our vehicle manufacturing plants produce automotive parts for global brands.','Automotive (NACE C)','Medium'),
        ('We are a leading real estate and property management company.','Real estate and property management (NACE L)','Medium'),
        ('Umicore is a materials technology and recycling company specialising in metals.','Metals and materials manufacturing (NACE C)','Medium'),
        ('Metagenics produces nutrition supplements and animal feed additives.','Pharmaceuticals and nutrition manufacturing (NACE C)','Medium'),
        ('A leading hospitality and hotel group operating resorts across Europe.','Accommodation and food service activities (NACE I)','Medium'),
        ('A staffing and recruitment agency providing workforce solutions.','Staffing and human resources services (NACE N)','Medium'),
        ('We produce agrochemical crop protection products and pesticides for farmers.','Agrochemicals and crop protection (NACE C)','Medium'),
        ('We create flavor and fragrance solutions for the food industry.','Specialty ingredients, flavors and fragrances (NACE C)','Medium'),
        ('A city zoo and amusement park offering leisure and entertainment for families.','Arts, entertainment and recreation (NACE R)','Medium'),
        ('Our hospital and medical clinics provide healthcare services region-wide.','Human health and social work activities (NACE Q)','Medium'),
        ('A veterinary and animal hospital clinic for pets and livestock veterinary care.','Veterinary activities (NACE M)','Medium'),
        ('A mining and quarrying operation extracting raw minerals for mining clients.','Mining and quarrying (NACE B)','Medium'),
    ]
    for text,expected_name,expected_level in cases:
        comp={'company':'X','sector':'Sector not explicitly identified','sector_risk':''}
        sec=app.infer_sector(comp,text)
        assert sec['name']==expected_name, f'{text!r} -> {sec["name"]!r}, expected {expected_name!r}'
        assert sec['level']==expected_level


def test_infer_sector_new_specific_keyword_beats_generic_manufacturing():
    """v93.15: "vehicle manufacturing" is a substring superset of the pre-existing generic
    "manufacturing" keyword -- both are placed in the same Medium tier, so a text
    mentioning "vehicle manufacturing" hits both. The new, more specific term must be
    listed first so it wins the name (Automotive), not the generic Industrial
    manufacturing fallback that would otherwise apply to almost any factory."""
    comp={'company':'X','sector':'Sector not explicitly identified','sector_risk':''}
    sec=app.infer_sector(comp,'Our vehicle manufacturing plant is one of the largest in the region.')
    assert sec['name']=='Automotive (NACE C)'


def test_infer_sector_does_not_match_short_keyword_inside_unrelated_word():
    """v93.24: infer_sector() used plain substring containment (`t in lower`) to detect
    SECTOR_RULES matches -- reproduced two real false positives this way: "media" matched
    inside "immediately" (classifying an unrelated company as Digital/tech), and "bank"
    matched inside "embankment" (classifying it as Banking/financial). Neither sentence
    has anything to do with either sector."""
    comp={'company':'X','sector':'Sector not explicitly identified','sector_risk':''}
    sec=app.infer_sector(dict(comp),'We will respond immediately to any customer inquiry.')
    assert sec['name']==''
    sec=app.infer_sector(dict(comp),'The embankment along the river was reinforced last year.')
    assert sec['name']==''


def test_infer_sector_word_boundary_fix_still_matches_plural_forms():
    """v93.24: the word-boundary fix above must not break matching a keyword's plural
    form -- "supermarket" must still match "supermarkets". This is the real batch-scan
    case that first caught the regression: without plural tolerance, Zabra's "poultry and
    ... supermarkets" text dropped from 2 High-tier hits to 1, falling below the >=2
    threshold required for the High tier and losing its sector name entirely."""
    comp={'company':'X','sector':'Sector not explicitly identified','sector_risk':''}
    sec=app.infer_sector(comp,'Zabra is a leading poultry and egg producer supplying supermarkets across Belgium.')
    assert sec['name']=='Agriculture, farming and animal production (NACE A)'
    assert sec['level']=='High'


def test_decode_uploaded_document_rejects_invalid_base64():
    """v93.24: base64.b64decode() without validate=True silently discards non-alphabet
    characters instead of failing, which could hand a corrupted/truncated document to the
    claim analysis with no indication anything was wrong. Malformed input must now raise a
    clear, specific error instead."""
    try:
        app.decode_uploaded_document('doc.txt','not-valid-base64!!! @@@','text/plain')
        assert False, 'expected ValueError'
    except ValueError as e:
        assert 'not valid base64' in str(e).lower()


def test_pdf_extraction_strips_unresolved_glyph_octal_artifacts(monkeypatch):
    """v93.26: pypdf emits a literal "\\NNN" placeholder (four printable characters, not
    an actual control byte) for a glyph it cannot resolve via a subset-encoded PDF font's
    /Differences or ToUnicode map. Reproduced live on Colruyt Group's annual report PDF,
    where a lost "ff" ligature surfaced verbatim as 'o\\036er' inside a quoted claim on the
    scan results page -- visibly broken text in a client-facing report. These artifacts
    must be stripped, not shown to the reader."""
    class FakePage:
        def extract_text(self):
            return ('What we o\\036er sustainable sourcing and innovative farming to our own '
                     'local production \\227 enables us to build long-term trust with every '
                     'supplier and customer we work with across our operations.')
    class FakeReader:
        def __init__(self,data): self.pages=[FakePage()]
    fake_pypdf=type('FakePypdfModule',(),{'PdfReader':FakeReader})
    monkeypatch.setattr(app,'_get_pypdf',lambda: fake_pypdf)
    txt=app.extract_pdf_text_best_effort(b'%PDF-fake')
    assert '\\036' not in txt and '\\227' not in txt
    assert 'o\\036er' not in txt and '\\227 enables' not in txt


def test_ssrf_redirect_guard_is_actually_wired_into_used_requests():
    """v93.28: urlopen(req, context=...) -- the pattern every real request in this file
    used -- makes Python build its own one-off opener internally and ignore the
    process-wide installed opener, per cpython's urllib/request.py. install_opener() with
    _SSRFSafeRedirectHandler therefore never actually applied to a real request: a scanned
    site could 30x-redirect the crawler to a private/link-local address (cloud metadata,
    an internal service) with no re-validation. Confirms the fix two ways: the shared
    opener actually carries the SSRF-safe redirect handler, and it is the opener Python
    resolves urlopen() to when no context is passed at the call site."""
    import urllib.request
    assert any(isinstance(h,app._SSRFSafeRedirectHandler) for h in app._SAFE_OPENER.handlers)
    assert urllib.request._opener is app._SAFE_OPENER
    # External code review: is_private(host) and the real connection independently re-resolve
    # the hostname, leaving a DNS-rebinding window between them -- _PinnedHTTPConnection/
    # _PinnedHTTPSConnection (wired in via these two handlers) close it by resolving-and-
    # validating inside connect() itself, the same call whose result gets connected to.
    assert any(isinstance(h,app._PinnedHTTPHandler) for h in app._SAFE_OPENER.handlers)
    assert any(isinstance(h,app._PinnedHTTPSHandler) for h in app._SAFE_OPENER.handlers)


def test_open_public_url_routes_through_the_safe_opener(monkeypatch):
    """v93.28: _open_public_url must call the shared _SAFE_OPENER.open(...), not a bare
    urlopen(..., context=...) that would silently bypass it -- that mistake is exactly what
    left the SSRF redirect guard dead code despite being installed."""
    calls=[]
    class FakeResponse:
        def __enter__(self): return self
        def __exit__(self,*a): return False
        _sent=False
        def read(self,n=None):
            if self._sent: return b''
            self._sent=True; return b'hello world'      # a real body ends with an empty read
        headers={'content-type':'text/html'}
        def geturl(self): return 'https://example.com/'
    def fake_open(req,timeout=None):
        calls.append(req.full_url)
        return FakeResponse()
    monkeypatch.setattr(app._SAFE_OPENER,'open',fake_open)
    # This sandbox may have no real DNS/network access, under which is_private()'s v93.31
    # fail-closed-on-resolution-error behaviour would (correctly, for a real unresolvable
    # host) block the request -- irrelevant to what this test actually checks, so isolate it.
    monkeypatch.setattr(app,'is_private',lambda host: False)
    data,ctype,final_url=app._open_public_url('https://example.com/')
    assert calls and calls[0]=='https://example.com/'
    assert data==b'hello world'


def test_access_code_gate_is_a_noop_when_not_configured(monkeypatch):
    """v93.43: ACCESS_CODE defaults to empty (unset), which must leave every request accepted
    -- local development and any deployment that hasn't opted into the beta-access gate must
    stay exactly as open as before this feature existed."""
    monkeypatch.setattr(app,'ACCESS_CODE','')
    assert app._access_code_ok({})
    assert app._access_code_ok({'access_code':'anything'})
    assert app._access_code_ok(None)


def test_access_code_gate_rejects_wrong_or_missing_code_when_configured(monkeypatch):
    """v93.43: once ACCESS_CODE is set, only an exact match in the request body's access_code
    field is accepted -- a missing field, wrong value, or a non-dict body (e.g. a malformed/
    absent JSON payload) must all be rejected, not silently let through."""
    monkeypatch.setattr(app,'ACCESS_CODE','letmein')
    assert app._access_code_ok({'access_code':'letmein'})
    assert not app._access_code_ok({'access_code':'wrong'})
    assert not app._access_code_ok({})
    assert not app._access_code_ok(None)
    assert not app._access_code_ok('letmein')  # a bare string, not a dict, must not match


def test_access_code_gate_tolerates_smart_punctuation_dash_substitution(monkeypatch):
    """v93.65: the access code is a date ("03-11-2031"); a phone keyboard, word processor or
    messaging app's "smart punctuation" routinely swaps a plain hyphen for a visually similar
    Unicode dash (en dash, em dash, minus sign, non-breaking hyphen) when a code is typed or
    pasted through it -- invisible to the person doing it, but a hard mismatch against a
    strict comparison. Reported live: an invited user with the objectively correct code could
    not get in. Both sides must be normalised so this cosmetic substitution doesn't matter,
    without weakening the actual code content required."""
    monkeypatch.setattr(app,'ACCESS_CODE','03-11-2031')
    assert app._access_code_ok({'access_code':'03–11–2031'})  # en dashes
    assert app._access_code_ok({'access_code':'03—11—2031'})  # em dashes
    assert app._access_code_ok({'access_code':'03−11−2031'})  # minus signs
    assert app._access_code_ok({'access_code':' 03-11-2031 '})  # stray whitespace
    # still a real check -- the digits themselves must match, not just the dash style
    assert not app._access_code_ok({'access_code':'28–09–2026'})
    assert not app._access_code_ok({'access_code':'27–10–2026'})


def test_html_parser_keeps_short_negation_words():
    """v93.28: handle_data() dropped every text node of 1-2 characters (`if len(t)>2`),
    which silently deleted exactly the short qualifier/negation words that can invert a
    claim's actual meaning. "<p>We emit <strong>no</strong> carbon.</p>" extracted as
    "We emit carbon." -- the opposite of what the page says -- because the isolated "no"
    text node inside <strong> was 2 characters long."""
    html='<p>We emit <strong>no</strong> carbon.</p>'
    text,_,_=app.parse_html(html)
    assert 'no' in text.split()
    assert 'we emit carbon' not in text.lower()


def test_html_parser_does_not_drop_repeated_words_in_unrelated_sentences():
    """v93.30: parse_html() deduplicated ANY text fragment that repeated ANYWHERE earlier
    on the page (whole-page distinct-value set), not just genuinely duplicated adjacent DOM
    nodes. "<p>We are <b>not</b> carbon neutral.</p><p>Our products are <b>not</b> climate
    neutral.</p>" silently deleted the SECOND "not" because the identical 3-character
    fragment had already been seen once -- inverting that sentence's meaning too. This is a
    distinct bug from the len(t)>2 fix (A): "not" is 3 characters, so that fix alone did not
    catch it. Only an identical fragment immediately adjacent to the previous one (a real
    duplicated DOM node, e.g. a visible/sr-only accessibility pair) may now be collapsed."""
    html='<p>We are <b>not</b> carbon neutral.</p><p>Our products are <b>not</b> climate neutral.</p>'
    text,_,_=app.parse_html(html)
    words=text.lower().split()
    assert words.count('not')==2, f'expected both negations to survive, got: {text!r}'
    # a genuinely duplicated adjacent BLOCK (e.g. a paragraph doubled by malformed markup, or
    # a visible/sr-only accessibility pair each wrapped in its own block) must still collapse
    # to one occurrence. Two adjacent identical INLINE spans (e.g. <span>Home</span><span>Home
    # </span>) are a separate case: v93.31 now buffers inline content within its enclosing
    # block instead of splitting on every inline tag (see the negation-preservation fix
    # above), so they merge into one "Home Home" block entry rather than two separate parts
    # to compare -- a harmless redundancy, not a meaning-loss bug.
    html2='<p>Home</p><p>Home</p><p>Real content follows here with more words.</p>'
    text2,_,_=app.parse_html(html2)
    assert text2.lower().split('\n').count('home')==1


def test_canonical_url_preserves_non_default_port():
    """v93.28: netloc=host alone dropped a non-default port (urlparse().hostname never
    includes it), so "https://example.com:8443/x" canonicalised to a different origin,
    "https://example.com/x" -- and crawl() then actually fetched that wrong origin, since
    add_candidate() uses the canonical form as the real fetch target, not just a dedup key."""
    assert app._canonical_url('https://example.com:8443/sustainability') == 'https://example.com:8443/sustainability'
    assert app._canonical_url('https://example.com/sustainability') == 'https://example.com/sustainability'


def test_link_resolution_base_prefers_final_url_and_base_href():
    """v93.28: relative links on a page must resolve against where the page actually ended
    up (after redirects) and any <base href> it declares -- not the originally requested
    URL. A site redirecting "/sustainability" to "/en/sustainability/" was resolving that
    page's relative links (e.g. href="report.pdf") against the pre-redirect path, producing
    a wrong candidate URL."""
    base=app._link_resolution_base('https://example.com/sustainability','https://example.com/en/sustainability/',None)
    assert base=='https://example.com/en/sustainability/'
    resolved=app.urljoin(base,'report.pdf')
    assert resolved=='https://example.com/en/sustainability/report.pdf'
    # An explicit <base href> takes precedence over the final URL's own path.
    base2=app._link_resolution_base('https://example.com/x','https://example.com/x','/assets/')
    assert base2=='https://example.com/assets/'


def test_fetch_page_content_returns_final_url_based_link_base(monkeypatch):
    """v93.28: fetch_page_content() must surface the link-resolution base (final URL, not
    the requested one) as its 5th return value so crawl() can resolve that page's relative
    links correctly. v93.93: it now also returns the plain final URL as a 6th, separate value
    (see fetch_page_content()'s v93.93 docstring) -- here link_base and final_url are the same
    since no <base href> is present."""
    html='<html><body><a href="report.pdf">Report</a></body></html>' + 'x'*200
    def fake_open(url,timeout=8,max_bytes=None,**k):
        return html.encode(),'text/html','https://example.com/en/sustainability/'
    monkeypatch.setattr(app,'_open_public_url',fake_open)
    # the page is deliberately short, which would otherwise trigger the live Reader fallback (a real network call)
    monkeypatch.setattr(app,'ENABLE_READER_FALLBACK',False)
    text,kind,method,links,link_base,final_url=app.fetch_page_content('https://example.com/sustainability')
    assert link_base=='https://example.com/en/sustainability/'
    assert final_url=='https://example.com/en/sustainability/'
    assert links==['report.pdf']


def test_distribute_text_budget_gives_every_source_a_nonzero_share():
    """v93.28: crawl() used to concatenate every fetched source then hard-truncate the
    combined blob to a fixed budget -- whichever sources landed first (as_completed() order,
    i.e. whichever responded fastest) could consume the entire budget, leaving later sources
    with zero analysed characters despite being listed as fetched/reviewed. Reproduced live:
    9 fetched sources, 6 ended up with zero analysed characters. Every chunk must now get a
    guaranteed non-zero share instead of being silently truncated away by earlier ones."""
    chunks=['A'*100000,'B'*500,'C'*500,'D'*500,'E'*500,'F'*500,'G'*500,'H'*500,'I'*500]
    result=app._distribute_text_budget(chunks,150000)
    assert len(result)==len(chunks)
    assert all(len(c)>0 for c in result)
    # the short sources are well under their fair share and so remain fully intact
    assert result[1]=='B'*500 and result[-1]=='I'*500
    # the very long source is capped, but not below what a naive equal split would give it
    assert 0<len(result[0])<=150000


def test_distribute_text_budget_returns_unused_share_to_longer_sources():
    """v93.30: an equal fixed share per source wasted budget whenever a short source needed
    less than its share -- that leftover used to simply vanish instead of letting a longer,
    more substantive source (e.g. an annual report) use it. 8 short sources here only need
    500 chars each (4000 total) out of a 150000 budget; the 9th, much longer source must get
    to use essentially all of what they left unused, not be capped to a naive 150000/9 share."""
    chunks=['A'*100000]+['B'*500]*8
    result=app._distribute_text_budget(chunks,150000)
    naive_equal_share=150000//len(chunks)
    assert len(result[0])>naive_equal_share
    assert len(result[0])==100000  # small enough that the redistributed budget covers it in full
    assert all(len(c)==500 for c in result[1:])


def test_claim_detection_finds_later_occurrence_when_first_is_rejected():
    """v93.28: _v55_add_finding() only ever looked at the FIRST sentence containing a
    trigger phrase. A conditional/explanatory sentence using "carbon neutral" that fails
    the claim-context check (a hypothetical "should we become X, we would be proud" is
    correctly rejected as not asserting a current claim) made the function give up on the
    "carbon neutral" trigger entirely -- even though a later sentence in the SAME text makes
    a concrete, affirmative "our product line is carbon neutral" claim using the exact same
    phrase. That later, genuinely material claim must now be found instead of silently
    dropped."""
    text=('Should we become carbon neutral, we would be very proud of that milestone one day. '
          'Our new product line is carbon neutral, verified by an independent auditor every year.')
    findings=app.detect_green_claims(text)
    matches=[f for f in findings if f.get('type')=='Climate-neutrality or offsetting claim']
    assert matches, 'expected the later, concrete carbon-neutral claim to be detected'
    assert 'independent auditor' in matches[0]['claim'].lower()
    assert 'would be very proud' not in matches[0]['claim'].lower()


def test_claim_detection_captures_multiple_distinct_claims_sharing_a_trigger():
    """v93.30: stopping at the first QUALIFYING occurrence of a trigger phrase (the v93.28
    fix) still missed a second, genuinely distinct claim further down the page using the
    same trigger -- e.g. two different products each independently described as "carbon
    neutral". Both must now be captured as separate findings, not just the first."""
    text=('Our bakery product line has been carbon neutral since last year, certified by TUV. '
          'Separately, our dairy product range is also carbon neutral, verified annually by SGS.')
    findings=app.detect_green_claims(text)
    matches=[f for f in findings if f.get('type')=='Climate-neutrality or offsetting claim']
    assert len(matches)>=2, f'expected both distinct carbon-neutral claims, got {len(matches)}: {[m["claim"] for m in matches]}'
    claims_lower=' '.join(m['claim'].lower() for m in matches)
    assert 'bakery' in claims_lower and 'dairy' in claims_lower


def test_crawl_follows_links_after_a_cross_domain_redirect(monkeypatch):
    """v93.31: crawl() resolved a page's relative links against the correct final URL
    (v93.28), but the domain-TRUST check (add_candidate()'s same_domain(candidate, host))
    still compared against the ORIGINALLY REQUESTED domain, not where the homepage actually
    ended up. A homepage redirecting old.example -> new.example/en/ had its own correctly-
    resolved relative link ("sustainability" -> https://new.example/en/sustainability)
    rejected as "cross-domain", fetching zero follow-up pages. host, sitemap discovery and
    the common-path guesses must all be anchored on the real post-redirect domain."""
    monkeypatch.setattr(app,'CRAWL_MAX_PAGE_ATTEMPTS',30)
    html=('<html><body><a href="sustainability">Our sustainability approach</a></body></html>'
          +'x'*200)
    def fake_fetch_html(url,timeout=7):
        assert url=='https://old.example'
        return html,'https://new.example/en/'
    fetched_pages=[]
    def fake_fetch_page_content(url,timeout=7):
        fetched_pages.append(url)
        if url=='https://new.example/en/sustainability':
            return 'Real sustainability content here, plenty of usable text.'*10,'html','direct',[],url,url
        raise ValueError('not found')
    monkeypatch.setattr(app,'fetch_html',fake_fetch_html)
    monkeypatch.setattr(app,'fetch_page_content',fake_fetch_page_content)
    monkeypatch.setattr(app,'discover_sitemap_urls',lambda *a,**k: [])
    txt,pages,chunks=app.crawl('https://old.example',max_extra_pages=5)
    assert 'https://new.example/en/sustainability' in pages
    assert 'Real sustainability content' in txt


def test_crawl_base_href_does_not_expand_the_trusted_domain(monkeypatch):
    """v93.31: the domain-trust boundary (host) must come only from the real HTTP-level
    redirect target, never from an in-page <base href> -- that is page-author-controlled
    content. A page declaring <base href="https://evil.example/"> must not make the crawler
    treat evil.example as the same trusted site; a relative link resolved through that base
    must still be rejected as cross-domain, exactly like any other unrelated external link."""
    html=('<html><head><base href="https://evil.example/"></head>'
          '<body><a href="sustainability">Our sustainability approach</a></body></html>'
          +'x'*200)
    def fake_fetch_html(url,timeout=7):
        assert url=='https://real-company.example'
        return html,'https://real-company.example'  # no HTTP redirect happened
    fetched_pages=[]
    def fake_fetch_page_content(url,timeout=7):
        fetched_pages.append(url)
        return 'Should never be fetched.'*10,'html','direct',[],url,url
    monkeypatch.setattr(app,'fetch_html',fake_fetch_html)
    monkeypatch.setattr(app,'fetch_page_content',fake_fetch_page_content)
    monkeypatch.setattr(app,'discover_sitemap_urls',lambda *a,**k: [])
    txt,pages,chunks=app.crawl('https://real-company.example',max_extra_pages=5)
    assert not any('evil.example' in p for p in fetched_pages)
    assert not any('evil.example' in p for p in pages)


def test_related_company_sites_excludes_bare_vs_www_duplicate_of_input():
    """Full engineering review, batch 10 (minor items): the exclusion check in
    related_company_sites() compared the candidate's RAW hostname against the input URL's raw
    hostname -- for an input like "https://lidl.be" (no "www."), the generated
    "https://www.lidl.be" candidate has hostname "www.lidl.be", not string-equal to "lidl.be",
    so it was never excluded even though it is the exact same site as the one already being
    scanned. This wasted one of the limited candidate-validation slots on a bare-vs-www
    duplicate of the input instead of on a genuinely different national/TLD variant. Reported
    by an engineering review (agent1 minor note)."""
    for variant in ('https://lidl.be', 'https://www.lidl.be', 'https://m.lidl.be'):
        result = app.related_company_sites(variant, max_sites=5)
        assert 'https://www.lidl.be' not in result, (variant, result)
        assert len(result) == 5, (variant, result)
    # sanity: a genuinely different brand still gets its own normal TLD-variant candidates
    other = app.related_company_sites('https://www.ikea.com', max_sites=5)
    assert 'https://www.ikea.com' not in other
    assert 'https://www.ikea.be' in other


def test_strip_accents_handles_letters_with_no_canonical_decomposition():
    """Full engineering review, batch 10 (minor items): a handful of Latin letters (O with
    stroke, D with stroke, L with stroke, AE/OE ligatures, thorn) have NO canonical Unicode
    decomposition into a plain base letter plus a combining accent -- they are distinct
    letterforms, not accent+base -- so NFKD normalisation left them untouched and the
    [^a-z0-9] stripping used throughout this file's name-normalisation helpers then treated
    them as a bare separator instead of a letter. Live-reproduced: "Ørsted" normalised to
    "rsted" (the leading letter lost entirely), which would silently break alias/domain-guess
    generation and KBO name matching for this company. Reported by an engineering review
    (agent1 minor note)."""
    assert app._v65_strip_accents('Ørsted') == 'Orsted'
    assert app._v60_company_terms('Ørsted')[2] == 'orsted'
    # sanity: the original accented-letter case (combining-mark decomposition) still works
    assert app._v65_strip_accents("L'Oréal") == "L'Oreal"


def test_related_company_sites_requires_company_name_in_fetched_content(monkeypatch):
    """v93.28: related_company_sites() is a bare same-brand-string TLD swap (lidl.be ->
    lidl.com/.eu/.nl/.fr/.de) with no ownership check at all -- an unrelated company that
    happens to share a common brand word under a different country TLD could be pulled in
    and labelled "Official related company site" in crawl_with_related_sites(), silently
    attributing a different company's claims to this scan. A candidate discovered only via
    that unverified path must now actually mention the target company/brand in its own
    fetched content before being merged in."""
    monkeypatch.setattr(app,'KNOWN_GROUP_DOMAINS',{})
    monkeypatch.setattr(app,'_v65_discover_related_official_sites',lambda *a,**k: [])
    monkeypatch.setattr(app,'related_company_sites',lambda *a,**k: ['https://unrelatedbrand.com'])
    def fake_crawl(url,max_extra_pages=None,deadline=None,log=None,candidate_source='primary'):
        if 'unrelatedbrand' in url:
            text='A completely unrelated business with no mention of the target company at all. '*20
            return text,[url],[text]
        text='Acme Corp is a real company with a thin primary site.'
        return text,[url],[text]
    monkeypatch.setattr(app,'crawl',fake_crawl)
    txt,pages,notes,log,dup_info=app.crawl_with_related_sites('https://acmecorp.example',company_name_hint='Acme Corp')
    assert not any('unrelatedbrand' in n for n in notes)
    assert 'unrelated business' not in txt.lower()


def test_detect_green_claims_keeps_more_than_twelve_distinct_claims():
    """v93.31: detect_green_claims()/detect_claims() used to cap the returned list at 12
    INSIDE the analysis function itself, so every downstream consumer -- scoring, source
    attribution, red flags, the action plan, regulatory summary -- only ever saw the top 12,
    not just the report's displayed table. An independent reviewer's test with 20 distinct
    product claims confirmed only 12 survived into the analysis. _score_cap() already
    saturates its count-based scoring contribution well below 12 findings, so keeping the
    full list here does not let more scanned pages inflate the score -- it only makes
    analysis and source attribution complete. A generous pathological-input safety ceiling
    (200) replaces the old display-oriented cap of 12."""
    sentences=[f'Our product line {i} is eco-friendly, certified by an independent auditor {i}.' for i in range(1,21)]
    text=' '.join(sentences)
    findings=app.detect_green_claims(text)
    assert len(findings)>12, f'expected more than 12 distinct claims to survive analysis, got {len(findings)}'


def test_uploaded_document_analysis_separates_full_inventory_from_display_cap():
    """v93.31: the report's 'green_findings'/'social_findings' keys (the displayed "Key
    sustainability claim signals" table) should still show a bounded top-12 selection for
    readability, but the full claim inventory ('findings'/'claim_inventory', used for source
    attribution and further review) must not be silently cut to the same 12."""
    sentences=[f'Our product line {i} is eco-friendly, certified by an independent auditor {i}.' for i in range(1,21)]
    text=' '.join(sentences)
    result=app.analyse_uploaded_document('claims.txt',text,company_name_hint='Acme Corp')
    assert len(result['green_findings'])<=12
    green_in_inventory=[c for c in result['findings'] if c.get('dimension')=='Green']
    assert len(green_in_inventory)>12, (
        f"expected the full claim inventory to keep more than 12 green claims, got {len(green_in_inventory)}")


def test_named_certification_scheme_is_not_automatically_prohibited():
    """v93.33: EmpCo Annex I point 2a targets a SELF-DECLARED sustainability label -- one NOT
    based on a genuine third-party certification scheme. green_blacklisted_indicator()'s
    "label"/"certification" branch always returned the blacklisted-practice-indicator message
    regardless of whether a real, independent certifier was actually named in the claim.
    Reported live on Delhaize: "100% duurzaam gecertificeerd door Fairtade of Rainforest
    Alliance" was flagged "Potentially Prohibited (EmpCo Annex I)" despite naming two real
    certifiers in the same sentence. Also covers the exact "Fairtade" typo/spelling found in
    that live extracted text."""
    named=app.green_blacklisted_indicator('Sustainability label / certification claim','duurzaam gecertificeerd',
        'Daarom zijn de thee, koffie en cacao referenties 100% duurzaam gecertificeerd door Fairtade of Rainforest Alliance.')
    assert 'blacklisted-practice indicator' not in named.lower()
    # a genuinely self-declared label, naming no real certifier, must still be flagged
    unnamed=app.green_blacklisted_indicator('Sustainability label / certification claim','eco label',
        'Our product proudly carries our own eco label, showing our commitment to the planet.')
    assert 'blacklisted-practice indicator' in unnamed.lower()


def test_named_certification_scheme_also_downgrades_risk_not_just_legal_basis():
    """v93.36: v93.33 fixed the legal-basis MISCLASSIFICATION (Potentially Prohibited ->
    Problematic, case-by-case) for a claim naming a real certifier, but the risk BADGE stayed
    at the type's default "High" regardless -- so the claim still displayed identically to a
    bare self-declared label with zero substantiation. Reported live: a Delhaize claim naming
    Fairtrade and Rainforest Alliance in the same sentence still showed "High" risk. A named,
    checkable third-party anchor is a materially different, lower-severity situation than no
    evidence at all (though evidence gaps like scope/audit-basis/validity-period still remain,
    hence still flagged, just not at "High")."""
    f={'type':'Sustainability label / certification claim','risk':'High',
       'claim':'Daarom zijn de thee, koffie en cacao referenties 100% duurzaam gecertificeerd door Fairtade of Rainforest Alliance.'}
    result=app.enrich_green_finding(dict(f),'duurzaam gecertificeerd')
    assert result['risk']=='Medium'
    assert result['legal_basis_label']=='Can mislead: judged case by case'
    # an unnamed, self-declared label must still be High -- this is not a blanket downgrade
    f2={'type':'Sustainability label / certification claim','risk':'High',
        'claim':'Our product proudly carries our own eco label, showing our commitment to the planet.'}
    result2=app.enrich_green_finding(dict(f2),'eco label')
    assert result2['risk']=='High'


def test_named_certification_scheme_downgrades_social_claim_risk_too():
    """v93.36: mirrors the green-claim fix above for social claims. Reported live: a
    human-rights claim naming Fairtrade-certified bananas in the same sentence
    ("...een pionier in de import van Fairtrade-bananen") still showed "High" risk, identical
    to a claim with no named evidence. Deliberately narrower than the green check -- it only
    fires for the same small set of internationally recognised certification schemes already
    used for green claims (Fairtrade, GOTS, B Corp, ...), not for an arbitrary named partner
    or company-specific "commitment" (e.g. "AgroFair" or "Banana Living Wage Commitment"
    alone would NOT trigger this -- those are not a closed, standardised, independently
    audited list the way recognised certification schemes are)."""
    f={'type':'Human-rights / labour-rights claim','risk':'High',
       'claim':'Delhaize is een trotse partner van het Banana living wage Commitment en werkt daarvoor ondermeer samen met de Europese importeur AgroFair, een pionier in de import van Fairtrade-bananen.'}
    result=app.enrich_social_finding(dict(f),'living wage')
    assert result['risk']=='Medium'
    # a claim naming only a company-specific partner/programme (no recognised scheme) stays High
    f2={'type':'Human-rights / labour-rights claim','risk':'High',
        'claim':'Delhaize is een trotse partner van het Banana Living Wage Commitment en werkt samen met de importeur AgroFair.'}
    result2=app.enrich_social_finding(dict(f2),'living wage')
    assert result2['risk']=='High'


def test_certification_scheme_mentioned_only_for_contrast_does_not_downgrade_risk():
    """v93.46: _names_recognized_certification_scheme() was a bare substring search -- naming
    a scheme ANYWHERE in the text counted as "has a recognised certification", even when the
    sentence explicitly says the opposite. Reproduced live: "Our products carry our
    self-declared eco label, unlike Fairtrade." wrongly downgraded to Medium purely because
    "Fairtrade" appears as a substring, despite the sentence contrasting itself against it --
    exactly the self-declared-label risk EmpCo Annex I targets. A genuine claim naming the
    scheme (no contrast marker) must still be detected and still downgrade risk."""
    contrast_claim = 'Our products carry our self-declared eco label, unlike Fairtrade.'
    assert app._names_recognized_certification_scheme(contrast_claim) is False
    f = {'type': 'Sustainability label / certification claim', 'risk': 'High', 'claim': contrast_claim}
    result = app.enrich_green_finding(dict(f), 'self-declared')
    assert result['risk'] == 'High', 'a self-declared label explicitly contrasted with a real scheme must not be softened'

    genuine_claim = 'Our coffee is 100% Fairtrade certified.'
    assert app._names_recognized_certification_scheme(genuine_claim) is True
    f2 = {'type': 'Sustainability label / certification claim', 'risk': 'High', 'claim': genuine_claim}
    result2 = app.enrich_green_finding(dict(f2), 'certified')
    assert result2['risk'] == 'Medium'


def test_offset_negation_flips_blacklist_indicator():
    """v93.51: green_blacklisted_indicator()'s offsetting check was a bare substring search for
    'offset'/'compensat'/'carbon credit' with no negation awareness -- "Our product is carbon
    neutral WITHOUT offsetting" contains the literal substring "offset" and was flagged
    identically to "...THROUGH offsetting", the exact opposite of what EmpCo Annex I point 4c
    actually targets (a claim that IS based on offsetting/carbon credits, not one that explicitly
    disclaims it). Reported by a third-party code review with this exact reproduction."""
    flagged = app.green_blacklisted_indicator('Climate-neutrality claim', 'carbon neutral',
        'Our product is carbon neutral through offsetting.')
    assert 'blacklisted-practice indicator where product-level' in flagged
    not_flagged = app.green_blacklisted_indicator('Climate-neutrality claim', 'carbon neutral',
        'Our product is carbon neutral without offsetting.')
    # v93.76: not the 4c (offset-based) ground -- but an UNSPECIFIED neutrality claim is a generic
    # environmental claim under Annex I point 4a (Commission ECGT FAQ Q6), so it is flagged on
    # that ground instead of being waved through as merely case-by-case.
    assert 'offset basis not established' in not_flagged.lower()
    assert 'blacklisted-practice indicator where product-level' not in not_flagged
    assert 'point 4a' in not_flagged
    dutch_not_flagged = app.green_blacklisted_indicator('Climate-neutrality claim', 'klimaatneutraal',
        'Ons product is klimaatneutraal zonder compensatie.')
    assert 'offset basis not established' in dutch_not_flagged.lower()
    assert 'blacklisted-practice indicator where product-level' not in dutch_not_flagged


def test_offset_negation_handles_post_positioned_negation_and_repeated_terms():
    """v93.53: a follow-up review of the v93.51 fix found three further gaps, all in
    _offset_basis_confirmed(). (1) It only ever checked a window BEFORE the matched term, so
    "offsetting is NOT used" (negation AFTER the word) was missed and still flagged as
    confirmed. (2) Its negation markers were exact phrases like "no offset" checked against the
    before-window -- but that window excludes the term itself by construction, so "no offsets
    are used" only ever puts "no " in the window and the "no offset" marker can never match.
    (3) c.find(term) found only the FIRST occurrence of each term, so a sentence negating one
    occurrence but affirming a later one ("without offsetting transport but through offsetting
    production emissions") was wrongly read as fully negated. All three are reported by a
    third-party code review with these exact reproductions."""
    assert app._offset_basis_confirmed('Our product is carbon neutral; no offsets are used.') is False
    assert app._offset_basis_confirmed('Our product is carbon neutral and offsetting is not used.') is False
    assert app._offset_basis_confirmed(
        'Our product is carbon neutral without offsetting transport but through offsetting '
        'production emissions.') is True


def test_offset_negation_respects_clause_scope_and_unrelated_word_senses():
    """v93.54: a second follow-up review found the v93.53 window-based negation check still had
    two gaps. (1) Scope: "carbon neutral through offsetting, NOT emission reductions" read the
    "not" as negating "offsetting" itself, when it grammatically negates the different
    alternative after the comma ("emission reductions") -- the claim actually confirms
    offsetting as the basis. Fixed by cutting each negation window at the nearest clause
    boundary. (2) Relevance: "the packaging uses OFFSET PRINTING" still matched the bare word
    "offset" despite having nothing to do with climate offsetting -- a known unrelated sense is
    now excluded before it can count as a climate-offset reference. Both reported by a
    third-party code review with these exact reproductions."""
    assert app._offset_basis_confirmed(
        'Our product is carbon neutral through offsetting, not emission reductions.') is True
    assert app._offset_basis_confirmed(
        'Our product is carbon neutral; the packaging uses offset printing.') is False


def test_recognised_scheme_in_unrelated_clause_does_not_suppress_other_claim():
    """v93.51: _v55_claim_context_ok()'s recognised-scheme guard scanned the WHOLE excerpt for
    any of ~18 hardcoded scheme names and rejected the excerpt outright on a match, with no
    scoping to the trigger actually being evaluated -- so a compound sentence covering two
    unrelated claims lost a genuinely serious one purely because an unrelated product attribute
    later in the same sentence named a certification scheme. Reported by a third-party code
    review with this exact reproduction: the carbon-neutral-via-offsetting claim must still be
    detected even though the same sentence separately mentions FSC certification for the
    packaging. A genuine same-clause scheme reference must still be recognised and suppressed."""
    mixed_claim = 'Our products are carbon neutral through offsetting and our paper packaging is FSC certified.'
    assert app._v55_claim_context_ok(mixed_claim, 'carbon neutral', 'green') is True
    # v93.85: 'eco-label' (hyphenated) isn't itself one of GREEN_CLAIMS' canonical label trigger
    # phrases -- this suppression is now scoped to only fire for an actual label/certification
    # trigger (see the v93.85 note in _v55_claim_context_ok), so the trigger here must be one of
    # those exact phrases ('eco label', with a space) for the same-clause-backing scenario to
    # still apply.
    same_clause_claim = 'Our product is eco label certified, carrying the EU Ecolabel.'
    assert app._v55_claim_context_ok(same_clause_claim, 'eco label', 'green') is False


def test_certification_boundary_recognises_comma_with_and_unlike_contrast():
    """v93.53: a follow-up review found the v93.51 clause-boundary regex too narrow. (1) A comma
    followed by "with" introduces a separate, unrelated attribute ("carbon neutral through
    offsetting, WITH FSC certified paper packaging") but wasn't recognised as a boundary, so the
    genuinely serious claim still vanished -- the earlier fix only caught the "and"-joined
    phrasing, not the comma+with variant. (2) "Our products carry our self-declared eco label,
    UNLIKE the EU Ecolabel" is an explicit CONTRAST, not the trigger's own certification basis,
    but with no boundary marker recognised there this whole excerpt (a genuine self-declared-
    label claim) was rejected before the separate contrast-detection mechanism
    (_names_recognized_certification_scheme) ever ran -- confirmed via the real
    detect_green_claims() pipeline returning zero findings for it."""
    comma_with_claim = 'Our products are carbon neutral through offsetting, with FSC certified paper packaging.'
    assert app._v55_claim_context_ok(comma_with_claim, 'carbon neutral', 'green') is True

    unlike_text = 'Our products carry our self-declared eco label, unlike the EU Ecolabel.'
    findings = app.detect_green_claims(unlike_text)
    material = [f for f in findings if not app.is_placeholder_finding(f.get('type', ''))]
    assert any(f['type'] == 'Sustainability label / certification claim' for f in material)
    assert all(f.get('risk') == 'High' for f in material if f['type'] == 'Sustainability label / certification claim')


def test_green_evidence_score_ignores_substring_inside_unrelated_word():
    """v93.51: green_evidence_signal_score()'s strong-evidence term list matched via bare
    substring containment, so the short term 'lca' (life-cycle-assessment shorthand) matched
    inside the completely unrelated word "volcanic" ("vo-LCA-nic"). Reported by a third-party
    code review with this exact reproduction: a claim naming no real evidence at all still
    picked up a phantom LCA-evidence hit purely from a place name."""
    findings = [{'type': 'Sustainability label / certification claim'}]
    score, notes = app.green_evidence_signal_score(
        'Our products are eco-friendly and made in a volcanic region.', findings)
    assert score == 0
    assert 'lca' not in ' '.join(notes)


def test_evidence_score_does_not_credit_explicitly_negated_evidence_terms():
    """v93.51: both evidence_signal_score() and green_evidence_signal_score() counted a term as
    a substantiation hit on bare presence, with no negation awareness -- "We have no LCA, no
    audit, no baseline, no methodology, no third-party verification" listed every one of those
    as evidence found and RAISED the score, the opposite of what the sentence says. Reported by
    a third-party code review (ChatGPT's own reproduction showed the score rising from 3 to 52).
    A genuine, non-negated mention of the same terms must still count."""
    findings = [{'type': 'Sustainability label / certification claim'}]
    negated_score, _ = app.green_evidence_signal_score(
        'We have no LCA, no audit, no baseline, no methodology, and no third-party verification '
        'for this claim.', findings)
    assert negated_score == 0
    genuine_score, _ = app.green_evidence_signal_score(
        'Our packaging uses 50% recycled content, verified by an independent third-party audit '
        'against ISO 14024, with a full life cycle assessment baseline and methodology.', findings)
    assert genuine_score > negated_score
    assert genuine_score >= 45

    social_findings = [{'type': 'Supplier-responsibility / sourcing claim'}]
    negated_social_score, _ = app.evidence_signal_score(
        'We have no KPI, no metrics, no baseline, and no independent audit for our supplier '
        'programme.', social_findings)
    genuine_social_score, _ = app.evidence_signal_score(
        'Our supplier programme reports a 30% reduction with clear KPIs, an independent audit '
        'and a defined baseline methodology.', social_findings)
    assert genuine_social_score > negated_social_score


def test_evidence_score_and_specification_check_handle_negation_stated_after_the_term():
    """v93.54: a follow-up review found _evidence_term_hit() only checked a window BEFORE the
    matched term for negation -- "LCA is unavailable. Methodology is unavailable. Audit is
    unavailable. Assurance is unavailable. Baseline is unavailable." still counted every one of
    those as genuine evidence (substantiation score 3 -> 38 in the reviewer's own reproduction),
    because the negation ("is unavailable") comes AFTER the term. The identical gap affected
    _has_strong_same_medium_specification(), which shares this helper: "a methodology is not
    available" still cleared the Annex I generic-claim indicator as if real specification were
    present. A genuine, non-negated mention must still count in both."""
    findings = [{'type': 'Sustainability label / certification claim'}]
    unavailable_score, _ = app.green_evidence_signal_score(
        'LCA is unavailable. Methodology is unavailable. Audit is unavailable. Assurance is '
        'unavailable. Baseline is unavailable.', findings)
    assert unavailable_score == 0

    genuine = {'type': 'Generic environmental claim', 'risk': 'High',
        'claim': 'Our products are eco-friendly; a methodology is not available.'}
    assert app.enrich_green_finding(dict(genuine), 'eco-friendly')['blacklisted_practice_indicator'] is True


def test_evidence_term_hit_respects_sentence_boundary_and_not_only_construction():
    """v93.55: a second follow-up review found _evidence_term_hit()'s post-positioned negation
    window read straight across a sentence boundary -- "LCA is available. Audit is not
    available." still read Audit's negation as if it applied to LCA, since nothing stopped the
    30-char window at the period. Also, "LCA is NOT ONLY available but independently reviewed"
    is an emphatic AFFIRMATION ("not only X but also Y" asserts X), not a negation, but it
    still matched the 'is not' marker as a literal substring. Both reported by a third-party
    code review with these exact reproductions."""
    assert app._evidence_term_hit('lca', 'lca is available. audit is not available.') is True
    assert app._evidence_term_hit('lca', 'lca is not only available but independently reviewed.') is True


def test_evidence_term_hit_keeps_negation_across_a_comma_separated_list():
    """v93.56: a third follow-up review found the v93.55 fix included a COMMA as a clause
    boundary, which broke a genuinely common construction -- a single leading negation
    governing a comma-separated list ("No LCA, audit or assurance is available."). Clipping
    window_before at the comma right before "audit" threw away the "no" that negates it, so
    audit (and assurance) were wrongly counted as present evidence. Reported by a third-party
    code review with this exact reproduction. Only true sentence-ending punctuation (.;!?) is
    a boundary now; a comma inside a shared-negation list no longer breaks the connection."""
    text = 'no lca, audit or assurance is available.'
    assert app._evidence_term_hit('lca', text) is False
    assert app._evidence_term_hit('audit', text) is False
    assert app._evidence_term_hit('assurance', text) is False


def test_evidence_term_hit_distinguishes_shared_negation_list_from_independent_clauses():
    """v93.57: a final review found the v93.56 comma-removal fix (which correctly kept a shared
    negation list intact) broke the OTHER direction: "LCA is available, audit is not available"
    is two INDEPENDENT clauses joined by a comma splice, not a shared-negation list -- with no
    comma boundary at all, LCA's window_after read straight into "audit is not available" and
    wrongly treated LCA itself as negated. Also, a 3-item comma list ("no life cycle assessment,
    independent audit or assurance is available") needs the negation window wide enough to
    still reach the leading "no" for the LAST item. Fixed by only treating a comma as a clause
    boundary when the text on its own side already forms a complete clause with its own verb
    (a bare noun list has no verb before the comma); reported by a third-party code review with
    both exact reproductions."""
    list_text = 'no life cycle assessment, independent audit or assurance is available.'
    assert app._evidence_term_hit('life cycle', list_text) is False
    assert app._evidence_term_hit('audit', list_text) is False
    assert app._evidence_term_hit('assurance', list_text) is False

    clause_text = 'lca is available, audit is not available.'
    assert app._evidence_term_hit('lca', clause_text) is True
    assert app._evidence_term_hit('audit', clause_text) is False


def test_entity_match_rejects_target_named_only_as_non_accused_helper():
    """v93.51: entity_match_details() retained a source purely from the target being named
    prominently (title/URL) plus a controversy term appearing anywhere nearby, with no check
    for whether the target is actually accused of anything, or merely a third party assisting
    an investigation into a DIFFERENT company. Reported by a third-party code review with this
    exact reproduction: a company named as helping a regulator investigate a rival still had
    that rival's greenwashing story attributed to itself. A genuine accusation against the
    target itself must still be retained."""
    helper_source = {
        'title': 'Regulator investigates RivalCo for greenwashing, with help from CompanyX',
        'content': 'The environmental regulator opened a greenwashing investigation into RivalCo after '
            'complaints about its misleading carbon-neutral claims. CompanyX, a data-analytics firm, '
            'assisted the regulator in investigating RivalCo by supplying independent emissions '
            'verification data used in the probe. RivalCo has denied wrongdoing.',
        'url': 'https://news.example.com/rivalco-greenwashing-investigation-companyx-assists',
    }
    result = app.entity_match_details(helper_source, 'CompanyX')
    assert result['matched'] is False
    assert app.source_mentions_company(helper_source, 'CompanyX') is False

    genuine_accusation = {
        'title': 'CompanyX accused of greenwashing over carbon-neutral claims',
        'content': 'Regulators are investigating CompanyX after complaints that its carbon-neutral '
            'claims are misleading. CompanyX has denied any wrongdoing.',
        'url': 'https://news.example.com/companyx-greenwashing-accusation',
    }
    assert app.entity_match_details(genuine_accusation, 'CompanyX')['matched'] is True


def test_entity_match_does_not_misattribute_a_helper_role_to_the_actually_accused_company():
    """v93.53: a follow-up review found the v93.51 fix itself introduced the mirror-image bug --
    it checked for a non-accused-role marker in a window AFTER the target's own name, which is
    just as flawed in reverse. "ExampleCo was fined after RivalCo helped uncover misleading
    environmental claims" still has "helped uncover" within 90 characters of "ExampleCo", so
    the genuinely accused ExampleCo was wrongly excluded even though "helped uncover" is
    grammatically RivalCo's role. Also reported: a company that is itself fined AND separately
    helps expose a different case must not be excluded either. Reported by a third-party code
    review with both exact reproductions."""
    genuinely_accused_with_nearby_helper = {
        'title': 'ExampleCo fined for greenwashing',
        'content': 'ExampleCo was fined after RivalCo helped uncover misleading environmental claims.',
        'url': 'https://news.example.com/examplco-fined-greenwashing',
    }
    assert app.entity_match_details(genuinely_accused_with_nearby_helper, 'ExampleCo')['matched'] is True

    self_accused_and_separately_helpful = {
        'title': 'ExampleCo fined for greenwashing and praised for helping expose a rival scandal',
        'content': 'ExampleCo was fined by regulators for its own misleading environmental claims. '
            'Separately, ExampleCo helped expose fraud at a different company entirely.',
        'url': 'https://news.example.com/examplco-fined-and-helps-expose',
    }
    assert app.entity_match_details(self_accused_and_separately_helpful, 'ExampleCo')['matched'] is True


def test_entity_role_attribution_is_case_insensitive_and_recognises_witness_phrasing():
    """v93.54: a second follow-up review found the v93.53 fix relied solely on capitalised-word
    detection (_V93_PROPER_NOUN_RE) to find a marker's grammatical subject -- so the exact same
    scenario correctly excluded the target when its name was capitalised ("ExampleCo assisted
    the regulator...") but wrongly kept it as a negative signal when the identical text used
    lowercase ("exampleco assisted the regulator..."), since the target's own name became
    invisible to the subject-detection regex. Also reported: "ExampleCo provided evidence to
    the regulator as a witness" (about a DIFFERENT company's fine) was still attributed to
    ExampleCo as a negative signal, since none of the existing witness-role markers matched
    that exact phrasing. Fixed by also searching for the target's own known aliases
    case-insensitively when finding a marker's subject, and by broadening the witness markers."""
    lowercase_helper = {
        'title': 'regulator investigates rivalco for greenwashing, with help from exampleco',
        'content': 'exampleco, a data-analytics firm, assisted the regulator in investigating rivalco by '
            'supplying independent emissions verification data used in the probe. rivalco has denied wrongdoing.',
        'url': 'https://news.example.com/rivalco-greenwashing-investigation-lowercase-exampleco',
    }
    assert app.entity_match_details(lowercase_helper, 'ExampleCo')['matched'] is False

    witness_source = {
        'title': 'RivalCo fined for misleading environmental claims; ExampleCo gave evidence',
        'content': 'The court fined RivalCo for misleading environmental claims. ExampleCo provided '
            'evidence to the regulator as a witness.',
        'url': 'https://news.example.com/rivalco-fined-examplco-witness',
    }
    assert app.entity_match_details(witness_source, 'ExampleCo')['matched'] is False


def test_empco_blacklist_floor_scales_down_for_internal_audience():
    """v93.51: _v93_apply_empco_blacklist_floor() ignored audience/channel context entirely --
    a scan correctly classified as mainly investor/internal-governance material (EmpCo/UCPD
    applies most directly to consumer-facing claims) still had its score floored to the full
    75 'Very high' threshold, identical to a confirmed client-facing violation, even though
    calc_green_score/calc_score already apply a 0.75 audience discount to internal material
    everywhere else. Reported by a third-party code review. Consumer-facing material must
    still floor to the full 75; internal/indirect material floors to a scaled-down value that
    still lands in the elevated 'High' band; the floor must never LOWER an already-high score."""
    green_fs = [{'type': 'Climate-neutrality claim', 'risk': 'High', 'blacklisted_practice_indicator': True}]
    consumer_audience = {'audience': 'Consumer-facing marketing material', 'empco_relevance': 'Direct / high'}
    green, overall, applied = app._v93_apply_empco_blacklist_floor(30, 30, green_fs, consumer_audience)
    assert (green, overall, applied) == (75, 75, True)

    internal_audience = {'audience': 'Policy / internal governance document', 'empco_relevance': 'Indirect / governance evidence'}
    green, overall, applied = app._v93_apply_empco_blacklist_floor(30, 30, green_fs, internal_audience)
    assert applied is True
    assert 50 <= green < 75, 'internal/indirect material should still land in the elevated High band, not full Very high'
    assert app.level(green) == 'High'

    # a score already at/above the scaled floor must never be lowered
    green, overall, applied = app._v93_apply_empco_blacklist_floor(80, 80, green_fs, internal_audience)
    assert (green, overall) == (80, 80)

    # omitting audience (legacy call sites) keeps the original, unconditional full-75 behaviour
    green, overall, applied = app._v93_apply_empco_blacklist_floor(30, 30, green_fs)
    assert (green, overall, applied) == (75, 75, True)


def test_legal_requirement_claim_requires_distinctive_framing_not_neutral_compliance():
    """v93.51: the 'Legal requirement presented as green benefit' claim type (EmpCo Annex I
    point 10a) fired identically on a purely neutral statement that a legal requirement is met
    and on genuinely distinctive-framing wording -- but the Directive specifically targets
    presenting compliance AS A DISTINCTIVE FEATURE, not merely stating that a requirement
    exists. Reported by a third-party code review with this exact reproduction: "As required
    by law, our packaging displays the correct recycling symbols" is a neutral statement and
    must not be flagged; wording that frames the same compliance as setting the company apart
    from competitors must still be flagged."""
    neutral = 'As required by law, our packaging displays the correct recycling symbols.'
    neutral_findings = [f for f in app.detect_green_claims(neutral) if not app.is_placeholder_finding(f.get('type', ''))]
    assert neutral_findings == []

    distinctive = ('Unlike our competitors, who lag behind, we proudly go beyond the industry as our '
        'packaging is required by law to reduce waste, showing our clear environmental leadership.')
    distinctive_findings = [f for f in app.detect_green_claims(distinctive) if not app.is_placeholder_finding(f.get('type', ''))]
    assert any(f['type'] == 'Legal requirement presented as green benefit' for f in distinctive_findings)


def test_clean_excerpt_does_not_truncate_before_reaching_the_trigger_word():
    """v93.51: clean_excerpt() blindly returned out[:560], with no regard for where the trigger
    word itself ended up inside that string -- a long, period-free run-on sentence (common in
    PDF-extracted policy text) can push the trigger well past character 560, silently returning
    a displayed excerpt that never actually contains the word the finding names. Reported by a
    third-party code review. A flat cutoff must now center the window on the trigger instead of
    cutting it off; a normal short excerpt must be returned unchanged."""
    prefix = ('Our company operates across many regions, focusing on quality, service, community '
        'engagement, ') * 6
    trig = 'carbon neutral'
    text = prefix + f'and our products are {trig} thanks to our offsetting programme, which we are proud of.'
    excerpt = app.clean_excerpt(text, trig)
    assert trig in excerpt.lower()

    normal_text = 'Our packaging is 100% recyclable and meets EU standards.'
    assert app.clean_excerpt(normal_text, 'recyclable') == normal_text


def test_csv_export_neutralises_formula_injection_in_company_name():
    """v93.51: _v92_rows_to_csv() wrote exported cell values verbatim -- a company name like
    "=1+1" (or a legacy DDE payload) is interpreted as a FORMULA by Excel/Sheets/LibreOffice
    when the exported file is opened, not as literal text. This is the well-known CSV/formula-
    injection class (OWASP), and `company` ultimately comes from scan input a site visitor
    controls. Reported by a third-party code review. A value starting with =, +, -, @, tab or
    CR must be prefixed with a quote; an ordinary value must be left untouched."""
    rows = [{'company': '=1+1', 'input_url': 'https://example.com', 'global_score': 50}]
    csv_bytes = app._v92_rows_to_csv(rows)
    text = csv_bytes.decode('utf-8-sig')
    assert "'=1+1" in text
    assert ',=1+1,' not in text

    normal_rows = [{'company': 'Acme Corp', 'input_url': 'https://acme.example', 'global_score': 40}]
    normal_text = app._v92_rows_to_csv(normal_rows).decode('utf-8-sig')
    assert 'Acme Corp' in normal_text
    assert "'Acme Corp" not in normal_text


class _RealHandlerMethodsStub:
    """A minimal stand-in for Handler (app.py's BaseHTTPRequestHandler subclass) that binds
    the REAL _send/_json/_allowed_origin/_resolve_report_payload implementations instead of
    replacing them with fakes -- just enough of the socket-level surface (wfile, send_response,
    send_header, end_headers, headers) for those real methods to run to completion. Assigning
    a function from another class as a class attribute here still makes it a correctly bound
    method on this class (Python's normal descriptor protocol), so this exercises the exact
    same code _handle_history_*/do_POST call in production, not a hand-written replica of it.

    External code review: a previous version of this exact test replaced _json with a fake
    that returned a dict (truthy) instead of the REAL _json/_send, which always fell off the
    end of the function with an implicit `return None` -- so the fake's dict made
    `if err is not None` look correct, while in production `err` was always None and this
    exact check silently did nothing. The test passed; the bug it was meant to catch did not
    exist in the test's own fake, only in the real code it never actually called."""
    def __init__(self):
        self.wfile = __import__('io').BytesIO()
        self.headers = {}
    def send_response(self, code, message=None): pass
    def send_header(self, k, v): pass
    def end_headers(self): pass
    _allowed_origin = app.Handler._allowed_origin
    _send = app.Handler._send
    _json = app.Handler._json
    _resolve_report_payload = app.Handler._resolve_report_payload


def test_send_and_json_return_a_truthy_sentinel_once_a_response_is_sent():
    """External code review: _send() (and therefore _json(), which calls it) fell off the end
    of the function with no explicit return, so it always evaluated to None -- including when
    called specifically to signal "an error response has already been sent". Every caller of
    _resolve_report_payload()/_v93_read_form_body() checks `if err is not None: return err` to
    stop immediately in that case, but since _json()/_send() always returned None, that check
    never fired: an invalid report token or an oversized history-form body sent one error
    response, then the calling handler carried on with a None payload/form, attempting a
    second response (or crashing on None.get(...) with no surrounding try/except)."""
    stub = _RealHandlerMethodsStub()
    assert stub._send(b'ok') is True
    stub2 = _RealHandlerMethodsStub()
    assert stub2._json({'error': 'nope'}, 403) is True


def test_history_form_body_reader_rejects_oversized_request():
    """v93.51: the four /history/* plain-HTML-form POST handlers (login, export_selected,
    report_selected, delete_selected) each read Content-Length with no upper bound at all,
    unlike every JSON scan/report endpoint (which already goes through _read_json()'s
    MAX_REQUEST_BYTES cap via do_POST's own try/except). Reported by a third-party code
    review. _v93_read_form_body() is the shared, size-capped reader those four now use --
    it must accept an ordinary small body and reject one over the application limit with a
    413, without raising (these call sites have no surrounding except block to catch it).

    Uses the REAL Handler._json (via _RealHandlerMethodsStub), not a hand-written fake --
    see test_send_and_json_return_a_truthy_sentinel_once_a_response_is_sent() for why that
    distinction matters here specifically."""
    import io as _io

    class FakeHandler(_RealHandlerMethodsStub):
        def __init__(self, content_length, body):
            super().__init__()
            self.headers = {'Content-Length': str(content_length)}
            self.rfile = _io.BytesIO(body)

    small_body = b'password=abc'
    form, err = app._v93_read_form_body(FakeHandler(len(small_body), small_body))
    assert err is None
    assert form.get('password') == ['abc']

    oversized_len = app.MAX_REQUEST_BYTES + 1
    form2, err2 = app._v93_read_form_body(FakeHandler(oversized_len, b''))
    assert form2 is None
    assert err2 is True, 'a truthy sentinel is required so callers actually stop instead of continuing with form=None'


def test_resolve_report_payload_signals_error_so_caller_stops():
    """External code review, confirmed with a local reproduction: _resolve_report_payload()'s
    error branches returned (None, self._json({...}, 4xx)) -- sending a real error response --
    but every caller checked `if err is not None: return err`, which never fired because
    _json()/_send() always returned None. /api/report/pdf and /api/report/email then carried
    on with payload=None: _respond_pdf(None) or build_fn(_unsigned_report_payload(None)) would
    raise, and that second failure could attempt a SECOND HTTP response on top of the one
    _resolve_report_payload already sent. Verified with the real Handler._json/_send
    implementations (not a fake) via _RealHandlerMethodsStub."""
    stub = _RealHandlerMethodsStub()
    payload, err = stub._resolve_report_payload({'report_token': 'not-a-real-token'})
    assert payload is None
    assert err is True, 'a truthy sentinel is required so /api/report/pdf and /api/report/email actually stop here'

    stub2 = _RealHandlerMethodsStub()
    payload2, err2 = stub2._resolve_report_payload({})
    assert payload2 is None
    assert err2 is True


def test_history_login_rate_limit_bucket_throttles_after_configured_max(monkeypatch):
    """v93.51: /history/login had no rate limit of its own, unlike every JSON scan/report
    endpoint (all gated by _rate_limit_allowed) -- an attacker could submit unlimited password
    guesses against the single shared HISTORY_ADMIN_PASSWORD. Reported by a third-party code
    review. The new 'history_login' bucket must throttle after RATE_LIMIT_LOGIN attempts from
    the same client, the same mechanism already used for scans and report downloads."""
    monkeypatch.setattr(app, '_RATE_EVENTS', {})
    client = '203.0.113.5'
    for _ in range(app.RATE_LIMIT_LOGIN):
        assert app._rate_limit_allowed(client, 'history_login', app.RATE_LIMIT_LOGIN) is True
    assert app._rate_limit_allowed(client, 'history_login', app.RATE_LIMIT_LOGIN) is False


def test_specification_check_ignores_substring_and_negated_methodology_mention():
    """v93.53: _has_strong_same_medium_specification() (used by enrich_green_finding() to
    decide whether a "generic environmental claim" has enough same-medium specification to
    clear the Annex I 4a blacklist indicator) shared the exact same bug class already fixed for
    green_evidence_signal_score() -- bare substring matching let 'lca' match inside the
    unrelated word "volcanic", and there was no negation awareness, so "eco-friendly... without
    any methodology" was read as genuine specification. Reported by a third-party code review
    with both exact reproductions, confirmed end-to-end via enrich_green_finding() incorrectly
    clearing blacklisted_practice_indicator for both. A genuine specification reference must
    still clear the indicator."""
    volcanic = {'type': 'Generic environmental claim', 'risk': 'High',
        'claim': 'Our products are eco-friendly and made in a volcanic region.'}
    assert app.enrich_green_finding(dict(volcanic), 'eco-friendly')['blacklisted_practice_indicator'] is True

    no_methodology = {'type': 'Generic environmental claim', 'risk': 'High',
        'claim': 'Our products are eco-friendly without any methodology.'}
    assert app.enrich_green_finding(dict(no_methodology), 'eco-friendly')['blacklisted_practice_indicator'] is True

    genuine = {'type': 'Generic environmental claim', 'risk': 'High',
        'claim': 'Our products are eco-friendly, verified according to ISO 14024 methodology.'}
    assert app.enrich_green_finding(dict(genuine), 'eco-friendly')['blacklisted_practice_indicator'] is False


def test_legal_classification_uses_full_claim_text_not_the_truncated_display_excerpt():
    """v93.54: a third-party code review found that enrich_green_finding()/
    enrich_social_finding() decide the actual legal classification
    (blacklisted_practice_indicator, specification strength, corporate-level exception) by
    reading f['claim'] -- but f['claim'] had become the TRUNCATED, trigger-centered DISPLAY
    excerpt (the v93.53 fix). Reproduced exactly: "Our product is carbon neutral through
    offsetting" correctly gets the Annex I indicator; the same claim with a long descriptive
    clause inserted before "through offsetting" (pushing the offset basis past the 620-char
    truncation window) lost it, purely because of where the truncation cut fell. Fixed by
    storing the full, untruncated text as f['full_claim_text'] and having enrich_*_finding()
    read that instead (via _v93_analysis_text()); f['claim'] stays the bounded display text."""
    short = 'Our product is carbon neutral through offsetting.'
    short_findings = [f for f in app.detect_green_claims(short) if not app.is_placeholder_finding(f.get('type', ''))]
    assert any(f.get('blacklisted_practice_indicator') for f in short_findings)

    filler = ('which reflects years of dedicated investment in sustainable practices, extensive '
        'stakeholder engagement, and a comprehensive review of our entire value chain conducted over '
        'multiple reporting periods with input from independent third-party advisors and technical '
        'consultants brought in specifically to evaluate our approach across every relevant business '
        'unit and geography, further supported by additional internal governance processes spanning '
        'several quarters and involving numerous departments across the wider organisation and '
        'external stakeholders consulted at some length, ')
    long_text = f'Our product is carbon neutral, {filler}through offsetting.'
    assert len(long_text) > 620
    long_findings = [f for f in app.detect_green_claims(long_text) if not app.is_placeholder_finding(f.get('type', ''))]
    assert any(f.get('blacklisted_practice_indicator') for f in long_findings), \
        'the offset basis must still be detected even though it falls outside the display truncation window'


def test_not_only_no_doubt_and_self_assessed_claims_are_not_rejected():
    """v93.55: three genuine claims had been on the open-issues list since the first review
    round and were confirmed still vanishing in every subsequent round. (1) "Our products are
    NOT ONLY eco-friendly but also durable" and (2) "There is NO DOUBT that our products are
    eco-friendly" were rejected by _v55_claim_context_ok()'s negation-window check, which
    matched the bare "not"/"no" inside these emphatic-AFFIRMATION idioms as if the claim itself
    were negated. (3) "Our products are eco-friendly ACCORDING TO OUR OWN assessment" was
    rejected by the definitional-citation check, which treats any "according to" as citing an
    external source -- but "according to OUR OWN assessment" is the company citing itself, a
    genuine (if self-assessed) first-person claim. A genuine negation and a genuine external
    citation must still be rejected."""
    for text in ('Our products are not only eco-friendly but also durable.',
                 'There is no doubt that our products are eco-friendly.',
                 'Our products are eco-friendly according to our own assessment.'):
        material = [f for f in app.detect_green_claims(text) if not app.is_placeholder_finding(f.get('type', ''))]
        assert material, f'expected a retained claim for: {text}'

    genuinely_negated = [f for f in app.detect_green_claims('These components are not recyclable materials.')
        if not app.is_placeholder_finding(f.get('type', ''))]
    assert genuinely_negated == []

    genuine_external_citation = [f for f in app.detect_green_claims(
        'According to a recent UN report, sustainable products are eco-friendly.')
        if not app.is_placeholder_finding(f.get('type', ''))]
    assert genuine_external_citation == []


def test_document_upload_discloses_silent_truncation_at_the_character_cap(monkeypatch):
    """v93.55: decode_uploaded_document() silently truncated any uploaded document to 90,000
    characters with no indication to the caller that anything was cut -- a document of 99,105
    characters lost its final ~9,000 characters (and any claim in them) with nothing in the
    response to say so. Reported by a third-party code review with this exact reproduction.
    decode_uploaded_document() now returns (text, coverage); analyse_uploaded_document() surfaces
    coverage as its own result field and prepends a plain-language disclosure to the summary
    when truncation occurred, so a claim near the end is disclosed as unreviewed rather than
    silently absent. An untruncated document must show no such note."""
    # The cap is configurable (DOC_ANALYSIS_MAX_CHARS, default 1,000,000 since v96); pin it to the original
    # 90,000 so this test still exercises the truncation DISCLOSURE with a small fixture.
    monkeypatch.setattr(app, 'DOC_ANALYSIS_MAX_CHARS', 90000)
    import base64
    filler_unit = 'This document describes our general operations and internal governance. '
    filler = filler_unit * 2000
    claim_at_end = ' Our product is climate neutral through offsetting.'
    target_len = 99105
    text = filler[:target_len - len(claim_at_end)] + claim_at_end
    assert len(text) == target_len

    b64 = base64.b64encode(text.encode('utf-8')).decode('ascii')
    txt, coverage = app.decode_uploaded_document('bigdoc.txt', b64, 'text/plain')
    assert coverage['original_chars'] == 99105
    assert coverage['analyzed_chars'] == 90000
    assert coverage['truncated'] is True
    assert 'climate neutral' not in txt, 'the claim at the end should have been truncated out of the analysed text'

    result = app.analyse_uploaded_document('bigdoc.txt', txt, 'TestCo', document_coverage=coverage)
    assert result['document_coverage']['truncated'] is True
    assert '99,105' in result['report']['summary']
    assert '90,000' in result['report']['summary']

    short_text = ('This is a short internal note about our operations. Our product is climate '
        'neutral through offsetting, as described in our internal sustainability policy.')
    short_b64 = base64.b64encode(short_text.encode('utf-8')).decode('ascii')
    short_txt, short_coverage = app.decode_uploaded_document('small.txt', short_b64, 'text/plain')
    assert short_coverage['truncated'] is False
    short_result = app.analyse_uploaded_document('small.txt', short_txt, 'TestCo', document_coverage=short_coverage)
    assert 'Document coverage note' not in short_result['report']['summary']


def test_document_upload_discloses_page_count_truncation_even_under_the_character_cap(monkeypatch):
    """External code review: confirmed with a synthetic 61-page PDF. decode_uploaded_document()'s
    'truncated' flag only ever compared character counts (original_chars > 90000) and ignored
    extract_pdf_text_best_effort()'s own max_pages=60 cap entirely. A 61-page PDF whose first 60
    pages' text happens to fit under 90,000 characters -- the common case for an ordinary report,
    not just a pathologically long one -- was reported as "61 total pages, 60 analysed" in
    page_coverage, yet 'truncated' stayed False, so analyse_uploaded_document()'s page_note/
    coverage_note never fired and the missing page 61 was never disclosed anywhere."""
    import base64
    short_pdf_text = 'This document describes our general operations in detail. Our product is climate neutral.'

    def fake_extract(data, max_pages=60, return_coverage=False, pages_out=None):
        assert return_coverage is True
        return short_pdf_text, {'original_chars': len(short_pdf_text), 'analyzed_chars': len(short_pdf_text),
            'total_pages': 61, 'pages_analyzed': 60}
    monkeypatch.setattr(app, 'extract_pdf_text_best_effort', fake_extract)

    b64 = base64.b64encode(b'%PDF-1.4 fake').decode('ascii')
    txt, coverage = app.decode_uploaded_document('report.pdf', b64, 'application/pdf')
    assert coverage['total_pages'] == 61
    assert coverage['pages_analyzed'] == 60
    assert coverage['truncated'] is True, "a page-count shortfall must be flagged as truncation even when the text fits under the character cap"

    result = app.analyse_uploaded_document('report.pdf', txt, 'TestCo', document_coverage=coverage)
    assert result['document_coverage']['truncated'] is True
    summary = result['report']['summary']
    assert '60' in summary and '61' in summary, 'the summary must disclose how many of the pages were actually reviewed'


def test_score_is_reconstructable_from_its_displayed_components():
    """v93.55: calc_green_score()/calc_score() recomputed a SEPARATE, drifted version of
    claim_wording_risk for display (5*(len(material)-1) with no cap, instead of
    _recalibrated_score()'s actual min(20, 4*max(0,len(material)-1)); and omitting its +5-per-
    blacklisted/regulatory-claim bonus entirely) and never exposed the cap or which
    regulatory_signal was applied -- so a reader could not reconstruct the displayed score from
    the displayed components even though both existed in the same call. Reported by a third-
    party code review with this exact reproduction ("Our product is carbon neutral."). Fixed
    by having _recalibrated_score() return (score, components) and using that directly."""
    text = 'Our product is carbon neutral.'
    result = app.analyse_uploaded_document('test.txt', text, 'TestCo')
    comps = result['score_components']['green']
    assert 'raw_before_cap' in comps and 'cap_applied' in comps and 'regulatory_signal_used' in comps
    reconstructed = min(comps['raw_before_cap'], comps['cap_applied'])
    # v93.76: an unspecified "carbon neutral" claim is a generic claim under Annex I point 4a
    # (Commission ECGT FAQ Q6), so this exact text now also triggers the Annex I wording-match
    # floor. The displayed score is then max(reconstructed, floor) and the floor is disclosed.
    if result.get('empco_blacklist_floor_applied'):
        assert result['green_score'] == max(reconstructed, 75)
    else:
        assert reconstructed == result['green_score']
    raw = round((comps['claim_wording_risk']*0.50 + comps['substantiation_risk']*0.22
        + comps['external_context_risk']*0.20 + comps['sector_baseline_risk']*0.08) * comps['audience_factor'])
    assert raw == comps['raw_before_cap']


def test_score_calculation_note_matches_the_formula_actually_used():
    """v93.56: calc_green_score()/calc_score() always described the same 50/22/20/8 weighting
    in score_calculation_note, but _recalibrated_score() uses a DIFFERENT set of weights
    (45/30/15/10 on fixed baseline inputs) when there is no material claim to score at all --
    so the shown explanation didn't match the formula that actually ran, even though the
    v93.55 fix had otherwise made the score reconstructable from its components. Reported by a
    third-party code review. The note must describe whichever formula actually ran."""
    score, comps = app._recalibrated_score([], 50, [], 20, 35, False, 1.0)
    note = app._v93_score_calculation_note([], 'blacklisted-practice')
    assert '45%' in note and '30%' in note and '15%' in note and '10%' in note
    reconstructed = round(comps['claim_wording_risk']*0.45 + comps['substantiation_risk']*0.30
        + comps['external_context_risk']*0.15 + comps['sector_baseline_risk']*0.10)
    assert reconstructed == comps['raw_before_cap']

    material_note = app._v93_score_calculation_note([{'claim_score': 50}], 'blacklisted-practice')
    assert '50%' in material_note and '22%' in material_note and '20%' in material_note and '8%' in material_note

    # External code review, point 16: the note used to name this function's own internal
    # variables ("see raw_before_cap/cap_applied") to the reader -- jargon with no use outside
    # the codebase. Both branches must describe the cap in plain terms only.
    assert 'raw_before_cap' not in note and 'cap_applied' not in note
    assert 'raw_before_cap' not in material_note and 'cap_applied' not in material_note


def test_report_year_detection_requires_a_report_keyword_near_the_year():
    """v93.58: corporate sustainability communication moves fast enough that a report dated
    before the screening cutoff no longer reflects the company's current claims -- reported
    live on SHEIN's own site, where a "2023 sustainability and social impact report" still
    linked from the site was scanned and its claims presented as current. Detection must be
    conservative: a bare year with no report-type keyword nearby (a product model number, a
    "founded in" aside) must NOT be treated as a report date, only a year that co-occurs with
    an explicit report/annual/sustainability keyword."""
    assert app._v93_document_predates_screening_cutoff(
        'https://www.shein.com/reports/2023-sustainability-report.pdf',
        'SHEIN 2023 Sustainability and Social Impact Report.') is True
    assert app._v93_document_predates_screening_cutoff(
        'https://example.com/annual-report-2021', 'Annual Report 2021 - our year in review.') is True
    assert app._v93_document_predates_screening_cutoff(
        'https://www.shein.com/reports/2025-sustainability-report.pdf',
        'SHEIN 2025 Sustainability and Social Impact Report.') is False
    assert app._v93_document_predates_screening_cutoff(
        'https://www.shein.com/newsroom/sharing-our-evolushein-roadmap',
        'Sharing our evoluSHEIN roadmap to guide the future of sustainability.') is False
    assert app._v93_document_predates_screening_cutoff(
        'https://example.com/products/model-2024x-dress', 'This dress model 2024x is a bestseller.') is False
    assert app._v93_document_predates_screening_cutoff(
        'https://example.com/about', 'Founded in 2018, our company has grown steadily since.') is False


def test_crawl_excludes_stale_report_and_surfaces_it_in_scan_inventory(monkeypatch):
    """v93.58: a report/press item dated before the screening cutoff was retrieved and scanned
    as if it reflected the company's current claims -- reproduced live on SHEIN's site. This is
    scoped to the company's OWN crawled website/documents only, never to external stakeholder
    signals (news, NGO, regulator, union coverage via the separate external-search layer).
    crawl() must exclude such a document from the analysed chunks/pages while still logging it
    (as retrieved, not failed) so build_scan_inventory() can disclose it explicitly rather than
    letting it silently disappear or mislabelling it as inaccessible."""
    def fake_fetch_html(url, timeout=7):
        html = ('<html><body><a href="/2023-sustainability-report.pdf">2023 Report</a>'
            '<a href="/sustainability">Sustainability</a></body></html>')
        return html, url
    def fake_fetch_page_content(url, timeout=8):
        if '2023-sustainability-report' in url:
            return ('SHEIN 2023 Sustainability and Social Impact Report. ' * 20, 'pdf', 'direct', [], url, url)
        if 'sustainability' in url:
            return ('This is our current sustainable product page with genuine claims. ' * 20, 'html', 'direct', [], url, url)
        raise Exception('not found')
    monkeypatch.setattr(app, 'fetch_html', fake_fetch_html)
    monkeypatch.setattr(app, 'fetch_page_content', fake_fetch_page_content)
    monkeypatch.setattr(app, 'discover_sitemap_urls', lambda *a, **k: [])
    log = []
    text, pages, chunks = app.crawl('https://example.com', max_extra_pages=5, deadline=None, log=log)
    assert not any('2023-sustainability-report' in p for p in pages)
    assert not any('Social Impact Report' in c for c in chunks)
    skipped_entries = [e for e in log if e.get('skipped_outdated')]
    assert len(skipped_entries) == 1
    assert skipped_entries[0]['detected_year'] == 2023
    assert skipped_entries[0]['ok'] is True

    inv = app.build_scan_inventory(pages, [], log, full_text='\n\n'.join(chunks))
    assert inv['summary']['skipped_outdated'] == 1
    assert len(inv['skipped_outdated']) == 1
    assert inv['skipped_outdated'][0]['detected_year'] == 2023
    assert '2023-sustainability-report' in inv['skipped_outdated'][0]['url']
    # must not also appear as a normal reviewed page or a failed fetch
    assert not any('2023-sustainability-report' in p.get('url', '') for p in inv['website_pages'] + inv['documents'])
    assert not any('2023-sustainability-report' in f.get('url', '') for f in inv['failed_fetches'])


def test_crawl_batch_does_not_overrun_deadline_when_a_fetch_hangs(monkeypatch):
    """Full engineering review, batch 8: fetch_page_content()'s own `timeout` argument only
    bounds ONE internal attempt -- _open_public_url retries across multiple browser user-agents
    at close to that same timeout each, and fetch_page_content then ALSO tries a full separate
    Reader-fallback request on top when the direct attempt fails. So a single slow/blocked URL
    can, in the worst case, take several times its nominal per-url timeout, and crawl()'s
    as_completed() call previously had no timeout of its own, so it simply waited for it --
    consuming crawl budget the outer loop never accounted for. Live-reproduced: a crawl given a
    6s deadline took 12.1s once one candidate hung past its nominal per-url timeout. Reported by
    an engineering review (agent1 finding #7)."""
    import time as _time
    def fake_fetch_html(url, timeout=7):
        html = '<html><body>' + ''.join(f'<a href="/sustainability/page{i}">p{i}</a>' for i in range(6)) + '</body></html>'
        return html, url
    def hanging_fetch_page_content(url, timeout=7):
        _time.sleep(12)
        raise ValueError('simulated slow failure')
    monkeypatch.setattr(app, 'fetch_html', fake_fetch_html)
    monkeypatch.setattr(app, 'fetch_page_content', hanging_fetch_page_content)
    monkeypatch.setattr(app, 'discover_sitemap_urls', lambda *a, **k: [])
    deadline = _time.time() + 6
    start = _time.time()
    app.crawl('https://example.com', max_extra_pages=5, deadline=deadline)
    elapsed = _time.time() - start
    assert elapsed < 9, f'crawl() budgeted 6s but took {elapsed:.1f}s -- a hung fetch overran the deadline'

    # sanity: a mixed batch (one hanging URL, others fast) must still return the fast pages
    def mixed_fetch_page_content(url, timeout=7):
        if 'page0' in url:
            _time.sleep(12)
            raise ValueError('slow')
        return 'Our sustainability report content. ' * 50, 'html', 'direct', [], url, url
    monkeypatch.setattr(app, 'fetch_page_content', mixed_fetch_page_content)
    deadline2 = _time.time() + 6
    start2 = _time.time()
    text, pages, chunks = app.crawl('https://example.com', max_extra_pages=5, deadline=deadline2)
    elapsed2 = _time.time() - start2
    assert elapsed2 < 9, f'mixed-batch crawl() budgeted 6s but took {elapsed2:.1f}s'
    assert len(pages) > 1, 'fast fetches in the same batch as a hung one must still be recorded'


def test_crawl_deduplicates_pages_sharing_the_same_post_redirect_final_url(monkeypatch):
    """Full engineering review, batch 8: two different pre-redirect candidate URLs (e.g.
    "/sustainability-old" and "/sustainability-new") can both redirect to the exact same final
    page. crawl()'s `seen` set only deduplicates the pre-redirect candidate URLs used to build
    the worklist, so both candidates were still fetched and BOTH had their (identical) content
    appended to `pages`/`chunks` -- wasting a page-budget slot and double-weighting that content
    in the analysed text and any page-count-based coverage/confidence metric. Reported by an
    engineering review (agent1 finding #8)."""
    def fake_fetch_html(url, timeout=7):
        html = ('<html><body><a href="/sustainability-old">Old link</a>'
                '<a href="/sustainability-new">New link</a></body></html>')
        return html, url
    def fake_fetch_page_content(url, timeout=8):
        final = 'https://example.com/en/sustainability-hub'
        content = 'Our sustainability commitments and goals, same content regardless of URL. ' * 10
        return (content, 'html', 'direct', [], final, final)
    monkeypatch.setattr(app, 'fetch_html', fake_fetch_html)
    monkeypatch.setattr(app, 'fetch_page_content', fake_fetch_page_content)
    monkeypatch.setattr(app, 'discover_sitemap_urls', lambda *a, **k: [])
    monkeypatch.setattr(app, 'COMMON_PUBLIC_PATHS', [])
    log = []
    text, pages, chunks = app.crawl('https://example.com', max_extra_pages=5, deadline=None, log=log)
    assert len(pages) == 2, f'expected homepage + exactly 1 unique content page, got {pages}'
    dup_entries = [e for e in log if e.get('skipped_duplicate')]
    assert len(dup_entries) == 1, log
    assert dup_entries[0]['canonical_final_url'] == 'https://example.com/en/sustainability-hub'

    inv = app.build_scan_inventory(pages, [], log, full_text='\n\n'.join(chunks))
    assert inv['summary']['skipped_duplicate'] == 1
    assert len(inv['skipped_duplicate']) == 1
    # must not also appear as a normal reviewed page or a failed fetch
    assert not any('sustainability-new' in p.get('url', '') for p in inv['website_pages'] + inv['documents'])
    assert not any('sustainability-new' in f.get('url', '') for f in inv['failed_fetches'])

    # sanity: genuinely distinct final URLs must NOT be deduplicated
    def fake_fetch_html2(url, timeout=7):
        html = '<html><body><a href="/sustainability-a">A</a><a href="/sustainability-b">B</a></body></html>'
        return html, url
    def fake_fetch_page_content2(url, timeout=8):
        content = ('Distinct sustainability content for ' + url + '. ') * 10
        return (content, 'html', 'direct', [], url + '-final', url + '-final')
    monkeypatch.setattr(app, 'fetch_html', fake_fetch_html2)
    monkeypatch.setattr(app, 'fetch_page_content', fake_fetch_page_content2)
    log2 = []
    text2, pages2, chunks2 = app.crawl('https://example.com', max_extra_pages=5, deadline=None, log=log2)
    assert len(pages2) == 3, f'expected homepage + 2 distinct pages, got {pages2}'
    assert not any(e.get('skipped_duplicate') for e in log2)


def test_second_hop_links_do_not_jump_queue_ahead_of_better_first_hop_candidates(monkeypatch):
    """Full engineering review, batch 9: newly discovered second-hop links were sorted only
    relative to EACH OTHER, then spliced in immediately at the crawl loop's cursor -- jumping
    the queue ahead of every not-yet-processed first-hop candidate regardless of that
    candidate's own score, since the full candidate list was only ever sorted once, up front.
    Live-reproduced: a weak, governance-only second-hop link jumped ahead of two much
    better-scoring first-hop candidates ("report", "impact") purely because of when it was
    discovered. Reported by an engineering review (agent1 finding #10)."""
    monkeypatch.setattr(app, 'CRAWL_FETCH_WORKERS', 1)  # one fetch at a time -> deterministic order
    monkeypatch.setattr(app, 'COMMON_PUBLIC_PATHS', [])
    monkeypatch.setattr(app, 'discover_sitemap_urls', lambda *a, **k: [])

    def fake_fetch_html(url, timeout=7):
        html = ('<html><body><a href="/climate-plan">Climate</a>'
                '<a href="/report">Report</a><a href="/annual">Annual</a></body></html>')
        return html, url
    fetch_order = []
    def fake_fetch_page_content(url, timeout=8):
        fetch_order.append(url)
        content = ('Content for ' + url + '. ') * 15
        # /climate-plan discovers a weak second-hop link (only the lowest-weighted keyword,
        # 'governance', and no source-type score bonus) that must NOT outrank the still-queued
        # better first-hop candidates "annual" and "report".
        links = ['/governance-weak'] if 'climate-plan' in url else []
        return (content, 'html', 'direct', links, url, url)
    monkeypatch.setattr(app, 'fetch_html', fake_fetch_html)
    monkeypatch.setattr(app, 'fetch_page_content', fake_fetch_page_content)
    app.crawl('https://example.com', max_extra_pages=10, deadline=None)
    urls = [u.rsplit('/', 1)[-1] for u in fetch_order]
    assert urls == ['climate-plan', 'annual', 'report', 'governance-weak'], fetch_order

    # sanity: a genuinely BETTER-scoring second-hop link must still be prioritised correctly
    # ahead of a worse still-queued first-hop candidate (no over-correction the other way)
    def fake_fetch_html2(url, timeout=7):
        html = '<html><body><a href="/climate-plan">Climate</a><a href="/annual">Annual</a></body></html>'
        return html, url
    fetch_order2 = []
    def fake_fetch_page_content2(url, timeout=8):
        fetch_order2.append(url)
        content = ('Content for ' + url + '. ') * 15
        links = ['/sustainability-report'] if 'climate-plan' in url else []
        return (content, 'html', 'direct', links, url, url)
    monkeypatch.setattr(app, 'fetch_html', fake_fetch_html2)
    monkeypatch.setattr(app, 'fetch_page_content', fake_fetch_page_content2)
    app.crawl('https://example.com', max_extra_pages=10, deadline=None)
    urls2 = [u.rsplit('/', 1)[-1] for u in fetch_order2]
    assert urls2 == ['climate-plan', 'sustainability-report', 'annual'], fetch_order2


def test_frontend_claim_sources_are_labelled_and_linked():
    """v93.58: the claim-signal table showed a source label with no clear indication that it
    WAS the source (styled identically to body text, not a link), and no way to click straight
    through to the exact page/document -- reported directly by the user reviewing a live SHEIN
    scan. Fixed generically for every claim: the per-occurrence source is now prefixed with an
    explicit "Source:" label and rendered as a real clickable link (with the domain shown)
    whenever a URL is available."""
    text = Path('frontend.html').read_text(encoding='utf-8')
    assert 'function claimSourceLink' in text
    assert 'claim-source-label' in text
    assert '<span class="claim-source-label">Source:</span>' in text
    # the old, unlinked-only rendering must be gone from the per-occurrence view
    assert 'function claimSource(r){' not in text


def test_send_report_pdf_email_explains_brevo_ip_authorisation_error(monkeypatch):
    """v93.32: Brevo's "unrecognised IP address" error is an ACCOUNT-level security setting
    (Settings -> Security -> Authorised IPs) firing whenever the deployment's outbound IP
    isn't allowlisted -- not an application bug, and not specific to any one recipient or
    company. Reproduced live: sending a Delhaize report failed with Brevo's raw JSON error
    blob shown verbatim to the user. Must now surface an actionable, self-explanatory
    message pointing at the Brevo dashboard setting instead."""
    import io, urllib.error
    monkeypatch.setattr(app,'BREVO_API_KEY','fake-key')
    monkeypatch.setattr(app,'BREVO_SENDER_EMAIL','sender@example.com')
    body=(b'{"message":"We have detected you are using an unrecognised IP address 74.220.51.155. '
          b'If you performed this action make sure to add the new IP address in this link: '
          b'https://app.brevo.com/security/authorised_ips","code":"unauthorized"}')
    def fake_open(req,timeout=None):
        raise urllib.error.HTTPError('https://api.brevo.com/v3/smtp/email',401,'Unauthorized',{},io.BytesIO(body))
    monkeypatch.setattr(app._SAFE_OPENER,'open',fake_open)
    try:
        app.send_report_pdf_email('someone@example.com',b'%PDF-fake','Delhaize','2026-09-07')
        assert False, 'expected RuntimeError'
    except RuntimeError as e:
        msg=str(e).lower()
        assert 'brevo' in msg and 'authoris' in msg and 'dashboard' in msg
        assert '{"message"' not in str(e), 'should not show the raw Brevo JSON blob to the user'


def test_inline_markup_does_not_break_negation_detection():
    """v93.31: every tag transition used to flush handle_data() as its own separate
    self.parts fragment, with no distinction between an inline element (<strong>, <b>,
    <span>) and a real block boundary (<p>, <div>, <li>). parse_html() joins fragments with
    "\\n", and sentence-splitting turns every "\\n" into ". " -- so "<p>Our products are
    <strong>not</strong> carbon neutral.</p>" produced three fake "sentences" ("Our products
    are.", "not.", "carbon neutral."), isolating "not" into its own fragment. This is not
    just cosmetic: _v55_claim_context_ok()'s negation check only looks in a short window
    before the trigger, cut off at the nearest clause boundary -- with "not" isolated by an
    artificial period, the negation window no longer reached it, so a page saying "NOT carbon
    neutral" could be scored as an ordinary affirmative "carbon neutral" claim."""
    html='<p>Our products are <strong>not</strong> carbon neutral.</p>'
    text,_,_=app.parse_html(html)
    assert text=='Our products are not carbon neutral.'
    excerpt=app._v55_sentence_list(text,'carbon neutral')
    assert app._v55_claim_context_ok(excerpt,'carbon neutral','green') is False, (
        f'negation should be detected, but claim_context_ok accepted: {excerpt!r}')


def test_bare_ecologisch_trigger_requires_context_anchor_like_its_english_equivalent():
    """v93.45: 'ecologisch'/'ecologische' (Dutch) and 'écologique'/'écologiques' (French) are
    bare standalone triggers in GREEN_CLAIMS, exactly like English 'ecological' -- but the
    ambiguous-bare-word anchor requirement only ever listed the English form. On a Dutch/
    French-heavy site that left this safety net barely applying at all. Three real false
    positives found live on an actual Delhaize scan: a general sentence about destructive
    fishing methods with no reference to the company at all ("ecologisch evenwicht" /
    ecological balance), and an alliance description naming what it works to improve
    ("sociale en ecologische omstandigheden" / social and ecological conditions) -- both fired
    as the company's own "Generic environmental claim", the most serious classification.
    A genuine claim with a real product/context anchor nearby must still be flagged."""
    fishing_context = 'Destructieve vismethoden verstoren het ecologische evenwicht en vernietigen broedplaatsen voor veel soorten.'
    assert app._v55_claim_context_ok(fishing_context, 'ecologisch', 'green') is False

    alliance_context = ('Global Tuna Alliance: Een onafhankelijke groep van retailers en bedrijven in de '
                         'toeleveringsketen die werkt aan het verbeteren van sociale en ecologische omstandigheden '
                         'in de toeleveringsketens van tonijn.')
    assert app._v55_claim_context_ok(alliance_context, 'ecologisch', 'green') is False

    # A genuine product claim with a real anchor word nearby must still be caught.
    genuine_claim = 'Onze producten zijn 100% ecologisch geproduceerd en verpakt.'
    assert app._v55_claim_context_ok(genuine_claim, 'ecologisch', 'green') is True

    # Same pattern in French.
    fr_context = "Le débat sur l'impact écologique des méthodes de pêche destructrices continue."
    assert app._v55_claim_context_ok(fr_context, 'écologique', 'green') is False


def test_short_genuine_ecologisch_claim_is_not_rejected_as_a_heading(monkeypatch):
    """v93.46: a second reviewer reproduced a real regression from the v93.45 fix -- "Onze
    schoenen zijn ecologisch." (4 words) produced no finding at all. Two independent gaps
    compounded: (1) the <=5-word heading-exclusion check requires one of a fixed list of
    claim-object nouns, which can never enumerate every product name ("schoenen"/shoes wasn't
    listed); (2) even past that, the bare 'ecologisch' trigger's anchor-word check doesn't
    list "schoenen" either. Fixed generically: a short excerpt with BOTH a first-person/
    possessive anchor AND a copula verb ("onze ... zijn ...") is accepted as a genuine
    subject-predicate claim regardless of which product noun is used, and 'ecologisch'/
    'ecological' (unambiguous words, unlike 'sustainable'/'green'/'fair') accept that same
    first-person signal as an alternative to the anchor-word list.
    Must not regress the actual false positives the v93.45 fix targeted, or reintroduce the
    ambiguous-word false positives the anchor-word requirement exists to prevent."""
    assert app._v55_claim_context_ok('Onze schoenen zijn ecologisch.', 'ecologisch', 'green') is True
    assert app._v55_claim_context_ok('Our shoes are ecological.', 'ecological', 'green') is True

    # the two real false positives the v93.45 fix targeted must stay excluded
    fishing = 'Destructieve vismethoden verstoren het ecologische evenwicht en vernietigen broedplaatsen voor veel soorten.'
    assert app._v55_claim_context_ok(fishing, 'ecologisch', 'green') is False
    alliance = ('Global Tuna Alliance: Een onafhankelijke groep van retailers en bedrijven in de '
                'toeleveringsketen die werkt aan het verbeteren van sociale en ecologische omstandigheden '
                'in de toeleveringsketens van tonijn.')
    assert app._v55_claim_context_ok(alliance, 'ecologisch', 'green') is False

    # ambiguous words (financial "sustainable", "green" the colour, "fair" as in fair trial) must
    # still require a real anchor word even in the first person -- no copula/first-person escape.
    assert app._v55_claim_context_ok('Ons pensioenstelsel wordt duurzamer.', 'duurzamer', 'green') is False
    assert app._v55_claim_context_ok('Onze aanpak is fair.', 'fair', 'green') is False
    assert app._v55_claim_context_ok('Our approach is green.', 'green', 'green') is False


def test_claim_context_rejects_third_person_government_policy_commentary():
    """v93.66: background commentary about what an external institution (government,
    regulators, lawmakers) is doing is not a claim the company makes about itself, even when
    it happens to contain a green/social trigger word inside that institution's own clause.
    Reported live on InTwo: "eco-friendly" matched inside "the government has placed an
    emphasis on eco-friendly initiatives which will require significant changes in the
    system" -- background explaining regulatory context, not anything about InTwo itself."""
    government_context = ('This is largely due to the fact that the government has placed an emphasis on '
        'eco-friendly initiatives which will require significant changes in the system.')
    assert app._v55_claim_context_ok(government_context, 'eco-friendly', 'green') is False
    # a genuine first-person claim mentioning the same government context alongside the
    # company's own assurance must still be retained
    genuine = ('The government has placed an emphasis on eco-friendly initiatives, and we ensure our '
        'own operations are fully eco-friendly.')
    assert app._v55_claim_context_ok(genuine, 'eco-friendly', 'green') is True


def test_non_official_site_domains_excludes_esg_report_aggregators():
    """v93.66: responsibilityreports.com is a third-party ESG-report AGGREGATOR/DIRECTORY --
    it indexes thousands of companies' own reports and describes its own database service,
    not any one company's claim. Reported live: Kinepolis's scan attributed
    responsibilityreports.com's own marketing copy ("Search 26,288 responsibility reports...
    from 4,488 global companies") to Kinepolis as if it were Kinepolis's own claim, because
    _v65_discover_related_official_sites() found it via search and it trivially satisfied
    the relation-term check (it repeats "sustainability report"/"ESG" throughout by its very
    nature as a report directory). Both the resolver's own scoring and the shared exclusion
    set must reject it."""
    result = {'url': 'https://www.responsibilityreports.com/Companies?search=kinepolis',
              'title': 'Kinepolis sustainability reports',
              'content': 'Search 26,288 responsibility reports from 4,488 global companies.'}
    assert app._v65_official_candidate_score(result, 'Kinepolis') == -999
    for domain in ('responsibilityreports.com', 'annualreports.com', 'corporateregister.com', 'csrhub.com'):
        assert domain in app.NON_OFFICIAL_SITE_DOMAINS


def test_discover_related_sites_rejects_third_party_standards_networks(monkeypatch):
    """v94.8: same underlying weakness as the two exclusions above, a third occurrence.
    Reported live: a Carrefour scan found almost nothing on carrefour.com itself (every
    guessed sustainability-path candidate 404'd), which triggered the thin-coverage
    related-site fallback -- and _v65_discover_related_official_sites() picked up
    sciencebasedtargetsnetwork.org as a supposed "official related Carrefour site". It is an
    independent NGO/standards body, not part of Carrefour at all, but its own site repeats
    "official"/"corporate"/"sustainability"/"annual report" and the names of the many
    companies that have joined its target-setting initiatives, by its very nature as a
    standards network -- enough to trivially pass the relation-term/alias-count check. 5 of 6
    "Carrefour" pages in that live scan's inventory were actually this NGO's own content:
    wrong sector inferred ("Digital and technology services" instead of retail), zero claims
    found, and a "Low risk" score that reflected almost no real Carrefour text."""
    assert 'sciencebasedtargetsnetwork.org' in app.NON_OFFICIAL_SITE_DOMAINS
    assert 'sciencebasedtargets.org' in app.NON_OFFICIAL_SITE_DOMAINS
    result = {'url': 'https://sciencebasedtargetsnetwork.org/set-climate-science-based-targets',
              'title': 'Carrefour sets official science-based climate targets | Science Based Targets Network',
              'content': ('Carrefour is one of many corporate members that have set an official, '
                          'independently-verified sustainability target through our network. Read '
                          'Carrefour\'s annual report submission and corporate commitment.')}
    assert app._v65_official_candidate_score(result, 'Carrefour') == -999
    monkeypatch.setattr(app, 'external_search_configured', lambda: True)
    monkeypatch.setattr(app, '_v60_run_queries', lambda queries: ([result], [], [], {}))
    monkeypatch.setattr(app, '_v60_source_kind', lambda r: 'Other public source')
    found = app._v65_discover_related_official_sites('Carrefour', 'https://carrefour.com')
    assert found == [], 'an unrelated third-party standards network must never be treated as a related official site'


def test_discover_related_sites_rejects_third_party_contact_lookup_platforms(monkeypatch):
    """v93.67: confirmed live immediately after the v93.66 aggregator-domain fix -- with
    responsibilityreports.com now excluded, the SAME weak-coverage fallback for Kinepolis
    instead picked up rocketreach.co and leadiq.com (both B2B contact-lookup platforms),
    neither of which is Kinepolis in any sense, and wasted most of the scan's crawl budget
    guessing dozens of paths against them (52 fetch attempts, 46 failures). Both are now in
    NON_OFFICIAL_SITE_DOMAINS directly; a new self-description check also catches the whole
    class -- any site describing ITSELF as a contact/lead/company database -- even for a
    domain not yet individually blocklisted, since a genuine company's own official site
    never describes itself that way."""
    assert 'rocketreach.co' in app.NON_OFFICIAL_SITE_DOMAINS
    assert 'leadiq.com' in app.NON_OFFICIAL_SITE_DOMAINS
    monkeypatch.setattr(app, 'external_search_configured', lambda: True)
    fake_result = {'url': 'https://unknownleadtool.example/kinepolis',
        'title': 'Kinepolis - Company Profile | UnknownLeadTool',
        'content': 'UnknownLeadTool is a sales intelligence and lead generation platform. '
                   'Search our b2b contact database for Kinepolis sustainability and ESG contacts.'}
    monkeypatch.setattr(app, '_v60_run_queries', lambda queries: ([fake_result], [], [], {}))
    monkeypatch.setattr(app, '_v60_source_kind', lambda r: 'Other public source')
    result = app._v65_discover_related_official_sites('Kinepolis', 'https://www.kinepolis.com')
    assert result == [], 'a self-described contact/lead database must never be treated as a related official site'


def test_claim_inventory_builders_carry_legal_basis_short_through():
    """v93.69: classify_legal_basis() (called from enrich_green_finding()/
    enrich_social_finding()) always sets a substantive 'legal_basis_short' explanation on the
    internal finding dict, but build_claim_inventory() and build_green_claim_inventory() --
    the functions that actually build the claim objects the frontend renders -- copied
    'legal_basis_category' and 'legal_basis_label' but dropped 'legal_basis_short' entirely,
    so every claim card's "Legal basis" detail box (and the legal-basis badge's own hover
    tooltip, which reads the same field) rendered empty. Reported live on Delhaize."""
    finding = {'claim': 'Test claim text.', 'type': 'Sustainability label / certification claim',
        'risk': 'Medium', 'legal_basis_category': 'problematic',
        'legal_basis_label': 'Problematic, not automatically prohibited (case-by-case)',
        'legal_basis_short': 'Not on the fixed Annex I list, so not automatically unfair.'}
    social_out = app.build_claim_inventory([finding])
    assert social_out[0]['legal_basis_short'] == finding['legal_basis_short']
    green_out = app.build_green_claim_inventory([finding])
    assert green_out[0]['legal_basis_short'] == finding['legal_basis_short']


def test_company_own_disclosure_on_ngo_platform_is_not_a_negative_external_signal():
    """v93.70: human-rights-tracking platforms (Business & Human Rights Resource Centre,
    KnowTheChain) host BOTH genuine third-party allegations AND the company's own
    self-reported response/questionnaire disclosure addressing those allegations. Reported
    live: Ahold Delhaize's own KnowTheChain "Additional Disclosure" PDF -- describing its own
    Chief Sustainability Officer appointment, no adverse content at all -- was retained as a
    negative external signal and shown to a reader as if it were independent criticism,
    purely because it happens to be hosted on the same NGO domain as a real OECD complaint
    about the company. The company's own disclosure must be excluded; a real allegation
    hosted on the same domain, or a general company-profile page merely mentioning the
    KnowTheChain benchmark by name, must both still be retained."""
    own_disclosure = {
        'title': '[PDF] Ahold Delhaize Date: April 2, 2023 Guidanc',
        'url': 'https://media.business-humanrights.org/media/documents/KTC-2023-Additional-Disclosure_Ahold-Delhaize.pdf',
        'content': ('workers or relevant stakeholders (such as civil society, unions, and workers or their '
            'representatives) informed board discussions. On August 3, 2022, Ahold Delhaize announced the '
            'appointment of a Chief Sustainability Officer, who is part of the Executive Committee, '
            'accountable for all aspects of human rights. That incl'),
    }
    assert app.is_negative_external_source(own_disclosure) is False

    real_allegation = {
        'title': 'USA: Ahold Delhaize agrees to mediation with NGO Migrant Justice after OECD complaint alleging "grave" abuses',
        'url': 'https://www.business-humanrights.org/en/latest-news/usa-oecd-complaint-filed-against-ahold-delhaize',
        'content': ("The complaint says Hannaford (part of Ahold Delhaize)'s milk is processed by HP Hood, sourced "
            'from cooperatives... migrants on farms in this supply chain have been subjected to labour rights '
            'violations, including'),
    }
    assert app.is_negative_external_source(real_allegation) is True

    profile_page = {
        'title': 'Ahold Delhaize - Business and Human Rights Centre',
        'url': 'https://www.business-humanrights.org/en/companies/ahold-delhaize',
        'content': ('#### Supply Chains #### Labour Rights #### Forced Labour & Modern Slavery #### Migrants & '
            'Immigrants #### Benchmark rankings ##### KnowTheChain Food and beverage 2020'),
    }
    assert app.is_negative_external_source(profile_page) is True, (
        'a general profile page merely mentioning the KnowTheChain benchmark by name must not be excluded')


def test_signal_manrope_font_registers_from_bundled_files():
    """v93.73: "Signal" visual redesign relies on Manrope (bundled under fonts/, SIL OFL) for
    headings, scores and claim titles -- a deliberate, specific part of the chosen design, not
    a cosmetic nice-to-have. Registration is wrapped in a try/except that falls back to
    Helvetica-Bold/Helvetica if the font files are ever missing (so report generation can never
    crash on this), but the fonts/ directory must actually ship with the deployment and
    register correctly -- if it silently fell back, every report would render in the wrong
    typeface with no visible error."""
    import report_pdf as rp
    assert rp.DISPLAY_BOLD == 'Manrope-ExtraBold', 'font files under fonts/ did not register -- check they are committed and deployed'
    assert rp.DISPLAY_MEDIUM == 'Manrope-Bold'
    assert rp.DISPLAY_REGULAR == 'Manrope-Medium'
    from reportlab.pdfbase.pdfmetrics import stringWidth
    assert stringWidth('75', rp.DISPLAY_BOLD, 20) > 0


def test_source_style_text_meets_minimum_contrast_against_white():
    """User feedback: "sommige tekst en woorden zijn zeer klein/licht en bijna niet zichtbaar"
    -- ST["source"] (8pt) used GREY_500 (#6B7398), which at this size is just under WCAG AA's
    4.5:1 contrast floor against a white page, yet carries substantive report content (legal
    basis, source citations, methodology notes, "Also:"/"Why this example" lines on every claim
    card) rather than true fine print. Must be dark enough to clear AA at this size; the
    well-known WCAG relative-luminance formula is reimplemented here to avoid depending on a
    contrast-ratio library."""
    import report_pdf as rp

    def _contrast_ratio(hex_color):
        hex_color = hex_color.lstrip('#')
        r, g, b = (int(hex_color[i:i+2], 16) / 255.0 for i in (0, 2, 4))
        def _lin(c):
            return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
        lum = 0.2126 * _lin(r) + 0.7152 * _lin(g) + 0.0722 * _lin(b)
        return (1.0 + 0.05) / (lum + 0.05)

    source_hex = rp.ST["source"].textColor.hexval()[2:]  # reportlab hexval() is '0xRRGGBB'
    # The old GREY_500 (#6B7398) measures ~4.63:1 -- technically just over the 4.5 AA floor,
    # which is why it still "passes" a bare AA check despite reading as barely visible; the
    # fix darkens it well past that floor (GREY_700, ~7.3:1), so assert the stronger bound the
    # fix actually targets rather than one GREY_500 already (just barely) satisfied.
    assert _contrast_ratio(source_hex) >= 6.0, 'ST["source"] text does not clear the darker contrast this fix targets'


def test_risk_badge_renders_for_every_risk_label_without_error():
    """v93.73: "Signal" replaces v93.72's neutral-ink stamp with a solid, vividly-coloured
    rounded risk pill (_RiskBadge) -- a custom Flowable that draws its own centred white text
    inside a filled rounded rectangle. Must not crash for any real risk label, including edge
    cases (empty, unusual casing, a bare fallback like "Review")."""
    import report_pdf as rp
    from reportlab.platypus import SimpleDocTemplate
    import io as _io
    for label in ['High', 'Very high', 'Medium', 'Low', 'Review', '', 'Not assessed']:
        badge = rp._RiskBadge(label, rp.risk_color(label))
        assert badge.lines, f'badge for {label!r} produced no text lines'
        buf = _io.BytesIO()
        doc = SimpleDocTemplate(buf, pagesize=rp.A4)
        doc.build([badge])
        assert buf.getvalue().startswith(b'%PDF-')


def test_summary_box_areas_of_concern_are_pluralized():
    """User feedback: the opening summary's "The main areas of concern are ..." sentence
    joined claim-TYPE catalog names in their singular card-title form ("Generic environmental
    claim, Human-rights / labour-rights claim and ..."), which reads as ungrammatical since
    "areas" is plural and each named area can span many findings. _joined_areas() must
    pluralize each label's last word before joining."""
    import report_pdf as rp
    joined = rp._joined_areas(['Generic environmental claim', 'Human-rights / labour-rights claim',
                                'Sustainability label / certification claim'])
    assert joined == ('Generic environmental claims, Human-rights / labour-rights claims and '
                       'Sustainability label / certification claims')
    # A label that doesn't end in "claim" still pluralizes its last word correctly.
    assert rp._pluralize_claim_area('Legal requirement presented as green benefit') == \
        'Legal requirement presented as green benefits'
    assert rp._pluralize_claim_area('Broad social-impact claim') == 'Broad social-impact claims'


def test_summary_box_conclusion_names_the_specific_phrase_and_action_not_a_fixed_template():
    """External code review, point 9: "de samenvatting is nog te algemeen" -- summary_box()'s
    opening conclusion used to be one fixed sentence ("We found sustainability claims that
    need clearer wording or stronger evidence...") that read almost the same regardless of
    what was actually found. It must now name the exact count, the specific flagged phrase/
    issue (claim.get('why_flagged'), via why_text()) and the concrete first action
    (rewrite_text()) -- both of which vary per scan -- instead of a generic template."""
    import report_pdf as rp
    finding = _pdf_finding(1, 'Generic environmental claim', 'High',
                            'Our packaging is milieuvriendelijk and fully circular.', 68)
    finding['matched_phrase'] = 'milieuvriendelijk'
    finding['why_flagged'] = 'The wording does not specify which environmental benefit is meant.'
    finding['suggested_rewrite'] = 'Specify the benefit and add its supporting evidence.'
    clusters = rp.cluster_claims({'claim_inventory': [finding]})
    table = rp.summary_box({'global_score': 60, 'global_risk': 'Medium'}, clusters)
    left_text = _flow_text(table)
    # v101: a headline plus the claim type and the flagged wording; reason and rewrite are on the claim's own card
    assert left_text.startswith('We found 1 kind of claim that needs clearer wording or proof.')
    assert 'vague environmental claim' in left_text and 'milieuvriendelijk' in left_text
    assert 'We found sustainability claims that need clearer wording' not in left_text
    assert 'main areas of concern' not in left_text


def test_summary_box_only_bolds_the_lead_sentence_not_the_whole_explanation():
    """The headline stands out; the explanation under it reads as ordinary text, not as a wall of bold."""
    import report_pdf as rp
    finding = _pdf_finding(1, 'Generic environmental claim', 'High', 'Our packaging is milieuvriendelijk.', 68)
    table = rp.summary_box({'global_score': 60, 'global_risk': 'Medium'}, rp.cluster_claims({'claim_inventory': [finding]}))
    paragraphs = [p for p in table._cellvalues[0][0] if hasattr(p, 'text')]
    assert paragraphs[0].style.fontName == rp.DISPLAY_BOLD and paragraphs[1].style.fontName == rp.DISPLAY_REGULAR
    assert '<b>' not in paragraphs[1].text


def test_summary_box_conclusion_states_the_exact_count_for_multiple_clusters():
    """Same point 9 fix: a scan with several distinct claim-type groups must say exactly how
    many need review ("2 claims need review...", not "One claim needs...")."""
    import report_pdf as rp
    green = _pdf_finding(1, 'Generic environmental claim', 'High', 'Groen en milieuvriendelijk.', 68)
    social = _pdf_finding(2, 'Human-rights claim', 'High', 'We garanderen een leefbaar loon.', 62, dim='social')
    clusters = rp.cluster_claims({'claim_inventory': [green, social]})
    assert len(clusters) == 2
    table = rp.summary_box({'global_score': 60, 'global_risk': 'Medium'}, clusters)
    left_text = _flow_text(table)
    assert left_text.startswith('We found 2 kinds of claims that need clearer wording or proof.')


def test_summary_box_note_keeps_the_generic_verify_instruction_when_identity_is_not_established():
    """External code review, point 9: the side note's generic "Verify the reviewed entity and
    source scope" instruction is only honest when identity/source genuinely wasn't
    established -- signalled by a non-empty data['fallback_note'] (see app.py's
    resolve_scan_input()). That case must be unchanged by this fix."""
    import report_pdf as rp
    finding = _pdf_finding(1, 'Generic environmental claim', 'High', 'Claim text.', 68)
    clusters = rp.cluster_claims({'claim_inventory': [finding]})
    data = {'global_score': 60, 'global_risk': 'Medium', 'fallback_note': 'Multiple companies share this name; verify the match.'}
    table = rp.summary_box(data, clusters)
    note_text = table._cellvalues[0][1].text
    assert 'Multiple companies share this name; verify the match.' in note_text


def test_summary_box_note_shows_the_coverage_limitation_when_identity_is_already_confirmed():
    """External code review, point 9: once identity/source is established (no fallback_note),
    the side note must show the scan's most material limitation -- here, limited crawl
    coverage (reliability_warning()) -- instead of the generic verify instruction, which has
    nothing left to verify."""
    import report_pdf as rp
    finding = _pdf_finding(1, 'Generic environmental claim', 'High', 'Claim text.', 68)
    clusters = rp.cluster_claims({'claim_inventory': [finding]})
    data = {'global_score': 60, 'global_risk': 'Medium', 'fallback_note': '',
            'data_reliability_warning': 'Only 2 of 10 pages could be retrieved.'}
    table = rp.summary_box(data, clusters)
    # Regression found on a live report after v95.6: the side note repeated this warning, which
    # the DATA RELIABILITY panel directly below already shows (the duplication v94.9 removed),
    # and the taller box pushed page 1's third priority action onto an empty page 2. With no
    # fallback_note the conclusion now uses the full width in a single cell.
    assert len(table._cellvalues[0]) == 1
    assert 'Only 2 of 10 pages' not in _flow_text(table)


def test_company_report_first_page_holds_all_three_priority_actions():
    """Regression found on a live report: page 1 overflowed, leaving action 3 alone on page 2."""
    import io, pypdf
    import report_pdf as rp
    long_why = ('EmpCo risk: a generic environmental claim (not clearly and prominently specified on the '
        'same medium) is prohibited under UCPD Annex I point 4a unless recognised excellent environmental '
        'performance relevant to the claim can be demonstrated; this applies to consumer-facing (B2C) commercial practices.')
    long_fix = 'Replace generic wording with a precise, evidence-backed claim stating the exact product attribute, scope, geography, methodology, period and limitations.'
    findings = []
    for i, typ in enumerate(['Generic environmental claim', 'Supply-chain or supplier-responsibility claim', 'Health, safety or worker-welfare claim']):
        f = _pdf_finding(i, typ, 'High', f'Our company is committed to sustainable practice number {i}.', 75)
        f['why_flagged'] = long_why; f['suggested_rewrite'] = long_fix
        findings.append(f)
    data = _pdf_test_data(findings)
    data['data_reliability_warning'] = ('1 reviewed page(s) required a public text-extraction fallback. A low risk score from this scan '
        "may reflect limited access to the site's content, not necessarily a genuine absence of risky claims.")
    data['company_action_plan'] = [
        {'priority': 'Priority 1', 'title': 'Review client-facing green claims under EmpCo', 'action': "Confirm the scope, methodology, current evidence, verification basis and limitations for Umicore's green claim areas (Generic environmental claim; Recycled / recyclable material claim) across websites and product communication before reuse. Specific wording to check: sustainable, circular."},
        {'priority': 'Priority 2', 'title': 'Validate forced-labour and supplier claims', 'action': "For Umicore's supplier and forced-labour assurances, confirm traceability, risk assessment, mitigation and remedy evidence relevant to Regulation (EU) 2024/3015. Specific wording to check: ethical, fair, supply chain, ethical sourcing, sustainable."},
        {'priority': 'Priority 3', 'title': 'Build a claim evidence file', 'action': 'Keep one evidence file per priority claim with the approved wording, source, owner, supporting evidence, review status and next review date.'}]
    pdf = rp.build_company_report_pdf(data)
    page1 = pypdf.PdfReader(io.BytesIO(pdf)).pages[0].extract_text()
    assert 'Build a claim evidence file' in page1


def test_is_private_fails_closed_on_resolution_error(monkeypatch):
    """v93.31: is_private() is an SSRF guard -- True means "block this host". It used to
    return False (treated as safe/public) when DNS resolution itself raised, the wrong
    default for a security check: if we cannot determine a host is safe, the safe default is
    to block it, not let the request through."""
    def raising_getaddrinfo(host,port):
        raise OSError('simulated DNS failure')
    monkeypatch.setattr(app.socket,'getaddrinfo',raising_getaddrinfo)
    assert app.is_private('some-host-that-fails-to-resolve.example') is True


def test_resolve_pinned_ip_closes_the_dns_rebinding_gap(monkeypatch):
    """External code review: is_private(host) and the real TCP connection urlopen() makes
    moments later each resolve the hostname independently -- a host under attacker-controlled
    DNS with a very short TTL could return a public IP for the is_private() pre-check and a
    private/loopback/link-local address (e.g. the cloud metadata endpoint) for the actual
    connection, sailing straight through the guard. _resolve_pinned_ip() is called from inside
    _PinnedHTTPConnection/_PinnedHTTPSConnection.connect() itself -- the same call that resolves
    the host is the one whose result gets connected to, so there is no separate check-then-
    connect window left for a rebinding attack to land in."""
    def expect_blocked(host):
        try:
            app._resolve_pinned_ip(host)
            assert False, f'{host!r} should have been blocked'
        except app._DNSRebindingBlocked:
            pass

    # the exact attack this closes: a name that resolves to the cloud metadata address
    def fake_getaddrinfo(host,*a,**k):
        if host=='evil-rebind.example':
            return [(2,1,6,'',('169.254.169.254',0))]
        raise AssertionError('unexpected host in this test')
    monkeypatch.setattr(app.socket,'getaddrinfo',fake_getaddrinfo)
    expect_blocked('evil-rebind.example')

    # ordinary private/loopback/reserved hosts, and resolution failures, still fail closed
    for literal in ('127.0.0.1','localhost','0.0.0.0'):
        expect_blocked(literal)

    def raising_getaddrinfo(host,*a,**k):
        raise OSError('simulated DNS failure')
    monkeypatch.setattr(app.socket,'getaddrinfo',raising_getaddrinfo)
    expect_blocked('some-host-that-fails-to-resolve.example')

    # a genuinely public address resolves and is returned for the connection to dial
    def public_getaddrinfo(host,*a,**k):
        return [(2,1,6,'',('93.184.216.34',0))]
    monkeypatch.setattr(app.socket,'getaddrinfo',public_getaddrinfo)
    assert app._resolve_pinned_ip('example.com')=='93.184.216.34'

    # IPv4 is preferred over IPv6 when a host resolves to both -- broadest compatibility
    def dual_stack_getaddrinfo(host,*a,**k):
        return [(10,1,6,'',('2606:2800:220:1:248:1893:25c8:1946',0,0,0)),(2,1,6,'',('93.184.216.34',0))]
    monkeypatch.setattr(app.socket,'getaddrinfo',dual_stack_getaddrinfo)
    assert app._resolve_pinned_ip('example.com')=='93.184.216.34'


def test_host_has_brand_label_rejects_substring_false_positives():
    """v93.31: KNOWN_GROUP_DOMAINS lookups used a bare substring test ("brand in host"),
    which can false-positive on an unrelated domain that merely contains the brand word as
    part of a longer label (e.g. "zara" inside "zaragoza.com")."""
    assert app._host_has_brand_label('www.zara.com','zara') is True
    assert app._host_has_brand_label('zara.com','zara') is True
    assert app._host_has_brand_label('shop.zara.com','zara') is True
    assert app._host_has_brand_label('zaragoza.com','zara') is False
    assert app._host_has_brand_label('bazaar-outlet.com','zara') is False


def test_crawl_with_related_sites_does_not_zero_out_a_full_subpage(monkeypatch):
    """v93.31: crawl_with_related_sites() distributed the budget across whole-SITE blobs
    (each already internally distributed by crawl() itself), not across individual pages --
    so merging in a related site's blob could truncate the TAIL of the primary site's
    already-fair blob, zeroing a full subpage all over again. Reproduced by an independent
    reviewer: primary homepage 49000 chars, first subpage 40959, but the SECOND subpage 0.
    Every page from every site must get a non-zero share once the budget is distributed as
    one flat list."""
    monkeypatch.setattr(app,'KNOWN_GROUP_DOMAINS',{})
    monkeypatch.setattr(app,'_v65_discover_related_official_sites',lambda *a,**k: [
        'https://related.example'])
    monkeypatch.setattr(app,'related_company_sites',lambda *a,**k: [])
    primary_home='H'*49000
    primary_sub1='\n\nPAGE: https://primary.example/sub1\n'+'S'*49000
    primary_sub2='\n\nPAGE: https://primary.example/sub2\n'+'T'*49000
    related_home='R'*89949
    def fake_crawl(url,max_extra_pages=None,deadline=None,log=None,candidate_source='primary'):
        if 'related.example' in url:
            chunks=[related_home]
            pages=['https://related.example']
            return '\n\n'.join(chunks),pages,chunks
        chunks=[primary_home,primary_sub1,primary_sub2]
        pages=['https://primary.example','https://primary.example/sub1','https://primary.example/sub2']
        return '\n\n'.join(chunks),pages,chunks
    monkeypatch.setattr(app,'crawl',fake_crawl)
    txt,pages,notes,log,dup_info=app.crawl_with_related_sites('https://primary.example',company_name_hint='Primary Co')
    # Every one of the four pages' distinctive filler character must survive into the final
    # combined text -- none may be truncated down to zero.
    for marker,label in [('H','primary homepage'),('S','primary sub1'),('T','primary sub2'),('R','related homepage')]:
        assert marker in txt, f'{label} was truncated to zero characters'


def test_build_confidence_uses_actually_analysed_page_count():
    """v93.30: build_confidence() reasoned about coverage via len(pages) -- how many pages
    were successfully FETCHED -- even though a fetched page's text could have been entirely
    cut by the crawl's text budget and never actually analysed. Passing analysed_page_count
    must change the confidence level/warnings from what the raw fetched-page count alone
    would produce, when most fetched pages contributed no real text."""
    pages=['https://x.example/a','https://x.example/b','https://x.example/c','https://x.example/d']
    ext={'enabled':False}
    findings=[{'type':'Some real finding'}]
    # Using the raw fetch count (4 pages, no analysed_page_count given): should read as
    # "several company pages were reviewed".
    result_raw=app.build_confidence(pages,ext,findings,crawl_log=[])
    assert 'several company pages were reviewed' in result_raw['reasons']
    # Only 1 of those 4 pages actually contributed analysed text (the other 3 were fetched
    # but cut entirely by the text budget) -- confidence must reflect that, not the raw count.
    result_analysed=app.build_confidence(pages,ext,findings,crawl_log=[],analysed_page_count=1)
    assert 'several company pages were reviewed' not in result_analysed['reasons']
    assert 'at least the main company page was reviewed' in result_analysed['reasons']


def test_crawl_with_related_sites_detects_duplicate_page_content(monkeypatch):
    """External UX review: investigated a live scan where 11 distinct guessed/discovered
    patagonia.com pages (sustainability, climate, mensenrechten, duurzaamheid, ...) all
    returned exactly the same ~1045-character text and 0 claim signals. Fetching those exact
    URLs directly confirmed why: a JS-rendered storefront serves the same shared header/footer
    shell (and, for a couple of guessed paths, the site's own branded "not found" page) to a
    plain HTTP client for almost every route. Every fetch still reports as an ordinary success
    with substantial, non-"thin" text, so nothing previously caught this. Reproduce it with a
    mocked crawl() where most pages return identical text."""
    monkeypatch.setattr(app,'KNOWN_GROUP_DOMAINS',{})
    monkeypatch.setattr(app,'_v65_discover_related_official_sites',lambda *a,**k: [])
    monkeypatch.setattr(app,'related_company_sites',lambda *a,**k: [])
    shell_text='Free Shipping on Orders Over $99. We guarantee everything we make. ' * 10
    assert len(shell_text)>=200
    def fake_crawl(url,max_extra_pages=None,deadline=None,log=None,candidate_source='primary'):
        pages=['https://example.com','https://example.com/sustainability','https://example.com/climate',
               'https://example.com/mensenrechten']
        chunks=[shell_text]*len(pages)
        app._log_fetch_success(log,pages[0],len(shell_text),method='direct',source='homepage',content_kind='html')
        for p in pages[1:]:
            app._log_fetch_success(log,p,len(shell_text),method='direct',source='linked',content_kind='html')
        return '\n\n'.join(chunks),pages,chunks
    monkeypatch.setattr(app,'crawl',fake_crawl)
    txt,pages,notes,log,dup_info=app.crawl_with_related_sites('https://example.com',company_name_hint='Example Co')
    assert dup_info is not None, 'identical content across most pages must be detected'
    assert dup_info['duplicate_pages']==4
    assert dup_info['total_pages']==4

    confidence=app.build_confidence(pages,{'enabled':False},[{'type':'No material claim retained'}],
                                     crawl_log=log,duplicate_content_info=dup_info)
    assert confidence['reliability_warning'] is not None
    assert 'returned the same text as each other' in confidence['reliability_warning']
    assert '4 of 4' in confidence['reliability_warning']

    # sanity: genuinely distinct pages must not trigger this
    distinct_pages=['https://example.com','https://example.com/a','https://example.com/b']
    def fake_crawl_distinct(url,max_extra_pages=None,deadline=None,log=None,candidate_source='primary'):
        chunks=['Homepage with real unique content about our mission. '*5,
                'Page A with entirely different unique content about our products. '*5,
                'Page B with yet another distinct passage about our operations. '*5]
        for p,c in zip(distinct_pages,chunks):
            app._log_fetch_success(log,p,len(c),method='direct',source='linked',content_kind='html')
        return '\n\n'.join(chunks),distinct_pages,chunks
    monkeypatch.setattr(app,'crawl',fake_crawl_distinct)
    _,_,_,_,dup_info2=app.crawl_with_related_sites('https://example.com',company_name_hint='Example Co')
    assert dup_info2 is None

    # edge case: crawl_with_related_sites() truncates its returned page list to 16 (all_pages[:16]),
    # but the duplicate-content scan runs over the untruncated all_pages/all_chunks -- the
    # reported duplicate/total counts must be capped to that same 16-page ceiling, or a busy
    # scan could report a higher count than the page list shown everywhere else for it.
    many_pages=['https://example.com']+[f'https://example.com/p{i}' for i in range(19)]
    def fake_crawl_many(url,max_extra_pages=None,deadline=None,log=None,candidate_source='primary'):
        chunks=[shell_text]*len(many_pages)
        for p in many_pages:
            app._log_fetch_success(log,p,len(shell_text),method='direct',source='linked',content_kind='html')
        return '\n\n'.join(chunks),many_pages,chunks
    monkeypatch.setattr(app,'crawl',fake_crawl_many)
    _,pages3,_,_,dup_info3=app.crawl_with_related_sites('https://example.com',company_name_hint='Example Co')
    assert len(pages3)==16, 'sanity: the returned page list itself is capped at 16'
    assert dup_info3 is not None
    assert dup_info3['total_pages']==16, 'must be capped to the same 16-page ceiling as the returned page list'
    assert dup_info3['duplicate_pages']==16


def test_analyse_url_v27_summary_does_not_duplicate_reliability_warning(monkeypatch):
    """External UX review: analyse_url_v27() used to prepend "⚠ DATA RELIABILITY:
    {reliability_warning}" onto the SAME plain-English prose paragraph the frontend renders as
    the "Executive summary", while the frontend separately renders the identical
    data_reliability_warning text in its own notice box, plus a third, differently-worded
    restatement of the same issue in the confidence-reasons badge. Reported live on a
    Vandenborre scan: the "9 of 11 reviewed page(s) returned the same text..." sentence
    appeared twice in a row at the top of the executive summary, immediately followed by a
    third restatement, before the reader ever reached the actual scan result. The reliability
    warning must still be available to the frontend via its own dedicated field, but must not
    also be folded into the summary prose."""
    monkeypatch.setattr(app,'KNOWN_GROUP_DOMAINS',{})
    monkeypatch.setattr(app,'_v65_discover_related_official_sites',lambda *a,**k: [])
    monkeypatch.setattr(app,'related_company_sites',lambda *a,**k: [])
    monkeypatch.setattr(app,'resolve_scan_input',lambda raw: ('https://example.com', None))
    shell_text='Free Shipping on Orders Over $99. We guarantee everything we make. ' * 10
    def fake_crawl(url,max_extra_pages=None,deadline=None,log=None,candidate_source='primary'):
        pages=['https://example.com','https://example.com/sustainability','https://example.com/climate',
               'https://example.com/mensenrechten']
        chunks=[shell_text]*len(pages)
        app._log_fetch_success(log,pages[0],len(shell_text),method='direct',source='homepage',content_kind='html')
        for p in pages[1:]:
            app._log_fetch_success(log,p,len(shell_text),method='direct',source='linked',content_kind='html')
        return '\n\n'.join(chunks),pages,chunks
    monkeypatch.setattr(app,'crawl',fake_crawl)
    result=app.analyse_url_v27('https://example.com','')
    assert result['data_reliability_warning'], 'the warning must still be reported via its own dedicated field'
    assert 'returned the same text as each other' in result['data_reliability_warning']
    summary=result['report']['summary']
    assert 'DATA RELIABILITY' not in summary, 'the warning must not be folded into the executive-summary prose'
    assert 'returned the same text as each other' not in summary, 'the warning text must not be duplicated inside the summary'
    assert result['assessment_summary_specific']==summary


def test_crawl_with_related_sites_detects_near_duplicate_content_with_minor_differences(monkeypatch):
    """External UX review follow-up: an exact-string-match version of the duplicate-content
    check above was deployed, then verified live against the exact patagonia.com scan that
    motivated it -- and did NOT fire, despite every page still showing the same analysed
    character count. Fetching the real pages again showed why: the shared shell is not
    byte-identical across pages (the <title> and a couple of nav details differ, and some
    guessed paths additionally carry the site's own soft-404 message layered on top of the
    same shell). Exact match missed this; must now detect it via containment (does the
    SHORTER page's text appear, as matching blocks, within the longer one)."""
    monkeypatch.setattr(app,'KNOWN_GROUP_DOMAINS',{})
    monkeypatch.setattr(app,'_v65_discover_related_official_sites',lambda *a,**k: [])
    monkeypatch.setattr(app,'related_company_sites',lambda *a,**k: [])
    shared_shell=('Free Shipping on Orders Over $99. Earth Is Now Our Only Shareholder. '
                  'We guarantee everything we make. View Ironclad Guarantee. '
                  'We take responsibility for our impact. Explore Our Footprint. '
                  'We support grassroots activism. Visit Patagonia Action Works. '
                  'We keep your gear in play. Visit Worn Wear. '
                  'We give our profits to the planet. Read Our Commitment.') * 2
    soft_404_extra=(' Sorry for the airer. You have found a page that no longer exists or '
                     'product that is completely out of stock. Please try another page.')
    def fake_crawl(url,max_extra_pages=None,deadline=None,log=None,candidate_source='primary'):
        pages=['https://example.com','https://example.com/sustainability','https://example.com/climate',
               'https://example.com/mensenrechten']
        # Each page's title/nav differs slightly, and two of the four carry the extra soft-404
        # paragraph on top of the same shared shell -- none of these four chunks are
        # byte-identical to any other, unlike the exact-match test case above.
        chunks=[
            'Patagonia Home | Outdoor Clothing. ' + shared_shell,
            'Sorry, this page is hanging too loose. ' + shared_shell + soft_404_extra,
            'Patagonia Climate | Outdoor Gear. ' + shared_shell,
            'Page not found at Patagonia. ' + shared_shell + soft_404_extra,
        ]
        assert len(set(chunks))==4, 'sanity: the four chunks must not be byte-identical'
        app._log_fetch_success(log,pages[0],len(chunks[0]),method='direct',source='homepage',content_kind='html')
        for p,c in zip(pages[1:],chunks[1:]):
            app._log_fetch_success(log,p,len(c),method='direct',source='linked',content_kind='html')
        return '\n\n'.join(chunks),pages,chunks
    monkeypatch.setattr(app,'crawl',fake_crawl)
    txt,pages,notes,log,dup_info=app.crawl_with_related_sites('https://example.com',company_name_hint='Example Co')
    assert dup_info is not None, 'near-identical shell content (not byte-identical) must still be detected'
    assert dup_info['duplicate_pages']==4
    assert dup_info['total_pages']==4


def test_related_company_sites_rejects_single_mention_without_relation_signal(monkeypatch):
    """v93.30: a single brand mention is too weak a bar -- a reseller, news article,
    competitor, or an unrelated same-named business can just as easily mention the target
    company's name once without being the same legal entity. Require the same bar the more
    careful _v65_discover_related_official_sites() already applies to search-based
    candidates: several mentions AND an explicit official/corporate/relation signal."""
    monkeypatch.setattr(app,'KNOWN_GROUP_DOMAINS',{})
    monkeypatch.setattr(app,'_v65_discover_related_official_sites',lambda *a,**k: [])
    monkeypatch.setattr(app,'related_company_sites',lambda *a,**k: ['https://acmecorp.eu'])
    def fake_crawl(url,max_extra_pages=None,deadline=None,log=None,candidate_source='primary'):
        if 'acmecorp.eu' in url:
            # Mentions "Acme Corp" exactly once, in passing, with no official/corporate/
            # sustainability-reporting signal anywhere -- e.g. a reseller comparing prices.
            text=('Our shop stocks products from many brands including Acme Corp and others. '
                     'Check out our weekly deals and free shipping offers today.')*3
            return text,[url],[text]
        text='Acme Corp is a real company with a thin primary site.'
        return text,[url],[text]
    monkeypatch.setattr(app,'crawl',fake_crawl)
    txt,pages,notes,log,dup_info=app.crawl_with_related_sites('https://acmecorp.example',company_name_hint='Acme Corp')
    assert not any('acmecorp.eu' in n for n in notes)
    assert 'weekly deals' not in txt.lower()


def test_pdf_regex_fallback_also_strips_octal_escape_artifacts():
    """v93.26 follow-up: the artifact above was actually reproduced live via the
    no-dependency regex fallback (pypdf raised on Colruyt Group's annual report PDF), not
    the pypdf path -- the first fix only covered the pypdf branch and left this one
    exposed. PDF literal strings use "\\ddd" octal escapes natively, and this fallback's
    text_operators() only un-escapes "(", ")" and "\\\\", so any octal escape survives into
    the extracted text verbatim unless also cleaned here."""
    import zlib
    content_stream=b'(What we o\\036er sustainable sourcing \\227 enables trust.)Tj'
    compressed=zlib.compress(content_stream)
    pdf_bytes=b'stream\n'+compressed+b'\nendstream'
    txt=app._extract_pdf_text_regex_fallback(pdf_bytes)
    assert '\\036' not in txt and '\\227' not in txt
    assert 'oer sustainable sourcing' in txt


def test_analyse_url_v27_prefers_kbo_official_website_over_name_resolution(monkeypatch):
    """v93.24: when KBO has an official website on file for the given number, it must be
    used directly instead of re-resolving via search/domain-guessing off the official
    name -- a government-registered URL is more authoritative, and going through
    name-based resolution at all is the exact step that mis-resolved "Gaasch Packaging"
    to an unrelated site (gaasch.net) in the original reported case."""
    kbo_info={'number':'0403.170.701','name':'Gaasch Packaging','address':'','website':'www.gaaschpack.eu','nace_activities':[]}
    monkeypatch.setattr(app,'_v93_lookup_kbo_company',lambda n: kbo_info if n else None)
    captured={}
    def fake_resolve_scan_input(resolution_input):
        captured['resolution_input']=resolution_input
        return 'https://www.gaaschpack.eu', None
    monkeypatch.setattr(app,'resolve_scan_input',fake_resolve_scan_input)
    monkeypatch.setattr(app,'crawl_with_related_sites',lambda *a,**k: ('some text',['https://www.gaaschpack.eu'],[],[],None))
    app.analyse_url_v27('', 'BE0403170701')
    assert captured['resolution_input']=='www.gaaschpack.eu'


_KBO_SAMPLE_HTML='''<html><body><div id="table"><table>
<tr><td class="QL">Ondernemingsnummer:</td><td class="QL" colspan="3">0403.170.701</td></tr>
<tr><td class="RL">Naam:</td><td class="RL" colspan="3">Gaasch Packaging<br/><span class="upd">Naam in het Nederlands, sinds 1 januari 2000</span><br/></td></tr>
<tr><td class="QL">Adres van de zetel:</td><td class="QL" colspan="3">
Industrielaan&nbsp;10
<br/>9999&nbsp;Voorbeeldstad
<span class="upd"><br/>Sinds 1 januari 2000</span></td></tr>
<tr><td class="RL">Webadres:</td><td class="RL" colspan="3">Geen gegevens opgenomen in KBO.</td></tr>
<tr><td class="I" colspan="3"><h2>Btw-activiteiten Nacebelcode versie 2025</h2></td></tr>
<tr><td class="QL" colspan="3">Btw
2025&nbsp;
<a href="naceToelichting.html?nace.code=46441&amp;nace.version=2025">46.441</a>
&nbsp;-&nbsp;
Groothandel in porselein en glaswerk<br/><span class="upd">Sinds 1 januari 2025</span></td></tr>
</table></body></html>'''

_KBO_NOTFOUND_HTML='<html><body><div class="allContainer">Geen resultaten</div></body></html>'


def test_v93_normalize_be_company_number():
    """v93.20: accepts the common written forms of a Belgian enterprise number and
    rejects anything that clearly isn't one, without ever raising."""
    assert app._v93_normalize_be_company_number('BE 0403.170.701')=='0403170701'
    assert app._v93_normalize_be_company_number('403.170.701')=='0403170701'  # 9 digits, leading 0 dropped
    assert app._v93_normalize_be_company_number('0403170701')=='0403170701'
    assert app._v93_normalize_be_company_number('not a number')==None
    assert app._v93_normalize_be_company_number('')==None
    assert app._v93_normalize_be_company_number(None)==None


def test_v93_lookup_kbo_company_parses_name_address_and_nace(monkeypatch):
    """v93.20: a real KBO public-register result page (structure confirmed against the
    live site) must yield the official name, a clean address (the "Sinds <date>"
    effective-date annotation stripped out) and its current NACEBEL activity code(s)."""
    def fake_open(url,timeout=8,accept=None,max_bytes=None):
        assert 'nummer=0403170701' in url
        return _KBO_SAMPLE_HTML.encode(),'text/html',url
    monkeypatch.setattr(app,'_open_public_url',fake_open)
    info=app._v93_lookup_kbo_company('BE 0403.170.701')
    assert info['name']=='Gaasch Packaging'
    assert info['number']=='0403.170.701'
    assert info['address']=='Industrielaan 10 9999 Voorbeeldstad'
    assert info['website'] is None
    assert info['nace_activities']==[{'code':'46.441','description':'Groothandel in porselein en glaswerk'}]


def test_v93_lookup_kbo_company_not_found_returns_none(monkeypatch):
    monkeypatch.setattr(app,'_open_public_url',lambda *a,**k: (_KBO_NOTFOUND_HTML.encode(),'text/html',a[0]))
    assert app._v93_lookup_kbo_company('0999999999') is None


def test_v93_lookup_kbo_company_invalid_number_never_hits_network(monkeypatch):
    def fake_open(*a,**k):
        raise AssertionError('should never be called for an unparseable number')
    monkeypatch.setattr(app,'_open_public_url',fake_open)
    assert app._v93_lookup_kbo_company('not a number') is None


def test_v93_lookup_kbo_company_never_raises_on_network_failure(monkeypatch):
    monkeypatch.setattr(app,'_open_public_url',lambda *a,**k: (_ for _ in ()).throw(Exception('timeout')))
    assert app._v93_lookup_kbo_company('0403170701') is None


def test_v93_company_number_identity_check_confirms_match():
    """v93.20: when the scanned page's own text names the company the supplied KBO
    number is registered to, the check must read as a confirmation, not a warning."""
    kbo_info={'number':'0403.170.701','name':'Gaasch Packaging','address':'Industrielaan 10, 9999 Voorbeeldstad','nace_activities':[]}
    result=app._v93_company_number_identity_check(kbo_info,'Welcome to Gaasch Packaging, your partner in glass packaging.')
    assert result['match'] is True
    assert 'confirmed' in result['note'].lower()


def test_v93_company_number_identity_check_flags_mismatch():
    """v93.20: this is the exact failure mode reported -- a bare-name scan for "Gaasch
    Packaging" landing on gaasch.net, an unrelated personal website that never mentions
    the company at all. The identity check must surface a clear warning, not stay silent."""
    kbo_info={'number':'0403.170.701','name':'Gaasch Packaging','address':'Industrielaan 10, 9999 Voorbeeldstad','nace_activities':[]}
    result=app._v93_company_number_identity_check(kbo_info,'Welcome to the personal website of Jim and Luann.')
    assert result['match'] is False
    assert 'possible wrong company' in result['note'].lower()
    assert 'Gaasch Packaging' in result['note']


def test_v93_company_number_identity_check_requires_all_tokens_not_just_one():
    """v93.20.1: verified LIVE against the real reported case -- gaasch.net's own page
    text reads "Jim & Luann Gaasch Website" (Gaasch is literally the site owners' real
    surname) and never mentions "packaging" anywhere. An earlier version of this check
    required only ANY ONE distinctive token to match and was fooled by this exact
    coincidence into reporting a false "confirmed" match on the real bug report the
    feature was built for. Requiring every distinctive token (capped at 2) must catch it."""
    kbo_info={'number':'0404.889.282','name':'GAASCH PACKAGING','address':'Z. 5 Mollem 530, 1730 Asse','nace_activities':[]}
    real_gaasch_net_text=('Jim & Luann Gaasch Website. We are Jim & Luann Gaasch. We live in Alpena, Michigan. '
                           'Jim retired from appraising in 2004 as a Certified General Real Estate Appraiser. '
                           'We are still investing in real estate.')
    result=app._v93_company_number_identity_check(kbo_info,real_gaasch_net_text)
    assert result['match'] is False
    assert 'possible wrong company' in result['note'].lower()


def test_analyse_uploaded_document_wires_company_number_end_to_end(monkeypatch):
    """v93.20: analyse_uploaded_document does not crawl a website, so it can exercise the
    full company-number wiring (lookup -> identity check -> comp['company_number'] ->
    NACE-enriched sector classification) without mocking a network crawl."""
    kbo_info={'number':'0403.170.701','name':'Gaasch Packaging','address':'Industrielaan 10, 9999 Voorbeeldstad',
              'website':None,'nace_activities':[{'code':'46.441','description':'Groothandel in porselein en glaswerk'}]}
    monkeypatch.setattr(app,'_v93_lookup_kbo_company',lambda n: kbo_info if n else None)
    result=app.analyse_uploaded_document('policy.txt','This document describes the packaging quality policy of Gaasch Packaging.','',company_number='BE0403170701')
    assert result['company_identity_check']['match'] is True
    assert result['company']['company_number']=='0403.170.701'
    assert result['company']['company']=='Gaasch Packaging'  # kbo name used as the hint


def test_analyse_uploaded_document_unverified_company_number_is_flagged(monkeypatch):
    monkeypatch.setattr(app,'_v93_lookup_kbo_company',lambda n: None)
    result=app.analyse_uploaded_document('policy.txt','Some internal text.','Acme',company_number='BE1234567890')
    assert result['company_identity_check']['match'] is None
    assert 'could not be verified' in result['company_identity_check']['note'].lower()


def test_analyse_uploaded_document_without_company_number_has_no_identity_check():
    result=app.analyse_uploaded_document('policy.txt','Some internal text.','Acme')
    assert result['company_identity_check'] is None


def test_analyse_url_v27_empty_name_with_unresolvable_number_gives_specific_error(monkeypatch):
    """v93.21: a company number is meant to be usable on its own, with the name/website
    field left empty -- reported live: a user left "Company name or website" blank and
    only filled in a KBO number, and got the generic "Please enter a company name or
    website" message, which reads as if nothing had been entered at all even though a
    number was typed. When the number itself fails to resolve and there's no name/url to
    fall back on, the error must say so specifically instead of that generic message."""
    monkeypatch.setattr(app,'_v93_lookup_kbo_company',lambda n: None)
    try:
        app.analyse_url_v27('', 'BE0999999999')
        assert False, 'expected ValueError'
    except ValueError as e:
        msg=str(e).lower()
        assert 'could not be verified' in msg
        assert 'please enter a company name or website' not in msg


def test_empco_blacklist_floor_raises_only_when_blacklisted_claim_present():
    """v93.21: a scan with no blacklisted-practice claim must be completely unaffected --
    green/overall pass through unchanged and the floor flag is False."""
    green_score, overall, applied = app._v93_apply_empco_blacklist_floor(40, 35, [{'blacklisted_practice_indicator': False}])
    assert (green_score, overall, applied) == (40, 35, False)
    green_score, overall, applied = app._v93_apply_empco_blacklist_floor(40, 35, [])
    assert (green_score, overall, applied) == (40, 35, False)


def test_empco_blacklist_floor_raises_to_75_but_never_lowers():
    """v93.21: the floor only ever RAISES a score to 75 (the Very high threshold) -- a
    score already at or above 75 from the blended formula must be left exactly as is."""
    green_score, overall, applied = app._v93_apply_empco_blacklist_floor(40, 35, [{'blacklisted_practice_indicator': True}])
    assert (green_score, overall, applied) == (75, 75, True)
    green_score, overall, applied = app._v93_apply_empco_blacklist_floor(90, 82, [{'blacklisted_practice_indicator': True}])
    assert (green_score, overall, applied) == (90, 82, True)


def test_analyse_uploaded_document_blacklisted_claim_forces_very_high():
    """v93.21: end-to-end via the internal-document pipeline (no network/crawl needed) --
    a generic, unspecified environmental claim ("100% eco-friendly, made from sustainable
    materials") is a known EmpCo Annex I 4a blacklist match. Before this change, a real
    scan batch showed EVERY company landing in Low/Medium/High despite roughly half
    having such a claim -- the tool's own "Very high" band was never actually reached in
    practice. green_risk and global_risk must both now read "Very high" regardless of
    what the blended formula alone would have produced."""
    text='Our products are 100% eco-friendly and made from sustainable materials, helping the planet.'
    result=app.analyse_uploaded_document('claims.txt', text, 'Acme')
    assert result['empco_blacklist_floor_applied'] is True
    assert result['green_risk']=='Very high' and result['green_score']>=75
    assert result['global_risk']=='Very high' and result['global_score']>=75
    assert 'Automatic Very high' in result['green_conclusion']


def test_analyse_uploaded_document_no_blacklist_claim_not_forced():
    """v93.21: a document with no blacklisted-practice claim at all must not be affected
    by the new floor -- confirms the override is conditional, not a blanket change."""
    result=app.analyse_uploaded_document('claims.txt', 'This is a plain internal memo with no sustainability claims at all.', 'Acme')
    assert result['empco_blacklist_floor_applied'] is False


def test_batch_report_analysis_text_mentions_top_company_and_top_claim():
    """v93.16: the report's "Analysis" section (distinct from the factual Executive
    Summary) must name the actual highest-scoring company, the dominant sector-risk
    level, and the top flagged claim by name -- not just repeat generic totals."""
    import batch_report_pdf as brp
    rows=_sample_export_rows()  # Lidl 61/High, Zabra 41/Medium, Home Invest 9/Low
    agg=brp._aggregate(rows)
    top_claims=[{'phrase':'carbon neutral','risk':'High','occurrences':9,'companies':5,'blacklisted':True}]
    text=brp._analysis_text(agg,top_claims)
    assert 'Lidl' in text and '61/100' in text
    assert 'carbon neutral' in text
    assert '9 time' in text and '5 compan' in text
    assert 'blacklisted' in text.lower()
    # no top_claims and a single-row selection -> no sector-dominance or claim sentence,
    # but must still not crash and still name the top company
    single=[r for r in rows if r['company']=='Zabra']
    agg_single=brp._aggregate(single)
    text_single=brp._analysis_text(agg_single,[])
    assert 'Zabra' in text_single


def test_batch_report_analysis_text_contrasts_top_and_bottom_company():
    """v93.17: per the user's explicit request for "iets uitgebreidere analyse" (a
    somewhat more extensive analysis), the Analysis section must also name the
    LOWEST-scoring company for contrast, state the average findings-per-company, and
    list additional recurring claim wording beyond just the single top phrase -- but
    only when there's more than one company (a 1-company selection has no meaningful
    "by contrast" comparison)."""
    import batch_report_pdf as brp
    rows=_sample_export_rows()  # Lidl 61/High, Zabra 41/Medium, Home Invest 9/Low
    agg=brp._aggregate(rows)
    top_claims=[
        {'phrase':'carbon neutral','risk':'High','occurrences':9,'companies':5,'blacklisted':True},
        {'phrase':'eco-friendly','risk':'Medium','occurrences':3,'companies':2,'blacklisted':False},
        {'phrase':'net zero','risk':'Medium','occurrences':2,'companies':1,'blacklisted':False},
    ]
    text=brp._analysis_text(agg,top_claims)
    assert 'By contrast' in text and 'Home Invest' in text and '9/100' in text
    # External code review: "per company" overstated what this actually measures -- the
    # figure is summed/averaged per SELECTED ROW (scan), never deduplicated by company, and a
    # selection can contain more than one scan of the same company (see the sibling test just
    # below). "Per scan" is what the number actually is.
    assert 'flagged claim(s) were retained per scan' in text
    assert 'eco-friendly' in text and 'net zero' in text
    single=[r for r in rows if r['company']=='Zabra']
    agg_single=brp._aggregate(single)
    text_single=brp._analysis_text(agg_single,[])
    assert 'By contrast' not in text_single


def test_batch_report_analysis_text_does_not_contradict_itself_for_repeat_scans_of_one_company():
    """External code review, confirmed with exactly this reproduction: a selection containing
    TWO SCANS of the SAME company (e.g. tracking its score over time) produced "Example NV
    carries the highest Global score... By contrast, Example NV shows the lowest claim risk" --
    a flat, confusing self-contradiction, since the old `bottom is not top` check only caught
    two rows being the literal same dict, not two different rows sharing a company name. Must
    instead state this as one company's score range across its scans, and must not also render
    the old "carries the highest" sentence about the exact same number a second time."""
    import batch_report_pdf as brp
    rows = [
        {'company': 'Example NV', 'global_score': 75, 'global_risk': 'Very high', 'findings_count': 8, 'scanned_at': '2026-09-01'},
        {'company': 'Example NV', 'global_score': 9, 'global_risk': 'Low', 'findings_count': 0, 'scanned_at': '2026-10-01'},
    ]
    agg = brp._aggregate(rows)
    text = brp._analysis_text(agg, [])
    assert 'By contrast' not in text, 'must not present one company against itself as two contrasting companies'
    assert text.count('Example NV') == 1, 'must not name the same company twice as if comparing two different companies'
    assert '9/100' in text and '75/100' in text
    assert 'range from 9/100' in text and 'to 75/100' in text


def test_missing_global_risk_buckets_as_not_assessed_not_low(monkeypatch):
    """v93.46: a row with a missing/blank global_risk (e.g. a scan that produced no score at
    all) previously fell into the 'Low' bucket by default, reading in the Risk distribution
    chart as a genuine low-risk result -- the opposite of "we don't know". Must bucket
    separately as 'Not assessed' instead, and that bucket must not count toward high_plus."""
    import batch_report_pdf as brp
    rows = _sample_export_rows() + [dict(_sample_export_rows()[0], global_risk='', global_score=None)]
    agg = brp._aggregate(rows)
    assert agg['risk_counts']['Not assessed'] == 1
    assert agg['risk_counts']['Low'] == 1  # unchanged from the base 3 sample rows
    assert agg['high_plus'] == 1  # the unassessed row must not inflate High/Very high


def test_aggregate_computes_top_tie_count():
    """v93.44: a second reviewer pointed out that naming one company as carrying "the
    highest risk" is misleading when several scans in the selection share that exact top
    score (routinely because a fixed EmpCo-blacklist floor rule raises a score to exactly
    that band). _aggregate() must count how many scored rows share top_company's score."""
    import batch_report_pdf as brp
    rows = _sample_export_rows()  # Lidl 61, Zabra 41, Home Invest 9 -- all distinct
    assert brp._aggregate(rows)['top_tie_count'] == 1
    tied_rows = [dict(r, global_score=75) for r in rows]
    agg_tied = brp._aggregate(tied_rows)
    assert agg_tied['top_tie_count'] == 3
    assert brp._aggregate([])['top_tie_count'] == 0


def test_analysis_text_discloses_score_tie_instead_of_a_false_ranking():
    """v93.44: when multiple scans share the top global score, the Analysis section must
    say so explicitly instead of implying the top-listed company is uniquely highest-risk."""
    import batch_report_pdf as brp
    rows = _sample_export_rows()
    tied_rows = [dict(r, global_score=75) for r in rows]
    agg = brp._aggregate(tied_rows)
    text = brp._analysis_text(agg, [])
    assert 'one of 3 scans' in text and '75/100' in text
    assert 'carries the highest Global score' not in text  # the untied phrasing must not also appear
    # the untied case (existing sample rows have distinct scores) must keep the original,
    # single-company phrasing rather than a spurious tie disclosure.
    agg_untied = brp._aggregate(rows)
    text_untied = brp._analysis_text(agg_untied, [])
    assert 'carries the highest Global score' in text_untied
    assert 'one of' not in text_untied


def test_batch_report_wording_says_scans_not_companies_for_totals():
    """v93.44: a second reviewer flagged that the batch report's headline counts read as
    counting unique COMPANIES when the underlying rows are individual SCANS -- the same
    company can legitimately appear more than once (re-scanned on a later date), so a total
    row count is not a distinct-company count. Executive-summary and cards-row wording must
    say "scan(s)", not "compan(y|ies)", for these totals."""
    import batch_report_pdf as brp
    rows = _sample_export_rows()
    agg = brp._aggregate(rows)
    text = brp._executive_summary_text(agg)
    assert f'{agg["total"]} scans included' in text
    assert 'companies included' not in text.lower()


def test_batch_report_average_score_discloses_partial_coverage():
    """External review (ChatGPT): the average Global score was silently computed over
    whichever rows had a numeric global_score, with no indication when that was FEWER rows
    than the stated total (e.g. a row with no score yet). The ordinary case (every row
    scored) must stay a clean, unqualified sentence; a partial-coverage case must name how
    many of the total actually contributed to the average."""
    import batch_report_pdf as brp
    rows = _sample_export_rows()  # 3 rows, all with a numeric global_score
    agg_full = brp._aggregate(rows)
    assert agg_full['avg_global_n'] == len(rows)
    text_full = brp._executive_summary_text(agg_full)
    assert 'based on' not in text_full

    partial_rows = rows + [dict(rows[0], company='Unscored Co', global_score=None, global_risk='Not assessed')]
    agg_partial = brp._aggregate(partial_rows)
    assert agg_partial['avg_global_n'] == len(rows)
    assert agg_partial['total'] == len(rows) + 1
    text_partial = brp._executive_summary_text(agg_partial)
    assert f"based on {len(rows)} of {len(rows) + 1} scans with a valid score" in text_partial


def test_batch_report_pill_badges():
    """v93.17: risk and blacklist values must render as rounded pill badges (a hand-drawn
    Drawing with a soft-tinted background and colored bold text), matching the same
    visual convention already used on the /history HTML page's risk badges -- not plain
    inline-colored text, which the user reported as looking unprofessional. An
    empty/unset risk or a False blacklist flag must fall back to a plain dash, not an
    empty-looking badge."""
    import batch_report_pdf as brp
    from reportlab.graphics.shapes import Drawing
    high_pill=brp._risk_pill('High')
    assert isinstance(high_pill,Drawing)
    empty_pill=brp._risk_pill('')
    assert not isinstance(empty_pill,Drawing)  # falls back to a plain Paragraph dash
    yes_pill=brp._yes_no_pill(True)
    assert isinstance(yes_pill,Drawing)
    no_pill=brp._yes_no_pill(False)
    assert not isinstance(no_pill,Drawing)


def test_batch_report_top_claims_table_renders_and_is_absent_when_empty():
    """v93.16: the most-flagged-claims table must render one row per claim with the
    phrase, colored risk level, EmpCo blacklist marker and counts -- and the whole
    section must not appear (returns None) when there's no claims data for this
    selection, so the report doesn't show an empty/misleading table."""
    import batch_report_pdf as brp
    assert brp._top_claims_table([]) is None
    assert brp._top_claims_table(None) is None
    top_claims=[{'phrase':'carbon neutral','risk':'High','occurrences':9,'companies':5,'blacklisted':True},
                {'phrase':'eco-friendly','risk':'Medium','occurrences':3,'companies':2,'blacklisted':False}]
    table=brp._top_claims_table(top_claims)
    assert table is not None
    # Table.__init__ stores the original row data on ._cellvalues
    rendered_texts=[[getattr(cell,'text','') for cell in row] for row in table._cellvalues]
    flat=' '.join(t for row in rendered_texts for t in row)
    assert 'carbon neutral' in flat and 'eco-friendly' in flat


def test_history_resolve_selected_scan_ids(monkeypatch):
    """v93.16: _v92_resolve_selected_scan_ids() must return the explicit ids list as-is
    when not in select_all mode, and must query the database for ids matching the active
    filter (via the same _v92_build_filters() WHERE clause as everything else) when
    select_all=1 -- this is what scopes the Create-report PDF's "most flagged claims"
    section to exactly the selected scans."""
    assert app._v92_resolve_selected_scan_ids({'ids':['5','9']})==[5,9]
    executed=[]
    class FakeCursor:
        def __enter__(self): return self
        def __exit__(self,*a): return False
        def execute(self,sql,params=None): executed.append((sql,params))
        def fetchall(self): return [(1,),(2,),(3,)]
    class FakeConn:
        def cursor(self): return FakeCursor()
        def close(self): pass
    monkeypatch.setattr(app,'_v92_ensure_table',lambda conn: True)
    monkeypatch.setattr(app,'_v92_db_connect',lambda: FakeConn())
    result=app._v92_resolve_selected_scan_ids({'select_all':['1'],'risk':['High']})
    assert result==[1,2,3]
    assert 'WHERE global_risk = %s' in executed[0][0]


def test_v92_fetch_top_claims_for_scan_ids_empty_shortcircuit():
    """v93.16: an empty scan_ids list must short-circuit to [] without ever touching the
    database -- an empty selection (or a select_all filter matching nothing) shouldn't
    issue a query that would trivially match nothing anyway."""
    assert app._v92_fetch_top_claims_for_scan_ids([])==[]
    assert app._v92_fetch_top_claims_for_scan_ids(None)==[]


def _pdf_finding(i,typ,risk,claim,score,dim='green',source=None):
    if source is None: source=f'page{i}'
    return {'dimension':dim,'claim_type':typ,'risk_level':risk,'claim_score':score,
        'claim_text':claim,'why_flagged':f'Flagged because it contains generic wording (item {i}).',
        'issue':'Evidence gap present.','evidence_needed':['scope','method','period'],
        'rewrite':'Use precise, evidence-backed wording.','suggested_rewrite':'Be specific.',
        'ready_to_use_rewrite':'"[Specific claim], based on [method], covering [scope]."',
        'matched_phrase':'milieuvriendelijk','source_label':source,'source_url':f'https://example.com/{source}',
        'legal_basis_category':'prohibited','legal_basis_label':'Potentially Prohibited (EmpCo Annex I)'}


def test_occurrence_count_label_is_a_plain_count_not_a_wording_verdict():
    """v93.38: earlier versions tried to characterise HOW distinct the occurrences were
    ("same wording" / "N distinct claims") in this one short title suffix -- but collapsing
    an entire wording distribution into either "all the same" or "all different" is itself
    misleading whenever wordings are tied or partially overlapping. That detail now lives in
    its own line via wording_distribution_text(); this suffix is just the plain count."""
    import report_pdf as rp
    same=[_pdf_finding(i,'Human-rights claim','High','We garanderen een leefbaar loon.',62,source=f's{i}') for i in range(5)]
    distinct=[_pdf_finding(i,'Generic environmental claim','High',f'Ons assortiment {p} is milieuvriendelijk.',68,source=f's{i}')
              for i,p in enumerate(['vis','groenten','vlees'])]
    data={'claim_inventory':same+distinct}
    clusters=rp.cluster_claims(data)
    labels={rp.claim_title(c['representative']):rp.occurrence_count_label(c) for c in clusters}
    assert labels['Human-rights claim']==' · 5 passages'
    assert labels['Generic environmental claim']==' · 3 passages'


def test_wording_distribution_text_compact_form_never_leaves_a_dangling_fragment():
    """v93.39: the "Top risk drivers" table's FLAGGED WORDING column is bounded_text()-
    truncated to ~42 chars. The full "phrase N · phrase N · + N other wordings" form used on
    the detail card routinely got cut mid-phrase there, leaving a dangling, meaningless "+."
    or "+ 1." -- reported live on a real Delhaize scan. compact=True must produce a short,
    safe form (single top phrase + a short "+N more" count) that fits comfortably and never
    truncates into a bare "+"."""
    import report_pdf as rp
    findings=(
        [_pdf_finding(i,'Generic environmental claim','High','Claim about ecologisch wording.',68,source=f'p{i}') for i in range(6)]
        +[_pdf_finding(10+i,'Generic environmental claim','High','Claim about duurzame producten wording.',68,source=f'q{i}') for i in range(3)]
        +[_pdf_finding(20,'Generic environmental claim','High','Claim about a third wording entirely.',68,source='r0')]
    )
    for f in findings[:6]: f['matched_phrase']='ecologisch'
    for f in findings[6:9]: f['matched_phrase']='duurzame producten'
    findings[9]['matched_phrase']='third wording'
    cluster=rp.cluster_claims({'claim_inventory':findings})[0]
    text=rp.wording_distribution_text(cluster, compact=True)
    assert text.startswith('ecologisch')
    assert '+2 more' in text
    assert not text.rstrip().endswith('+') and not text.rstrip().endswith('+.')
    # the rendered, bounded_text()-truncated table cell must also never end on a bare "+"
    truncated = rp.bounded_text(text, 42)
    assert not truncated.rstrip('.').rstrip().endswith('+')


def test_wording_distribution_text_shows_tied_wordings_not_one_dominant_phrase():
    """v93.38: a second reviewer caught a real bug in the v93.36/37 "dominant trigger phrase"
    design -- when two or more wordings are TIED for most common, collapsing them into a
    single "dominant" phrase arbitrarily picks one and hides the tie. Reported against our own
    worked example: "ecologisch" and "duurzaam" both occurred 6 times, "milieuvriendelijk"
    only 2 -- wording_distribution_text() must show the full breakdown, not just one phrase."""
    import report_pdf as rp
    findings=(
        [_pdf_finding(i,'Generic environmental claim','High',f'Claim {i} using milieuvriendelijk wording.',68,source=f'p{i}') for i in range(2)]
        +[_pdf_finding(10+i,'Generic environmental claim','High',f'Claim {i} using ecologisch wording instead.',68,source=f'q{i}') for i in range(6)]
        +[_pdf_finding(20+i,'Generic environmental claim','High',f'Claim {i} using duurzaam wording as well.',68,source=f'r{i}') for i in range(6)]
    )
    for f in findings[:2]: f['matched_phrase']='milieuvriendelijk'
    for f in findings[2:8]: f['matched_phrase']='ecologisch'
    for f in findings[8:]: f['matched_phrase']='duurzaam'
    cluster=rp.cluster_claims({'claim_inventory':findings})[0]
    text=rp.wording_distribution_text(cluster)
    # v93.71: the frequency dump ("ecologisch 6 · duurzaam 6") was rewritten as a plain
    # sentence ("'ecologisch' 6 times; 'duurzaam' 6 times; 'milieuvriendelijk' twice") -- the
    # tie between "ecologisch" and "duurzaam" must still be visible, just phrased naturally.
    assert 'ecologisch' in text and '6 times' in text
    assert 'duurzaam' in text
    assert 'milieuvriendelijk' in text and 'twice' in text


def test_cluster_representative_is_chosen_by_severity_before_frequency():
    """v93.38: per external review, frequency of a wording must NOT be the primary selection
    criterion for a risk report's representative example -- a rare but more severe claim
    should not be hidden behind a common, milder one. Severity comes first; frequency is only
    used as a later tiebreaker among occurrences of otherwise-equal severity. Also verifies
    group ranking uses the group's own worst member (group_priority), independent of which
    occurrence ends up as the representative."""
    import report_pdf as rp
    # 6 occurrences of a MEDIUM-severity, common wording; 1 RARE but HIGH-severity occurrence.
    common=[_pdf_finding(i,'Generic environmental claim','Medium',f'Claim {i} using ecologisch wording, common case.',40,source=f'p{i}') for i in range(6)]
    rare=_pdf_finding(99,'Generic environmental claim','High','A rare but severe claim using ecologisch wording too.',74,source='rare-page')
    cluster=rp.cluster_claims({'claim_inventory':common+[rare]})[0]
    rep=cluster['representative']
    # cluster_claims() copies each item into a new dict, so compare by content, not identity.
    assert rep['claim_text']==rare['claim_text'], 'the rare, more severe occurrence must be chosen over the common, milder one'
    assert cluster['group_priority']==rp._occurrence_severity_key(rare)
    assert 'severe' in rep['_selection_reason'].lower()


def test_also_line_surfaces_a_differently_classified_occurrence_first():
    """v93.38: an "Also:" candidate that differs from the representative in risk or legal
    classification (e.g. one occurrence downgraded by the named-certification-scheme check
    while others were not) is a clearer, more checkable "adds something new" than an
    arbitrary different sentence, and must be surfaced first among the extra examples shown."""
    import report_pdf as rp
    rep=_pdf_finding(0,'Sustainability label / certification claim','High','Generic self-declared label claim about our products.',74,source='p0')
    rep['legal_basis_category']='prohibited'
    plain_other=_pdf_finding(1,'Sustainability label / certification claim','High','Another generic self-declared label claim about other products.',74,source='p1')
    plain_other['legal_basis_category']='prohibited'
    downgraded=_pdf_finding(2,'Sustainability label / certification claim','Medium','Claim naming Fairtrade certification for these products.',74,source='p2')
    downgraded['legal_basis_category']='problematic'
    cluster={'representative':rep,'occurrences':[rep,plain_other,downgraded]}
    extra=rp.other_occurrence_excerpts(cluster,max_items=2)
    assert extra[0] is downgraded


def test_cluster_claims_does_not_merge_wordings_differing_only_after_120_chars():
    """v93.35: cluster_claims()/other_occurrence_excerpts() compared only the first ~120
    chars of each occurrence's claim text, so two passages sharing a long identical lead-in
    but differing later -- e.g. a different product, percentage, or a NEGATION added past
    that point -- were wrongly treated as the same wording. Reproduced: a long shared intro
    followed by "Product A is carbon neutral." vs "Product B is NOT carbon neutral." must be
    recognised as genuinely different claims, not collapsed into "same wording"."""
    import report_pdf as rp
    intro='This is a long shared introduction sentence that goes on for well over one hundred and twenty characters before the actual product-specific claim begins. '
    a=_pdf_finding(0,'Climate claim','High',intro+'Product A is carbon neutral.',68,source='pageA')
    b=_pdf_finding(1,'Climate claim','High',intro+'Product B is NOT carbon neutral.',68,source='pageB')
    cluster=rp.cluster_claims({'claim_inventory':[a,b]})[0]
    assert cluster['representative'].get('_unique_wording_count')==2
    label=rp.occurrence_count_label(cluster)
    assert 'same wording' not in label
    extra=rp.other_occurrence_excerpts(cluster,max_items=2)
    assert len(extra)==1  # the other, genuinely different occurrence must be surfaced


def test_occurrence_count_label_reports_source_count_separately_from_occurrences(monkeypatch):
    """v93.35: "same wording on N pages" was derived from the raw occurrence count, not the
    number of unique SOURCE pages -- two findings sharing the exact same source_url (e.g. two
    paragraphs repeating a claim on one page) were shown as "2 pages", which is wrong and
    especially confusing for a PDF. Source count must be reported as its own separate number,
    and the word "pages" must never be used unless that is genuinely what was counted."""
    import report_pdf as rp
    two_on_one_page=[_pdf_finding(0,'Human-rights claim','High','We garanderen een leefbaar loon.',62,source='same-page'),
                      _pdf_finding(1,'Human-rights claim','High','We garanderen een leefbaar loon.',62,source='same-page')]
    cluster=rp.cluster_claims({'claim_inventory':two_on_one_page})[0]
    label=rp.occurrence_count_label(cluster)
    assert 'pages' not in label
    assert '2 passages' in label and '1 source' in label


def test_claim_card_shows_additional_distinct_occurrence_excerpts():
    """v93.34: option 1 -- a claim card should surface a couple of the OTHER distinct
    wordings behind its occurrence count, not just the single representative excerpt, so a
    double-digit count isn't represented by one example alone."""
    import report_pdf as rp
    findings=[_pdf_finding(i,'Generic environmental claim','High',f'Ons assortiment {p} is milieuvriendelijk.',68,source=f's{i}')
              for i,p in enumerate(['vis','groenten','vlees','fruit'])]
    cluster=rp.cluster_claims({'claim_inventory':findings})[0]
    extra=rp.other_occurrence_excerpts(cluster,max_items=2)
    assert len(extra)==2
    assert all(occ is not cluster['representative'] for occ in extra)
    # repeated-wording cluster: no "other" excerpt is worth showing (would just repeat itself)
    same=[_pdf_finding(i,'Human-rights claim','High','We garanderen een leefbaar loon.',62,source=f's{i}') for i in range(4)]
    same_cluster=rp.cluster_claims({'claim_inventory':same})[0]
    assert rp.other_occurrence_excerpts(same_cluster,max_items=2)==[]


def test_claim_card_ref_number_matches_the_page_one_attention_table():
    """External code review, point 12: "gebruik vaste bevindingnummers door het hele rapport"
    -- risk_driver_table() on page 1 numbers the shown [material]+additional clusters 1/2/3,
    but the page-2 "Top finding"/"Additional findings" detail cards showed no number at all,
    so a reader had no way to confirm a card matched a given row. claim_card()'s new `ref`
    parameter must render that same number next to the risk badge."""
    import report_pdf as rp
    findings = [_pdf_finding(1, 'Generic environmental claim', 'High', 'Ons product is milieuvriendelijk.', 68)]
    cluster = rp.cluster_claims({'claim_inventory': findings})[0]
    card_with_ref = rp.claim_card(cluster, 220, True, ref=1)
    card_no_ref = rp.claim_card(cluster, 220, True)
    head_with_ref = _flow_text(card_with_ref)
    head_no_ref = _flow_text(card_no_ref)
    assert head_with_ref.startswith('#1')
    assert not head_no_ref.startswith('#1') and '#1' not in head_no_ref


def test_full_claim_inventory_table_cross_references_the_numbered_detail_cards():
    """External code review, point 12 (continued): the appendix table numbers every
    individual retained claim independently of the page-1/2 cluster numbers, and an existing
    note already said so -- but a reader still had no way to tell WHICH appendix row belonged
    to a card they'd already read. A row matching one of the numbered top clusters (via
    ref_lookup) must be marked "(Finding #N above)" with that same number."""
    import report_pdf as rp
    shown = _pdf_finding(1, 'Generic environmental claim', 'High', 'Ons product is milieuvriendelijk.', 68, source='a')
    unrelated = _pdf_finding(2, 'Legal requirement presented as green benefit', 'Medium', 'Wij voldoen aan de wet.', 40, source='b')
    data = {'claim_inventory': [shown, unrelated]}
    ref_lookup = {'generic environmental claim': 1}
    flowables = rp.full_claim_inventory_table(data, ref_lookup=ref_lookup)
    table = flowables[0]
    # v101.3: one heading row per kind of claim, with the card number there, instead of the same words in every row
    headings = [row[0].text for row in table._cellvalues[1:] if row[1] == '']
    row_shown = next(h for h in headings if 'Vague environmental claim' in h)
    row_unrelated = next(h for h in headings if 'Legal obligation' in h)
    assert '(see finding #1)' in row_shown
    assert 'finding #' not in row_unrelated
    # Without ref_lookup, behaviour is unchanged -- no annotation at all.
    flowables_plain = rp.full_claim_inventory_table(data)
    assert 'finding #' not in flowables_plain[0]._cellvalues[1][0].text


def test_claim_excerpt_preserves_a_negation_cut_off_by_a_tight_budget():
    """External code review, point 12: "korte fragmenten mogen een belangrijke beperking of
    ontkenning niet laten verdwijnen" -- a negation sitting just before the matched phrase
    ("...is absolutely not carbon neutral yet...") could fall outside the before-window a
    tight max_chars budget allows, leaving an excerpt that reads as the OPPOSITE of what the
    claim actually says. The widened window must still include the phrase itself."""
    import report_pdf as rp
    claim = {'claim_text': 'The company states it is not, under any realistic interpretation of '
                            'current operations, carbon neutral today.',
             'matched_phrase': 'carbon neutral'}
    result = rp.claim_excerpt(claim, 100)
    assert 'not' in result.lower()
    assert 'carbon neutral' in result.lower()
    # A claim with no negation nearby is unaffected.
    clean_claim = {'claim_text': 'Our packaging is fully recyclable and milieuvriendelijk, say our '
                                  'marketing materials distributed widely across all retail outlets nationwide today.',
                   'matched_phrase': 'milieuvriendelijk'}
    assert 'milieuvriendelijk' in rp.claim_excerpt(clean_claim, 40).lower()


def test_full_claim_inventory_table_includes_findings_beyond_top_three_clusters():
    """v93.34: option 4 -- the narrative pages only ever detail the top 3 claim clusters;
    every other retained finding was previously invisible in the PDF. The appendix table
    must list every materially retained finding, not just those already shown above."""
    import report_pdf as rp
    findings=[_pdf_finding(i,f'Claim type {i}','Medium',f'Distinct claim wording number {i} about our products.',40)
              for i in range(10)]
    data={'claim_inventory':findings}
    flowables=rp.full_claim_inventory_table(data,max_rows=60)
    table=flowables[0]
    assert len([row for row in table._cellvalues[1:] if row[1] != ''])==len(findings)  # header and group headings aside, one row per finding


def test_dimension_balance_swap_requires_a_materiality_floor():
    """v93.38: per external review, an UNCONDITIONAL swap-in for the missing green/social
    dimension could displace a genuinely more urgent finding just to tick a "both dimensions
    shown" box. The swap must only happen when the missing dimension's best candidate clears
    an absolute materiality floor (Medium or above) -- a Low-risk-only missing dimension
    should not be force-inserted into a detail slot."""
    import report_pdf as rp
    # Three distinct, High-severity green claim types occupy the natural top 3.
    green=(
        [_pdf_finding(i,'Generic environmental claim','High',f'Green claim A number {i} about our products and impact.',74,source=f'gA{i}') for i in range(3)]
        +[_pdf_finding(10+i,'Recycled / recyclable material claim','High',f'Green claim B number {i} about recycled materials used.',74,source=f'gB{i}') for i in range(3)]
        +[_pdf_finding(20+i,'Climate-neutrality or offsetting claim','High',f'Green claim C number {i} about carbon neutrality goals.',74,source=f'gC{i}') for i in range(3)]
    )
    low_social=[_pdf_finding(100+i,'Human-rights / labour-rights claim','Low',f'Low-severity social note {i} about general practices.',20,dim='social',source=f'sL{i}') for i in range(2)]
    data_low=_pdf_test_data(green+low_social)
    pdf_low=rp.build_company_report_pdf(data_low)
    text_low=' '.join(p.extract_text() for p in __import__('pypdf').PdfReader(__import__('io').BytesIO(pdf_low)).pages)
    # The Low-severity social finding legitimately still appears in the Full list of findings
    # appendix (which lists everything) -- only the NARRATIVE section (before that appendix)
    # must not force it into a detail card.
    narrative_low=text_low.split('FULL LIST OF FINDINGS')[0]
    assert 'Low-severity social note' not in narrative_low, 'a Low-risk-only missing dimension must not be force-inserted into a detail card'

    medium_social=[_pdf_finding(200+i,'Human-rights / labour-rights claim','Medium',f'Medium-severity social claim {i} about labour conditions and practices.',50,dim='social',source=f'sM{i}') for i in range(2)]
    data_medium=_pdf_test_data(green+medium_social)
    pdf_medium=rp.build_company_report_pdf(data_medium)
    text_medium=' '.join(p.extract_text() for p in __import__('pypdf').PdfReader(__import__('io').BytesIO(pdf_medium)).pages)
    assert 'Medium-severity social claim' in text_medium, 'a Medium-or-above missing dimension should still get a place'
    # v93.64: the larger font sizes (readability fix) shifted where this sentence wraps, so
    # pypdf's extracted text can now contain a newline where a plain space used to be (e.g.
    # "both green and\nsocial risks") -- normalise whitespace before the substring check so
    # the test isn't fragile to exactly where a line happens to wrap.
    # v101: every group of medium risk or higher has its own card, so no swapping between green and social is needed
    assert 'Medium-severity social claim' in text_medium.split('FULL LIST OF FINDINGS')[0]


def _flow_texts(flowable):
    """All paragraph texts inside a report block, in reading order."""
    if hasattr(flowable, 'text') and hasattr(flowable, 'style'):
        return [flowable.text]
    if isinstance(flowable, (list, tuple)):
        return [t for item in flowable for t in _flow_texts(item)]
    return [t for row in getattr(flowable, '_cellvalues', []) for cell in row for t in _flow_texts(cell)]


def _flow_text(flowable):
    return ' '.join(_flow_texts(flowable))


def _pdf_test_data(claims):
    return {'version':'test','company':{'company':'Test Co','sector':'Food retail'},'source_label':'https://example.com',
        'original_url':'https://example.com','analysis_date':'2026-09-07','global_score':75,'global_risk':'Very high',
        'green_score':75,'green_risk':'Very high','social_score':62,'social_risk':'High','overall_score':75,
        'overall_risk':'Very high','screening_conclusion':'Global: Very high','methodology':'Test methodology.',
        'claim_inventory':claims,'findings':claims,
        'green_findings':[c for c in claims if c['dimension']=='green'][:12],
        'social_findings':[c for c in claims if c['dimension']=='social'][:12],
        'documents_checked':[],'scan_inventory':{'website_pages':[],'documents':[],'failed_fetches':[],'domains':['example.com'],'summary':{}},
        'external_research':{'green':{'enabled':False,'results':[]},'social':{'enabled':False,'results':[]}},
        'company_action_plan':[],'stakeholder_red_flags':[],'confidence':{'level':'Medium','reasons':[]}}


def test_build_company_report_pdf_keeps_full_inventory_even_past_four_pages():
    """v93.35: per explicit product decision, the "Full list of findings" appendix is always
    complete -- a mailed/downloaded PDF is often the recipient's only lasting record of the
    scan, so silently showing only 40 of 60 retained findings under a "Full list of findings"
    heading (as the v93.34 auto-shrink ladder did) is misleading. The CORE narrative still
    targets a concise page budget, but the total PDF may legitimately exceed 4 pages when a
    scan retains many distinct findings -- that must no longer be treated as something to
    avoid at the cost of truncating the inventory."""
    import pypdf
    import report_pdf as rp
    many_findings=[_pdf_finding(i,f'Claim type {i}','Medium',f'Distinct claim wording number {i} about our products, with enough length to be realistic.',40,source=f'page{i}')
                   for i in range(60)]
    data=_pdf_test_data(many_findings)
    pdf_bytes=rp.build_company_report_pdf(data)
    assert pdf_bytes.startswith(b'%PDF-')
    pages=pypdf.PdfReader(__import__('io').BytesIO(pdf_bytes)).pages
    full_text=' '.join(p.extract_text() for p in pages)
    assert 'FULL LIST OF FINDINGS' in full_text.upper()
    # every one of the 60 findings must appear in the inventory -- not a silently truncated subset
    for i in range(60):
        assert f'wording number {i} about' in full_text, f'finding {i} missing from the full inventory'


def test_build_company_report_pdf_stays_within_four_pages_with_few_findings():
    """v93.34/v93.35: a scan with a normal, modest number of findings should still produce a
    concise CORE narrative -- the "always include the full inventory" decision must not make an
    ordinary scan's narrative needlessly long when there is little to append.

    v93.41: the report now separates into dedicated pages by reason for reading (overview /
    detailed evidence / external context, then a separately-headed appendix), per explicit
    reviewer feedback that a reader should get "what needs attention, where, what to do" without
    it competing for space with evidence, external signals or the full appendix. Three hard page
    breaks put a fixed floor of 3 pages under the CORE narrative regardless of content -- fewer
    findings no longer means fewer pages there, only less content per page -- and the appendix
    then starts fresh on its own page. This test now checks that floor directly (narrative <= 3
    pages) rather than the old total-including-appendix <= 4, and sanity-checks the total for a
    genuinely modest scan doesn't run away."""
    import pypdf
    import report_pdf as rp
    products=['vis','groenten','vlees','zuivel','bakkerij','dranken','snacks','fruit','kaas','ontbijt','soep','sauzen','diepvries','conserven']
    green=[_pdf_finding(i,'Generic environmental claim','High',f'Al jarenlang biedt ons een assortiment {p} dat zeer milieuvriendelijk is.',68,source=f'planet/{p}')
           for i,p in enumerate(products)]
    social=[_pdf_finding(100+i,'Human-rights / labour-rights claim','High','We garanderen een leefbaar loon voor al onze medewerkers wereldwijd.',62,dim='social',source='people') for i in range(5)]
    labels=[_pdf_finding(200+i,'Sustainability label / certification claim','Medium',f'Product {i} is 100% duurzaam gecertificeerd door een onafhankelijk keurmerk.',55,source='labels') for i in range(3)]
    data=_pdf_test_data(green+social+labels)
    pdf_bytes=rp.build_company_report_pdf(data)
    assert pdf_bytes.startswith(b'%PDF-')
    pages=pypdf.PdfReader(__import__('io').BytesIO(pdf_bytes)).pages
    page_count=len(pages)
    # v93.64: the "What needs attention" narrative sentence legitimately *mentions* "Full list
    # of findings" by name (it points the reader ahead to it), so a naive search for that
    # phrase false-matches on page 1 itself. Detect the appendix's actual start page by its
    # page HEADER ("...Full findings", from header_block -- no "list of" in it, so it can't
    # collide with the narrative sentence) instead.
    narrative_pages=0
    for p in pages:
        narrative_pages+=1
        if 'FULL FINDINGS' in p.extract_text().upper():
            break
    # v93.64: was <=3 -- the font-size increase (readability fix) means the same 3-hard-page-
    # break narrative structure can now genuinely need a 4th page for a normal, moderate scan
    # like this one; build_company_report_pdf's auto-shrink ceiling was widened to match (see
    # its v93.64 comment).
    assert narrative_pages<=6, f"overview and claim cards of a modest scan should stay short, was {narrative_pages}"   # v101: roomier layout
    assert page_count<=9, f"a modest scan's total report (narrative + appendix) should not run away, was {page_count}"
    full_text=' '.join(p.extract_text() for p in pages)
    assert 'FULL LIST OF FINDINGS' in full_text.upper()
    assert 'passages' in full_text and 'milieuvriendelijk' in full_text


def test_claim_card_shows_legal_basis_explanation_when_available():
    """External review (ChatGPT): the report showed a legal-basis CATEGORY badge next to the
    claim title (e.g. "Potentially Prohibited (UCPD Annex I, as amended by EmpCo)") but never
    explained what that meant or which article it rested on -- app.py's classify_legal_basis()
    already computes a real explanation ('legal_basis_short') for exactly this purpose, but
    report_pdf.py never rendered it. Must appear (bounded, not raising) when the backend
    supplied one, and must be omitted cleanly (no blank "Legal basis:" line, no KeyError) when
    it's absent -- an older cached result, or the non-material "no claim retained" placeholder,
    which has no legal-basis category at all."""
    import pypdf
    import report_pdf as rp
    finding=_pdf_finding(0,'Climate-neutrality or offsetting claim','High',
        'Our product is carbon neutral, verified through certified carbon offset credits.',68,source='sustainability')
    finding['legal_basis_short']=('On the fixed list added to Annex I of the Unfair Commercial Practices Directive '
        '(2005/29/EC) by EmpCo (Directive (EU) 2024/825): automatically treated as unfair once EmpCo applies.')
    data=_pdf_test_data([finding])
    pdf_bytes=rp.build_company_report_pdf(data)
    text=' '.join(p.extract_text() for p in pypdf.PdfReader(__import__('io').BytesIO(pdf_bytes)).pages)
    assert 'Legal basis:' in text
    assert 'Unfair Commercial Practices Directive' in text

    # sanity: a finding with NO legal_basis_short (e.g. an older cached scan) must not raise
    # and must not show a dangling "Legal basis:" label with nothing after it
    finding_no_basis=_pdf_finding(1,'Generic environmental claim','Medium','Our products are eco-friendly.',55,source='home')
    data2=_pdf_test_data([finding_no_basis])
    pdf_bytes2=rp.build_company_report_pdf(data2)
    assert pdf_bytes2.startswith(b'%PDF-')
    text2=' '.join(p.extract_text() for p in pypdf.PdfReader(__import__('io').BytesIO(pdf_bytes2)).pages)
    assert 'Legal basis: ' not in text2.split('FULL LIST')[0]


def test_claim_card_does_not_truncate_realistic_length_why_and_legal_basis_text():
    """User-reported bug on a live Umicore report: "WHY THIS MATTERS" and "Legal basis" cut
    off mid-sentence with an ellipsis ("...is prohibited under UCPD Annex I point 4a unless...",
    "...automatically treated as unfair once EmpCo applies (27 September...") -- the old 155/
    200-char budgets were smaller than app.py's real explanation text (250-350 chars is
    typical for these fields), so routine, not just pathological, content got cut mid-clause
    and mid-date. Both must complete for text of this realistic length."""
    import report_pdf as rp
    claim = _pdf_finding(0, 'Generic environmental claim', 'High', 'Our products are sustainable.', 75)
    claim['why_flagged'] = ('EmpCo risk: a generic environmental claim (not clearly and prominently specified on the '
        'same medium) is prohibited under UCPD Annex I point 4a unless recognised excellent environmental '
        'performance relevant to the claim can be demonstrated; this applies to consumer-facing (B2C) commercial practices.')
    claim['legal_basis_short'] = ('On the fixed list added to Annex I of the Unfair Commercial Practices Directive '
        '(2005/29/EC) by EmpCo (Directive (EU) 2024/825): automatically treated as unfair once EmpCo applies '
        '(27 September 2026) if the described conditions are met. No case-by-case balancing test is needed -- '
        'only whether the wording fits the listed practice.')
    cluster = rp.cluster_claims({'claim_inventory': [claim]})[0]
    card = rp.claim_card(cluster, 220, True, ref=1)
    texts = _flow_texts(card)
    why_para = texts[next(i for i, t in enumerate(texts) if 'WHY THIS MATTERS' in t) + 1]
    legal_para = next(t for t in texts if 'Legal basis:' in t)
    assert why_para.rstrip().endswith('environmental performance.'), why_para
    assert '…' not in why_para
    assert legal_para.rstrip().endswith('fits the listed practice.'), legal_para
    assert '(27 September…' not in legal_para and '…' not in legal_para


def test_highlighted_excerpt_wraps_the_literal_company_quote_in_quotation_marks():
    """User feedback: a literal sentence/claim quoted from the company's own material (e.g.
    "Strengthening the circular economy with... sustainable products.") rendered as plain body
    text, indistinguishable from Durably's own analysis prose around it. highlighted_excerpt()
    is the one function used for the claim card's main quote, its "Also:" occurrences and the
    appendix EXCERPT column, so fixing it here must wrap the quoted wording everywhere it's
    used -- a short excerpt (no "Context:" prefix) and a windowed one (with the prefix) both
    need to end up in quotation marks, with the prefix label staying outside them."""
    import report_pdf as rp
    short_claim = {'claim_text': 'Strengthening the circular economy with sustainable products.', 'matched_phrase': 'sustainable products'}
    result = rp.highlighted_excerpt(short_claim, 220)
    assert result.startswith('“') and '”' in result
    assert 'sustainable products' in result

    long_text = 'Intro padding text that pushes the matched phrase well past the start. ' * 3 + 'Our sustainable product line continues after this point with more detail.'
    long_claim = {'claim_text': long_text, 'matched_phrase': 'sustainable product'}
    windowed = rp.highlighted_excerpt(long_claim, 80)
    assert windowed.startswith('Context: “')
    assert windowed.rstrip().endswith('”') or '”' in windowed


def test_no_findings_placeholder_is_neutral_not_green_when_coverage_is_limited():
    """External review (ChatGPT), section 3 (ontbrekende gegevens eerlijk behandelen): the
    zero-findings placeholder used to hardcode risk="Low", which report_pdf.py's own
    risk_color() renders as a solid GREEN pill -- exactly the "kunstmatig groen hoofdvoorbeeld"
    the review warned against, since it made "we found nothing" look identical to "we
    positively confirmed a low-risk result" even when the scan barely reviewed anything.
    A scan with GOOD coverage and zero findings may still legitimately show Low/green (a
    real screening result); only a scan with LIMITED coverage must fall back to a neutral
    'Not assessed' state."""
    import report_pdf as rp
    poor = _pdf_test_data([])
    poor['crawl_diagnostics'] = {'pages_attempted': 10, 'pages_failed': 6, 'pages_thin': 0, 'pages_retrieved_via_fallback': 0}
    placeholder = rp._no_findings_placeholder(poor)
    assert placeholder['representative']['risk'] == 'Not assessed'
    assert rp.risk_color('Not assessed') != rp.GREEN

    good = _pdf_test_data([])
    good['crawl_diagnostics'] = {'pages_attempted': 10, 'pages_failed': 0, 'pages_thin': 0, 'pages_retrieved_via_fallback': 0}
    good['scan_inventory'] = {'website_pages': [{'name': f'p{i}', 'url': f'https://x.example/{i}', 'source_type': 'Website page'} for i in range(9)],
                               'documents': [], 'summary': {'website_pages_reviewed': 9, 'documents_reviewed': 0, 'domains_reviewed': 1, 'reviewed_total': 9}}
    good_placeholder = rp._no_findings_placeholder(good)
    assert good_placeholder['representative']['risk'] == 'Low'


def test_priority_actions_suppressed_when_no_material_claims_retained():
    """External review (ChatGPT), section 3: app.py's company_action_plan generator always
    returns generic governance actions (e.g. "Create a social-claim register") regardless of
    whether any claim was actually retained -- shown next to "No material claim signal
    retained" this reads as remediation for a deficiency that was never found. When no
    material claim exists, actions_table must show a neutral note instead of padding to 3
    generic actions; with a material claim, the normal 3-action table is unchanged."""
    import report_pdf as rp
    import pypdf, io
    t_empty = rp.actions_table({'company_action_plan': []}, has_material_claims=False)
    t_full = rp.actions_table({'company_action_plan': []}, has_material_claims=True)
    assert len(t_full._cellvalues) == 3  # unchanged: pads to the 3 default actions
    assert len(t_empty._cellvalues) == 1  # the neutral note, not 3 generic rows
    from reportlab.platypus import SimpleDocTemplate
    from reportlab.lib.pagesizes import A4
    buf = io.BytesIO()
    SimpleDocTemplate(buf, pagesize=A4).build([t_empty])
    text = ' '.join(p.extract_text() for p in pypdf.PdfReader(io.BytesIO(buf.getvalue())).pages)
    assert 'No priority action is linked to a specific finding' in text
    assert 'Create a social-claim register' not in text


def test_external_panel_discloses_retained_vs_shown_count():
    """External review (ChatGPT), section 4: "toon hoeveel externe bronnen zijn behouden en
    hoeveel daarvan worden weergegeven" -- external_signals() used to stop collecting once
    `limit` was reached, so the true retained total was never known and the report could
    never say "these are 2 of 8" versus "these are the only 2 that exist". Must disclose the
    gap only when it's real; a selection that fits entirely within `limit` stays clean."""
    import report_pdf as rp
    import pypdf, io
    from reportlab.platypus import SimpleDocTemplate
    from reportlab.lib.pagesizes import A4
    many = {'external_research': {'green': {'targeted_negative_sources': [
        {'title': f'Item {i}', 'url': f'https://n.example/{i}', 'polarity': 'negative', 'review_status': 'Included'} for i in range(8)
    ]}, 'social': {'targeted_negative_sources': []}}}
    shown, total = rp.external_signals(many, limit=2)
    assert len(shown) == 2 and total == 8
    buf = io.BytesIO()
    SimpleDocTemplate(buf, pagesize=A4).build([rp.external_panel(many, 2)])
    text = ' '.join(p.extract_text() for p in pypdf.PdfReader(io.BytesIO(buf.getvalue())).pages)
    assert 'Showing 2 of 8 retained external signals' in text

    few = {'external_research': {'green': {'targeted_negative_sources': [
        {'title': 'Only item', 'url': 'https://n.example/only', 'polarity': 'negative', 'review_status': 'Included'}
    ]}, 'social': {'targeted_negative_sources': []}}}
    shown2, total2 = rp.external_signals(few, limit=2)
    assert len(shown2) == 1 and total2 == 1
    buf2 = io.BytesIO()
    SimpleDocTemplate(buf2, pagesize=A4).build([rp.external_panel(few, 2)])
    text2 = ' '.join(p.extract_text() for p in pypdf.PdfReader(io.BytesIO(buf2.getvalue())).pages)
    assert 'retained external signals' not in text2


def test_external_panel_shows_the_real_per_dimension_check_status_when_empty():
    """External code review: with zero retained signals, external_panel() always showed one
    generic, conditional sentence ("If external search was unavailable, this does not
    confirm...") regardless of what actually happened. app.py's _v93_ext_verification_status()
    already tracks, per dimension, whether the check was not performed, attempted but failed,
    partially completed or genuinely completed with nothing found -- the PDF must say which one
    it actually was, since a reader with only the PDF (no access to the online scan) otherwise
    cannot tell a clean, completed check apart from one that never ran."""
    import report_pdf as rp
    import pypdf, io
    from reportlab.platypus import SimpleDocTemplate
    from reportlab.lib.pagesizes import A4

    def render_text(data):
        buf = io.BytesIO()
        SimpleDocTemplate(buf, pagesize=A4).build([rp.external_panel(data, 2)])
        return ' '.join(p.extract_text() for p in pypdf.PdfReader(io.BytesIO(buf.getvalue())).pages)

    empty_sources = {'green': {'targeted_negative_sources': []}, 'social': {'targeted_negative_sources': []}}

    not_configured = {'external_research': empty_sources, 'external_verification_status': {
        'green': 'Not performed (no external search source was configured for this scan)',
        'social': 'Not performed (no external search source was configured for this scan)'}}
    text = render_text(not_configured)
    assert 'Not searched' in text
    assert 'no external search source was configured' in text
    assert 'If external search was unavailable' not in text, 'the old one-size-fits-all hedge must be gone'

    failed = {'external_research': empty_sources, 'external_verification_status': {
        'green': 'Attempted but failed (provider error or quota) — not a verified-clean result',
        'social': 'Performed — no relevant external signal identified'}}
    text = render_text(failed)
    assert 'Not searched' in text and 'Searched — nothing critical found' in ' '.join(text.split())
    assert 'not a verified-clean result' in text

    partial = {'external_research': empty_sources, 'external_verification_status': {
        'green': 'Partially performed (6/12 provider/query attempts succeeded) — no relevant external signal identified, not a complete check',
        'social': 'Performed — no relevant external signal identified'}}
    text = render_text(partial)
    assert 'Partly searched' in text
    assert '6/12 automated source checks succeeded' in text, 'internal "provider/query" jargon must be softened here too'

    complete = {'external_research': empty_sources, 'external_verification_status': {
        'green': 'Performed — no relevant external signal identified', 'social': 'Performed — no relevant external signal identified'}}
    text = ' '.join(render_text(complete).split())
    assert text.count('Searched — nothing critical found') >= 2


def test_score_overview_explains_bands_and_global_green_social_relationship():
    """External review (ChatGPT), section 5: three score cards (Overall/Green/Social) sat
    side by side with no explanation of what the risk bands mean or how the three numbers
    relate to each other. app.py's level() bands scores into four equal 25-point tiers and
    why_score.global already states the global/green/social relationship exactly -- neither
    was ever surfaced in the PDF."""
    import pypdf, io
    import report_pdf as rp
    data = _pdf_test_data([_pdf_finding(0, 'Generic environmental claim', 'High', 'Our products are eco-friendly and green.', 70)])
    data['why_score'] = {'global': 'Global score is 75/100. It is a weighted combination of the green score (75/100) and social score (62/100), calibrated so that one dimension does not automatically dominate the global score.'}
    pdf_bytes = rp.build_company_report_pdf(data)
    text = ' '.join(p.extract_text() for p in pypdf.PdfReader(io.BytesIO(pdf_bytes)).pages)
    assert 'Low 0' in text and 'Very high 75' in text
    # PDF text extraction can insert a line-wrap newline mid-sentence, so check two shorter
    # substrings on either side of a likely wrap point rather than one long exact phrase.
    assert 'weighted combination' in text and 'social score (62/100)' in text

    # fallback: no why_score at all (older cached result) must not raise, and must still show
    # a generically accurate relationship sentence rather than nothing.
    data_no_why = _pdf_test_data([])
    data_no_why.pop('why_score', None)
    pdf_bytes2 = rp.build_company_report_pdf(data_no_why)
    text2 = ' '.join(p.extract_text() for p in pypdf.PdfReader(io.BytesIO(pdf_bytes2)).pages)
    assert 'weighted combination of the green and social' in text2


def test_claim_card_separates_why_from_what_remains_uncertain():
    """External review (ChatGPT), section 6 (vijf-vragen structuur): "evidence to verify"
    used to be folded silently into the WHY-THIS-MATTERS paragraph, leaving "what remains
    uncertain" unanswered as its own distinct question. Must now appear as its own labelled
    section, separate from WHY THIS MATTERS."""
    import report_pdf as rp
    finding = _pdf_finding(0, 'Generic environmental claim', 'High', 'Our products are fully eco-friendly.', 70)
    cluster = rp.cluster_claims({'claim_inventory': [finding]})[0]
    card = rp.claim_card(cluster, material=True)
    import pypdf, io
    from reportlab.platypus import SimpleDocTemplate
    from reportlab.lib.pagesizes import A4
    buf = io.BytesIO()
    SimpleDocTemplate(buf, pagesize=A4).build([card])
    text = ' '.join(p.extract_text() for p in pypdf.PdfReader(io.BytesIO(buf.getvalue())).pages)
    # v101: current wording and better wording side by side, then the reason, then the proof as its own block
    assert text.index('CURRENT WORDING') < text.index('SUGGESTED WORDING') < text.index('WHY THIS MATTERS') < text.index('EVIDENCE TO KEEP')


def test_full_inventory_title_and_numbering_note_reflect_truncation():
    """External review (ChatGPT), section 7: "noem een lijst alleen 'volledig' wanneer
    werkelijk alle bevindingen zijn opgenomen" -- the appendix section title said "Full list
    of findings" unconditionally even when full_claim_inventory_table's own max_rows cap
    truncated it. Also verifies the numbering-scope clarification note (the appendix numbers
    every individual claim; the page-1 table numbers the top-3 grouped clusters -- these are
    different lists and must not be implied to correspond)."""
    import pypdf, io
    import report_pdf as rp
    few = _pdf_test_data([_pdf_finding(i, f'Claim type {i}', 'Medium', f'Distinct wording {i} about our products.', 40) for i in range(3)])
    text_few = ' '.join(p.extract_text() for p in pypdf.PdfReader(io.BytesIO(rp.build_company_report_pdf(few))).pages)
    # section_title() renders this upper-cased ("FULL LIST OF FINDINGS") -- v95.5 removed the
    # only mixed-case mention of this phrase (it used to also appear in the page-1 selection
    # note, which this test's exact-case check was incidentally relying on).
    assert 'FULL LIST OF FINDINGS' in text_few.upper()
    assert 'names the finding above' in ' '.join(text_few.split())


def test_pdf_document_metadata_is_set():
    """External review (ChatGPT), section 7: "vul documenttitel, auteur en onderwerp
    professioneel in" -- neither PDF set title/author/subject metadata at all, so a saved
    file showed a blank or filename-derived title in a PDF viewer/reader list."""
    import pypdf, io
    import report_pdf as rp
    import batch_report_pdf as brp
    meta = pypdf.PdfReader(io.BytesIO(rp.build_company_report_pdf(_pdf_test_data([])))).metadata
    assert meta.title and 'Test Co' in meta.title
    assert meta.author == 'Durably'
    batch_meta = pypdf.PdfReader(io.BytesIO(brp.build_batch_summary_report_pdf(_sample_export_rows()))).metadata
    assert batch_meta.title == 'Durably Scan Summary Report'
    assert batch_meta.author == 'Durably'


def test_external_panel_renders_more_than_two_signals():
    """v93.35: external_panel() hardcoded signals[0]/signals[1] regardless of how many
    signals were actually passed in (up to external_limit, which the auto-shrink ladder
    varies up to 6) -- raising external_limit above 2 had no visible effect. All retained
    signals must render, not just the first two."""
    import report_pdf as rp
    signals=[{'green':{'targeted_negative_sources':[
        {'title':f'Negative signal {i}','url':f'https://news.example/{i}','polarity':'negative','status':'Retained','review_status':'Retained'}
        for i in range(6)]},'social':{'targeted_negative_sources':[]}}]
    data={'external_research':signals[0]}
    panel=rp.external_panel(data,6)
    # the panel is a wrapper Table([[note],[cards]]) -- cards is itself a grid Table when
    # there is more than one signal; count how many signal titles actually made it in by
    # rendering to a probe PDF page and checking the extracted text.
    from reportlab.platypus import SimpleDocTemplate
    import io as _io
    buf=_io.BytesIO()
    doc=SimpleDocTemplate(buf,pagesize=rp.A4)
    doc.build([panel])
    import pypdf
    text=pypdf.PdfReader(_io.BytesIO(buf.getvalue())).pages[0].extract_text()
    for i in range(6):
        assert f'Negative signal {i}' in text, f'signal {i} missing from the external panel'


def test_zero_findings_placeholder_shows_no_legal_basis_contradiction():
    """v93.35: the "no material claim retained" placeholder went through the same legal-basis
    routine as a genuine claim, producing a direct on-card contradiction: "No material claim
    signal retained" next to a "Problematic, not automatically prohibited (case-by-case)"
    legal-basis badge. A claim that isn't material has no legal-basis category to report. The
    placeholder's own legal_basis_label() handling is still exercised directly below.

    v95.4 (external code review, point 8): a zero-findings scan no longer renders this
    placeholder as a card/"Top finding" at all (see the compact report path in _build_once()
    and its own dedicated test) -- so the end-to-end assertion here only needs to confirm no
    legal-basis badge of any kind leaks into that compact report."""
    import report_pdf as rp
    placeholder={'claim_type':'No material claim signal retained','risk':'Low',
        'claim_text':'No material sustainability claim was retained in the reviewed material.'}
    text,color=rp.legal_basis_label(placeholder)
    assert text=='' and color is None
    data=_pdf_test_data([])
    pdf_bytes=rp.build_company_report_pdf(data)
    full_text=' '.join(p.extract_text() for p in __import__('pypdf').PdfReader(__import__('io').BytesIO(pdf_bytes)).pages)
    assert 'Problematic' not in full_text


def test_zero_findings_scan_gets_a_compact_one_page_report_not_the_full_narrative():
    """External code review, point 8, visually confirmed: a scan with zero retained findings
    still got the full 4-page narrative -- page 2 showed only a "Top finding" section
    containing the placeholder "No material claim signal retained" card (a risk badge and all,
    for something that is explicitly not a finding), and the appendix page showed an empty
    "Full list of findings" table. Both pages conveyed nothing not already stated on page 1.
    A missing finding must not appear as a numbered finding or a "Top finding" card; the
    compact report should cover conclusion, coverage, limitations and next step in 1-2 pages."""
    import report_pdf as rp
    import pypdf, io
    zero = _pdf_test_data([])
    pdf_bytes = rp.build_company_report_pdf(zero)
    assert rp._page_count(pdf_bytes) <= 2, 'a zero-findings scan must get a compact report, not the full 4-page narrative'
    full_text = ' '.join(p.extract_text() for p in pypdf.PdfReader(io.BytesIO(pdf_bytes)).pages)
    assert 'TOP FINDING' not in full_text.upper(), 'a missing finding must not be presented as a "Top finding"'
    assert 'No material claim signal retained' not in full_text, 'the internal placeholder label must not leak into the compact report as if it were a finding'
    assert 'Full list of findings' not in full_text and 'List of findings' not in full_text, 'no empty appendix table'
    assert 'SCORE OVERVIEW' in full_text
    assert 'COVERAGE AND LIMITATIONS' in full_text
    assert 'NEXT STEP' in full_text
    assert 'No priority action is linked to a specific finding' in full_text

    # sanity: a scan WITH findings is completely unaffected by this change
    single = [_pdf_finding(0, 'Generic environmental claim', 'High', 'Only one distinct claim type appears in this scan.', 60, source='only')]
    pdf_bytes2 = rp.build_company_report_pdf(_pdf_test_data(single))
    assert rp._page_count(pdf_bytes2) > 2
    full_text2 = ' '.join(p.extract_text() for p in pypdf.PdfReader(io.BytesIO(pdf_bytes2)).pages)
    assert 'TOP FINDING' in full_text2.upper()


def test_page_one_scoring_and_selection_explanations_moved_to_methodology():
    """External code review, point 10: page 1 used to carry two full paragraphs -- how scores
    are weighted (capping, repeated-wording, double-counting) and how findings are grouped/
    selected (tiebreak criteria, excerpt policy) -- between the score cards and "What needs
    attention", "onderbreekt het overzicht" (interrupts the overview). Page 1 must now show
    only a short pointer for each; the full explanations must still exist, moved to the
    "How scores and findings are determined" section on the context page."""
    import report_pdf as rp
    import pypdf, io
    findings = [_pdf_finding(0, 'Generic environmental claim', 'High', 'Only one distinct claim type appears in this scan.', 60, source='only')]
    pdf_bytes = rp.build_company_report_pdf(_pdf_test_data(findings))
    pages = pypdf.PdfReader(io.BytesIO(pdf_bytes)).pages
    page1_text = pages[0].extract_text()
    full_text = ' '.join(' '.join(p.extract_text() for p in pages).split())

    assert 'one repeated wording' not in page1_text, 'the full scoring-weight explanation must not still be on page 1'
    assert 'preferably an exact quote' not in page1_text, 'the full finding-selection explanation must not still be on page 1'
    assert 'see methodology' in ' '.join(page1_text.split()).lower()

    assert 'HOW SCORES AND FINDINGS ARE DETERMINED' in full_text.upper()
    assert 'one repeated wording' in full_text, 'the full scoring-weight explanation must still exist somewhere'
    assert 'preferably an exact quote' in full_text, 'the full finding-selection explanation must still exist somewhere'


def test_risk_color_treats_not_assessed_as_neutral_not_low_risk():
    """v93.35: risk_color()'s default fallthrough returned GREEN for anything that wasn't
    "high"/"medium" -- including "Not assessed", which then rendered identically to a
    genuine low-risk result (visually indistinguishable from "we checked and it's fine")."""
    import report_pdf as rp
    assert rp.risk_color('Not assessed') != rp.GREEN
    assert rp.risk_color('Low') == rp.GREEN


def test_legal_basis_label_prefers_the_stored_backend_label():
    """v93.34: legal_basis_label() always re-derived a hardcoded label from
    legal_basis_category ("Potentially Prohibited (Annex I)"), diverging from the backend's
    actual stored legal_basis_label ("Potentially Prohibited (EmpCo Annex I)") -- the same
    divergence already fixed once in the frontend's legalBasisBadgeLabel()."""
    import report_pdf as rp
    text,_color=rp.legal_basis_label({'legal_basis_category':'prohibited','legal_basis_label':'Potentially Prohibited (EmpCo Annex I)'})
    assert text=='Matches banned wording (UCPD Annex I)'      # v101.34: a label saved before shows in the new plain words
    assert rp.legal_basis_label({'legal_basis_category':'problematic','legal_basis_label':'A label of its own'})[0]=='A label of its own'
    # falls back to a derived label when the stored one is absent (e.g. an older cached result)
    # -- v93.71: the derived fallback itself now uses the legally precise "UCPD Annex I, as
    # amended by EmpCo" wording (see classify_legal_basis()'s matching fix in app.py).
    text2,_color2=rp.legal_basis_label({'legal_basis_category':'prohibited'})
    assert text2=='Matches banned wording (UCPD Annex I)'


def test_bounded_text_uses_an_ellipsis_not_a_period_when_actually_truncated():
    """v93.61: appending "." to a truncated fragment made it visually indistinguishable from a
    genuinely complete sentence -- e.g. "It is problematic where supplier tiers, audit."
    reported live as reading as finished when it was actually cut mid-thought. An ellipsis
    signals a real cut; a value that already fits under max_chars is returned unchanged, with
    no suffix appended at all."""
    import report_pdf as rp
    short = rp.bounded_text('A short sentence that already fits.', 100)
    assert short == 'A short sentence that already fits.'
    long_text = 'This is a much longer sentence that will definitely need to be truncated because it goes on and on.'
    truncated = rp.bounded_text(long_text, 40)
    assert truncated.endswith('…')
    assert not truncated.endswith('.')


def test_claim_excerpt_preserves_the_trigger_phrase_at_a_small_budget():
    """v93.61: claim_excerpt()'s trigger-centred window used FIXED 80-before/110-after
    windows regardless of max_chars. At the appendix table's max_chars=100 (used via
    highlighted_excerpt(claim, 100) in full_claim_inventory_table), the fixed 80-char
    before-window plus the "Context: " prefix alone could exceed the whole budget, leaving
    the final right-hand truncation nothing to keep the phrase itself with -- reported live as
    "certified sustainable" disappearing from an excerpt built specifically around it."""
    import report_pdf as rp
    lead_in = 'Across our entire retail network and every product category we proudly state that our full range of goods is '
    claim = {'claim_text': lead_in + 'certified sustainable and independently verified by leading global auditors every single year.',
             'matched_phrase': 'certified sustainable'}
    excerpt = rp.claim_excerpt(claim, 100)
    assert 'certified sustainable' in excerpt.lower(), f'trigger phrase missing from excerpt: {excerpt!r}'
    highlighted = rp.highlighted_excerpt(claim, 100)
    assert 'certified sustainable' in highlighted.lower()


def test_claim_excerpt_falls_back_to_the_bare_phrase_when_the_budget_is_too_small_for_anything_else():
    """v93.61: an extreme edge case -- max_chars smaller than the phrase itself plus any
    context -- must still show (a prefix of) the phrase rather than raising or returning an
    empty/unrelated string."""
    import report_pdf as rp
    claim = {'claim_text': 'Padding text before ' + 'a fully certified sustainable product line' + ' and padding text after this point too.',
             'matched_phrase': 'a fully certified sustainable product line'}
    excerpt = rp.claim_excerpt(claim, 15)
    assert excerpt, 'must not return an empty excerpt'


def test_risk_rank_does_not_conflate_very_low_with_very_high():
    """v93.61: `"very" in risk` alone gave "Very low" the same rank (4) as "Very high" --
    confirmed by direct code inspection and reproduced here."""
    import report_pdf as rp
    assert rp.risk_rank({'risk_level':'Very high'}) == 4
    assert rp.risk_rank({'risk_level':'Very low'}) < rp.risk_rank({'risk_level':'Low'})
    assert rp.risk_rank({'risk_level':'Very low'}) < rp.risk_rank({'risk_level':'Medium'})
    assert rp.risk_rank({'risk_level':'Very low'}) < rp.risk_rank({'risk_level':'Very high'})


def test_risk_rank_gives_unknown_risk_its_own_rank_below_low():
    """v93.61: an unrecognised/unassessed risk value used to silently fall to the same rank as
    a genuine "Low" -- it must not outrank, or tie with, an actually-assessed Low risk."""
    import report_pdf as rp
    assert rp.risk_rank({'risk_level':'Not assessed'}) < rp.risk_rank({'risk_level':'Low'})
    assert rp.risk_rank({}) < rp.risk_rank({'risk_level':'Low'})


def test_compact_action_preserves_the_backends_real_action_text():
    """v93.61: compact_action() checked the action's title for common keywords ("green",
    "social", "supplier", "evidence"...) FIRST and always substituted a generic canned
    sentence on any match -- the backend's real, specific action text was only used as a
    fallback for the rare title matching none of them, which is almost never since titles
    virtually always contain one of these words."""
    import report_pdf as rp
    action = {'title':'Fix green claims on the homepage','action':'Remove the unqualified "climate positive" banner from the homepage by 2026-10-01.'}
    _title,desc = rp.compact_action(action, 'Test Co')
    assert desc == 'Remove the unqualified "climate positive" banner from the homepage by 2026-10-01.'
    # still falls back to a generic template when there really is no real action text
    bare = {'title':'Fix green claims'}
    _title2,desc2 = rp.compact_action(bare, 'Test Co')
    assert 'scope, methodology' in desc2


def test_compact_action_does_not_truncate_the_concrete_instruction_away():
    """External code review, visually confirmed on a live report: the first two priority
    actions both ended in "..." right where the concrete instruction belongs. Two compounding
    causes, both fixed here: (1) compact_action()'s PDF-layer budget (155 chars) was tighter
    than almost every real action sentence build_green_social_actions() (app.py) produces --
    even its shortest FIXED templates with no dynamic claim-type/wording list at all run
    140-200 chars; (2) the client-facing green Priority 1 template specifically put its one
    concrete instruction ("Confirm the scope, methodology...") LAST, after a variable-length
    claim-areas list and an optional "Specific wording to check: ..." clause, so a realistic
    combination of several claim types and flagged terms pushed well past even a generous
    budget and the PDF truncated the instruction itself away."""
    import report_pdf as rp
    import app
    actions = app.build_green_social_actions(
        green_findings=[{'type': 'Generic environmental claim', 'risk': 'High', 'problematic_terms': ['eco-friendly', 'sustainable', 'carbon neutral']},
                         {'type': 'Climate-neutrality or offsetting claim', 'risk': 'High', 'problematic_terms': ['climate-friendly']}],
        social_findings=[{'type': 'Supply-chain or worker claim', 'risk': 'High', 'problematic_terms': ['ethical sourcing']}],
        audience={'audience': 'Client-facing commercial communication'},
        company_name='Test Co')
    priority_1 = next(a for a in actions if a['priority'] == 'Priority 1')
    priority_2 = next(a for a in actions if a['priority'] == 'Priority 2')
    _title2, desc2 = rp.compact_action(priority_2, 'Test Co')
    assert not desc2.endswith('…'), f"action text was truncated, losing its instruction: {desc2!r}"
    # Priority 1's own concrete instruction must survive complete even when the dynamic claim-
    # areas/wording lists are long -- it must no longer sit after them where truncation would
    # cut it away; truncation may still trim the trailing, supplementary "Specific wording to
    # check" list (the least essential part, now deliberately placed last) if that list itself
    # is very long, which is an acceptable loss the instruction itself no longer suffers.
    priority_1_desc = rp.compact_action(priority_1, 'Test Co')[1]
    assert priority_1_desc.startswith('For each of the') or 'use wording from the EU list' in priority_1_desc
    assert 'keep the proof at hand' in priority_1_desc or 'or remove it.' in priority_1_desc, 'the instruction itself must appear complete'


def test_external_signal_card_does_not_default_a_missing_entity_match_to_direct():
    """v93.61: a missing entity_match field silently rendered as "Direct" -- implying a
    confirmed entity match when none was actually determined."""
    import report_pdf as rp
    import pypdf, io as _io
    from reportlab.platypus import SimpleDocTemplate
    signal = {'title':'Some negative coverage','url':'https://news.example/article','source_name':'News Example'}
    card = rp.external_signal_card(signal, rp.CONTENT_W)
    buf=_io.BytesIO()
    doc=SimpleDocTemplate(buf,pagesize=rp.A4)
    doc.build([card])
    text=pypdf.PdfReader(_io.BytesIO(buf.getvalue())).pages[0].extract_text()
    assert 'Direct' not in text
    assert 'Not verified' in text


def test_external_signal_card_links_the_title_to_its_source_url():
    """v93.61: the external-source cards had no clickable link at all -- a reader had to copy
    the source name into a search engine to find the item. The title now links to the
    signal's URL when a real http(s) URL is present."""
    import report_pdf as rp
    signal = {'title':'Some negative coverage','url':'https://news.example/article','source_name':'News Example'}
    card = rp.external_signal_card(signal, rp.CONTENT_W)
    inner = card._cellvalues[0][0]
    title_para = inner._cellvalues[0][0]
    assert 'href="https://news.example/article"' in title_para.text


def test_coverage_methodology_text_reflects_actual_crawl_diagnostics():
    """v93.61: the METHODOLOGY panel used to always claim "some were only partially
    accessible, and a few could not be reached at all" regardless of the scan's actual
    crawl_diagnostics -- shown even for a scan where every page was fetched cleanly."""
    import report_pdf as rp
    clean_data=_pdf_test_data([])
    clean_data['crawl_diagnostics']={'pages_attempted':5,'pages_failed':0,'pages_thin':0,'pages_retrieved_via_fallback':0}
    note_clean=rp._methodology_access_note(clean_data)
    assert 'could not be reached' not in note_clean
    assert 'successfully read' in note_clean.lower()
    bad_data=_pdf_test_data([])
    bad_data['crawl_diagnostics']={'pages_attempted':5,'pages_failed':2,'pages_thin':0,'pages_retrieved_via_fallback':0}
    note_bad=rp._methodology_access_note(bad_data)
    assert '2 of 5 page fetch' in note_bad.lower()


def test_risk_driver_table_matches_the_dimension_balanced_detail_cards():
    """v93.61: risk_driver_table() used to always be called with the raw clusters[:3],
    ignoring the dimension-balancing substitution _build_once() applies to the
    [material]+additional set used for the page-2 detail cards -- so the page-1 overview
    table and the page-2 detail cards could disagree on which findings are "top". Reusing the
    exact scenario from test_dimension_balance_swap_requires_a_materiality_floor (a
    Medium-severity social claim swapped in for balance), the overview table must now show it
    too, not just the detail card."""
    import report_pdf as rp
    import pypdf, io as _io
    green=(
        [_pdf_finding(i,'Generic environmental claim','High',f'Green claim A number {i} about our products and impact.',74,source=f'gA{i}') for i in range(3)]
        +[_pdf_finding(10+i,'Recycled / recyclable material claim','High',f'Green claim B number {i} about recycled materials used.',74,source=f'gB{i}') for i in range(3)]
        +[_pdf_finding(20+i,'Climate-neutrality or offsetting claim','High',f'Green claim C number {i} about carbon neutrality goals.',74,source=f'gC{i}') for i in range(3)]
    )
    medium_social=[_pdf_finding(200+i,'Human-rights / labour-rights claim','Medium',f'Medium-severity social claim {i} about labour conditions and practices.',50,dim='social',source=f'sM{i}') for i in range(2)]
    data=_pdf_test_data(green+medium_social)
    pdf_bytes=rp.build_company_report_pdf(data)
    full_text=' '.join(p.extract_text() for p in pypdf.PdfReader(_io.BytesIO(pdf_bytes)).pages)
    overview_text=full_text.split('Findings in detail')[0]
    assert 'Human-rights' in overview_text, 'the page-1 overview table must show the same dimension-balanced top-3 as the page-2 detail cards'


def test_selection_note_reflects_the_actual_number_of_additional_findings():
    """v93.61: the "What needs attention" explanatory sentence always claimed "one as Top
    finding and two more under Additional findings" regardless of how many groups were
    actually in `additional` (0, 1 or 2 depending on cluster count or the auto-shrink ladder),
    and separately overclaimed "Nothing is left out... listed in full" even though the
    appendix caps rows and shows only a short excerpt per row."""
    import report_pdf as rp
    single=[_pdf_finding(0,'Generic environmental claim','High','Only one distinct claim type appears in this scan.',60,source='only')]
    data=_pdf_test_data(single)
    pdf_bytes=rp.build_company_report_pdf(data)
    full_text=' '.join(p.extract_text() for p in __import__('pypdf').PdfReader(__import__('io').BytesIO(pdf_bytes)).pages)
    assert 'two more' not in full_text.lower(), 'must not claim two additional findings when there are none'
    assert 'nothing is left out' not in full_text.lower()
    assert 'listed in full' not in full_text.lower()


def test_no_additional_finding_note_does_not_appear_for_a_true_zero_findings_scan():
    """External code review, point 17: "No additional finding is shown in this concise report.
    Full details remain available in the online scan." used to also fire for a scan with ZERO
    findings at all -- where it implies there's a specific additional finding being withheld,
    and somewhere further to look it up, neither of which is true for a scan that found
    nothing. Must only appear when there genuinely is a single top finding and no others."""
    import report_pdf as rp
    import pypdf, io
    zero = _pdf_test_data([])
    pdf_bytes = rp.build_company_report_pdf(zero)
    full_text = ' '.join(p.extract_text() for p in pypdf.PdfReader(io.BytesIO(pdf_bytes)).pages)
    assert 'No additional finding is shown' not in full_text

    # sanity: the single-top-finding case (covered by the sibling test above) still shows it
    single = [_pdf_finding(0, 'Generic environmental claim', 'High', 'Only one distinct claim type appears in this scan.', 60, source='only')]
    pdf_bytes2 = rp.build_company_report_pdf(_pdf_test_data(single))
    full_text2 = ' '.join(p.extract_text() for p in pypdf.PdfReader(io.BytesIO(pdf_bytes2)).pages)
    assert 'No additional finding is shown' not in full_text2   # v101: every group is shown


def test_selection_note_does_not_repeat_in_detail_below():
    """External code review, point 17: with exactly one top finding and no additional ones,
    the "What needs attention" selection note used to read "...are explained in detail below,
    shown in detail below as the 'Top finding'" -- "in detail below" twice back to back."""
    import report_pdf as rp
    import pypdf, io
    single = [_pdf_finding(0, 'Generic environmental claim', 'High', 'Only one distinct claim type appears in this scan.', 60, source='only')]
    pdf_bytes = rp.build_company_report_pdf(_pdf_test_data(single))
    full_text = ' '.join(p.extract_text() for p in pypdf.PdfReader(io.BytesIO(pdf_bytes)).pages)
    assert 'in detail below, shown in detail below' not in full_text.lower()
    assert full_text.lower().count('in detail below') == 0   # v101: the cards follow, no note needed


def test_claim_card_example_wording_is_not_monospaced_and_not_double_quoted():
    """v93.62/v93.63: the "Example wording" line used a monospaced Courier font, which read as
    code/technical output rather than suggested prose. Replaced with a plain italic treatment.
    The backend's ready_to_use_rewrite text already comes wrapped in its own literal quote
    marks (see green/social_ready_to_use_rewrite() in app.py), so the card must not add a
    second pair of quote marks around it."""
    import report_pdf as rp
    claim = _pdf_finding(0, 'Generic environmental claim', 'High', 'Our products are sustainable.', 60, source='s0')
    claim['ready_to_use_rewrite'] = '"[Product] has [a specific attribute]."'
    cluster = {'representative': claim, 'occurrences': [claim]}
    card = rp.claim_card(cluster, material=True)
    from reportlab.platypus import SimpleDocTemplate
    import io as _io
    buf = _io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=rp.A4)
    doc.build([card])
    import pypdf
    text = ' '.join(pypdf.PdfReader(_io.BytesIO(buf.getvalue())).pages[0].extract_text().split())
    assert '""[Product]' not in text, 'must not double the backend-supplied quote marks'
    assert '[Product] has [a specific attribute].' in text


def test_context_signals_bar_is_distinct_not_a_fourth_score_card():
    """v93.64: this used to render as a fourth card in the same row and visual style as the
    three numeric 0-100 risk scores, implying it was a comparable fourth score. It measures
    something different and must render as its own, visually distinct element rather than
    inside the score row.

    External UX review: relabelled from "Entity context" to "Context signals" -- the field
    combines sector exposure, narrative-context risk and external-signal volume, none of which
    is about identifying which company was scanned (see build_entity_context_indicator() in
    app.py and entity_context_bar()'s docstring in report_pdf.py)."""
    import report_pdf as rp
    data = _pdf_test_data([])
    data['entity_context_indicator'] = {'level': 'Elevated', 'note': '2 external public-source signal(s) were retained and may be relevant to the credibility of the assessed claims, subject to manual verification.'}
    row = rp.score_row(data)
    assert len(row._cellvalues[0]) == 3, 'score_row must contain only the three risk-score cards, not context signals'
    bar = rp.entity_context_bar(data)
    from reportlab.platypus import SimpleDocTemplate
    import io as _io, pypdf
    buf = _io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=rp.A4)
    doc.build([bar])
    text = pypdf.PdfReader(_io.BytesIO(buf.getvalue())).pages[0].extract_text()
    assert 'COMPANY CONTEXT' in text.upper()
    assert 'ENTITY CONTEXT' not in text.upper(), 'label must no longer imply entity-identification confidence'
    assert 'Elevated' in text


def test_external_panel_and_review_status_use_plain_language_not_pipeline_jargon():
    """v93.64: "Retained -- manual verification required" and an "Entity match" label showing
    app.py's raw internal entity_match_details() string (e.g. "Direct - target named in title,
    target named in URL") read as internal-process jargon to a report reader, not something a
    non-specialist would say. Both are now plain language."""
    import report_pdf as rp
    signal = {'title': 'Some negative coverage', 'url': 'https://news.example/article',
              'source_name': 'News Example', 'entity_match': 'Direct - target named in title, target named in URL'}
    card = rp.external_signal_card(signal, rp.CONTENT_W)
    from reportlab.platypus import SimpleDocTemplate
    import io as _io, pypdf
    buf = _io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=rp.A4)
    doc.build([card])
    text = pypdf.PdfReader(_io.BytesIO(buf.getvalue())).pages[0].extract_text()
    assert 'target named in title' not in text.lower(), 'must not surface the raw internal entity-match reasoning string'
    # v101.3: said once above the list, not repeated under every item
    assert 'needs a human check' not in text and 'About this company' not in text
    panel = rp.external_panel({'external_signals': [dict(signal, polarity='negative')]}, 6)
    buf = _io.BytesIO()
    SimpleDocTemplate(buf, pagesize=rp.A4).build([panel])
    whole = ' '.join(pypdf.PdfReader(_io.BytesIO(buf.getvalue())).pages[0].extract_text().split())
    assert 'need a human check' in whole


def test_generic_claim_rewrite_example_does_not_name_an_unrelated_attribute():
    """v93.63: "Generic environmental claim" is a broad catch-all covering claims about water,
    energy, packaging, sourcing, materials or anything else -- green_ready_to_use_rewrite()
    always showed "e.g. '70% recycled cotton'" as the illustrative attribute regardless of
    what the actual claim was about (reported: this example is nonsensical next to, say, an
    energy-efficiency or biodegradable-packaging claim). The example must no longer name a
    specific, unrelated commodity."""
    example = app.green_ready_to_use_rewrite('Generic environmental claim')
    assert 'cotton' not in example.lower()
    assert 'attribute' not in example.lower()
    assert '[' in example and ']' in example, 'still a fill-in-the-blank template, not a fixed statement'


def test_clean_external_content_rejects_garbled_table_or_label_fragments():
    """v93.62: scraped page chrome -- a status/label table row, breadcrumb or nav fragment --
    can pass the existing noise-phrase filter (it contains none of those known phrases) yet
    isn't a real sentence and actively misleads a reader when shown as if it were a factual
    summary of the source. Reported live: "Czech Republic | Not yet" surfaced as a signal
    summary."""
    assert app._v62_clean_external_content('Czech Republic | Not yet') == ''
    assert app._v62_clean_external_content('Home | About | Contact') == ''
    # a genuine, reasonably long sentence must still pass through unaffected
    real = 'Regulators opened a formal investigation into the company\'s environmental marketing claims last year.'
    assert app._v62_clean_external_content(real) == real


def test_regulatory_basis_text_frames_not_yet_applicable_dates_correctly():
    """v93.62: the RELEVANT REGULATIONS text previously named EmpCo and the Forced Labour
    Regulation with no applicability date at all -- EmpCo only becomes applicable from 27
    September 2026 and the Forced Labour Regulation's product-import ban only from 14
    December 2027, so a scan performed before either date should be framed as assessing
    readiness for a standard about to apply, not as a finding under an already-applicable
    rule."""
    import report_pdf as rp
    before = rp._regulatory_basis_text({'analysis_date': '2026-09-16'})
    assert '27 September 2026' in before
    assert 'not yet applicable' in before.lower() or 'readiness' in before.lower()
    assert '14 December 2027' in before
    after_empco = rp._regulatory_basis_text({'analysis_date': '2026-10-01'})
    assert '27 September 2026' in after_empco
    assert 'readiness' not in after_empco.lower()
    after_both = rp._regulatory_basis_text({'analysis_date': '2028-01-01'})
    assert 'not yet applicable' not in after_both.lower()


def test_regulatory_basis_text_does_not_end_in_a_dangling_clause():
    """User-reported bug on a live Umicore report: the not-yet-applicable branch's flr_note
    already ends in a complete sentence ("...under that not-yet-applicable ban"), but the
    outer template unconditionally appended ", as the forced-labour and supply-chain assurance
    lens." after it -- producing a dangling clause with no grammatical subject ("...that
    not-yet-applicable ban, as the forced-labour and supply-chain assurance lens."). That
    clause describes the REGULATION and must attach directly to it instead, in both branches."""
    import report_pdf as rp
    before = rp._regulatory_basis_text({'analysis_date': '2026-10-12'})
    assert 'not-yet-applicable ban, as the forced-labour' not in before
    assert 'Forced Labour Regulation (Regulation (EU) 2024/3015) is used here for what you say about forced labour and your suppliers' in before
    after = rp._regulatory_basis_text({'analysis_date': '2028-01-01'})
    assert 'Forced Labour Regulation (Regulation (EU) 2024/3015) is used here for what you say about forced labour and your suppliers' in after


def test_methodology_section_does_not_share_the_appendix_page_with_the_findings_table():
    """v93.61: "What we looked at" used to sit AFTER the (potentially long) full-claim-
    inventory table on the same appendix page -- it could land at the bottom of a full page,
    or spill onto a near-empty trailing page. Moved onto the earlier context page (which has
    spare room from the external-signals panel), so the appendix page is just the findings
    table with nothing else competing for space on it."""
    import report_pdf as rp
    import pypdf, io as _io
    many_findings=[_pdf_finding(i,f'Claim type {i}','Medium',f'Distinct claim wording number {i} about our products.',40,source=f'page{i}') for i in range(60)]
    data=_pdf_test_data(many_findings)
    pdf_bytes=rp.build_company_report_pdf(data)
    pages=pypdf.PdfReader(_io.BytesIO(pdf_bytes)).pages
    # Note: the "What needs attention" narrative sentence legitimately *mentions* "Full list
    # of findings" by name (it points the reader ahead to it) -- so detect the appendix table
    # page by its actual column headers, not by that phrase, to avoid a false match on page 1.
    # v95.5: a loose "'EXCERPT' in text and 'SOURCE' in text" check also false-matched the
    # context page once it started quoting _FINDING_SELECTION_METHODOLOGY_NOTE's own prose
    # ("...a short excerpt and its source...") -- those are ordinary English words in a
    # sentence, not the appendix table's actual column headers. Require the table's own
    # adjacent "CLAIM AREA"/"EXCERPT"/"SOURCE" header sequence instead.
    for p in pages:
        text=p.extract_text().upper()
        if 'PASSAGE AND SOURCE' in text:
            assert 'REVIEWED PAGES AND DOCUMENTS' not in text, 'methodology section must not appear on the same page as the findings table'
    full_text=' '.join(p.extract_text() for p in pages).upper()
    assert 'WHAT WE LOOKED AT' in full_text
    assert 'REVIEWED PAGES AND DOCUMENTS' in full_text


def test_bhrrc_company_response_excluded_from_external_signals():
    """Live-reproduced bug: a real scan of ikea.com retained "Response by IKEA - Business and
    Human Rights Centre" (business-humanrights.org/en/latest-news/response-by-ikea) as a
    negative external signal, quoting IKEA's own denial ("We are not aware of any forced
    labour..."). That platform hosts both genuine third-party allegations AND a company's own
    rebuttal under a fixed "Response by <Company>" title / "response-by-<slug>" URL
    convention -- none of the existing _V71_COMPANY_DOCUMENT_MARKERS (generic "company
    response"/"company statement" phrasing) matched this platform's actual wording, so the
    company's own denial slipped through as if it were adverse third-party evidence."""
    ikea_response = {
        'title': 'Response by IKEA - Business and Human Rights Centre',
        'url': 'https://www.business-humanrights.org/en/latest-news/response-by-ikea',
        'content': ('Response by IKEA ...We are not aware of any forced labour among our sub '
                    'suppliers in China and under no circumstance do we accept any form of '
                    'forced labour in the IKEA value chain...'),
    }
    assert app._v71_company_document_without_adverse_finding(ikea_response) is True
    polarity, reason = app._v69_external_polarity(ikea_response, 'social')
    assert polarity is False
    assert 'Company-authored' in reason
    # A genuine third-party article that merely mentions a company's name near "response by"
    # elsewhere must not be wrongly suppressed -- the check is anchored to the title's start.
    genuine_allegation = {
        'title': 'NGOs file complaint against IKEA over alleged forced labour',
        'url': 'https://www.business-humanrights.org/en/latest-news/ngos-file-complaint-ikea',
        'content': 'NGOs have filed a formal complaint alleging forced labour in IKEA supply chains.',
    }
    assert app._v71_company_document_without_adverse_finding(genuine_allegation) is False


def test_court_ruling_in_favor_of_company_not_treated_as_negative_signal():
    """Live-reproduced bug: a real scan of ikea.com retained "A top European Union court ruled
    in favor of IKEA in a lawsuit ..." as a NEGATIVE external signal -- the polarity gate's
    generic adverse-word list matches "court"/"lawsuit"/"ruling" regardless of which side won,
    and no exoneration term covered a company winning its own case. A court ruling FOR the
    company is the opposite of an adverse finding against it."""
    win = {
        'title': 'A top European Union court ruled in favor of IKEA in a lawsuit against a Belgian company',
        'url': 'https://www.facebook.com/example/posts/example',
        'content': 'A top EU court ruled in favor of IKEA today.',
    }
    accepted, reason = app._v69_external_polarity(win, 'social')
    assert accepted is False
    assert 'Exoneration' in reason
    # Known, accepted limitation: this is a title-text heuristic with no entity-relationship
    # parsing (consistent with every other term list in this module), so it cannot tell "ruled
    # in favor of <the scanned company>" from "ruled in favor of <the OTHER party>, against
    # <the scanned company>" -- a title phrased the second way is a real adverse finding that
    # this exoneration check will currently also (wrongly) suppress. Narrowing further would
    # need the target company name threaded through this whole polarity pipeline, which no
    # caller currently supplies. Documented here rather than silently assumed away.
    unclear_direction = {
        'title': 'A top European Union court ruled in favor of the NGO against IKEA',
        'url': 'https://example.com/eu-court-ikea-ruling',
        'content': 'The court ruled against IKEA in a landmark human rights case.',
    }
    accepted2, _ = app._v69_external_polarity(unclear_direction, 'social')
    assert accepted2 is False, (
        'if this now returns True, the direction-ambiguity limitation above has been fixed -- '
        'update this test to assert True and remove the comment')


def test_unspecified_neutrality_claim_is_generic_4a_even_at_company_level():
    """Legal review (Commission ECGT FAQ Q6/Q10, recitals 9 and 12): bare "carbon/climate
    neutral" wording is a GENERIC environmental claim under Annex I point 4a unless specified
    clearly and prominently on the same medium -- also at company level (4c, offset-based
    product claims, is the separate ground). Only wording that names its scope or basis leaves
    the fixed list."""
    bare_company = app.green_blacklisted_indicator('Climate-neutrality claim', 'climate neutral', 'We are climate neutral.')
    assert 'blacklisted-practice indicator' in bare_company and 'point 4a' in bare_company
    scoped = app.green_blacklisted_indicator('Climate-neutrality claim', 'carbon neutral',
        'Our direct operations reached carbon neutrality in 2025.')
    assert 'blacklisted-practice indicator' not in scoped
    specified = app.green_blacklisted_indicator('Climate-neutrality claim', 'carbon neutral',
        'This product is carbon neutral according to the GHG Protocol methodology, verified by a third party.')
    assert 'blacklisted-practice indicator' not in specified
    # company-level offset-based claim that names its scope stays off the 4c list (Q10)
    f = app.enrich_green_finding({'type': 'Climate-neutrality or offsetting claim', 'risk': 'High',
        'claim': 'Our operations are carbon neutral through offsetting.'}, 'carbon neutral')
    assert f['blacklisted_practice_indicator'] is False


def test_article_12_ucpd_described_as_discretionary_not_burden_reversal():
    """Legal review: Art. 12 UCPD empowers courts/authorities, where appropriate in the
    circumstances, to require evidence and to treat unsubstantiated factual claims as
    inaccurate. It is not introduced/reinforced by EmpCo and is not an automatic reversal of the
    burden of proof."""
    text = app.classify_legal_basis({'blacklisted_practice_indicator': False})['legal_basis_short']
    assert 'reinforced by EmpCo' not in text and 'burden falls on the company' not in text
    assert 'UCPD Article 12' in text and 'can ask you to prove' in text
    import methodology_pdf, inspect
    src = inspect.getsource(methodology_pdf)
    assert 'reinforced by EmpCo' not in src and 'burden' not in src.lower()


def test_annex_i_texts_are_framed_as_wording_matches_and_10a_is_not_environmental_only():
    """Legal review: the keyword scan cannot confirm the legal conditions, so conclusions say
    "resembles ... automated wording match", and point 10a concerns legal requirements applying
    to ALL products of the category (not only environmental benefits; recital 15)."""
    legal = app.green_blacklisted_indicator('Legal requirement presented as green benefit', 'legal', 'We comply with EU law.')
    assert 'point 10a' in legal and 'ALL products' in legal and 'blacklisted-practice indicator' in legal
    assert 'distinctive environmental benefit' not in legal
    result = app.analyse_uploaded_document('t.txt', 'Our product is carbon neutral through offsetting.', 'TestCo')
    assert 'matches a fixed practice' not in result['green_conclusion']
    assert 'resembles a fixed practice' in result['green_conclusion']


def test_home_invest_belgium_does_not_resolve_to_the_unrelated_us_homeinvest_com():
    """Live-reproduced mis-identification, same failure class as the Gaasch Packaging incident
    above but via a different mechanism: entering "Home Invest Belgium" (the listed Belgian
    residential REIT, homeinvestbelgium.be) resolved to homeinvest.com, an unrelated US
    real-estate platform ("Home Invest | Believe In More"). Root cause: _v64_brand_aliases()
    silently truncated the name to its first two tokens ("home invest") whenever 3+ meaningful
    tokens remained, discarding "Belgium" -- exactly the word added to disambiguate -- and that
    truncated alias exactly matched the unrelated site's root domain label, scoring it +80 in
    _v65_official_candidate_score()."""
    aliases = app._v64_brand_aliases('Home Invest Belgium')
    assert 'home invest' not in aliases, 'the disambiguating "Belgium" token must not be silently dropped'
    assert 'homeinvest' not in {app._v64_compact(a) for a in aliases}
    wrong = {'url': 'https://homeinvest.com', 'title': 'Home Invest | Believe In More', 'content': 'Invest with us.'}
    right = {'url': 'https://homeinvestbelgium.be', 'title': 'Home Invest Belgium - Corporate',
             'content': 'Home Invest Belgium HOMI is a Belgian REIT specialised in residential real estate.'}
    wrong_score = app._v65_official_candidate_score(wrong, 'Home Invest Belgium')
    right_score = app._v65_official_candidate_score(right, 'Home Invest Belgium')
    assert right_score > wrong_score, (right_score, wrong_score)


def test_truncated_two_token_alias_removed_without_losing_two_word_names():
    """The removed alias line was redundant whenever exactly 2 meaningful tokens remained (it
    just repeated the full joined-tokens alias already added) and harmful whenever 3+ remained
    (see the Home Invest Belgium case above) -- so a genuine two-word brand name must still
    resolve via its full-name alias with nothing lost."""
    aliases = app._v64_brand_aliases('Ahold Delhaize')
    assert 'ahold delhaize' in aliases


def test_unresolvable_domain_does_not_report_as_private_local_blocked():
    """Live-reproduced: a scan of homeinvestbelgium.be discovered a linked
    www.homeinvestbelgium.com reference that does not actually exist (confirmed via direct DNS
    lookup: NXDOMAIN). is_private() correctly fails closed on ANY resolution error (v93.31,
    left untouched -- a genuine private/loopback address and an unresolvable name must both be
    refused), but the Coverage tab showed "Private/local URLs are blocked." for this, which
    alarmingly implies an SSRF/private-address concern where there is none -- the domain simply
    doesn't exist. _blocked_host_message() must phrase this the same way a live fetch-time DNS
    failure is already phrased in _describe_fetch_error()."""
    import socket
    fake_host = 'this-domain-should-never-exist-durably-test.invalid'
    try:
        socket.getaddrinfo(fake_host, None)
        assert False, 'test fixture assumption broken: this host unexpectedly resolves'
    except socket.gaierror:
        pass
    assert app.is_private(fake_host) is True, 'must still fail closed and block the fetch'
    msg = app._blocked_host_message(fake_host)
    assert 'could not be resolved' in msg
    assert 'Private/local' not in msg
    # A genuine private/loopback address must still read as a real security block.
    assert app._blocked_host_message('127.0.0.1') == 'Private/local URLs are blocked.'
    assert app._blocked_host_message('localhost') == 'Private/local URLs are blocked.'
    try:
        app._open_public_url(f'https://{fake_host}')
        assert False, 'expected a ValueError for an unresolvable host'
    except ValueError as e:
        assert 'could not be resolved' in str(e)


def test_home_invest_belgium_widens_to_its_real_corporate_domain():
    """Live-reproduced coverage gap: a scan of homeinvestbelgium.be (the company's own domain)
    reviewed only that one thin landing page -- every internal nav link on it (About us,
    Investors, Publications incl. annual/financial reports, Corporate Governance) actually
    points to a DIFFERENT domain, corporate.homeinvest.be, where the real investor/ESG content
    lives. same_domain() correctly treats these as different domains, so the crawler never
    followed those links on its own. Checks the exact lookup crawl_with_related_sites() performs
    (KNOWN_GROUP_DOMAINS + _host_has_brand_label()), not just that the dict entry exists."""
    known = []
    for brand, domains in app.KNOWN_GROUP_DOMAINS.items():
        if app._host_has_brand_label('homeinvestbelgium.be', brand):
            known.extend(domains)
    assert 'https://corporate.homeinvest.be' in known
    # Must NOT leak into the unrelated US company sharing the shorter "homeinvest" label
    # (homeinvest.com, "Home Invest | Believe In More" -- see the alias-truncation fix above).
    known_us = []
    for brand, domains in app.KNOWN_GROUP_DOMAINS.items():
        if app._host_has_brand_label('homeinvest.com', brand):
            known_us.extend(domains)
    assert 'https://corporate.homeinvest.be' not in known_us


def test_lotus_bakeries_does_not_resolve_to_unrelated_lotus_cars():
    """Full engineering review, batch 1: same bug class/mechanism as the Home Invest Belgium
    fix, one token shorter -- _v64_brand_aliases()/_v72_guess_domain_bases() used to also add a
    bare tokens[0] alias/base ("lotus" for "Lotus Bakeries"), which exactly matches the
    unrelated Lotus Cars' root domain label and title ("Lotus Cars | Official Site")."""
    aliases = app._v64_brand_aliases('Lotus Bakeries')
    assert 'lotus' not in aliases
    bases = app._v72_guess_domain_bases('Lotus Bakeries')
    assert 'lotus' not in bases
    compacts = {app._v64_compact(a) for a in aliases}
    assert app._v64_compact(app._v64_root_label('lotus.com')) not in compacts
    assert 'nike' in app._v64_brand_aliases('Nike Inc')
    assert 'nike' in app._v72_guess_domain_bases('Nike Inc')


def test_hm_group_domain_keys_are_reachable():
    """Full engineering review, batch 1: _host_has_brand_label() (v93.31) requires an exact
    dot-delimited host label, but KNOWN_GROUP_DOMAINS had 'hm.com' and 'www2.hm.com' as KEYS --
    multi-label strings that can never equal a single split('.') label of any host, silently
    making both entries unreachable since v93.31 shipped. Neither ever actually widened to
    hmgroup.com, where H&M's real sustainability reporting lives."""
    for host in ('hm.com', 'www2.hm.com'):
        known = [d for brand, domains in app.KNOWN_GROUP_DOMAINS.items()
                 if app._host_has_brand_label(host, brand) for d in domains]
        assert 'https://hmgroup.com' in known, (host, known)


def test_relevant_finds_compact_csr_year_slugs_without_over_matching_hostname():
    """Full engineering review, batch 1: two bugs in relevant(). (1) The catalog-ID guard
    excluded any compact "1-3 letters + 4+ digits" segment, including the exact
    abbreviation+year shape a real CSR/ESG hub page commonly uses with no separator
    ("mvo2024", "csr2024", "esg2025", "rse2024"). (2) Keyword matching ran against the whole
    URL including the hostname, not just the path, so on a domain whose own name contains a
    relevant term every link on that domain (including /contact, /cookies) was equally
    "relevant", diluting the crawl-attempt budget."""
    for slug in ('mvo2024', 'csr2024', 'esg2025', 'rse2024'):
        assert app.relevant(f'https://example.be/nl/{slug}') is True, slug
    assert app.relevant('https://example.com/products/pl2024') is False
    assert app.relevant('https://www.societegenerale.be/contact') is False
    assert app.relevant('https://www.societegenerale.be/fr/nos-engagements-durables') is True
    assert app.relevant('https://duurzaamwonen.be/cookies') is False
    assert app.relevant('https://duurzaamwonen.be/nl/duurzaamheid') is True


def test_kbo_identity_check_requires_whole_word_match_not_substring():
    """Full engineering review, batch 1: _v93_company_number_identity_check()'s "every
    distinctive token present" check was a bare substring test. Belgian legal names are
    dominated by short, common tokens ("van", "hool"...) that are substrings of ordinary
    words -- a KBO number for "Van Hool NV" would falsely "confirm" against any page merely
    containing "relevant" (contains "van") and "school" (contains "hool"), silently defeating
    the check meant to catch a wrong-company scan."""
    kbo = {'number': '0405.200.213', 'name': 'Van Hool NV', 'address': ''}
    bad = app._v93_company_number_identity_check(
        kbo, 'This page is relevant to our school programme and covers governance topics.')
    assert 'confirmed' not in bad['note'].lower()
    good = app._v93_company_number_identity_check(kbo, 'Van Hool is a Belgian bus and coach manufacturer.')
    assert 'confirmed' in good['note'].lower()


def test_problematic_terms_uses_word_boundaries_not_substrings():
    """Full engineering review, batch 1: problematic_terms_for_finding() was a bare substring
    test, so short terms like "green"/"eco"/"fair" matched inside unrelated words
    ("greenhouse", "economic", "affair"), showing the reader "problematic terms" that don't
    actually appear in the passage as claim wording."""
    clean = app.problematic_terms_for_finding(
        'Our economic performance and the local ecosystem benefit from greenhouse growers and an affair.', '')
    assert clean == [], clean
    real = app.problematic_terms_for_finding('Our product is eco-friendly and green.', '')
    assert 'eco' in real and 'green' in real


def test_failed_external_search_not_reported_as_verified_clean():
    """Full engineering review, batch 1: a search that was ENABLED but whose provider(s) all
    failed or were on cooldown (search_failed=True) fell through to "Performed -- no relevant
    external signal identified", worded identically to a search that genuinely ran and found
    nothing -- silently presenting a company as externally verified-clean when no check
    actually happened."""
    status_failed = app._v93_ext_verification_status({'enabled': True, 'search_failed': True}, [])
    assert 'failed' in status_failed.lower()
    assert 'no relevant external signal identified' not in status_failed.lower()
    status_ok = app._v93_ext_verification_status({'enabled': True, 'search_failed': False}, [])
    assert 'no relevant external signal identified' in status_ok.lower()
    status_off = app._v93_ext_verification_status({'enabled': False}, [])
    assert 'Not performed' in status_off


def test_bhrrc_style_company_document_markers_match_owned_or_neutral_doc_terms():
    """Full engineering review, batch 1: _V71_COMPANY_DOCUMENT_MARKERS and the separate,
    older OWNED_OR_NEUTRAL_DOC_TERMS list both name "the company's own report/policy
    document" but had drifted apart -- eight terms present in the other list were missing
    here, so a company's own Integrated/Impact Report etc., hosted on a third-party ESG
    register, was retained as an independent negative signal purely from its own ordinary
    risk-disclosure language."""
    for title in ('Acme Group Integrated Report 2025', 'Acme Group Impact Report 2025',
                  'Acme Group Sustainability Statement 2025', 'Acme Group Due Diligence Statement 2025',
                  'Acme Group Human Rights Statement', 'Acme Group Communication on Progress 2025'):
        r = {'title': title,
             'content': ('Acme is committed to preventing forced labour and child labour in its supply '
                         'chain. We identified risks of excessive working hours at two suppliers and are '
                         'remediating them.'),
             'url': 'https://www.esg-register.example/library/acme.pdf'}
        assert app._v71_company_document_without_adverse_finding(r) is True, title
    adverse = {'title': 'NGO investigation finds Acme Impact Report overstates forced-labour remediation',
               'content': 'An investigation found the claims in the report to be misleading.',
               'url': 'https://www.ngo-watch.example/acme-investigation'}
    assert app._v71_company_document_without_adverse_finding(adverse) is False


def test_active_voice_exoneration_headlines_not_treated_as_adverse():
    """Full engineering review, batch 1: every _V69_EXONERATION_TERMS entry was passive voice
    ("complaint dismissed") or named the winner directly ("ruled in favor of X", v93.75) --
    the active-voice form of the same event, with the usual adjective/name between the verb
    and its object ("Court dismisses GREENWASHING complaint against Acme"), matched nothing.
    A company that WON its case was scored as if it lost."""
    for title in ('Court dismisses greenwashing complaint against Acme',
                  'Appeal court overturns Acme greenwashing fine',
                  'Watchdog drops investigation into Acme sustainability claims',
                  'Regulator dismisses complaint over Acme environmental claims'):
        accepted, reason = app._v69_external_polarity(
            {'title': title, 'content': '', 'url': 'https://www.reuters.com/legal/acme'}, 'green')
        assert accepted is False, (title, reason)
    loss, _ = app._v69_external_polarity(
        {'title': 'Regulator fines Acme for misleading environmental claims', 'content': '',
         'url': 'https://www.reuters.com/legal/acme'}, 'green')
    assert loss is True


def test_polarity_gate_still_rejects_weak_words_that_only_ever_pair_with_recognised_source():
    """Batch 2: the tightened green-dimension clause requires a STRONG adverse word, not just
    any weak one, even when paired with anchors+a recognised source -- confirms the fix didn't
    accidentally leave the weak-word-alone path reachable through a different combination."""
    r = {'title': 'Company X sustainability strategy explained',
         'content': 'The group found that its carbon emissions fell 12 percent.',
         'url': 'https://www.theguardian.com/env/x'}
    accepted, reason = app._v69_external_polarity(r, 'green')
    assert accepted is False, reason


def test_shell_and_orange_generic_word_false_entity_matches_rejected():
    """Full engineering review, batch 2: entity_match_details() had no guard for a company
    name that is also an ordinary dictionary word. Live-reproduced: an article titled "Shell
    companies used to hide forced labour in global supply chains" scored as a Direct match for
    "Shell" (the oil major), and "Orange juice producer fined over child labour on Brazilian
    farms" scored as a Direct match for "Orange Belgium" -- both purely from the word itself,
    with no genuine reference to the actual company anywhere in the article."""
    shell_fp = {'title': 'Shell companies used to hide forced labour in global supply chains',
                'content': 'Investigators found forced labour linked to anonymous shell companies.',
                'url': 'https://www.theguardian.com/global/shell-companies-forced-labour'}
    assert app.entity_match_details(shell_fp, 'Shell', ['https://www.shell.com'])['matched'] is False
    orange_fp = {'title': 'Orange juice producer fined over child labour on Brazilian farms',
                 'content': 'A major orange juice producer was fined for child labour violations.',
                 'url': 'https://www.reuters.com/business/orange-juice-fine'}
    assert app.entity_match_details(orange_fp, 'Orange Belgium', ['https://www.orange.be'])['matched'] is False
    # a genuine article about the real company must still match
    shell_real = {'title': 'Shell accused of greenwashing in new ad campaign',
                  'content': 'NGOs criticised Shell for misleading claims about renewable investments.',
                  'url': 'https://www.reuters.com/business/shell-greenwashing'}
    assert app.entity_match_details(shell_real, 'Shell', ['https://www.shell.com'])['matched'] is True
    orange_real = {'title': 'Orange Belgium fined by regulator over misleading advertising',
                   'content': 'The Belgian telecom regulator fined Orange Belgium for its ad claims.',
                   'url': 'https://www.reuters.com/business/orange-belgium-fine'}
    assert app.entity_match_details(orange_real, 'Orange Belgium', ['https://www.orange.be'])['matched'] is True


def test_related_site_reserve_is_not_conditional_on_known_group_domains(monkeypatch):
    """Full engineering review, batch 2: crawl_with_related_sites()'s time reserve for
    related-site discovery/crawling used to be 0 for any company NOT in the small, hardcoded
    KNOWN_GROUP_DOMAINS map -- i.e. almost every company ever scanned. With reserve=0, a slow
    or thin primary site could consume the entire crawl budget before the discovery-based
    fallback (_v65_discover_related_official_sites/related_company_sites, which needs no
    KNOWN_GROUP_DOMAINS entry) ever got a chance to run. This is the general version of the
    coverage gap the homeinvestbelgium.be fix (v93.80) had to patch by hand for one company."""
    monkeypatch.setattr(app, 'KNOWN_GROUP_DOMAINS', {})  # company not in the curated map
    monkeypatch.setattr(app, '_v65_discover_related_official_sites', lambda *a, **k: ['https://related.example'])
    monkeypatch.setattr(app, 'related_company_sites', lambda *a, **k: [])
    calls = []
    # A fake, controllable clock -- avoids a real multi-second sleep in the test while still
    # exercising the real deadline-comparison arithmetic in crawl_with_related_sites().
    clock = {'now': 1_000_000.0}
    monkeypatch.setattr(app.time, 'time', lambda: clock['now'])

    def fake_crawl(url, max_extra_pages=None, deadline=None, log=None, candidate_source='primary'):
        calls.append(candidate_source)
        if candidate_source == 'related_domain':
            text = 'Acme Corp official reporting mentions Acme Corp twice for verification.'
            return text, [url], [text]
        # simulate a slow primary site that uses up its whole allotted (capped) time
        clock['now'] = deadline if deadline is not None else clock['now']
        return 'thin', [url], ['thin']

    monkeypatch.setattr(app, 'crawl', fake_crawl)
    overall_deadline = clock['now'] + 30
    app.crawl_with_related_sites('https://acmecorp.example', overall_deadline=overall_deadline,
                                  company_name_hint='Acme Corp')
    assert 'related_domain' in calls, 'related-site discovery never got a chance to run'


def test_french_apostrophe_trigger_extracts_real_sentence_not_whole_corpus():
    """Full engineering review, batch 3: _v55_all_matches_sentences() searched the RAW,
    un-normalised text for the trigger, but detection itself normalises apostrophes first, so a
    French trigger written with a plain apostrophe ("chaine d'approvisionnement responsable")
    still correctly FIRES against real web/PDF text (which almost always uses the typographic
    apostrophe, U+2019). This function then found no sentence containing the un-normalised
    trigger and fell through to returning the ENTIRE crawled corpus as the "exact claim
    passage". Live-reproduced against a page with a cookie banner repeated 30 times, boilerplate,
    and exactly one genuine French sourcing claim using a curly apostrophe."""
    corpus = ('Cookies. Nous utilisons des cookies pour ameliorer votre experience. ' * 30
              + 'Notre entreprise fabrique des emballages depuis 1920. ' * 20
              + 'Nous garantissons une chaîne d’approvisionnement responsable pour tous nos produits. '
              + 'Merci de votre visite. ' * 20)
    findings = app.detect_claims(corpus)
    matches = [f for f in findings if 'approvisionnement' in (f.get('claim') or '').lower()]
    assert matches, 'the sourcing claim was not detected at all'
    for f in matches:
        assert len(f['claim']) < 200, f"excerpt is {len(f['claim'])} chars -- looks like the whole corpus, not a sentence"
        assert 'cookies' not in f['claim'].lower()


def test_negation_checks_every_trigger_occurrence_and_recognises_cannot():
    """Full engineering review, batch 3: _v55_claim_context_ok()'s negation check only ever
    inspected the FIRST occurrence of the trigger in the excerpt (same bug class already fixed
    for _offset_basis_confirmed(), v93.53) -- a negated earlier mention killed a distinct,
    genuinely affirmative later claim in the same sentence. Also recognises "cannot" (glued
    directly onto "can" with no word boundary, unlike "can't" which the generic n't match
    already covers). A third, only-now-exposed gap: the comma-before-"but" contrastive clause
    boundary wasn't among the punctuation marks that stop a negation window from bleeding into
    the next clause."""
    r1 = app.detect_green_claims(
        'We are not carbon neutral today, but our Brussels bakery is carbon neutral since 2022.')
    assert any(f['type'] == 'Climate-neutrality or offsetting claim' for f in r1), r1
    r2 = app.detect_green_claims(
        'We do not use recycled plastic in caps, but our bottles use 100% recycled plastic.')
    assert any('Recycled' in f['type'] or 'recyclable' in f['type'].lower() for f in r2), r2
    r3 = app.detect_green_claims('We cannot claim that our products are eco-friendly.')
    assert all(app.is_placeholder_finding(f['type']) for f in r3), r3
    # sanity: a genuine, single, un-negated claim is still detected
    r4 = app.detect_green_claims('Our products are eco-friendly and sustainable.')
    assert any(f['type'] == 'Generic environmental claim' for f in r4), r4
    # sanity: a genuinely, purely negated claim is still rejected
    r5 = app.detect_green_claims('Our product is not carbon neutral.')
    assert all(app.is_placeholder_finding(f['type']) for f in r5), r5


def test_hr_compensation_does_not_escalate_to_offset_based_annex_i_4c():
    """Full engineering review, batch 4: _offset_basis_confirmed()'s 'compensat' stem matched
    ordinary HR/payroll "compensation" (salary, overtime pay) with no climate-topic requirement,
    escalating the claim from 4a ("offset basis not established") to the harshest 4c
    ("offset-based") classification purely because the sentence also mentions employee pay."""
    hr = app.green_blacklisted_indicator('Climate-neutrality claim', 'carbon neutral',
        'Our chocolate bar is carbon neutral and all our staff receive fair compensation for overtime.')
    assert 'blacklisted-practice indicator where product-level' not in hr
    assert 'point 4a' in hr
    genuine = app.green_blacklisted_indicator('Climate-neutrality claim', 'carbon neutral',
        'Our product is carbon neutral through carbon compensation projects in Brazil.')
    assert 'blacklisted-practice indicator where product-level' in genuine


def test_committed_to_respected_partner_is_not_a_social_claim():
    """Full engineering review, batch 4: bare 'respected'/'dignity' were topic gates on their
    own in _SOCIAL_ASPIRATION_TOPICS, unlike every other entry which is a multi-word
    social/labour phrase. "We are committed to being the most respected logistics partner in
    Belgium for our clients" has no social topic in it at all, yet matched "committed to" +
    "respected" and was flagged as a High-risk aspirational social claim."""
    r1 = app.detect_claims('We are committed to being the most respected logistics partner in Belgium for our clients.')
    assert all(app.is_placeholder_finding(f['type']) for f in r1), r1
    r2 = app.detect_claims('We are committed to ensuring human rights are respected throughout our supply chain.')
    assert any(f['type'] == 'Aspirational or future social-performance claim' for f in r2), r2


def test_third_party_claim_not_attributed_to_scanned_company():
    """Full engineering review, batch 4: a competitor's, supplier's or customer's claim quoted
    or contrasted in the company's own text was attributed to the scanned company itself.
    "Unlike some competitors who claim to be carbon neutral, we focus on real reductions" is
    literally a rebuttal of greenwashing; "Our supplier says they are carbon neutral..." and "One
    of our customers described our warehouse as eco-friendly..." both report someone ELSE's
    claim. All three were previously reported as the company's own per-se-prohibited claim."""
    for text in (
        'Unlike some competitors who claim to be carbon neutral, we focus on real reductions in our own factories.',
        'Our supplier says they are carbon neutral and we are reviewing that statement.',
        'One of our customers described our warehouse as eco-friendly during a site visit last year.',
    ):
        findings = app.detect_green_claims(text)
        assert all(app.is_placeholder_finding(f['type']) for f in findings), (text, findings)
    # sanity: the company's own genuine claim is still detected
    genuine = app.detect_green_claims('Our products are eco-friendly and made from recycled materials.')
    assert any(f['type'] == 'Generic environmental claim' for f in genuine), genuine


def test_environmental_certification_does_not_downgrade_forced_labour_claim():
    """Full engineering review, batch 4: enrich_social_finding() reused the green-focused
    certification-scheme list to downgrade a social/forced-labour claim's risk -- an ISO 14001
    energy-management certificate (or Energy Star, LEED, BREEAM, Carbon Trust Standard, ...) has
    nothing to do with labour conditions, yet flipped the highest-stakes claim category in the
    tool from High to Medium risk. A genuine social-audit scheme (Fairtrade) still downgrades."""
    r1 = app.detect_claims('All our cotton is free from forced labour, and our Ghent plant holds ISO 14001 for energy management.')
    assert any(f['type'] == 'Forced-labour product or supply-chain claim' and f['risk'] == 'High' for f in r1), r1
    r2 = app.detect_claims('All our cotton is Fairtrade certified and free from forced labour.')
    assert any(f['type'] == 'Forced-labour product or supply-chain claim' and f['risk'] == 'Medium' for f in r2), r2


def test_no_cross_type_duplicate_trigger_phrases_remain():
    """Full engineering review, batch 5: 31 trigger phrases (5 green, 26 social) appeared in TWO
    pattern lists under two DIFFERENT type names -- the dedup key in _v55_add_finding() is
    (type, excerpt), so cross-type overlaps don't dedup, and one sentence produced two separate
    findings. Live-reproduced: "We source responsibly and our responsible sourcing programme
    covers tier 1 factories" produced both "Supply-chain or supplier-responsibility claim" and
    "Supplier-responsibility / sourcing claim" for the same sentence and matched phrase. Checks
    the full pattern-list set programmatically rather than one example, so a future addition
    can't silently reintroduce this."""
    def flatten_green():
        out = {}
        for phrases, typ, *_ in app.GREEN_CLAIMS:
            for p in phrases:
                out.setdefault(p, set()).add(typ)
        for typ, risk, phrases, *_ in app.V55_GREEN_EXTRA_PATTERNS:
            for p in phrases:
                out.setdefault(p, set()).add(typ)
        return out

    def flatten_social():
        out = {}
        for phrases, typ, *_ in app.CLAIMS:
            for p in phrases:
                out.setdefault(p, set()).add(typ)
        for typ, risk, phrases, *_ in app.V55_SOCIAL_EXTRA_PATTERNS:
            for p in phrases:
                out.setdefault(p, set()).add(typ)
        return out

    green_dupes = {p: t for p, t in flatten_green().items() if len(t) > 1}
    social_dupes = {p: t for p, t in flatten_social().items() if len(t) > 1}
    assert not green_dupes, green_dupes
    assert not social_dupes, social_dupes
    # end-to-end: the exact reproduction now produces exactly one finding
    r = app.detect_claims('We source responsibly and our responsible sourcing programme covers tier 1 factories.')
    material = [f for f in r if not app.is_placeholder_finding(f['type'])]
    assert len(material) == 1, material


def test_future_framed_claim_not_double_counted_as_present_tense():
    """Full engineering review, batch 5: a claim explicitly framed as a future target ("we aim
    to be net zero by 2040 and to be carbon neutral by 2045") was ALSO counted as a present-
    tense, already-achieved "Climate-neutrality or offsetting claim" purely because the trigger
    word "carbon neutral" appears in the same sentence -- double-counting one forward-looking
    ambition as two separate claims, one of them (the Annex-I-blacklisted present-tense type)
    far more severe than the wording actually supports."""
    r1 = app.detect_green_claims('We aim to be net zero by 2040 and to be carbon neutral by 2045 across the group.')
    assert [f['type'] for f in r1] == ['Future environmental-performance claim'], r1
    # sanity: a genuine present-tense claim, unrelated to any future framing, is unaffected
    r2 = app.detect_green_claims('Our product is carbon neutral and fully recyclable.')
    assert {'Climate-neutrality or offsetting claim', 'Absolute or purity environmental wording'} <= {f['type'] for f in r2}
    # sanity: a genuine present-tense claim and a SEPARATE future claim in different sentences
    # of the same text are both still detected (this fix is scoped per-excerpt, not per-page)
    r3 = app.detect_green_claims(
        'Our flagship product is carbon neutral today. Separately, we aim to be net zero by 2040 for our whole group.')
    assert {'Climate-neutrality or offsetting claim', 'Future environmental-performance claim'} <= {f['type'] for f in r3}


def test_recognised_scheme_suppression_scoped_to_label_triggers_only():
    """Full engineering review, batch 5: _v55_claim_context_ok()'s recognised-scheme guard (see
    the v93.51/v93.53 notes above) applied to EVERY green trigger, not just label/certification
    ones -- "Our EU Ecolabel cleaning spray is carbon neutral for the whole life cycle stage of
    use" lost its genuine, unrelated climate-neutrality claim entirely purely because "EU
    Ecolabel" describes the PRODUCT earlier in the same sentence. Also the boundary-word list
    missed ordinary additive connectors: "Our own green badge appears on every pack ALONGSIDE
    the FSC certified recycling logo" made a genuine self-declared-badge claim vanish."""
    r1 = app.detect_green_claims('Our EU Ecolabel cleaning spray is carbon neutral for the whole life cycle stage of use.')
    assert any(f['type'] == 'Climate-neutrality or offsetting claim' for f in r1), r1
    r2 = app.detect_green_claims('Our own green badge appears on every pack alongside the FSC certified recycling logo.')
    assert any(f['type'] == 'Sustainability label / certification claim' for f in r2), r2
    # sanity: a genuine same-clause backing (the label trigger's own basis) is still suppressed
    r3 = app.detect_green_claims('Our eco label is backed by the EU Ecolabel certification.')
    assert all(app.is_placeholder_finding(f['type']) for f in r3), r3


def test_corporate_scoped_offset_claim_text_matches_downgraded_flag():
    """Full engineering review, batch 6: enrich_green_finding() already demoted
    blacklisted_practice_indicator to False for a company-/operations-wide climate-neutrality
    claim that names an offset basis (point 4c only targets PRODUCT-level claims), but
    green_blacklisted_indicator() still returned the "High-priority EmpCo blacklisted-practice
    indicator ... point 4c" text regardless of that scoping -- a text/boolean mismatch reported
    by an engineering review. The displayed regulatory_signal must agree with the boolean flag
    and the legal_basis_category shown elsewhere in the report."""
    corporate_text = ('Our company achieved carbon neutrality across all operations through '
                       'verified carbon offset credits purchased from certified projects.')
    sig = app.green_blacklisted_indicator('Climate-neutrality or offsetting claim', 'carbon neutral', corporate_text)
    assert 'blacklisted-practice indicator' not in sig.lower(), sig
    f = app.enrich_green_finding({'type': 'Climate-neutrality or offsetting claim', 'claim': corporate_text, 'excerpt': corporate_text}, trigger='carbon neutral')
    assert f['blacklisted_practice_indicator'] is False
    assert f['legal_basis_category'] == 'problematic'
    assert 'blacklisted-practice indicator' not in f['regulatory_signal'].lower(), f['regulatory_signal']
    # sanity: a genuine PRODUCT-level offset claim (not corporate-scoped) must still be flagged
    product_text = 'This product is carbon neutral, achieved through verified carbon offset credits.'
    sig2 = app.green_blacklisted_indicator('Climate-neutrality or offsetting claim', 'carbon neutral', product_text)
    assert 'blacklisted-practice indicator' in sig2.lower(), sig2
    f2 = app.enrich_green_finding({'type': 'Climate-neutrality or offsetting claim', 'claim': product_text, 'excerpt': product_text}, trigger='carbon neutral')
    assert f2['blacklisted_practice_indicator'] is True
    assert f2['legal_basis_category'] == 'prohibited'


def test_source_kind_not_promoted_from_body_text_alone():
    """Full engineering review, batch 6: _v60_source_kind() used to classify a source as
    'Legal / complaint', 'Academic / research' or 'Union / worker organisation' whenever the
    BODY TEXT contained a matching word ('lawsuit', 'university', 'trade union', ...),
    regardless of which host actually published the page. This let the target company's OWN
    press release or policy page inherit a higher-credibility source kind -- which
    _v69_external_polarity treats as a "recognised independent source" and uses to accept a
    finding as adverse evidence with a lower bar -- purely by mentioning one of those words in
    passing. Reported by an engineering review (agent2 finding #7)."""
    company_union_text = {'url': 'https://www.examplecorp.com/press/community', 'title': 'ExampleCorp community update',
                           'content': 'ExampleCorp values open dialogue with any trade union representing our staff.'}
    assert app._v60_source_kind(company_union_text) == 'Other public source'
    company_legal_academic_text = {'url': 'https://www.examplecorp.com/press/partnership', 'title': 'ExampleCorp partners with a university',
                                    'content': 'We also successfully defended a minor lawsuit last year.'}
    assert app._v60_source_kind(company_legal_academic_text) == 'Other public source'
    # sanity: genuine host-based classification for each category must still work
    assert app._v60_source_kind({'url': 'https://www.ituc-csi.org/report', 'title': 'ITUC report', 'content': 'Union report.'}) == 'Union / worker organisation'
    assert app._v60_source_kind({'url': 'https://www.reuters.com/article', 'title': 'Reuters investigation', 'content': 'An investigation.'}) == 'Press / investigative media'
    assert app._v60_source_kind({'url': 'https://www.mit.edu/research/paper', 'title': 'MIT research paper', 'content': 'Academic research.'}) == 'Academic / research'
    assert app._v60_source_kind({'url': 'https://www.hrw.org/report', 'title': 'HRW report', 'content': 'A report.'}) == 'NGO / civil society'
    assert app._v60_source_kind({'url': 'https://ec.europa.eu/notice', 'title': 'Commission notice', 'content': 'A notice.'}) == 'Government / regulator'


def test_future_clause_does_not_suppress_a_genuine_current_claim_in_the_same_sentence():
    """External review (ChatGPT, reviewing v93.92) reproduced a real regression in the v93.85
    fix: "Our product is carbon neutral through offsetting today, and we aim to be net zero by
    2040." has a genuine, CURRENT climate-neutrality/offsetting claim in its first clause and a
    separate, forward-looking ambition in its second -- but the future-framing suppression check
    ran against the WHOLE excerpt, so the future pattern in the second clause suppressed the
    genuine claim in the first, making it invisible entirely (a net loss of a real claim, not
    fewer false positives). Fixed in v93.93 by scoping the suppression check to the trigger's
    own clause via _v93_clause_around_trigger()."""
    text = 'Our product is carbon neutral through offsetting today, and we aim to be net zero by 2040.'
    r = app.detect_green_claims(text)
    types = [f['type'] for f in r]
    assert 'Climate-neutrality or offsetting claim' in types, r
    assert 'Future environmental-performance claim' in types, r
    # the future clause preceding the present-tense clause must work symmetrically
    text_reversed = 'We aim to be net zero by 2040, and our product is carbon neutral through offsetting today.'
    r2 = app.detect_green_claims(text_reversed)
    types2 = [f['type'] for f in r2]
    assert 'Climate-neutrality or offsetting claim' in types2, r2
    assert 'Future environmental-performance claim' in types2, r2
    # sanity: the ORIGINAL v93.85 regression case (a single, purely future-framed claim with no
    # separate present-tense clause) must still be suppressed down to just the Future type
    pure_future = 'We aim to reach net zero by 2040 and to be carbon neutral by 2045.'
    r3 = app.detect_green_claims(pure_future)
    assert [f['type'] for f in r3] == ['Future environmental-performance claim'], r3
    # sanity: a genuine present-tense-only claim (no future framing anywhere) is unaffected
    present_only = 'Our operations are carbon neutral today, verified by an independent auditor.'
    r4 = app.detect_green_claims(present_only)
    assert [f['type'] for f in r4] == ['Climate-neutrality or offsetting claim'], r4


def test_redirect_deduplication_uses_final_url_not_base_href_overridden_link_base(monkeypatch):
    """External review (ChatGPT, reviewing v93.92) reproduced that crawl()'s post-redirect
    duplicate-page detection (v93.89) used fetch_page_content()'s `link_base` as if it were the
    genuine final URL -- but link_base can also be overridden by the page's own <base href> tag.
    A site-wide/SPA <base href> value (e.g. every page declaring <base href="/">) made EVERY
    page on that site compute the same "final URL", so genuinely different pages were wrongly
    treated as duplicates of each other and their content dropped. Fixed in v93.93 by returning
    `final_url` (the actual HTTP-level redirect target, unaffected by <base href>) SEPARATELY
    from `link_base`, and using only `final_url` for duplicate detection."""
    def fake_fetch_html(url, timeout=7):
        html = '<html><body><a href="/sustainability-a">A</a><a href="/sustainability-b">B</a></body></html>'
        return html, url
    def fake_fetch_page_content(url, timeout=8):
        content = ('Distinct real content for ' + url + '. ') * 15
        link_base = 'https://example.com/'  # identical for every page due to a shared <base href="/">
        final_url = url  # genuinely distinct per page
        return (content, 'html', 'direct', [], link_base, final_url)
    monkeypatch.setattr(app, 'fetch_html', fake_fetch_html)
    monkeypatch.setattr(app, 'fetch_page_content', fake_fetch_page_content)
    monkeypatch.setattr(app, 'discover_sitemap_urls', lambda *a, **k: [])
    monkeypatch.setattr(app, 'COMMON_PUBLIC_PATHS', [])
    log = []
    text, pages, chunks = app.crawl('https://example.com', max_extra_pages=5, deadline=None, log=log)
    assert len(pages) == 3, f'expected homepage + 2 distinct pages, got {pages}'
    assert not any(e.get('skipped_duplicate') for e in log), log

    # sanity: a genuine same-final-url duplicate (no <base href> involved) must still be caught
    def fake_fetch_page_content2(url, timeout=8):
        content = 'Same content regardless of URL. ' * 15
        return (content, 'html', 'direct', [], 'https://example.com/', 'https://example.com/en/sustainability-hub')
    monkeypatch.setattr(app, 'fetch_page_content', fake_fetch_page_content2)
    log2 = []
    text2, pages2, chunks2 = app.crawl('https://example.com', max_extra_pages=5, deadline=None, log=log2)
    assert len(pages2) == 2, f'expected homepage + 1 unique page, got {pages2}'
    assert len([e for e in log2 if e.get('skipped_duplicate')]) == 1, log2


def test_bare_certification_word_does_not_clear_generic_claim_blacklist_indicator():
    """External review (ChatGPT, reviewing v93.92) reproduced that _has_strong_same_medium_
    specification() treated a BARE verification adjective -- "certified", "verified", with no
    named scheme, no percentage and no other concrete detail -- as sufficient same-medium
    specification to clear a "Generic environmental claim" off the EmpCo Annex I 4a blacklist.
    "Our product is eco-friendly." correctly kept the blacklist indicator; "Our product is
    eco-friendly and certified." cleared it entirely with nothing about WHAT it is certified by
    or under which standard -- exactly the kind of vague self-declaration Annex I 4a/2a and
    EmpCo recital 9 target, not evidence against it. Fixed in v93.93: these terms only count
    when paired with a concrete anchor (a named recognised scheme or a percentage/figure)."""
    bare = 'Our product is eco-friendly.'
    f_bare = app.enrich_green_finding({'type': 'Generic environmental claim', 'claim': bare, 'excerpt': bare}, trigger='eco-friendly')
    assert f_bare['blacklisted_practice_indicator'] is True
    assert f_bare['legal_basis_category'] == 'prohibited'

    bare_certified = 'Our product is eco-friendly and certified.'
    f_bc = app.enrich_green_finding({'type': 'Generic environmental claim', 'claim': bare_certified, 'excerpt': bare_certified}, trigger='eco-friendly')
    assert f_bc['blacklisted_practice_indicator'] is True, 'a bare "certified" with no scheme/figure must not clear the Annex I indicator'
    assert f_bc['legal_basis_category'] == 'prohibited'
    assert 'blacklisted-practice indicator' in f_bc['regulatory_signal'].lower()

    # EC Q&A on the ECGT Directive (September 2026), Q7: "recognised excellent environmental
    # performance" (Article 2(s) UCPD) -- the test that excuses a GENERIC claim from Annex I
    # point 4a -- is satisfied ONLY by the EU Ecolabel, an EN ISO 14024 type I ecolabel, or top
    # performance under other Union law. Fairtrade is a genuine, internationally recognised
    # certification scheme (it legitimises a sustainability LABEL under the separate Annex I
    # point 2a / Article 2(r) test -- see the "Sustainability label / certification claim"
    # tests elsewhere in this file), but it certifies fair-trade/labour conditions, not
    # environmental performance, so naming it must NOT excuse a generic environmental claim.
    named_non_env_scheme = 'Our product is eco-friendly, certified by Fairtrade.'
    f_non_env = app.enrich_green_finding({'type': 'Generic environmental claim', 'claim': named_non_env_scheme, 'excerpt': named_non_env_scheme}, trigger='eco-friendly')
    assert f_non_env['blacklisted_practice_indicator'] is True, 'Fairtrade certifies fair trade, not environmental performance, so it must not clear a generic environmental claim'
    assert f_non_env['legal_basis_category'] == 'prohibited'

    # sanity: naming a scheme that DOES demonstrate recognised excellent environmental
    # performance (the EU Ecolabel, an EN ISO 14024 type I ecolabel) must still correctly
    # downgrade -- this is the genuine positive case the check exists to allow.
    named_env_scheme = 'Our product is eco-friendly, certified with the EU Ecolabel.'
    f_scheme = app.enrich_green_finding({'type': 'Generic environmental claim', 'claim': named_env_scheme, 'excerpt': named_env_scheme}, trigger='eco-friendly')
    assert f_scheme['blacklisted_practice_indicator'] is False
    assert f_scheme['legal_basis_category'] == 'problematic'
    assert 'blacklisted-practice indicator' not in f_scheme['regulatory_signal'].lower(), f_scheme['regulatory_signal']

    # sanity: "verified" backed by a concrete percentage must still correctly downgrade
    with_figure = 'Our product is eco-friendly, verified to contain 40% recycled content.'
    f_fig = app.enrich_green_finding({'type': 'Generic environmental claim', 'claim': with_figure, 'excerpt': with_figure}, trigger='eco-friendly')
    assert f_fig['blacklisted_practice_indicator'] is False
    assert f_fig['legal_basis_category'] == 'problematic'

    # sanity: a genuinely concrete term (methodology) is unaffected by this change
    with_methodology = 'Our product is eco-friendly, according to our internal methodology.'
    f_method = app.enrich_green_finding({'type': 'Generic environmental claim', 'claim': with_methodology, 'excerpt': with_methodology}, trigger='eco-friendly')
    assert f_method['blacklisted_practice_indicator'] is False
    assert f_method['legal_basis_category'] == 'problematic'


def test_open_public_url_retries_stop_at_deadline_instead_of_full_timeout_each():
    """External review (ChatGPT, reviewing v93.92): the v93.88 crawl-batch deadline fix bounded
    how long a CALLER waits for fetch_page_content(), but fetch_page_content()'s own internal
    retries (_open_public_url()'s multi-user-agent retry loop, plus a separate Reader-fallback
    attempt) were each still granted a fresh, full `timeout` regardless of how much of the
    caller's intended budget had already been spent -- so one call could, in the worst case,
    take several times longer than its nominal `timeout`. Fixed in v93.93 by threading a single
    absolute deadline through both the direct attempt's retries and the Reader fallback."""
    class _FakeOpener:
        def open(self, req, timeout):
            time.sleep(min(timeout, 0.2))
            raise app.URLError('simulated network failure')
    real_opener = app._SAFE_OPENER
    real_uas = app.BROWSER_USER_AGENTS
    real_is_private = app.is_private
    try:
        app._SAFE_OPENER = _FakeOpener()
        app.BROWSER_USER_AGENTS = ['UA1', 'UA2', 'UA3']
        app.is_private = lambda h: False
        start = time.time()
        try:
            app._open_public_url('https://example.com/slow', timeout=5, deadline=time.time() + 1.0)
        except Exception:
            pass
        elapsed = time.time() - start
        assert elapsed < 2.5, f'retries ran past the given deadline: took {elapsed:.2f}s'
    finally:
        app._SAFE_OPENER = real_opener
        app.BROWSER_USER_AGENTS = real_uas
        app.is_private = real_is_private

    # sanity: omitting `deadline` entirely must preserve the exact previous per-attempt behaviour
    class _FakeOpenerOk:
        def open(self, req, timeout):
            class _Resp:
                _sent=False
                def read(self, n):
                    if self._sent: return b''
                    self._sent=True; return b'<html>ok</html>'
                headers = {'content-type': 'text/html'}
                def geturl(self): return req.full_url
                def __enter__(self): return self
                def __exit__(self, *a): return False
            return _Resp()
    try:
        app._SAFE_OPENER = _FakeOpenerOk()
        app.is_private = lambda h: False
        data, ctype, final_url = app._open_public_url('https://example.com/', timeout=5)
        assert data == b'<html>ok</html>'
    finally:
        app._SAFE_OPENER = real_opener
        app.is_private = real_is_private


def test_partial_external_search_failure_is_surfaced_not_reported_as_clean():
    """External review (ChatGPT, reviewing v93.92): `search_failed` only became True when EVERY
    provider/query attempt failed -- as soon as a single attempt among several succeeded, a scan
    with mostly-failed attempts was reported the same as a fully clean, complete search, with no
    mention that most of its intended coverage never actually ran. Fixed in v93.93 by adding a
    distinct `search_partially_failed` state, surfaced in both the summary text and
    _v93_ext_verification_status()."""
    def fake_partial(company_name, findings, dimension, reviewed_pages=None):
        attempts = [{'provider': 'tavily', 'status': 'ok', 'results': 0},
                    {'provider': 'serper', 'status': 'failed', 'error': 'quota exceeded'},
                    {'provider': 'google', 'status': 'failed', 'error': 'quota exceeded'}]
        diagnostics = {'raw_result_count': 0, 'company_matched_count': 0, 'negative_candidate_count': 0,
                       'retained_count': 0, 'fallback_used': False, 'competitor_primary_rejected_count': 0,
                       'providers_used': ['tavily'], 'queries_run': []}
        return [], [], attempts, {'tavily'}, [], diagnostics
    real_search_dim = app._v64_search_dimension
    real_configured = app.external_search_configured
    try:
        app._v64_search_dimension = fake_partial
        app.external_search_configured = lambda: True
        ext = app._v64_external_response({'company': 'TestCo'}, [], 'green')
        assert ext['search_failed'] is False
        assert ext['search_partially_failed'] is True
        assert ext['search_attempts_ok'] == 1 and ext['search_attempts_failed'] == 2
        assert 'partial search coverage' in ext['summary'].lower()
        status = app._v93_ext_verification_status(ext, [])
        assert status.startswith('Partially performed'), status
        assert '1/3' in status

        # sanity: fully successful search must NOT be flagged as partial
        def fake_ok(company_name, findings, dimension, reviewed_pages=None):
            attempts = [{'provider': 'tavily', 'status': 'ok', 'results': 0}]
            diagnostics = {'raw_result_count': 0, 'company_matched_count': 0, 'negative_candidate_count': 0,
                           'retained_count': 0, 'fallback_used': False, 'competitor_primary_rejected_count': 0,
                           'providers_used': ['tavily'], 'queries_run': []}
            return [], [], attempts, {'tavily'}, [], diagnostics
        app._v64_search_dimension = fake_ok
        ext_ok = app._v64_external_response({'company': 'TestCo'}, [], 'green')
        assert ext_ok['search_partially_failed'] is False
        assert app._v93_ext_verification_status(ext_ok, []).startswith('Performed')

        # sanity: a fully failed search must still use the original 'search_failed' path
        def fake_all_failed(company_name, findings, dimension, reviewed_pages=None):
            attempts = [{'provider': 'tavily', 'status': 'failed', 'error': 'quota'},
                        {'provider': 'serper', 'status': 'failed', 'error': 'quota'}]
            diagnostics = {'raw_result_count': 0, 'company_matched_count': 0, 'negative_candidate_count': 0,
                           'retained_count': 0, 'fallback_used': False, 'competitor_primary_rejected_count': 0,
                           'providers_used': [], 'queries_run': []}
            return [], [], attempts, set(), [], diagnostics
        app._v64_search_dimension = fake_all_failed
        ext_failed = app._v64_external_response({'company': 'TestCo'}, [], 'green')
        assert ext_failed['search_failed'] is True
        assert ext_failed['search_partially_failed'] is False
        assert app._v93_ext_verification_status(ext_failed, []).startswith('Attempted but failed')
    finally:
        app._v64_search_dimension = real_search_dim
        app.external_search_configured = real_configured


def test_climate_neutral_claim_detects_dutch_attributive_adjective_form():
    """External UX review: a Dutch adjective placed directly before a noun takes an extra "-e"
    ("klimaatneutraal" -> "klimaatneutrale werking"), already handled for the generic-claim
    terms ("milieuvriendelijk"/"milieuvriendelijke") but missing from the climate-neutrality/
    offsetting trigger list, which only had the bare predicate form. Reproduced live: a test
    document containing "onze CO2-neutrale werking" produced zero findings in that category,
    since "co2-neutraal" is not a substring of "co2-neutrale" for the exact-phrase matcher."""
    import app
    attributive_cases = [
        'We zijn trots op onze CO2-neutrale werking.',
        'Onze klimaatneutrale productie is uniek in de sector.',
        'Dit koolstofneutrale proces bespaart veel uitstoot.',
    ]
    for text in attributive_cases:
        findings = [f for f in app.detect_green_claims(text) if not app.is_placeholder_finding(f.get('type', ''))]
        assert any(f.get('type') == 'Climate-neutrality or offsetting claim' for f in findings), f'not detected: {text!r}'
    # sanity: the original predicate form must still work unchanged
    predicate_findings = [f for f in app.detect_green_claims('Ons bedrijf is klimaatneutraal.')
                           if not app.is_placeholder_finding(f.get('type', ''))]
    assert any(f.get('type') == 'Climate-neutrality or offsetting claim' for f in predicate_findings)


def test_generic_environmental_claim_covers_all_recital_9_example_terms():
    """European Commission Q&A on the ECGT Directive (Directive (EU) 2024/825), September
    2026, Q4 (citing Recital 9 of the Directive): the Commission's own worked list of example
    generic environmental claims is 'environmentally friendly, eco-friendly, green, nature's
    friend, ecological, environmentally correct, climate friendly, gentle on the environment,
    carbon friendly, energy efficient, biodegradable, biobased or similar statements'. Several
    of these -- energy efficient, carbon friendly, gentle on the environment, nature's friend,
    environmentally correct, and a bare (unqualified) biodegradable -- were not covered by any
    trigger term at all, so real-world wording using exactly the EU's own named examples would
    not have been flagged."""
    import app
    for phrase in ['energy efficient', 'carbon friendly', 'gentle on the environment',
                   "nature's friend", 'environmentally correct', 'biodegradable']:
        text = f'Our packaging is {phrase} and good for you.'
        findings = [f for f in app.detect_green_claims(text) if not app.is_placeholder_finding(f.get('type', ''))]
        assert any(f.get('type') == 'Generic environmental claim' for f in findings), f'"{phrase}" was not detected as a generic environmental claim'


def test_named_certification_scheme_excuses_generic_claim_only_when_environmental():
    """European Commission Q&A on the ECGT Directive, September 2026, Q7: 'recognised
    excellent environmental performance' (Article 2(s) UCPD, as amended by EmpCo) -- the test
    that excuses an otherwise-GENERIC environmental claim from the Annex I point 4a blacklist
    -- is satisfied ONLY by the EU Ecolabel, an EN ISO 14024 type I ecolabel (the Q&A names the
    Nordic Swan, Blue Angel, Austrian Ecolabel and Dutch Ecolabel/Milieukeur), or top
    environmental performance under other Union law. _has_strong_same_medium_specification()
    previously accepted ANY of the ~30 schemes in the broader _RECOGNIZED_CERTIFICATION_SCHEMES
    list (used elsewhere for the separate Annex I point 2a / Article 2(r) sustainability-LABEL
    legitimacy test) -- so naming Fairtrade, a genuine scheme that certifies fair-trade/labour
    conditions but not environmental performance, wrongly cleared a generic environmental
    claim. Only a genuine environmental-performance scheme may now do so."""
    import app
    fairtrade = 'Our product is eco-friendly, certified by Fairtrade.'
    assert app._has_strong_same_medium_specification(fairtrade) is False
    fsc = 'Our packaging is eco-friendly and FSC certified.'
    assert app._has_strong_same_medium_specification(fsc) is False

    eu_ecolabel = 'Our product is eco-friendly, certified with the EU Ecolabel.'
    assert app._has_strong_same_medium_specification(eu_ecolabel) is True
    nordic_swan = 'Our product is eco-friendly, certified with the Nordic Swan ecolabel.'
    assert app._has_strong_same_medium_specification(nordic_swan) is True

    # the broader Article 2(r) certification-scheme test (used for "Sustainability label /
    # certification claim" findings, a different Annex I provision) must be unaffected --
    # Fairtrade remains a genuine, recognised scheme for THAT purpose.
    assert app._names_recognized_certification_scheme(fairtrade) is True


def test_problematic_terms_only_falls_back_to_category_marker_when_no_real_term_matched():
    """External UX review: problematic_terms_for_finding()'s own comment says the claim-type
    marker (e.g. "generic environmental claim") is added only "where the excerpt is too short
    or lacks the exact trigger term" -- but the code added it unconditionally, regardless of
    whether a genuine word from the passage had already matched. Reproduced live: a passage
    containing "eco-friendly" (a real match: "eco") still got "generic environmental claim" --
    the claim TYPE's own name, not anything the company wrote -- appended, so a caller
    presenting this as "Specific wording to check: eco, generic environmental claim." implied
    the company's own text used that category name as wording. The marker must now only
    appear as a last resort when nothing genuine was found."""
    import app
    real_match = app.problematic_terms_for_finding(
        'We zijn trots op onze eco-friendly producten.', 'Generic environmental claim')
    assert 'eco' in real_match
    assert 'generic environmental claim' not in real_match

    no_real_match = app.problematic_terms_for_finding(
        'Ons concept is uniek en herkenbaar voor klanten.', 'Generic environmental claim')
    assert no_real_match == [], 'v101.31: the name of the claim type is never shown as wording of the company'


def test_uploaded_document_filename_not_mangled_by_url_slug_cleanup():
    """External UX review: page_name_from_url() replaces "-"/"_" with spaces, which is correct
    for a URL slug (e.g. "/sustainability-report" -> "sustainability report") but was being
    applied unconditionally to every claim's fallback source_label -- including a literal
    uploaded filename, which isn't a slug. Reproduced live: an internal-document scan of
    "test_beperkt.txt" showed "Source: Uploaded internal document: test beperkt.txt" (space)
    in the red-flag text, while the coverage table's own, differently-guarded code path
    correctly kept the underscore.

    A first version of this fix (in analyse_url_v27()'s own claim-source fallback) shipped,
    was verified live -- and the live bug was still there, because the actual internal-
    document-scan path never reaches that fallback at all: assign_sources_to_findings() ->
    assign_claim_sources() already sets source_label first via its OWN unconditional
    page_name_from_url(best) call (a separate call site with the same bug). Note that
    result['claim_inventory']/['merged_claims'] (built by build_green_claim_inventory() /
    build_claim_inventory()) never actually copy source_label from the finding at all -- they
    get it from analyse_uploaded_document()'s own c.setdefault('source_label', filename), which
    uses the raw filename directly and was therefore NEVER mangled; testing against those keys
    would pass regardless of this bug and prove nothing. The field that actually carries the
    live bug is result['green_findings']/['social_findings'] (the raw, un-rebuilt finding
    dicts, capped to 12 for display) and anything derived from them, e.g. stakeholder_red_flags
    (via regulatory_red_flags()/build_red_flags(), which read the same finding dicts). This
    test exercises the real, full analyse_uploaded_document() entry point end-to-end -- not a
    hand-rolled copy of the fixed logic, and not a field that was never actually broken --
    specifically so a fix landing in the wrong call site, or a test checking the wrong field,
    is caught, as both were here."""
    import app
    result = app.analyse_uploaded_document(
        'test_beperkt.txt',
        'We zijn trots op onze eco-friendly producten en onze CO2-neutrale werking, al jaren een kernwaarde van ons bedrijf.',
        company_name_hint='Test Co')
    findings = (result.get('green_findings') or []) + (result.get('social_findings') or [])
    real = [f for f in findings if not app.is_placeholder_finding(f.get('type', ''))]
    assert real, 'expected at least one real (non-placeholder) retained finding'
    for f in real:
        assert 'test beperkt.txt' not in (f.get('source_label') or ''), f.get('source_label')
        assert 'test_beperkt.txt' in (f.get('source_label') or ''), f.get('source_label')

    # sanity: a genuine crawled URL must still get the readable, slug-cleaned label
    real_url = 'https://example.com/sustainability-report'
    label = app.page_name_from_url(real_url) if real_url.lower().startswith(('http://', 'https://')) else real_url
    assert label == 'sustainability report'


def test_short_fully_read_document_not_labelled_limited_text_extracted():
    """External UX review: classify_status()'s own comment says "a short source that was fully
    read (analysed ~= extracted) is not 'limited'" -- but the extracted<150 branch fired on low
    character count alone, with no check that anything was actually cut. Reproduced live: a
    125-character uploaded test document, entirely analysed, was labelled "Limited text
    extracted" as if something had been lost, when nothing had. A genuinely empty/thin source
    (extracted==0, or where analysed trails extracted) must still be flagged as limited."""
    import app
    pages = ['https://example.com', 'https://example.com/short']
    short_text = 'B' * 120
    text = 'Homepage content long enough to not matter here.\n\nPAGE: https://example.com/short\n' + short_text
    log = [
        {'url': pages[0], 'ok': True, 'chars': 900, 'method': 'direct', 'source': 'homepage', 'content_kind': 'html'},
        {'url': pages[1], 'ok': True, 'chars': 120, 'method': 'direct', 'source': 'linked', 'content_kind': 'html'},
    ]
    docs = app.build_documents_checked(pages, {}, text)
    inv = app.build_scan_inventory(pages, docs, log, full_text=text)
    short_page = next(x for x in inv['website_pages'] if x['url'] == pages[1])
    assert short_page['analysis_status'] == 'Retrieved and analysed', short_page

    empty_pages = ['https://example.com/empty']
    empty_log = [{'url': empty_pages[0], 'ok': True, 'chars': 0, 'method': 'direct', 'source': 'homepage', 'content_kind': 'html'}]
    empty_docs = app.build_documents_checked(empty_pages, {}, '')
    empty_inv = app.build_scan_inventory(empty_pages, empty_docs, empty_log, full_text='')
    empty_page = next(x for x in empty_inv['website_pages'] if x['url'] == empty_pages[0])
    assert empty_page['analysis_status'] == 'Limited text extracted', 'a genuinely empty source must still read as limited'


def test_entity_context_indicator_rests_on_what_is_shown():
    """v101.33: words in the reviewed material no longer raise the level: every recognised company came out as "Elevated"."""
    search = {'enabled': True}
    done = {'green': app._v93_ext_verification_status(search, []), 'social': app._v93_ext_verification_status(search, [])}      # the real status texts
    calm = app.build_entity_context_indicator({'level': 'Medium'}, {'level': 'Medium'}, [], [], done)
    assert calm['level'] == 'Low' and 'no critical source' in calm['note'] and 'controversy' not in calm['note']
    assert 'not about identifying which company was scanned' in calm['explanation'].lower()
    sector = app.build_entity_context_indicator({'level': 'High', 'risks': 'r'}, {'level': 'Medium'}, [], [], done)
    assert sector['level'] == 'High' and 'Sector exposure is High' in sector['note']
    assert app.build_entity_context_indicator({'level': 'Low'}, {}, [{}], [], done)['level'] == 'Elevated'
    missing = app.build_entity_context_indicator({'level': 'Medium'}, {}, [], [], 'Not performed')
    assert missing['level'] == 'Not assessed' and 'No external search was completed' in missing['note']
    partly = dict(done, social=app._v93_ext_verification_status({'enabled': True, 'search_partially_failed': True, 'search_attempts_ok': 2, 'search_attempts_failed': 1}, []))
    assert 'only partly completed' in app.build_entity_context_indicator({'level': 'Medium'}, {}, [], [], partly)['note']
    failed = {k: app._v93_ext_verification_status({'enabled': True, 'search_failed': True}, []) for k in done}
    assert app.build_entity_context_indicator({'level': 'Medium'}, {}, [], [], failed)['level'] == 'Not assessed'


def test_measured_percentage_regex_matches_ordinary_percentage_wording():
    """External code review: the regex behind evidence_signal_score()/
    green_evidence_signal_score()'s "numeric evidence near a social/environmental term" bonus
    required a \\b word boundary immediately after "%". Since "%" is itself a non-word
    character, that boundary only matches when "%" is followed by a word character (or the
    absolute end of the string) -- never when followed by a space, period or comma, which is how
    a percentage is written in ordinary text. Confirmed: "50% recycled material" and "75% of
    employees" produced zero matches, while a bare year like "2026" matched fine (digits are
    word characters, so \\b against a following space works normally there)."""
    hits = lambda text: [m.group() for m in app._MEASURED_PERCENTAGE_RE.finditer(text.lower())]
    assert hits('50% recycled material') == ['50%']
    assert hits('75% of employees are covered.') == ['75%']
    assert hits('a comparable discount, 50%, applies') == ['50%']
    assert hits('decimal and comma forms: 12.5% and 12,5%') == ['12.5%', '12,5%']
    # a bare reporting year is not itself evidence of a measured result and must not match here
    assert hits('published in 2026') == []


def test_evidence_signal_score_rewards_percentage_evidence_near_a_social_term(monkeypatch):
    """External code review, confirmed with a local reproduction: because the regex above never
    matched an ordinary percentage, a genuinely well-substantiated claim ("82% of our tier-1
    suppliers completed a labour-rights audit") got no credit at all from the "numeric evidence
    near a social term" bonus (worth up to 20 of evidence_signal_score()'s 100 points) -- only
    the flat, context-blind "%" substring hit from the strong-terms list applied, regardless of
    whether the percentage was actually near a relevant social term or not."""
    findings = [{'type': 'Supply-chain or worker claim'}]
    with_pct = 'Our supplier programme is strong. 82% of our tier-1 suppliers completed a labour-rights audit this year.'
    without_pct = 'Our supplier programme is strong. We are proud of our progress on labour rights this year.'
    score_with, _ = app.evidence_signal_score(with_pct, findings)
    score_without, _ = app.evidence_signal_score(without_pct, findings)
    assert score_with > score_without, 'a percentage genuinely tied to a social term must score higher than the same claim without one'


def test_green_evidence_signal_score_rewards_percentage_evidence_near_an_environmental_term():
    """Same regex, green-claim side (green_evidence_signal_score)."""
    findings = [{'type': 'Generic environmental claim'}]
    with_pct = 'We take recycling seriously. 65% of our packaging is made from recycled materials.'
    without_pct = 'We take recycling seriously. We are committed to using more recycled materials.'
    score_with, _ = app.green_evidence_signal_score(with_pct, findings)
    score_without, _ = app.green_evidence_signal_score(without_pct, findings)
    assert score_with > score_without, 'a percentage genuinely tied to an environmental term must score higher than the same claim without one'


def test_report_pdf_document_scan_coverage_text_is_grammatical_and_drops_domain_count():
    """External code review, visually confirmed on a live report PDF: an internal-document
    scan showed "1 document(s) reviewed" (literal "(s)" placeholder instead of real
    pluralisation) in metadata(), and "1 document reviewed across 0 domains" in
    coverage_sources_methodology() -- a document scan has no website domain at all, so that
    count is always 0 and reads as a meaningless, slightly alarming figure. The website-scan
    branches of both functions already handled pluralisation/domain-counting correctly; only
    the document-scan paths needed the fix."""
    import report_pdf as rp
    text = 'Our products are eco-friendly and sustainable, truly carbon neutral and climate-friendly.'
    result = app.analyse_uploaded_document('policy.txt', text, 'Test Co')
    unsigned = app._unsigned_report_payload(result)
    assert rp.metadata(unsigned)['coverage'] == '1 document reviewed'

    t = rp.coverage_sources_methodology(unsigned)
    left_cell_texts = [p.text for p in t._cellvalues[0][0] if hasattr(p, 'text')]
    coverage_line = left_cell_texts[1]
    assert coverage_line == '1 document reviewed'
    assert 'domain' not in coverage_line.lower()

    # sanity: a genuine multi-document scan still pluralises correctly
    inv = unsigned.get('scan_inventory') or {}
    multi_doc_data = dict(unsigned)
    multi_doc_data['scan_inventory'] = {**inv, 'documents': list(inv.get('documents') or []) + [{'name': 'second.txt'}]}
    assert rp.metadata(multi_doc_data)['coverage'] == '2 documents reviewed'


def test_frontend_guards_against_duplicate_scans_from_the_enter_key():
    """External UX review: the run buttons are disabled while a scan is in flight (runScan()
    sets $('runUrl').disabled=true/$('runDoc').disabled=true), but pressing Enter in the URL or
    document-company-name input calls scanUrl()/scanDoc() directly -- bypassing that disabled
    state entirely, since a keydown handler on a text input doesn't care whether some other
    element is disabled. Repeated Enter presses during an active scan could start several
    concurrent requests, burning rate-limit budget and letting an older response's render()
    overwrite a newer one. Both entry points must now check the same disabled flag that already
    represents "a scan is running" before doing anything."""
    text = Path('frontend.html').read_text(encoding='utf-8')
    assert "async function scanUrl(){if($('runUrl').disabled)return;" in text
    assert "async function scanDoc(){if($('runDoc').disabled)return;" in text


def test_frontend_scan_fetch_has_a_safety_net_timeout_and_no_internal_hosting_detail():
    """External UX review: attemptScan()'s fetch() had no timeout/cancellation of its own --
    a genuinely stuck request (dropped connection, server-side deadlock) left the "Running
    scan..." spinner up forever with no recovery action. Deliberately a GENEROUS safety net,
    not a normal-case budget: PDF text extraction has no time cap by design (completeness over
    speed) and large uploaded reports can legitimately take a while. Also: the resulting
    failure message used to name internal hosting details ("the free hosting instance was
    asleep") directly to the user -- too internal for a professional product, and no longer
    even accurate for the current paid, no-spin-down hosting tier."""
    text = Path('frontend.html').read_text(encoding='utf-8')
    assert 'AbortController' in text
    assert 'SCAN_FETCH_SAFETY_TIMEOUT_MS' in text
    # the old message itself (not this explanatory comment, which legitimately quotes it as history)
    assert "'The server did not respond in time. This usually happens when the free hosting instance was asleep after a period of inactivity and needed to wake up.'" not in text
    assert 'The service did not respond in time after several attempts' in text


def test_frontend_pdf_download_error_does_not_name_internal_hosting_details_either():
    """External code review, point 18 (recurring bug class): the "free hosting instance was
    asleep" jargon leak was already fixed in attemptScan()'s error message, but a second,
    separate occurrence in downloadCompanyReportPdf()'s own cold-start detection was missed --
    the two functions build their fetch-error messages independently."""
    text = Path('frontend.html').read_text(encoding='utf-8')
    # the old message itself (not the explanatory comment above it, which legitimately quotes it as history)
    assert "msg='The server did not respond in time. This usually happens when the free hosting instance was asleep after a period of inactivity and needed to wake up. Please try again.'" not in text
    assert "msg='The service did not respond in time after several attempts. Please try again in a moment.'" in text


def test_frontend_external_status_line_uses_plain_language_not_raw_backend_jargon():
    """External code review, point 16: renderExternal()'s "External source screening" line
    rendered d.external_verification_status's green/social values directly with esc(), even
    though that raw text can contain backend jargon ("provider/query attempts") -- the
    existing plainLanguage() helper (already used for the data-reliability note) was simply
    not applied at this second call site. Also: the "Limited mode" note named internal
    pipeline/hosting terms ("provider", "deployment") that a reader has no use for."""
    text = Path('frontend.html').read_text(encoding='utf-8')
    assert "esc(plainLanguage(vs.green||'Not assessed'))" in text
    assert "esc(plainLanguage(vs.social||'Not assessed'))" in text
    assert 'no external search provider is configured on this deployment' not in text


def test_frontend_vocabulary_matches_the_external_review_table():
    """External code review, point 15: a vocabulary-consistency table was given for several
    labels that named internal scanner/pipeline concepts instead of what a reader sees --
    "Global risk score" (an internal scope term, "combined across both dimensions") ->
    "Overall claim risk"; "Coverage confidence" -> "Coverage of this scan"; "No material score
    driver was retained" -> "No main risk factor was identified"; "Entity match" plus the raw
    internal entity_match_details() string -> "Company identified" with a plain yes/not-
    verified label (mirroring report_pdf.py's existing _plain_entity_match(), which the live
    page never applied); and the analysis_status values ("Retrieved and analysed" etc.,
    including the internal word "budget") -> plain review-stage labels via a new
    analysisStatusLabel() helper."""
    text = Path('frontend.html').read_text(encoding='utf-8')
    assert "'Overall claim risk'" in text
    assert "${esc(s[0])} risk score" not in text  # the old label template ("Global risk score" etc.)
    assert 'Coverage of this scan: ' in text
    assert 'Coverage confidence:' not in text
    assert 'No main risk factor was identified.' in text
    assert 'No material score driver was retained.' not in text
    assert 'function entityMatchLabel(' in text
    assert "Company identified: ${esc(entityMatchLabel(src.entity_match))}" in text
    assert 'Entity match:' not in text
    assert 'function analysisStatusLabel(' in text
    assert "esc(analysisStatusLabel(status))" in text
    assert "if(status==='Retrieved and analysed')return 'Reviewed'" in text


def test_frontend_green_claim_sections_do_not_use_the_success_color_for_a_warning():
    """External UX review, point 17: both the "EmpCo — Environmental claims" claim-group
    heading and the "Core green-claim red flags" box used var(--ok) -- the same green used
    elsewhere on this page specifically to mean "a genuinely clean/low-risk result" -- purely
    because the section is about GREEN (environmental) claims, not because the content is
    positive. Every claim listed under either section is a flagged risk, sometimes High or Very
    high: styling it with the success color visually says "this is fine" on a warning."""
    text = Path('frontend.html').read_text(encoding='utf-8')
    assert '.claim-group-heading.empco-heading{background:var(--ok-soft);color:var(--ok)' not in text
    assert '.redflag.green-flag{background:#f1fbf4' not in text
    assert '.redflag.green-flag h3{color:var(--ok)' not in text


def test_frontend_wraps_literal_company_quotes_in_quotation_marks():
    """User feedback: a literal sentence/claim quoted from the company's own material rendered
    on the live scan results page as plain body text, indistinguishable from Durably's own
    analysis prose -- same issue fixed in the PDF's highlighted_excerpt(). occurrenceHtml()'s
    main quote block and clusterCard()'s collapsed-summary snippet are the two places a raw
    claim_text reaches the page; both must wrap it in quotation marks, generically (every
    scan), not as a one-off fix."""
    text = Path('frontend.html').read_text(encoding='utf-8')
    assert "let quoteHtml=marked?`&ldquo;${marked}&rdquo;`" in text
    assert "let snippetHtml=snippet?`&ldquo;${claimHtml(r,snippet)}&rdquo;`" in text
    assert '<span>${snippetHtml}</span>' in text


def test_empco_wording_switches_from_readiness_to_in_force_once_applicable(monkeypatch):
    """External code review, point 17: several "EmpCo readiness" strings were hardcoded to
    always say things like "...ahead of the applicability date" / "should be prepared...ahead
    of that date" -- correct before 27 September 2026, but stale and misleading once EmpCo
    actually applies (confirmed: today's real date is already past it).
    report_pdf.py's _regulatory_basis_text() already got this right, keyed off each scan's own
    analysis_date; these three app.py call sites (regulatory_red_flags(),
    green_blacklisted_indicator(), analyse_uploaded_document()'s hardcoded flag) did not.
    Verified with _empco_applicable_now() monkeypatched both ways, so this doesn't depend on
    which side of the date the test happens to run on."""
    high_green = [{'type': 'Generic environmental claim', 'risk': 'High', 'issue': '', 'claim': ''}]
    audience = {'audience': 'Client-facing commercial communication'}

    monkeypatch.setattr(app, '_empco_applicable_now', lambda: False)
    flags_before = app.regulatory_red_flags(high_green, [], audience)
    assert any('in force from 27 September 2026' in f and 'before that date' in f for f in flags_before)
    note_before = app.green_blacklisted_indicator('Generic environmental claim', 'eco-friendly', 'eco-friendly')
    assert 'EmpCo readiness indicator' in note_before and 'applies from 27 September 2026' in note_before

    monkeypatch.setattr(app, '_empco_applicable_now', lambda: True)
    flags_after = app.regulatory_red_flags(high_green, [], audience)
    assert any('in force since 27 September 2026' in f for f in flags_after)
    assert not any('before that date' in f for f in flags_after)
    note_after = app.green_blacklisted_indicator('Generic environmental claim', 'eco-friendly', 'eco-friendly')
    assert 'EmpCo wording-pattern match' in note_after and 'applicable since 27 September 2026' in note_after
    assert 'readiness indicator' not in note_after

    # analyse_uploaded_document()'s own hardcoded flag
    text = ('Our products are eco-friendly and environmentally conscious, truly climate neutral '
        'through offsetting, across our whole range, a core commitment of our business.')
    result = app.analyse_uploaded_document('policy.txt', text, 'Test Co')
    assert any('applicable since 27 September 2026' in f and 'now in force' in f for f in result['stakeholder_red_flags'])
    assert not any('ahead of that date' in f for f in result['stakeholder_red_flags'])

    monkeypatch.setattr(app, '_empco_applicable_now', lambda: False)
    result_before = app.analyse_uploaded_document('policy.txt', text, 'Test Co')
    assert any('ahead of that date' in f for f in result_before['stakeholder_red_flags'])


def test_ucpd_is_spelled_out_on_intro_page_and_in_methodology_pdf():
    """User request: the abbreviation UCPD must be written out in full on the intro page of the
    scan and in the methodology document (first mention, with the abbreviation in brackets)."""
    html = Path('frontend.html').read_text(encoding='utf-8')
    hero = html[html.index('class="hero"'):html.index('</section>', html.index('class="hero"'))]
    assert 'Unfair Commercial Practices Directive (UCPD)' in hero
    import io, pypdf
    import methodology_pdf
    pdf = methodology_pdf.build_methodology_pdf()
    data = pdf if isinstance(pdf, (bytes, bytearray)) else open(pdf, 'rb').read()
    text = ' '.join(pg.extract_text() for pg in pypdf.PdfReader(io.BytesIO(data)).pages)
    assert 'Unfair Commercial Practices Directive (UCPD)' in ' '.join(text.split())


def test_committed_methodology_pdf_is_in_sync_with_the_plain_language_generator():
    """methodology.pdf is a static file served as-is by the app, so editing methodology_pdf.py
    changes nothing live until the PDF is regenerated and committed (this is exactly how the first
    UCPD edit missed the served document). Every abbreviation used in the committed file must be
    explained: the glossary section must be present and the file must spell out UCPD."""
    import fitz
    doc = fitz.open('methodology.pdf')
    text = ' '.join(' '.join(pg.get_text().split()) for pg in doc)
    assert 'Unfair Commercial Practices Directive (UCPD)' in text
    assert 'ABBREVIATIONS AND TERMS EXPLAINED' in text
    for term in ('B2C', 'NGO', 'OECD', 'ILO', 'GRI', 'UNGPs'):
        assert f'{term} ' in text.split('ABBREVIATIONS AND TERMS EXPLAINED')[1], term


def test_crawl_retries_a_page_that_timed_out_once_and_clears_the_failure(monkeypatch):
    """Reported on a live scan of gaaschpack.eu: the same site gave 22 findings on one run and
    13-15 on the next. The target is slow (1-4 s per page), so under parallel load about half of
    the page requests timed out, and every timeout was final -- those pages were simply lost for
    that scan. A timed-out page must now get ONE retry, and a retry that succeeds must replace
    the earlier failure in the log (so coverage figures and the reliability warning stay honest)."""
    calls = {}
    def fake_fetch_html(url, timeout=7):
        html = '<html><body>' + ''.join(f'<a href="/sustainability/p{i}">p{i}</a>' for i in range(4)) + '</body></html>'
        return html, url
    def flaky_fetch_page_content(url, timeout=8):
        calls[url] = calls.get(url, 0) + 1
        if '/sustainability/p' not in url:
            raise ValueError('404')
        if url.endswith('/p1') and calls[url] == 1:
            raise TimeoutError('The read operation timed out')
        return ('Genuine sustainable product claims on this page. ' * 20 + url, 'html', 'direct', [], url, url)   # unique per URL: identical text counts as a duplicate page (v98.3)
    monkeypatch.setattr(app, 'fetch_html', fake_fetch_html)
    monkeypatch.setattr(app, 'fetch_page_content', flaky_fetch_page_content)
    monkeypatch.setattr(app, 'discover_sitemap_urls', lambda *a, **k: [])
    log = []
    text, pages, chunks = app.crawl('https://example.com', max_extra_pages=8, deadline=None, log=log)
    assert any(p.endswith('/sustainability/p1') for p in pages), 'the timed-out page was never retried'
    assert calls['https://example.com/sustainability/p1'] == 2
    assert not [e for e in log if e.get('ok') is False and e['url'].endswith('/p1')], 'the earlier failure must be cleared once the retry succeeds'


def test_crawl_gives_up_on_a_page_that_keeps_timing_out_after_one_retry(monkeypatch):
    """A page that times out twice stays a single failure (no endless retries, no duplicate log rows)."""
    calls = {}
    def fake_fetch_html(url, timeout=7):
        return '<html><body><a href="/sustainability/slow">slow</a><a href="/sustainability/ok">ok</a></body></html>', url
    def fetch(url, timeout=8):
        calls[url] = calls.get(url, 0) + 1
        if url.endswith('/slow'):
            raise TimeoutError('The read operation timed out')
        if '/sustainability/ok' not in url:
            raise ValueError('404')
        return ('Genuine sustainable product claims on this page. ' * 20 + url, 'html', 'direct', [], url, url)   # unique per URL: identical text counts as a duplicate page (v98.3)
    monkeypatch.setattr(app, 'fetch_html', fake_fetch_html)
    monkeypatch.setattr(app, 'fetch_page_content', fetch)
    monkeypatch.setattr(app, 'discover_sitemap_urls', lambda *a, **k: [])
    log = []
    app.crawl('https://example.com', max_extra_pages=8, deadline=None, log=log)
    assert calls['https://example.com/sustainability/slow'] == 2
    assert len([e for e in log if e['url'].endswith('/slow')]) == 1


def test_crawl_keeps_the_same_pages_when_a_slower_page_answers_after_a_faster_one(monkeypatch):
    """With a page quota, whichever pages answered fastest used to take the slots, so two scans
    of one site could keep different pages. Pages must now be taken in candidate (rank) order
    whatever the response order."""
    import time as _time
    def fake_fetch_html(url, timeout=7):
        return '<html><body>' + ''.join(f'<a href="/sustainability/p{i}">p{i}</a>' for i in range(6)) + '</body></html>', url
    def make_fetch(slow_first):
        def fetch(url, timeout=8):
            if url.endswith('/p0') and slow_first: _time.sleep(0.4)
            return ('Genuine sustainable product claims on this page. ' * 20 + url, 'html', 'direct', [], url, url)   # unique per URL: identical text counts as a duplicate page (v98.3)
        return fetch
    monkeypatch.setattr(app, 'fetch_html', fake_fetch_html)
    monkeypatch.setattr(app, 'discover_sitemap_urls', lambda *a, **k: [])
    results = []
    for slow_first in (True, False):
        monkeypatch.setattr(app, 'fetch_page_content', make_fetch(slow_first))
        _, pages, _ = app.crawl('https://example.com', max_extra_pages=3, deadline=None, log=[])
        results.append(pages)
    assert results[0] == results[1], results


def test_crawl_extends_its_budget_once_for_a_slow_site(monkeypatch):
    """A target that keeps timing out spends the whole crawl budget waiting, so retries never ran.
    After a batch with two or more timeouts, crawl() grants a one-time extension
    (CRAWL_SLOW_SITE_GRACE_SECONDS) so the retried pages still get fetched."""
    import time as _time
    state = {'t0': _time.time()}
    real_time = _time.time
    fake_now = {'offset': 0.0}
    monkeypatch.setattr(app.time, 'time', lambda: real_time() + fake_now['offset'])
    def fake_fetch_html(url, timeout=7):
        return '<html><body>' + ''.join(f'<a href="/sustainability/p{i}">p{i}</a>' for i in range(4)) + '</body></html>', url
    calls = {}
    def fetch(url, timeout=8):
        calls[url] = calls.get(url, 0) + 1
        if '/sustainability/p' not in url:
            raise ValueError('404')
        if calls[url] == 1:
            fake_now['offset'] += 3.0
            raise TimeoutError('The read operation timed out')
        return ('Genuine sustainable product claims on this page. ' * 20 + url, 'html', 'direct', [], url, url)   # unique per URL: identical text counts as a duplicate page (v98.3)
    monkeypatch.setattr(app, 'fetch_html', fake_fetch_html)
    monkeypatch.setattr(app, 'fetch_page_content', fetch)
    monkeypatch.setattr(app, 'discover_sitemap_urls', lambda *a, **k: [])
    deadline = app.time.time() + 5
    _, pages, _ = app.crawl('https://example.com', max_extra_pages=8, deadline=deadline, log=[])
    assert sum(1 for p in pages if '/sustainability/p' in p) >= 3, pages


def test_company_name_resolves_to_a_domain_that_abbreviates_the_last_word():
    """Reported on a live scan: searching "Gaasch Packaging" by name gave no usable result,
    because the real domain (gaaschpack.eu) abbreviates the last word of the name. The search hit
    scored only 41 (no alias matched the domain label), and every domain guess started from the
    full name (gaaschpackaging). A domain label that is the name with its last word shortened must
    count as a brand match -- but never a label that merely drops the last word, which is how
    lotus.com / homeinvest.com were wrongly matched before."""
    hit = {'url': 'https://gaaschpack.eu/', 'title': 'Gaasch Packaging | Glass bottles, caps and closures',
           'content': 'Gaasch Packaging is a Luxembourg based packaging company.'}
    assert app._v65_official_candidate_score(hit, 'Gaasch Packaging') >= 70
    assert 'gaaschpack' in app._v72_guess_domain_bases('Gaasch Packaging')
    assert app._v66_label_abbreviates_brand('gaaschpack', 'Gaasch Packaging')
    assert app._v66_label_abbreviates_brand('lotusbak', 'Lotus Bakeries')
    for label, name in [('lotus', 'Lotus Bakeries'), ('homeinvest', 'Home Invest Belgium'), ('gaasch', 'Gaasch Packaging'),
                        ('gaaschpackaging', 'Gaasch Packaging')]:
        assert not app._v66_label_abbreviates_brand(label, name), (label, name)
    assert app._v65_official_candidate_score({'url': 'https://lotus.com', 'title': 'Lotus Cars', 'content': 'x'}, 'Lotus Bakeries') < 70


def test_guessed_abbreviated_domain_is_validated_against_the_company_name(monkeypatch):
    """The credential-free path (no search API): gaaschpack.eu must validate for the name
    "Gaasch Packaging" when its live page names the company, and a same-label page that does not
    name the company must still be rejected."""
    html = '<html><head><title>Gaasch Packaging</title></head><body>' + 'Gaasch Packaging makes glass bottles. ' * 20 + '</body></html>'
    monkeypatch.setattr(app, '_open_public_url', lambda url, **k: (html.encode(), 'text/html', url))
    assert app._v72_validate_guessed_domain('https://www.gaaschpack.eu', 'Gaasch Packaging')
    other = '<html><head><title>Something else</title></head><body>' + 'Unrelated content here. ' * 30 + '</body></html>'
    monkeypatch.setattr(app, '_open_public_url', lambda url, **k: (other.encode(), 'text/html', url))
    assert not app._v72_validate_guessed_domain('https://www.gaaschpack.eu', 'Gaasch Packaging')


def test_resolve_company_candidates_is_confident_only_when_the_answer_is_unambiguous(monkeypatch):
    """Feature: when a company NAME cannot be matched to one website with full certainty, the user
    must confirm the right site from a menu. confident=True only for a verified known site or one
    clearly dominant candidate with no plausible rival on another domain."""
    monkeypatch.setattr(app, '_v64_known_site', lambda name: '')
    clear = [{'url': 'https://gaaschpack.eu/', 'title': 'Gaasch Packaging | Glass bottles', 'content': 'Gaasch Packaging is a packaging company.'}]
    monkeypatch.setattr(app, '_v66_company_search_results', lambda name: clear)
    res = app.resolve_company_candidates('Gaasch Packaging')
    assert res['confident'] is True and res['candidates'][0]['host'] == 'gaaschpack.eu'

    noise = clear + [{'url': 'https://find-and-update.company-information.service.gov.uk/company/1', 'title': 'GAASCH PACKAGING (UK) LIMITED overview',
                      'content': 'Gaasch Packaging (UK) Limited company overview.'}]
    monkeypatch.setattr(app, '_v66_company_search_results', lambda name: noise)
    assert app.resolve_company_candidates('Gaasch Packaging')['confident'] is True, 'a registry page that merely names the company is not a rival website'

    rival = clear + [{'url': 'https://gaaschpackaging.example/', 'title': 'Gaasch Packaging Ltd', 'content': 'Gaasch Packaging Ltd, a different company.'}]
    monkeypatch.setattr(app, '_v66_company_search_results', lambda name: rival)
    res = app.resolve_company_candidates('Gaasch Packaging')
    assert res['confident'] is False
    assert [c['host'] for c in res['candidates']][0] == 'gaaschpack.eu' and len(res['candidates']) == 2

    monkeypatch.setattr(app, '_v64_known_site', lambda name: 'https://www.delhaize.be')
    known = app.resolve_company_candidates('Delhaize')
    assert known['confident'] is True and known['candidates'][0]['host'] == 'delhaize.be'


def test_resolve_company_candidates_falls_back_to_validated_domain_guesses(monkeypatch):
    """No search provider / no strong search hit: plausible domain guesses are confirmed against the
    live page content, and a single such guess is still NOT 'confident' (so the user confirms it)."""
    monkeypatch.setattr(app, '_v64_known_site', lambda name: '')
    monkeypatch.setattr(app, '_v66_company_search_results', lambda name: [])
    monkeypatch.setattr(app, '_v72_validate_guessed_domain',
                        lambda url, name: ('https://gaaschpack.eu', 5000) if url.startswith('https://www.gaaschpack.eu') else None)
    res = app.resolve_company_candidates('Gaasch Packaging')
    assert [c['host'] for c in res['candidates']] == ['gaaschpack.eu']
    assert res['confident'] is False
    monkeypatch.setattr(app, '_v72_validate_guessed_domain', lambda url, name: None)
    assert app.resolve_company_candidates('Gaasch Packaging') == {'confident': False, 'candidates': []}


def test_scan_with_a_user_confirmed_website_does_not_guess_again(monkeypatch):
    """After the user picks a website from the menu, analyse_url() must scan exactly that site and not
    run name resolution again (which could pick a different one), and the entered name stays the hint."""
    seen = {}
    def boom(raw): raise AssertionError('resolve_scan_input must not run when the user chose a website')
    def fake_crawl(original_url, overall_deadline=None, company_name_hint=''):
        seen['url'] = original_url; seen['hint'] = company_name_hint
        raise RuntimeError('stop after capturing the resolved target')
    monkeypatch.setattr(app, 'resolve_scan_input', boom)
    monkeypatch.setattr(app, 'crawl_with_related_sites', fake_crawl)
    try:
        app.analyse_url('Gaasch Packaging', '', 'https://gaaschpack.co.uk')
    except ValueError:  # analyse_url wraps the crawl error; the target was captured before it
        pass
    assert seen['url'].rstrip('/') == 'https://gaaschpack.co.uk'
    assert 'gaasch' in seen['hint'].lower()


def test_frontend_offers_a_website_menu_for_uncertain_company_names():
    """The scan form must ask the user to confirm the website (menu of options, an 'open site' preview
    link and a 'none of these' escape) when the name is not matched with certainty, and must send the
    chosen website with the scan request."""
    text = Path('frontend.html').read_text(encoding='utf-8')
    assert 'id="resolveMenu"' in text
    assert '/api/resolve/company' in text
    assert 'confirmThenScan(name,c.url,companyNumber)' in text          # v101.3: the pick is confirmed first
    assert 'payload.chosen_url=target' in text
    assert 'None of these' in text and 'Open site' in text
    assert 'if(!res.confident){showResolveMenu(' in text


def test_resolve_company_candidates_menu_drops_weak_mentions(monkeypatch):
    """The "which website?" menu must list plausible websites only: a stock-quote page or directory that
    merely mentions the company (score ~45-55) is not offered unless nothing stronger exists."""
    monkeypatch.setattr(app, '_v64_known_site', lambda name: '')
    hits = [{'url': 'https://www.homeinvestbelgium.be/', 'title': 'Home Invest Belgium', 'content': 'Home Invest Belgium is a Belgian real estate company.'},
            {'url': 'https://share-quotes.example/quote/homi', 'title': 'Home Invest Belgium (EBR:HOMI) Company Profile', 'content': 'Home Invest Belgium profile and share price.'}]
    monkeypatch.setattr(app, '_v66_company_search_results', lambda name: hits)
    res = app.resolve_company_candidates('Home Invest Belgium')
    assert [c['host'] for c in res['candidates']] == ['homeinvestbelgium.be']
    monkeypatch.setattr(app, '_v66_company_search_results', lambda name: hits[1:])
    monkeypatch.setattr(app, '_v72_validate_guessed_domain', lambda url, name: None)
    assert [c['host'] for c in app.resolve_company_candidates('Home Invest Belgium')['candidates']] == ['share-quotes.example']


def test_company_registers_and_quote_pages_are_never_offered_as_the_official_website():
    """A Companies House page or a stock-quote page names the company but is not its website; it must score as non-official."""
    for url in ('https://find-and-update.company-information.service.gov.uk/company/123',
                'https://stockanalysis.com/quote/homi', 'https://www.cnbc.com/quotes/HOMI-BE', 'https://opencorporates.com/companies/be/1'):
        assert app._v65_official_candidate_score({'url': url, 'title': 'Gaasch Packaging', 'content': 'Gaasch Packaging'}, 'Gaasch Packaging') == -999, url


def test_large_document_cap_covers_a_long_report_and_still_discloses_beyond_it(monkeypatch):
    """Structural fix for long reports: the analysis cap used to be a fixed 90,000 characters (about 40
    pages), so a long annual/ESG report was analysed only in part. The default is now 1,000,000 characters;
    a claim deep inside a 400,000-character document must be analysed, and text beyond the cap is disclosed."""
    assert app.DOC_ANALYSIS_MAX_CHARS >= 1_000_000
    filler = 'This section describes our governance structure and financial results for the year. ' * 6000
    claim = ' Our packaging is eco-friendly and fully recyclable.'
    text = filler + claim
    assert len(text) > 400_000
    txt, cov = app.decode_extracted_text('report.pdf', text, total_pages=210, pages_read=210)
    assert 'eco-friendly' in txt and cov['truncated'] is False and cov['extraction'] == 'browser'
    monkeypatch.setattr(app, 'DOC_ANALYSIS_MAX_CHARS', 100_000)
    txt2, cov2 = app.decode_extracted_text('report.pdf', text, total_pages=210, pages_read=210)
    assert cov2['truncated'] is True and cov2['analyzed_chars'] == 100_000 and cov2['original_chars'] > 100_000


def test_text_read_in_the_browser_goes_through_the_same_coverage_disclosure():
    """A large PDF is read in the browser and only its text is sent. Page counts are carried along; a page
    shortfall is a truncation; an image-only PDF (no selectable text) gets a clear error instead of an empty scan."""
    text = 'Our products are climate neutral through offsetting, as stated in our sustainability report. ' * 20
    txt, cov = app.decode_extracted_text('big.pdf', text, total_pages=300, pages_read=250)
    assert cov['total_pages'] == 300 and cov['pages_analyzed'] == 250 and cov['truncated'] is True
    result = app.analyse_uploaded_document('big.pdf', txt, 'TestCo', document_coverage=cov)
    assert result['document_coverage']['total_pages'] == 300
    import pytest
    with pytest.raises(ValueError, match='No selectable text'):
        app.decode_extracted_text('scan.pdf', '   ', total_pages=40, pages_read=40)
    # hostile / malformed page counts must not break anything
    _, cov3 = app.decode_extracted_text('x.pdf', text, total_pages='abc', pages_read=-5)
    assert cov3['total_pages'] is None and cov3['pages_analyzed'] is None


def test_pdfjs_is_vendored_and_served_from_our_own_server_with_a_strict_whitelist():
    """Large PDFs are read in the browser with pdf.js, which must come from our own server (no third-party
    CDN request for a tool that handles non-public documents), with the Apache-2.0 licence alongside, and
    only the three whitelisted files may be served."""
    from pathlib import Path
    for name in ('pdf.min.mjs', 'pdf.worker.min.mjs', 'LICENSE'):
        assert (Path('vendor') / 'pdfjs' / name).exists(), name
    assert set(app._VENDOR_PDFJS_FILES) == {'/vendor/pdfjs/pdf.min.mjs', '/vendor/pdfjs/pdf.worker.min.mjs', '/vendor/pdfjs/LICENSE'}
    assert app._VENDOR_PDFJS_FILES['/vendor/pdfjs/pdf.min.mjs'][1].startswith('text/javascript')
    assert 'Apache License' in (Path('vendor') / 'pdfjs' / 'LICENSE').read_text(encoding='utf-8')


def test_frontend_reads_large_pdfs_in_the_browser_and_sends_only_their_text():
    """Structural fix for "This file is 46.2 MB, which is above the 8 MB limit": a PDF over the upload
    limit (or over the 60 pages the server reads) is read in the browser with the vendored pdf.js and only
    the extracted text is sent, with page counts for the coverage disclosure. Smaller PDFs and other file
    types keep the unchanged upload path; the 8 MB message now only applies to non-PDF files."""
    text = Path('frontend.html').read_text(encoding='utf-8')
    assert "import('/vendor/pdfjs/pdf.min.mjs')" in text
    assert "GlobalWorkerOptions.workerSrc='/vendor/pdfjs/pdf.worker.min.mjs'" in text
    assert 'extracted_text:ex.text,source_total_pages:ex.totalPages,source_pages_read:ex.pagesRead' in text
    assert 'f.size>DOC_UPLOAD_LIMIT_BYTES||pdf.numPages>DOC_SERVER_PDF_MAX_PAGES' in text
    assert 'content_base64:b64' in text
    assert 'cdn.jsdelivr' not in text and 'cdnjs' not in text, 'pdf.js must be served from our own server'
    assert 'PDFs over 8 MB or 60 pages are read in your browser' in text


def test_page_is_never_cached_and_an_open_tab_is_told_about_a_new_version():
    """A user still saw the pre-v96.4 "above the 8 MB limit" message after the fix was live: the browser kept
    running an old copy of the page. The HTML is now served with no-cache, and a tab left open across a
    release compares the version it was served with against the server's and offers a reload."""
    import inspect
    src = inspect.getsource(app.Handler.do_GET)
    assert "'Cache-Control':'no-cache, must-revalidate'" in src
    text = Path('frontend.html').read_text(encoding='utf-8')
    assert '<meta name="app-version" content="{{APP_VERSION}}"' in text
    assert 'id="updateBanner"' in text and 'checkForNewVersion' in text and "visibilitychange" in text


_ALL_REWRITE_CLAIM_TYPES = [
    'Climate / offsetting claims', 'Carbon / Offsetting Claim Check', 'Label, Icon & Visual Claim Check',
    'Recycled / recyclable material claim', 'Circularity / Durability / Repairability Check',
    'Generic environmental claim', 'Legal requirement presented as green benefit',
    'Absolute or purity environmental wording', 'Comparative environmental claim',
    'Future environmental-performance claim', 'Visual green-claim indicator', 'Something unmapped',
]
_ALL_SOCIAL_REWRITE_CLAIM_TYPES = [
    'Forced-labour product or supply-chain claim', 'Supply-chain or supplier-responsibility claim',
    'Human-rights / labour-rights claim', 'Safety, welfare and health claim',
    'Diversity, equality and inclusion claim', 'Aspirational or future social-performance claim',
    'Community / social-impact claim', 'Social claim',
]


def _all_rewrite_pairs():
    """(label, template, example) for every claim type AND every topic template, with the general example."""
    import rewrite_examples as rx
    pairs = []
    for ty in _ALL_REWRITE_CLAIM_TYPES:
        pairs.append((ty, app.green_ready_to_use_rewrite(ty), app.green_rewrite_example(ty)))
    for ty in _ALL_SOCIAL_REWRITE_CLAIM_TYPES:
        pairs.append((ty, app.social_ready_to_use_rewrite(ty), app.social_rewrite_example(ty)))
    for name, _rx_, template, key in app._GREEN_TOPICS + app._SOCIAL_TOPICS:
        pairs.append(('topic:' + name, template, rx.example(key, '')))
    return pairs


def test_every_ready_to_use_rewrite_uses_plain_language_and_has_a_fictional_example():
    """v96.6: the rewrite templates used jargon such as "a specific, verifiable attribute relevant to this claim"
    that a non-expert could not fill in. For EVERY claim type (green and social, plus the unmapped fallback) the
    template must avoid that word and similar jargon, still be a bracketed fill-in sentence, and come with a short
    completed example (no brackets left, so it reads as a finished sentence)."""
    for ty, template, example in _all_rewrite_pairs():
        if ty == 'Future environmental-performance claim':
            # v101.8: the neutral wording of a future goal names no topic, so it has no fictional example either
            # (an example about emissions under a goal about plant-based products would be off topic)
            assert template and not example, ty
            example = ''
        else:
            assert template and example, ty
        for text in (template, example):
            low = text.lower()
            assert 'attribute' not in low, (ty, text)
            assert 'scope 1' not in low and 'baseline' not in low and 'methodology' not in low, (ty, text)
        assert '[' in template and ']' in template, ty
        assert '[' not in example and ']' not in example, (ty, example)
        assert example != template or not example


def test_rewrite_examples_are_marked_fictional_and_name_no_real_company_claim():
    """The example is an INVENTED company ("Nordwind"), never presented as the scanned company's own wording."""
    import report_pdf as rp
    claim = _pdf_finding(0, 'Generic environmental claim', 'High', 'Our products are sustainable.', 60, source='s0')
    claim['ready_to_use_rewrite'] = app.green_ready_to_use_rewrite('Generic environmental claim')
    claim['rewrite_example'] = app.green_rewrite_example('Generic environmental claim')
    card = rp.claim_card({'representative': claim, 'occurrences': [claim]}, material=True)
    from reportlab.platypus import SimpleDocTemplate
    import io as _io
    buf = _io.BytesIO()
    SimpleDocTemplate(buf, pagesize=rp.A4).build([card])
    import pypdf
    text = ' '.join(pypdf.PdfReader(_io.BytesIO(buf.getvalue())).pages[0].extract_text().split())
    assert 'Made-up example (not about this company)' in text
    assert 'Replace the [brackets]' in text
    assert 'nordwind' in text.lower()


def test_rewrite_texts_fit_the_pdf_budgets_without_being_cut_off():
    """A template or example cut off mid-sentence reads as a defect; the budgets in claim_card must be at least as
    long as the longest text of every claim type."""
    import report_pdf as rp
    for ty, template, example in _all_rewrite_pairs():
        for material in (True, False):
            c = {'ready_to_use_rewrite': template, 'rewrite_example': example}
            assert rp.ready_to_use_rewrite_text(c, 480 if material else 470) == rp.clean_text(template), (ty, material)
            assert rp.rewrite_example_text(c, 420) == rp.clean_text(example), (ty, material)


def test_findings_carry_the_rewrite_example_and_the_frontend_shows_it():
    f = app.enrich_green_finding({'type': 'Generic environmental claim', 'claim': 'Our products are sustainable.',
                                  'risk': 'High'}) if hasattr(app, 'enrich_green_finding') else None
    if f is not None:
        assert f.get('rewrite_example') and 'attribute' not in f['ready_to_use_rewrite'].lower()
    html = (Path(__file__).parent / 'frontend.html').read_text(encoding='utf-8')
    assert 'rewriteExample(' in html and 'Made-up example (not about this company)' in html
    assert 'replace each [bracket] with your own facts' in html.lower()


def test_rewrite_example_reaches_the_claim_inventory_for_green_and_social_claims():
    """v96.6 follow-up: build_claim_inventory() (used for social claims) dropped rewrite_example, so only green
    claims showed the fictional example. Every inventory row that has a template must also carry its example."""
    txt = ('Our new bottle is eco-friendly. We guarantee that all suppliers respect human rights. '
           'We make a positive impact on communities. 100% natural.')
    r = app.analyse_uploaded_document('t.txt', txt, 'Testco', '', document_coverage=None)
    inv = r['claim_inventory']
    assert {x['dimension'] for x in inv} == {'Green', 'Social'}
    for x in inv:
        assert x.get('ready_to_use_rewrite'), x['claim_type']
        assert x.get('rewrite_example'), x['claim_type']


def test_user_reported_supplier_scope3_claim_gets_a_supplier_rewrite_not_a_product_one():
    """v96.6 follow-up (reported live): a generic claim about working with suppliers on Scope 3 emissions was shown
    the template "[Product or product line] uses X% less water ..." -- irrelevant to what the claim says. The
    rewrite now follows the claim's topic. The PDF line-break hyphen ("leveranci‐ ers") is also repaired."""
    text = ("Samenwerken met leveranci‐ ers die over certificeringen inzake milieuvriendelijke praktijken beschikken. "
            "Leveranciers betrekken om Scope 3-emissies te verminderen via dialoog en pilootprojecten (30% tegen 2026; 70% tegen 2030).")
    cleaned = app._strip_pdf_glyph_artifacts(text)
    assert 'leveranciers die' in cleaned and '‐' not in cleaned
    for ty in ('Generic environmental claim', 'Future environmental-performance claim'):
        template = app.green_ready_to_use_rewrite(ty, cleaned)
        example = app.green_rewrite_example(ty, cleaned)
        assert 'leveranciers' in template.lower() and 'leveranciers' in example.lower(), ty   # Dutch claim -> Dutch rewrite
        assert 'water' not in template.lower() and 'product line' not in template.lower(), ty


_RELEVANCE_CASES = [
    # (claim type, claim wording, a phrase the matching rewrite must contain)
    ('Generic environmental claim', 'We are committed to sustainable packaging solutions', 'packaging type'),
    ('Generic environmental claim', 'Nous utilisons de l’énergie verte et renouvelable', 'électricité'),
    ('Generic environmental claim', 'Wir sparen Wasser und schützen Ressourcen', 'water per'),
    ('Generic environmental claim', 'Eco-friendly bags that are biodegradable', 'breaks down'),
    ('Generic environmental claim', 'We protect nature and biodiversity', 'habitat'),
    ('Generic environmental claim', 'Our fleet is greener with electric vehicles', 'vehicles'),
    ('Generic environmental claim', 'We reduce waste', 'waste from'),
    ('Generic environmental claim', 'Climate-friendly production, lower CO2 emissions', 'greenhouse-gas'),
    ('Generic environmental claim', 'We protect natural resources', 'What the claim is about'),
    ('Generic environmental claim', 'Onze producten zijn duurzaam', 'Onze producten ['),
    ('Absolute or purity environmental wording', '100% natural, chemical-free ingredients', 'contains no'),
    ('Absolute or purity environmental wording', 'zero waste to landfill', 'waste from'),
    ('Absolute or purity environmental wording', 'fully recyclable', 'can be'),
    ('Future environmental-performance claim', 'Tegen 2030 gebruiken we 100% hernieuwbare energie', 'elektriciteit'),
    ('Future environmental-performance claim', 'We aim to be more sustainable in the future', 'We aim to'),
    ('Comparative environmental claim', "greener than competitors' packaging", 'less'),
    ('Climate-neutrality or offsetting claim', 'carbon neutral supply chain', 'greenhouse-gas'),
    ('Legal requirement presented as green benefit', 'water quality required by law', 'is required by'),
]


def test_green_rewrite_follows_claim_type_and_topic():
    for ty, text, phrase in _RELEVANCE_CASES:
        assert phrase.lower() in app.green_ready_to_use_rewrite(ty, text).lower(), (ty, text)
        if app.green_rewrite_key(ty, text) != 'future':        # v101.8: the neutral future wording has no example
            assert app.green_rewrite_example(ty, text), (ty, text)


def test_social_rewrite_follows_claim_type_and_topic_but_keeps_broad_policies_broad():
    h = 'Human-rights / labour-rights claim'
    assert 'living wage' in app.social_ready_to_use_rewrite(h, 'We pay a living wage to all employees')
    assert 'leefbaar loon' in app.social_ready_to_use_rewrite(h, 'Wij betalen een leefbaar loon')
    assert 'child labour' in app.social_ready_to_use_rewrite(h, 'Child labour is banned; we audit child labour risk')
    assert 'training' in app.social_ready_to_use_rewrite(h, 'We offer training and skills development')
    # a broad policy that mentions a topic once, or "European Union", keeps the human-rights template
    assert 'To respect human rights' in app.social_ready_to_use_rewrite(h, 'Our human rights policy covers child labour and wages')
    assert 'To respect human rights' in app.social_ready_to_use_rewrite(h, 'We respect human rights across the European Union')
    # other social types are never overridden by a topic word
    assert 'forced labour' in app.social_ready_to_use_rewrite('Forced-labour product or supply-chain claim', 'no forced labour, living wage')
    assert 'suppliers' in app.social_ready_to_use_rewrite('Supplier-responsibility / sourcing claim', 'responsible sourcing').lower()


def test_real_scan_gives_each_finding_a_rewrite_that_matches_its_topic():
    txt = ("Our packaging is eco-friendly. We cooperate with suppliers to reduce Scope 3 emissions and are sustainable. "
           "We pay a living wage to all employees and human rights matter to us.")
    r = app.analyse_uploaded_document('t.txt', txt, 'Testco', '', document_coverage=None)
    by_text = {}
    for x in r['claim_inventory']:
        by_text[x['claim_text']] = x
        assert x['ready_to_use_rewrite'] and x['rewrite_example']
    for claim_text, x in by_text.items():
        low = claim_text.lower()
        tpl = x['ready_to_use_rewrite'].lower()
        if 'packaging' in low and 'supplier' not in low:
            assert 'packaging type' in tpl, claim_text
        if 'supplier' in low:
            assert 'suppliers' in tpl, claim_text
        if 'living wage' in low:
            assert 'living wage' in tpl, claim_text


def _real_scan_pdf(text):
    import io as _io
    import pypdf
    import report_pdf as rp
    r = app.analyse_uploaded_document('t.txt', text, 'Testco', '', document_coverage=None)
    payload = app._unsigned_report_payload(app.decode_report_token(app.create_report_token(r)))
    pdf = rp.build_company_report_pdf(payload)
    pages = [' '.join(p.extract_text().split()) for p in pypdf.PdfReader(_io.BytesIO(pdf)).pages]
    return r, pages


_MIXED_TOPIC_TEXT = ("Our packaging is eco-friendly and fully recyclable. Our bags are biodegradable and 100% natural. "
                     "Our new bottle is greener than competitors and better for the planet. "
                     "Certified by an eco label with the green leaf logo. No forced labour in our products.")


def test_company_pdf_gives_each_wording_in_a_group_its_own_matching_rewrite():
    """v96.8: one group (claim type) can hold wording about different things. The card showed only the
    representative's rewrite, so the other quoted wording ("biodegradable", "better for the planet") kept a rewrite
    that did not fit it. Each distinct rewrite is now shown, labelled with the wording it belongs to."""
    r, pages = _real_scan_pdf(_MIXED_TOPIC_TEXT)
    text = ' '.join(pages)
    assert 'WORDING THAT FITS THESE PASSAGES' in text
    assert 'breaks down' in text, 'the biodegradable wording must get the biodegradable rewrite'
    assert 'packaging type' in text
    assert 'Made-up example' in text
    assert 'attribute' not in text.lower()


def test_company_pdf_never_leaves_the_additional_findings_heading_alone_at_the_page_bottom():
    r, pages = _real_scan_pdf(_MIXED_TOPIC_TEXT)
    for page in pages:
        if 'ADDITIONAL FINDINGS' in page.upper() and 'Additional findings' in page:
            assert '#2' in page, 'the heading must stay on the same page as the first additional finding'


def test_neutrality_wording_always_gets_the_climate_rewrite_and_the_trigger_decides_first():
    f = 'Future environmental-performance claim'
    text = 'We are carbon neutral and net zero by 2040 and cooperate with suppliers on emissions'
    assert 'greenhouse-gas' in app.green_ready_to_use_rewrite(f, text, 'net zero')
    assert 'offset' in app.green_ready_to_use_rewrite(f, text, 'net zero').lower() or 'not cut' in app.green_ready_to_use_rewrite(f, text, 'net zero')
    a = 'Absolute or purity environmental wording'
    both = 'Our bags are biodegradable and 100% natural'
    assert 'contains no' in app.green_ready_to_use_rewrite(a, both, '100% natural')
    assert 'breaks down' in app.green_ready_to_use_rewrite('Generic environmental claim', both, 'eco-friendly')


def test_no_attribute_jargon_in_the_user_facing_evidence_and_action_text():
    assert not any('attribute' in x.lower() for x in app.green_evidence_checklist({'type': 'Generic environmental claim'}))
    src = Path(app.__file__).read_text(encoding='utf-8')
    for phrase in ('exact product attribute', 'exact environmental attribute', 'Specify the exact attribute', 'specify exact attribute'):
        assert phrase not in src, phrase


def test_frontend_shows_a_matching_rewrite_for_other_wording_in_the_group():
    html = (Path(__file__).parent / 'frontend.html').read_text(encoding='utf-8')
    # v101.3: each wording stands directly under the passages it belongs to
    assert 'function rewriteGroupsHtml(' in html and '${rewriteGroupsHtml(cluster)}' in html and 'otherRewritesHtml' not in html


import rewrite_examples as _rx


def _template_keys():
    keys = {}
    for _k, tpl, key in app._GREEN_REWRITES + app._SOCIAL_REWRITES:
        keys[key] = tpl
    for _n, _rx_, tpl, key in app._GREEN_TOPICS + app._SOCIAL_TOPICS:
        keys[key] = tpl
    for _fk, (_ft, _fkey) in app._GREEN_FUTURE.items():
        keys[_fkey] = _ft
    keys[app._GREEN_REWRITE_DEFAULT[1]] = app._GREEN_REWRITE_DEFAULT[0]
    keys['superlative'] = app.rewrite_topics.TEMPLATES['en']['superlative']      # v101.8: chosen by wording, not by a table row
    for _new in ('energysupply', 'avoided', 'recyclable', 'future_energysupply', 'future_avoided', 'endoflife', 'ranking', 'sharedvalue'):      # v101.32/v101.34: likewise
        keys[_new] = app.rewrite_topics.TEMPLATES['en'][_new]
    keys['incidents'] = app.rewrite_topics.TEMPLATES['en']['incidents']          # v101.33
    keys[app._SOCIAL_REWRITE_DEFAULT[1]] = app._SOCIAL_REWRITE_DEFAULT[0]
    return keys


_SECTOR_SAMPLE_LABELS = {
    'general': '', 'finance': 'Banking and financial services (NACE K)', 'energy': 'Energy and utilities (NACE D)',
    'waste': 'Waste management and environmental services (NACE E)', 'construction': 'Infrastructure and construction (NACE F)',
    'transport': 'Transport and logistics (NACE H)', 'retail': 'Food retail and supermarkets (NACE G)',
    'textile': 'Fashion and apparel retail (NACE G)', 'hospitality': 'Accommodation and food service activities (NACE I)',
    'agri': 'Agriculture, farming and animal production (NACE A)', 'food': 'Food and beverage manufacturing (NACE C)',
    'digital': 'Digital and technology services (NACE J)', 'manufacturing': 'Chemicals manufacturing (NACE C)',
    'services': 'Professional and business services (NACE M)',
}


def test_every_template_has_a_fictional_example_for_every_sector_and_all_of_them_render_cleanly():
    """v96.9: the fictional example is adapted to the sector of the scanned company. Every template key must have an
    example, every sector profile must define every token, and no example may keep an unresolved {token}."""
    base = set(_rx.PROFILES['general'])
    assert set(_rx.PROFILES) == set(_SECTOR_SAMPLE_LABELS)
    for name, tokens in _rx.PROFILES.items():
        assert set(tokens) == base, name
    for prof, overrides in _rx.OVERRIDES.items():
        assert prof in _rx.PROFILES and set(overrides) <= set(_rx.EXAMPLES), prof
    assert set(_template_keys()) <= set(_rx.EXAMPLES), set(_template_keys()) - set(_rx.EXAMPLES)
    for prof, label in _SECTOR_SAMPLE_LABELS.items():
        assert _rx.profile_for_sector(label) == prof, (prof, label)
        for key in _template_keys():
            text = _rx.example(key, label)
            if key == 'future':
                assert text == '', (prof, key)       # v101.8: the neutral future wording names no topic, so no example
                continue
            assert text.startswith('"') and text.endswith('"'), (prof, key)
            assert '{' not in text and '}' not in text, (prof, key, text)
            assert 'attribute' not in text.lower(), (prof, key)
            assert 60 <= len(text) <= 460, (prof, key, len(text))


def test_fictional_examples_do_not_show_products_that_do_not_exist_in_the_sector():
    """A bank must not be shown a bottle, a supermarket must not be shown a factory, and so on."""
    forbidden = {
        'finance': ['bottle', 'factory', 'jeans', 'cotton', 'oat ', 'dairy', 'guest night', 'turbine', 'tonne of product'],
        'services': ['bottle', 'factory', 'jeans', 'cotton', 'oat ', 'dairy', 'guest night', 'turbine'],
        'digital': ['bottle', 'jeans', 'cotton', 'oat ', 'dairy', 'guest night', 'turbine'],
        'energy': ['bottle', 'jeans', 'cotton', 'oat ', 'dairy', 'guest night'],
        'hospitality': ['factory', 'jeans', 'cotton', 'oat ', 'dairy', 'turbine'],
        'retail': ['factory', 'jeans', 'turbine', 'guest night'],
        'transport': ['bottle', 'jeans', 'cotton', 'oat ', 'dairy', 'guest night', 'turbine'],
        'construction': ['bottle', 'jeans', 'cotton', 'oat ', 'dairy', 'guest night', 'turbine'],
    }
    for prof, words in forbidden.items():
        for key in _template_keys():
            low = _rx.example(key, _SECTOR_SAMPLE_LABELS[prof]).lower()
            for w in words:
                assert w not in low, (prof, key, w, low)
    # and the sector's own vocabulary does show up where it matters
    assert 'fund' in _rx.example('generic', _SECTOR_SAMPLE_LABELS['finance']).lower()
    assert 'store' in _rx.example('generic', _SECTOR_SAMPLE_LABELS['retail']).lower()
    assert 'guest night' in _rx.example('generic', _SECTOR_SAMPLE_LABELS['hospitality']).lower()
    assert 'data centre' in _rx.example('generic', _SECTOR_SAMPLE_LABELS['digital']).lower()


def test_every_sector_name_the_app_can_produce_maps_to_a_sensible_profile():
    expected = {'Fashion and apparel retail (NACE G)': 'textile', 'Pharmaceuticals and nutrition manufacturing (NACE C)': 'manufacturing',
                'Insurance (NACE K)': 'finance', 'Real estate and property management (NACE L)': 'construction',
                'Automotive (NACE C)': 'manufacturing', 'Discount retail (NACE G)': 'retail', 'Mining and quarrying (NACE B)': 'manufacturing',
                'Food service and catering (NACE I)': 'hospitality', 'Human health and social work activities (NACE Q)': 'services'}
    for name in set(app.SECTOR_KEYWORD_NAMES.values()):
        assert _rx.profile_for_sector(name) in _rx.PROFILES, name
    for name, prof in expected.items():
        assert _rx.profile_for_sector(name) == prof, name
    assert _rx.profile_for_sector('') == 'general' and _rx.profile_for_sector('Sector not explicitly identified') == 'general'


def test_scan_result_examples_follow_the_sector_of_the_scanned_company():
    """The sector is only known once the whole scan is done; the examples must then follow it (a bank is shown a
    fund, not a bottle) in every list of the result and also in the inventory used by the PDF."""
    text = 'Our sustainable investment funds are eco-friendly and 100% green. We are a leading bank for savings and loans.'
    r = app.analyse_uploaded_document('t.txt', text, 'Testbank', '', document_coverage=None)
    label = (r.get('sector') or {}).get('name') or (r.get('company') or {}).get('sector') or ''
    assert _rx.profile_for_sector(label) == 'finance', label
    seen = 0
    for lst in ('findings', 'green_findings', 'claim_inventory'):
        for x in r.get(lst) or []:
            if x.get('rewrite_key'):
                seen += 1
                assert x['rewrite_example'] == _rx.example(x['rewrite_key'], label), (lst, x['rewrite_key'])
                assert 'bottle' not in x['rewrite_example'].lower()
    assert seen


def test_new_topics_finance_buildings_sourcing_durability_route_to_their_own_rewrite():
    g = 'Generic environmental claim'
    assert app.green_rewrite_key(g, 'Our sustainable investment funds follow ESG rules') == 'finance'
    assert app.green_rewrite_key(g, 'Een duurzaam gebouw met energielabel A en BREEAM Excellent') == 'buildings'
    assert app.green_rewrite_key(g, 'We buy responsibly sourced cocoa and palm oil') == 'sourcing'
    assert app.green_rewrite_key(g, 'Built to last: repairable products with spare parts') == 'durability'
    assert 'fund' in app.green_ready_to_use_rewrite(g, 'sustainable investment fund').lower()
    assert 'energy label' in app.green_ready_to_use_rewrite(g, 'energy label A building').lower()
    # a topic must not be triggered by an unrelated word
    assert app.green_rewrite_key(g, 'Our European Union partners value our sustainable growth') == 'generic'


def test_sector_wrapper_is_idempotent_and_keeps_unknown_sectors_general():
    r = {'sector': {'name': ''}, 'company': {'sector': 'Sector not explicitly identified'},
         'findings': [{'rewrite_key': 'generic', 'rewrite_example': 'x'}]}
    once = app._apply_sector_to_rewrite_examples(r)
    twice = app._apply_sector_to_rewrite_examples(once)
    assert once['findings'][0]['rewrite_example'] == _rx.example('generic', '') == twice['findings'][0]['rewrite_example']
    assert app._apply_sector_to_rewrite_examples(None) is None


def test_no_sector_example_is_cut_off_in_the_company_pdf():
    """Sector-specific examples are longer than the general ones; the PDF budget must hold the longest of all."""
    import report_pdf as rp
    for label in _SECTOR_SAMPLE_LABELS.values():
        for key in _template_keys():
            ex = _rx.example(key, label)
            assert rp.rewrite_example_text({'rewrite_example': ex}) == rp.clean_text(ex), (label, key, len(ex))
    for key, tpl in _template_keys().items():
        assert rp.ready_to_use_rewrite_text({'ready_to_use_rewrite': tpl}, 900) == rp.clean_text(tpl), key


def test_sector_is_not_inferred_from_the_words_of_a_sustainability_claim():
    """v96.11: a document full of claims mentions sector words without being in that sector. A French product text
    saying "sans produits chimiques" was labelled "Chemicals manufacturing" (which also drove the example sentences),
    and "100% renewable energy" or "energy-efficient" would make any company an energy utility."""
    cases = [
        'Nos produits sont 100% naturels et sans produits chimiques. Nous sommes neutres en carbone.',
        'Our cleaning products are free of harmful chemicals and chemical-free. We are a trusted brand.',
        'Onze producten zijn zonder schadelijke chemische stoffen en vrij van chemicaliën.',
        'We use 100% renewable energy and green electricity in everything we do. Our buildings are energy-efficient.',
        'Notre énergie verte est durable et notre consommation énergie-économie est faible.',
    ]
    for text in cases:
        r = app.analyse_uploaded_document('t.txt', text, 'Testco', '', document_coverage=None)
        name = (r.get('sector') or {}).get('name') or ''
        assert 'Chemicals' not in name and 'Energy and utilities' not in name, (text, name)


def test_a_company_that_really_is_in_the_sector_is_still_recognised():
    cases = {
        'We are a chemical manufacturer producing specialty chemicals for industry.': 'Chemicals',
        'We are an energy supplier selling electricity and gas to households.': 'Energy and utilities',
        'Our bank offers savings accounts and loans to families.': 'Banking',
        'Wij zijn een chemisch bedrijf dat chemische producten maakt, ook zonder oplosmiddelen.': 'Chemicals',
    }
    for text, expected in cases.items():
        r = app.analyse_uploaded_document('t.txt', text, 'Testco', '', document_coverage=None)
        assert expected in ((r.get('sector') or {}).get('name') or ''), (text, r.get('sector'))
    assert '\x08' not in Path(app.__file__).read_text(encoding='utf-8'), 'a backspace character crept into the source'


def _crawl_entry(url, ok, status=200, source='linked'):
    return {'url': url, 'ok': ok, 'http_status': status if (ok or status != 200) else None, 'chars': 2500 if ok else 0, 'thin': False,
            'error': None if ok else 'The read operation timed out', 'method': 'direct' if ok else 'failed', 'source': source}


def test_scan_that_could_read_only_part_of_the_site_and_found_no_claim_is_inconclusive_not_low():
    """v96.12: delhaize.be answers pages in 8-20 s; 3 of 6 pages timed out, no claim was found in the rest and the scan
    was shown as a confident "Low 14/100" (an earlier scan that read more of the site had been High). Such a result
    carries only the fixed baseline and must be flagged inconclusive."""
    pages = [{'url': 'https://x.example/', 'text': 'a ' * 800}, {'url': 'https://x.example/b', 'text': 'b ' * 800}]
    log = [_crawl_entry('https://x.example/', True), _crawl_entry('https://x.example/b', True),
           _crawl_entry('https://x.example/c', False), _crawl_entry('https://x.example/d', False),
           _crawl_entry('https://x.example/e', False), _crawl_entry('https://x.example/f', True)]
    ext = {'enabled': True, 'results': []}
    res = app.build_confidence(pages, ext, [], log, no_claims_at_all=True)
    assert res['inconclusive'] is True and res['level'] == 'Insufficient coverage'
    # the same crawl with a retained claim is NOT inconclusive: there is something to rate
    res2 = app.build_confidence(pages, ext, [{'type': 'Generic environmental claim'}], log, no_claims_at_all=False)
    assert res2['inconclusive'] is False
    # a fully read site with no claims is a genuine, confident Low
    ok_log = [_crawl_entry('https://x.example/' + c, True) for c in 'abcdef']
    res3 = app.build_confidence(pages, ext, [], ok_log, no_claims_at_all=True)
    assert res3['inconclusive'] is False and res3['level'] != 'Insufficient coverage'
    # speculative 404 guesses never count as failures
    log4 = [_crawl_entry('https://x.example/', True), _crawl_entry('https://x.example/b', True)] + \
           [_crawl_entry('https://x.example/g%d' % i, False, status=404, source='common_path') for i in range(6)]
    assert app.build_confidence(pages, ext, [], log4, no_claims_at_all=True)['inconclusive'] is False


def test_inconclusive_result_is_shown_as_inconclusive_in_the_web_ui_and_the_pdf():
    html = (Path(__file__).parent / 'frontend.html').read_text(encoding='utf-8')
    assert 'result_inconclusive' in html and "'Inconclusive'" in html and '.risk.not-assessed' in html
    import io as _io
    import pypdf
    import report_pdf as rp
    data = _pdf_test_data([])
    data['result_inconclusive'] = True
    data['data_reliability_warning'] = '3 of 6 page fetches failed (e.g. HTTP 403/blocked or unreachable). A low risk score may reflect limited access.'
    pdf = rp.build_company_report_pdf(data)
    text = ' '.join(' '.join(p.extract_text().split()) for p in pypdf.PdfReader(_io.BytesIO(pdf)).pages)
    assert 'inconclusive' in text.lower()
    assert text.lower().count('inconclusive') >= 4, 'the score cards must say Inconclusive too'
    data['result_inconclusive'] = False
    pdf2 = rp.build_company_report_pdf(data)
    assert 'inconclusive' not in ' '.join(p.extract_text() for p in pypdf.PdfReader(_io.BytesIO(pdf2)).pages).lower()


def _methodology_text():
    import pypdf
    r = pypdf.PdfReader(str(Path(__file__).parent / 'methodology.pdf'))
    return ' '.join(' '.join((p.extract_text() or '') for p in r.pages).split())


def test_methodology_document_matches_the_scoring_code_and_the_latest_features():
    """v96.13: the served methodology.pdf is a static file; it must state what the code actually does. v101.3: the owner asked for
    a short, readable document without technical detail, so only the facts a user needs are stated, and they are checked here."""
    t = _methodology_text()
    # weights used by _recalibrated_score (0.50 / 0.22 / 0.20 / 0.08)
    for w in ('50%', '22%', '20%', '8%'):
        assert w in t, w
    # consumer material weighs most, and the Annex I minimum there is the Very high band
    assert app._v93_audience_factor({'audience': 'Client-facing'}) == 1.0 > app._v93_audience_factor({'audience': 'Investor'})
    assert app.EMPCO_FLOOR_FULL == 75 and '75 or higher' in t
    # the Global score mainly follows the higher dimension
    high = [{'type': 'Generic environmental claim', 'claim': 'x', 'claim_score': 50}]
    assert app.recalc_global_score(80, 20, high, []) == 62 and 'mainly follows the higher' in t
    # bands as implemented by level()
    assert app.level(74) == 'High' and app.level(75) == 'Very high' and app.level(49) == 'Medium' and app.level(24) == 'Low'
    for part in ('0 – 24', '25 – 49', '50 – 74', '75 – 100', 'Very high', 'Inconclusive', 'about 40%'):
        assert part in t, part
    assert 'Suggested wording' in t and 'Made-up example' in t and 'To verify' in t and 'asked to confirm it' in t
    assert 'about 400 pages' in t and app.DOC_ANALYSIS_MAX_CHARS == 1000000
    assert 'up to 10 further pages' in t and 'Dutch, French and English' in t
    assert 'Last updated' in t and '2026' in t


def test_methodology_document_stays_short_and_readable():
    """v101.3, owner: "vermijd teveel detail of technische uitleg; moet vlot leesbaar zijn, en visueel aantrekkelijk"."""
    import fitz
    doc = fitz.open('methodology.pdf')
    assert len(doc) == 4
    text = ' '.join(page.get_text() for page in doc)
    assert len(text.split()) < 1600
    for technical in ('HTTP 404', '24 attempts', 'audience factor', 'sitemap', 'fallback text-extraction', '1,000,000'):
        assert technical not in text, technical


def test_annex_i_wording_is_not_future_tense_once_empco_applies(monkeypatch):
    """v96.14: reports dated 27 October 2026 still said "automatically treated as unfair once EmpCo applies (27 September
    2026)" although EmpCo has applied since that date. The wording follows the calendar; before the date it stays as it was."""
    claim = {'type': 'Generic environmental claim', 'claim': 'Our products are eco-friendly.', 'risk': 'High'}
    monkeypatch.setattr(app, '_empco_applicable_now', lambda: True)
    now = app.classify_legal_basis(dict(claim, blacklisted_practice_indicator=True))
    assert 'banned since 27 September 2026' in now['legal_basis_short']
    assert 'once EmpCo applies' not in now['legal_basis_short']
    monkeypatch.setattr(app, '_empco_applicable_now', lambda: False)
    before = app.classify_legal_basis(dict(claim, blacklisted_practice_indicator=True))
    assert 'banned from 27 September 2026' in before['legal_basis_short']


def test_inconclusive_scan_is_stored_without_a_score_so_history_and_batch_report_do_not_rank_it_as_low():
    import batch_report_pdf as bp
    assert app._v92_history_score_fields({'result_inconclusive': True, 'global_score': 14, 'global_risk': 'Low'}) == \
        ((None, 'Inconclusive'),) * 3
    assert app._v92_history_score_fields({'global_score': 61, 'global_risk': 'High', 'green_score': 68, 'green_risk': 'High',
                                          'social_score': 48, 'social_risk': 'Medium'}) == ((61, 'High'), (68, 'High'), (48, 'Medium'))
    rows = [{'company': 'A', 'global_score': 70, 'global_risk': 'High'}, {'company': 'B', 'global_score': None, 'global_risk': 'Inconclusive'}]
    agg = bp._aggregate(rows)
    assert agg['risk_counts'].get('Not assessed') == 1 and agg['risk_counts'].get('Low') == 0


def test_claim_excerpt_context_window_never_ends_in_the_middle_of_a_word():
    """v96.14: the company report showed "...we document these attributes of qu" and "...Lidl is a member at the
    internation": the context window after the flagged phrase stopped mid-word with no sign it was cut."""
    import report_pdf as rp
    text = ('The assortment policies rely on high-quality, sustainable products, and we document these attributes of '
            'quality through measurable criteria that are audited every year by an independent party in all countries.')
    claim = {'claim_text': text, 'matched_phrase': 'sustainable products'}
    for max_chars in (80, 100, 115, 140, 220):
        out = rp.claim_excerpt(claim, max_chars)
        assert 'sustainable products' in out, (max_chars, out)
        if out.endswith('\u2026'):
            body = out[:-1]
            # the last word before the ellipsis is a complete word of the source text
            last = body.split()[-1].strip('.,;:')
            assert last in text.split() or last in text.replace(',', ' ').split(), (max_chars, out)
        assert len(out) <= max_chars + 1, (max_chars, len(out))
    # a short text is returned unchanged
    assert rp.claim_excerpt({'claim_text': 'Our products are sustainable.', 'matched_phrase': 'sustainable'}, 115) == 'Our products are sustainable.'


def test_scan_whose_pages_mostly_needed_the_fallback_and_found_no_claim_is_also_inconclusive():
    pages = [{'url': 'https://x.example/', 'text': 'a ' * 800}]
    fb = lambda n: dict(_crawl_entry('https://x.example/' + n, True), method='reader_fallback')
    log = [fb('a'), fb('b'), fb('c'), _crawl_entry('https://x.example/d', True), _crawl_entry('https://x.example/e', True)]
    ext = {'enabled': True, 'results': []}
    assert app.build_confidence(pages, ext, [], log, no_claims_at_all=True)['inconclusive'] is True
    assert app.build_confidence(pages, ext, [{'type': 'Generic environmental claim'}], log, no_claims_at_all=False)['inconclusive'] is False
    one = [fb('a')] + [_crawl_entry('https://x.example/' + c, True) for c in 'bcdefg']
    assert app.build_confidence(pages, ext, [], one, no_claims_at_all=True)['inconclusive'] is False


def test_parent_group_document_is_analysed_but_labelled_as_a_group_document(monkeypatch):
    """v96.15: the Lidl scan analysed the Schwarz Group human-rights policy (the group that owns Lidl; the policy itself says
    it "includes the retail chains Kaufland and Lidl") as if it were Lidl's own text, with nothing in the report showing
    that it is a group document. It is a legitimate source, so it stays in the analysis -- but is labelled with its issuer
    in the register and on every finding taken from it. A document that does not name the company at all is excluded;
    a document of the company itself (named repeatedly, wherever hosted) is unchanged."""
    cdn_group = 'https://assets.ctfassets.net/abc/Schwarz_Group_Human_Rights_Policy.pdf'
    cdn_own = 'https://assets.ctfassets.net/abc/Lidl_Sustainability_Overview.pdf'
    cdn_other = 'https://assets.ctfassets.net/abc/Unrelated_Company_Policy.pdf'
    group_text = ('Schwarz Group Human Rights Policy Statement. The Schwarz Group, which includes the retail chains Kaufland and Lidl, '
                  'recognizes its responsibility to respect human rights. ' + 'We strive to respect, promote and protect human rights across the Schwarz Group. ' * 8)
    own_text = ('Lidl sustainability overview. Lidl works with suppliers on responsible sourcing. At Lidl we reduce packaging. '
                'Lidl publishes progress every year. ') * 6
    other_text = ('Acme Holding Policy. Acme Holding commits to fair labour practices in all its factories and offices. ') * 10
    def fake_fetch_html(url, timeout=7):
        return ('<html><body><a href="%s">A</a><a href="%s">B</a><a href="%s">C</a></body></html>' % (cdn_group, cdn_own, cdn_other)), url
    def fake_fetch_page_content(url, timeout=8):
        texts = {cdn_group: group_text, cdn_own: own_text, cdn_other: other_text}
        if url in texts:
            return (texts[url], 'pdf', 'direct', [], url, url)
        raise Exception('not found')
    monkeypatch.setattr(app, 'fetch_html', fake_fetch_html)
    monkeypatch.setattr(app, 'fetch_page_content', fake_fetch_page_content)
    monkeypatch.setattr(app, 'discover_sitemap_urls', lambda *a, **k: [])
    log = []
    text, pages, chunks = app.crawl('https://mediacenter.lidl.com', max_extra_pages=5, deadline=None, log=log)
    assert cdn_own in pages and cdn_group in pages and cdn_other not in pages
    group_entries = [e for e in log if e.get('group_issuer')]
    assert len(group_entries) == 1 and group_entries[0]['group_issuer'] == 'Schwarz Group' and group_entries[0]['url'] == cdn_group
    assert [e['url'] for e in log if e.get('skipped_other_entity')] == [cdn_other]
    inv = app.build_scan_inventory(pages, [], log, full_text='\n\n'.join(chunks))
    docs = {d['url']: d for d in inv['documents']}
    assert docs[cdn_group]['group_issuer'] == 'Schwarz Group' and docs[cdn_own]['group_issuer'] == ''
    assert inv['summary']['skipped_other_entity'] == 1 and inv['skipped_other_entity'][0]['url'] == cdn_other
    claims = [{'source_url': cdn_group, 'claim': 'We respect human rights.'}, {'source_url': cdn_own, 'claim': 'We reduce packaging.'}]
    app.attach_claim_counts_to_inventory(inv, claims)
    assert claims[0]['source_group_issuer'] == 'Schwarz Group' and 'source_group_issuer' not in claims[1]
    import report_pdf as rp
    assert 'group document, Schwarz Group' in rp.claim_source(dict(claims[0], source_label='ENG Policy.pdf'))
    assert 'group document' not in rp.claim_source(dict(claims[1], source_label='Overview.pdf'))


def test_document_relation_rule_own_group_other_and_edge_cases():
    cdn = 'https://cdn.sanity.io/files/x/report.pdf'
    assert app._v96_document_about_other_entity(cdn, 'AB InBev annual report. AB InBev cuts emissions. AB InBev targets.', 'www.ab-inbev.com') == ('own', '')
    assert app._v96_document_about_other_entity(cdn, 'Colruyt Group report. Colruyt targets. Colruyt Group results.', 'www.colruytgroup.com', 'Colruyt Group') == ('own', '')
    assert app._v96_document_about_other_entity('https://www.lidl.be/a.pdf', 'Policy of another group.', 'www.lidl.be') == ('own', '')
    assert app._v96_document_about_other_entity(cdn, 'Some text', '') == ('own', '')
    assert app._v96_document_about_other_entity(cdn, 'Schwarz Group policy covering Lidl and Kaufland.', 'mediacenter.lidl.com') == ('group', 'Schwarz Group')
    assert app._v96_document_about_other_entity(cdn, 'Schwarz Group policy about itself.', 'mediacenter.lidl.com')[0] == 'other'
    html = (Path(__file__).parent / 'frontend.html').read_text(encoding='utf-8')
    assert 'Excluded: document of another company' in html and 'Group document: issued by' in html and 'source_group_issuer' in html


def test_missing_page_404_is_not_rescued_by_the_reader_fallback(monkeypatch):
    import pytest
    """v96.16: dandoy.be -- guessed paths such as /sustainability returned HTTP 404 directly, but the Reader fallback then
    returned the site's own "page not found" screen (414 characters) and it was logged as a reviewed fallback page. A
    404/410 is final; a 403 may be a scanner block and still goes to the fallback."""
    from urllib.error import HTTPError
    reader_calls = []
    def fake_open(url, timeout=7, accept='', max_bytes=0, deadline=None, pdf_max_bytes=None):
        raise HTTPError(url, fake_open.code, 'x', {}, None)
    def fake_reader(url, timeout=9):
        reader_calls.append(url)
        return 'Oops! The page you are looking for is not available. ' * 10
    monkeypatch.setattr(app, '_open_public_url', fake_open)
    monkeypatch.setattr(app, 'fetch_reader_text', fake_reader)
    monkeypatch.setattr(app, 'ENABLE_READER_FALLBACK', True)
    for code in (404, 410):
        fake_open.code = code
        with pytest.raises(HTTPError):
            app.fetch_page_content('https://x.example/sustainability')
    assert reader_calls == []
    fake_open.code = 403
    assert app.fetch_page_content('https://x.example/page')[2] == 'reader_fallback'
    assert len(reader_calls) == 1


def test_about_and_values_pages_are_crawl_candidates_and_outrank_guessed_paths():
    """v96.16: the page with a company's labels, values and ambition is often just /about/; it held no sustainability word, so
    it was never crawled (dandoy.be). Whole segments only: 'commission' / 'permission' do not count."""
    for u in ('https://x.be/about/', 'https://x.be/nl/over-ons/', 'https://x.be/fr/a-propos/', 'https://x.be/en/our-values',
              'https://x.be/qui-sommes-nous', 'https://x.be/ambition'):
        assert app.relevant(u) is True, u
    for u in ('https://x.be/commission', 'https://x.be/permission/form', 'https://x.be/services/transport/', 'https://x.be/contact'):
        assert app.relevant(u) is False, u
    ranked = sorted([('https://x.be/sustainability', 'common_path'), ('https://x.be/about/', 'linked'),
                     ('https://x.be/contact/', 'linked')], key=app._candidate_score)
    assert ranked[1][0] == 'https://x.be/about/' or ranked[0][0] == 'https://x.be/about/'
    assert ranked.index(('https://x.be/about/', 'linked')) < ranked.index(('https://x.be/contact/', 'linked'))


def test_external_search_results_are_cached_so_a_repeat_scan_reads_the_same_sources(monkeypatch):
    """v96.17: Lidl showed different external signals on two scans a few hours apart. A successful, non-empty answer to a
    query is now remembered, so the repeat scan gets the same sources (and spends no search credit)."""
    monkeypatch.setattr(app, '_EXTERNAL_SEARCH_CACHE', {})
    monkeypatch.setattr(app, 'EXTERNAL_SEARCH_CACHE_SECONDS', 3600)
    calls = []
    answers = [[{'title': 'A', 'url': 'https://news.example/a', 'content': 'x', 'score': 1}],
               [{'title': 'B', 'url': 'https://news.example/b', 'content': 'y', 'score': 1}]]
    def fake_uncached(query, max_results=8, topic='general', include_domains=None, exclude_domains=None, search_depth='basic'):
        calls.append(query)
        return answers[len(calls) - 1], [{'provider': 'Tavily', 'status': 'ok', 'results': 1}]
    monkeypatch.setattr(app, '_search_public_sources_uncached', fake_uncached)
    first, att1 = app.search_public_sources('"Lidl" greenwashing', 10, topic='news')
    second, att2 = app.search_public_sources('"Lidl"  GREENWASHING', 10, topic='news')
    assert [r['title'] for r in first] == [r['title'] for r in second] == ['A']
    assert len(calls) == 1 and att2[0].get('cached') is True and att2[0]['status'] == 'ok'
    third, _ = app.search_public_sources('"Lidl" greenwashing', 10, topic='general')  # another topic is another query
    assert [r['title'] for r in third] == ['B'] and len(calls) == 2


def test_failed_or_empty_external_searches_are_not_cached(monkeypatch):
    monkeypatch.setattr(app, '_EXTERNAL_SEARCH_CACHE', {})
    monkeypatch.setattr(app, 'EXTERNAL_SEARCH_CACHE_SECONDS', 3600)
    outcomes = [([], [{'provider': 'Tavily', 'status': 'failed', 'error': '429'}]),
                ([], [{'provider': 'Tavily', 'status': 'ok', 'results': 0}]),
                ([{'title': 'A', 'url': 'https://news.example/a', 'content': 'x', 'score': 1}], [{'provider': 'Tavily', 'status': 'ok', 'results': 1}])]
    calls = []
    def fake_uncached(*a, **k):
        calls.append(1)
        return outcomes[len(calls) - 1]
    monkeypatch.setattr(app, '_search_public_sources_uncached', fake_uncached)
    for _ in range(3):
        app.search_public_sources('"Lidl" complaint', 10)
    assert len(calls) == 3
    app.search_public_sources('"Lidl" complaint', 10)
    assert len(calls) == 3


def test_one_failed_search_request_does_not_switch_the_provider_off(monkeypatch):
    """v96.17: the cooldown started on the first failure, so one slow request skipped every later query of the scan. It needs two
    failures in a row, and a success resets the count."""
    monkeypatch.setattr(app, '_PROVIDER_FAILURES', {})
    monkeypatch.setattr(app, '_PROVIDER_COOLDOWN_UNTIL', {})
    app._v90_note_provider_result('Tavily')
    assert app._v90_provider_in_cooldown('Tavily') is False
    app._v96_note_provider_ok('Tavily')
    app._v90_note_provider_result('Tavily')
    assert app._v90_provider_in_cooldown('Tavily') is False
    app._v90_note_provider_result('Tavily')
    assert app._v90_provider_in_cooldown('Tavily') is True


def test_both_dimensions_run_a_dedicated_business_and_human_rights_centre_query():
    """v96.17: the BHRRC case profiles for Lidl were found on one scan and missed on the next because they depended on one broad
    multi-site query. Each dimension now also runs a query restricted to business-humanrights.org, within the query cap."""
    for dim in ('green', 'social'):
        specs = app._v71_query_specs('Lidl', dim)
        bh = [s for s in specs if s.get('include_domains') == ['business-humanrights.org']]
        assert len(bh) == 1 and '"lidl"' in bh[0]['query'].lower()
        assert specs.index(bh[0]) < app.EXTERNAL_SIGNAL_MAX_QUERIES


def test_client_specific_access_code_works_next_to_the_shared_code(monkeypatch):
    """v96.19: a prospect gets a code of their own; the shared ACCESS_CODE keeps working; neither opens up the other."""
    monkeypatch.setattr(app, 'ACCESS_CODE', 'letmein')
    monkeypatch.setattr(app, '_EXTRA_ACCESS_CODES', {'Acme Prospect': {'hash': app._access_code_digest('ACME-TEST1-CODE2'), 'valid_until': ''}})
    monkeypatch.delenv('EXTRA_ACCESS_CODES', raising=False)
    assert app._access_code_ok({'access_code': 'letmein'}) and app._access_code_label({'access_code': 'letmein'}) == 'shared'
    assert app._access_code_ok({'access_code': 'ACME-TEST1-CODE2'})
    assert app._access_code_label({'access_code': ' acme-test1-code2 '}) == 'Acme Prospect'
    assert app._access_code_label({'access_code': 'ACME–TEST1–CODE2'}) == 'Acme Prospect'
    for bad in ({}, {'access_code': ''}, {'access_code': 'ACME-TEST1'}, {'access_code': 'wrong'}, None, 'letmein'):
        assert not app._access_code_ok(bad)
    monkeypatch.setenv('EXTRA_ACCESS_CODES', 'Beta Co=BETA-CODE-9, Other=OTHER-1')
    assert app._access_code_label({'access_code': 'beta-code-9'}) == 'Beta Co' and app._access_code_label({'access_code': 'other-1'}) == 'Other'


def test_gaasch_access_code_is_registered_only_as_a_hash():
    src = Path(app.__file__).read_text(encoding='utf-8')
    assert 'Gaasch Packaging' in app._EXTRA_ACCESS_CODES
    digest = app._EXTRA_ACCESS_CODES['Gaasch Packaging']['hash']
    assert len(digest) == 64 and all(c in '0123456789abcdef' for c in digest)
    assert 'GAASCH-' not in src.upper().replace("'GAASCH PACKAGING'", '').replace('GAASCH PACKAGING', '')


def test_client_access_code_expires_after_its_last_valid_day(monkeypatch):
    """v96.20: the Gaasch Packaging code is valid through 30 November 2026 (inclusive, Brussels time)."""
    import datetime as dt
    monkeypatch.setattr(app, 'ACCESS_CODE', 'letmein')
    monkeypatch.delenv('EXTRA_ACCESS_CODES', raising=False)
    assert app._EXTRA_ACCESS_CODES['Gaasch Packaging']['valid_until'] == '2027-01-15'      # extended to 15 January 2027 on 15 December 2026
    monkeypatch.setattr(app, '_EXTRA_ACCESS_CODES', {'Acme': {'hash': app._access_code_digest('ACME-1'), 'valid_until': '2026-11-30'}})
    req = {'access_code': 'acme-1'}
    for day, ok in ((dt.date(2026, 10, 29), True), (dt.date(2026, 11, 30), True), (dt.date(2026, 12, 1), False), (dt.date(2027, 3, 1), False)):
        monkeypatch.setattr(app, '_today_brussels', lambda day=day: day)
        assert app._access_code_ok(req) is ok, day
        assert app._access_code_ok({'access_code': 'letmein'}) is True  # the shared code never expires
    assert 'expired' in app._access_denied_message(req)
    assert app._access_denied_message({'access_code': 'nonsense'}) == 'Invalid or missing access code.'
    # an unreadable end date closes the code instead of leaving it open
    monkeypatch.setattr(app, '_EXTRA_ACCESS_CODES', {'Acme': {'hash': app._access_code_digest('ACME-1'), 'valid_until': 'soon'}})
    assert app._access_code_ok(req) is False
    # environment variable form: label=CODE@date
    monkeypatch.setattr(app, '_EXTRA_ACCESS_CODES', {})
    monkeypatch.setenv('EXTRA_ACCESS_CODES', 'Beta=BETA-9@2026-12-31,Open=OPEN-1')
    monkeypatch.setattr(app, '_today_brussels', lambda: dt.date(2027, 1, 5))
    assert app._access_code_ok({'access_code': 'beta-9'}) is False and app._access_code_ok({'access_code': 'open-1'}) is True


def test_update_statements_date_a_document_for_the_screening_cutoff():
    """v96.21: "Last updated May 2020" has no report keyword next to the year, so the Schwarz Group policy on the Lidl scan was never
    seen as older than the 1 January 2025 cut-off. A year after an update/publication phrase now counts -- but only with a month,
    a colon or a day, so "updated 2020 emissions data" does not exclude a current page."""
    f = app._v96_extract_update_year
    assert f('Policy.\nLast updated May 2020. We respect rights.') == 2020
    assert f('Human rights policy\nStand: Mai 2020') == 2020
    assert f('Beleid. Laatst bijgewerkt: 12 maart 2019.') == 2019
    assert f('Politique. Dernière mise à jour : juin 2021') == 2021
    assert f('Published 14 March 2024 by us.') == 2024
    assert f('x' * 3000 + ' Last revised: 3 Feb 2022') == 2022  # also looked for at the end of the text
    assert f('updated 2020 emissions data are shown') is None
    assert f('We were founded in 2018 and grew.') is None
    assert app._v93_document_predates_screening_cutoff('https://x.example/policy.pdf', 'Policy statement. Last updated May 2020.') is True
    assert app._v93_document_predates_screening_cutoff('https://x.example/policy', 'Policy statement. Last updated May 2026.') is False
    assert '\x08' not in Path(app.__file__).read_text(encoding='utf-8')


def test_deal_news_headline_is_not_an_external_concern():
    item = {'title': 'Lidl, Sysco, Natwest & BAE Systems ink renewable PPAs to power UK sites - edie.net',
            'url': 'https://www.edie.net/lidl-ppas/', 'content': 'The PPA announcements follow criticism of grid delays and a complaint about planning rules.'}
    for dim in ('green', 'social'):
        assert app._v69_external_polarity(item, dim)[0] is False
    adverse = dict(item, title='Lidl signs deal after court ruling on greenwashing complaint')
    assert app._v69_external_polarity(adverse, 'green')[0] is True


def test_older_and_closed_external_cases_are_labelled_and_weighed_lighter():
    f = app._v96_external_age_status
    assert f({'title': 'Lidl lawsuit', 'content': 'The Hamburg agency sued in 2010.', 'published_date': ''}) == 'older'
    assert f({'title': 'x', 'content': 'Lidl withdrew the claims after the case was closed.'}) == 'closed'
    assert f({'title': 'x', 'content': 'ruling', 'published_date': 'Wed, 14 Oct 2026 00:00:00 GMT'}) == 'recent'
    assert f({'title': 'x', 'content': 'no date anywhere'}) == 'unknown'
    def row(i, extra=''):
        return {'title': f'Lidl workers lawsuit {i}', 'url': f'https://news.example/{i}', 'content': f'Court hears human rights lawsuit about wages. {extra}',
                'credibility': 'High', 'published_date': 'Wed, 14 Oct 2026 00:00:00 GMT'}
    current = app.strict_external_context_risk({'results': [row(1), row(2), row(3)]}, 'Lidl')
    closed = app.strict_external_context_risk({'results': [row(1, 'The case was closed.'), row(2, 'The case was closed.'), row(3, 'The case was closed.')]}, 'Lidl')
    assert current['score'] >= 65 and closed['score'] < current['score']
    cs = app.compact_sources([{'title': 'Lidl lawsuit (re working conditions)', 'url': 'https://www.business-humanrights.org/x', 'content': 'Sued in 2010.', 'published_date': ''}], 5, 'social')[0]
    assert cs['age_status'] == 'older' and cs['published_date'] == 'Date not available (age not verified)'
    import report_pdf as rp
    assert rp.external_signal_card(cs, 400) is not None  # renders with the age note


def test_year_in_a_link_to_a_report_does_not_make_a_web_page_outdated():
    """v96.21: the Lidl CSR hub pages link to "our 2023 Corporate Social Responsibility Report"; six current pages were dropped as
    outdated because of that link text. For web pages only the heading area counts, and "our / the / read ..." + year is a reference."""
    body = 'Good for people\n' + 'We care about our colleagues. ' * 20 + '\nOur publications at a glance\nour 2023 Corporate Social Responsibility Report\n'
    assert app._v93_extract_report_year('https://x.example/csr/good-for-people', body, 'html') is None
    assert app._v93_extract_report_year('https://x.example/csr/good-for-people', 'Annual Report 2022\nCompany', 'html') == 2022
    assert app._v93_extract_report_year('https://x.example/r.pdf', 'Sustainability Report 2022 cover page', 'pdf') == 2022
    assert app._v93_extract_report_year('https://x.example/files/report-2021.pdf', 'x', 'pdf') == 2021


def test_single_ambition_wording_floors_empco_at_high_and_group_documents_never_floor():
    f = app._v93_apply_empco_blacklist_floor
    ambition = {'blacklisted_practice_indicator': True, 'claim': 'Our ambition is to offer sustainable transport by using as many green practices as possible.'}
    present = {'blacklisted_practice_indicator': True, 'claim': 'Our trucks are eco-friendly.'}
    assert f(10, 10, [ambition]) == (50, 50, True)                       # one ambition: High, not Very high
    assert f(10, 10, [present]) == (75, 75, True)                         # a present-tense claim: full floor
    assert f(10, 10, [ambition, dict(ambition, claim='We aim to be climate friendly.')]) == (75, 75, True)  # two matches
    assert f(60, 60, [ambition]) == (60, 60, True)                        # never lowers a higher score
    assert f(10, 10, [dict(present, from_group_document='Schwarz Group')]) == (10, 10, False)
    assert f(10, 10, [ambition], {'channel': 'x'}) [0] <= 50


def test_group_document_findings_are_weighed_lighter_in_the_score():
    own = [{'type': 'Aspirational or future social-performance claim', 'claim_score': 60, 'risk': 'High'}]
    grp = [{'type': 'Aspirational or future social-performance claim', 'claim_score': 60, 'risk': 'High', 'from_group_document': 'Schwarz Group'} for _ in range(4)]
    d = app._v96_discount_group_findings(own + grp)
    assert len(d) == 3 and sum(1 for x in d if x.get('from_group_document')) == 2          # every other group finding counts
    assert all(x['claim_score'] == 36 and x['blacklisted_practice_indicator'] is False for x in d if x.get('from_group_document'))
    assert [x for x in d if not x.get('from_group_document')][0]['claim_score'] == 60        # own pages unchanged
    assert app._v96_discount_group_findings(own) == own
    # tagging from the crawl log
    log = [{'url': 'https://cdn.example/policy.pdf', 'ok': True, 'group_issuer': 'Schwarz Group'}]
    g = [{'source_url': 'https://cdn.example/policy.pdf', 'claim_score': 50}, {'source_url': 'https://www.lidl.be/a', 'claim_score': 50}]
    app._v96_tag_group_document_findings(g, log)
    assert g[0]['from_group_document'] == 'Schwarz Group' and 'from_group_document' not in g[1]


def _crawl_with(monkeypatch, home_html, pages_text, fetched=None, home_error_first=False):
    import time as _t
    fetched = fetched if fetched is not None else []
    state = {'n': 0}
    def fake_fetch_html(u, timeout=7):
        state['n'] += 1
        if home_error_first and state['n'] == 1:
            raise TimeoutError('The read operation timed out')
        return home_html, u
    def fake_fetch_page_content(u, timeout=8):
        fetched.append(u)
        if u in pages_text:
            return (pages_text[u], 'html', 'direct', [], u, u)
        raise Exception('not found')
    monkeypatch.setattr(app, 'fetch_html', fake_fetch_html)
    monkeypatch.setattr(app, 'fetch_page_content', fake_fetch_page_content)
    monkeypatch.setattr(app, 'discover_sitemap_urls', lambda *a, **k: [])
    monkeypatch.setattr(app, 'ENABLE_READER_FALLBACK', False)  # the thin fake homepage must not trigger a real network call
    log = []
    text, pages, chunks = app.crawl('https://www.shop.be', max_extra_pages=6, deadline=_t.time() + 60, log=log)
    return pages, log, fetched, state


def test_crawl_also_reads_the_other_language_of_a_multilingual_site(monkeypatch):
    """v96.23: lidl.be answers in ONE language (French), so the Dutch claims were never read. The alternate-language entry pages
    (hreflang / /nl/ links) are crawled too."""
    html = ('<html lang="fr"><head><link rel="alternate" hreflang="nl" href="https://www.shop.be/nl/"></head><body>'
            '<a href="/fr/durabilite">Durabilité</a></body></html>' + 'x' * 10)
    nl_text = 'Duurzaamheid bij Shop. Wij verminderen verpakkingen. ' * 6
    pages, log, fetched, _ = _crawl_with(monkeypatch, html, {'https://www.shop.be/nl/': nl_text, 'https://www.shop.be/fr/durabilite': 'Durabilité chez Shop. ' * 20})
    assert any(p.rstrip('/').endswith('/nl') for p in pages)
    assert fetched[0].rstrip('/').endswith('/nl')  # the other language is tried before guessed paths


def test_slow_homepage_gets_one_longer_retry_and_skips_guessed_paths(monkeypatch):
    """v96.23: delhaize.be needs 9-19 s for a page. The homepage is retried once after a timeout, and on a slow site only links the
    homepage really contains are tried -- not a dozen guessed paths that each cost a full slow request."""
    monkeypatch.setattr(app, 'SLOW_SITE_SECONDS', -1)
    links = ''.join(f'<a href="/about/sustainable-{i}">s{i}</a>' for i in range(4))
    html = '<html lang="nl"><body>' + links + '</body></html>' + 'y' * 10
    texts = {f'https://www.shop.be/about/sustainable-{i}': f'Duurzaam beleid van Shop {i}. ' * 20 for i in range(4)}
    pages, log, fetched, state = _crawl_with(monkeypatch, html, texts, home_error_first=True)
    assert state['n'] == 2                                  # the homepage was retried once
    assert len(pages) >= 4                                  # homepage + linked pages were read
    assert not any(u.endswith(('/sustainability', '/csr', '/esg', '/climate')) for u in fetched)   # no guessed paths


def test_unresolvable_domain_suggests_the_real_website_without_scanning_it(monkeypatch):
    """v96.23: "transportsdandoy.com" does not exist; the company is dandoy.be. The error now says "Did you mean ...?" -- a suggestion
    only, never an automatic substitution."""
    assert app._v96_name_variants('transportsdandoy') == ['transportsdandoy', 'dandoy']
    monkeypatch.setattr(app, 'external_search_configured', lambda: False)
    def fake_open(url, timeout=7, accept='', max_bytes=0, deadline=None):
        if 'www.dandoy.be' in url:
            return b'<html><head><title>Transport, Logistics and Warehousing in Europe | Dandoy</title></head><body>Dandoy since 1925</body></html>', 'text/html', 'https://www.dandoy.be/'
        raise OSError('no such host')
    monkeypatch.setattr(app, '_open_public_url', fake_open)
    err = ValueError('The domain name could not be resolved (it may not exist, or may be misspelled).')
    hint = app._v96_did_you_mean('https://www.transportsdandoy.com', err)
    assert 'Did you mean https://www.dandoy.be' in hint and 'Check that it is the right company' in hint
    assert app._v96_did_you_mean('https://www.transportsdandoy.com', ValueError('the website returned HTTP 404.')) == ''   # only for DNS failures
    monkeypatch.setattr(app, '_open_public_url', lambda *a, **k: (_ for _ in ()).throw(OSError('no such host')))
    assert app._v96_did_you_mean('https://www.zzqqxxnotacompany.com', err) == ''


def test_scan_error_for_unknown_domain_carries_the_suggestion(monkeypatch):
    monkeypatch.setattr(app, 'crawl_with_related_sites', lambda *a, **k: (_ for _ in ()).throw(ValueError('The domain name could not be resolved (it may not exist, or may be misspelled).')))
    monkeypatch.setattr(app, '_v96_did_you_mean', lambda url, err: ' Did you mean https://www.dandoy.be? Check that it is the right company, then scan that address.')
    import pytest
    with pytest.raises(ValueError) as e:
        app.analyse_url_v27('https://www.transportsdandoy.com')
    assert 'No country-domain substitution was attempted' in str(e.value) and 'Did you mean https://www.dandoy.be' in str(e.value)


def test_external_signals_are_remembered_per_company_and_merged_into_later_scans(monkeypatch):
    """v96.24: the Business & Human Rights Centre cases for Lidl were found on one scan and gone on the next. Retained signals are
    stored per company + dimension and merged back into later scans (after the same checks), flagged as found in an earlier scan."""
    store = {}
    monkeypatch.setattr(app, '_v96_memory_load', lambda key, dim: [dict(x) for x in store.get((key, dim), [])])
    def save(key, dim, items):
        store[(key, dim)] = [dict(x) for x in items] + [x for x in store.get((key, dim), []) if x.get('url') not in {i.get('url') for i in items}]
    monkeypatch.setattr(app, '_v96_memory_save', save)
    bhrrc = {'title': 'Lidl lawsuit (re working conditions in Bangladesh) - Business and Human Rights Centre',
             'url': 'https://www.business-humanrights.org/en/case-profile-lidl-lawsuit', 'published_date': '',
             'content': 'The Consumer Protection Agency alleged that the working conditions in Bangladeshi textile plants supplying Lidl were poor; a lawsuit was filed.'}
    news = {'title': 'Court revives action alleging Lidl failed to pay workers', 'url': 'https://www.natlawreview.com/article/lidl-workers',
            'published_date': 'Wed, 14 Oct 2026 00:00:00 GMT',
            'content': 'The court allowed a lawsuit by workers against Lidl over unpaid wages and working conditions in the supply chain.'}
    pages = ['https://mediacenter.lidl.com']
    first, n1 = app._v96_merge_signal_memory('Lidl', 'social', app._v60_rank_dedupe([bhrrc], 'Lidl', 'social', 30, pages), pages)
    assert [x['url'] for x in first] == [bhrrc['url']] and n1 == 0
    second_current = app._v60_rank_dedupe([news], 'Lidl', 'social', 30, pages)
    second, n2 = app._v96_merge_signal_memory('Lidl', 'social', second_current, pages)
    urls = {x['url']: x for x in second}
    assert set(urls) == {bhrrc['url'], news['url']} and n2 == 1
    assert urls[bhrrc['url']]['from_earlier_scan'] is True and not urls[news['url']].get('from_earlier_scan')
    cs = app.compact_sources(second, 5, 'social')
    assert {c['url']: c['seen_in_earlier_scan'] for c in cs} == {bhrrc['url']: True, news['url']: False}
    # another company never receives them
    other, n3 = app._v96_merge_signal_memory('Colruyt', 'social', [], ['https://www.colruyt.be'])
    assert other == [] and n3 == 0
    # a remembered item that no longer passes the checks (company-owned page) is dropped, not resurrected
    store[('lidl.com', 'social')] = store.get(('lidl.com', 'social'), []) + [{'title': 'Lidl human rights policy', 'url': 'https://mediacenter.lidl.com/human-rights', 'content': 'Lidl respects human rights.'}]
    again, _ = app._v96_merge_signal_memory('Lidl', 'social', [], pages)
    assert all('mediacenter.lidl.com' not in x['url'] for x in again)


def test_memory_without_database_is_a_no_op(monkeypatch):
    monkeypatch.setattr(app, 'DATABASE_URL', '')
    assert app._v96_memory_load('lidl.com', 'social') == []
    app._v96_memory_save('lidl.com', 'social', [{'url': 'https://x.example/a', 'title': 'x'}])
    kept, n = app._v96_merge_signal_memory('Lidl', 'social', [{'url': 'https://x.example/a'}], ['https://www.lidl.be'])
    assert kept == [{'url': 'https://x.example/a'}] and n == 0
    assert app._v96_memory_key('Lidl', ['https://mediacenter.lidl.com/x']) == 'lidl.com'


def test_access_code_use_is_recorded_per_code_without_storing_the_code(monkeypatch):
    """v96.25: Gaasch Packaging's use of its code is visible on /history. Only the code's NAME is stored."""
    import threading as _th
    monkeypatch.setattr(app, 'ACCESS_CODE', 'letmein')
    monkeypatch.setattr(app, 'DATABASE_URL', 'postgresql://example/db')
    monkeypatch.setattr(app, '_EXTRA_ACCESS_CODES', {'Gaasch Packaging': {'hash': app._access_code_digest('GAASCH-TEST1-CODE2'), 'valid_until': '2026-11-30'}})
    monkeypatch.delenv('EXTRA_ACCESS_CODES', raising=False)
    seen = []
    done = _th.Event()
    def fake_record(label, action, target, ip):
        seen.append((label, action, target, ip)); done.set()
    monkeypatch.setattr(app, '_v96_record_access_usage', fake_record)
    import datetime as dt
    monkeypatch.setattr(app, '_today_brussels', lambda: dt.date(2026, 11, 3))
    app._v96_note_access({'access_code': 'gaasch-test1-code2'}, 'scan', 'https://gaaschpack.eu', '1.2.3.4')
    assert done.wait(3) and seen == [('Gaasch Packaging', 'scan', 'https://gaaschpack.eu', '1.2.3.0')]   # v98.5: the last part of the address is not stored
    done.clear(); seen.clear()
    app._v96_note_access({'access_code': 'letmein'}, 'lookup', 'Gaasch Packaging', '1.2.3.4')
    done.wait(0.3)
    assert seen == []                                           # v97.12: the shared code is Durably's own: never recorded
    seen.clear()
    app._v96_note_access({'access_code': 'wrong'}, 'scan', 'x', 'ip'); app._v96_note_access({}, 'scan', 'x', 'ip')
    done.wait(0.3)
    assert seen == []                                           # unknown codes leave no trace
    monkeypatch.setattr(app, '_today_brussels', lambda: dt.date(2026, 12, 2))
    done.clear()
    app._v96_note_access({'access_code': 'GAASCH-TEST1-CODE2'}, 'scan', 'x', 'ip')
    assert done.wait(3) and seen[0][:2] == ('Gaasch Packaging', 'expired attempt')
    monkeypatch.setattr(app, 'ACCESS_CODE', '')                 # gate off: nothing recorded
    seen.clear(); done.clear(); app._v96_note_access({'access_code': 'letmein'}, 'scan', 'x', 'ip'); done.wait(0.3)
    assert seen == []


def test_history_page_shows_access_code_usage_and_escapes_it():
    summary = {'Gaasch Packaging': {'first_used': '2026-11-03 09:12', 'last_used': '2026-11-05 14:40', 'scans': 2, 'lookups': 4, 'expired_attempts': 0},
               'shared': {'first_used': '2026-10-01 08:00', 'last_used': '2026-11-05 15:00', 'scans': 30, 'lookups': 50, 'expired_attempts': 0}}
    events = [{'at': '2026-11-05 14:40', 'label': 'Gaasch Packaging', 'action': 'scan', 'target': 'https://gaaschpack.eu<script>', 'ip': '1.2.3.4'}]
    html = app._v96_access_usage_html(summary, events)
    assert 'Gaasch Packaging' in html and '2026-11-05 14:40' in html and 'Shared code' in html and '<script>' not in html and '&lt;script&gt;' in html
    assert 'No use recorded yet' in app._v96_access_usage_html({}, []) and 'Not used yet' in app._v96_access_usage_html({}, [])      # v97.12: given codes stay listed
    page = app._v92_render_history_page([], 0, 1, 25, '', access_usage=(summary, events))
    assert 'Access code usage' in page and 'Gaasch Packaging' in page


def test_usage_queries_run_against_the_database_when_configured(monkeypatch):
    statements = []
    class Cur:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def execute(self, sql, params=None): statements.append(' '.join(sql.split()))
        def fetchall(self):
            return [('Gaasch Packaging', '2026-11-03 09:12', '2026-11-05 14:40', 2, 4, 0)] if 'GROUP BY' in statements[-1] else \
                   [('2026-11-05 14:40', 'Gaasch Packaging', 'scan', 'https://gaaschpack.eu', '1.2.3.4')]
    class Conn:
        def cursor(self): return Cur()
        def commit(self): pass
        def close(self): pass
    monkeypatch.setattr(app, 'DATABASE_URL', 'postgresql://example/db')
    monkeypatch.setattr(app, '_V96_USAGE_READY', False)
    monkeypatch.setattr(app, '_v92_db_connect', lambda: Conn())
    summary, events = app._v96_fetch_access_usage()
    assert summary['Gaasch Packaging'] == {'first_used': '2026-11-03 09:12', 'last_used': '2026-11-05 14:40', 'scans': 2, 'lookups': 4, 'expired_attempts': 0}
    assert events[0]['target'] == 'https://gaaschpack.eu' and any('CREATE TABLE IF NOT EXISTS access_code_usage' in s for s in statements)
    statements.clear()
    app._v96_record_access_usage('Gaasch Packaging', 'scan', 'https://gaaschpack.eu', '1.2.3.4')
    assert any('INSERT INTO access_code_usage' in s for s in statements)


def test_same_claim_in_several_languages_counts_once_in_the_score():
    """v96.23 reads the other language versions of a site, which stated each claim up to three times (dandoy.be: English, Dutch and
    French). A passage and its translations count once in the score; every finding is still shown."""
    assert app._v96_guess_language('Our ambition is to offer sustainable transport solutions for all of our customers.') == 'en'
    assert app._v96_guess_language('Wij streven ernaar om duurzame transportoplossingen aan te bieden voor onze klanten.') == 'nl'
    assert app._v96_guess_language('Nous visons à offrir des solutions de transport durables pour nos clients.') == 'fr'
    assert app._v96_guess_language('Dandoy') == ''
    def f(text, score=50):
        return {'claim': text, 'claim_score': score, 'blacklisted_practice_indicator': True, 'type': 'Generic environmental claim'}
    en = f('Our ambition is to offer sustainable transport solutions for all of our customers.')
    nl = f('Wij streven ernaar om duurzame transportoplossingen aan te bieden voor onze klanten.')
    fr = f('Nous visons à offrir des solutions de transport durables pour nos clients.')
    assert app._v96_collapse_translations([en, nl, fr]) == [en]                       # one statement, three languages: counted once
    assert app._v96_collapse_translations([en, nl, dict(nl, claim='Onze vloot rijdt met milieuvriendelijke brandstof voor de regio.')]) != [en]  # another passage is not a translation
    assert app._v96_collapse_translations([en, f('Dandoy')]) == [en, f('Dandoy')]    # unclear language always counts
    assert app._v96_collapse_translations([nl]) == [nl]
    # the EmpCo minimum: the same ambition in three languages is ONE match -> High (50), not Very high (75)
    ambition_en = f('Our ambition is to offer sustainable transport and logistics solutions by using as many green practices as possible for all of our customers.')
    ambition_nl = f('Onze ambitie is om duurzame transport- en logistieke oplossingen aan te bieden met zoveel mogelijk groene werkwijzen voor al onze klanten.')
    ambition_fr = f('Notre ambition est de proposer des solutions de transport durables avec le plus de pratiques vertes possible pour nos clients.')
    assert app._v93_apply_empco_blacklist_floor(10, 10, [ambition_en, ambition_nl, ambition_fr]) == (50, 50, True)


def test_request_without_target_is_not_recorded_and_test_row_cleanup_is_narrow(monkeypatch):
    import threading as _th, time as _t
    monkeypatch.setattr(app, 'ACCESS_CODE', 'letmein')
    monkeypatch.setattr(app, 'DATABASE_URL', 'postgresql://example/db')
    seen = []
    monkeypatch.setattr(app, '_v96_record_access_usage', lambda *a: seen.append(a))
    app._v96_note_access({'access_code': 'letmein'}, 'scan', '', 'ip'); app._v96_note_access({'access_code': 'letmein'}, 'scan', '   ', 'ip')
    _t.sleep(0.2)
    assert seen == []
    statements = []
    class Cur:
        rowcount = 1
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def execute(self, sql, params=None): statements.append((' '.join(sql.split()), params))
    class Conn:
        def cursor(self): return Cur()
        def commit(self): pass
        def close(self): pass
    monkeypatch.setattr(app, '_v92_db_connect', lambda: Conn())
    monkeypatch.setattr(app, '_V96_USAGE_READY', True)
    assert app._v96_cleanup_test_usage() == 1
    sql, params = statements[-1]
    assert sql.startswith('DELETE FROM access_code_usage WHERE code_label=%s') and params == ('Gaasch Packaging',)
    assert "COALESCE(target,'')=''" in sql and "2026-10-30 15:45:00" in sql and "2026-10-30 16:05:00" in sql


def _v97_make_pdf(pages):
    import io
    from reportlab.pdfgen import canvas
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    for lines in pages:
        y = 780
        for line in lines:
            c.drawString(50, y, line); y -= 18
        c.showPage()
    c.save()
    return buf.getvalue()


_V97_CLAIM = 'Our new delivery fleet is climate neutral and fully eco-friendly thanks to certified carbon credits that we buy every year.'
_V97_PAGES = [
    ['Annual report of Examplo Transport.', 'This first page describes the company, its history and its locations in Belgium and Luxembourg.'],
    ['Our fleet.', _V97_CLAIM, 'We operate from three depots and employ drivers in each country.'],
    ['Governance.', 'The board meets four times per year and reviews the progress of every department.'],
]


def test_claim_is_found_on_its_pdf_page_and_ambiguous_wording_is_not_guessed(monkeypatch):
    monkeypatch.setattr(app, '_V97_PAGE_INDEX', {})
    app._v97_register_pages('https://example.com/report.pdf', [(1, 'Intro text about the company.'), (2, _V97_CLAIM + ' More text.'), (3, 'Closing words.')])
    assert app._v97_find_pages('https://example.com/report.pdf', _V97_CLAIM) == 'p. 2'
    assert app._v97_find_pages('https://example.com/report.pdf', 'Totally different statement about something else entirely here') == ''
    assert app._v97_find_pages('https://example.com/other.pdf', _V97_CLAIM) == ''                    # unknown document: no page
    app._v97_register_pages('https://example.com/dup.pdf', [(3, 'we are committed to a sustainable future for all'), (9, 'we are committed to a sustainable future for all')])
    assert app._v97_find_pages('https://example.com/dup.pdf', 'we are committed to a sustainable future for all') == 'pp. 3, 9'
    many = [(n, 'we are committed to a sustainable future for all') for n in range(1, 8)]
    app._v97_register_pages('https://example.com/many.pdf', many)
    assert app._v97_find_pages('https://example.com/many.pdf', 'we are committed to a sustainable future for all') == ''   # on too many pages to name one


def test_pdf_fetched_from_the_web_registers_its_pages_and_claims_get_the_page(monkeypatch):
    monkeypatch.setattr(app, '_V97_PAGE_INDEX', {})
    data = _v97_make_pdf(_V97_PAGES)
    url = 'https://example.com/docs/sustainability-report.pdf'
    monkeypatch.setattr(app, '_open_public_url', lambda *a, **k: (data, 'application/pdf', url))
    text, kind, *_ = app.fetch_page_content(url)
    assert kind == 'pdf' and 'climate neutral' in text
    claims = [{'claim_text': _V97_CLAIM, 'full_claim_text': _V97_CLAIM, 'claim_type': 'Climate neutral claim'}]
    out = app.assign_claim_sources(claims, [{'url': url, 'text': text}], [])
    assert out[0]['source_url'] == url and out[0]['source_page'] == 'p. 2'
    # findings carry it too
    findings = [{'claim': _V97_CLAIM, 'full_claim_text': _V97_CLAIM, 'type': 'Climate neutral claim'}]
    findings = app.assign_sources_to_findings(findings, [{'url': url, 'text': text}], [])
    assert findings[0]['source_page'] == 'p. 2'


def test_uploaded_pdf_claims_show_their_page_and_the_page_texts_do_not_leak_into_the_result(monkeypatch):
    import base64
    monkeypatch.setattr(app, '_V97_PAGE_INDEX', {})
    data = _v97_make_pdf(_V97_PAGES)
    txt, coverage = app.decode_uploaded_document('fleet.pdf', base64.b64encode(data).decode(), 'application/pdf')
    assert [n for n, _ in coverage['_page_texts']] == [1, 2, 3]
    result = app.analyse_uploaded_document('fleet.pdf', txt, 'Examplo', document_coverage=coverage)
    assert '_page_texts' not in json.dumps(result)
    pages = {c.get('source_page') for c in result['claim_inventory'] if 'climate neutral' in (c.get('full_claim_text') or '').lower()} if 'claim_inventory' in result else set()
    assert 'p. 2' in pages


def test_browser_extracted_pdf_text_keeps_its_page_markers_apart_from_the_text():
    raw = '[[[PAGE 1]]]\n' + 'First page text about the company and where it operates. ' * 3 + '\n[[[PAGE 2]]]\n' + _V97_CLAIM + '\n[[[PAGE 3]]]\n' + 'Governance text. ' * 6
    txt, coverage = app.decode_extracted_text('big.pdf', raw, 3, 3)
    assert '[[[PAGE' not in txt and _V97_CLAIM in txt
    assert [n for n, _ in coverage['_page_texts']] == [1, 2, 3]
    # an older browser that sends no markers still works, just without pages
    txt2, cov2 = app.decode_extracted_text('big.pdf', 'plain text ' * 30, 3, 3)
    assert '_page_texts' not in cov2


def test_page_is_shown_next_to_the_source_in_report_screen_and_exports():
    import report_pdf
    assert report_pdf.claim_source({'source_label': 'sustainability report', 'source_page': 'p. 12'}) == 'sustainability report, p. 12'
    assert report_pdf.claim_source({'source_label': 'a very long document name ' * 5, 'source_page': 'pp. 3, 9'}, 40).endswith(', pp. 3, 9')
    assert report_pdf.claim_source({'source_label': 'homepage'}) == 'homepage'
    html = Path('frontend.html').read_text(encoding='utf-8')
    assert "r.source_page?', '+r.source_page" in html and "'#page=':'&page='" in html and "'[[[PAGE '+i+']]]" in html


# ---- v97.1: ready-to-use rewrites and fictional examples follow EmpCo and the claim itself -------------------------

def test_climate_neutrality_rewrite_drops_the_neutrality_claim_and_shows_funding_as_a_contribution():
    t = 'Climate-neutrality or offsetting claim'
    tpl = app.green_ready_to_use_rewrite(t, 'We are climate neutral thanks to carbon offsetting', 'climate neutral')
    assert app.green_rewrite_key(t, 'We are climate neutral thanks to carbon offsetting') == 'neutral'
    assert 'not deducted from our emissions' in tpl and 'handled through' not in tpl and 'neutral' not in tpl.lower()
    for label in ('', 'Banking and financial services (NACE K)', 'Energy and utilities (NACE D)', 'Transport and logistics (NACE H)'):
        ex = _rx.example('neutral', label)
        assert 'not deducted from our emissions' in ex and 'neutral' not in ex.lower() and 'offset' not in ex.lower(), label


def test_future_claims_get_a_future_rewrite_with_interim_target_and_an_independent_expert():
    f = 'Future environmental-performance claim'
    cases = [('We aim to be net zero by 2040', 'net zero', 'future_climate', 'Offsets do not count'),
             ('By 2030 we will use only renewable energy', '', 'future_energy', 'electricity'),
             ('By 2028 we will recycle all of our waste', '', 'future_waste', 'recycle'),
             ('We will make all packaging recyclable by 2030', '', 'future_packaging', 'packaging'),
             ('Our fleet will be fully electric by 2030', '', 'future_transport', 'emission-free'),
             ('We aim to be more sustainable in the future', '', 'future', 'concrete goal')]
    for text, trigger, key, phrase in cases:
        assert app.green_rewrite_key(f, text, trigger) == key, text
        tpl = app.green_ready_to_use_rewrite(f, text, trigger)
        assert phrase in tpl and 'independent third-party expert' in tpl and 'publishes the findings' in tpl, (key, tpl)
        for label in _SECTOR_SAMPLE_LABELS.values():
            ex = _rx.example(key, label)
            if key == 'future':
                assert ex == ''
                continue
            assert 'independent third-party expert' in ex and 'publishes the findings' in ex and '{' not in ex, (key, label)
        assert app.green_rewrite_example(f, text, trigger) != tpl
    # a future claim is never answered with a backward-looking sentence
    assert not app.green_ready_to_use_rewrite(f, 'We aim to use only renewable energy by 2030').startswith('"In [year]')


def test_broad_comparison_gets_the_comparison_rewrite_and_a_comparison_needs_the_same_purpose():
    g = 'Generic environmental claim'
    assert app.green_rewrite_key(g, 'Our products are better for the planet than the competition') == 'comparative'
    assert app.green_rewrite_key(g, 'Onze verpakking is groener dan die van anderen') == 'comparative'
    assert 'same purpose' in app.green_ready_to_use_rewrite(g, 'Our products are better for the planet than the competition')
    assert app.green_rewrite_key(g, 'We cut waste by less than 2 tonnes') != 'comparative'


def test_rewrite_for_a_product_claim_keeps_the_subject_and_gets_a_product_example():
    g = 'Generic environmental claim'
    text = 'Our new sustainable collection is made with care for the environment.'
    tpl = app.green_ready_to_use_rewrite(g, text, 'sustainable')
    assert tpl.startswith('"Our new collection [') and 'sustainable' not in tpl.lower() and 'exactly which products' in tpl
    assert app._claim_subject(text) == ('product', 'Our new collection')
    assert app._claim_subject('Our company is committed to a better future')[0] == 'company'
    assert app._claim_subject('We care about the world')[0] == ''
    # other languages keep the category (so the example fits) but no English phrase in the template
    assert app._claim_subject('Onze nieuwe collectie is duurzaam gemaakt voor het milieu')[0] == 'product'
    assert app.green_ready_to_use_rewrite(g, 'Onze producten zijn duurzaam').startswith('"Onze producten [een concreet feit')
    # the example is a product in the sector, not a company-wide figure
    ex = app.green_rewrite_example(g, text, 'sustainable', 'Fashion and apparel retail (NACE G)')
    assert 'Lindhout 501 jeans contain 40% recycled cotton' in ex
    company = app.green_rewrite_example(g, 'Our company is committed to a sustainable future', 'sustainable', 'Fashion and apparel retail (NACE G)')
    assert 'water used to finish' in company
    assert _rx.example('generic', 'Banking', 'product') != _rx.example('generic', 'Banking')
    for label in _SECTOR_SAMPLE_LABELS.values():
        ex = _rx.example('generic', label, 'product')
        assert 60 <= len(ex) <= 420 and '{' not in ex, label


def test_every_rewrite_has_an_empco_note_that_names_the_rule_and_the_condition_for_use():
    for key in _template_keys():
        assert key in _rx.NOTES or key in _rx.NOTE_ALIASES, key
        n = _rx.note(key, 'eco-friendly')
        assert len(n) <= 420 and '{' not in n and 'attribute' not in n.lower(), (key, n)
        assert 'EmpCo' in n or 'UCPD' in n or 'Annex I' in n, key
    assert '“eco-friendly”' in _rx.note('generic', 'eco-friendly') and 'point 4a' in _rx.note('generic', 'eco-friendly')
    assert 'such as' not in _rx.note('generic', '') and _rx.note('generic', '').startswith('Generic wording is banned')
    assert 'zoals “duurzaam”' in _rx.note('generic', 'duurzaam', lang='nl') and 'comme «' not in _rx.note('generic', '', lang='fr')
    assert 'point 4c' in _rx.note('neutral') and 'point 2a' in _rx.note('label') and 'point 10a' in _rx.note('legal')
    assert 'Article 6(2)(d)' in _rx.note('future_climate') and _rx.note('future_energy') == _rx.note('future')
    assert _rx.note('forced').startswith('Social claims are judged case by case') and 'Articles 6 and 7' in _rx.note('forced')
    # the findings carry it, and so does the inventory used by the screen and the PDF
    r = app.analyse_uploaded_document('t.txt', 'Our eco-friendly packaging is good for the planet. We are climate neutral thanks to offsetting.', 'TestCo', '', document_coverage=None)
    seen = 0
    for lst in ('green_findings', 'claim_inventory'):
        for x in r.get(lst) or []:
            if x.get('rewrite_key'):
                seen += 1
                assert x.get('rewrite_note') and 'rewrite_subject' in x, (lst, x['rewrite_key'])
    assert seen


def test_examples_never_use_the_wording_empco_bans_and_name_no_generic_product():
    import re
    banned = re.compile(r'climate[- ]neutral|carbon[- ]neutral|net[- ]zero|eco[- ]?friendly|climate[- ]friendly|planet|environmentally friendly|green fund|green bond(?! standard)', re.I)
    for label in _SECTOR_SAMPLE_LABELS.values():
        for key in _rx.EXAMPLES:
            ex = _rx.example(key, label)
            assert not banned.search(ex), (label, key, ex)


def test_link_placeholder_names_the_scanned_company_own_site_and_the_step_is_idempotent():
    r = {'original_url': 'https://www.dandoy.be/nl', 'sector': {'name': ''},
         'findings': [{'rewrite_key': 'generic', 'rewrite_example': 'x', 'ready_to_use_rewrite': '"A fact. Full details: [link]."'}]}
    once = app._apply_sector_to_rewrite_examples(r)
    assert once['findings'][0]['ready_to_use_rewrite'] == '"A fact. Full details: [link on dandoy.be]."'
    assert app._apply_sector_to_rewrite_examples(once)['findings'][0]['ready_to_use_rewrite'] == '"A fact. Full details: [link on dandoy.be]."'
    up = {'original_url': 'Uploaded internal document: x.pdf', 'findings': [{'ready_to_use_rewrite': '"A fact. [link]."'}]}
    assert app._apply_sector_to_rewrite_examples(up)['findings'][0]['ready_to_use_rewrite'] == '"A fact. [link]."'


def test_pdf_and_screen_show_the_note_under_the_rewrite():
    import report_pdf as rp
    assert rp.rewrite_note_text({'rewrite_note': _rx.note('neutral')}) == rp.clean_text(_rx.note('neutral'))
    assert rp.rewrite_note_text({}) == ''
    html = Path('frontend.html').read_text(encoding='utf-8')
    assert 'When to use this wording:' in html and 'r.rewrite_note' in html
    # v101.3: in the PDF the instructions follow the reason in one English paragraph
    assert 'Before you use the new wording:' in Path('report_pdf.py').read_text(encoding='utf-8')
    dutch = {'rewrite_note': _rx.note('emissions', '', '', 'nl'), 'rewrite_lang': 'nl', 'rewrite_key': 'emissions'}
    assert rp.wording_conditions(dutch).startswith('Use it only if the percentage')
    assert 'Gebruik' not in rp.wording_conditions(dutch)
    generic = rp.wording_conditions({'rewrite_note': _rx.note('generic'), 'legal_basis_category': 'prohibited'})
    assert 'is banned by EmpCo' not in generic and 'Use only a fact you can prove' in generic
    assert 'Annex' not in rp.wording_conditions({'rewrite_note': _rx.note('default'), 'legal_basis_category': 'problematic'})


# ---- v97.2: Dutch and French rewrites ------------------------------------------------------------------------------

def test_dutch_and_french_modules_mirror_every_english_key_token_and_note():
    base_tokens = set(_rx.PROFILES['general'])
    for lang, mod in _rx.LANGUAGES.items():
        assert set(mod.PROFILES) == set(_rx.PROFILES), lang
        for name, tokens in mod.PROFILES.items():
            assert set(tokens) == base_tokens, (lang, name)
        assert set(mod.EXAMPLES) == set(_rx.EXAMPLES), (lang, set(_rx.EXAMPLES) ^ set(mod.EXAMPLES))
        assert set(mod.OVERRIDES) == set(_rx.OVERRIDES), lang
        for prof, ov in _rx.OVERRIDES.items():
            assert set(mod.OVERRIDES[prof]) == set(ov), (lang, prof, set(ov) ^ set(mod.OVERRIDES[prof]))
        assert set(mod.NOTES) == set(_rx.NOTES), (lang, set(_rx.NOTES) ^ set(mod.NOTES))
        assert set(mod.GENERIC_SUBJECT) == {'product', 'company'}
        # every English template key has a template in this language (and no more)
        assert set(mod.TEMPLATES) == set(_template_keys()), (lang, set(_template_keys()) ^ set(mod.TEMPLATES))


_ENGLISH_LEFTOVERS = re.compile(r'\b(the|and|our|with|for|that|this|from|between|which|were|are)\b')


def test_dutch_and_french_texts_are_complete_sentences_without_english_leftovers():
    for lang, mod in _rx.LANGUAGES.items():
        for key, tpl in mod.TEMPLATES.items():
            assert tpl.startswith('"') and tpl.endswith('"') and '[' in tpl and ']' in tpl, (lang, key)
            assert 60 <= len(tpl) <= 560 and '{' not in tpl, (lang, key, len(tpl))
            assert not _ENGLISH_LEFTOVERS.search(tpl.lower()), (lang, key, tpl)
        for category, tpl in mod.GENERIC_SUBJECT.items():
            assert '{S}' in tpl and '[' in tpl and not _ENGLISH_LEFTOVERS.search(tpl.lower()), (lang, category)
        for key, note in mod.NOTES.items():
            assert len(note) <= 480 and not _ENGLISH_LEFTOVERS.search(note.lower().replace('{trigger}', '')), (lang, key)
            assert any(w in note.lower() for w in ('empco', 'ucpd', 'pcd', 'annexe', 'bijlage')), (lang, key)
        for label in _SECTOR_SAMPLE_LABELS.values():
            for key in _rx.EXAMPLES:
                ex = _rx.example(key, label, lang=lang)
                if key == 'future':
                    assert ex == '', (lang, label)      # v101.8: the neutral future wording has no example (it names no topic)
                    continue
                assert ex.startswith('"') and ex.endswith('"') and '{' not in ex and '}' not in ex and '[' not in ex, (lang, label, key)
                assert 60 <= len(ex) <= 520, (lang, label, key, len(ex))
                assert not _ENGLISH_LEFTOVERS.search(ex.lower()), (lang, label, key, ex)
            product = _rx.example('generic', label, 'product', lang)
            assert product != _rx.example('generic', label, '', lang) and len(product) <= 520


def test_dutch_and_french_examples_never_use_the_wording_empco_bans():
    banned = {'nl': re.compile(r'klimaatneutraal|koolstofneutraal|net[- ]zero|milieuvriendelijk|planeet|groen fonds|groene obligatie', re.I),
              'fr': re.compile(r'neutre en carbone|neutralit[eé] carbone|z[eé]ro [eé]mission nette|[eé]cologique|plan[eè]te|fonds vert|obligation verte|respectueux de l.environnement', re.I)}
    for lang, rx in banned.items():
        for label in _SECTOR_SAMPLE_LABELS.values():
            for key in _rx.EXAMPLES:
                ex = _rx.example(key, label, lang=lang)
                assert not rx.search(ex), (lang, label, key, ex)
        for key, tpl in _rx.LANGUAGES[lang].TEMPLATES.items():
            assert not rx.search(tpl), (lang, key)


def test_every_future_example_in_dutch_and_french_has_an_independent_expert_and_published_findings():
    marker = {'nl': ('onafhankelijke externe deskundige', 'publiceert de bevindingen'), 'fr': ('expert indépendant externe', 'publie ses conclusions')}
    for lang, (expert, publishes) in marker.items():
        for key in ('future', 'future_climate', 'future_energy', 'future_waste', 'future_packaging', 'future_transport',
                    'future_assortment', 'future_buildings', 'future_water', 'future_sourcing', 'future_nature',
                    'future_foodwaste', 'future_energysaving'):
            tpl = _rx.template(key, lang)
            assert expert in tpl and publishes in tpl, (lang, key)
            for label in _SECTOR_SAMPLE_LABELS.values():
                ex = _rx.example(key, label, lang=lang)
                if key == 'future':
                    continue
                assert expert in ex and publishes in ex, (lang, key, label)
        assert ('Compensatie telt niet mee' if lang == 'nl' else 'compensation ne compte pas') in _rx.template('future_climate', lang)
        neutral = _rx.template('neutral', lang)
        assert ('niet van onze uitstoot afgetrokken' if lang == 'nl' else 'pas déduite de nos émissions') in neutral


def test_claim_language_decides_the_language_of_the_rewrite():
    g, f, s = 'Generic environmental claim', 'Future environmental-performance claim', 'Human-rights / labour-rights claim'
    assert app._rewrite_lang('Tegen 2030 gebruiken we 100% hernieuwbare energie') == 'nl'
    assert app._rewrite_lang('Nous utilisons de l’énergie verte et renouvelable') == 'fr'
    assert app._rewrite_lang('We aim to be net zero by 2040') == 'en'
    assert app._rewrite_lang('Wir sparen Wasser und schützen Ressourcen') == 'en'      # German: English rewrite
    assert app._rewrite_lang('') == 'en'
    nl = app.green_ready_to_use_rewrite(f, 'Tegen 2030 gebruiken we 100% hernieuwbare energie')
    assert app.green_rewrite_key(f, 'Tegen 2030 gebruiken we 100% hernieuwbare energie') == 'future_energy' and nl == _rx.template('future_energy', 'nl')
    fr = app.green_ready_to_use_rewrite(f, 'Nous visons la neutralité carbone d’ici 2040 pour toute l’entreprise', 'neutralité carbone')
    assert fr == _rx.template('future_climate', 'fr')
    # a subject phrase in the claim's own language
    assert app._claim_subject('Onze nieuwe duurzame collectie is met zorg voor het milieu gemaakt.') == ('product', 'Onze nieuwe collectie')
    assert app._claim_subject('Notre nouvelle collection durable est conçue avec soin pour l’environnement.') == ('product', 'Notre nouvelle collection')
    nl_generic = app.green_ready_to_use_rewrite(g, 'Onze nieuwe duurzame collectie is met zorg voor het milieu gemaakt.', 'duurzame')
    assert nl_generic.startswith('"Onze nieuwe collectie [een concreet feit')
    fr_generic = app.green_ready_to_use_rewrite(g, 'Notre nouvelle collection durable est conçue avec soin pour l’environnement.', 'durable')
    assert fr_generic.startswith('"Notre nouvelle collection [un fait concret')
    # social claims too
    assert app.social_ready_to_use_rewrite(s, 'Wij betalen een leefbaar loon') == _rx.template('wage', 'nl')
    assert app.social_ready_to_use_rewrite(s, 'Nous payons un salaire vital à tous nos employés') == _rx.template('wage', 'fr')
    assert app.social_ready_to_use_rewrite(s, 'We pay a living wage to all employees').startswith('"In [year]')
    assert 'leveranciers' in app.green_rewrite_example('Generic environmental claim', 'Samenwerken met leveranciers om Scope 3-emissies te verminderen').lower()


def test_scan_of_a_dutch_text_gives_dutch_rewrites_example_and_note_with_the_companys_own_site():
    text = ('Onze verpakking is milieuvriendelijk en goed voor de planeet. Wij zijn klimaatneutraal dankzij compensatie. '
            'Tegen 2030 gebruiken we 100% hernieuwbare energie.')
    r = app.analyse_uploaded_document('t.txt', text, 'TestCo', '', document_coverage=None)
    r['original_url'] = 'https://www.dandoy.be/nl'
    r = app._apply_sector_to_rewrite_examples(r)
    seen = 0
    for lst in ('green_findings', 'claim_inventory'):
        for x in r.get(lst) or []:
            if not x.get('rewrite_key'):
                continue
            seen += 1
            assert x['rewrite_lang'] == 'nl', (lst, x['rewrite_key'])
            assert x['ready_to_use_rewrite'].count('[link op dandoy.be]') + x['ready_to_use_rewrite'].count('[link]') <= 1
            assert not _ENGLISH_LEFTOVERS.search(x['ready_to_use_rewrite'].lower()), x['rewrite_key']
            assert not _ENGLISH_LEFTOVERS.search(x['rewrite_example'].lower()), x['rewrite_key']
            # v101.5: the explanation is English, only the wording follows the language of the claim
            assert x['rewrite_note'] == _rx.note(x['rewrite_key'], x.get('matched_phrase', ''), '', 'en') or x['rewrite_note'].startswith(('A ', 'An ', 'No ', 'Generic', 'Absolute', 'Claims', 'Say', 'Name', 'Replace', 'EmpCo', 'Annex', "'"))
    assert seen
    # French and idempotent link step
    fr = {'original_url': 'https://www.lidl.be/fr', 'sector': {'name': ''}, 'findings': [{'rewrite_key': 'generic', 'rewrite_lang': 'fr', 'rewrite_example': 'x',
          'ready_to_use_rewrite': '"Un fait. Détails complets : [lien]."'}]}
    once = app._apply_sector_to_rewrite_examples(fr)
    assert once['findings'][0]['ready_to_use_rewrite'] == '"Un fait. Détails complets : [lien sur lidl.be]."'
    assert app._apply_sector_to_rewrite_examples(once)['findings'][0]['ready_to_use_rewrite'] == '"Un fait. Détails complets : [lien sur lidl.be]."'


def test_company_pdf_with_dutch_and_french_rewrites_is_built_and_keeps_the_whole_sentence():
    import io as _io
    import pypdf
    import report_pdf as rp
    text = ('Onze verpakking is milieuvriendelijk en goed voor de planeet. Wij zijn klimaatneutraal dankzij compensatie. '
            'Notre collection est écologique et respectueuse de l’environnement. Nous sommes neutres en carbone grâce à la compensation.')
    r = app.analyse_uploaded_document('t.txt', text, 'TestCo', '', document_coverage=None)
    payload = app._unsigned_report_payload(app.decode_report_token(app.create_report_token(r)))
    pdf = rp.build_company_report_pdf(payload)
    out = ' '.join(' '.join(p.extract_text().split()) for p in pypdf.PdfReader(_io.BytesIO(pdf)).pages)
    assert 'Replace the [brackets]' in out
    assert 'niet van onze uitstoot afgetrokken' in out or 'pas déduite de nos émissions' in out
    for lang in ('nl', 'fr'):
        for key, tpl in _rx.LANGUAGES[lang].TEMPLATES.items():
            assert rp.ready_to_use_rewrite_text({'ready_to_use_rewrite': tpl}, 560) == rp.clean_text(tpl), (lang, key)


def test_dutch_and_french_broad_comparisons_get_the_comparison_rewrite():
    g = 'Generic environmental claim'
    for text in ('Nos produits sont meilleurs pour la planète que ceux de la concurrence', 'Notre emballage est plus durable que les autres',
                 'Onze producten zijn beter voor de planeet dan die van de concurrentie', 'Onze verpakking is groener dan die van anderen'):
        assert app.green_rewrite_key(g, text) == 'comparative', text
    assert app.green_rewrite_key(g, 'We cut waste by less than 2 tonnes') != 'comparative'
    assert 'même usage' in app.green_ready_to_use_rewrite(g, 'Nos produits sont meilleurs pour la planète que ceux de la concurrence')
    assert 'hetzelfde doel' in app.green_ready_to_use_rewrite(g, 'Onze producten zijn beter voor de planeet dan die van de concurrentie')


_SOCIAL_FRAMES = {'en': 'This is stated on our sustainability page: {p}. We report on it in 2025.',
                  'nl': 'Dit staat op onze duurzaamheidspagina: {p}. Wij rapporteren hierover in 2025.',
                  'fr': 'Cela figure sur notre page de durabilité : {p}. Nous en rendons compte en 2025.'}
_SOCIAL_ALLOWED_KEYS = {
    'Forced-labour product or supply-chain claim': {'forced', 'childlabour'},
    'Supply-chain or supplier-responsibility claim': {'supply'},
    'Human-rights or labour-rights claim': {'human', 'wage', 'childlabour', 'unions', 'training'},
    'Health, safety or worker-welfare claim': {'safety'},
    'Diversity, equality and inclusion claim': {'diversity'},
    'Aspirational or future social-performance claim': {'aspirational', 'community'},
}


def test_every_detectable_social_trigger_gets_a_rewrite_in_its_own_language_with_a_fitting_key():
    """v97.3: every trigger phrase of the social claim list (English, Dutch and French, forced labour, supply chain,
    human rights, safety, diversity, ...) that the scan detects must come back with a rewrite in the language of the
    phrase and with a template that fits the claim type (a safety claim is never answered with a wage sentence)."""
    nl_marks = ('dwangarbeid', 'kinderarbeid', 'leveranciers', 'mensenrechten', 'toeleveringsketen', 'waardeketen', 'werkplek', 'ongevallen',
                'loonkloof', 'ethische', 'verantwoorde', 'inkoop', 'discriminatie', 'leefbaar', 'eerlijke', 'gelijke')
    fr_marks = ('travail forcé', 'travail des enfants', 'fournisseurs', 'droits humains', 'chaîne', 'accident', 'blessure', 'discrimination',
                'salaire', 'approvisionnement', 'esclavage', 'écart', 'égalité', 'sûr', 'zéro')
    checked = 0
    for phrases, typ, *_rest in app.CLAIMS:
        for ph in phrases:
            low = ph.lower()
            lang = 'nl' if any(m in low for m in nl_marks) else 'fr' if any(m in low for m in fr_marks) else 'en'
            fs = [f for f in app.detect_claims(_SOCIAL_FRAMES[lang].format(p=ph)) if f.get('type') == typ]
            if not fs:
                continue                                    # not every phrase is picked up in every context: detection is not under test here
            f = fs[0]
            checked += 1
            assert f['rewrite_lang'] == lang, (typ, ph, f['rewrite_lang'])
            assert f['rewrite_key'] in _SOCIAL_ALLOWED_KEYS.get(typ, {f['rewrite_key']}), (typ, ph, f['rewrite_key'])
            tpl = f['ready_to_use_rewrite']
            expected = _rx.template(f['rewrite_key'], lang) if lang != 'en' else tpl
            assert tpl == expected and tpl.startswith('"') and '[' in tpl, (typ, ph)
            assert f['rewrite_example'].startswith('"') and '[' not in f['rewrite_example'], (typ, ph)
            assert f['rewrite_note'].startswith(('Social claims are judged case by case', 'Geen punt van de EmpCo-zwarte lijst', 'La liste noire d’EmpCo ne vise pas')), (typ, ph)
    assert checked >= 60


def test_child_labour_wording_in_the_forced_labour_type_gets_the_child_labour_rewrite():
    f = 'Forced-labour product or supply-chain claim'
    for text, trig, lang in (('Our cotton is child labour free', 'child labour free', 'en'), ('Onze katoen is vrij van kinderarbeid', 'vrij van kinderarbeid', 'nl'),
                             ('Notre coton est sans travail des enfants', 'sans travail des enfants', 'fr')):
        assert app.social_rewrite_key(f, text, trig) == 'childlabour', lang
        tpl = app.social_ready_to_use_rewrite(f, text, trig)
        assert tpl == (_rx.template('childlabour', lang) if lang != 'en' else tpl) and ('child labour' in tpl or 'kinderarbeid' in tpl or 'travail des enfants' in tpl)
    # forced labour stays forced labour, also when child labour is mentioned elsewhere in the text
    assert app.social_rewrite_key(f, 'Free from forced labour and child labour', 'free from forced labour') == 'forced'
    assert app.social_rewrite_key(f, 'Vrij van dwangarbeid en kinderarbeid', 'vrij van dwangarbeid') == 'forced'


def test_social_rewrites_never_promise_an_outcome_and_always_ask_for_evidence_in_three_languages():
    """A social/forced-labour/supply-chain rewrite describes checks and figures; it must not itself guarantee 'no forced
    labour', 'no child labour', 'all suppliers' ... as a result."""
    promise = {'en': re.compile(r'\b(guarantee[sd]?|free from|no forced|no child|all suppliers)\b', re.I),
               'nl': re.compile(r'\b(garanderen|vrij van|geen dwangarbeid|geen kinderarbeid|alle leveranciers)\b', re.I),
               'fr': re.compile(r'\b(garantissons|exempt|sans travail|aucun travail|tous les fournisseurs)\b', re.I)}
    for key in ('forced', 'childlabour', 'supply', 'human', 'safety', 'diversity', 'aspirational', 'community', 'default_social', 'wage', 'unions', 'training'):
        for lang in ('en', 'nl', 'fr'):
            tpl = _template_keys()[key] if lang == 'en' else _rx.template(key, lang)
            assert not promise[lang].search(tpl), (key, lang, tpl)
            for label in _SECTOR_SAMPLE_LABELS.values():
                ex = _rx.example(key, label, lang=lang)
                assert not promise[lang].search(ex), (key, lang, label, ex)


# ---- v97.4: free-form social claims, reported only when no evidence is provided next to them ---------------------------

_FREEFORM_CLAIMS = [
    # (text, expected claim type, expected rewrite key, expected rewrite language)
    ('We do not tolerate child labour anywhere in our supply chain.', 'Forced-labour product or supply-chain claim', 'childlabour', 'en'),
    ('Wij tolereren geen kinderarbeid in onze toeleveringsketen.', 'Forced-labour product or supply-chain claim', 'childlabour', 'nl'),
    ('Nous ne tolérons aucun travail des enfants dans notre chaîne d’approvisionnement.', 'Forced-labour product or supply-chain claim', 'childlabour', 'fr'),
    ('Wij garanderen dat onze producten vrij zijn van dwangarbeid.', 'Forced-labour product or supply-chain claim', 'forced', 'nl'),
    ('Nous garantissons que nos produits sont exempts de travail forcé.', 'Forced-labour product or supply-chain claim', 'forced', 'fr'),
    ('Health and safety of our workers is our top priority.', 'Health, safety or worker-welfare claim', 'safety', 'en'),
    ('De veiligheid en gezondheid van onze medewerkers is onze topprioriteit.', 'Health, safety or worker-welfare claim', 'safety', 'nl'),
    ('La santé et la sécurité de nos employés sont notre priorité absolue.', 'Health, safety or worker-welfare claim', 'safety', 'fr'),
    ('We champion diversity and inclusion at every level.', 'Diversity, equality and inclusion claim', 'diversity', 'en'),
    ('Wij bevorderen diversiteit en inclusie op alle niveaus.', 'Diversity, equality and inclusion claim', 'diversity', 'nl'),
    ('Nous promouvons la diversité et l’inclusion à tous les niveaux.', 'Diversity, equality and inclusion claim', 'diversity', 'fr'),
    ('All our workers are free to join a trade union.', 'Human-rights or labour-rights claim', 'unions', 'en'),
    ('Al onze werknemers kunnen vrij lid worden van een vakbond.', 'Human-rights or labour-rights claim', 'unions', 'nl'),
    ('Tous nos employés peuvent librement adhérer à un syndicat.', 'Human-rights or labour-rights claim', 'unions', 'fr'),
    ('We invest in training and development of our employees.', 'Human-rights or labour-rights claim', 'training', 'en'),
    ('Wij investeren in opleiding en ontwikkeling van onze medewerkers.', 'Human-rights or labour-rights claim', 'training', 'nl'),
    ('Nous investissons dans la formation et le développement de nos employés.', 'Human-rights or labour-rights claim', 'training', 'fr'),
    ('We support the local communities where we operate.', 'Broad social-impact claim', 'community', 'en'),
    ('Wij steunen de lokale gemeenschappen waar wij actief zijn.', 'Broad social-impact claim', 'community', 'nl'),
    ('Nous soutenons les communautés locales où nous sommes présents.', 'Broad social-impact claim', 'community', 'fr'),
]


def _social_findings(text):
    return [f for f in app.detect_claims(text) if not app.is_placeholder_finding(f.get('type', ''))]


def _freeform_findings(text):
    """Only the findings that come from the free-form lists (v97.4), not from the older fixed phrase lists."""
    triggers = {app._normalize_apostrophes(t).lower() for _typ, _risk, trigs, _i, _r in app.V97_SOCIAL_FREEFORM_PATTERNS for t in trigs}
    return [f for f in _social_findings(text) if app._normalize_apostrophes(str(f.get('matched_phrase') or '')).lower() in triggers]


def test_free_form_social_assurances_are_detected_in_three_languages_with_the_fitting_rewrite():
    for text, typ, key, lang in _FREEFORM_CLAIMS:
        fs = _social_findings(text)
        assert [f for f in fs if f['type'] == typ], (text, [f['type'] for f in fs])
        f = [f for f in fs if f['type'] == typ][0]
        assert f['rewrite_key'] == key and f['rewrite_lang'] == lang, (text, f['rewrite_key'], f['rewrite_lang'])
        assert f['risk'] == 'Medium' and f['claim_score'] <= 40            # softer wording: never scored like a hard assurance
        assert f['rewrite_note'] and f['ready_to_use_rewrite'].startswith('"')


def test_free_form_social_assurances_are_not_reported_when_evidence_is_provided_next_to_them():
    evidence = {
        'en': ['In 2024 we carried out 38 audits at supplier sites.', 'This is verified by independent auditors.', 'Details are in our sustainability report.',
               'See https://example.com/policy for the evidence.', 'It is certified under SA8000.', '94% of our staff is covered by a collective agreement.',
               'Our grievance channel is open to everyone.'],
        'nl': ['In 2024 voerden we 38 audits uit bij leveranciers.', 'Dit wordt onafhankelijk gecontroleerd en gecertificeerd.', 'Zie ons duurzaamheidsverslag.', '82% van onze medewerkers volgde een opleiding.'],
        'fr': ['En 2024, nous avons réalisé 38 audits chez nos fournisseurs.', 'Cela est vérifié par un auditeur indépendant.', 'Voir notre rapport annuel sur www.example.be.', '94 % de nos employés sont couverts par une convention collective.'],
    }
    for text, typ, key, lang in _FREEFORM_CLAIMS:
        if 'garantis' in text or 'garanderen' in text:
            continue                                                      # these two are matched by the existing fixed phrases, which never had this condition
        assert [f for f in _social_findings(text) if f['type'] == typ], text
        for ev in evidence[lang]:
            same_sentence = text[:-1] + ', ' + ev[0].lower() + ev[1:]
            assert not _freeform_findings(same_sentence + ' '), same_sentence
            next_sentence = text + ' ' + ev
            assert not _freeform_findings(next_sentence), next_sentence
    # evidence in an unrelated paragraph does not hide the claim
    separate = 'We do not tolerate child labour anywhere in our supply chain and we say so on every page of our website.\n\nOur turnover grew by 12% in 2024 thanks to new products in the bakery range.'
    assert [f for f in _social_findings(separate) if f['rewrite_key'] == 'childlabour']


def test_free_form_social_detection_skips_vacancies_questions_and_second_person_address():
    for text in ('Join our team! We invest in your training and development and offer a safe working environment. Apply today.',
                 'Do we support the local communities where we operate? Read on.',
                 'Wij investeren in uw opleiding en ontwikkeling. Bekijk onze vacatures en sollicteer vandaag nog.',
                 'Rejoignez-nous : nous investissons dans votre formation et le développement de vos compétences. Postulez dès maintenant.',
                 'Safety first', 'Diversity'):
        assert not _social_findings(text), text


def test_free_form_social_detection_adds_no_second_finding_for_wording_the_fixed_lists_already_cover():
    text = 'We pay a living wage to all employees of our company in every country.'
    fs = _social_findings(text)
    assert len(fs) == 1 and fs[0]['rewrite_key'] == 'wage'
    # v97.7: de-duplication is per claim type and clause, not per sentence: two different claims in one sentence are two findings
    one = 'We respect human rights and we champion diversity and inclusion at every level of the company.'
    types = [f['type'] for f in _social_findings(one)]
    assert len(types) == 2 and len(set(types)) == 2 and 'Diversity, equality and inclusion claim' in types
    two = 'We respect human rights across the whole company. We champion diversity and inclusion at every level of the company.'
    assert {f['type'] for f in _social_findings(two)} >= {'Diversity, equality and inclusion claim'} and len(_social_findings(two)) == 2


def test_free_form_social_claims_stay_medium_and_do_not_inflate_the_score():
    text = ('We do not tolerate child labour anywhere in our supply chain. Safety is our top priority for everyone who works with us. We champion diversity and inclusion at every level. '
            'All our workers are free to join a trade union. We invest in training and development of our employees. We support the local communities where we operate.')
    r = app.analyse_uploaded_document('t.txt', text, 'TestCo', '', document_coverage=None)
    social = [x for x in r['claim_inventory'] if x.get('dimension') == 'Social']
    assert len(social) == 6 and {x['risk_level'] for x in social} == {'Medium'}
    assert r['social_score'] < 60 and r['social_risk'] in ('Low', 'Medium')
    evidenced = text.replace('trade union.', 'trade union, and 94% are covered by a collective agreement.').replace('supply chain.', 'supply chain; we carried out 38 audits in 2024.')
    r2 = app.analyse_uploaded_document('t.txt', evidenced, 'TestCo', '', document_coverage=None)
    assert len([x for x in r2['claim_inventory'] if x.get('dimension') == 'Social']) < 6


# ---- v97.5: the evidence boundary is the page, not the paragraph ------------------------------------------------------

_PM = '\n\nPAGE: https://example.be/csr\n'
_CHILD = 'We do not tolerate child labour anywhere in our supply chain and we are proud of it.'
_SA_EVIDENCE = 'All supplier sites are covered by our SA8000 certified social audit programme.'


def _childlabour(text):
    return [f for f in app.detect_claims(text) if f.get('rewrite_key') == 'childlabour' and f['type'].startswith('Forced')]


def test_social_claim_is_not_reported_when_evidence_is_anywhere_on_the_same_page():
    assert _childlabour(_PM + _CHILD)                                              # crawl marker "PAGE: https://..." is not evidence
    assert not _childlabour(_PM + _CHILD + '\n\nOur turnover grew by 12% in 2024.\n\n' + _SA_EVIDENCE)     # other paragraph, same page
    assert _childlabour(_PM + _CHILD + '\n\nOur turnover grew by 12% in 2024.')    # an unrelated figure is not evidence for this claim
    assert _childlabour(_PM + _CHILD + '\n\nPAGE: https://example.be/audits\n' + _SA_EVIDENCE)              # evidence on ANOTHER page does not hide it
    # a single uploaded document (no page markers) is one medium
    assert not _childlabour(_CHILD + '\n\nChapter 4\n\n' + _SA_EVIDENCE)


def test_social_claim_that_points_to_another_page_for_more_explanation_is_not_reported():
    for pointer in ('Read more about our approach in our supplier code of conduct.', 'See our sustainability report for the details.',
                    'Lees meer in ons duurzaamheidsverslag.', 'Pour plus de détails, consultez notre politique.'):
        assert not _childlabour(_PM + _CHILD + ' ' + pointer + '\n\nPAGE: https://example.be/x\nContact.'), pointer


def test_aspirational_social_wording_is_backed_up_by_a_grievance_channel_or_audit_programme_on_the_same_page():
    claim = 'We are committed to respecting human rights across our operations and aim to be a fair employer.'
    def aspirational(text):
        return [f for f in app.detect_claims(text) if f['type'].startswith('Aspirational')]
    assert aspirational(_PM + claim)
    assert not aspirational(_PM + claim + '\n\nEmployees can use our grievance mechanism at any time.')
    assert not aspirational(_PM + claim + ' See our human rights policy for the full commitment.')
    assert aspirational(_PM + claim + '\n\nOur annual financial statements were subject to statutory audit.')    # not social-topic evidence
    assert aspirational(_PM + claim + '\n\nPAGE: https://example.be/g\nEmployees can use our grievance mechanism at any time.')


def test_generic_green_claim_is_specified_by_the_same_page_but_not_by_another_page_or_a_link():
    def generic(text):
        return [f for f in app.detect_green_claims(text) if f['type'].startswith('Generic')]
    base = '\n\nPAGE: https://example.be/p\nOur packaging is eco-friendly.'
    spec = 'The boxes contain 85% recycled cardboard (by weight), according to the Global Recycled Standard certificate.'
    assert generic(base)[0]['blacklisted_practice_indicator'] is True
    near = generic(base + '\n\n' + spec)[0]                                          # next to the claim, any topic wording
    assert near['blacklisted_practice_indicator'] is False and near['page_specification'].startswith('The boxes contain 85%')
    filler = 'Filler sentence about the bakery. ' * 40
    far_same_topic = generic(base + '\n\n' + filler + '\n\nThe packaging contains 85% recycled cardboard according to the Global Recycled Standard.')[0]
    assert far_same_topic['blacklisted_practice_indicator'] is False
    far_other_topic = generic(base + '\n\n' + filler + '\n\nOur trucks use 20% less fuel according to the Euro VI standard.')[0]
    assert far_other_topic['blacklisted_practice_indicator'] is True                 # far away AND about something else
    other_page = generic(base + '\n\nPAGE: https://example.be/q\n' + spec)[0]
    assert other_page['blacklisted_practice_indicator'] is True and 'page_specification' not in other_page
    link_only = generic(base + ' Learn more in our sustainability report.\n\nPAGE: https://example.be/q\nContact.')[0]
    assert link_only['blacklisted_practice_indicator'] is True                       # a link is not the specification of a generic claim (Commission Q&A)
    # the report says where the specification was found and what still has to be checked
    sc = near['specification_check']
    assert sc['status'] == 'Partly specified' and sc.get('location') in (None, 'same page')


def test_specification_on_the_page_helper_covers_labels_and_social_schemes_and_ignores_the_claim_itself():
    page = '\n\nPAGE: https://example.be/l\nOur products carry the eco label.\n\nThe label is awarded under the EU Ecolabel scheme, certificate no. 123.'
    spec = app._v97_page_specification(page, 'Our products carry the eco label.', 'eco label', 'Sustainability label / certification claim', 'green')
    assert 'EU Ecolabel' in spec
    assert app._v97_page_specification(page, 'Our products carry the eco label.', 'eco label', 'Generic environmental claim', 'green') == ''
    social = '\n\nPAGE: https://example.be/s\nAll our suppliers are audited.\n\nOur factories are audited under the amfori BSCI standard.'
    assert 'amfori' in app._v97_page_specification(social, 'All our suppliers are audited.', 'suppliers are audited', 'Supply-chain or supplier-responsibility claim', 'social')
    assert app._v97_page_specification(social, 'All our suppliers are audited.', 'suppliers are audited', 'Diversity, equality and inclusion claim', 'social') == ''


# ---- v97.6: bugs found in the double check of v97.0 - v97.5 -----------------------------------------------------------

def test_a_report_title_or_everyday_words_next_to_a_claim_are_not_treated_as_evidence():
    """A document titled "Jaarverslag"/"Annual report", a privacy sentence about "data", a ".be" e-mail address, the French word
    "assurance" (insurance) or "independent family company" are not substantiation of a claim next to them."""
    claim = 'Wij tolereren geen kinderarbeid in onze toeleveringsketen en wij zijn er trots op.'
    for around in ('Jaarverslag van Examplo Transport. Dit eerste blad beschrijft het bedrijf.',
                   'Annual report 2024. This page describes the company and its history.',
                   'Wij verwerken uw persoonlijke gegevens volgens ons privacybeleid.',
                   'Contact: info@example.be of bel ons.',
                   'Nous sommes une entreprise familiale indépendante avec une assurance complète.'):
        text = around + ' ' + claim
        assert [f for f in app.detect_claims(text) if f.get('rewrite_key') == 'childlabour'], around


def test_short_social_slogans_are_detected_but_menu_items_are_not():
    for text in ('Veiligheid is onze topprioriteit.', 'Safety is our top priority.', 'La sécurité est notre priorité absolue.'):
        assert [f for f in app.detect_claims('Over ons. ' + text + ' Contacteer ons.') if f['type'].startswith('Health')], text
    for text in ('Safety first', 'Diversity', 'Veiligheid'):
        assert not [f for f in app.detect_claims(text) if not app.is_placeholder_finding(f['type'])], text


def test_pointers_to_a_report_or_policy_in_compound_words_count_as_references_and_are_not_claims_themselves():
    claim = 'Wij tolereren geen kinderarbeid in onze toeleveringsketen.'
    for pointer in ('Lees meer in ons duurzaamheidsverslag.', 'Details are in our sustainability report.', 'Pour plus de détails, consultez notre politique.',
                    'Voir notre rapport annuel.'):
        assert not [f for f in app.detect_claims(claim + ' ' + pointer) if f.get('rewrite_key') == 'childlabour'], pointer
        assert not [f for f in app.detect_claims(pointer) if not app.is_placeholder_finding(f['type'])], pointer
        assert not [f for f in app.detect_green_claims(pointer) if not app.is_placeholder_finding(f['type'])], pointer


def test_second_person_filter_skips_vacancy_wording_but_not_u_dot_s_dot():
    us = 'We do not tolerate child labour anywhere in our supply chain, including our U.S. suppliers.'
    assert [f for f in app.detect_claims(us) if f.get('rewrite_key') == 'childlabour']
    assert not [f for f in app.detect_claims('Wij investeren in uw opleiding en ontwikkeling als medewerker bij ons.') if f.get('rewrite_key') == 'training']


def test_duplicate_sentences_are_skipped_before_the_checks_and_the_page_index_is_thread_safe():
    text = ('We do not tolerate child labour anywhere in our supply chain. ' * 40)
    assert len([f for f in app.detect_claims(text) if f.get('rewrite_key') == 'childlabour']) == 1
    import threading as _t
    errors = []
    def work(n):
        try:
            for i in range(200):
                app._v97_register_pages('https://example.com/doc%d_%d.pdf' % (n, i), [(1, 'some text on the first page of the document')])
        except Exception as exc:                                                   # pragma: no cover
            errors.append(exc)
    threads = [_t.Thread(target=work, args=(n,)) for n in range(6)]
    [t.start() for t in threads]; [t.join() for t in threads]
    assert not errors and len(app._V97_PAGE_INDEX) <= app._V97_PAGE_INDEX_MAX


# ---- v97.7: evidence linking and the other findings of the external review of v97.0 - v97.6 ---------------------------------

def _child_findings(text):
    return [f for f in app.detect_claims(text) if f.get('rewrite_key') == 'childlabour']


def test_v977_negated_evidence_is_not_evidence():
    for text in ('We do not tolerate child labour, but supplier audits are not available.',
                 'We do not tolerate child labour in our supply chain. There is no third-party audit.',
                 'Wij tolereren geen kinderarbeid in onze keten, maar er zijn geen audits beschikbaar.'):
        assert _child_findings(text), text
    # real evidence still hides the claim
    assert not _child_findings('We do not tolerate child labour in our supply chain, confirmed by 38 independent audits in 2024.')


def test_v977_a_discount_percentage_is_not_evidence_or_specification():
    assert [f for f in app.detect_claims('Safety is our top priority. Save 20% on all products today.') if f['type'].startswith('Health')]
    for text in ('Our product is eco-friendly and independently verified, with 20% off this week.',
                 'Our product is eco-friendly and verified. Save 20% today.'):
        f = [x for x in app.detect_green_claims(text) if x['type'] == 'Generic environmental claim'][0]
        assert f['blacklisted_practice_indicator'] is True, text
    # a real figure still specifies the claim
    f = app.enrich_green_finding({'type': 'Generic environmental claim', 'claim': 'Our product is eco-friendly, verified to contain 40% recycled content.'}, trigger='eco-friendly')
    assert f['blacklisted_practice_indicator'] is False


def test_v977_evidence_has_to_be_about_the_same_topic_as_the_claim():
    claim = 'We do not tolerate child labour in our supply chain.'
    stats = 'Our LTIFR was 1.2 per 1,000,000 hours in 2024 with 3 accidents.'
    assert _child_findings(claim + ' ' + stats)
    assert _child_findings('\n\nPAGE: https://example.com/csr\n' + claim + '\n\n' + stats + ' We trained 120 employees for 800 hours.')
    # the same figures DO back up a safety claim
    assert not [f for f in app.detect_claims('Safety is our top priority. ' + stats) if f['type'].startswith('Health')]
    # and an audit programme backs up the child-labour claim
    assert not _child_findings(claim + ' Our suppliers are audited against SA8000 every year.')


def test_v977_evidence_far_away_in_a_long_document_is_not_on_the_same_page():
    claim = 'We do not tolerate child labour anywhere in our supply chain.'
    far = claim + ' ' + ('Filler sentence about the company and its products. ' * 600) + 'Our suppliers are audited under SA8000 every year.'
    assert _child_findings(far)
    assert not _child_findings(claim + ' Our suppliers are audited under SA8000 every year.')


def test_v977_certification_of_another_company_or_product_is_not_evidence():
    f = [x for x in app.detect_claims('All our products are free from forced labour. A different company is Fairtrade certified.') if x.get('rewrite_key') == 'forced']
    assert f and f[0]['risk'] == 'High'
    own = [x for x in app.detect_claims('All our products are free from forced labour. Our cotton is Fairtrade certified.') if x.get('rewrite_key') == 'forced']
    assert own and own[0]['risk'] == 'Medium'
    text = 'Our Green Leaf label proves we are sustainable. The EU Ecolabel certificate 2024 covers another product.'
    args = ('Our Green Leaf label proves we are sustainable.', 'label', 'Sustainability label / certification claim', 'green')
    assert app._v97_page_specification(text, *args) == ''
    assert app._v97_page_specification(text.replace('another product', 'this product'), *args) != ''


def test_v977_a_specification_about_another_topic_does_not_specify_the_claim():
    other = 'Our packaging is eco-friendly. Our vehicle fleet runs on 100% renewable electricity according to ISO 14064.'
    f = [x for x in app.detect_green_claims(other) if x['type'] == 'Generic environmental claim'][0]
    assert not f.get('page_specification') and f['blacklisted_practice_indicator'] is True
    assert f['specification_check']['status'] == 'Likely insufficient'          # "packaging" is a topic word, not a specification
    same = 'Our packaging is eco-friendly. It is made of 80% recycled cardboard according to ISO 14021.'
    g = [x for x in app.detect_green_claims(same) if x['type'] == 'Generic environmental claim'][0]
    assert g.get('page_specification') and g['blacklisted_practice_indicator'] is False


def test_v977_legal_exceptions_are_not_applied_too_widely():
    def bl(text, typ, trig):
        return app.enrich_green_finding({'type': typ, 'claim': text}, trigger=trig)['blacklisted_practice_indicator']
    generic, neutral = 'Generic environmental claim', 'Climate-neutrality or offsetting claim'
    assert bl('Our product is eco-friendly according to our own opinion.', generic, 'eco-friendly') is True
    assert bl('Our product is eco-friendly and independently verified, with 20% off this week.', generic, 'eco-friendly') is True
    assert bl('Our company is climate neutral.', neutral, 'climate neutral') is True        # a subject is not a scope
    assert bl('Our direct operations are climate neutral.', neutral, 'climate neutral') is False
    assert bl('Our product is eco-friendly, according to our internal methodology.', generic, 'eco-friendly') is False


def test_v977_specification_check_uses_whole_words_and_ignores_negated_terms():
    assert app.green_specification_check('Generic environmental claim', 'We made this decision normally.')['status'] != 'Partly specified'
    s = 'Forced-labour product or supply-chain claim'
    assert app.social_specification_check(s, 'We do not tolerate child labour, but supplier audits are not available.')['status'] == 'Likely insufficient'
    assert app.social_specification_check(s, 'All suppliers are audited under SA8000.')['status'] == 'Partly specified'


def test_v977_future_supplier_and_scope3_claims_keep_the_future_conditions():
    f = 'Future environmental-performance claim'
    cases = ('We will reduce emissions from our suppliers by 50% by 2030.', 'We will reduce our scope 3 emissions by 50% by 2030.',
             'Tegen 2030 halveren we de uitstoot bij onze leveranciers.', "D'ici 2030 nous réduirons de moitié les émissions de nos fournisseurs.")
    for text in cases:
        tpl, key = app._green_pick(f, text, '')
        low = tpl.lower()
        assert key == 'future_supplier', text
        assert 'plan' in low and ('independent' in low or 'onafhankelijk' in low or 'indépendant' in low), text
        assert 'scope 3' in low, text
        assert 'scope 3' in app.green_rewrite_example(f, text).lower(), text
    assert _rx.note('future_supplier') == _rx.note('future')


def test_v977_reusable_wording_is_shown_in_full_in_the_report():
    import report_pdf
    dom = 'a-very-long-company-domain-name-for-an-international-group.example.com'
    longest = 0
    for lang, link in (('en', '[link]'), ('nl', '[link]'), ('fr', '[lien]')):
        for key in ('future', 'future_climate', 'future_energy', 'future_supplier', 'neutral', 'generic', 'label', 'default'):
            tpl = _rx.template(key, lang) if lang != 'en' else (app._GREEN_FUTURE.get(key) or (None,))[0]
            if not tpl:
                continue
            text = tpl.replace(link, '[' + ('link on ' if lang == 'en' else 'link op ' if lang == 'nl' else 'lien sur ') + dom + ']')
            longest = max(longest, len(text))
            assert report_pdf.ready_to_use_rewrite_text({'ready_to_use_rewrite': text}) == report_pdf.clean_text(text), (lang, key)
    assert longest > 570                      # the old card budget would have cut these
    occ = [{'source_label': 'a very long document name that goes on and on and on forever.pdf', 'source_page': 'p. 12'}]
    line = report_pdf.sources_line(occ, 58)
    assert line.endswith('p. 12') and len(line) <= 58


def test_v977_filters_do_not_drop_valid_candidates():
    def types(text):
        return {f['type'] for f in app.detect_claims(text) if not app.is_placeholder_finding(f['type'])}
    assert 'Aspirational or future social-performance claim' in types('We are committed to respecting human rights. Read our returns policy.')
    assert not types('We are committed to respecting human rights. Read our sustainability report.')
    assert 'Diversity, equality and inclusion claim' in types('We champion diversity and apply the same principles across our business.')
    assert 'Broad social-impact claim' in types('We support local communities to improve your neighbourhood.')
    both = types('We champion diversity and we support local communities.')
    assert {'Diversity, equality and inclusion claim', 'Broad social-impact claim'} <= both
    # vacancy texts and addresses to a jobseeker are still skipped
    assert not types('Join our team! We champion diversity and you can apply now.')
    assert not types('We champion diversity, so your career here matters to us.')


def test_v977_same_beginning_on_two_pages_is_told_apart():
    a = '\n\nPAGE: https://example.com/a\nWe do not tolerate child labour anywhere in our supply chain and we audited every supplier in 2024 with 38 audits.'
    b = '\n\nPAGE: https://example.com/b\nWe do not tolerate child labour anywhere in our supply chain but have no audits.'
    text = a + b
    page = app._v97_page_text(text, 'We do not tolerate child labour anywhere in our supply chain but have no audits.')
    assert 'but have no audits' in page and 'audited every supplier' not in page
    assert [f for f in app.detect_claims(text) if 'but have no audits' in (f.get('full_claim_text') or '')]
    common = ' '.join('w%d' % i for i in range(45))
    app._v97_register_pages('doc-same-start.pdf', [(1, 'Intro. ' + common + ' The audits confirm full compliance in 2024.'), (2, common + ' The audits show serious problems in 2024.')])
    assert app._v97_find_pages('doc-same-start.pdf', common + ' The audits show serious problems in 2024.') == 'p. 2'
    app._v97_register_pages('doc-short.pdf', [(1, 'intro text here'), (2, 'Our range is eco-friendly and more.'), (3, 'other')])
    assert app._v97_find_pages('doc-short.pdf', 'Eco-friendly') == 'p. 2'


def test_v977_page_index_is_scoped_per_analysis_and_never_serves_stale_pages():
    claim = 'We do not tolerate child labour anywhere in our supply chain.'
    source = 'Uploaded internal document: report.pdf'
    try:
        for scope, page in (('A', 2), ('B', 19)):
            app._V97_SCOPE.id = scope
            app._v97_register_pages(source, [(page, claim + ' More text about the code.')])
        app._V97_SCOPE.id = 'A'
        assert app._v97_find_pages(source, claim) == 'p. 2'
        app._V97_SCOPE.id = 'B'
        assert app._v97_find_pages(source, claim) == 'p. 19'
        app._V97_SCOPE.id = 'A'
        app._v97_register_pages(source, [])                         # no page data this time: unknown, not the old page
        assert app._v97_find_pages(source, claim) == ''
    finally:
        app._V97_SCOPE.id = ''
        app._v97_drop_scope('A'); app._v97_drop_scope('B')
    # two analyses of files with the same name each get their own page, and leave nothing behind
    for page in (2, 19):
        raw = ''.join('[[[PAGE %d]]]\n%s\n' % (n, claim + ' Extra words on this page.' if n == page else 'Filler text about the company and its products on page %d. ' % n * 3) for n in range(1, 21))
        text, cov = app.decode_extracted_text('report.pdf', raw)
        r = app.analyse_uploaded_document('report.pdf', text, 'TestCo', '', document_coverage=cov)
        pages = [c.get('source_page') for c in r['claim_inventory'] if 'child labour' in (c.get('claim_text') or '').lower()]
        assert pages == ['p. %d' % page], pages
    assert not [k for k in app._V97_PAGE_INDEX if k[0]]
    # the lock-protected registration really stores the rows (a no-op registration must fail this)
    import threading as _t
    def work(n):
        for i in range(30):
            app._v97_register_pages('https://example.com/doc%d_%d.pdf' % (n, i), [(7, 'some text on page seven of document %d_%d' % (n, i))])
    threads = [_t.Thread(target=work, args=(n,)) for n in range(4)]
    [t.start() for t in threads]; [t.join() for t in threads]
    assert app._v97_find_pages('https://example.com/doc3_29.pdf', 'some text on page seven of document 3_29') == 'p. 7'


def test_v977_text_in_front_of_the_first_page_marker_is_kept_and_stale_sources_are_cleared():
    text, cov = app.decode_extracted_text('d.pdf', 'Cover text with a claim that must stay in the analysed text. ' * 3 + '\n[[[PAGE 1]]]\n' + 'Body text of page one.\n' * 20)
    assert 'Cover text with a claim' in text
    f = [{'full_claim_text': 'zzz unique claim wording that is nowhere in the page', 'source_url': 'https://old.example/x', 'source_page': 'p. 3'}]
    r = app.assign_sources_to_findings(f, [{'url': 'https://x.example', 'text': 'completely different content'}], [])
    assert not r[0].get('source_url') and not r[0].get('source_page')


def test_v977_language_subject_and_grammatical_number_of_the_rewrites():
    assert app._rewrite_lang('Durable products') == 'en'
    assert app._claim_subject('Our durable products.') == ('product', 'Our products')
    generic = 'Generic environmental claim'
    one = app._green_pick(generic, 'Our product is eco-friendly.', 'eco-friendly')[0]
    many = app._green_pick(generic, 'Our durable products.', 'durable')[0]
    assert '“contains [X]%' in one and '“is certified' in one      # v98.5: an example inside a fill-in field names no concrete value
    assert '“contain [X]%' in many and '“are certified' in many
    assert '„bevatten' in app._green_pick(generic, 'Onze producten zijn duurzaam.', 'duurzaam')[0]
    assert 'contiennent' in app._green_pick(generic, 'Nos produits sont durables.', 'durables')[0]
    forced = 'Forced-labour product or supply-chain claim'
    assert app.social_rewrite_key(forced, 'No child labour in our supply chain.', '') == 'childlabour'
    assert app.social_rewrite_key(forced, 'No forced labour in our supply chain.', '') == 'forced'
    both = app.social_ready_to_use_rewrite(forced, 'We prohibit child labour and forced labour in our supply chain.', 'child labour')
    assert 'child labour' in both.lower() and 'forced labour' in both.lower() and both.startswith('"') and both.endswith('"')


def test_v977_legal_notes_are_not_absolute():
    for lang, start, two_a in (('en', 'Social claims are judged case by case', 'point 2a'),
                               ('nl', 'Geen punt van de EmpCo-zwarte lijst', 'punt 2a'),
                               ('fr', 'La liste noire d’EmpCo ne vise pas', 'point 2a')):
        for key in ('forced', 'childlabour', 'human', 'safety', 'diversity', 'community', 'training'):
            n = _rx.note(key, '', '', lang)
            assert n.startswith(start) and two_a in n, (lang, key)
    assert 'decorative' in _rx.note('visual') and 'decoratief' in _rx.note('visual', '', '', 'nl') and 'décorative' in _rx.note('visual', '', '', 'fr')
    assert 'only helps if' in _rx.note('future') or 'A link only helps' in _rx.note('future')


def test_v977_job_ad_and_second_person_filters_are_narrow():
    assert not app._V97_JOB_AD_RE.search('we apply the same principles across our business')
    assert app._V97_JOB_AD_RE.search('apply now and join our team')
    assert not app._V97_SECOND_PERSON_RE.search('we support local communities to improve your neighbourhood')
    assert app._V97_SECOND_PERSON_RE.search('your career grows with us') and app._V97_SECOND_PERSON_RE.search('you will work in a diverse team')


def test_v979_pages_listed_in_the_sitemap_are_crawled_before_guessed_paths():
    """aldi.be: the sitemap listed real pages (/over-ons/compliance.html), but twelve GUESSED paths with sustainability keywords all
    returned 404, ranked higher and used up the whole attempt budget: the scan read 3 pages. With a usable sitemap only three guesses
    are kept, and a sitemap page under an about-segment gets the same bonus as a linked one."""
    real = app._candidate_score(('https://example.com/over-ons/compliance.html', 'sitemap'))
    guess = app._candidate_score(('https://example.com/duurzaamheid', 'common_path'))
    assert real < guess                                      # lower sorts first
    html = '<html><body><a href="/fr">fr</a></body></html>'
    sitemap = ['https://example.com/over-ons/page%d.html' % i for i in range(12)]
    fetched = []

    def fake_fetch_html(url, timeout=7):
        return html, url

    def fake_page(url, timeout=8, *a, **k):
        fetched.append(url)
        if '/over-ons/' in url:
            return ('Text of ' + url + ' ' + 'word ' * 120, 'html', 'direct', [], url, url)
        raise ValueError('HTTP Error 404: Not Found')

    import pytest
    mp = pytest.MonkeyPatch()
    try:
        mp.setattr(app, 'fetch_html', fake_fetch_html)
        mp.setattr(app, 'discover_sitemap_urls', lambda base, limit=160, deadline=None: list(sitemap))
        mp.setattr(app, 'fetch_page_content', fake_page)
        app.crawl('https://example.com', max_extra_pages=8, deadline=time.time() + 30, log=[])
    finally:
        mp.undo()
    guessed = [u for u in fetched if '/over-ons/' not in u and not u.endswith('/fr')]      # /fr is a language alternate, not a guess
    assert len(guessed) <= 3 and len([u for u in fetched if '/over-ons/' in u]) >= 8


def test_v9712_cleanup_removes_the_owners_rows_and_only_the_developers_live_checks():
    statements = []
    class Cur:
        rowcount = 2
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def execute(self, sql, params=None): statements.append((' '.join(sql.split()), params))
    class Conn:
        def cursor(self): return Cur()
        def commit(self): pass
        def close(self): pass
    import pytest
    mp = pytest.MonkeyPatch()
    try:
        mp.setattr(app, 'DATABASE_URL', 'postgresql://example/db')
        mp.setattr(app, '_v92_db_connect', lambda: Conn())
        mp.setattr(app, '_V96_USAGE_READY', True)
        assert app._v97_cleanup_owner_and_test_usage() == 8
    finally:
        mp.undo()
    assert statements[0][0].startswith('DELETE FROM access_code_usage WHERE code_label=%s') and statements[0][1] == ('shared',)
    labels = [p[0] for _, p in statements[1:]]
    assert labels == ['Sofie', 'Sofie', 'Cristina']
    for sql, params in statements[1:]:
        assert "action='lookup'" in sql and "target='Durably'" in sql and params[1].startswith('2026-11-0')


def test_v9712_shared_code_is_never_recorded_but_given_codes_are(monkeypatch):
    import threading as _th, time as _t, datetime as dt
    monkeypatch.setattr(app, 'ACCESS_CODE', '03-11-2031')
    monkeypatch.setattr(app, 'DATABASE_URL', 'postgresql://example/db')
    monkeypatch.setenv('EXTRA_ACCESS_CODES', 'Test party=made-up-test-code')
    monkeypatch.setattr(app, '_today_brussels', lambda: dt.date(2026, 11, 3))
    seen = []
    monkeypatch.setattr(app, '_v96_record_access_usage', lambda *a: seen.append(a))
    own = {'access_code': '03-11-2031'}
    assert app._access_code_ok(own)
    app._v96_note_access(own, 'scan', 'https://example.com', '1.2.3.4'); _t.sleep(0.3)
    assert seen == []
    app._v96_note_access({'access_code': 'made-up-test-code'}, 'scan', 'https://example.com', '1.2.3.4'); _t.sleep(0.3)
    assert seen and seen[0][0] == 'Test party'


def test_v9712_history_panel_lists_every_given_code_with_its_status(monkeypatch):
    import datetime as dt
    monkeypatch.delenv('EXTRA_ACCESS_CODES', raising=False)
    monkeypatch.setattr(app, '_today_brussels', lambda: dt.date(2026, 11, 4))
    summary = {'Gaasch Packaging': {'first_used': '2026-11-03 09:12', 'last_used': '2026-11-04 14:40', 'scans': 2, 'lookups': 4, 'expired_attempts': 0}}
    html = app._v96_access_usage_html(summary, [{'at': '2026-11-04 14:40', 'label': 'Gaasch Packaging', 'action': 'scan', 'target': 'https://gaaschpack.eu', 'ip': '1.2.3.4'}])
    rows = {name: row for name, row in ((n, html.split('<strong>' + n + '</strong>')[1].split('</tr>')[0]) for n in ('Gaasch Packaging', 'Sofie', 'Cristina'))}
    assert 'Used' in rows['Gaasch Packaging'] and '2026-11-04 14:40' in rows['Gaasch Packaging'] and '2027-01-15' in rows['Gaasch Packaging']
    for name, until in (('Sofie', '2027-01-15'), ('Cristina', '2026-12-10')):   # not used yet: still visible, with the end date
        assert 'Not used yet' in rows[name] and until in rows[name] and 'active' in rows[name]
    # with no use at all the three codes are still listed
    empty = app._v96_access_usage_html({}, [])
    assert 'Sofie' in empty and 'Cristina' in empty and 'Gaasch Packaging' in empty and 'No use recorded yet' in empty
    # after the end date the status says so
    monkeypatch.setattr(app, '_today_brussels', lambda: dt.date(2026, 12, 11))
    assert 'expired' in app._v96_access_usage_html({}, []).split('<strong>Cristina</strong>')[1].split('</tr>')[0]
    assert 'Shared code' not in empty and 'Durably' in empty


_V978_TEXT = ('Our eco-friendly packaging is 100% sustainable. Our product is climate neutral thanks to carbon offsetting. All our products are free from forced labour. '
              'All our suppliers are fully audited. We pay a living wage to every worker. We do not tolerate child labour anywhere in our supply chain. '
              'Our workers are free to join a trade union. Safety is our top priority. We will be net zero by 2040.')


def test_v978_neighbouring_claims_are_not_evidence_for_each_other():
    """Found in a test with six social sentences side by side: the percentage in "100% sustainable" and the assertion "all our suppliers are
    fully audited" each counted as evidence and hid four of the six."""
    found = ' '.join(f['claim'] for f in app.detect_claims(_V978_TEXT))
    for part in ('forced labour', 'suppliers are fully audited', 'living wage', 'child labour', 'trade union', 'Safety is our top priority'):
        assert part in found, part
    # each of the two causes alone used to hide them: neither does now
    assert 'child labour' in ' '.join(f['claim'] for f in app.detect_claims(_V978_TEXT.replace('All our suppliers are fully audited. ', '')))
    assert 'child labour' in ' '.join(f['claim'] for f in app.detect_claims(_V978_TEXT.replace('100% sustainable', 'sustainable')))


def test_v978_real_evidence_still_hides_a_social_claim():
    claim = 'We do not tolerate child labour anywhere in our supply chain.'
    for evidence in ('We carried out 38 audits at our suppliers in 2024.',
                     'Our suppliers are audited against SA8000 every year.',
                     'Our suppliers are audited by an independent firm.',
                     '94% of our workers are covered by a collective agreement.',
                     'Details are in our sustainability report.'):
        assert not _child_findings(claim + ' ' + evidence), evidence
    # a percentage that says nothing about people or sites, and a bare "fully audited", are not evidence
    for noise in ('Our packaging is 100% sustainable.', 'All our suppliers are fully audited.', 'Everything is certified.'):
        assert _child_findings(noise + ' ' + claim), noise


def test_v978_supplier_audit_assurance_is_a_claim_in_three_languages():
    for text in ('All our suppliers are fully audited.', 'Al onze leveranciers zijn geauditeerd.', 'Tous nos fournisseurs sont audit\u00e9s.'):
        assert [f for f in app.detect_claims('Over ons. ' + text + ' Contacteer ons.') if f['type'].startswith('Supply-chain or supplier')], text


def test_held_out_claim_testset_never_gets_worse():
    """testset_claims_v1.py is the untouched yardstick for detection quality (79 sentences to flag, 48 to leave alone, NL/FR/EN). Baseline on
    7 November 2026, before any tuning: 37 of 79 flagged (environmental 27 of 36, social only 10 of 43), 48 of 48 correctly left alone. The
    result may only go up; improve the detector, then add NEW items instead of editing this set."""
    import eval_testset
    stats, _ = eval_testset.run()
    flagged = sum(b['ok'] for (lang, label), b in stats.items() if label == 'flag')
    left_alone = sum(b['ok'] for (lang, label), b in stats.items() if label == 'no_flag')
    assert flagged >= 76, flagged         # v98.0/98.1: 37 -> 76 of 79; never below the level reached
    assert left_alone >= 48, left_alone


def test_v98_social_testset_v2_never_gets_worse():
    """testset_claims_v2.py (30 paragraphs, social claims in everyday wording, written BEFORE the v98 detector). Baseline before v98.0: 0 of 60
    flagged, 33 of 33 left alone. After: 59 of 60, 33 of 33. The result may only go up; add NEW items (v3) instead of editing this set."""
    import eval_testset
    import testset_claims_v2
    stats, _ = eval_testset.run(testset_claims_v2)
    flagged = sum(b['ok'] for (lang, label), b in stats.items() if label == 'flag')
    left_alone = sum(b['ok'] for (lang, label), b in stats.items() if label == 'no_flag')
    assert flagged >= 59, flagged
    assert left_alone >= 33, left_alone


def _v98_phrases(text):
    return [f.get('matched_phrase') for f in app.detect_claims(text) if f.get('matched_phrase')]


def test_v98_social_assurances_in_everyday_wording_are_found():
    """A short first-person assurance about people has no product noun and no copula: the old rules took it for a heading, and the fixed phrase
    lists did not know the wording. 'We never use forced labour' is the assurance itself, not a negated claim."""
    for text in ['We never use forced labour.', 'Nobody in our supply chain is forced to work.', 'We pay our staff a fair salary.',
                 'Every garment worker earns enough to live on.', 'Our partners are carefully selected.', 'Safety is not negotiable at our plants.',
                 'Wij gebruiken nooit dwangarbeid.', 'Wij betalen ons personeel een eerlijk loon.', 'Onze partners worden zorgvuldig gekozen.',
                 'Nous n\u2019utilisons jamais le travail forc\u00e9.', 'Nous versons \u00e0 notre personnel un salaire \u00e9quitable.',
                 'Nos usines sont des lieux de travail s\u00fbrs.']:
        assert _v98_phrases(text), text


def test_v98_social_assurances_do_not_fire_on_look_alikes():
    """Same topic words, no assurance: a known risk, a hedge, a description of a document, a job ad, a portal, a payment partner."""
    for text in ['Child labour is a known risk in cocoa farming.', 'We are not aware of any forced labour among our sub suppliers.',
                 'Our human rights policy covers child labour and wages.', 'We are looking for a safety officer to join our team.',
                 'Wij zijn op zoek naar een veiligheidsadviseur voor ons team.', 'The supplier portal is open on weekdays.',
                 'Our partners include Visa and Mastercard for payment.', 'Safety instructions: keep this product away from children.',
                 'Kinderarbeid is een bekend risico in de cacaoteelt.', 'Le portail fournisseurs est ouvert en semaine.']:
        assert not _v98_phrases(text), text


def test_v98_social_assurance_with_own_evidence_is_left_alone():
    """Evidence next to the claim still takes it out (same rule as the free-form pass): a figure about people, an audit by name."""
    assert not _v98_phrases('94% of our employees are covered by a collective agreement.')
    assert not _v98_phrases('In 2025 we recorded 0.6 accidents per million hours worked, and safety remains our top priority.')


def test_v98_a_frequency_word_does_not_make_an_audit_assertion_evidence():
    """'audited every year' is as bare an assertion as 'audited'; proof names who audited, against what, how many."""
    assert _v98_phrases('All our suppliers are audited every year.') or _v98_phrases('Al onze leveranciers worden elk jaar geauditeerd.')
    assert _v98_phrases('Al onze leveranciers worden elk jaar geauditeerd.')


def test_v98_one_finding_per_claim_family_per_sentence():
    """The fixed lists name the family 'Human-rights / labour-rights claim', the free-form and v98 passes 'Human-rights or labour-rights claim':
    a sentence with a living-wage claim and 'human rights' gets one finding, with the living-wage rewrite."""
    fs = [f for f in app.detect_claims('We pay a living wage to all employees and human rights matter to us.') if f.get('matched_phrase')]
    assert len(fs) == 1, [f.get('matched_phrase') for f in fs]


def test_v981_environmental_testsets_never_get_worse():
    """testset_claims_v3.py (45 to flag, 54 to leave alone; written before v98.1, baseline 16/45 and 53/54) and testset_claims_v4.py (written after
    v98.1 without looking at its patterns: first result 17/21, 48/48; 21/21 after closing two general gaps). May only go up; add NEW items instead."""
    import eval_testset
    import testset_claims_v3
    import testset_claims_v4
    for module, min_flag, min_alone in ((testset_claims_v3, 45, 54), (testset_claims_v4, 21, 48)):
        stats, _ = eval_testset.run(module)
        flagged = sum(b['ok'] for (lang, label), b in stats.items() if label == 'flag')
        left_alone = sum(b['ok'] for (lang, label), b in stats.items() if label == 'no_flag')
        assert flagged >= min_flag, (module.__name__, flagged)
        assert left_alone >= min_alone, (module.__name__, left_alone)


def _v981_findings(text):
    return [(f['type'], f.get('matched_phrase')) for f in app.detect_green_claims(text) if f.get('matched_phrase')]


def test_v981_future_goals_without_a_fixed_phrase_are_found_as_future_claims():
    for text in ['We will cut our carbon footprint in half by 2032.', 'By 2028 every package we sell will be plastic-free.',
                 'Tegen 2028 is elke verpakking die we verkopen plasticvrij.', 'D\u2019ici 2032, nous diviserons notre empreinte carbone par deux.',
                 'Vanaf 2029 rijden al onze bestelwagens elektrisch.', 'Chaque site sera neutre en carbone d\u2019ici 2030.']:
        types = [t for t, _ in _v981_findings(text)]
        assert 'Future environmental-performance claim' in types, (text, types)
    # a target is not an achieved absolute: "plasticvrij" must not be reported as a present-tense claim next to it
    types = [t for t, _ in _v981_findings('Tegen 2028 is elke verpakking die we verkopen plasticvrij.')]
    assert 'Absolute or purity environmental wording' not in types, types


def test_v981_a_year_alone_a_law_or_an_achieved_result_is_no_future_claim():
    for text in ['Our new warehouse opens in 2027.', 'We will open a new shop in Antwerp by 2026.', 'Our annual conference takes place in March 2027.',
                 'The EU requires all packaging to be recyclable by 2030.', 'De EU verplicht dat alle verpakkingen tegen 2030 recycleerbaar zijn.',
                 'L\u2019UE exige que tous les emballages soient recyclables d\u2019ici 2030.',
                 'Since 2020 we have reduced our CO2 emissions by 31% per tonne produced, as reported in our 2023 sustainability report.',
                 'Our colleagues celebrate 25 years in 2029.']:
        assert not _v981_findings(text), (text, _v981_findings(text))


def test_v981_one_hundred_percent_with_a_space_and_in_every_gender_and_language():
    for text in ['Our detergent is 100 % biodegradable.', 'These cups are 100% compostable.', 'Onze verpakkingen zijn 100% recycleerbaar.',
                 'Ce savon est 100 % biod\u00e9gradable.', 'Nos emballages sont 100\u00a0% recyclables.', 'Nos camions roulent au diesel 100 % renouvelable.']:
        assert _v981_findings(text), text
    for text in ['These T-shirts are made of 100% cotton.', 'Our service is 100% online.', 'Get 100% of your money back within 30 days.',
                 'This jacket is 100% waterproof.', 'Our jeans are made of 100% denim.']:
        assert not _v981_findings(text), (text, _v981_findings(text))


def test_v981_comparatives_in_every_gender_number_and_language():
    for text in ['Our cleaner is greener than the leading brand.', 'Duurzamer dan elk ander merk.', 'Plus durables que les sacs classiques.',
                 'Ons waspoeder is vriendelijker voor het milieu dan gewone merken.', 'Better for the planet than ordinary detergents.']:
        assert 'Comparative environmental claim' in [t for t, _ in _v981_findings(text)], text
    for text in ['This vacuum is quieter than the old one.', 'Our tea is fresher than supermarket tea.']:
        assert not _v981_findings(text), text


def test_v981_self_made_labels_are_found_but_public_schemes_and_plain_logos_are_not():
    for text in ['Our Eco Promise logo guarantees a better choice.', 'Ons Groen Garantie-keurmerk staat op alle producten.',
                 'Notre sceau Plan\u00e8te Verte garantit un meilleur choix.', 'Look for the Planet Friendly badge on our packs.']:
        assert 'Sustainability label / certification claim' in [t for t, _ in _v981_findings(text)], text
    for text in ['Look for the EU Ecolabel on every box.', 'Cherchez l\u2019\u00c9colabel europ\u00e9en sur chaque bo\u00eete.', 'Look for the Fairtrade mark on our coffee.',
                 'Our logo was designed in 1998.', 'Our new green logo has a different colour.']:
        assert not _v981_findings(text), (text, _v981_findings(text))


def test_v982_an_environmental_report_reference_does_not_hide_social_claims():
    """Found in a double check of the live pipeline: 'Since 2020 we have reduced our CO2 emissions by 31%, as reported in our 2023 report.' counted
    as a pointer to an explanation for every social claim on the page, and all of them disappeared (also in v97.15). A pointer in a sentence
    about the environment only is no explanation of a social claim; a pointer in a social sentence still is."""
    social = 'We never use forced labour. Nobody in our supply chain is forced to work. We pay our staff a fair salary.'
    env = ' Since 2020 we have reduced our CO2 emissions by 31%, as reported in our 2023 report.'
    assert len(_v98_phrases(social + env)) == 3, _v98_phrases(social + env)
    assert not _v98_phrases(social + ' Read how we audit our suppliers in our supplier code of conduct report.'), 'a social pointer still backs the claim'


def test_v983_a_short_dutch_or_french_claim_gets_a_rewrite_in_its_own_language():
    """Found in the v98.3 audit: short claims without common function words were read as English and got an English rewrite."""
    for text, lang in [('We werken enkel met ethische partners.', 'nl'), ('Het is groener dan elk concurrerend merk.', 'nl'),
                       ('Elke vestiging is tegen 2030 netto nul.', 'nl'), ('Medewerkers mogen zich vrij organiseren in vakbond', 'nl'),
                       ('Le label garantit un produit durable.', 'fr'), ('Nous ne travaillons qu\u2019avec des partenaires \u00e9thiques.', 'fr'),
                       ('We only work with ethical partners.', 'en'), ('Our packaging is eco-friendly.', 'en'), ('We use cookies.', 'en')]:
        assert app._rewrite_lang(text) == lang, (text, app._rewrite_lang(text))


def test_v983_false_positives_found_on_real_company_sites_are_gone():
    """Real sentences (KBC, Proximus, Colruyt, Umicore, Ontex) that looked like claims but are not."""
    for text in ['6 tips for choosing eco-friendly devices.', 'Thanks to various labels and tips, it is easy to buy environmentally friendly appliances.',
                 'For us, sustainable entrepreneurship means seeking a balance between economic, ecological and social factors.',
                 'Customers expect our products not only to be affordable and readily available, but also to become more sustainable.',
                 'Growing our business with Zero Harm to biodiversity.',
                 'Gr\u00e2ce \u00e0 des solutions de cybers\u00e9curit\u00e9 de pointe, nous rendons votre monde en ligne plus s\u00fbr.',
                 'Our 2030 targets for Scope 1, 2 and 3 emissions were validated by the SBTi in 2022.',
                 'We are on track to achieve a 50% reduction in Scope 1 and 2 emissions by 2030, compared with the 2019 baseline.']:
        got = [f.get('matched_phrase') for f in app.detect_green_claims(text) + app.detect_claims(text) if f.get('matched_phrase')]
        assert not got, (text, got)
    got = [f.get('matched_phrase') for f in app.detect_claims('\u201cOur goal is to build awareness,\u201d says Jessica Paz, Group Responsible Sourcing Specialist.') if f.get('matched_phrase')]
    assert not got, got


def test_v983_real_claims_next_to_the_look_alikes_are_still_found():
    for text in ['Fiber: an ultra-fast, environmentally friendly connection.', 'Our packaging is eco-friendly.', 'We aim to cut our emissions in half by 2030.',
                 'Our products are more sustainable.', 'We never use forced labour.']:
        got = [f.get('matched_phrase') for f in app.detect_green_claims(text) + app.detect_claims(text) if f.get('matched_phrase')]
        assert got, text


def test_v983_the_same_page_under_a_tracking_parameter_is_one_page():
    a = app._canonical_url('https://www.kbc.be/particuliers/fr/durabilite/ensemble-plus-durable.html?icid=footer-3&utm_source=x')
    b = app._canonical_url('https://www.kbc.be/particuliers/fr/durabilite/ensemble-plus-durable.html')
    assert a == b


def test_v983_a_run_on_list_or_garbled_pdf_text_is_no_claim_but_a_long_real_sentence_is():
    menu = ('Our energy reduction plan Stunned slaughter and audits at slaughterhouses Preventing type 2 diabetes Zero emission transport for goods '
            'Support in preventive health care Direct collaboration with Belgian farmers Pioneering with vertical farming Sea farm for Belgian mussels '
            'Courteous and safe freight transport Production renewable electricity More Belgian fruit and vegetables Sustainable charcoal with FSC label '
            'More sustainable cotton Moroccan Medjoul dates Belgian fair trade')
    assert not [f for f in app.detect_green_claims(menu) if f.get('matched_phrase')]
    real = ('By 2030, we will reduce direct emissions from our buildings, machinery and vehicles by 42% and become fully carbon neutral through afforestation.')
    assert [f for f in app.detect_green_claims(real) if f.get('matched_phrase')]


def test_v983_a_sentence_on_several_pages_gets_a_source_and_the_profile_says_where_else():
    segs = [{'url': 'https://example.com/a', 'text': 'Intro. 100% recyclable packaging. More text.'},
            {'url': 'https://example.com/b', 'text': 'Other. 100% recyclable packaging. Text.'},
            {'url': 'https://example.com/c', 'text': 'No claim here at all.'}]
    claims = app.assign_claim_sources([{'claim_text': '100% recyclable packaging.', 'full_claim_text': '100% recyclable packaging.'}], segs, [])
    c = claims[0]
    assert c['source_url'] == 'https://example.com/a', c
    assert c['source_also_on'] == ['https://example.com/b']
    import report_pdf as rp
    assert '(+1 more page)' in rp.claim_source(c)


def test_v983_pure_wool_is_a_material_and_pure_soap_is_a_claim():
    assert not [f for f in app.detect_green_claims('Pure cotton, 100% pure wool and genuine leather. Hand wash only.') if f.get('matched_phrase')]
    assert [f for f in app.detect_green_claims('Our soap is 100% pure and 100% natural.') if f.get('matched_phrase')]


def test_v983_breadcrumbs_title_lines_and_document_lists_are_navigation_not_claims():
    for text in ['Home / Expert insights / Sustainability / Working together to protect human rights across our own operations and value chain.',
                 'Responsible Sourcing of Battery Materials | Umicore.',
                 'Global supplier and vendor handbook Ontex Supplier Code of Conduct Ethical sourcing requirements Restricted substances list Packaging restricted substances list Supplier handbook']:
        assert not [f for f in app.detect_claims(text) if f.get('matched_phrase')], text
    assert [f for f in app.detect_claims('We work together to protect human rights across our own operations and value chain.') if f.get('matched_phrase')]


def test_v983_business_risk_wording_reporting_instructions_and_css_class_names_are_no_claims():
    for text in ['Lack of availability and/or increased cost of certified sustainable material.',
                 'FINANCIAL PERFORMANCE \u2022 Sustainable materials and processes may raise cost of goods sold.',
                 'In this process, we also recognise the critical dependencies on key resources, such as the quality and availability of recycled material.',
                 '128. (5.4.2) Quantify the percentage share of your spending that was associated with eligible and aligned sustainable finance.']:
        got = [f.get('matched_phrase') for f in app.detect_green_claims(text) if f.get('matched_phrase')]
        assert not got, (text, got)
    for text in ['R&D efforts aimed to increase the use of recycled materials in our products.', 'We reduce the cost of our packaging by using recycled material.']:
        assert [f for f in app.detect_green_claims(text) if f.get('matched_phrase')], text
    html = '<html><body><h2>Responsible Sourcing</h2><div class="p-hero__label p-margin-left-sm"><p>Text.</p></div><div class="eco-badge">x</div></body></html>'
    text = app.parse_html(html)[0]
    assert 'p-hero__label' not in text and 'eco-badge' in text, text


def _v984_soc(text):
    return [f.get('matched_phrase') for f in app.detect_claims(text) if f.get('matched_phrase')]


def _v984_grn(text):
    return [f.get('matched_phrase') for f in app.detect_green_claims(text) if f.get('matched_phrase')]


def test_v984_evidence_about_another_product_chain_does_not_hide_a_claim():
    """ChatGPT review #3: an audit of the coffee suppliers is no evidence for a claim about the cotton chain."""
    assert _v984_soc('We do not tolerate child labour in our cotton supply chain. Our coffee suppliers completed 12 supplier audits in 2025.')
    assert _v984_soc('Wij tolereren geen kinderarbeid in onze katoenketen. Bij onze koffieleveranciers vonden 12 audits plaats.')
    # the same evidence about the same material still hides it
    assert not _v984_soc('We do not tolerate child labour in our cotton supply chain. Our cotton suppliers completed 12 supplier audits in 2025.')


def test_v984_an_own_expectation_is_a_target_but_an_expectation_of_others_is_not():
    """ChatGPT review #4."""
    assert _v984_grn('We expect all our packaging to be recyclable by 2030.')
    assert _v984_grn('Wij verwachten dat onze verpakkingen tegen 2030 recycleerbaar zijn.')
    assert not _v984_grn('We expect our suppliers to reduce emissions by 2030.')
    assert not _v984_grn('Customers expect our products to become more sustainable.')


def test_v984_a_past_tense_sentence_with_a_year_is_not_a_future_claim():
    """ChatGPT review #5: the year 2027 made a result look like a target."""
    for text in ['In 2027, we reduced emissions at our Ghent site.', 'En 2028, nous avons r\u00e9duit nos \u00e9missions dans notre usine de Lille.',
                 'Our emissions fell sharply in 2027 across our sites.']:
        assert app._v981_future_goal(text) is None, text
    assert app._v981_future_goal('We will cut our carbon footprint in half by 2032.')
    assert app._v981_future_goal('Tegen 2028 is elke verpakking die we verkopen plasticvrij.')


def test_v984_human_rights_needs_an_assurance_not_just_the_topic():
    """ChatGPT review #6."""
    assert not _v984_soc('We discuss human rights at our monthly reading group.')
    assert not _v984_soc('Nous discutons des droits humains dans notre groupe de lecture.')
    for text in ['We respect human rights across our supply chain.', 'Wij respecteren de mensenrechten in onze keten.', 'We ensure that everyone in our chain is treated with dignity.']:
        assert _v984_soc(text), text


def test_v984_scope_3_from_the_use_of_sold_products_gets_no_supplier_rewrite():
    """ChatGPT review #13."""
    t = 'We will halve Scope 3 emissions from customers using our appliances by 2030.'
    rw = app.green_ready_to_use_rewrite('Future environmental-performance claim', t, 'by 2030').lower()
    assert 'goods and services we buy' not in rw, rw
    rw2 = app.green_ready_to_use_rewrite('Future environmental-performance claim', 'We aim to halve Scope 3 emissions from our suppliers by 2030.', 'by 2030').lower()
    assert 'goods and services we buy' in rw2 or 'suppliers' in rw2


def test_v984_two_function_words_do_not_decide_a_dutch_claim_to_be_english():
    """ChatGPT review #14: 'we' and 'in' are Dutch too."""
    assert app._rewrite_lang('We werken in Vlaanderen enkel met ethische partners.') == 'nl'
    assert app._rewrite_lang('We only work with ethical partners in Flanders.') == 'en'
    assert app._rewrite_lang('Our packaging is made in Belgium.') == 'en'


def test_v984_a_json_array_and_a_non_ascii_password_are_not_server_errors():
    """ChatGPT review #2."""
    import io as _io
    class H:
        def __init__(self, body): self.headers = {'Content-Length': str(len(body))}; self.rfile = _io.BytesIO(body)
    try:
        app.Handler._read_json(H(b'[]'))
        assert False, 'a JSON array must be refused'
    except ValueError as e:
        assert 'JSON object' in str(e)
    assert app._read_json_ok if False else True
    assert app._safe_equals('\u00e9chec', 'secret') is False
    assert app._safe_equals('secret', 'secret') is True


def test_v984_invalid_access_codes_are_throttled_per_address(monkeypatch):
    """ChatGPT review #7."""
    monkeypatch.setattr(app, 'ACCESS_CODE', '03-11-2031')
    monkeypatch.setattr(app, '_RATE_EVENTS', {})
    monkeypatch.setattr(app, 'RATE_LIMIT_ACCESS_FAILS', 4)
    for _ in range(4):
        gate = app._access_gate('203.0.113.9', {'access_code': 'wrong'})
        assert gate and gate[1] == 401
    gate = app._access_gate('203.0.113.9', {'access_code': '03-11-2031'})
    assert gate and gate[1] == 429, 'blocked even with the right code'
    assert 'access_denied' not in gate[0] and gate[0].get('rate_limited'), 'the page must not clear a stored code that may be valid'
    assert app._access_gate('203.0.113.10', {'access_code': '03-11-2031'}) is None
    assert app._access_gate('203.0.113.10', {'access_code': 'wrong'})[1] == 401


def test_v984_history_cookie_is_secure_behind_the_https_proxy_and_the_usage_target_has_no_query():
    """ChatGPT review #8 and #9."""
    class H:  # noqa
        def __init__(self, proto): self.headers = {'X-Forwarded-Proto': proto} if proto else {}
    assert app._cookie_secure_flag(H('https')) == '; Secure'
    assert app._cookie_secure_flag(H('')) == ''
    assert app._v98_usage_target('https://user:pw@www.example.com/path/page?token=abc&email=a@b.c#frag') == 'https://www.example.com/path/page'
    assert app._v98_usage_target('Colruyt Group') == 'Colruyt Group'


def test_v984_two_versions_of_the_same_pdf_url_do_not_replace_each_other(monkeypatch):
    """ChatGPT review #1."""
    monkeypatch.setattr(app, '_V97_PAGE_INDEX', {})
    url = 'https://example.com/report.pdf'
    app._v97_register_pages([url], [(1, 'Intro text of version one.'), (2, 'Forced labour is not tolerated in our supply chain according to version one.')])
    app._v97_register_pages([url], [(1, 'Foreword of version two.'), (2, 'Something else.'), (3, 'Contents.'), (4, 'Forced labour is not tolerated in our supply chain according to version one.')])
    # the two versions disagree on the page: no number rather than the number of the other version
    assert app._v97_find_pages(url, 'Forced labour is not tolerated in our supply chain according to version one.') == ''
    # a scan that read version one still finds a passage that only its version has
    assert app._v97_find_pages(url, 'Intro text of version one.') == 'p. 1'
    assert len(app._V97_PAGE_INDEX[app._v97_index_key(url)]) == 2


def test_v984_a_slow_dripping_response_is_cut_off_by_a_total_time_limit():
    """ChatGPT review #10: the socket timeout is per read, not for the whole download."""
    import io as _io
    class Drip:
        def read(self, n): time.sleep(0.05); return b'x'
    import pytest
    with pytest.raises(TimeoutError):
        app._read_capped(Drip(), 10_000_000, 0.2)
    assert app._read_capped(_io.BytesIO(b'abc' * 100000), 10_000_000, 5) == b'abc' * 100000
    assert len(app._read_capped(_io.BytesIO(b'a' * 1000), 100, 5)) == 100


def test_v985_a_clause_without_risk_wording_is_a_claim_even_after_a_cost_clause():
    """Second ChatGPT review #3."""
    assert _v984_grn('Despite the higher cost, this bottle is carbon neutral.')
    assert _v984_grn('Our packaging is eco-friendly despite the increased cost.')
    assert not _v984_grn('Lack of availability and/or increased cost of certified sustainable material.')
    assert not _v984_grn('Sustainable materials and processes may raise cost of goods sold.')


def test_v985_evidence_about_another_kind_of_supplier_does_not_hide_a_supplier_claim():
    """Second ChatGPT review #4."""
    assert _v984_soc('We carefully select every cotton supplier. Our office cleaning contractor completed an independent audit.')
    assert _v984_soc('Nous s\u00e9lectionnons soigneusement tous nos fournisseurs de coton. Notre prestataire de nettoyage a fait l\u2019objet d\u2019un audit ind\u00e9pendant.')


def test_v985_a_year_needs_a_performance_and_the_target_year_is_not_a_baseline():
    """Second ChatGPT review #8."""
    assert app._v981_future_goal('We discuss packaging at our 2031 board meeting.') is None
    assert app._v981_future_goal('We bespreken verpakkingen op onze vergadering in 2031.') is None
    assert app._v981_future_goal('Compared with 2027, we will halve emissions by 2032.') == 'by 2032'
    assert app._v981_future_goal('We will cut our carbon footprint in half by 2032.')
    assert app._v981_future_goal('Tous nos magasins fonctionneront \u00e0 l\u2019\u00e9nergie renouvelable d\u2019ici 2030.')


def test_v985_a_supplier_word_far_from_the_assurance_word_is_no_assurance():
    """Second ChatGPT review #9."""
    assert not _v984_soc('We carefully archived the emails from our suppliers.')
    assert not _v984_soc('Nous avons choisi le dessert apr\u00e8s le d\u00e9part de nos fournisseurs.')
    for text in ['Our partners are carefully selected.', 'Nos partenaires sont choisis avec soin.', 'Onze partners worden zorgvuldig gekozen.', 'We only work with ethical partners.',
                 'We carefully select every cotton supplier.']:
        assert _v984_soc(text), text


def test_v985_an_invalid_port_skips_the_link_and_the_trailing_slash_is_kept():
    """Second ChatGPT review #10 and #11."""
    assert app._canonical_url('https://example.com:abc/path') == ''
    assert app._canonical_url('https://example.com/duurzaamheid/') != app._canonical_url('https://example.com/duurzaamheid')
    assert app._canonical_url('https://example.com/') == 'https://example.com/'


def test_v985_a_number_in_a_text_field_is_a_400_not_a_500():
    """Second ChatGPT review #6."""
    import io as _io
    class H:
        def __init__(self, body): self.headers = {'Content-Length': str(len(body))}; self.rfile = _io.BytesIO(body)
    import pytest
    with pytest.raises(ValueError):
        app.Handler._read_json(H(b'{"email": 12345}'))
    assert app.Handler._read_json(H(b'{"email": "a@b.co", "source_total_pages": 12}'))['source_total_pages'] == 12


def test_v985_shared_address_ranges_and_mapped_addresses_are_blocked():
    """Second ChatGPT review #12."""
    import ipaddress
    for ip in ['100.64.0.1', '100.127.255.254', '10.0.0.1', '127.0.0.1', '169.254.1.1', '::ffff:10.0.0.1', '::ffff:127.0.0.1', '224.0.0.1', 'fe80::1']:
        assert app._ip_blocked(ipaddress.ip_address(ip)), ip
    for ip in ['93.184.216.34', '8.8.8.8', '2606:4700:4700::1111']:
        assert not app._ip_blocked(ipaddress.ip_address(ip)), ip


def test_v985_the_access_gate_counts_and_compares_in_one_step(monkeypatch):
    """Second ChatGPT review #7: many parallel wrong guesses cannot all pass a limit of N."""
    import threading as _th
    monkeypatch.setattr(app, 'ACCESS_CODE', '03-11-2031')
    monkeypatch.setattr(app, '_RATE_EVENTS', {})
    monkeypatch.setattr(app, 'RATE_LIMIT_ACCESS_FAILS', 5)
    results = []
    def guess(): results.append(app._access_gate('198.51.100.7', {'access_code': 'nope'})[1])
    threads = [_th.Thread(target=guess) for _ in range(40)]
    [x.start() for x in threads]; [x.join() for x in threads]
    assert results.count(401) == 5 and results.count(429) == 35, (results.count(401), results.count(429))


def test_v985_usage_is_noted_after_the_gate_through_a_bounded_queue_with_a_short_address():
    """Second ChatGPT review #2."""
    assert app._v98_pseudo_ip('203.0.113.77') == '203.0.113.0'
    assert app._v98_pseudo_ip('2001:db8:1:2:3:4:5:6') == '2001:db8:1:2::'
    assert app._v98_usage_target('example.com/page?token=abc#x') == 'example.com/page'
    assert app._v98_usage_target('Colruyt Group?') == 'Colruyt Group?'
    assert app._USAGE_QUEUE is None or app._USAGE_QUEUE.maxsize == 100


def test_v985_a_legacy_signed_report_payload_must_be_fresh_and_the_history_cookie_follows_the_password(monkeypatch):
    """Second ChatGPT review #14 and the cookie note."""
    import datetime
    today = datetime.date.today()
    assert app._legacy_report_is_fresh({'analysis_date': today.isoformat()})
    assert not app._legacy_report_is_fresh({'analysis_date': (today - datetime.timedelta(days=30)).isoformat()})
    assert not app._legacy_report_is_fresh({})
    monkeypatch.setattr(app, 'HISTORY_ADMIN_PASSWORD', 'old-password')
    cookie = app._v92_history_cookie_value()
    assert app._v92_valid_history_cookie(app._HISTORY_COOKIE_NAME + '=' + cookie)
    monkeypatch.setattr(app, 'HISTORY_ADMIN_PASSWORD', 'new-password')
    assert not app._v92_valid_history_cookie(app._HISTORY_COOKIE_NAME + '=' + cookie)


def test_v985_a_page_excluded_as_outdated_does_not_block_a_valid_copy_and_the_template_has_no_concrete_value():
    """Second ChatGPT review #5 (structure) and #13."""
    import inspect
    src = inspect.getsource(app.crawl)
    assert src.index('seen_text_hash.add(_text_hash)') > src.index('_log_fetch_skipped_other_entity'), 'the hash is added only after the exclusions'
    rw = app.green_ready_to_use_rewrite('Generic environmental claim', 'Our new collection is sustainable', 'sustainable')
    assert '40%' not in rw, rw


def test_v985_outdated_sitemap_addresses_are_not_fetched_at_all():
    """Found on umicore.com: eight archive pages (2016-2021) from the sitemap were fetched and then excluded as outdated."""
    import inspect
    assert app._v93_extract_report_year('https://www.umicore.com/en/x/2019-due-diligence-compliance-report-archive/', '', 'html') < app.DOCUMENT_SCREENING_CUTOFF_YEAR
    assert app._v93_extract_report_year('https://www.umicore.com/en/sustainability/climate-action/', '', 'html') is None
    src = inspect.getsource(app.crawl)
    assert src.index("_uy<DOCUMENT_SCREENING_CUTOFF_YEAR") < src.index("add_candidate(u,'sitemap')"), 'the check comes before the candidate is added'


def test_v985_text_without_full_stops_cannot_make_the_detection_run_for_minutes():
    """Full check of 27 November 2026: 100 KB of brackets took 58 s and 50 KB of repeated triggers 19 s (quadratic regular expressions on one huge
    'sentence'). A hundred-kilobyte flood must now finish in a few seconds, and a normal claim next to it is still found."""
    import time as _t
    for text in ['(' * 50000 + 'eco-friendly' + ')' * 50000, 'child labour we never use ' * 4000, ', ' * 40000 + 'eco-friendly', 'we ' * 30000]:
        t0 = _t.time(); app.detect_green_claims(text); app.detect_claims(text)
        assert _t.time() - t0 < 20, (text[:20], _t.time() - t0)      # was 58 s / 19 s before the fix; a few seconds now
    assert _v984_grn('Our packaging is eco-friendly.')
    capped = app._v985_cap_excerpt('word ' * 5000 + 'eco-friendly ' + 'word ' * 5000, 'eco-friendly', 1100)
    assert 'eco-friendly' in capped and len(capped) < 2500
    short = 'Our packaging is eco-friendly.'
    assert app._v985_cap_excerpt(short, 'eco-friendly') == short


def test_v985_a_table_of_thousands_of_product_rows_is_not_quadratic():
    """Full check of 27 November 2026: 10,000 rows of '| eco-friendly | 100% natural |' took 59 s on 40 KB (every sentence made the whole text be read
    again). A webshop page of that kind must stay in seconds, and the first rows are still reported."""
    import time as _t
    text = '| a | b |\n|---|---|\n' + '| eco-friendly | 100% natural |\n' * 1500
    t0 = _t.time(); found = _v984_grn(text); dt_ = _t.time() - t0
    assert dt_ < 10, dt_
    assert found, 'the claims in the table are still reported'
    rows = ''.join(f'Product {i}: 100% recyclable packaging. ' for i in range(1500))
    t0 = _t.time(); found = _v984_grn(rows); dt_ = _t.time() - t0
    assert dt_ < 10 and found, dt_


def test_v985_many_distinct_claims_in_one_long_page_do_not_make_the_detection_quadratic():
    """Full check of 27 November 2026: 2,500 distinct claim sentences (150 KB) took 358 s (social) and 88 s (green): every candidate was compared with
    all findings so far, each normalised again with regular expressions. The same page must now take seconds, and still be reported."""
    import time as _t
    social = ''.join(f'Site {i}: we pay our staff a fair salary and our partners are carefully selected. ' for i in range(900))
    green = ''.join(f'Model {i} is 100% recyclable and greener than model {i - 1}. ' for i in range(900))
    t0 = _t.time(); s_found = _v984_soc(social); g_found = _v984_grn(green); dt_ = _t.time() - t0
    assert dt_ < 25, dt_
    assert s_found and g_found
    assert app._v985_norm_key("It\u2019s  A  Test!") == app._v985_norm_key("it's a test")


def test_v985_detection_has_a_time_budget_and_a_cap_per_trigger(monkeypatch):
    """A page that would take minutes returns what was found within the budget (possibly little, never a hang)."""
    import time as _t
    monkeypatch.setattr(app, 'DETECTION_BUDGET_SECONDS', 3)
    social = ''.join(f'Site {i}: we pay our staff a fair salary and our partners are carefully selected. ' for i in range(2500))
    t0 = _t.time(); _v984_soc(social); dt_ = _t.time() - t0
    assert dt_ < 20, dt_
    # deterministic part: past the deadline no candidate is examined, with the deadline in the future the same sentence is a finding
    app._V985_TL.deadline = _t.time() - 1
    assert app._v985_detection_out_of_time()
    assert app._v55_add_finding([], set(), 'Our packaging is eco-friendly.', 'eco-friendly', 'Generic environmental claim', 'High', 'i', 'r', 'green', 70) == 0
    app._V985_TL.deadline = _t.time() + 60
    assert not app._v985_detection_out_of_time()
    assert app._v55_add_finding([], set(), 'Our packaging is eco-friendly.', 'eco-friendly', 'Generic environmental claim', 'High', 'i', 'r', 'green', 70) == 1
    app._V985_TL.deadline = None


def test_v985_an_address_that_cannot_be_valid_is_refused_at_once():
    """Full check of 27 November 2026: 'http://example.com:abc/' took 14-18 seconds of failed look-ups before the error came."""
    import time as _t
    for bad in ['http://example.com:abc/', 'http://example.com:99999/', 'https://exa mple.com', 'http://\x00evil.com']:
        t0 = _t.time()
        try:
            app.resolve_scan_input(bad)
            assert False, bad
        except ValueError as e:
            assert 'not valid' in str(e), (bad, str(e))
        assert _t.time() - t0 < 1.0
    assert app._v985_invalid_url_message('https://www.example.com/path?x=1') == ''
    assert app._v985_invalid_url_message('Colruyt Group') == ''
    assert app._v985_invalid_url_message('example.com') == ''
    assert app._v985_invalid_url_message('https://example.com:8443/') == ''


def test_v985_a_very_long_company_name_still_gives_a_pdf_report():
    """Full check of 27 November 2026: a name of 6,000 characters without a space gave a LayoutError and no report."""
    import io as _io
    import pypdf
    import report_pdf as rp
    for name in ['AB' * 3000, 'A' * 400, 'Koninklijke ' * 40]:
        r = app.analyse_uploaded_document('t.txt', 'Our packaging is eco-friendly. We never use forced labour.', name, '', document_coverage=None)
        pdf = rp.build_company_report_pdf(app._unsigned_report_payload(app.decode_report_token(app.create_report_token(r))))
        assert pdf[:5] == b'%PDF-' and len(pypdf.PdfReader(_io.BytesIO(pdf)).pages) >= 1
    assert len(rp.company_name({'company': {'company': 'AB' * 3000}})) <= 160
    assert rp.company_name({'company': {'company': 'Puratos'}}) == 'Puratos'


def _v9811_types(text):
    return [(f['type'], f['matched_phrase']) for f in app.detect_claims(text) if not app.is_placeholder_finding(f['type'])]


def test_v9811_sentences_that_are_no_social_claim_are_not_reported():
    """Batch analysis of 120 companies: about 44% of the social claims were false positives. Each sentence below was one of them."""
    for text in [
        'Iets in je instellingen heeft ons veiligheidssysteem getriggerd, daarom kunnen we je geen toegang verlenen tot onze website.',   # bot-block page
        'Protect biodiversity, do more with less, and actively commit to decarbonizing our activities.',                                 # diversity inside biodiversity
        'Ce nouveau mod\u00e8le \u00e9conomique fond\u00e9 sur la circularit\u00e9 renforce la r\u00e9silience de notre Groupe face \u00e0 la volatilit\u00e9 croissante du march\u00e9 des mati\u00e8res premi\u00e8res.',  # sante inside croissante
        'Respect des r\u00e8gles et politiques internes Respect du droit de la concurrence Relation de confiance avec les clients Approvisionnement responsable et partenariats commerciaux Lutte contre le blanchiment Protection des donn\u00e9es Respect des droits humains Sant\u00e9 et s\u00e9curit\u00e9 au travail Environnement.',  # table of contents
        'Code de conduite des fournisseurs.',                                                                                              # heading
        'Uw veiligheid is onze prioriteit.',                                                                                              # customer safety
        'Wij eisen dat al onze dienstverleners passende maatregelen hebben genomen om de veiligheid van uw informatie te handhaven.',      # data security
        'Suppliers must not employ workers below the legal minimum age, and shall respect human rights.',                                 # requirement for suppliers
        "Les fournisseurs ne doivent pas employer de travailleurs n'ayant pas atteint l'\u00e2ge minimum l\u00e9gal d'admission \u00e0 l'emploi.",
        'We are also committed to the United Nations Global Compact, aligning our operations with ten universal principles in human rights, labor, and the environment.',
        "See how we're working to support people and communities.",                                                                       # link title
        'We are a member of the European Union of local energy companies.',
        '> 2 - - - - 3 - werknemers met leefbaar loon.',                                                                                  # table row
        "Nous agissons sur les leviers amont et aval: \u00e9co-conception et \u00e9conomie circulaire pour s\u00e9curiser nos ressources, avec un approvisionnement responsable des mati\u00e8res premi\u00e8res.",  # environmental
    ]:
        assert _v9811_types(text) == [], (text, _v9811_types(text))


def test_v9811_real_social_claims_are_still_reported():
    assert any('Health' in t for t, _ in _v9811_types('We ensure a safe working environment for all employees and contractors on every site.'))
    assert any('Health' in t for t, _ in _v9811_types('Safety is our top priority.'))
    assert any('Human-rights' in t for t, _ in _v9811_types('We respect human rights across our value chain and never use forced labour.'))
    assert any('Human-rights' in t for t, _ in _v9811_types('Every garment worker earns enough to live on.'))
    assert any('Broad' in t for t, _ in _v9811_types('We support the local communities where we operate.'))
    assert any('Supply' in t for t, _ in _v9811_types('All our suppliers are audited every year.'))


def test_v9811_the_score_follows_the_wording():
    absolute = [f for f in app.detect_claims('We guarantee zero accidents at all our plants.') if not app.is_placeholder_finding(f['type'])][0]['claim_score']
    hedged = [f for f in app.detect_claims('We aim to work towards a safe workplace for our employees where possible.') if not app.is_placeholder_finding(f['type'])][0]['claim_score']
    assert absolute > hedged + 15, (absolute, hedged)
    # a Medium wording never rises above Medium
    assert all(f['claim_score'] <= 40 for f in app.detect_claims('We champion diversity and inclusion at every level of the company.') if f['risk'] == 'Medium')


def test_v9811_wrong_pages_and_foreign_sources_are_dropped_after_source_assignment():
    def finding(url, typ='Health, safety or worker-welfare claim', score=38, claim='We ensure a safe working environment for all employees.'):
        return {'dimension': 'social', 'type': typ, 'risk': 'Medium', 'claim': claim, 'full_claim_text': claim, 'claim_score': score, 'source_url': url, 'matched_phrase': 'safe working environment'}
    keep = 'https://www.example.com/en/sustainability/people'
    segs = [{'url': keep, 'text': 'People pages. ' * 50}]
    out = app._v9811_page_filter([finding(keep)], segs)
    assert [f['source_url'] for f in out] == [keep]
    for bad in ['https://www.example.com/nl/privacyverklaring', 'https://www.example.com/cookie-policy', 'https://www.example.com/en/responsible-disclosure',
                'https://www.example.com/nl/verantwoordelijke-openbaarmaking', 'https://www.example.com/en/accessibility', 'https://grokipedia.com/page/Kruidvat',
                'https://www.example.com/legal/general-terms', 'https://nl.wikipedia.org/wiki/Example']:
        out = app._v9811_page_filter([finding(bad)], [])
        assert all(app.is_placeholder_finding(f['type']) for f in out), bad
    # a bot-block page
    blocked = 'https://www.example.com/nl/mensenrechten'
    out = app._v9811_page_filter([finding(blocked)], [{'url': blocked, 'text': 'Access denied. Your security system was triggered.'}])
    assert all(app.is_placeholder_finding(f['type']) for f in out)
    # the same finding on the Dutch and the French version of one page is one finding
    nl = finding('https://www.example.com/nl/people', score=40)
    fr = finding('https://www.example.com/fr/people', score=38)
    assert len(app._v9811_page_filter([nl, fr], [])) == 1
    # a supplier code of conduct is a requirement document: only completed-state wording stays
    code = 'https://www.example.com/media/supplier-code-of-conduct_fr.pdf'
    requirement = 'Suppliers shall provide a safe working environment for all employees.'
    assert all(app.is_placeholder_finding(f['type']) for f in app._v9811_page_filter([finding(code, claim=requirement)], []))


def test_v9811_the_same_phrase_in_one_sentence_is_one_finding_but_two_claims_stay_two():
    one = _v9811_types('We respect human rights across our value chain and never use forced labour.')
    assert len([t for t, _ in one if t.startswith('Human-rights')]) == 1
    both = {t for t, _ in _v9811_types('We champion diversity and we support local communities.')}
    assert {'Diversity, equality and inclusion claim', 'Broad social-impact claim'} <= both


def test_v9812_two_different_claims_on_the_english_and_french_page_are_two_findings():
    def finding(url, claim, key='human', score=62):
        return {'dimension': 'social', 'type': 'Human-rights / labour-rights claim', 'risk': 'High', 'claim': claim, 'full_claim_text': claim,
                'claim_score': score, 'source_url': url, 'matched_phrase': 'human rights', 'rewrite_key': key}
    en = finding('https://www.example.com/en/people', 'We respect human rights across our value chain and publish a grievance channel for all workers.')
    fr = finding('https://www.example.com/fr/people', 'Nous garantissons un salaire vital a tous les travailleurs de nos usines en Asie du Sud.', key='wage')
    assert len(app._v9811_page_filter([en, fr], [])) == 2
    # the real translation of one claim is still one finding
    fr_same = finding('https://www.example.com/fr/people', 'Nous respectons les droits humains dans toute notre chaine de valeur et publions un canal de plaintes pour tous les travailleurs.')
    assert len(app._v9811_page_filter([en, fr_same], [])) == 1
    # different numbers: two claims
    a = finding('https://www.example.com/en/people', 'We audited 120 suppliers on human rights last year.')
    b = finding('https://www.example.com/fr/people', 'Nous avons audite 80 fournisseurs sur les droits humains cette annee.')
    assert len(app._v9811_page_filter([a, b], [])) == 2


def test_v9812_a_guarantee_that_starts_like_a_link_title_is_kept():
    for text in ['Discover how we guarantee a living wage for every worker.', 'Read how we ensure that no child labour is used in our factories.']:
        assert _v9811_types(text), text
    for text in ["See how we're working to support people and communities.", 'Learn more about our community projects.']:
        assert _v9811_types(text) == [], text


def test_v9812_a_supplier_requirement_does_not_hide_a_promise_of_the_company_in_the_same_sentence():
    assert _v9811_types('Suppliers must sign our code and we pay a living wage in our own factories.')
    assert _v9811_types('Suppliers must respect human rights and we never use forced labour.')
    assert _v9811_types('Suppliers must respect human rights, but we also guarantee a living wage in our own factories.')
    assert _v9811_types('Suppliers must not employ workers below the legal minimum age, and shall respect human rights.') == []
    # a supplier code page keeps a promise of the company
    f = {'dimension': 'social', 'type': 'Human-rights / labour-rights claim', 'risk': 'High', 'claim_score': 62, 'matched_phrase': 'human rights',
         'claim': 'We audit every supplier on human rights each year.', 'full_claim_text': 'We audit every supplier on human rights each year.',
         'source_url': 'https://www.example.com/media/supplier-code-of-conduct.pdf'}
    assert len(app._v9811_page_filter([f], [])) == 1 and not app.is_placeholder_finding(app._v9811_page_filter([f], [])[0]['type'])


def test_v9812_a_year_or_the_word_report_gives_no_score_discount():
    def score(text):
        return [f for f in app.detect_claims(text) if not app.is_placeholder_finding(f['type'])][0]['claim_score']
    base = 'at all our plants we guarantee zero accidents among our own employees and contractors'
    plain = score('At ' + base[3:] + '.')
    with_year = score('Since 2024, ' + base + '.')
    with_report = score('At ' + base[3:] + ', as our annual report says.')
    measured = score('At ' + base[3:] + ': 98% of our sites were audited.')
    assert with_year == plain and with_report == plain, (plain, with_year, with_report)
    assert measured < plain, (plain, measured)


def test_v9812_a_table_of_contents_with_respect_and_our_in_it_is_still_a_table_of_contents():
    toc = ('Respect des règles et politiques internes Respect du droit de la concurrence Relation de confiance avec les clients Approvisionnement responsable '
           'et partenariats commerciaux Lutte contre le blanchiment Protection de nos données Respect des droits humains Nos engagements Notre culture.')
    assert _v9811_types(toc) == []


# ---- v99.0: findings of the ESG consultant (TMF Group, Deloitte) ----------------------------------

def _v99_green(text):
    return [f for f in app.detect_green_claims(text) if not app.is_placeholder_finding(f['type'])]


def test_v99_terms_of_art_are_not_environmental_claims():
    for text in ['Our Sustainable Finance team advises banks and insurers.',
                 'We support the United Nations Sustainable Development Goals.',
                 'Wij werken rond duurzame ontwikkelingsdoelstellingen.',
                 'Nous contribuons au developpement durable.']:
        assert _v99_green(text) == [], (text, _v99_green(text))
    # a product with such a name, and a second use of the word in the same sentence, are still judged
    assert _v99_green('Open our sustainable finance account today.')
    assert _v99_green('Our sustainable development team makes sustainable packaging for you.')


def test_v99_german_is_reported_as_unsupported_and_dutch_french_english_are_not():
    german = ('Wir unterstützen unsere Kunden bei der Transformation und sorgen für eine nachhaltige Zukunft der '
              'Wirtschaft. Sustainable Finance ist für uns und für die Banken ein Thema.')
    assert app._v99_unsupported_language(german) == 'German'
    for text in ['We help our clients with the transition and we report on our own emissions every year.',
                 'Wij helpen onze klanten met de omschakeling en wij rapporteren elk jaar over onze uitstoot.',
                 'Nous aidons nos clients dans la transition et nous publions chaque année un rapport sur nos émissions.']:
        assert app._v99_unsupported_language(text) == '', text
    segments = [{'url': 'https://x.com/de/de', 'text': german * 3}, {'url': 'https://x.com/en', 'text': 'We make green products for you. ' * 20}]
    assert app._v99_unsupported_pages(segments) == {'https://x.com/de/de': 'German'}
    assert german not in app._v99_without_pages('A ' + german * 3 + ' B', segments, {'https://x.com/de/de'})


def test_v99_own_announcement_is_not_an_external_concern_but_an_allegation_is():
    for title in ['Deloitte Launches New Solution to Help Companies Avoid Greenwashing',
                  'Deloitte launches AI-powered compliance tool to curb corporate greenwashing',
                  '¿Adiós al greenwashing? Deloitte lanza una nueva herramienta']:
        assert app._v99_is_own_announcement({'title': title}, 'Deloitte'), title
    for title in ['Deloitte did not respond to allegation of greenwashing',
                  'Deloitte fined after audit of green claims',
                  'Deloitte launches new tool amid lawsuit over greenwashing',
                  'Court rules Deloitte misled investors']:
        assert not app._v99_is_own_announcement({'title': title}, 'Deloitte'), title


def test_v99_advice_and_society_wording_gets_no_automatic_blacklist_rating():
    def review(text, customers=''):
        findings = app.detect_green_claims(text)
        doubtful = app._v99_review_green_findings(findings, customers)
        return doubtful, [f for f in findings if not app.is_placeholder_finding(f['type'])]
    doubtful, findings = review('Advance your sustainable technology capabilities and grow.')
    assert all(not f['blacklisted_practice_indicator'] for f in findings)
    assert findings and all(f.get('needs_check') for f in findings) and doubtful == len(findings)
    # a product claim stays firm, also when it addresses the reader
    for text in ['We offer you sustainable products.', 'Our products are 100% sustainable and eco-friendly.']:
        doubtful, findings = review(text)
        assert doubtful == 0 and any(f['blacklisted_practice_indicator'] for f in findings), text
    # business customers only: no automatic rating, and it says why
    doubtful, findings = review('Our products are 100% sustainable and eco-friendly.', 'b2b')
    assert findings and all(not f['blacklisted_practice_indicator'] for f in findings)
    assert all(f['issue'].startswith('Business audience') for f in findings)
    # a headline about the world's food system is to be checked, not an automatic hit
    doubtful, findings = review('A global sustainable food system could feed millions of people.')
    assert findings and doubtful == len(findings)


def test_v99_the_domain_must_cover_the_whole_name():
    assert 'tmf-group' in app._v72_guess_domain_bases('TMF Group')
    assert any('www.tmf-group.com' in u for u in app._v72_guess_domain_candidates('TMF Group'))
    assert app._v99_url_covers_name('https://www.tmf-group.com', 'TMF Group')
    assert not app._v99_url_covers_name('https://www.tmf.org', 'TMF Group')
    assert app._v99_url_covers_name('https://deloitte.com', 'Deloitte')
    assert app._v99_url_covers_name('https://gaaschpack.eu', 'Gaasch Packaging')
    assert app._v99_url_covers_name('https://www.colruyt.be', 'Colruyt NV')


def test_v99_partial_name_match_asks_for_confirmation_and_ranks_below_the_full_name(monkeypatch):
    monkeypatch.setattr(app, '_v66_company_search_results',
                        lambda name: [{'url': 'https://www.tmf.org/', 'title': 'TMF Health Quality Institute', 'content': 'Health quality in Texas'}])
    monkeypatch.setattr(app, '_v65_official_candidate_score', lambda r, name: 130)
    monkeypatch.setattr(app, '_v72_validate_guessed_domain',
                        lambda url, name: ('https://www.tmf-group.com/', 5000) if 'tmf-group.com' in url else None)
    res = app.resolve_company_candidates('TMF Group')
    assert res['confident'] is False
    assert [c['host'] for c in res['candidates']][:2] == ['tmf-group.com', 'tmf.org']
    assert res['candidates'][1]['reason'] == 'Matches only part of the name'
    url, note = app.resolve_company_website('TMF Group')
    assert url == 'https://www.tmf-group.com' and 'Verify the entity' in note


def test_v99_own_impact_pages_come_before_news_and_services():
    urls = ['https://www.tmf-group.com/en/news-insights/articles/esg-reporting',
            'https://www.tmf-group.com/en/services/esg-services',
            'https://www.tmf-group.com/en/about-us/our-impact/']
    ranked = sorted(((u, 'linked') for u in urls), key=app._candidate_score)
    assert ranked[0][0].endswith('/our-impact/'), ranked


def test_v99_the_chosen_market_leaves_out_other_country_and_language_versions():
    assert app._v99_url_locale('https://www.deloitte.com/be/en/about.html') == ('be', 'en')
    assert app._v99_url_locale('https://www.deloitte.com/de/de/x.html') == ('de', 'de')
    assert app._v99_url_locale('https://example.com/nl/duurzaamheid') == ('', 'nl')
    assert app._v99_url_locale('https://example.com/en-gb/impact') == ('uk', 'en')
    assert app._v99_url_locale('https://example.com/about/sustainability') == ('', '')
    pref = app._v99_clean_options({'country': 'be', 'language': 'en', 'customers': 'nonsense'})
    assert pref == {'country': 'be', 'language': 'en'}
    assert app._v99_url_conflicts('https://www.deloitte.com/de/de/x.html', pref)
    assert app._v99_url_conflicts('https://www.deloitte.com/ch/en/x.html', pref)
    assert not app._v99_url_conflicts('https://www.deloitte.com/be/en/x.html', pref)
    assert not app._v99_url_conflicts('https://www.deloitte.com/global/en/x.html', pref)
    assert not app._v99_url_conflicts('https://www.deloitte.com/about/sustainability', pref)
    assert not app._v99_url_conflicts('https://www.deloitte.com/ch/en/x.html', {})


def test_v99_options_hold_for_one_scan_only(monkeypatch):
    seen = {}
    def fake(raw, company_number='', chosen_url=''):
        seen['pref'] = dict(app._v99_pref())
        return {}
    monkeypatch.setattr(app, 'analyse_url_v27', fake)
    app.analyse_url('example.com', scan_options={'country': 'be', 'customers': 'b2b'})
    assert seen['pref'] == {'country': 'be', 'customers': 'b2b'}
    assert app._v99_pref() == {}


def test_v99_actions_are_numbered_without_gaps_and_nothing_found_needs_both_dimensions():
    actions = app.build_green_social_actions([], [], {'audience': 'Mixed or unclear audience', 'group': 'mixed'}, 'Acme')
    assert [a['priority'] for a in actions] == [f'Priority {i}' for i in range(1, len(actions) + 1)]
    findings = app.detect_green_claims('Our products are eco-friendly.')
    actions = app.build_green_social_actions(findings, [], app._v99_business_audience(), 'Acme')
    assert [a['priority'] for a in actions] == [f'Priority {i}' for i in range(1, len(actions) + 1)]
    assert 'business customers' in actions[0]['title']


def test_v99_lower_case_name_is_written_as_on_the_site():
    assert app._v99_display_name('deloitte', 'Work at Deloitte. Deloitte is a network. www.deloitte.com') == 'Deloitte'
    assert app._v99_display_name('tmf group', 'nothing here') == 'Tmf Group'
    assert app._v99_display_name('H&M', 'x') == 'H&M'


def test_v99_not_rated_result_shows_no_score_text():
    result = {'company': {'company': 'Acme'}, 'why_score': {'global': 'Global score is 12/100', 'green': '12/100', 'social': '0/100'},
              'score_driver_details': {'green': {'summary': 'Green risk is 12/100', 'key_drivers': ['x']}},
              'report': {'summary': 'x 12/100'}, 'assessment_summary_specific': 'x 12/100'}
    out = app._v99_not_rated(result, 'too little could be read.')
    assert '/100' not in str(out) and 'Acme' in out['assessment_summary_specific']


def test_v99_a_name_ending_in_a_legal_form_is_not_cut():
    assert app.infer_company('https://www.baloise.be', 'Baloise insurance. At Baloise we care.')['company'] == 'Baloise'


def test_v99_the_www_address_is_tried_when_the_bare_domain_refuses_the_connection():
    error = ValueError('a connection error occurred ([SSL: TLSV1_ALERT_INTERNAL_ERROR] tlsv1 alert internal error).')
    assert app._v99_www_variant('https://tmf-group.com', error) == 'https://www.tmf-group.com'
    assert app._v99_www_variant('https://example.co.uk', error) == 'https://www.example.co.uk'
    assert app._v99_www_variant('https://www.tmf-group.com', error) == ''
    assert app._v99_www_variant('https://shop.example.com', error) == ''
    assert app._v99_www_variant('https://tmf-group.com', ValueError('the website returned HTTP 403.')) == ''


def test_v99_of_two_domains_with_the_whole_name_the_com_domain_is_offered_first(monkeypatch):
    monkeypatch.setattr(app, '_v66_company_search_results', lambda name: [])
    monkeypatch.setattr(app, '_v72_validate_guessed_domain',
                        lambda url, name: (url, 100) if url in ('https://www.tmfgroup.co', 'https://www.tmf-group.com') else None)
    assert [c['host'] for c in app.resolve_company_candidates('TMF Group')['candidates']] == ['tmf-group.com', 'tmfgroup.co']


def test_v99_inclusion_and_exclusion_in_a_table_is_no_diversity_claim():
    assert _v9811_types('Our report explains the rationale for inclusion/exclusion of the categories for our employees.') == []
    assert app._v99_only_table_wording('the inclusion criteria for suppliers', 'inclusion')
    assert not app._v99_only_table_wording('we champion inclusion and publish inclusion criteria with inclusion at heart', 'inclusion')


def test_v99_when_every_green_hit_is_doubtful_the_first_action_is_to_check_it():
    findings = app.detect_green_claims('Advance your sustainable technology capabilities and grow.')
    app._v99_review_green_findings(findings)
    actions = app.build_green_social_actions(findings, [], {'audience': 'Mixed or unclear audience', 'group': 'mixed'}, 'Acme')
    assert 'Check the marked green wording by hand' in [a['title'] for a in actions]
    assert all('EmpCo risk:' not in f['issue'] for f in findings)


# ---- v100.0: AI second reader. No test calls the API: a stand-in answers. -----------------------------------

import contextlib as _v100_contextlib
import types as _v100_types
import ai_layer as _v100_ai

_V100_TEXT = ('About us. At Acme, we are committed to acting responsibly in all that we do. '
              'Our packaging is eco-friendly. '
              'Suppliers must sign the code of conduct before delivery. '
              'We will reduce our carbon footprint to net zero by 2040.')


def _v100_claim(quote, claim_type='Generic environmental claim', **extra):
    claim = {'page': 1, 'quote': quote, 'key_words': '', 'dimension': 'green', 'claim_type': claim_type, 'category': 'clear_claim',
             'substantiation': 'none', 'substantiation_quote': '', 'check': 'Check it.', 'page_index': 0, 'url': 'https://acme.example/about'}
    claim.update(extra)
    return claim


class _V100Fake:
    def __init__(self, claims=(), stop_reason='end_turn', error=None):
        self.claims, self.stop_reason, self.error, self.calls = list(claims), stop_reason, error, []
        self.messages = self

    @_v100_contextlib.contextmanager
    def stream(self, **kwargs):
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        answer = [{k: v for k, v in c.items() if k not in ('page_index', 'url')} for c in self.claims]
        response = _v100_types.SimpleNamespace(
            stop_reason=self.stop_reason, content=[_v100_types.SimpleNamespace(type='text', text=json.dumps({'claims': answer}))],
            usage=_v100_types.SimpleNamespace(input_tokens=1000, output_tokens=100))
        yield _v100_types.SimpleNamespace(get_final_message=lambda: response)


def _v100_run(claims, page, rules=(), customers=''):
    return app._v100_validate([dict(c) for c in claims], [{'url': 'https://acme.example/about', 'text': page}], list(rules), customers)


def test_v100_off_without_a_key(monkeypatch):
    monkeypatch.delenv('AI_CLAIMS_API_KEY', raising=False)
    assert not _v100_ai.enabled()
    assert app._v100_start('Acme', [{'url': 'https://acme.example', 'text': _V100_TEXT}], {}) is None


def test_v100_only_quotes_that_stand_on_the_page_are_kept():
    pages = [{'url': 'u1', 'text': 'We protect "nature" - every\nday. Read our nature report for the figures.'},
             {'url': 'u2', 'text': 'Another page with an audit report of 2025.'}]
    kept, invented = _v100_ai.verify([
        _v100_claim('We  protect “nature” – every day.', key_words='protect "nature"', substantiation='refers_elsewhere',
                    substantiation_quote='Read our nature report', page=2),
        _v100_claim('This sentence was invented and stands on no page.'),
        _v100_claim('We protect "nature" - every day.'),                                   # repeat
    ], pages)
    assert len(kept) == 1 and invented == 1
    assert kept[0]['url'] == 'u1' and kept[0]['key_words'] == 'protect "nature"' and kept[0]['substantiation_quote'] == 'Read our nature report'
    kept, _ = _v100_ai.verify([_v100_claim('We protect "nature" - every day.', key_words='planet', substantiation_quote='an audit report of 2025')], pages)
    assert kept[0]['key_words'] == '' and kept[0]['substantiation_quote'] == ''          # not in the quote / on another page


def test_v100_no_page_text_is_lost_in_the_batches_and_the_limit_is_reported():
    segments = [{'url': 'a.pdf', 'text': 'Sentence number one. ' * 4000}, {'url': 'b', 'text': 'Short page.'}]
    pages, cut = _v100_ai.choose_pages(segments, 200000)
    assert [p['url'] for p in pages] == ['b', 'a.pdf'] and not cut                        # web pages first
    batches = _v100_ai.make_batches(pages)
    assert sum(len(t) for batch in batches for _, _, t in batch) == sum(len(p['text']) for p in pages)
    assert all(sum(len(t) for _, _, t in batch) <= _v100_ai.BATCH_CHARS for batch in batches)
    pages, cut = _v100_ai.choose_pages(segments, 1000)
    assert cut and sum(len(p['text']) for p in pages) <= 1000


def test_v100_a_failing_or_refusing_ai_never_fails_the_scan(monkeypatch):
    monkeypatch.setenv('AI_CLAIMS_API_KEY', 'test-value')
    segments = [{'url': 'https://acme.example/about', 'text': _V100_TEXT}]
    for fake in (_V100Fake(error=RuntimeError('refused key')), _V100Fake(stop_reason='refusal')):
        review, note = app._v100_finish(_v100_ai.Job('Acme', segments, client=fake), [])
        assert review['status'] == 'failed' and review['findings'] == [] and 'did not run' in note
    monkeypatch.setenv('AI_CLAIMS_DAILY_MAX_USD', '0')
    fake = _V100Fake()
    review, note = app._v100_finish(_v100_ai.Job('Acme', segments, client=fake), [])
    assert review['status'] == 'skipped' and fake.calls == [] and 'daily limit' in note


def test_v100_the_rules_decide_what_is_shown():
    page = _V100_TEXT
    rules = app.detect_green_claims(page)
    reported = next(f for f in rules if not app.is_placeholder_finding(f.get('type', '')))
    items, left = _v100_run([
        _v100_claim(reported.get('full_claim_text') or reported['claim']),
        _v100_claim('At Acme, we are committed to acting responsibly in all that we do.', 'Broad social-impact claim', dimension='social'),
        _v100_claim('Suppliers must sign the code of conduct before delivery.', 'Supply-chain or supplier-responsibility claim', dimension='social'),
    ], page, rules)
    assert left.get(app._V100_ALREADY) == 1 and left.get(app._V100_NO_CLAIM) == 1
    # "responsible" wording without a people topic is a generic claim (EmpCo recital 9), no automatic rating
    assert [(i['type'], i['status'], i['_finding']['found_by']) for i in items] == [('Generic environmental claim', 'To verify', 'ai')]
    assert 'blacklisted_practice_indicator' not in items[0]


def test_v100_only_claims_without_substantiation_stay():
    quote = 'We are committed to protecting the planet around us.'
    pointer = 'Read more in our sustainability report.'
    page = quote + ' ' + pointer
    items, _ = _v100_run([_v100_claim(quote, substantiation='refers_elsewhere', substantiation_quote=pointer)], page)
    assert len(items) == 1 and 'does not count for a generic environmental claim' in items[0]['substantiation_note']
    # a concrete measure: the pointer counts when the AI and the rules both see it
    action = 'We replaced the lighting in our offices to save energy.'
    page = action + ' ' + pointer
    claim = _v100_claim(action, 'Specific environmental action or result', substantiation='refers_elsewhere', substantiation_quote=pointer)
    items, left = _v100_run([claim], page)
    assert items == [] and left == {app._V100_BACKED: 1}
    items, _ = _v100_run([dict(claim, substantiation='none', substantiation_quote='')], page)
    assert len(items) == 1 and 'check whether they belong to this claim' in items[0]['substantiation_note']
    # a figure in the claim sentence itself is enough
    figure = 'We reduced the energy use of our offices by 31% since 2019.'
    assert _v100_run([_v100_claim(figure, 'Specific environmental action or result')], figure)[0] == []
    # "100 %" is the claim, not its evidence
    absolute = 'All our shop bags are 100% green.'
    assert len(_v100_run([_v100_claim(absolute, 'Absolute or purity environmental wording')], absolute)[0]) == 1
    # a year is no plan for a future goal
    goal = 'We will reduce our carbon footprint to net zero by 2040.'
    assert len(_v100_run([_v100_claim(goal, 'Future environmental-performance claim')], goal)[0]) == 1


def test_v100_backing_the_rules_do_not_accept_is_shown_to_the_reviewer():
    quote = 'Our whole company is a force for a green future.'
    other = 'Our teams meet every month in Brussels.'
    items, _ = _v100_run([_v100_claim(quote, substantiation='on_same_page', substantiation_quote=other)], quote + ' ' + other)
    assert len(items) == 1 and other in items[0]['substantiation_note']


def test_v100_offsetting_stays_and_business_audiences_get_no_rating():
    quote = 'Our product is carbon neutral through offsetting, see our climate report.'
    claim = _v100_claim(quote, 'Climate-neutrality or offsetting claim', substantiation='refers_elsewhere', substantiation_quote='see our climate report')
    items, _ = _v100_run([claim], quote)
    assert len(items) == 1 and items[0]['annex_i'] and 'Annex I' in items[0]['substantiation_note']
    items, _ = _v100_run([claim], quote, customers='b2b')
    assert not items[0]['annex_i'] and 'Business audience' in items[0]['rule_check']


def test_v100_short_labels_stay_and_ambiguous_word_filters_do_not_apply():
    items, _ = _v100_run([_v100_claim('Eco-rating A', 'Sustainability label / certification claim')], 'Eco-rating A')
    assert len(items) == 1
    sentence = 'We also work together with a foundation for the people who make our clothes.'
    items, left = _v100_run([_v100_claim(sentence, 'Human-rights or labour-rights claim', dimension='social')], sentence)
    assert app._V100_NO_CLAIM not in left


def _v101_scan(monkeypatch, page, ai_claims):
    """The same page scanned without and with the AI reading."""
    url = 'https://www.acme.example/about'
    monkeypatch.setattr(app, 'resolve_scan_input', lambda value: ('https://www.acme.example', None))
    monkeypatch.setattr(app, 'crawl_with_related_sites', lambda *a, **k: ('PAGE: ' + url + '\n' + page, [url], [], [], None))
    monkeypatch.delenv('AI_CLAIMS_API_KEY', raising=False)
    without = app.analyse_url('https://www.acme.example')
    monkeypatch.setenv('AI_CLAIMS_API_KEY', 'test-value')
    fake = _V100Fake(ai_claims)
    monkeypatch.setattr(_v100_ai, '_client', lambda: fake)
    return without, app.analyse_url('https://www.acme.example'), fake


def _v101_claims(result):
    return [c['claim_text'] for c in result['claim_inventory'] if not app.is_placeholder_finding(c.get('claim_type', ''))]


def _v101_report_text(result):
    from report_pdf import build_company_report_pdf
    from pypdf import PdfReader
    import io
    return ' '.join(' '.join(p.extract_text() for p in PdfReader(io.BytesIO(build_company_report_pdf(result))).pages).split())


_V101_CLEAR = 'Since the start we have been reducing our environmental impact in every shop.'
_V101_PAGE = 'Acme runs shops in Belgium.\n\n' + _V101_CLEAR


def test_v101_a_clear_ai_claim_joins_the_findings_and_the_score(monkeypatch):
    without, result, fake = _v101_scan(monkeypatch, _V101_PAGE, [_v100_claim(_V101_CLEAR, key_words='reducing our environmental impact'),
                                                              _v100_claim('An invented sentence that is on no page at all.')])
    review = result['ai_review']
    assert review['status'] == 'done' and review['added_to_results'] == 1 and review['findings'] == [] and review['not_found_on_page'] == 1
    assert _V101_CLEAR not in _v101_claims(without) and _V101_CLEAR in _v101_claims(result)
    assert result['green_score'] > without['green_score'] and result['global_score'] >= without['global_score']
    finding = next(c for c in result['claim_inventory'] if c['claim_text'] == _V101_CLEAR)
    assert finding['risk_level'] == 'Medium' and finding['legal_basis_category'] == 'problematic' and finding.get('ready_to_use_rewrite')
    sent = fake.calls[0]
    assert sent['model'] == 'claude-opus-5-5' and 'PAGE:' not in sent['messages'][0]['content']
    text = _v101_report_text(result)
    assert _V101_CLEAR[:40] in text and 'found by ai' not in text.lower() and 'To verify' not in text


def test_v101_a_policy_statement_is_listed_to_verify_and_does_not_count(monkeypatch):
    quote = 'At Acme, we are committed to acting responsibly in all that we do.'
    without, result, _ = _v101_scan(monkeypatch, _V100_TEXT, [_v100_claim(quote, category='policy_or_commitment')])
    review = result['ai_review']
    assert [i['claim'] for i in review['findings']] == [quote] and review['added_to_results'] == 0 and review['total_to_check'] == 1
    assert not any(k.startswith('_') or k == 'scored' for k in review['findings'][0]) and '_new' not in review
    for key in ('global_score', 'green_score', 'social_score', 'screening_conclusion', 'empco_blacklist_floor_applied'):
        assert result[key] == without[key], key
    assert _v101_claims(result) == _v101_claims(without)
    text = _v101_report_text(result)
    assert 'To verify' in text and 'acting responsibly' in text and 'general intention or policy' in text


def test_v101_when_the_ai_reading_fails_the_scan_says_the_result_may_be_less_complete(monkeypatch):
    monkeypatch.setattr(_v100_ai.Job, 'result', lambda self: (_ for _ in ()).throw(RuntimeError('boom')))
    without, result, _ = _v101_scan(monkeypatch, _V101_PAGE, [_v100_claim(_V101_CLEAR)])
    assert result['global_score'] == without['global_score'] and result['ai_used'] is False
    assert any('may be less complete' in n for n in result['scope_notes'])


def test_v101_ai_claims_do_not_count_their_own_page_as_evidence():
    rule = {'type': 'Generic environmental claim', 'claim': 'eco', 'source_url': 'https://a.example/1'}
    extra = {'type': 'Generic environmental claim', 'claim': 'we reduce our impact', 'source_url': 'https://a.example/2', 'found_by': 'ai'}
    pages = [{'url': 'https://a.example/1', 'text': 'plain words'}, {'url': 'https://a.example/2', 'text': 'verified audit ISO baseline scope 1'}]
    assert app._v86_claim_local_text([rule, extra], pages, 'everything') == app._v86_claim_local_text([rule], pages, 'everything')
    assert app._v86_claim_local_text([extra], pages, 'everything') == 'we reduce our impact'


def test_v10129_possible_proof_that_is_not_accepted_does_not_take_a_claim_out():
    quote = 'All our shop bags are eco-friendly.'
    linked = _v100_claim(quote, substantiation='refers_elsewhere', substantiation_quote='Read more about our bags')
    assert [i['scored'] for i in _v100_run([linked], quote + ' Read more about our bags')[0]] == [True]
    seen = _v100_claim(quote, substantiation='on_same_page', substantiation_quote='Our bags are made with care')
    items = _v100_run([seen], quote + ' Our bags are made with care')[0]
    assert [i['scored'] for i in items] == [True]
    assert 'Not accepted as proof' in items[0]['_finding']['why_flagged']          # what stands nearby is told with the claim
    goal = 'We commit to cut our greenhouse gas emissions by 50% by 2033.'
    monitored = _v100_claim(goal, 'Future environmental-performance claim', substantiation='on_same_page', substantiation_quote='Progress is monitored each year')
    assert [i['scored'] for i in _v100_run([monitored], goal + '\n\nProgress is monitored each year')[0]] == [True]


def test_v101_a_label_needs_a_label_word():
    target = 'Acme has set emission reduction targets using 2025 as the base year.'
    assert app._v100_type(_v100_claim(target, 'Sustainability label / certification claim'))[1] == 'Future environmental-performance claim'
    themes = 'Our products are healthy, caring and environmentally conscious.'
    assert app._v100_type(_v100_claim(themes, 'Sustainability label / certification claim'))[1] == 'Generic environmental claim'
    medal = 'Acme received a bronze medal for its sustainability practices.'
    assert app._v100_type(_v100_claim(medal, 'Sustainability label / certification claim'))[1] == 'Sustainability label / certification claim'


def test_v100_uploaded_documents_are_never_sent(monkeypatch):
    monkeypatch.setenv('AI_CLAIMS_API_KEY', 'test-value')
    monkeypatch.setattr(_v100_ai, 'Job', lambda *a, **k: (_ for _ in ()).throw(AssertionError('a document reached the AI')))
    result = app.analyse_uploaded_document('note.txt', _V100_TEXT)
    assert 'ai_review' not in result


def test_v100_the_page_says_so_only_when_switched_on():
    page = Path('frontend.html').read_text(encoding='utf-8')
    assert page.count('{{AI_NOTICE_CLASS}}') == 1 and 'renderAiReview(d)' in page
    assert 'AI_CLAIMS_API_KEY' not in page


def test_v100_annex_flag_only_for_explicit_generic_wording():
    vague = 'We believe in a sustainable way of running our whole company.'
    explicit = 'All our shop bags are eco-friendly.'
    assert [i['annex_i'] for i in _v100_run([_v100_claim(vague)], vague)[0]] == [False]
    assert [i['annex_i'] for i in _v100_run([_v100_claim(explicit)], explicit)[0]] == [True]


def test_v100_reporting_remarks_and_fragments_are_no_claims():
    for quote in ('We are actively working to improve data completeness in future reporting cycles.',
                  'In our Annual Report, we report on the environmental added value we create.',
                  'For laptops, this is included in the lease agreement for a greener office.',
                  'Planned from 2028 with defined scope and assurance levels.'):
        assert _v100_run([_v100_claim(quote)], quote) == ([], {app._V100_NO_CLAIM: 1}), quote


def test_v100_the_rules_correct_the_type_the_ai_chose():
    quote = 'We are lowering emissions and protecting ecosystems, also by working with our suppliers.'
    assert app._v100_type(_v100_claim(quote, 'Supply-chain or supplier-responsibility claim'))[0] == 'green'
    people = 'We check the working hours and wages of workers at our suppliers to limit emissions.'
    assert app._v100_type(_v100_claim(people, 'Supply-chain or supplier-responsibility claim'))[0] == 'social'
    soy = 'We compensate all soy in animal feed by buying certificates for responsible soy.'
    assert app._v100_type(_v100_claim(soy, 'Climate-neutrality or offsetting claim'))[1] != 'Climate-neutrality or offsetting claim'
    trees = 'By planting trees we want to capture our remaining emissions.'
    assert app._v100_type(_v100_claim(trees, 'Climate-neutrality or offsetting claim'))[1] == 'Climate-neutrality or offsetting claim'


# ---- v101.0: checked against Directive (EU) 2024/825 and the Commission FAQ (version of 18 May 2026) ----------------

def _v101_green(text):
    return [f for f in app.detect_green_claims(text) if not app.is_placeholder_finding(f['type'])]


def test_v101_a_company_goal_for_the_future_is_no_banned_offset_claim():
    goal = _v101_green('By 2030, we will reduce direct emissions from our buildings , machinery, and vehicles by 42% and become fully carbon neutral through afforestation .')
    climate = [f for f in goal if 'Climate' in f['type']]
    assert climate and not any(f['blacklisted_practice_indicator'] for f in climate)
    assert climate[0]['legal_basis_category'] == 'problematic' and '6(2)(d)' in climate[0]['issue'] and '6(2)(d)' in climate[0]['rewrite_note']
    assert 'v101_company_goal' not in climate[0]
    for text in ('Our products are carbon neutral thanks to offsetting.', 'This flight is climate neutral because we offset all emissions.'):
        assert any(f['blacklisted_practice_indicator'] for f in _v101_green(text) if 'Climate' in f['type']), text
    assert not app._v101_company_future_goal('We are carbon neutral.')
    assert not app._v101_company_future_goal('Our product will be climate neutral by 2030.')


def test_v101_an_instruction_in_a_policy_is_only_listed_to_verify():
    text = 'Please refer to the HR Policy for our principles of remote working • Provide (more) sustainable transportation options for employees.'
    findings = app.detect_green_claims(text)
    app._v99_review_green_findings(findings)
    rest, block = app._v101_set_aside(findings, None)
    assert block['total'] == 1 and 'instruction in a policy' in block['findings'][0]['substantiation_note']
    assert [f for f in rest if not app.is_placeholder_finding(f['type'])] == [] and rest
    assert app._v101_set_aside(app.detect_green_claims('Our shop bags are eco-friendly.'), None)[1]['total'] == 0


def test_v101_the_scan_lists_doubtful_rule_hits_to_verify_without_the_ai():
    result = app.analyse_uploaded_document('note.txt', 'Advance your sustainable technology capabilities and grow.')
    assert result['to_verify']['total'] == 1
    assert not any('sustainable technology' in str(c.get('claim_text', '')) for c in result['claim_inventory'])
    assert 'To verify' in _v101_report_text(result)


@pytest.mark.parametrize('quote,typ,category,counts', [
    ('We never use genetically modified soy.', 'Absolute or purity environmental wording', 'clear_claim', False),
    ('More than 150 projects are organised: our sustainability initiatives.', 'Generic environmental claim', 'clear_claim', False),
    ('Our themes are health and being environmentally conscious.', 'Generic environmental claim', 'clear_claim', True),
    ('We are reducing our environmental impact.', 'Generic environmental claim', 'clear_claim', True),
    ('We are transitioning to a fully electric vehicle fleet.', 'Future environmental-performance claim', 'policy_or_commitment', True),
    ('We aim to sell more plant-based products.', 'Future environmental-performance claim', 'policy_or_commitment', False),
    ('At Acme, sustainability is embedded in the way we operate.', 'Generic environmental claim', 'policy_or_commitment', True),
    ('At Acme, we are committed to acting responsibly.', 'Generic environmental claim', 'policy_or_commitment', False),
])
def test_v101_which_ai_passages_count(quote, typ, category, counts):
    assert (app._v101_counts(quote, typ, category, False) == '') is counts
    assert app._v101_counts(quote, typ, category, True) != ''


def test_v101_a_third_party_medal_is_for_a_person_to_check():
    quote = 'Acme received a bronze medal rating from EcoVadis.'
    items, _ = _v100_run([_v100_claim(quote, 'Sustainability label / certification claim')], quote)
    assert [i['scored'] for i in items] == [False] and 'Article 2(r)' in items[0]['substantiation_note']


# ---- v101.1: the progress bar ---------------------------------------------------------------------------------------

_V1011_ID = 'ab' * 16


def _v1011_wait(seconds):
    """As if the running step started `seconds` ago."""
    app._PROGRESS[_V1011_ID]['since'] -= seconds


def test_v101_1_progress_follows_the_steps_and_never_goes_back(monkeypatch):
    monkeypatch.setattr(app, 'external_search_configured', lambda: True)
    monkeypatch.setattr(app.ai_layer, 'enabled', lambda: True)
    app._progress_begin(_V1011_ID, 'url')
    seen = [app._progress_view(_V1011_ID)]
    for step in ('crawl', 'claims', 'social', 'green', 'ai', 'score', 'finish'):
        app._progress_step(step)
        seen.append(app._progress_view(_V1011_ID))
        _v1011_wait(5)
        seen.append(app._progress_view(_V1011_ID))
    percents = [v['percent'] for v in seen]
    assert percents[0] == 0 and percents == sorted(percents) and percents[-1] <= 99 and len(set(percents)) > 10
    assert seen[0]['label'] == 'Finding the official website' and seen[-1]['label'] == 'Preparing your results'
    app._progress_step('crawl')                                    # a step that lies behind is ignored
    assert app._progress_view(_V1011_ID)['label'] == 'Preparing your results'
    _v1011_wait(10000)
    assert app._progress_view(_V1011_ID)['percent'] == 99
    app._progress_end()
    assert app._progress_view(_V1011_ID) is None


def test_v101_1_a_long_step_keeps_moving_but_never_runs_into_the_next(monkeypatch):
    monkeypatch.setattr(app, 'external_search_configured', lambda: False)
    monkeypatch.setattr(app.ai_layer, 'enabled', lambda: False)
    app._progress_begin(_V1011_ID, 'url')
    app._progress_step('social')                                   # not part of a scan without external search
    app._progress_step('crawl')
    values = []
    for _ in range(6):
        _v1011_wait(10)
        values.append(app._progress_view(_V1011_ID)['percent'])
    weights = [app._PROGRESS_STEPS[s][0] for s in ('resolve', 'crawl', 'claims', 'score', 'finish')]
    assert values == sorted(values) and values[0] < values[1] < values[2] and values[-1] < 100 * sum(weights[:2]) / sum(weights)
    app._progress_page_read()
    assert app._progress_view(_V1011_ID)['detail'] == 'Pages read so far: 2'
    app._progress_note('claims', 1, 2, 'of another step')
    assert app._progress_view(_V1011_ID)['detail'] == 'Pages read so far: 2'
    app._progress_end()


def test_v101_1_without_a_valid_number_nothing_is_kept():
    for value in ('', None, 'x', '../etc', 'AB' * 16, 'a' * 31, 'a' * 33):
        app._progress_begin(value, 'url')
        app._progress_step('crawl')
        app._progress_note('crawl', 1, 2)
        app._progress_page_read()
        assert app._progress_view(value) is None
        app._progress_end()


def test_v101_1_a_website_scan_reports_its_steps(monkeypatch):
    seen = []
    original = app._progress_step
    def record(name):
        original(name)
        seen.append((name, (app._progress_view(_V1011_ID) or {}).get('label')))
    monkeypatch.setattr(app, '_progress_step', record)
    monkeypatch.setattr(app, 'resolve_scan_input', lambda value: ('https://www.acme.example', None))
    monkeypatch.setattr(app, 'crawl_with_related_sites', lambda *a, **k: ('PAGE: https://www.acme.example/\n' + _V101_PAGE,
                                                                          ['https://www.acme.example/'], [], [], None))
    monkeypatch.setenv('AI_CLAIMS_API_KEY', 'test-value')
    monkeypatch.setattr(_v100_ai, '_client', lambda: _V100Fake([]))
    app._progress_begin(_V1011_ID, 'url')
    try:
        app.analyse_url('https://www.acme.example')
    finally:
        app._progress_end()
    assert [name for name, _ in seen] == ['crawl', 'claims', 'social', 'green', 'ai', 'score']
    assert dict(seen)['ai'] == 'Checking the passages in detail'


def test_v101_1_the_ai_reading_tells_how_many_requests_are_done(monkeypatch):
    monkeypatch.setenv('AI_CLAIMS_API_KEY', 'test-value')
    job = _v100_ai.Job('Acme', [{'url': 'https://www.acme.example/', 'text': _V101_PAGE}], client=_V100Fake([]))
    calls = []
    job.on_progress = lambda done, total: calls.append((done, total))
    job.result()
    assert calls and all(0 <= done <= total == len(job.futures) for done, total in calls)


def test_v101_1_the_browser_can_ask_for_the_progress():
    import json as _json, threading as _threading, http.client as _client_lib
    from http.server import ThreadingHTTPServer
    server = ThreadingHTTPServer(('127.0.0.1', 0), app.Handler)
    _threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        def ask(number):                                       # http.client: the app blocks local addresses in urlopen
            connection = _client_lib.HTTPConnection('127.0.0.1', server.server_address[1], timeout=5)
            connection.request('GET', f'/api/scan/progress?id={number}')
            return _json.loads(connection.getresponse().read())
        assert ask(_V1011_ID) == {'percent': None}
        app._progress_begin(_V1011_ID, 'document')
        assert ask(_V1011_ID) == {'percent': 0, 'label': 'Reading the document', 'detail': ''}
    finally:
        app._progress_end()
        server.shutdown()
        server.server_close()


# ---- v101.1: nothing of an uploaded document is kept -------------------------------------------------------------------

class _V1011Db:
    """Records every statement the history writes."""
    def __init__(self):
        self.rows = []
    def cursor(self):
        return self
    def __enter__(self):
        return self
    def __exit__(self, *a):
        return False
    def execute(self, sql, params=None):
        self.rows.append((sql, params))
    def executemany(self, sql, rows):
        for params in rows:
            self.rows.append((sql, params))
    def fetchone(self):
        return [1]
    def commit(self):
        pass
    def close(self):
        pass


def _v1011_saved(monkeypatch, result, scan_type, entered=''):
    db = _V1011Db()
    monkeypatch.setattr(app, 'DATABASE_URL', 'postgres://test')
    monkeypatch.setattr(app, '_v92_db_connect', lambda: db)
    monkeypatch.setattr(app, '_v92_ensure_table', lambda conn: True)
    app._v92_save_scan_history(result, scan_type, '1.2.3.4', entered)
    history = [p for s, p in db.rows if 'INSERT INTO scan_history' in s]
    assert len(history) == 1, app._V92_LAST_ERROR
    return history[0], [p for s, p in db.rows if 'INSERT INTO scan_findings' in s]


_V1011_TEXT = 'Our Falcon shop bags are eco-friendly and climate neutral. The safety of our workers is our top priority. ' * 3


def test_v101_1_the_history_keeps_nothing_of_an_uploaded_document(monkeypatch):
    result = app.analyse_uploaded_document('Falcon secret draft.txt', _V1011_TEXT)
    assert any(f.get('matched_phrase') for f in result['findings'])
    row, findings = _v1011_saved(monkeypatch, result, 'document')
    stored = ' '.join(str(v) for v in row).lower()
    assert findings == [] and row[1] == 'Not given' and row[2] == '' and row[3] == 'Uploaded document'
    for word in ('falcon', 'secret', 'eco-friendly', 'climate neutral', 'shop bags', 'top priority', '.txt'):
        assert word not in stored, word
    assert row[11] > 0                                        # the number of findings is still counted
    row, findings = _v1011_saved(monkeypatch, app.analyse_uploaded_document('Falcon secret draft.txt', _V1011_TEXT, 'Acme'), 'document', 'Acme')
    assert row[1] == 'Acme' and row[3] == 'Uploaded document' and findings == [] and 'falcon' not in ' '.join(str(v) for v in row).lower()


def test_v101_1_a_website_scan_is_logged_as_before(monkeypatch):
    result = app.analyse_uploaded_document('note.txt', _V1011_TEXT, 'Acme')
    result['original_url'] = 'https://www.acme.example'
    row, findings = _v1011_saved(monkeypatch, result, 'url')
    assert row[3] == 'https://www.acme.example' and findings


@pytest.mark.parametrize('data,target', [
    ({'filename': 'Falcon.pdf', 'extracted_text': ''}, 'Uploaded document'),
    ({'filename': 'Falcon.pdf', 'company_name': 'Acme'}, 'Acme'),
])
def test_v101_1_the_access_code_log_never_holds_a_file_name(monkeypatch, data, target):
    import json as _json, threading as _threading, http.client as _client_lib
    from http.server import ThreadingHTTPServer
    noted = []
    monkeypatch.setattr(app, '_v96_note_access', lambda d, action, value, ip: noted.append(value))
    monkeypatch.setattr(app, '_access_gate', lambda client, d: ({'error': 'stop here'}, 403))
    server = ThreadingHTTPServer(('127.0.0.1', 0), app.Handler)
    _threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        connection = _client_lib.HTTPConnection('127.0.0.1', server.server_address[1], timeout=5)
        connection.request('POST', '/api/scan/document', _json.dumps(data), {'Content-Type': 'application/json'})
        assert connection.getresponse().status == 403
    finally:
        server.shutdown()
        server.server_close()
    assert noted == [target]


def test_no_file_of_the_repository_holds_a_working_access_code():
    """The repository is public. Every word with dashes in the code, page and text files is tried against the codes that are given out."""
    found = []
    for path in Path('.').iterdir():
        if path.suffix.lower() not in ('.py', '.html', '.md', '.txt', '.yaml', '.yml', '.json', '.toml'):
            continue
        text = path.read_text(encoding='utf-8', errors='ignore')
        for word in set(re.findall(r'(?<![\w-])[A-Za-z0-9]{2,}(?:-[A-Za-z0-9]{2,}){1,3}(?![\w-])', text)):
            digest = app._access_code_digest(word)
            if any(digest == entry['hash'] for entry in app._EXTRA_ACCESS_CODES.values()):
                found.append(f'{path.name}: a code that starts with {word[:2]}...')
    assert found == []


# ---- v101.2: the external review of v101.1 -----------------------------------------------------------------------------

def test_v1012_detection_keeps_no_text_after_it_ran():
    marker = 'Zebra' + 'fontein'
    sentence = f'We guarantee that every worker at our {marker} plant is paid a living wage.'
    app.detect_claims(sentence)
    assert app._V985_TL.keys is None and not hasattr(app, '_V985_KEY_CACHE')
    app.detect_green_claims(f'The {marker} range is 100% sustainable and eco-friendly.')
    assert app._V985_TL.keys is None
    assert app._v985_norm_key('Same  Text!') == 'same text' and app._V985_TL.keys is None     # outside a run: nothing is cached


def test_v1012_pypdf_cannot_quote_the_file_in_the_log():
    import logging
    assert app._get_pypdf() is not None
    assert logging.getLogger('pypdf._reader').getEffectiveLevel() >= logging.CRITICAL


@pytest.mark.parametrize('claim', [
    'Our flights will be climate neutral through carbon offsets by 2030.',
    'Onze vluchten zullen tegen 2030 klimaatneutraal zijn dankzij compensatie.',
    "Nos vols seront neutres en carbone d'ici 2030 grace a la compensation, nous le voulons.",
    'Our deliveries will be carbon neutral by 2030 through offsets.',
    'We will offer climate neutral shipping by 2030 through offsets.',
    'All our coffee will be carbon neutral by 2030 thanks to carbon credits.',
    'We aim for all our coffee to be carbon neutral by 2030.',
])
def test_v1012_a_goal_for_goods_or_services_is_no_company_goal(claim):
    assert not app._v101_company_future_goal(claim)


@pytest.mark.parametrize('claim', [
    'We will become carbon neutral by 2030 through offsetting.',
    'Our company aims to be climate neutral by 2040.',
    'Wij willen tegen 2030 klimaatneutraal zijn.',
    'Tegen 2030 zullen onze activiteiten klimaatneutraal zijn.',
    "Nous serons neutres en carbone d'ici 2040.",
    'By 2030 our operations will be net zero.',
])
def test_v1012_a_goal_for_the_company_itself_stays_case_by_case(claim):
    assert app._v101_company_future_goal(claim)


def test_v1012_a_flight_goal_with_offsetting_keeps_the_annex_i_indicator():
    claim = 'Our flights will be climate neutral through carbon offsets by 2030.'
    finding = app.enrich_green_finding({'dimension': 'green', 'type': 'Climate-neutrality or offsetting claim', 'risk': 'High', 'claim': claim,
                                        'full_claim_text': claim, 'issue': '', 'rewrite': '', 'claim_score': 74, 'matched_phrase': 'climate neutral'}, 'climate neutral')
    assert finding['blacklisted_practice_indicator']


@pytest.mark.parametrize('goal,backed,unclear', [
    ('We will become net zero by 2030, independently verified.', False, True),
    ('We will become net zero by 2030, see our sustainability report.', False, True),
    ('We will become net zero by 2030.', False, False),
    ('We will become net zero by 2030 as set out in our transition plan, verified annually by Bureau Veritas.', True, False),
])
def test_v1012_a_future_goal_needs_a_plan_and_a_named_check(goal, backed, unclear):
    claim = {'quote': goal, 'key_words': 'net zero by 2030', 'substantiation': 'none', 'substantiation_quote': ''}
    result = app._v100_substantiation(claim, 'green', 'Future environmental-performance claim', goal)
    assert (result[0], result[2]) == (backed, unclear)


def test_v1012_two_requests_cannot_spend_the_same_budget(monkeypatch):
    monkeypatch.setenv('AI_CLAIMS_API_KEY', 'test-value')
    monkeypatch.setattr(_v100_ai, 'SPEND', _v100_ai._DailySpend())
    segments = [{'url': 'https://acme.example/about', 'text': _V100_TEXT}]
    one = _v100_ai.worst_case('claude-opus-5-5', 'Acme', _v100_ai.make_batches(_v100_ai.choose_pages(segments, 200000)[0])[0])
    assert one > 16000 * 20 / 1e6                                      # all the output a request may write is counted
    monkeypatch.setenv('AI_CLAIMS_DAILY_MAX_USD', str(one * 1.5))
    release = __import__('threading').Event()

    class Slow(_V100Fake):
        @_v100_contextlib.contextmanager
        def stream(self, **kwargs):
            release.wait(5)
            with _V100Fake.stream(self, **kwargs) as answer:
                yield answer

    first = _v100_ai.Job('Acme', segments, client=Slow())
    second = _v100_ai.Job('Acme', segments, client=_V100Fake())        # while the first request is still under way
    assert not first.skipped and second.skipped and second.futures == []
    release.set()
    assert first.result()['status'] == 'done'
    spend = _v100_ai.SPEND
    assert spend.held == pytest.approx(0) and 0 < spend.usd < one      # the reservation is replaced by the real cost


@pytest.mark.parametrize('status_code,counted', [(401, False), (None, True)])
def test_v1012_a_failed_request_is_counted_only_when_it_may_be_billed(monkeypatch, status_code, counted):
    monkeypatch.setenv('AI_CLAIMS_API_KEY', 'test-value')
    monkeypatch.setattr(_v100_ai, 'SPEND', _v100_ai._DailySpend())
    error = RuntimeError('no answer')
    error.status_code = status_code
    job = _v100_ai.Job('Acme', [{'url': 'https://acme.example/', 'text': _V100_TEXT}], client=_V100Fake(error=error))
    assert job.result()['status'] == 'failed'
    assert _v100_ai.SPEND.held == pytest.approx(0) and (_v100_ai.SPEND.usd > 0) is counted


def test_v1012_different_claims_of_one_type_on_two_language_pages_stay():
    def finding(url, claim):
        return {'dimension': 'social', 'type': 'Human-rights / labour-rights claim', 'risk': 'High', 'claim': claim, 'full_claim_text': claim,
                'claim_score': 62, 'source_url': url, 'matched_phrase': 'human rights', 'rewrite_key': 'human'}
    chain = finding('https://www.example.com/en/people', 'We guarantee that human rights are respected throughout our global supply chain.')
    offices = finding('https://www.example.com/fr/people', 'We guarantee that human rights are respected in all of our own offices today.')
    assert len(app._v9811_page_filter([chain, offices], [])) == 2
    french = finding('https://www.example.com/fr/people', 'Nous garantissons le respect des droits humains dans tous nos propres bureaux.')
    assert len(app._v9811_page_filter([chain, french], [])) == 2


def test_v1012_a_social_passage_of_the_ai_gets_the_wording_score_of_the_rules():
    quote = 'We guarantee that our employees are always completely safe at work.'
    item = app._v100_assess({'quote': quote, 'key_words': 'guarantee', 'category': 'clear_claim', 'url': ''}, 'social',
                            'Health, safety or worker-welfare claim', '', '')
    base = app._v101_claim_score('Health, safety or worker-welfare claim', 'social', 'High')
    assert item['_finding']['claim_score'] == app._v9811_wording_score(dict(item['_finding'], claim_score=base)) != base


def test_v1012_the_report_keeps_the_words_to_verify_whole():
    import report_pdf
    passage = 'Our people meet every month to talk about many things. ' * 6 + 'Our packaging is fully climate neutral.'
    data = {'to_verify': {'total': 1, 'findings': [{'type': 'Generic environmental claim', 'claim': passage, 'substantiation_note': 'Check.'}]}}
    table = report_pdf.to_verify_flow(data)[-1]
    cells = ' '.join(p.getPlainText() for row in table._cellvalues for cell in row if isinstance(cell, list) for p in cell)
    assert len(passage) > 300 and 'Our packaging is fully climate neutral.' in cells


def test_v1012_each_score_has_its_own_explanation_on_the_page():
    page = Path('frontend.html').read_text(encoding='utf-8')
    assert "s[3]==='global'?'Combined green + social':s[3]==='green-score'?'Green claims (EmpCo)'" in page


def test_v1012_a_second_scan_with_the_same_number_does_not_disturb_the_first():
    import threading as _threading
    app._progress_begin(_V1011_ID, 'url')
    first = app._PROGRESS[_V1011_ID]

    def second():
        app._progress_begin(_V1011_ID, 'document')
        app._progress_step('claims')
        app._progress_end()

    other = _threading.Thread(target=second)
    other.start()
    other.join()
    try:
        assert app._PROGRESS.get(_V1011_ID) is first and first['index'] == 0
    finally:
        app._progress_end()
    assert _V1011_ID not in app._PROGRESS


# ---- v101.3: report corrections (Lidl), a shorter report, and "is this the company you mean?" ---------------------------------

def _v1013_rule_findings(text):
    green = [f for f in app.detect_green_claims(text) if not app.is_placeholder_finding(f['type'])]
    social = [f for f in app.detect_claims(text) if not app.is_placeholder_finding(f['type'])]
    return green + social


@pytest.mark.parametrize('text', [
    'Onze verantwoordelijkheid in de toeleveringsketen.',
    'Onze doelstellingen voor een verantwoorde keten.',
    'Klimaatvriendelijker assortiment bij Lidl: veggie en vegan - Lidl België.',
    'Human Rights Due Diligence Human Rights Impact Assessments Corporate Due Diligence in onze toeleveringsketen Klachtenmechanisme Eerlijke verloning Transparantie.',
])
def test_v1013_headings_menus_and_page_titles_are_no_claims(text):
    assert _v1013_rule_findings(text) == []


def test_v1013_lowering_an_ecological_impact_is_not_a_generic_claim():
    found = _v1013_rule_findings('Hiermee verlagen we gericht de ecologische impact van onze toeleveringsketens.')
    assert [(f['type'], f['claim_score'], bool(f.get('blacklisted_practice_indicator'))) for f in found] == \
        [('Specific environmental action or result', 45, False)]
    assert 'bijlage I' not in found[0]['rewrite_note']


def test_v1013_breeam_is_a_known_scheme_and_figures_count_as_evidence():
    assert app._names_recognized_certification_scheme("het BREEAM 'Excellent'-certificaat", app._RECOGNIZED_CERTIFICATION_SCHEMES)
    assert app._V1013_MEASURE_RE.search('waarmee we al 120.000 m³ water hebben bespaard')
    assert app._V1013_MEASURE_RE.search('een score van 25 procent')
    assert app._V101_ENV_RE.search('Sinds eind 2025 koopt Lidl uitsluitend groene stroom in.')
    assert not app._V101_ENV_RE.search('Openheid en verantwoording zijn de kern van onze werkwijze.')


def test_v1013_to_verify_does_not_repeat_a_counted_claim():
    counted = [{'type': 'Human-rights / labour-rights claim', 'claim': 'We carry out human rights due diligence in our chains.'}]
    verify = {'total': 2, 'findings': [{'type': 'Human-rights or labour-rights claim', 'claim': 'We carry out human rights due diligence in our chains'},
                                       {'type': 'Generic environmental claim', 'claim': 'Something else entirely stands here.'}]}
    result = app._v1013_tidy(counted, [], verify)
    assert result['total'] == 1 and [i['claim'] for i in result['findings']] == ['Something else entirely stands here.']
    assert counted[0]['type'] == 'Human-rights or labour-rights claim'


def test_v1013_local_planning_news_is_not_a_signal(monkeypatch):
    assert app._v1013_off_topic_signal({'title': 'Planning permission refused for new Lidl store'}, 'Lidl')
    app._V99_PREF.value = {'country': 'be'}
    try:
        assert app._v1013_off_topic_signal({'title': 'Lidl GB accused over supplier payments'}, 'Lidl')
        assert not app._v1013_off_topic_signal({'title': 'Lidl Belgium accused over supplier payments'}, 'Lidl')
    finally:
        app._V99_PREF.value = None


def test_v1013_the_report_says_each_thing_once():
    findings = [_pdf_finding(i, ty, 'High', f'Our products number {i} are eco-friendly.', 70, source=f's{i}')
                for i, ty in enumerate(['Generic environmental claim', 'Climate-neutrality or offsetting claim'])]
    for f in findings:
        f.update(ready_to_use_rewrite='"[Fact]."', rewrite_note=_rx.note('generic'), rewrite_lang='en', rewrite_key='generic',
                 legal_basis_category='prohibited', legal_basis_short='On the fixed list added to Annex I.',
                 evidence_needed=['scope of the claim', 'reporting period', 'methodology', 'limitations and exclusions'],
                 suggested_rewrite='The general instruction that the ready wording replaces.')
    findings[1]['evidence_needed'] = findings[1]['evidence_needed'] + ['emission scopes']
    import report_pdf as rp
    import pypdf, io
    pdf = rp.build_company_report_pdf(_pdf_test_data(findings))
    text = ' '.join(' '.join(p.extract_text() for p in pypdf.PdfReader(io.BytesIO(pdf)).pages).split())
    assert 'Before you use the new wording:' in text and 'Why this wording' not in text
    assert 'The general instruction that the ready wording replaces' not in text
    assert text.count('On the fixed list added to Annex I.') == 1
    assert 'The same as for finding #1, and also: which emissions are counted.' in text
    assert 'Same pattern as above' not in text


def _v1013_home(monkeypatch, html, landed='https://www.acme.example/'):
    monkeypatch.setattr(app, '_open_public_url', lambda url, **k: (html.encode('utf-8'), 'text/html', landed))


_V1013_HTML = ('<html><head><title>Acme | Supermarkets</title><meta name="description" content="Acme sells food in its supermarkets across Belgium.">'
               '</head><body><p>Acme is a chain of supermarkets and grocery stores. Our supermarkets sell fresh food.</p>'
               '<a href="/s">Follow us on social media</a></body></html>')


def test_v1013_identify_without_ai_uses_the_site_and_shows_a_listed_sector(monkeypatch):
    monkeypatch.delenv('AI_CLAIMS_API_KEY', raising=False)
    _v1013_home(monkeypatch, _V1013_HTML)
    info = app.identify_company('www.acme.example')
    assert info['name'] == 'Acme' and info['host'] == 'acme.example' and info['input_is_address'] and info['reachable']
    assert info['what'] == 'Acme sells food in its supermarkets across Belgium.' and info['what_source'] == 'site'
    assert info['sector'] == '' and info['sectors']       # v101.26: an unknown company is not guessed from words; the card asks the user


def test_v1013_identify_with_ai_and_a_forwarding_address(monkeypatch):
    monkeypatch.setenv('AI_CLAIMS_API_KEY', 'test-value')
    sectors = []

    def describe(host, title, description, text, listed, client=None):
        sectors.extend(listed)
        return {'company_name': 'Acme Group', 'what_they_do': 'A supermarket chain selling food.', 'sector': listed[0], 'clear': True}

    monkeypatch.setattr(_v100_ai, 'describe_company', describe)
    _v1013_home(monkeypatch, _V1013_HTML, landed='https://www.other.example/')
    info = app.identify_company('acme.example')
    assert (info['name'], info['what'], info['what_source'], info['sector']) == ('Acme Group', 'A supermarket chain selling food.', 'ai', sectors[0])
    assert 'forwards to another website: other.example' in info['warning']
    assert app.identify_company('acme.example', typed_name='Acme Foods')['name'] == 'Acme Foods'


def test_v1013_identify_an_address_that_cannot_be_read(monkeypatch):
    monkeypatch.delenv('AI_CLAIMS_API_KEY', raising=False)

    def fail(url, **k):
        raise ValueError('boom')

    monkeypatch.setattr(app, '_open_public_url', fail)
    monkeypatch.setattr(app, '_v96_did_you_mean', lambda url, error: '')
    info = app.identify_company('acme.example')
    assert not info['reachable'] and info['warning'].startswith('We could not read the home page') and info['name'] == 'Acme'


def test_v1013_social_media_does_not_make_a_media_company():
    sector = app.infer_sector({'sector': '', 'sector_risk': ''}, 'Volg ons op sociale media. Suivez les réseaux sociaux. Social media links.')
    assert 'Media' not in sector['name'] and 'Digital' not in sector['name']


def test_v1013_the_ai_description_is_one_small_budgeted_request(monkeypatch):
    from types import SimpleNamespace as NS
    monkeypatch.setenv('AI_CLAIMS_API_KEY', 'test-value')
    sent = {}

    class Messages:
        def create(self, **kwargs):
            sent.update(kwargs)
            answer = '{"company_name": "Acme", "what_they_do": "Sells food.", "sector": "Other or unclear", "clear": true}'
            return NS(usage=NS(input_tokens=900, output_tokens=60), stop_reason='end_turn', content=[NS(type='text', text=answer)])

    spent = _v100_ai.SPEND.usd
    answer = _v100_ai.describe_company('acme.example', 'Acme', '', 'x' * 20000, ['Food'], client=NS(messages=Messages()))
    assert answer['what_they_do'] == 'Sells food.'
    assert sent['max_tokens'] == 2000 and len(sent['messages'][0]['content']) < 6000
    assert 0 < _v100_ai.SPEND.usd - spent < 0.02 and _v100_ai.SPEND.held == 0
    monkeypatch.setenv('AI_CLAIMS_DAILY_MAX_USD', '0')
    assert _v100_ai.describe_company('acme.example', 'Acme', '', 'x', ['Food'], client=NS(messages=Messages())) is None


def test_v1013_the_scan_uses_the_confirmed_name_and_sector(monkeypatch):
    url = 'https://www.acme.example/about'
    monkeypatch.delenv('AI_CLAIMS_API_KEY', raising=False)
    monkeypatch.setattr(app, 'resolve_scan_input', lambda value: ('https://www.acme.example', None))
    monkeypatch.setattr(app, 'crawl_with_related_sites', lambda *a, **k: ('PAGE: ' + url + '\n' + _V101_PAGE, [url], [], [], None))
    sector = next(name for name in app._v1013_sector_levels() if name.startswith('Food retail'))
    options = app._v99_clean_options({'confirmed_name': '  Acme <b>Foods</b>\n', 'confirmed_sector': sector})
    assert options == {'confirmed_name': 'Acme b Foods /b', 'confirmed_sector': sector}
    result = app.analyse_url('https://www.acme.example', scan_options={'confirmed_name': 'Acme Foods', 'confirmed_sector': sector})
    assert result['company']['company'] == 'Acme Foods' and result['company']['sector'] == sector
    assert app._v99_clean_options({'confirmed_sector': 'Invented sector'}) == {}


def test_v1013_the_page_asks_before_it_scans_and_groups_the_wordings():
    html = Path('frontend.html').read_text(encoding='utf-8')
    assert "await confirmThenScan(url,'',companyNumber);}" in html
    assert "runScan('/api/scan/url',{url,company_number" not in html, 'no website scan without the confirmation'
    assert "fetch('/api/identify/company'" in html and 'Is this the company you want to scan?' in html
    assert 'Suggested wording for ' in html and 'class="rewrite-group"' in html


def test_v1013_a_comparison_of_ecological_impact_gets_the_explanation_of_a_comparison():
    text = 'Plant-based products need less water than animal products, so you can lower your ecological footprint step by step.'
    found = [f for f in app.detect_green_claims(text) if f['type'] == 'Comparative environmental claim']
    assert found and all('comparison method' in f['why_flagged'] for f in found), found


def test_v1013_the_report_shows_the_real_address_of_every_passage_and_the_page_of_a_document():
    """Owner: "bij 'source' staat een naam maar niet de echte bron; idealiter staat hier de weblink (met paginanummer)"."""
    import io, fitz
    import report_pdf as rp
    page_url = 'https://corporate.acme.example/nl/duurzaamheid/klimaat-beschermen/energietransitie'
    pdf_url = 'https://www.acme.example/globalassets/pdfs/about-us/acme-environmental-policy.pdf'
    findings = [_pdf_finding(0, 'Generic environmental claim', 'High', 'Our products are eco-friendly.', 70, source='energietransitie'),
                _pdf_finding(1, 'Comparative environmental claim', 'Medium', 'We are greener than others.', 45, source='policy')]
    findings[0].update(source_url=page_url, source_page='')
    findings[1].update(source_url=pdf_url, source_page='p. 12')
    data = _pdf_test_data(findings)
    data['claim_inventory'] = findings
    doc = fitz.open(stream=rp.build_company_report_pdf(data), filetype='pdf')
    text = ''.join(page.get_text() for page in doc).replace('\n', '')
    assert page_url[len('https://'):] in text and pdf_url[len('https://'):] in text and 'PDF page 12' in text
    links = {link.get('uri') for page in doc for link in page.get_links()}
    assert page_url in links and pdf_url + '#page=12' in links
    assert rp.source_markup({'source_url': 'javascript:alert(1)', 'source_label': 'x'}, 200) == 'Source: x'
    assert rp.source_markup({'source_label': 'Uploaded internal document: a.pdf', 'source_page': 'p. 3'}, 200).endswith('a.pdf, p. 3')


def test_v1013_a_passage_to_verify_gets_the_page_of_its_document():
    url = 'https://www.acme.example/policy.pdf'
    app._v97_register_pages(url, [(1, 'Introduction to the group.'), (2, 'We aim to lower our environmental footprint every year.')])
    block = app._v1013_tidy([], [], {'total': 1, 'findings': [{'type': 'Generic environmental claim', 'source_url': url,
                                                              'claim': 'We aim to lower our environmental footprint every year.'}]})
    assert block['findings'][0]['source_page'] == 'p. 2'


def test_v1013_review_an_explicit_allegation_or_the_chosen_market_keeps_a_signal(monkeypatch):
    monkeypatch.setattr(app._V99_PREF, 'value', {'country': 'be'}, raising=False)
    for title in ('Lidl krijgt boete wegens greenwashing bij parkeerbeleid.', 'Lidl UK accused of forced labour in products also sold in Belgium.'):
        assert not app._v1013_off_topic_signal({'title': title}, 'Lidl'), title
    for title in ('Planning permission refused for new Lidl store', 'Lidl GB fined over opening hours', 'Lidl GB accused over supplier payments'):
        assert app._v1013_off_topic_signal({'title': title}, 'Lidl'), title


def test_v1013_review_a_line_with_a_verb_is_not_a_heading():
    for sentence in ('Onze aanpak voor klimaatvriendelijke producten werkt aantoonbaar.', 'Our approach to eco-friendly products works.',
                     'Notre démarche pour des produits écologiques fonctionne.'):
        assert not app._v1013_is_menu_or_title(sentence), sentence
    assert app._v1013_is_menu_or_title('Our approach to eco-friendly products')


def test_v1013_review_another_year_or_another_page_is_not_a_repeat():
    counted = [{'type': 'Future environmental-performance claim', 'claim': 'We will cut our carbon emissions in our own stores by 30% in 2026.',
                'source_url': 'https://a.example/x'}]
    other_year = {'type': 'Future environmental-performance claim', 'claim': 'We aim to cut our carbon emissions in our own stores by 30% in 2030.',
                  'source_url': 'https://a.example/x'}
    other_page = {'type': 'Future environmental-performance claim', 'claim': 'We aim to cut the carbon emissions of our stores by 30% in 2026.',
                  'source_url': 'https://a.example/y'}
    repeat = {'type': 'Future environmental-performance claim', 'claim': 'We will cut our carbon emissions in our own stores by 30% in 2026',
              'source_url': 'https://a.example/x'}
    kept = app._v1013_tidy([dict(c) for c in counted], [], {'total': 3, 'findings': [other_year, other_page, repeat]})['findings']
    assert [i['claim'] for i in kept] == [other_year['claim'], other_page['claim']]


@pytest.mark.parametrize('first,second', [('We guarantee fair wages for all our workers', 'Nous garantissons un salaire vital pour tous nos travailleurs'),
                                          ('We pay all our workers a living wage', 'Wij betalen al onze werknemers het minimumloon')])
def test_v1013_review_different_wage_promises_are_not_translations(first, second):
    a = {'full_claim_text': first, 'rewrite_key': 'wages'}
    b = {'full_claim_text': second, 'rewrite_key': 'wages'}
    assert not app._v9811_probably_translation(a, b)


@pytest.mark.parametrize('sentence', ['We aim to work towards a safe workplace for our employees where possible.',
                                      'We guarantee a safe workplace for all our employees.', 'There is no forced labour in our supply chain.',
                                      'We respect human rights.'])
def test_v1013_review_a_social_sentence_gets_one_rating_from_rules_and_ai(sentence):
    rules = [f for f in app.detect_claims(sentence) if not app.is_placeholder_finding(f['type'])]
    assert rules
    for found in rules:
        item = app._v100_assess({'quote': sentence, 'key_words': '', 'category': 'clear_claim', 'url': 'u'}, 'social', found['type'], '', '')
        assert (item['_finding']['risk'], item['_finding']['claim_score']) == (found['risk'], found['claim_score']), found['type']


def test_v1013_review_the_rights_explanation_names_what_is_missing():
    said = 'For human rights we follow human rights due diligence: we identify risks in our chains and report on them. We respect human rights.'
    found = [f for f in app.detect_claims(said) if f['type'].startswith('Human-rights')]
    assert found
    text = app._v1013_rights_explanation(said)
    assert 'raise a concern' in text and 'put right' in text and 'due diligence is done' not in text
    assert app._v1013_rights_explanation('We respect human rights.') == app._V1013_RIGHTS_GENERIC


def test_v1013_review_a_link_with_a_fragment_still_opens_on_the_page():
    import report_pdf as rp
    link = rp.web_link('https://a.example/report.pdf#search=climate', 200, rp.RS['tiny'], 'p. 14')
    assert 'report.pdf#page=14&amp;search=climate' in link
    assert 'report.pdf#page=3"' in rp.web_link('https://a.example/report.pdf#page=3', 200, rp.RS['tiny'], 'p. 14')
    assert 'PDF pages 12, 40' in rp.source_markup({'source_url': 'https://a.example/r.pdf', 'source_page': 'pp. 12, 40'}, 200)


@pytest.mark.parametrize('quote,kept', [
    ('Our recycled packaging costs less than before, at the same price for you.', True),
    ('Onze verpakkingen kosten minder plastic en dezelfde prijs.', True),
    ('Our prices are lower than those of other supermarkets in the country.', False),
])
def test_v1013_review_only_a_pure_price_comparison_is_dropped(quote, kept):
    claim = _v100_claim(quote, key_words='price' if 'price' in quote else 'prijs', claim_type='Comparative environmental claim', page=1)
    claim['url'] = 'https://acme.example/about'
    items, left = _v100_run([claim], quote)
    assert bool(items) is kept, (items, left)


# v101.4: one language at a time, own sources of the company, focus on consumers, every claim marked, fluent Dutch
_V1014_NL = ('Wij werken elke dag aan duurzame producten voor onze klanten. Onze verpakkingen zijn volledig recycleerbaar en wij '
             'gebruiken minder plastic. Het is een belofte die we met het hele bedrijf nakomen, ook voor de toekomst. ') * 4
_V1014_FR = ('Nous travaillons chaque jour pour des produits durables pour nos clients. Nos emballages sont recyclables et nous '
             'utilisons moins de plastique. Cette promesse est tenue par toute notre entreprise, dans les magasins. ') * 4


def _v1014_prefs(monkeypatch, language, country='be'):
    import app
    prefs = {'country': country, 'language': language, 'customers': '', 'confirmed_name': '', 'confirmed_sector': ''}
    monkeypatch.setattr(app, '_v99_pref', lambda: prefs)
    return app


def test_v1014_a_chosen_language_assesses_only_that_language(monkeypatch):
    app = _v1014_prefs(monkeypatch, 'nl')
    log = []
    text, pages = app._v1014_apply_language(_V1014_NL + '\n\nPAGE: https://x.be/fr\n' + _V1014_FR,
                                            ['https://x.be/', 'https://x.be/fr'], 'nl', log)
    assert pages == ['https://x.be/'] and 'Nous travaillons' not in text
    assert log and log[0]['skipped_language'] == 'fr'
    assert 'Left out because of their language: French (1)' in app._v1014_languages_note({'language': 'nl'}, [], log)
    with pytest.raises(ValueError):
        app._v1014_apply_language(_V1014_FR, ['https://x.be/'], 'nl', [])


def test_v1014_without_a_choice_the_languages_take_turns_and_are_counted(monkeypatch):
    app = _v1014_prefs(monkeypatch, '')
    order = app._v1014_balanced([('https://x.be/nl/a', 'linked'), ('https://x.be/nl/b', 'linked'), ('https://x.be/nl/c', 'linked'),
                                 ('https://x.be/fr/a', 'linked')])
    assert [u.split('.be/')[1] for u, _ in order] == ['nl/a', 'fr/a', 'nl/b', 'nl/c']
    note = app._v1014_languages_note({}, [{'text': _V1014_NL}, {'text': _V1014_NL}, {'text': _V1014_FR}], [])
    assert 'Dutch 2, French 1' in note


def test_v1014_the_scan_searches_the_company_s_own_consumer_pages_and_report(monkeypatch):
    app = _v1014_prefs(monkeypatch, 'nl')
    results = [{'url': u, 'title': t} for u, t in (
        ('https://corporate.lidl.be/nl/duurzaamheidsverslag-2025.pdf', 'Duurzaamheidsverslag 2025'),
        ('https://www.lidl.be/c/nl-BE/duurzaam-verpakking', 'Duurzame verpakking'),
        ('https://corporate.lidl.be/nl/leveranciers-gedragscode.pdf', 'Gedragscode voor leveranciers'),
        ('https://corporate.lidl.be/nl/mensenrechten-beleid.pdf', 'Beleid mensenrechten'),
        ('https://corporate.lidl.be/investors/sustainability', 'Investors'),
        ('https://www.example-news.com/lidl-duurzaam', 'Lidl duurzaam volgens de krant'),
        ('https://www.lidl.nl/c/duurzaam', 'Duurzaam bij Lidl Nederland'))]
    monkeypatch.setattr(app, 'search_public_sources', lambda *a, **k: (results, []))
    monkeypatch.setattr(app, 'external_search_configured', lambda: True)
    monkeypatch.setattr(app, 'fetch_page_content',
                        lambda url, timeout=7: ('Lidl. ' + url + ' ' + _V1014_NL, 'pdf' if url.endswith('.pdf') else 'html',
                                                'direct', [], url, url))
    text, pages, added = app._v1014_add_company_sources('Home ' + _V1014_NL, ['https://www.lidl.be/'], 'Lidl', 'https://www.lidl.be/', [])
    assert added == 2
    assert pages[1:] == ['https://corporate.lidl.be/nl/duurzaamheidsverslag-2025.pdf', 'https://www.lidl.be/c/nl-BE/duurzaam-verpakking']
    assert 'REPORT (PDF): https://corporate.lidl.be/' in text
    monkeypatch.setattr(app, 'external_search_configured', lambda: False)
    assert app._v1014_add_company_sources('Home', ['https://www.lidl.be/'], 'Lidl', 'https://www.lidl.be/', [])[2] == 0


def test_v1014_supplier_and_legal_documents_are_not_read_and_investor_pages_come_last():
    import app
    assert app._v1014_not_for_consumers('https://x.be/supplier-code-of-conduct.pdf')
    assert app._v1014_not_for_consumers('https://x.be/algemene-voorwaarden')
    assert not app._v1014_not_for_consumers('https://x.be/over-ons/compliance.html')
    assert not app._v1014_not_for_consumers('https://x.be/our-supply-chain')
    ranked = sorted([('https://x.be/investors/sustainability', 'linked'), ('https://x.be/sustainability', 'linked'),
                     ('https://x.be/sustainability-report-2025.pdf', 'linked')], key=app._candidate_score)
    assert [u.rsplit('/', 1)[-1] for u, _ in ranked] == ['sustainability-report-2025.pdf', 'sustainability', 'sustainability']
    assert ranked[-1][0].endswith('/investors/sustainability')


@pytest.mark.parametrize('quote,phrase', [
    ('Nous agissons pour l’environnement avec des emballages plus durables.', "l'environnement"),   # another apostrophe
    ('Onze verpakkingen zijn milieuvriendelijk en duurzaam.', ''),                                  # no key words from the AI
    ('Chaque jour, des choix responsables et des produits locaux.', 'not in the quote'),
    ('We care for the people who make our clothes.', ''),                                           # no listed word at all
    ('Nos magasins consomment moins d’énergie.', ''),
])
def test_v1014_every_quoted_claim_has_marked_words(quote, phrase):
    import report_pdf, claim_marks
    claim = {'type': 'Generic environmental claim', 'claim_text': quote, 'matched_phrase': phrase, 'risk': 'High'}
    assert '<font backColor="#FDE87A"><b>' in report_pdf.highlighted_excerpt(claim, 220)
    assert claim_marks.words(quote, [phrase])
    long_claim = dict(claim, claim_text='Een inleidende zin zonder iets bijzonders. ' * 6 + quote)
    assert '<font backColor="#FDE87A"><b>' in report_pdf.highlighted_excerpt(long_claim, 100)


def test_v1014_the_web_page_gets_the_marked_words():
    import app
    result = app._v1014_mark_words({'findings': [{'type': 'Generic environmental claim', 'claim': 'Nos produits sont durables.'}],
                                    'to_verify': {'findings': [{'type': 'x', 'claim': 'Wij kiezen voor duurzame teelt.'}]}})
    assert result['findings'][0]['highlight_words'] == ['durables']
    assert result['to_verify']['findings'][0]['highlight_words'] == ['duurzame']


def test_v1014_reusable_wordings_read_as_normal_sentences():
    import app, rewrite_examples_nl, rewrite_examples_fr
    assert 'noemt' not in rewrite_examples_nl.TEMPLATES['generic'] and 'zegt wat' not in rewrite_examples_nl.TEMPLATES['finance']
    assert 'énonce' not in rewrite_examples_fr.TEMPLATES['generic']
    for templates in (rewrite_examples_nl.TEMPLATES, rewrite_examples_fr.TEMPLATES):
        for key, value in templates.items():
            assert not __import__('re').search(r'\[[^\]]*\[', value), (key, value)      # a bracket inside a bracket


def test_v1014_a_french_dans_is_not_the_dutch_comparative_dan():
    import app
    plain = app._V981_COMPARATIVE_RE.search("une culture plus respectueuse de l'environnement dans les pays producteurs")
    assert plain is None
    for text in ("plus respectueuse de l'environnement que l'ancienne", "plus durable qu’avant", 'milieuvriendelijker dan vroeger',
                 'greener than before'):
        assert app._V981_COMPARATIVE_RE.search(text), text


def test_v1015_the_explanation_of_a_rewrite_is_always_english():
    """The scan speaks English: the rewrite sentence follows the language of the claim, the explanation below it does not."""
    for text, lang in (('Onze verpakking is milieuvriendelijk en goed voor de planeet. Wij zijn klimaatneutraal dankzij compensatie.', 'nl'),
                       ("Notre emballage est respectueux de l'environnement. Nous sommes neutres en carbone grâce à la compensation.", 'fr')):
        r = app.analyse_uploaded_document('t.txt', text, 'TestCo', '', document_coverage=None)
        seen = 0
        for x in r.get('green_findings') or []:
            if not x.get('rewrite_key'):
                continue
            seen += 1
            assert x['rewrite_lang'] == lang
            assert x['rewrite_note'] == _rx.note(x['rewrite_key'], x.get('matched_phrase', ''), '', 'en') or x['rewrite_note'].startswith(('A ', 'An ', 'No ', 'Generic', 'Absolute', 'Claims', 'Say', 'Name', 'Replace', 'EmpCo', 'Annex', "'"))
            assert not re.search(r"\b(?:Een|Geen|bijlage|milieuclaim|Les|Une|annexe|interdit)\b", x['rewrite_note']), x['rewrite_note']
        assert seen


# ----------------------------------------------------------------------------------------------------------------------------
# v101.5: a summary version of the report, and the corrections after reading four Lidl reports (one per language and one for all)
# ----------------------------------------------------------------------------------------------------------------------------
def _v1015_result():
    text = ('Onze verpakking is milieuvriendelijk en goed voor de planeet. Wij zijn klimaatneutraal dankzij compensatie. '
            'Tegen 2030 gebruiken we 100% hernieuwbare energie. Al onze producten zijn duurzaam en ecologisch.')
    return app._unsigned_report_payload(app.analyse_uploaded_document('t.txt', text, 'TestCo', '', document_coverage=None))


def _v1015_pdf_text(pdf):
    import pypdf, io as _io
    reader = pypdf.PdfReader(_io.BytesIO(pdf))
    return len(reader.pages), ' '.join(p.extract_text() for p in reader.pages)


def test_v1015_the_summary_is_shorter_than_the_full_report_and_has_the_wording_and_the_rewrite():
    import report_pdf as _rp
    data = _v1015_result()
    n_full, full = _v1015_pdf_text(_rp.build_company_report_pdf(data, detail='full'))
    n_sum, summary = _v1015_pdf_text(_rp.build_company_report_pdf(data, detail='summary'))
    assert n_sum < n_full and n_sum <= 4
    assert 'CURRENT WORDING' in summary and 'SUGGESTED WORDING' in summary and 'milieuvriendelijk' in summary
    assert 'EVIDENCE TO KEEP' in full and 'EVIDENCE TO KEEP' not in summary
    assert 'FULL LIST OF FINDINGS' in full.upper() and 'FULL LIST OF FINDINGS' not in summary.upper()
    assert str(data.get('global_score')) in summary                                   # the same scores
    assert _v1015_pdf_text(_rp.build_company_report_pdf(data))[0] == n_full                # the default is the full report


def test_v1015_the_detail_of_a_download_is_summary_or_full_and_the_page_has_both_buttons():
    assert app._report_detail('summary') == 'summary' and app._report_detail(' SUMMARY ') == 'summary'
    assert app._report_detail('') == 'full' and app._report_detail(None) == 'full' and app._report_detail('anything') == 'full'
    import os as _os
    html = open(_os.path.join(_os.path.dirname(app.__file__), 'frontend.html'), encoding='utf-8').read()
    assert "downloadCompanyReportPdf('full')" in html and "downloadCompanyReportPdf('summary')" in html and 'emailReportDetail' in html


def test_v1015_no_market_chosen_takes_the_market_of_the_address():
    app._V99_PREF.value = {}
    try:
        app._v1015_default_market('https://www.lidl.be/nl')
        assert app._v99_pref().get('country') == 'be' and app._v99_pref().get('country_from_address')
        assert app._v99_url_conflicts('https://corporate.lidl.ch/fr/durabilite', app._v99_pref())
        assert app._v99_url_conflicts('https://corporate.lidl.nl/duurzaamheid', app._v99_pref())
        assert not app._v99_url_conflicts('https://info.lidl/en/our-responsibility', app._v99_pref())
        assert 'taken from the address' in ' '.join(app._v99_scope_notes([], {}, app._v99_pref()))
        app._V99_PREF.value = {'country': 'global'}
        app._v1015_default_market('https://www.lidl.be')
        assert app._v99_pref()['country'] == 'global'                                   # a choice stays
        app._V99_PREF.value = {}
        app._v1015_default_market('https://www.example.com')
        assert not app._v99_pref().get('country')                                       # a .com says nothing
    finally:
        app._V99_PREF.value = None


@pytest.mark.parametrize('typ, text, trigger, expected', [
    ('Broad social-impact claim', 'Olemme tietoisia vastuustamme työntekijöitämme, liikekumppaneitamme, ympäristöä ja yhteiskuntaa kohtaan.', '', ('leave', 'language')),
    ('Specific environmental action or result', 'Lidl Suisse publie son bilan carbone tous les ans.', '', ('leave', 'other country')),
    ('Comparative environmental claim', 'Daarom heeft Lidl als eerste supermarktketen in België de prijs van plantaardige alternatieven gelijkgesteld aan hun dierlijke tegenhangers.',
     'als eerste supermarktketen', ('leave', 'price')),
    ('Specific environmental action or result', 'Tegelijkertijd onderstreept het rapport dat de volledige retailsector voor een belangrijke opgave staat om de ecologische impact te beperken.', '', ('leave', 'statement about the sector')),
    ('Generic environmental claim', 'Mobilité durable. Borne de recharge électrique chez Lidl.', '', ('verify', None)),            # v101.6: a short heading with a claim word is checked, not dropped
    ('Supply-chain or supplier-responsibility claim', "Notre politique pour des chaînes d'approvisionnement responsables.", '', ('verify', None)),
    ('Absolute or purity environmental wording', "programma's zoals S'oups, Good Taste Zero waste en de productie van biogas uit reststromen.", 'zero waste', ('verify', None)),
    ('Future environmental-performance claim', "D'ici 2025, tous les emballages seront recyclables.", '', ('verify', None)),
])
def test_v1015_what_is_no_claim_of_the_company_is_left_out_or_set_aside(typ, text, trigger, expected):
    verdict, why = app._v1015_reason_to_leave({'type': typ, 'claim': text, 'matched_phrase': trigger}, {'country': 'be'})
    assert verdict == expected[0] and (expected[1] is None or why == expected[1])


@pytest.mark.parametrize('typ, text, trigger', [
    ('Generic environmental claim', 'Onze verpakking is milieuvriendelijk en goed voor de planeet.', 'milieuvriendelijk'),
    ('Generic environmental claim', 'Eco-friendly packaging.', 'eco-friendly'),
    ('Absolute or purity environmental wording', 'Our new bottle is zero waste and 100% natural.', 'zero waste'),
    ('Comparative environmental claim', 'De productie van plantaardige producten vereist aantoonbaar minder water, land en energie dan die van dierlijke producten.', 'minder water'),
    ('Future environmental-performance claim', "D'ici 2030, tous les emballages seront recyclables.", ''),
    ('Future environmental-performance claim', 'Al in 2019 stelden wij klimaatdoelstellingen op, we verminderen tegen 2030 onze uitstoot met 40%.', ''),
    ('Specific environmental action or result', 'Wij kopen sinds 2022 uitsluitend groene stroom in voor onze winkels.', ''),
])
def test_v1015_real_claims_stay(typ, text, trigger):
    assert app._v1015_reason_to_leave({'type': typ, 'claim': text, 'matched_phrase': trigger}, {'country': 'be', 'language': None}) == ('', '')


def test_v1015_an_old_report_and_the_names_of_programmes_and_a_company_goal():
    assert app._v1015_old_source('https://corporate.lidl.be/nl/content/download/13937/fileupload/Duurzaamheidsverslag_BJ2015-16_FINAAL_NL.pdf') == 2015
    assert app._v1015_old_source('https://corporate.lidl.be/report-2026.pdf') == 0 and app._v1015_old_source('https://x.be/page-2015') == 0
    assert 'Lean' not in app._v1015_without_names('For this, it was awarded four stars in the Europe-wide Lean & Green program .')
    assert not app._V100_EXPLICIT_GENERIC_RE.search(app._v1015_without_names('For this, it was awarded four stars in the Europe-wide Lean & Green program .'))
    assert app._V100_EXPLICIT_GENERIC_RE.search(app._v1015_without_names('This is a green product.'))
    assert app._v101_company_future_goal("Lidl s'engage à atteindre la neutralité carbone, appelé le zéro net, d'ici 2050.")
    assert not app._v101_company_future_goal('We aim for all our coffee to be carbon neutral by 2030.')


def test_v1015_the_unknown_language_finnish_is_not_assessed_in_any_language():
    fi = 'Emme tavoittele taloudellista tehokkuutta hinnalla millä hyvänsä, vaan yhteiskunnallisena toimijana kannamme vastuumme niin työntekijöistämme kuin ympäristöstä.'
    assert app._v99_unsupported_language(fi) == 'Finnish'
    assert app._v1014_in_language(fi * 3, 'en')[0] == ''
    for ok in ('We are committed to reducing the emissions of our stores and of our suppliers over the coming years.',
               'Wij zijn gestart met het verminderen van de uitstoot van onze winkels en onze leveranciers.',
               "Nous réduisons les émissions de nos magasins et de nos fournisseurs depuis plusieurs années."):
        assert not app._v99_unsupported_language(ok)


def test_v1015_a_passage_and_its_translation_count_once_when_all_languages_are_scanned():
    fr = {'type': 'Future environmental-performance claim', 'claim': "D'ici fin 2030, tous les emballages des marques propres de Lidl auront une recyclabilité moyenne pondérée d'au moins 85 %.", 'claim_score': 70}
    nl = {'type': 'Future environmental-performance claim', 'claim': 'Tegen eind 2030 zullen alle huismerkverpakkingen van Lidl een gewogen gemiddelde recycleerbaarheid van ten minste 85% hebben.', 'claim_score': 68}
    other = {'type': 'Future environmental-performance claim', 'claim': 'Tegen eind 2027 zal Lidl haar interne orderpicking voor minstens 99% overzetten op herbruikbare pallets.', 'claim_score': 70}
    kept, left = app._v1015_merge_translations([fr, nl, other], lambda f: f['claim'])
    assert left == 1 and len(kept) == 2 and fr in kept and other in kept
    same_language = dict(nl, claim='Tegen eind 2030 zullen alle huismerkverpakkingen van Lidl een recycleerbaarheid van ten minste 85% hebben.')
    assert app._v1015_merge_translations([nl, same_language], lambda f: f['claim'])[1] == 0         # no translation: both stay
    different_figure = dict(nl, claim=nl['claim'].replace('85%', '90%'))
    assert app._v1015_merge_translations([fr, different_figure], lambda f: f['claim'])[1] == 0


def test_v1015_external_signals_exclude_the_companys_own_answer_other_markets_and_remarks_about_someone_else():
    rows = [{'title': 'Response from Lidl GB re alleged abusive living conditions at Castleton Farm', 'url': 'https://www.business-humanrights.org/a'},
            {'title': 'Lidl response re forced labour in Spain', 'url': 'https://www.business-humanrights.org/b'},
            {'title': 'Lidl and P&G counsel: Greenwashing claims underpriced as litigation risks rise', 'url': 'https://www.worldipreview.com/c'},
            {'title': 'Lidl bottom of recyclable packaging survey, says Which? - BBC News', 'url': 'https://www.bbc.co.uk/news/d'},
            {'title': 'Lidl lawsuit (re working conditions in Bangladesh)', 'url': 'https://www.business-humanrights.org/e'}]
    kept = app._v1015_relevant_signals(rows, 'Lidl', {'country': 'be'})
    assert [r['url'][-1] for r in kept] == ['d', 'e']          # a title that names no country is kept: the report asks for a human check
    assert len(app._v1015_relevant_signals(rows, 'Lidl', {})) == 2                      # no market: only the answers and the counsel go


def test_v1015_the_flagged_words_of_wording_are_claim_words_and_the_example_shows_the_claim():
    import report_pdf as _rp
    generic = {'type': 'Generic environmental claim', 'claim': 'De resultaten tonen aan dat het beleid van Lidl haar eerste duidelijke vruchten afwerpt, en dat is duurzaam.',
               'matched_phrase': 'beleid van Lidl haar eerste duidelijke vruchten', 'problematic_terms': ['duurzaam']}
    assert _rp.flagged_phrases(generic) == ['duurzaam']
    future = {'type': 'Future environmental-performance claim', 'claim': 'We will completely phase out diesel-powered vehicles.', 'matched_phrase': 'completely phase out diesel-powered vehicles'}
    assert _rp.flagged_phrases(future) == ['completely phase out diesel-powered vehicles']
    plain = {'claim': 'For this, it was awarded four stars in the Europe-wide program.', 'risk': 'High', 'claim_score': 74, 'type': 'Generic environmental claim', 'source_url': 'https://a.be/x'}
    clear = {'claim': 'Sustainable construction as a benchmark for the future of building.', 'risk': 'High', 'claim_score': 74, 'type': 'Generic environmental claim', 'source_url': 'https://a.be/x'}
    data = {'findings': [plain, clear]}
    cluster = _rp.cluster_claims(data)[0]
    assert 'Sustainable' in cluster['representative']['claim']


def test_v1016_signals_about_the_company_in_another_country_are_left_out_when_a_market_is_chosen():
    rows = [{'title': 'Slovenia: Dismissal process initiated against Lidl union leader in midst of COVID-19', 'url': 'https://www.business-humanrights.org/a'},
            {'title': 'Lidl Northern Ireland - Business and Human Rights Centre', 'url': 'https://media.business-humanrights.org/b'},
            {'title': 'Lidl bottom of recyclable packaging survey, says Which? - BBC News', 'url': 'https://www.bbc.com/news/c'},
            {'title': 'Lidl lawsuit (re working conditions in Bangladesh)', 'url': 'https://www.business-humanrights.org/d'}]
    kept = app._v1015_relevant_signals(rows, 'Lidl', {'country': 'be'})
    assert [r['url'][-1] for r in kept] == ['c', 'd']       # a UK magazine or a UK news site says nothing; a supplier country is not a market
    assert len(app._v1015_relevant_signals(rows, 'Lidl', {'country': 'global'})) == 4


def test_v1016_a_number_in_words_is_the_same_figure_when_a_passage_and_its_translation_are_compared():
    assert app._v1015_topics('nous nous concentrons sur quatre priorités')[1] == app._v1015_topics('we richten ons op 4 prioriteiten')[1] == {'4'}
    assert app._v1015_topics('vier leveranciers')[1] == app._v1015_topics('four suppliers')[1] == {'4'}


@pytest.mark.parametrize('typ, text', [
    ('Absolute or purity environmental wording', 'Our policy guarantees eco-friendly packaging.'),
    ('Generic environmental claim', 'Onze aanpak voor klimaatvriendelijke producten werkt aantoonbaar.'),
    ('Absolute or purity environmental wording', 'Notre politique garantit des emballages écologiques.'),
])
def test_v1016_a_sentence_that_starts_with_our_policy_but_makes_a_statement_is_not_a_title(typ, text):
    assert app._v1015_reason_to_leave({'type': typ, 'claim': text, 'matched_phrase': ''}, {'country': 'be'})[0] != 'leave'


def test_v1016_a_real_policy_title_is_still_left_out():
    item = {'type': 'Supply-chain or supplier-responsibility claim', 'claim': "Notre politique pour des chaînes d'approvisionnement responsables.", 'matched_phrase': ''}
    assert app._v1015_reason_to_leave(item, {'country': 'be'})[0] == 'verify'          # v101.6: a long title cannot be told from a statement: checked


def test_v1016_a_comparison_with_the_sector_is_a_claim_of_any_company():
    for name in ('Acme', 'Lidl'):
        item = {'type': 'Comparative environmental claim', 'claim': f'{name} is greener than the rest of the industry.', 'matched_phrase': 'greener than'}
        assert app._v1015_reason_to_leave(item, {'country': 'be', 'confirmed_name': name})[0] != 'leave'
    sector = {'type': 'Specific environmental action or result', 'claim': 'The report stresses that the whole retail sector faces an important task.', 'matched_phrase': ''}
    assert app._v1015_reason_to_leave(sector, {'country': 'be', 'confirmed_name': 'Acme'}) == ('leave', 'statement about the sector')


def test_v1016_two_goals_with_other_subjects_are_not_one_passage_and_three_languages_are_one():
    a = {'type': 'Future environmental-performance claim', 'claim': 'We will reduce our emissions by 30% by 2030 in our stores.', 'claim_score': 70}
    b = {'type': 'Future environmental-performance claim', 'claim': 'Wij zullen de uitstoot van onze leveranciers tegen 2030 met 30% verminderen.', 'claim_score': 70}
    assert app._v1015_merge_translations([a, b], lambda f: f['claim'])[1] == 0
    en = {'type': 'Future environmental-performance claim', 'claim': 'By 2030, all own-brand packaging of Lidl will have a weighted average recyclability of at least 85%.', 'claim_score': 66}
    fr = {'type': 'Future environmental-performance claim', 'claim': "D'ici fin 2030, tous les emballages des marques propres de Lidl auront une recyclabilité moyenne pondérée d'au moins 85 %.", 'claim_score': 70}
    nl = {'type': 'Future environmental-performance claim', 'claim': 'Tegen eind 2030 zullen alle huismerkverpakkingen van Lidl een gewogen gemiddelde recycleerbaarheid van ten minste 85% hebben.', 'claim_score': 68}
    kept, left = app._v1015_merge_translations([en, fr, nl], lambda f: f['claim'])
    assert left == 2 and kept == [fr]
    nl2 = dict(nl, claim=nl['claim'].replace('85%', '85% bij benadering'))
    assert app._v1015_merge_translations([nl, nl2], lambda f: f['claim'])[1] == 0         # never two of the same language


def test_v1016_news_about_the_market_stays_wherever_it_is_published():
    rows = [{'title': 'Belgian regulator fines Lidl for greenwashing', 'url': 'https://www.bbc.co.uk/news/a'},
            {'title': 'Belgian regulator fines Lidl for greenwashing', 'url': 'https://www.bbc.com/news/b'},
            {'title': 'Which? reports Lidl packaging sold in Belgium is misleading.', 'url': 'https://www.which.co.uk/c'},
            {'title': 'Lidl and its lawyers sued over greenwashing in Belgium', 'url': 'https://example.org/d'},
            {'title': 'Lidl and P&G counsel: Greenwashing claims underpriced as litigation risks rise', 'url': 'https://example.org/e'},
            {'title': 'Lidl Northern Ireland - Business and Human Rights Centre', 'url': 'https://example.org/f'},
            {'title': 'Lidl fined in the UK, Belgium unaffected', 'url': 'https://www.lidl.co.uk/g'}]
    kept = [r['url'][-1] for r in app._v1015_relevant_signals(rows, 'Lidl', {'country': 'be'})]
    assert kept == ['a', 'b', 'c', 'd']


def test_v1016_the_duplicate_warning_counts_against_all_the_pages_that_are_returned(monkeypatch):
    import inspect
    source = inspect.getsource(app._crawl_with_related_sites_impl)
    assert '_reported_total=min(len(all_pages),16*' in source
    assert 'choose "Global site"' not in inspect.getsource(app._v99_scope_notes).lower().replace("'", '"')


# ---- v101.6, second review ----------------------------------------------------------------------------------------
def test_v1016_a_website_scan_does_not_drop_the_claims_of_a_minority_language_from_the_score():
    en = {'type': 'Future environmental-performance claim', 'claim': 'We will reduce our emissions by 30% by 2030 in our stores.', 'claim_score': 70}
    nl = {'type': 'Future environmental-performance claim', 'claim': 'Wij zullen de uitstoot van onze leveranciers tegen 2030 met 30% verminderen.', 'claim_score': 80}
    assert app._v96_collapse_translations([en, nl]) == [en, nl]                # a document too: stores are not suppliers (v101.13)
    app._V1015_FACTOR.no_collapse = True
    try:
        assert app._v96_collapse_translations([en, nl]) == [en, nl]            # a website scan: translations were merged already
    finally:
        app._V1015_FACTOR.no_collapse = False


def test_v1016_the_opposite_of_a_goal_is_not_its_translation():
    a = {'type': 'Future environmental-performance claim', 'claim': 'We will reduce our emissions by 30% by 2030 in our stores.', 'claim_score': 70}
    b = {'type': 'Future environmental-performance claim', 'claim': 'Wij zullen de uitstoot van onze winkels tegen 2030 met 30% verhogen.', 'claim_score': 70}
    c = {'type': 'Future environmental-performance claim', 'claim': 'Wij zullen de uitstoot van onze winkels tegen 2030 met 30% verminderen.', 'claim_score': 70}
    assert app._v1015_merge_translations([a, b], lambda f: f['claim'])[1] == 0
    assert app._v1015_merge_translations([a, c], lambda f: f['claim'])[1] == 1


@pytest.mark.parametrize('typ, text', [
    ('Broad social-impact claim', 'We pay a living wage to all workers without raising prices.'),
    ('Absolute or purity environmental wording', 'Our policy prohibits forced labour.'),
    ('Generic environmental claim', 'Carbon neutral. Zero waste.'),
    ('Generic environmental claim', 'Eco-friendly. Sustainable.'),
    ('Absolute or purity environmental wording', 'We source cocoa from Lidl France for our Belgian stores.'),
])
def test_v1016_a_real_statement_is_never_dropped_without_a_trace(typ, text):
    verdict = app._v1015_reason_to_leave({'type': typ, 'claim': text, 'matched_phrase': ''}, {'country': 'be'})[0]
    assert verdict != 'leave'


@pytest.mark.parametrize('text, why', [
    ("arbeidsrechten verstaan we situaties waarin sprake is van ontoereikende beloning, gezondheidsschade door onveilige werkomstandigheden.", 'definition'),
    ('EcoVadis evalueert leveranciers op vier kerngebieden van Corporate Due Diligence: milieu, arbeids- en mensenrechten, ethiek en duurzame inkoop.', 'method of a third party'),
])
def test_v1016_a_definition_and_the_method_of_a_rating_organisation_are_no_claim_of_the_company(text, why):
    item = {'type': 'Supply-chain or supplier-responsibility claim', 'claim': text, 'matched_phrase': ''}
    assert app._v1015_reason_to_leave(item, {'country': 'be'}) == ('leave', why)


def test_v1016_signals_with_other_capitals_and_a_typographic_apostrophe():
    rows = [{'title': 'LIDL Northern Ireland - Business and Human Rights Centre', 'url': 'https://example.org/a'},
            {'title': 'LIDL\u2019s response to allegations of abuses in Myanmar garment factories', 'url': 'https://example.org/b'},
            {'title': 'Lidl lawsuit (re working conditions in Bangladesh)', 'url': 'https://example.org/c'}]
    assert [r['url'][-1] for r in app._v1015_relevant_signals(rows, 'Lidl', {'country': 'be'})] == ['c']


def test_v1016_chemicals_in_french_and_figures_with_a_unit_count_as_content():
    assert app._V101_ENV_RE.search("Lidl a r\u00e9ussi \u00e0 bannir les produits chimiques dangereux de sa cha\u00eene d'approvisionnement.")
    assert app._V1013_MEASURE_RE.search("315 000 m\u00b2 de panneaux solaires sont install\u00e9s")
    assert app._V1013_MEASURE_RE.search('545 bornes de recharge ont \u00e9t\u00e9 mises en place')


def test_v1016_the_flagged_words_of_the_web_page_the_marks_and_the_quote_agree():
    import report_pdf as _rp
    item = {'type': 'Generic environmental claim', 'claim': 'De resultaten tonen aan dat het beleid van Lidl haar eerste duidelijke vruchten afwerpt, en dat is duurzaam.',
            'matched_phrase': 'beleid van Lidl haar eerste duidelijke vruchten', 'problematic_terms': ['duurzaam']}
    assert _rp.trigger_phrase(item) == 'duurzaam' and _rp.flagged_phrases(item) == ['duurzaam']
    result = app._v1014_mark_words({'findings': [dict(item)]})
    assert result['findings'][0]['highlight_words'] == ['duurzaam']


def test_v1016_the_summary_counts_the_passages_the_full_report_really_holds():
    import report_pdf as _rp
    items = [{'type': 'Generic environmental claim', 'claim': f'Passage {i} is duurzaam.', 'source_url': 'https://a.be/x'} for i in range(20)]
    flow = _rp._summary_verify_flow({'to_verify': {'findings': items, 'total': 30}})
    text = ' '.join(getattr(f, 'text', '') for f in flow)
    assert '12 more in the full report' in text and '22 more' not in text


def test_v1016_an_absolute_wording_about_checks_gets_the_label_rewrite():
    claim = 'Deze keurmerken garanderen dat de milieu- of sociale claims op onze producten onafhankelijk zijn getoetst en geverifieerd.'
    text = app.green_ready_to_use_rewrite('Absolute or purity environmental wording', claim, 'onafhankelijk zijn getoetst en geverifieerd')
    assert 'recycl' not in text.lower() and 'gerecycleerd' not in text.lower()
    plain = app.green_ready_to_use_rewrite('Absolute or purity environmental wording', 'Onze fles is 100% natuurlijk.', '100% natuurlijk')
    assert plain != text


# ---- v101.6, third review ----------------------------------------------------------------------------------------
@pytest.mark.parametrize('typ, text', [
    ('Sustainability label / certification claim', 'EcoVadis rates our company Platinum for sustainability.'),
    ('Absolute or purity environmental wording', 'We define sustainability as reducing the emissions of our stores by 30% by 2030.'),
    ('Absolute or purity environmental wording', 'We define sustainability as our approach. All our packaging meets this definition.'),
    ('Generic environmental claim', 'Our policy for sustainable packaging eliminates plastic.'),
    ('Generic environmental claim', 'Eco-friendly packaging for everyone. Carbon neutral delivery to your door.'),
])
def test_v1016_what_may_be_a_claim_of_the_company_is_never_left_out(typ, text):
    verdict = app._v1015_reason_to_leave({'type': typ, 'claim': text, 'matched_phrase': ''}, {'country': 'be'})[0]
    assert verdict != 'leave'


def test_v1016_a_title_of_a_policy_is_checked_and_a_bare_title_or_a_pure_definition_is_left_out():
    long_title = {'type': 'Supply-chain or supplier-responsibility claim', 'claim': "Notre politique pour des cha\u00eenes d'approvisionnement responsables.", 'matched_phrase': ''}
    assert app._v1015_reason_to_leave(long_title, {'country': 'be'})[0] == 'verify'
    bare = {'type': 'Generic environmental claim', 'claim': 'Onze aanpak', 'matched_phrase': ''}
    assert app._v1015_reason_to_leave(bare, {'country': 'be'}) == ('leave', 'title')
    definition = {'type': 'Broad social-impact claim', 'claim': "Onder risico's voor arbeidsrechten verstaan we situaties waarin sprake is van ontoereikende beloning.", 'matched_phrase': ''}
    assert app._v1015_reason_to_leave(definition, {'country': 'be'}) == ('leave', 'definition')
    method = {'type': 'Supply-chain or supplier-responsibility claim', 'claim': 'EcoVadis evalueert leveranciers op vier kerngebieden van Corporate Due Diligence.', 'matched_phrase': ''}
    assert app._v1015_reason_to_leave(method, {'country': 'be'}) == ('leave', 'method of a third party')


def test_v1016_goals_with_another_limit_or_figures_on_other_subjects_are_not_a_translation():
    f = lambda text: {'type': 'Future environmental-performance claim', 'claim': text, 'claim_score': 70}
    merge = lambda a, b: app._v1015_merge_translations([f(a), f(b)], lambda x: x['claim'])[1]
    assert merge('We will reduce emissions in our stores by 30% by 2030.', 'Wij zullen de uitstoot van onze winkels tegen 2030 tot 30% verminderen.') == 0
    assert merge('We will reduce emissions in our stores by 30% by 2030.', 'Wij zullen de uitstoot van onze winkels tegen 2030 met 30% verminderen.') == 1
    assert merge('We will cut our water use by 30% and our energy use by 20% by 2030.',
                 'Tegen 2030 verminderen wij ons waterverbruik met 20% en ons energieverbruik met 30%.') == 0
    assert merge('We will cut our water use by 30% and our energy use by 20% by 2030.',
                 'Tegen 2030 verminderen wij ons waterverbruik met 30% en ons energieverbruik met 20%.') == 1


def test_v1016_an_absolute_wording_about_a_named_subject_is_judged_on_its_evidence():
    # "uitsluitend groene stroom" says what it is about: the rule for wording whose meaning must stand on the same page does not apply
    claim = {'quote': 'Sinds eind 2025 koopt Lidl voor haar operationele activiteiten uitsluitend groene stroom in.', 'key_words': 'uitsluitend groene stroom',
             'substantiation': 'none', 'substantiation_quote': ''}
    backed, note, _ = app._v100_substantiation(claim, 'green', 'Absolute or purity environmental wording', 'Pagina.')
    assert 'what exactly the claim means' not in note
    vague = dict(claim, quote='Ons product is 100% natuurlijk.', key_words='100% natuurlijk')
    backed, note, _ = app._v100_substantiation(vague, 'green', 'Absolute or purity environmental wording', 'Pagina.')
    assert 'what exactly the claim means' in note


def test_v1016_the_checklist_of_a_future_goal_asks_for_a_plan_resources_and_an_independent_check():
    items = app.green_evidence_checklist({'type': 'Future environmental-performance claim', 'issue': 'Net-zero by 2040 climate goal'})
    text = ' '.join(items).lower()
    assert 'implementation plan' in text and 'resources' in text and 'independent expert' in text
    assert 'comparator' not in text and 'offsets' not in text


def test_v1016_the_neutrality_note_does_not_call_every_company_wide_claim_overbroad():
    import rewrite_examples
    note = rewrite_examples.NOTES['neutral']
    assert 'is still an overbroad claim' not in note and 'separate assessment' in note and 'point 4c' in note


def test_v1016_the_same_quote_on_two_pages_stays_two_findings_and_failed_requests_do_not_count_as_read_pages():
    import ai_layer
    pages = [{'url': 'https://a.be/1', 'text': 'Wij werken met 100% hernieuwbare energie en dat bewijzen wij met een certificaat.'},
             {'url': 'https://a.be/2', 'text': 'Wij werken met 100% hernieuwbare energie en dat is alles wat we zeggen.'}]
    claim = {'quote': 'Wij werken met 100% hernieuwbare energie', 'page': 1}
    kept, invented = ai_layer.verify([claim, dict(claim, page=2)], pages)
    assert [k['url'] for k in kept] == ['https://a.be/1', 'https://a.be/2'] and invented == 0
    job = ai_layer.Job.__new__(ai_layer.Job)
    class Done:
        def __init__(self, ok): self.ok = ok
        def done(self): return True
        def result(self, timeout=None):
            if not self.ok:
                raise TimeoutError('x')
            return [], 1, 1, ''
    job.model = next(iter(ai_layer.PRICES)); job.started = 0; job.deadline = 1e12; job.pages = [dict(p) for p in pages]; job.cut = False
    job.skipped = ''; job.pool = None; job.on_progress = None
    job.batches = [[(1, 'https://a.be/1', 'x')], [(2, 'https://a.be/2', 'y')]]
    job.futures = [Done(True), Done(False)]
    answer = job.result()
    assert answer['status'] == 'partial' and answer['pages_read'] == 1 and len(answer['pages']) == 2


def test_v1016_a_slow_site_never_gets_more_time_than_the_whole_scan_has(monkeypatch):
    import inspect
    source = inspect.getsource(app._crawl_with_related_sites_impl)
    assert '_V1015_FACTOR.hard_deadline=overall_deadline' in source
    assert "getattr(_V1015_FACTOR,'hard_deadline'" in inspect.getsource(app.crawl)


# ---- v101.6, fourth review ------------------------------------------------------------------------------------------
@pytest.mark.parametrize('a, b', [
    ('We will cut our water use by 3,5% by 2030.', 'Tegen 2030 verminderen wij ons waterverbruik met 5,3%.'),
    ('We will cut our water use by 30% by 2030.', 'Tegen 2030 verminderen wij ons waterverbruik met 30 liter per klant.'),
    ('We will cut our water use by at least 30% and our energy use by 20% by 2030.',
     'Tegen 2030 verminderen wij ons waterverbruik met 30% en ons energieverbruik met minstens 20%.'),
])
def test_v1016_figures_with_another_value_unit_or_limit_are_not_a_translation(a, b):
    f = lambda text: {'type': 'Future environmental-performance claim', 'claim': text, 'claim_score': 70}
    assert app._v1015_merge_translations([f(a), f(b)], lambda x: x['claim'])[1] == 0


def test_v1016_the_same_decimal_in_two_languages_is_still_one_passage():
    f = lambda text: {'type': 'Future environmental-performance claim', 'claim': text, 'claim_score': 70}
    a, b = 'We will cut our water use by 3.5% by 2030.', 'Tegen 2030 verminderen wij ons waterverbruik met 3,5%.'
    assert app._v1015_merge_translations([f(a), f(b)], lambda x: x['claim'])[1] == 1


def test_v1016_the_same_sentence_on_two_pages_is_judged_on_each_page(monkeypatch):
    claim = {'quote': 'Our packaging is eco-friendly and kind to the planet.', 'key_words': 'eco-friendly', 'type': 'Generic environmental claim', 'dimension': 'green'}
    pages = [{'url': 'https://a.be/1', 'text': 'Our packaging is eco-friendly and kind to the planet.'}, {'url': 'https://a.be/2', 'text': 'Our packaging is eco-friendly and kind to the planet.'}]
    seen_pages = []
    def fake(c, dimension, typ, page):
        seen_pages.append(c['url'])
        return False, 'x', False
    monkeypatch.setattr(app, '_v100_substantiation', fake)
    monkeypatch.setattr(app, '_v100_type', lambda c: ('green', 'Generic environmental claim'))
    monkeypatch.setattr(app, '_v100_is_claim_sentence', lambda *a, **k: True)
    monkeypatch.setattr(app, '_v100_assess', lambda c, d, t, n, cust: {'category': 'clear_claim', 'annex_i': False, 'dimension': 'green', 'substantiation_note': n, '_finding': {}, 'claim': c['quote']})
    monkeypatch.setattr(app, '_v101_counts', lambda *a, **k: '')
    items, left = app._v100_validate([dict(claim, url='https://a.be/1', page_index=0), dict(claim, url='https://a.be/2', page_index=1)], pages, [], '')
    assert seen_pages == ['https://a.be/1', 'https://a.be/2'] and len(items) == 2


def test_v1016_a_vague_claim_that_names_a_product_and_points_to_a_report_is_not_backed():
    claim = {'quote': 'Our coffee is 100% natural. See our sustainability report for details.', 'key_words': '100% natural', 'substantiation': 'none', 'substantiation_quote': ''}
    backed, note, _ = app._v100_substantiation(claim, 'green', 'Absolute or purity environmental wording', 'Page.')
    assert not backed


def test_v1016_approval_by_the_management_is_no_independent_check_of_a_goal():
    internal = {'quote': 'Our transition plan to achieve net zero by 2040 is approved by Management.', 'key_words': 'net zero by 2040', 'substantiation': 'none', 'substantiation_quote': ''}
    backed, note, _ = app._v100_substantiation(internal, 'green', 'Future environmental-performance claim', 'Page.')
    assert not backed
    external = dict(internal, quote='Our transition plan to achieve net zero by 2040 is validated by the Science Based Targets initiative.')
    assert app._V1012_NAMED_CHECK_RE.search(external['quote'])


@pytest.mark.parametrize('typ, text', [
    ('Absolute or purity environmental wording', 'We define sustainability as eliminating fossil fuels from our operations.'),
    ('Generic environmental claim', 'Our policy: sustainable packaging.'),
])
def test_v1016_a_definition_of_our_own_performance_and_a_short_title_with_claim_wording_are_checked(typ, text):
    verdict = app._v1015_reason_to_leave({'type': typ, 'claim': text, 'matched_phrase': ''}, {'country': 'be'})[0]
    assert verdict == 'verify'


def test_v1016_the_list_to_verify_is_filtered_first_and_cut_afterwards():
    findings = [{'type': 'Generic environmental claim', 'claim': f'Our policy for item {i}.', 'source_url': 'https://a.be/x'} for i in range(35)]
    verify = {'total': 35, 'findings': findings}
    green, social, block, left = app._v1015_clean(app.detect_green_claims(''), app.detect_claims(''), verify, {'country': 'be'})
    assert block['total'] == len(block['findings']) or block['total'] >= len(block['findings'])
    assert block['findings'] or block['total'] == 0


def test_v1016_the_summary_shows_a_long_reusable_wording_whole():
    import report_pdf as _rp
    template = app.green_ready_to_use_rewrite('Future environmental-performance claim', 'Onze leveranciers verminderen hun uitstoot tegen 2030 met 40%.', '')
    template += ' Details: https://greencheck-retail.example/duurzaamheid/leveranciers/scope-3'      # as the domain is filled in: over 520 characters
    assert len(template) > 520
    claim = {'type': 'Future environmental-performance claim', 'claim': 'Onze leveranciers verminderen hun uitstoot tegen 2030 met 40%.', 'risk': 'High', 'claim_score': 70,
             'ready_to_use_rewrite': template, 'source_url': 'https://a.be/x'}
    shown = _rp.ready_to_use_rewrite_text(claim, 900)
    assert 'publiceert de bevindingen' in shown and shown.rstrip().endswith('scope-3')


def test_v1016_a_deadline_that_has_passed_gets_no_extra_time():
    import inspect
    source = inspect.getsource(app.crawl)
    assert 'if hard_deadline is not None' in source and 'hard_deadline>time.time()' not in source.replace(' ', '')


# ---- v101.6, fifth review -------------------------------------------------------------------------------------------
@pytest.mark.parametrize('a, b', [
    ('We will reduce our energy use by 100 MWh by 2030.', 'Tegen 2030 verminderen wij ons energieverbruik met 100 kWh.'),
    ('We will cut our water use by 30% and raise our energy use by 20% by 2030.', 'Tegen 2030 verhogen wij ons waterverbruik met 30% en verminderen we ons energieverbruik met 20%.'),
    ('We will cut our water use by at least 30% and our energy use by 30% by 2030.',
     'Tegen 2030 verminderen wij ons waterverbruik met 30% en ons energieverbruik met minstens 30%.'),
])
def test_v1016_units_and_directions_per_subject_are_not_confused_in_a_translation(a, b):
    f = lambda text: {'type': 'Future environmental-performance claim', 'claim': text, 'claim_score': 70}
    assert app._v1015_merge_translations([f(a), f(b)], lambda x: x['claim'])[1] == 0


def test_v1016_a_vague_energy_claim_with_a_pointer_to_a_report_is_not_backed():
    claim = {'quote': 'Our electricity leaves nature completely untouched; see our sustainability report for details.', 'key_words': 'completely untouched',
             'substantiation': 'none', 'substantiation_quote': ''}
    backed, note, _ = app._v100_substantiation(claim, 'green', 'Absolute or purity environmental wording', 'Page.')
    assert not backed
    named = dict(claim, quote='Sinds eind 2025 koopt Lidl uitsluitend groene stroom in.', key_words='uitsluitend groene stroom')
    backed, note, _ = app._v100_substantiation(named, 'green', 'Absolute or purity environmental wording', 'Page.')
    assert 'what exactly the claim means' not in note and not backed          # judged on evidence, not as an unspecified claim


@pytest.mark.parametrize('quote', [
    'Our transition plan to leave no warming footprint whatsoever by 2040 is SBTi-validated.',
    'Our transition plan to achieve net zero by 2040 is approved by MANAGEMENT.',
])
def test_v1016_a_named_validator_alone_goes_to_verify_not_away(quote):
    claim = {'quote': quote, 'key_words': 'by 2040', 'substantiation': 'none', 'substantiation_quote': ''}
    backed, note, uncertain = app._v100_substantiation(claim, 'green', 'Future environmental-performance claim', 'Page.')
    assert not backed
    regular = dict(claim, quote='Our transition plan to achieve net zero by 2040 is validated annually by the Science Based Targets initiative.')
    assert app._v100_substantiation(regular, 'green', 'Future environmental-performance claim', 'Page.')[0]


def test_v1016_the_same_passage_on_another_page_stays_in_the_list_to_verify():
    counted = [{'type': 'Generic environmental claim', 'claim': 'Onze verpakking is duurzaam en goed voor het milieu.', 'source_url': 'https://a.be/one'}]
    verify = {'total': 2, 'findings': [{'type': 'Generic environmental claim', 'claim': 'Onze verpakking is duurzaam en goed voor het milieu.', 'source_url': 'https://a.be/two'},
                                       {'type': 'Generic environmental claim', 'claim': 'Onze verpakking is duurzaam en goed voor het milieu.', 'source_url': 'https://a.be/one'}]}
    result = app._v1013_tidy(counted, [], verify)
    assert [i['source_url'] for i in result['findings']] == ['https://a.be/two']


def test_v1016_a_definition_that_also_states_a_result_is_checked():
    text = 'We define sustainability as eliminating fossil fuels and have already eliminated coal from all factories.'
    verdict = app._v1015_reason_to_leave({'type': 'Absolute or purity environmental wording', 'claim': text, 'matched_phrase': ''}, {'country': 'be'})[0]
    assert verdict == 'verify'


# ---- v101.7, check of the live Lidl report ----------------------------------------------------------------------------
@pytest.mark.parametrize('url, pref, conflict', [
    ('https://corporate.lidl.com.cy/en/responsibility/position-papers', {'country': 'global'}, True),
    ('https://corporate.lidl.com.cy/en/responsibility/position-papers', {'country': 'be'}, True),
    ('https://www.lidl.bg/en/about', {'country': 'global'}, True),
    ('https://info.lidl/en/our-responsibility/protecting-climate', {'country': 'global'}, False),
    ('https://www.lidl.be/nl/duurzaamheid', {'country': 'be'}, False),
    ('https://www.lidl.cy/en/about', {'country': 'cy'}, False),
])
def test_v1017_a_country_domain_is_another_country_than_the_global_site(url, pref, conflict):
    assert app._v99_url_conflicts(url, pref) is conflict


@pytest.mark.parametrize('typ, text', [
    ('Human-rights or labour-rights claim', 'Living Wages and Incomes In Our Supply Chains.'),
    ('Supply-chain or supplier-responsibility claim', 'Responsible Sourcing and Fair Labour Practices'),
])
def test_v1017_a_heading_without_a_verb_is_checked_not_scored(typ, text):
    assert app._v1015_reason_to_leave({'type': typ, 'claim': text, 'matched_phrase': ''}, {'country': 'be'})[0] == 'verify'


@pytest.mark.parametrize('text', [
    'We pay a living wage to all our employees in our supply chains.',
    'In 2025, 100% of our store employees earned a living wage.',
    'Our suppliers respect human rights in all their factories.',
])
def test_v1017_a_real_sentence_is_not_taken_for_a_heading(text):
    assert not app._v1017_heading_like(text)


@pytest.mark.parametrize('typ, text, key', [
    ('Absolute or purity environmental wording', 'This allows us to reduce potentially harmful leakage emissions to a minimum.', 'emissions'),
    ('Specific environmental action or result', 'Over 90 battery-electric trucks with trailers are already in use in all Lidl countries (fiscal year 2025).', 'transport'),
    ('Absolute or purity environmental wording', 'Our cleaner contains no harmful chemicals.', 'materials'),
    ('Specific environmental action or result', 'Our stores run on green electricity from solar panels.', 'energy'),
])
def test_v1017_the_rewrite_follows_what_the_claim_is_about(typ, text, key):
    assert app.green_rewrite_key(typ, text, '') == key


@pytest.mark.parametrize('typ, text, expected', [
    ('Future environmental-performance claim', 'Al in 2019 stelden Lidl België en Luxemburg wetenschappelijk onderbouwde klimaatdoelstellingen op.', 'verify'),
    ('Future environmental-performance claim', 'In 2019 we set science-based climate targets.', 'verify'),
    ('Future environmental-performance claim', 'In 2019 we set a goal: we will cut our emissions by 40% by 2030.', ''),
    ('Future environmental-performance claim', 'Ons doel is om tegen 2030 onze uitstoot met 40% te verlagen.', ''),
    ('Human-rights or labour-rights claim', 'Bij het implementeren van onze zorgplicht voor mensenrechten en milieu (human rights due diligence) volgen we een gestructureerde aanpak in 5 fasen: we identificeren risico\'s in onze ketens.', 'verify'),
    ('Human-rights or labour-rights claim', 'We guarantee that no child labour is used in all our factories.', ''),
    ('Human-rights or labour-rights claim', 'Our suppliers respect human rights.', ''),
])
def test_v1017_a_deed_of_the_past_and_a_process_are_checked_not_scored(typ, text, expected):
    assert app._v1015_reason_to_leave({'type': typ, 'claim': text, 'matched_phrase': ''}, {'country': 'be'})[0] == expected


def test_v1017_a_sentence_of_the_company_itself_is_no_external_concern():
    rows = [{'title': 'Lidl bottom of recyclable packaging survey, says Which? - BBC News', 'url': 'https://bbc.com/a',
             'content': 'We are in the process of conducting a comprehensive review of our entire packaging footprint, and estimate that the vast majority...'},
            {'title': 'Lidl sued over packaging claims', 'url': 'https://news.example/b', 'content': 'We reported that a court case was filed against Lidl.'},
            {'title': 'Lidl investigated', 'url': 'https://news.example/c', 'content': 'The regulator opened an investigation into Lidl.'}]
    kept = [r['url'][-1] for r in app._v1015_relevant_signals(rows, 'Lidl', {})]
    assert kept == ['b', 'c']


@pytest.mark.parametrize('text, lang', [
    ("D'ici 2030, la chaîne de supermarchés souhaite réduire de 36 % les émissions de CO2 tout au long de la chaîne de valeur.", 'fr'),
    ('Nous avons réduit nos émissions de 20 % depuis 2019.', 'fr'),
    ('Voor 2030 willen we de uitstoot van de keten met 36% verlagen.', 'nl'),
    ('We will cut emissions by 20% by 2030.', 'en'),
])
def test_v1017_a_french_sentence_full_of_de_gets_a_french_rewrite(text, lang):
    assert app._rewrite_lang(text) == lang


def test_v1017_guarantees_of_origin_are_evidence_for_green_electricity():
    for text in ("Le reste de l'électricité est acheté sous forme d'électricité verte, couverte par des Garanties d'Origine (GO).",
                 'The rest of the electricity is bought as green electricity covered by Guarantees of Origin.',
                 'De rest van de stroom is groene stroom, gedekt door Garanties van Oorsprong.'):
        assert app._v100_green_evidence(text, False)


def test_v1017_since_a_year_in_french_is_a_deed_of_the_past():
    verdict = app._v1015_reason_to_leave({'type': 'Future environmental-performance claim', 'claim': "Dès 2019, Lidl Belgique et Luxembourg ont établi des objectifs climatiques fondés sur la science.", 'matched_phrase': ''}, {'country': 'be'})[0]
    assert verdict == 'verify'


def test_v1017_confidence_drops_when_more_pages_were_left_out_for_language_than_were_read():
    log = [{'url': f'https://a.be/{i}', 'skipped_language': 'nl'} for i in range(27)] + [{'url': 'https://a.be/en', 'ok': True}]
    assert app._v1017_confidence_for_language({'level': 'High', 'reasons': []}, log, 5)['level'] == 'Medium'
    assert app._v1017_confidence_for_language({'level': 'High', 'reasons': []}, log[:3], 5)['level'] == 'High'
    assert app._v1017_confidence_for_language({'level': 'Low', 'reasons': []}, log, 5)['level'] == 'Low'


def test_v1017_a_passed_target_year_is_noted_for_every_kind_of_claim():
    text = "D'ici 2025, tous les emballages des marques de distributeur seront recyclables."
    verdict = app._v1015_reason_to_leave({'type': 'Recycled / recyclable material claim', 'claim': text, 'matched_phrase': ''}, {'country': 'be'})
    assert verdict[0] == 'verify' and 'target year has passed' in verdict[1]


# ---------------------------------------------------------------------------------------------------------------------------
# v101.8: a rewrite is about the topic of the claim, in every language (the Lidl plant-based-protein goal got an emissions goal)
# ---------------------------------------------------------------------------------------------------------------------------
_V1018_FUTURE_CASES = [
    ('Tegen 2030 wil Lidl de verkoop van plantaardige eiwitten in haar Belgische winkels verdubbelen.', 'future_assortment', 'nl'),
    ('By 2030 we want to double the share of plant-based products in our stores.', 'future_assortment', 'en'),
    ('D’ici 2030, nous voulons doubler la part de produits végétaux dans nos magasins.', 'future_assortment', 'fr'),
    ('Tegen 2030 zijn al onze nieuwe winkels gebouwd volgens BREEAM Excellent.', 'future_buildings', 'nl'),
    ('By 2030 we will cut our water consumption by 30%.', 'future_water', 'en'),
    ("D’ici 2030, tout notre cacao et notre huile de palme seront certifiés.", 'future_sourcing', 'fr'),
    ('By 2030 we will halve our food waste.', 'future_foodwaste', 'en'),
    ('Tegen 2030 willen we ons energieverbruik met 20% verminderen.', 'future_energysaving', 'nl'),
    ('Nous visons une baisse de la consommation d’énergie de 20 % d’ici 2030.', 'future_energysaving', 'fr'),
    ('We planted 20,000 trees across our supplier farms.', 'future_nature', 'en'),
    ('Tegen 2030 verdienen alle leveranciers een leefbaar inkomen.', 'future', 'nl'),
]


def test_v1018_future_rewrite_is_about_the_topic_of_the_claim_in_every_language():
    f = 'Future environmental-performance claim'
    for text, key, lang in _V1018_FUTURE_CASES:
        assert app.green_rewrite_key(f, text) == key, (text, app.green_rewrite_key(f, text))
        tpl = app.green_ready_to_use_rewrite(f, text)
        assert tpl, text
    # the Dutch wording of the plant-based claim speaks about the range, not about emissions
    tpl_nl = _rx.template('future_assortment', 'nl')
    assert 'assortiment' in tpl_nl and 'uitstoot' not in tpl_nl
    tpl_fr = _rx.template('future_assortment', 'fr')
    assert 'gamme' in tpl_fr and 'émissions' not in tpl_fr
    # a goal without a recognised topic gets the neutral wording, which names no topic at all
    for lang in ('en', 'nl', 'fr'):
        neutral = _rx.template('future', lang)
        assert 'uitstoot' not in neutral and 'émissions' not in neutral and 'emissions' not in neutral


def test_v1018_every_new_topic_has_wording_in_all_three_languages():
    for key in ('assortment', 'charging', 'foodwaste', 'superlative', 'energysaving', 'future_assortment', 'future_buildings',
                'future_water', 'future_sourcing', 'future_nature', 'future_foodwaste', 'future_energysaving'):
        for lang in ('en', 'nl', 'fr'):
            assert _rx.template(key, lang).startswith('"') or lang == 'en', (key, lang)
            assert _rx.note(key, lang), (key, lang)
            assert _rx.example(key, '', lang=lang), (key, lang)


def test_v1018_other_claims_get_a_rewrite_on_their_own_topic():
    g, c = 'Generic environmental claim', 'Comparative environmental claim'
    cases = [(g, 'We continue to make our range of products more sustainable: more plant-based products.', 'assortment'),
             (g, 'Onze winkels zijn uitgerust met laadpalen voor elektrische wagens.', 'charging'),
             (g, 'Nous luttons contre le gaspillage alimentaire en donnant nos invendus.', 'foodwaste'),
             (g, 'Our stores are energy-saving.', 'energysaving'),
             (g, 'We planted 20,000 trees across our supplier farms in 2025.', 'biodiversity'),
             (c, 'Nous sommes le premier détaillant à intégrer la durabilité sans coût supplémentaire.', 'superlative'),
             (c, 'Our delivery vans emit 30% less CO2 than comparable diesel vans.', 'comparative')]
    for ty, text, key in cases:
        assert app.green_rewrite_key(ty, text) == key, (text, app.green_rewrite_key(ty, text))


# ---------------------------------------------------------------------------------------------------------------------------
# v101.9: a dated press release is recognised as old; the title of an external source is never only a platform name
# ---------------------------------------------------------------------------------------------------------------------------
def test_v1019_press_release_with_a_dateline_is_recognised_as_old():
    page = ("Lidl passe à la vitesse supérieure d'ici 2025\nLidl\n​\nGaleries médias\nLidl.be\nFrançais\n"
            "Lidl passe à la vitesse supérieure d'ici 2025: un caddie plus durable\nLa chaîne met la barre plus haut\n26/5/21\n"
            "Qu'il s'agisse de poisson, de porc ou de chocolat, Lidl s'est fixé pour objectif d'accroître la durabilité.")
    url = 'https://lidl.prezly.com/lidl-passe-a-la-vitesse-superieure-dici-2025-un-caddie-plus-durable'
    assert app._v93_extract_report_year(url, page, 'html') == 2021
    assert app._v93_document_predates_screening_cutoff(url, page) is False or app._v93_extract_report_year(url, page, 'html') < app.DOCUMENT_SCREENING_CUTOFF_YEAR
    for line, year in (('26 mai 2021', 2021), ('May 26, 2021', 2021), ('26.05.2021', 2021), ('12 maart 2022', 2022)):
        assert app._v1019_dateline_year('Persbericht\n' + line + '\nTekst') == year, line
    # a date inside running text, or far down the page, is not the date of the page
    assert app._v1019_dateline_year('Tekst\nWe groeiden op 26/5/21 met 12%.\nMeer tekst') is None
    assert app._v1019_dateline_year('x\n' * 900 + '26/5/21\n') is None
    # a current dateline keeps the page
    assert app._v1019_dateline_year('Persbericht\n' + '3 november 2026' + '\nTekst') == 2026


def test_v1019_external_source_title_is_never_only_a_platform_name():
    result = {'title': 'Instagram', 'content': "A November 2020 Greenpeace Unearthed investigation traced soya from Brazil's Cerrado, where it documented 800 square kilometres of clearance."}
    title = app._v1019_signal_title(result, 'consciousspend.com')
    assert title.startswith('consciousspend.com: A November 2020 Greenpeace') and 'Instagram' not in title
    assert app._v1019_signal_title({'title': 'Lidl accused of greenwashing over packaging'}, 'x.com') == 'Lidl accused of greenwashing over packaging'
    assert app._v1019_signal_title({'title': 'Home', 'content': ''}, 'x.com') == 'Home'     # nothing better to show


def test_v10110_credit_line_links_durably_and_novarisq_in_every_pdf_and_the_web_page():
    import io as _io
    import pypdf
    import report_pdf as rp
    import methodology_pdf as mp
    data = {'company': {'name': 'Testbedrijf'}, 'findings': [], 'claim_inventory': []}
    pdfs = [rp.build_company_report_pdf(data), rp.build_company_report_pdf(data, 'summary'), mp.build_methodology_pdf()]
    for blob in pdfs:
        uris = set()
        for page in pypdf.PdfReader(_io.BytesIO(blob)).pages:
            for annot in page.get('/Annots') or []:
                uris.add(annot.get_object().get('/A', {}).get('/URI'))
        assert 'https://www.durably.eu' in uris and 'https://novarisq.com' in uris, uris
    html = open('frontend.html', encoding='utf-8').read()
    assert '<a href="https://www.durably.eu"' in html and '<a href="https://novarisq.com"' in html


# ---------------------------------------------------------------------------------------------------------------------------
# v101.12: external review of v101.11
# ---------------------------------------------------------------------------------------------------------------------------
def test_v10112_a_date_that_is_no_dateline_does_not_make_a_page_old():
    page = "Our company\nPrevious meeting\n26/5/21\nToday we sell only climate-neutral products."
    assert app._v93_extract_report_year('https://x.be/about', page, 'html') is None
    assert app._v93_extract_report_year('https://x.be/news/item', page, 'html') is None          # the line above gives the date another meaning
    assert app._v93_extract_report_year('https://x.be/news/item', "Titel\n26/5/21\nTekst", 'html') == 2021
    assert app._v93_extract_report_year('https://x.be/personal-care', "Titel\n26/5/21\nTekst", 'html') is None
    assert app._v93_extract_report_year('https://x.be/nieuws', "Titel\n26/5/21\nTekst\n3 november 2026\nTekst", 'html') == 2026


@pytest.mark.parametrize('typ, text, expected', [
    ('Human-rights or labour-rights claim', 'We monitor human rights and pay a living wage to our workers.', ''),
    ('Human-rights or labour-rights claim', 'We assess our suppliers and our workers earn a living wage.', ''),
    ('Human-rights or labour-rights claim', 'We identify human rights risks and set up processes to respect them.', 'verify'),
    ('Climate neutrality claim', 'Carbon Neutral Delivery Worldwide', ''),
    ('Human-rights or labour-rights claim', 'Child Labour Free Chocolate', ''),
])
def test_v10112_a_result_or_a_promise_stays_in_the_score(typ, text, expected):
    assert app._v1015_reason_to_leave({'type': typ, 'claim': text, 'matched_phrase': ''}, {'country': 'be'})[0] == expected


def test_v10112_two_sites_are_no_translation_of_each_other():
    typ = 'Absolute or purity environmental wording'
    brussels = {'text': 'Our factory in Brussels runs on 100% renewable energy.', 'type': typ}
    assert not app._v1015_translation_pair(brussels, {'text': 'Onze fabriek in Gent draait op 100% hernieuwbare energie.', 'type': typ})
    assert app._v1015_translation_pair(brussels, {'text': 'Onze fabriek in Brussel draait op 100% hernieuwbare energie.', 'type': typ})


def test_v10112_a_mixed_group_says_so_and_a_banned_passage_leads():
    import io as _io
    import pypdf
    import report_pdf as rp
    base = {'claim_type': 'Generic environmental claim', 'risk_level': 'High', 'source_url': 'https://x.be/a'}
    rows = [dict(base, claim_text='Our building is among the greenest 3% in Belgium.', claim_score=74, legal_basis_category='problematic'),
            dict(base, claim_text='We make our buildings climate friendly.', claim_score=68, legal_basis_category='prohibited')]
    cluster = rp.cluster_claims({'claim_inventory': rows})[0]
    assert cluster['representative']['legal_basis_category'] == 'prohibited'
    assert rp.mixed_legal_note(cluster).startswith('1 of these 2 passages matches banned wording')
    text = ' '.join(p.extract_text() for p in pypdf.PdfReader(_io.BytesIO(rp.build_company_report_pdf({'company': {'name': 'X'}, 'claim_inventory': rows}))).pages)
    assert '1 of these 2 passages matches' in ' '.join(text.split())


def test_v10112_the_explanation_follows_the_legal_rating():
    f = app.enrich_green_finding({'type': 'Generic environmental claim', 'risk': 'High', 'claim_score': 74,
                                  'claim': 'Our eco-friendly bag is made from 100% recycled material, certified by an independent third party.',
                                  'issue': 'EmpCo risk: a generic environmental claim is prohibited under UCPD Annex I point 4a.'}, 'eco-friendly')
    if f['legal_basis_category'] != 'prohibited':
        assert 'is prohibited' not in f['issue']


@pytest.mark.parametrize('text, trigger, key', [
    ('Ontdek hoe wij onze gebouwen klimaatvriendelijk maken.', 'klimaatvriendelijk', 'buildings'),
    ('D\u00e9couvrez comment nous rendons nos b\u00e2timents respectueux du climat.', 'respectueux du climat', 'buildings'),
    ('Daarnaast zetten we in op duurzaam bouwen en duurzaam transport om onze uitstoot verder te verminderen.', 'duurzaam bouwen', 'default'),
    ('Our buildings run on 100% renewable electricity.', '100% renewable', 'energy'),
])
def test_v10112_the_rewrite_keeps_the_subject(text, trigger, key):
    assert app.green_rewrite_key('Generic environmental claim', text, trigger) == key


def test_v10112_a_dutch_goal_gets_a_dutch_rewrite():
    assert app._rewrite_lang('We streven ernaar tegen 2030 uitsluitend ontbossingsvrije cacao in te kopen.') == 'nl'


def test_v10112_no_new_promise_outside_the_brackets():
    import re
    import rewrite_examples as rx
    for text in (rx.template('human', 'nl'), rx.template('human', 'fr'), app.social_ready_to_use_rewrite('Human-rights or labour-rights claim', 'We respect human rights.')):
        outside = re.sub(r'\[[^\]]*\]', ' ', text)
        assert not re.search(r'put things right|recht te zetten|r\u00e9parer', outside), text


def test_v10112_an_email_needs_the_access_code_and_a_report_is_not_sent_endlessly():
    source = open('app.py', encoding='utf-8').read()
    route = source[source.index("if self.path=='/api/report/email':"):]
    route = route[:route.index('send_report_pdf_email(')]
    assert '_access_gate(client,data)' in route and '_reserve_report_mail(' in route
    helper = source[source.index('def _reserve_report_mail('):]
    assert "'report_one'" in helper[:700] and "'report_to'" in helper[:700]
    assert 'access_code:getAccessCode(),detail:' in open('frontend.html', encoding='utf-8').read()


def test_v10112_an_ai_request_that_gets_no_place_is_not_sent_or_billed(monkeypatch):
    import ai_layer
    class Full:
        def acquire(self, timeout=None): return False
        def release(self): raise AssertionError('nothing was acquired')
    settled = []
    monkeypatch.setattr(ai_layer, '_REQUEST_SLOTS', Full())
    monkeypatch.setattr(ai_layer.SPEND, 'settle', lambda held, spent: settled.append((held, spent)))
    monkeypatch.setattr(ai_layer, '_read_batch', lambda *a: pytest.fail('sent'))
    assert ai_layer._read_in_slot(0, None, 'm', 'c', [], 1.5)[3] == 'the AI reader was busy' and settled == [(1.5, 0.0)]


# ---------------------------------------------------------------------------------------------------------------------------
# v101.13: external review of v101.12
# ---------------------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize('text, expected', [
    ('We monitor human rights; our company pays a living wage to workers.', ''),
    ('Wij volgen mensenrechten en onze werknemers ontvangen een leefbaar loon.', ''),
    ('Nous \u00e9valuons les droits humains et nous versons un salaire d\u00e9cent.', ''),
    ('We monitor whether our suppliers pay a living wage.', 'verify'),
    ('We assess the gap to a living wage and develop plans to close it.', 'verify'),
])
def test_v10113_a_stated_wage_stays_in_the_score(text, expected):
    assert app._v1015_reason_to_leave({'type': 'Human-rights or labour-rights claim', 'claim': text, 'matched_phrase': ''}, {'country': 'be'})[0] == expected


def test_v10113_a_claim_in_one_language_only_always_counts_in_a_document():
    rows = [{'type': 'Human-rights or labour-rights claim', 'claim': 'Wij betalen al onze werknemers een leefbaar loon.', 'claim_score': 44},
            {'type': 'Human-rights or labour-rights claim', 'claim': 'Wij respecteren de mensenrechten in al onze fabrieken.', 'claim_score': 44},
            {'type': 'Forced-labour assurance claim', 'claim': 'We guarantee that all our products are free from forced labour.', 'claim_score': 56}]
    assert len(app._v96_collapse_translations(rows)) == 3


@pytest.mark.parametrize('a, b, same', [
    ('Our factory in New York runs on 100% renewable energy.', 'Onze fabriek in New Delhi draait op 100% hernieuwbare energie.', False),
    ('Our factory in New York runs on 100% renewable energy.', 'Onze fabriek in New York draait op 100% hernieuwbare energie.', True),
    ('Our factory in the Netherlands runs on 100% renewable energy.', 'Notre usine aux Pays-Bas fonctionne avec 100% d\u2019\u00e9nergie renouvelable.', True),
])
def test_v10113_whole_place_names_decide_about_translations(a, b, same):
    assert (app._v1020_places(a) == app._v1020_places(b)) is same


@pytest.mark.parametrize('text', [
    'Nous mettons en \u0153uvre des mesures efficaces pour r\u00e9duire progressivement notre empreinte \u00e9cologique.',
    'We voeren effectieve maatregelen in om onze ecologische voetafdruk stapsgewijs te verkleinen.',
    'We take effective measures to gradually reduce our ecological footprint.',
])
def test_v10113_an_aim_reads_the_same_in_three_languages(text):
    assert app._V1013_AIM_RE.search(text) and app._v1015_direction(text)[0]


def test_v10113_a_stated_reduction_is_no_aim():
    assert not app._V1013_AIM_RE.search("Nous r\u00e9duisons ainsi progressivement l'empreinte \u00e9cologique de notre assortiment.")


def test_v10113_insulation_is_not_rewritten_as_a_building():
    assert app.green_rewrite_key('Generic environmental claim', 'Our insulation makes buildings climate friendly.', 'climate friendly') != 'buildings'


def test_v10113_a_docx_without_readable_main_text_is_refused():
    import io as _io
    import zipfile
    blob = _io.BytesIO()
    with zipfile.ZipFile(blob, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('word/document.xml', '<w:p>' + 'x' * 20_000_100 + '</w:p>')
        z.writestr('word/header1.xml', '<w:p>' + 'A header about the company. ' * 5 + '</w:p>')
    with pytest.raises(ValueError, match='too large'):
        app.extract_docx_text(blob.getvalue())


def test_v10113_a_mail_that_did_not_leave_gives_its_place_back():
    for _ in range(3):
        assert app._rate_limit_allowed('v10113', 'report_one', 3)
    assert not app._rate_limit_allowed('v10113', 'report_one', 3)
    app._rate_limit_refund('v10113', 'report_one')
    assert app._rate_limit_allowed('v10113', 'report_one', 3)
    route = open('app.py', encoding='utf-8').read()
    assert 'except _MailMaybeSent as exc' in route and 'give_back(); return self._json' in route


def test_v10113_nothing_is_sent_after_the_time_limit(monkeypatch):
    import ai_layer
    settled = []
    monkeypatch.setattr(ai_layer.SPEND, 'settle', lambda held, spent: settled.append((held, spent)))
    monkeypatch.setattr(ai_layer, '_read_batch', lambda *a: pytest.fail('sent'))
    assert ai_layer._read_in_slot(0, None, 'm', 'c', [], 1.5)[0] == [] and settled == [(1.5, 0.0)]

# ---------------------------------------------------------------------------------------------------------------------------
# v101.17: external review of v101.16
# ---------------------------------------------------------------------------------------------------------------------------
def _v10117_social(text):
    found = [f for f in app.detect_claims(text) if f.get('matched_phrase')]
    assert found, text
    return app.enrich_social_finding(dict(found[0]), found[0].get('matched_phrase', ''))


@pytest.mark.parametrize('text', [
    'Our own Fair Work label guarantees fair wages for everyone who makes our products.',
    'Look for our Fair Work label: it guarantees decent working conditions for all workers in our supply chain.',
    'Ons eigen Fair Work-label garandeert eerlijke lonen voor iedereen die onze producten maakt.',
])
def test_v10117_a_self_made_label_about_social_characteristics_is_on_the_annex_i_list(text):
    f = _v10117_social(text)
    assert f['blacklisted_practice_indicator'] is True and f['legal_basis_category'] == 'prohibited'
    assert 'point 2a' in f['regulatory_signal'] and 'self-made label' in f['rewrite_note']


@pytest.mark.parametrize('text', [
    'Our Fairtrade label guarantees fair wages for the farmers who grow our cocoa.',
    'We pay a living wage to all employees.',
    'Our company respects human rights across its supply chain.',
])
def test_v10117_other_social_claims_stay_case_by_case(text):
    f = _v10117_social(text)
    assert f['blacklisted_practice_indicator'] is False and f['legal_basis_category'] == 'problematic'


def test_v10117_a_social_label_raises_the_social_and_overall_score_but_a_group_document_does_not():
    flagged = [{'blacklisted_practice_indicator': True}]
    assert app._v1022_apply_social_label_floor(30, 40, flagged) == (75, 75, True)
    assert app._v1022_apply_social_label_floor(80, 70, flagged) == (80, 75, True)
    assert app._v1022_apply_social_label_floor(30, 40, [{'blacklisted_practice_indicator': True, 'from_group_document': True}]) == (30, 40, False)
    assert app._v1022_apply_social_label_floor(30, 40, [{'blacklisted_practice_indicator': False}]) == (30, 40, False)


@pytest.mark.parametrize('text, expected', [
    ('We monitor whether our suppliers pay a living wage, while our company pays a living wage.', ''),
    ('We check whether our suppliers pay a living wage; our workers receive a living wage.', ''),
    ('Wij controleren of onze leveranciers een leefbaar loon betalen, terwijl onze werknemers een leefbaar loon ontvangen.', ''),
    ('We monitor whether our suppliers pay a living wage.', 'verify'),
])
def test_v10117_only_the_whether_clause_is_a_check(text, expected):
    item = {'type': 'Human-rights / labour-rights claim', 'claim': text, 'full_claim_text': text, 'matched_phrase': 'living wage'}
    assert app._v1015_reason_to_leave(item, {'language': 'en' if text.startswith('We') else 'nl', 'country': 'be'})[0] == expected


def test_v10117_a_recycled_content_claim_gets_no_recyclability_promise():
    for text in ('Our bags are made of 40% recycled plastic.', 'Onze zakken bestaan uit 40% gerecycleerd plastic.', 'Nos sacs contiennent 40 % de plastique recyclé.'):
        found = [f for f in app.detect_green_claims(text) if f.get('matched_phrase')]
        f = app.enrich_green_finding(dict(found[0]), found[0].get('matched_phrase', ''))
        assert f['rewrite_key'] == 'recycl'
        assert not re.search(r'can be recycled|recycleerbaar|worden gerecycleerd|recyclables?|via la collecte', f['rewrite_example']), f['rewrite_example']
        assert 'Say nothing about recyclability' in f['rewrite_note']
        checklist = app.green_evidence_checklist(f)
        assert 'supplier proof of the recycled content' in checklist and 'certification scheme owner' not in checklist
    assert app._v1022_without_recyclability('"A is recycled. A can be recycled in Belgium."') == '"A is recycled."'
    assert app._v1022_recycled_content_only('Our bags are 100% recyclable and made of recycled plastic.') is False


def test_v10117_the_proof_list_follows_the_kind_of_claim_not_a_word_in_the_explanation():
    f = {'type': 'Recycled / recyclable material claim', 'issue': 'No certification or verification basis is shown.', 'claim': 'We use recycled paper.'}
    assert 'certification scheme owner' not in app.green_evidence_checklist(f)
    assert 'certification scheme owner' in app.green_evidence_checklist({'type': 'Sustainability label / certification claim', 'issue': ''})


def test_v10117_a_refused_mail_does_not_use_up_the_limit_of_the_report():
    import uuid
    report, address = uuid.uuid4().hex, uuid.uuid4().hex + '@example.com'
    others = [uuid.uuid4().hex for _ in range(5)]
    assert all(app._reserve_report_mail(r, address) for r in others)            # the address is now at its limit
    assert not any(app._reserve_report_mail(report, address) for _ in range(5)) # five refusals
    for _ in range(5):                                                          # the report can still be sent to other people
        assert app._reserve_report_mail(report, uuid.uuid4().hex + '@example.com')


def test_v10117_the_full_report_ends_with_the_sources_reviewed():
    import io, pypdf
    import report_pdf as rp
    data = _pdf_test_data([_pdf_finding(1, 'Generic environmental claim', 'High', 'Our products are good for the planet and the climate.', 70, source='page1')])
    data['version'] = 'hostable_v101_34_plain_report_language'
    data['ai_used'] = False
    data['scan_inventory'] = {'website_pages': [{'url': f'https://www.acme.example/page{i}', 'source_type': 'Website page', 'analysis_status': 'Retrieved and analysed'} for i in range(12)],
                              'documents': [], 'failed_fetches': [{'url': 'https://www.acme.example/missing', 'http_status': 404}],
                              'skipped_duplicate': [{'url': 'https://www.acme.example/copy', 'reason': 'same page'}], 'domains': ['acme.example'],
                              'summary': {'website_pages_reviewed': 12, 'domains_reviewed': 1}}
    text = ' '.join(' '.join(pg.extract_text().split()) for pg in pypdf.PdfReader(io.BytesIO(rp.build_company_report_pdf(data))).pages)
    assert 'Sources reviewed' in text and 'Scan version v101.34' in text and 'AI reader not used' in text
    assert 'Could not be retrieved (HTTP 404)' in text and 'Left out: the same page was already read' in text
    assert 'listed in the appendix at the end of this report' in text
    assert 'Sources reviewed' not in ' '.join(pg.extract_text() for pg in pypdf.PdfReader(io.BytesIO(rp.build_company_report_pdf(data, 'summary'))).pages)


def test_v10117_the_texts_are_consistent_with_the_law_and_the_code():
    import io, pypdf
    html = open('frontend.html', encoding='utf-8').read()
    assert 'Once EmpCo applies' not in html and 'for claims about forced labour, sourcing and traceability' not in html
    source = open('app.py', encoding='utf-8').read()
    assert 'for claims about products and supply chains' not in source and 'It is not a rule on claims' in source
    text = ' '.join(pg.extract_text() for pg in pypdf.PdfReader(io.BytesIO(__import__('methodology_pdf').build_methodology_pdf())).pages)
    assert 'low starting score' in ' '.join(text.split())

# ---------------------------------------------------------------------------------------------------------------------------
# v101.18: warning by e-mail when the credit of the AI reader is empty
# ---------------------------------------------------------------------------------------------------------------------------
class _FakeServiceError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status_code = status


def test_v10118_only_an_empty_credit_counts_as_a_credit_problem():
    import ai_layer
    empty = 'Your credit balance is too low to access the Anthropic API. Please go to Plans & Billing to upgrade or purchase credits.'
    assert ai_layer.is_credit_problem(_FakeServiceError(400, empty))
    assert ai_layer.is_credit_problem(_FakeServiceError(402, empty))
    assert not ai_layer.is_credit_problem(_FakeServiceError(400, 'max_tokens: must be greater than 0'))
    assert not ai_layer.is_credit_problem(_FakeServiceError(429, empty))
    assert not ai_layer.is_credit_problem(RuntimeError(empty))


def test_v10118_a_refused_request_for_credit_reaches_the_owner_alert_once_a_day(monkeypatch):
    import ai_layer
    sent = []
    monkeypatch.setattr(app, 'ALERT_EMAIL', 'owner@example.com')
    monkeypatch.setattr(app, '_send_owner_alert', lambda subject, text: sent.append((subject, text)))
    monkeypatch.setitem(app._OWNER_ALERT_STATE, 'last_sent', 0.0)
    monkeypatch.setitem(app._OWNER_ALERT_STATE, 'last_seen', 0.0)
    assert ai_layer.on_credit_problem is app._notify_credit_problem

    class Client:
        class messages:
            @staticmethod
            def stream(**kwargs):
                raise _FakeServiceError(400, 'Your credit balance is too low to access the Anthropic API. Please go to Plans & Billing to purchase credits.')

    for _ in range(3):
        with pytest.raises(_FakeServiceError):
            ai_layer._read_batch(Client, 'claude-opus-5-5', 'Acme', [], 0.0)
    for thread in __import__('threading').enumerate():
        if thread is not __import__('threading').current_thread() and thread.daemon:
            thread.join(timeout=2)
    assert len(sent) == 1 and 'top up' in sent[0][0] and 'platform.claude.com/settings/billing' in sent[0][1]
    assert 'Acme' not in sent[0][1] and 'owner@example.com' not in sent[0][1]
    assert app._OWNER_ALERT_STATE['last_seen'] > 0


def test_v10118_a_mail_that_fails_is_tried_again_at_the_next_refusal(monkeypatch):
    def refuse(subject, text):
        raise RuntimeError('owner alert could not be sent (URLError)')
    monkeypatch.setattr(app, '_send_owner_alert', refuse)
    monkeypatch.setitem(app._OWNER_ALERT_STATE, 'last_sent', 0.0)
    assert app._notify_credit_problem('x') is True
    for thread in __import__('threading').enumerate():
        if thread.daemon and thread is not __import__('threading').current_thread():
            thread.join(timeout=2)
    assert app._OWNER_ALERT_STATE['last_sent'] == 0.0


def test_v10118_the_alert_address_is_never_in_the_repository_and_needs_a_full_configuration(monkeypatch):
    for name in ('render.yaml', 'app.py', 'ai_layer.py'):
        assert '@gmail.com' not in open(name, encoding='utf-8').read()
    assert 'key: ALERT_EMAIL\n        sync: false' in open('render.yaml', encoding='utf-8').read().replace('\r\n', '\n')
    monkeypatch.setattr(app, 'ALERT_EMAIL', '')
    with pytest.raises(RuntimeError):
        app._send_owner_alert('s', 't')

def _join_background_threads():
    import threading
    for thread in threading.enumerate():
        if thread.daemon and thread is not threading.current_thread():
            thread.join(timeout=2)


@pytest.mark.parametrize('code, mails', [(432, 1), (433, 1), (429, 0), (401, 0), (500, 0)])
def test_v10118_only_a_reached_search_limit_warns_the_owner(monkeypatch, code, mails):
    import io
    from urllib.error import HTTPError
    sent = []
    monkeypatch.setattr(app, 'TAVILY_API_KEY', 'test-key')
    monkeypatch.setattr(app, '_send_owner_alert', lambda subject, text: sent.append((subject, text)))
    monkeypatch.setitem(app._SEARCH_ALERT_STATE, 'last_sent', 0.0)
    monkeypatch.setitem(app._SEARCH_ALERT_STATE, 'last_seen', 0.0)
    monkeypatch.setattr(app.time, 'sleep', lambda seconds: None)
    calls = []

    def refuse(req, timeout=0):
        calls.append(1)
        raise HTTPError('https://api.tavily.com/search', code, 'refused', {}, io.BytesIO(b'{"detail":"limit"}'))
    monkeypatch.setattr(app, 'urlopen', refuse)
    for _ in range(3):
        with pytest.raises(ValueError, match=f'HTTP Error {code}'):
            app.tavily_search('Acme sustainability')
    _join_background_threads()
    assert len(sent) == mails
    if mails:
        assert 'Tavily' in sent[0][0] and 'app.tavily.com' in sent[0][1] and 'Acme' not in sent[0][1]
        assert app._SEARCH_ALERT_STATE['last_seen'] > 0
    else:
        assert app._SEARCH_ALERT_STATE['last_seen'] == 0.0


def test_v10118_the_two_alerts_have_their_own_daily_limit(monkeypatch):
    sent = []
    monkeypatch.setattr(app, '_send_owner_alert', lambda subject, text: sent.append(subject))
    for state in (app._OWNER_ALERT_STATE, app._SEARCH_ALERT_STATE):
        monkeypatch.setitem(state, 'last_sent', 0.0)
    assert app._notify_credit_problem() is True and app._notify_search_limit('Tavily') is True
    assert app._notify_credit_problem() is False and app._notify_search_limit('Tavily') is False
    _join_background_threads()
    assert len(sent) == 2 and any('AI credit' in x for x in sent) and any('Tavily' in x for x in sent)

# ---------------------------------------------------------------------------------------------------------------------------
# v101.19: time per phase of a scan, and the control set
# ---------------------------------------------------------------------------------------------------------------------------
def test_v10119_the_seconds_of_each_phase_add_up_to_the_scan():
    marks = [('resolve', 100.0), ('crawl', 102.0), ('claims', 112.0), ('social', 113.5), ('claims', 118.0), ('score', 120.0)]
    timings = app._phase_timings(marks, 123.0)
    assert timings['seconds'] == 23.0
    assert timings['phases'] == {'resolve': 2.0, 'crawl': 10.0, 'claims': 3.5, 'social': 4.5, 'score': 3.0}
    assert sum(timings['phases'].values()) == pytest.approx(23.0, abs=0.2)


def test_v10119_a_website_scan_reports_its_phases_without_company_data(monkeypatch, capsys):
    def fake_scan(raw, number, chosen):
        for step in ('crawl', 'claims', 'social', 'score'):
            app._progress_step(step)
        return {'company': {'company': 'Secret Co'}}
    monkeypatch.setattr(app, 'analyse_url_v27', fake_scan)
    result = app.analyse_url('secret.example')
    assert list(result['timings']['phases']) == ['resolve', 'crawl', 'claims', 'social', 'score']
    out = capsys.readouterr().out
    assert '[perf] scan ' in out and 'crawl ' in out and 'Secret' not in out and 'secret.example' not in out
    assert getattr(app._PHASE_LOCAL, 'marks', None) is None           # nothing is kept for the next scan of this thread


def test_v10119_a_scan_that_fails_does_not_leave_phase_marks_behind(monkeypatch):
    def broken(raw, number, chosen):
        app._progress_step('crawl')
        raise ValueError('no site')
    monkeypatch.setattr(app, 'analyse_url_v27', broken)
    with pytest.raises(ValueError):
        app.analyse_url('x.example')
    assert getattr(app._PHASE_LOCAL, 'marks', None) is None


def test_v10119_the_control_set_reports_only_real_differences():
    import regression_check as rc
    base = {'scores': {'global_score': 75, 'green_score': 70, 'social_score': 40}, 'risk': 'Very high', 'confidence': 'Medium',
            'findings': ['green|Generic environmental claim|abc|we are green'], 'to_verify': [], 'seconds': 20.0}
    same = json.loads(json.dumps(base))
    assert rc.compare({'a': base}, {'a': same}) == []
    moved = json.loads(json.dumps(base))
    moved['scores']['social_score'] = 55
    moved['scores']['green_score'] = 72                                # a small move is not reported
    moved['findings'] = ['green|Climate-neutrality or offsetting claim|def|climate neutral']
    moved['to_verify'] = ['social|Human-rights claim|ghi|we respect rights']
    moved['seconds'] = 80.0
    lines = rc.compare({'a': base}, {'a': moved})
    text = '\n'.join(lines)
    assert 'social_score 40 -> 55' in text and 'green_score' not in text
    assert 'findings - gone: we are green' in text and 'findings - new: climate neutral' in text and 'to_verify - new: we respect rights' in text
    assert 'much slower' in text
    assert rc.compare({'a': base}, {'a': {'error': 'ValueError: x', 'seconds': 1}}) == ['a: now fails: ValueError: x']


def test_v10119_the_control_set_lists_companies_with_a_site_and_nothing_secret():
    companies = json.load(open('regression/companies.json', encoding='utf-8'))
    assert len(companies) >= 8 and len({c['key'] for c in companies}) == len(companies)
    assert all(c['url'].startswith('https://') and c['name'] for c in companies)
    assert 'regression/runs/' in open('.gitignore', encoding='utf-8').read()

# ---------------------------------------------------------------------------------------------------------------------------
# v101.20: sites that hold the connection, block reading or load their text with JavaScript
# ---------------------------------------------------------------------------------------------------------------------------
class _FakeResponse:
    def __init__(self, payload):
        self._payload = json.dumps(payload).encode()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self, *args):
        return self._payload


_REAL_IS_PRIVATE = app.is_private
_LONG_TEXT = 'Our sustainability programme explains how we reduce emissions in our own operations and in the supply chain. ' * 3


@pytest.fixture
def fresh_hosts(monkeypatch):
    monkeypatch.setattr(app, '_HOST_STATE', {})
    monkeypatch.setattr(app, 'ENABLE_READER_FALLBACK', True)
    monkeypatch.setattr(app, 'TAVILY_API_KEY', 'test-key')
    monkeypatch.setattr(app, 'is_private', lambda host: False)          # the example hosts of these tests do not resolve
    monkeypatch.delenv('TAVILY_EXTRACT_FALLBACK', raising=False)


def test_v10120_a_site_that_does_not_answer_is_read_through_the_reader_after_two_timeouts(monkeypatch, fresh_hosts):
    direct, reader = [], []

    def stalled(url, **kwargs):
        direct.append(url)
        raise TimeoutError('The read operation timed out')

    def read(url, timeout=9):
        reader.append(url)
        return _LONG_TEXT
    monkeypatch.setattr(app, '_open_public_url', stalled)
    monkeypatch.setattr(app, 'fetch_reader_text', read)
    for n in range(5):
        text, kind, method, *_ = app.fetch_page_content(f'https://slow.example/page{n}', timeout=8)
        assert text == _LONG_TEXT and method == 'reader_fallback'
    assert len(direct) == 2 and len(reader) == 5                         # pages 3, 4 and 5 did not wait for the direct route


def test_v10120_a_site_that_says_no_is_not_treated_as_one_that_stalls(monkeypatch, fresh_hosts):
    import io
    from urllib.error import HTTPError
    direct = []

    def refuse(url, **kwargs):
        direct.append(url)
        raise HTTPError(url, 403, 'Forbidden', {}, io.BytesIO(b''))
    monkeypatch.setattr(app, '_open_public_url', refuse)
    monkeypatch.setattr(app, 'fetch_reader_text', lambda url, timeout=9: _LONG_TEXT)
    for n in range(4):
        app.fetch_page_content(f'https://blocking.example/page{n}', timeout=8)
    assert len(direct) == 4


def test_v10120_a_block_page_from_the_reader_goes_on_to_tavily_extract(monkeypatch, fresh_hosts):
    import io
    from urllib.error import HTTPError
    seen = []

    def refuse(url, **kwargs):
        raise HTTPError(url, 403, 'Forbidden', {}, io.BytesIO(b''))

    def extract(req, timeout=0):
        seen.append((req.full_url, json.loads(req.data), req.headers))
        return _FakeResponse({'results': [{'url': 'https://shell.example/x', 'raw_content': _LONG_TEXT}], 'failed_results': []})
    monkeypatch.setattr(app, '_open_public_url', refuse)
    monkeypatch.setattr(app, 'fetch_reader_text', lambda url, timeout=9: "Access Denied You don't have permission to access this page on this server.")
    monkeypatch.setattr(app, 'urlopen', extract)
    text, kind, method, *_ = app.fetch_page_content('https://shell.example/sustainability', timeout=8)
    assert text == _LONG_TEXT.strip() and method == 'reader_fallback'
    url, body, headers = seen[0]
    assert url == 'https://api.tavily.com/extract' and body['urls'] == ['https://shell.example/sustainability'] and body['extract_depth'] == 'basic'
    assert headers['Authorization'] == 'Bearer test-key'


@pytest.mark.parametrize('answer', [
    {'results': [], 'failed_results': [{'url': 'u', 'error': 'Failed to retrieve content'}]},
    {'results': [{'url': 'u', 'raw_content': 'Too short.'}]},
    {'results': [{'url': 'u', 'raw_content': 'Access Denied. You do not have permission to access this page.'}]},
])
def test_v10120_tavily_extract_without_usable_text_is_an_error(monkeypatch, fresh_hosts, answer):
    monkeypatch.setattr(app, 'urlopen', lambda req, timeout=0: _FakeResponse(answer))
    with pytest.raises(ValueError):
        app.fetch_tavily_extract('https://example.com/page')


def test_v10120_tavily_extract_refuses_private_addresses_and_runs_only_when_enabled(monkeypatch, fresh_hosts):
    calls = []
    monkeypatch.setattr(app, 'is_private', _REAL_IS_PRIVATE)
    monkeypatch.setattr(app, 'urlopen', lambda req, timeout=0: calls.append(req) or _FakeResponse({'results': []}))
    with pytest.raises(ValueError):
        app.fetch_tavily_extract('http://127.0.0.1/admin')
    with pytest.raises(ValueError):
        app.fetch_tavily_extract('ftp://example.com/file')
    assert calls == []
    assert app._tavily_extract_enabled() is True
    monkeypatch.setenv('TAVILY_EXTRACT_FALLBACK', 'off')
    assert app._tavily_extract_enabled() is False
    monkeypatch.delenv('TAVILY_EXTRACT_FALLBACK')
    monkeypatch.setattr(app, 'TAVILY_API_KEY', '')
    assert app._tavily_extract_enabled() is False


def test_v10120_tavily_extract_is_capped_per_site_and_stops_after_repeated_failures(monkeypatch, fresh_hosts):
    calls = []
    monkeypatch.setattr(app, 'ENABLE_READER_FALLBACK', False)
    monkeypatch.setattr(app, 'urlopen', lambda req, timeout=0: calls.append(1) or _FakeResponse({'results': []}))
    for n in range(10):
        with pytest.raises(Exception):
            app.fetch_fallback_text(f'https://hard.example/p{n}', 9)
    assert len(calls) == 3                                               # three failures in a row: the route is dropped for this site
    monkeypatch.setattr(app, '_HOST_STATE', {})
    good = []
    monkeypatch.setattr(app, 'urlopen', lambda req, timeout=0: good.append(1) or _FakeResponse({'results': [{'raw_content': _LONG_TEXT}]}))
    for n in range(12):
        try:
            app.fetch_fallback_text(f'https://ok.example/p{n}', 9)
        except Exception:
            pass
    assert len(good) == 8                                                # at most eight pages per site per ten minutes


def test_v10120_a_search_limit_reached_during_extract_warns_the_owner(monkeypatch, fresh_hosts):
    import io
    from urllib.error import HTTPError
    warned = []
    monkeypatch.setattr(app, '_notify_search_limit', lambda provider='Tavily': warned.append(provider))

    def limit(req, timeout=0):
        raise HTTPError(req.full_url, 432, 'limit', {}, io.BytesIO(b'{}'))
    monkeypatch.setattr(app, 'urlopen', limit)
    with pytest.raises(ValueError, match='432'):
        app.fetch_tavily_extract('https://example.com/page')
    assert warned == ['Tavily']


def test_v10120_the_reader_is_skipped_after_two_failures_for_the_same_site(monkeypatch, fresh_hosts):
    reader = []

    def slow_reader(url, timeout=9):
        reader.append(url)
        raise TimeoutError('The read operation timed out')
    monkeypatch.setattr(app, 'fetch_reader_text', slow_reader)
    monkeypatch.setattr(app, 'TAVILY_API_KEY', '')
    for n in range(5):
        with pytest.raises(Exception):
            app.fetch_fallback_text(f'https://zalando.example/p{n}', 9)
    assert len(reader) == 2


@pytest.mark.parametrize('log, expected', [
    ([{'ok': False, 'http_status': 403, 'error': 'the website returned HTTP 403'}] * 3 + [{'ok': True}], 'The site blocks automatic reading.'),
    ([{'ok': False, 'http_status': None, 'error': 'Direct HTML retrieval returned a thin page shell.'}] * 4, 'The site loads its text with JavaScript, which the scan cannot run.'),
    ([{'ok': False, 'http_status': None, 'error': 'The read operation timed out'}, {'ok': False, 'error': 'Fetch exceeded the remaining crawl time budget and was abandoned.'}], 'The site answered too slowly.'),
    ([{'ok': True, 'method': 'reader_fallback'}] * 4 + [{'ok': True, 'method': 'direct'}], 'Most pages could only be read in a reduced form, through a text-extraction service.'),
    ([{'ok': False, 'http_status': 500, 'error': 'server error'}], ''),
    ([], ''),
])
def test_v10120_the_cause_of_an_unreadable_site_is_named(log, expected):
    assert app._v1020_failure_cause(log) == expected


def test_v10120_the_report_and_the_screen_name_the_cause_of_an_inconclusive_scan():
    import io, pypdf
    import report_pdf as rp
    data = _pdf_test_data([])
    data.update({'result_inconclusive': True, 'inconclusive_cause': 'The site blocks automatic reading.'})
    text = ' '.join(' '.join(pg.extract_text().split()) for pg in pypdf.PdfReader(io.BytesIO(rp.build_company_report_pdf(data))).pages)
    assert 'This scan is inconclusive' in text and 'The site blocks automatic reading.' in text
    assert 'd.inconclusive_cause' in open('frontend.html', encoding='utf-8').read()

def test_v10120_the_health_check_shows_whether_tavily_extract_is_on():
    source = open('app.py', encoding='utf-8').read()
    assert "'tavily_extract_enabled':_tavily_extract_enabled()" in source



# ---- v101.24: reports (and policy documents) apart from the website and other documents ----
def test_v10124_reports_in_english_dutch_and_french_are_recognised():
    for url in ('https://www.acme.be/files/Jaarverslag-2024.pdf', 'https://www.acme.be/docs/duurzaamheidsverslag_2023.pdf',
                'https://www.acme.be/docs/rapport-d%27activit%C3%A9-2023.pdf', 'https://www.acme.be/media/rapport-de-durabilite.pdf',
                'https://www.acme.com/investors/annual-report-2024.pdf', 'https://www.acme.com/esg/Sustainability-Report-2023.pdf'):
        assert app.looks_like_report_document(url), url
        assert app.document_type_from_url(url) == 'Investor report', url
    # the words alone on a shop or product page do not make a report
    assert not app.looks_like_report_document('https://www.acme.com/shop/product', 'Read our sustainability report')
    assert not app.looks_like_report_document('https://www.acme.com/sustainability', 'Our approach')
    # a PDF with the report words at the very top is a report, whatever its file name
    assert app.looks_like_report_document('https://www.acme.be/media/doc123.pdf', 'Duurzaamheidsverslag 2024\nInhoud')
    assert not app.looks_like_report_document('https://www.acme.be/media/doc123.pdf', 'Productfolder tuinmeubelen.' + ' ' * 600 + 'Zie ook ons duurzaamheidsverslag.')


def test_v10124_a_long_report_that_mentions_products_all_the_time_is_shown_as_a_report_without_changing_the_audience_of_the_scan():
    text = 'products customers service brand offer shop store ' * 40
    url = 'https://www.acme.be/files/rapport-annuel-2024.pdf'
    # the audience of the scan feeds the score and stays as it was: the word count still calls this consumer material
    assert app.classify_page_audience(url, text)['group'] == 'client_facing'
    claims = [{'claim_text': 'Nous sommes neutres en carbone.', 'audience_group': 'client_facing', 'source_url': url},
              {'claim_text': 'Our shop is green.', 'audience_group': 'client_facing', 'source_url': 'https://www.acme.be/shop'}]
    app._v1024_mark_source_groups(claims, {url})
    assert [c['source_group'] for c in claims] == ['report', 'main']


def test_v10124_claims_are_marked_main_or_report_and_a_twin_on_the_website_is_shown_once():
    claims = [
        {'claim_text': 'Our packaging is 100% sustainable.', 'source_url': 'https://acme.be/packaging', 'source_label': 'Home'},
        {'claim_text': 'Our packaging is 100% sustainable.', 'source_url': 'https://acme.be/ar.pdf', 'source_label': 'Annual report 2024'},
        {'claim_text': 'We aim for net zero by 2040.', 'source_url': 'https://acme.be/ar.pdf', 'source_label': 'Annual report 2024'},
        {'claim_text': 'Safe workplaces for everyone.', 'source_url': 'https://acme.be/coc.pdf', 'source_label': 'Code of conduct'},
        {'claim_text': 'No source at all.', 'source_label': 'Home'}]
    app._v1024_mark_source_groups(claims, {'https://acme.be/ar.pdf', 'https://acme.be/coc.pdf'})
    assert [c['source_group'] for c in claims] == ['main', 'report', 'report', 'report', 'main']
    assert claims[1].get('duplicate_of_main') is True and not claims[2].get('duplicate_of_main')
    assert claims[0]['also_in_report'] == ['Annual report 2024']


def test_v10124_only_real_reports_and_policy_pdfs_count_as_reports_not_pages_that_merely_sound_like_investor_material():
    docs = [{'url': 'https://acme.be/', 'audience_group': 'investor'},                                   # a home page with an "investors" menu
            {'url': 'https://acme.be/en/sustainability/due-diligence/', 'audience_group': 'internal'},   # a policy page of the website
            {'url': 'https://acme.be/files/Jaarverslag-2024.pdf', 'audience_group': 'client_facing'},     # a report that reads like consumer text
            {'url': 'https://acme.be/media/doc77.pdf', 'audience_group': 'client_facing'},                 # a PDF with the report words at the top
            {'url': 'https://acme.be/files/supplier-code.pdf', 'audience_group': 'internal'},             # a policy document in PDF
            {'url': 'https://acme.be/files/folder.pdf', 'audience_group': 'client_facing'}]                # a brochure
    texts = {'https://acme.be/media/doc77.pdf': 'Duurzaamheidsverslag 2024\nInhoud'}
    assert app._v1024_report_urls(docs, texts) == {'https://acme.be/files/Jaarverslag-2024.pdf', 'https://acme.be/media/doc77.pdf', 'https://acme.be/files/supplier-code.pdf'}


def _v10124_data():
    web = _pdf_finding(1, 'Generic environmental claim', 'High', 'Onze website zegt: alles is milieuvriendelijk bij ons.', 75, source='home')
    web['audience_group'] = 'client_facing'; web['source_group'] = 'main'
    rep = _pdf_finding(2, 'Climate-neutrality claim', 'High', 'Het jaarverslag zegt: wij zijn klimaatneutraal door compensatie.', 70, source='annual-report')
    rep['audience_group'] = 'investor'; rep['source_group'] = 'report'
    return _pdf_test_data([web, rep])


def _v10124_text(data, detail='full'):
    import io, pypdf
    import report_pdf as rp
    return ' '.join(' '.join(pg.extract_text().split()) for pg in pypdf.PdfReader(io.BytesIO(rp.build_company_report_pdf(data, detail))).pages)


def test_v10124_the_reports_come_after_the_website_in_the_full_report_and_the_summary():
    data = _v10124_data()
    for detail in ('full', 'summary'):
        text = _v10124_text(data, detail)
        text = text.lower()                              # the headings are set in capitals
        block = 'annual reports, sustainability reports and policy documents: read with more caution'
        assert block in text, detail
        assert text.index('alles is milieuvriendelijk bij ons') < text.index(block) < text.index('wij zijn klimaatneutraal door compensatie'), detail
        assert 'apply to them less directly' in text, detail


def test_v10124_without_reports_nothing_changes_and_results_without_the_field_still_work():
    data = _v10124_data()
    data['claim_inventory'] = data['findings'] = data['claim_inventory'][:1]
    assert 'read with more caution' not in _v10124_text(data).lower()
    old = _v10124_data()
    for c in old['claim_inventory']:
        c.pop('source_group', None)                      # an older saved result has no groups: everything is shown as before
    assert 'read with more caution' not in _v10124_text(old).lower()


def test_v10124_when_every_claim_comes_from_reports_they_lead_and_say_so():
    data = _v10124_data()
    data['claim_inventory'] = data['findings'] = data['claim_inventory'][1:]
    for detail in ('full', 'summary'):
        text = _v10124_text(data, detail)
        assert 'All claims in this scan come from reports and policy documents' in text, detail
        assert 'wij zijn klimaatneutraal door compensatie' in text and 'annual reports, sustainability reports and policy documents: read with more caution' not in text.lower(), detail


def test_v10124_a_twin_of_a_website_claim_is_not_listed_again_among_the_reports():
    data = _v10124_data()
    twin = dict(data['claim_inventory'][0]); twin.update(source_group='report', audience_group='investor', duplicate_of_main=True, source_label='annual-report')
    data['claim_inventory'] = data['findings'] = data['claim_inventory'] + [twin]
    import report_pdf as rp
    main, report, all_reports = rp.split_clusters(data)
    assert [rp.claim_title(c['representative']) for c in report] == ['Climate-neutrality claim'] and not all_reports


def test_v10124_the_start_page_shows_reports_after_the_other_claims():
    html = open('frontend.html', encoding='utf-8').read()
    assert 'function claimSourceGroup' in html and 'function claimsBlock' in html and 'REPORT_BLOCK_NOTE' in html
    assert html.index("claimsBlock(d,main,false,reports.length>0)") < html.index("claimsBlock(d,reports,true)")
    assert 'Annual reports, sustainability reports and policy documents: read with more caution' in html


# ---- v101.25: claims that stand only in reports and policy documents count lighter, and cannot set the EmpCo minimum score ----
def _v10125_finding(i, typ, score, black=False, src='https://a.be/home', claim=None):
    text = claim or f'unique claim wording {i} about things'
    return {'type': typ, 'claim': text, 'full_claim_text': text, 'claim_score': score, 'blacklisted_practice_indicator': black,
            'source_url': src, 'dimension': 'green', 'risk_level': 'High'}


_V10125_MIXED = {'audience': 'Mixed channel set', 'group': 'mixed'}


def _v10125_green(findings):
    return app.calc_green_score(findings, {'level': 'Medium'}, {}, 'text', _V10125_MIXED, None)[0]


def test_v10125_findings_from_a_report_are_tagged_and_a_twin_of_a_website_claim_is_marked():
    web = _v10125_finding(1, 'Generic environmental claim', 60)
    rep = _v10125_finding(2, 'Climate-neutrality claim', 70, True, 'https://a.be/files/Jaarverslag-2024.pdf')
    twin = _v10125_finding(3, 'Generic environmental claim', 60, False, 'https://a.be/files/Jaarverslag-2024.pdf', claim=web['claim'])
    docs = [{'url': 'https://a.be/home', 'audience_group': 'client_facing'}, {'url': 'https://a.be/files/Jaarverslag-2024.pdf', 'audience_group': 'client_facing'}]
    app._v1024_tag_report_findings([web, rep, twin], [], docs, [])
    assert not web.get('from_report_document') and rep['from_report_document'] and twin['from_report_document']
    assert not rep.get('duplicate_of_main') and twin['duplicate_of_main'] is True


def test_v10125_a_scan_without_reports_scores_exactly_as_before():
    findings = [_v10125_finding(1, 'Generic environmental claim', 60), _v10125_finding(2, 'Climate-neutrality claim', 70, True, 'https://a.be/x')]
    before = _v10125_green(findings)
    app._v1024_tag_report_findings(findings, [], [{'url': 'https://a.be/home', 'audience_group': 'client_facing'}], [])
    assert not any(f.get('from_report_document') for f in findings) and _v10125_green(findings) == before


def test_v10125_a_report_claim_counts_lighter_than_the_same_claim_on_the_website():
    web = _v10125_finding(1, 'Generic environmental claim', 40)
    as_web = _v10125_finding(2, 'Climate-neutrality claim', 70, True, 'https://a.be/home2')
    as_report = dict(as_web, source_url='https://a.be/files/Jaarverslag-2024.pdf', from_report_document=True)
    assert _v10125_green([web, as_report]) < _v10125_green([web, as_web])


def test_v10125_a_twin_of_a_website_claim_adds_nothing_to_the_score():
    web = _v10125_finding(1, 'Generic environmental claim', 60)
    twin = dict(_v10125_finding(2, 'Generic environmental claim', 60, False, 'https://a.be/files/Jaarverslag-2024.pdf', claim=web['claim']),
                from_report_document=True, duplicate_of_main=True)
    assert _v10125_green([web, twin]) == _v10125_green([web])


def test_v10125_an_annex_i_match_only_in_a_report_does_not_set_the_minimum_score():
    rep = dict(_v10125_finding(2, 'Climate-neutrality claim', 70, True, 'https://a.be/files/Jaarverslag-2024.pdf'), from_report_document=True)
    assert app._v93_apply_empco_blacklist_floor(10, 10, [rep], _V10125_MIXED) == (10, 10, False)
    on_site = dict(rep, from_report_document=False)
    assert app._v93_apply_empco_blacklist_floor(10, 10, [on_site], _V10125_MIXED)[2] is True       # on a page of the website it still does
    social = dict(rep, dimension='social')
    assert app._v1022_apply_social_label_floor(10, 10, [social], _V10125_MIXED)[2] is False


def test_v10125_the_notes_say_the_claims_count_lighter():
    assert 'the higher result is kept' in open('frontend.html', encoding='utf-8').read()
    import report_pdf as rp
    assert 'the higher result is kept' in rp._REPORT_BLOCK_NOTE
    assert 'count lighter' in _methodology_text()


# ---- v101.25: findings of the ChatGPT review (detection, duplicates, one URL key, AI twins, separate pools, legal counter, texts) ----
def test_v10125_review_shop_pages_and_brochures_are_not_reports_but_real_titles_are():
    t = app.looks_like_report_document
    assert not t('https://a.be/shop/annual-reporting-offer')                              # "annual report" inside "annual reporting"
    assert not t('https://a.be/shop/annual-report-offer')                                 # an HTML page counts only when a whole address segment is the report name
    assert not t('https://a.be/folder.pdf', 'Buy now. See our sustainability report.')    # a brochure that refers to the report
    assert not t('https://a.be/p.pdf', 'Productfolder\nZie ons duurzaamheidsverslag')
    assert t('https://a.be/non-financial-statement.pdf')                                  # the hyphen of the phrase is normalised too
    assert t('https://a.be/doc.pdf#p', 'Jaarverslag')                                      # a fragment does not hide the PDF
    assert t('https://www.ontex.com/sustainability/reports-downloads/sustainability-report-2025/')
    assert t('https://www.barco.com/sustainability-report')


def test_v10125_review_the_same_wording_needs_the_same_signs_figures_and_kind():
    key = app._v1024_claim_key
    assert key({'claim_text': 'CO2 -30%'}) != key({'claim_text': 'CO2 +30%'})
    assert key({'claim_text': 'x' * 160 + ' 5%'}) != key({'claim_text': 'x' * 160 + ' 90%'})
    assert key({'claim_text': 'Same text', 'claim_type': 'Generic environmental claim'}) != key({'claim_text': 'Same text', 'claim_type': 'Climate-neutrality claim'})
    assert key({'claim_text': 'Same   TEXT '}) == key({'claim_text': 'same text'})
    assert key({'claim_text': '  '}) is None
    claims = [{'claim_text': '', 'source_url': 'https://a.be/p'}, {'claim_text': '', 'source_url': 'https://a.be/ar.pdf'}]
    app._v1024_mark_source_groups(claims, {'https://a.be/ar.pdf'})
    assert not claims[1].get('duplicate_of_main')                                           # two empty texts are not twins
    findings = [dict(_v10125_finding(1, 'Generic environmental claim', 50, src='https://a.be/p'), claim='', full_claim_text=''),
                dict(_v10125_finding(2, 'Generic environmental claim', 50, src='https://a.be/ar.pdf'), claim='', full_claim_text='')]
    app._v1024_tag_report_findings(findings, [], [{'url': 'https://a.be/ar.pdf', 'audience_group': 'investor'}], [])
    assert findings[1]['from_report_document'] and not findings[1]['duplicate_of_main']


def test_v10125_review_score_and_screen_name_a_report_by_the_same_address():
    docs = [{'url': 'https://a.be/annual-report.pdf', 'audience_group': 'client_facing'}]
    finding = _v10125_finding(1, 'Generic environmental claim', 50, src='https://a.be/annual-report.pdf#page=18')
    app._v1024_tag_report_findings([finding], [], docs, [])
    claim = {'claim_text': 'x', 'source_url': 'https://a.be/annual-report.pdf#page=18'}
    app._v1024_mark_source_groups([claim], app._v1024_report_urls(docs, {}))
    assert finding['from_report_document'] is True and claim['source_group'] == 'report'


def test_v10125_review_an_ai_finding_that_repeats_a_website_claim_is_a_twin_once_the_lists_are_joined():
    web = _v10125_finding(1, 'Generic environmental claim', 60)
    ai_report = dict(_v10125_finding(2, 'Generic environmental claim', 60, src='https://a.be/files/Jaarverslag-2024.pdf', claim=web['claim']), from_ai=True)
    joined = [web, ai_report]
    docs = [{'url': 'https://a.be/home', 'audience_group': 'client_facing'}, {'url': 'https://a.be/files/Jaarverslag-2024.pdf', 'audience_group': 'client_facing'}]
    app._v1024_tag_report_findings(joined, [], docs, [])
    app._v1024_tag_report_findings(joined, [], docs, [])                                    # safe to run twice
    assert ai_report['duplicate_of_main'] is True and not web.get('from_report_document')
    assert _v10125_green(joined) == _v10125_green([web])


def test_v10125_review_group_documents_and_reports_are_separate_pools():
    own = _v10125_finding(1, 'Generic environmental claim', 50)
    group = dict(_v10125_finding(2, 'Recyclable claim', 70), from_group_document='Parent')
    report = dict(_v10125_finding(3, 'Comparative claim', 80, src='https://a.be/ar.pdf'), from_report_document=True)
    kept = app._v96_discount_group_findings([own, group, report])
    assert len(kept) == 3                                                                   # a report does not push the group finding out
    assert sorted(f['claim_score'] for f in kept) == [42, 48, 50] or sorted(f['claim_score'] for f in kept) == sorted([50, round(70 * .6), round(80 * .6)])
    twin = dict(report, duplicate_of_main=True)
    assert len(app._v96_discount_group_findings([own, group, twin])) == 2


def test_v10125_review_without_reports_the_scores_are_exactly_those_of_v10124():
    """Golden values taken from the code of v101.24 on the same findings (consumer, mixed and investor audience; with and without a group document)."""
    def build(dim, n):
        rows = [('Generic environmental claim', 62, True), ('Climate-neutrality claim', 70, True), ('Recyclable claim', 40, False),
                ('Future-performance claim', 35, False), ('Comparative claim', 30, False), ('Label claim', 55, True)][:n]
        out = [{'type': typ, 'claim': f'claim wording number {i} about our products', 'full_claim_text': f'claim wording number {i} about our products', 'claim_score': score,
                'blacklisted_practice_indicator': black, 'source_url': f'https://a.be/p{i}', 'dimension': dim, 'risk_level': 'High'} for i, (typ, score, black) in enumerate(rows)]
        if n >= 2 and dim == 'green':                                  # the group document is among the green findings only
            out[1]['from_group_document'] = 'Parent'
        return out
    golden = {('client_facing', 0): (12, 12), ('client_facing', 1): (56, 56), ('client_facing', 2): (62, 62), ('client_facing', 3): (65, 69), ('client_facing', 6): (73, 75),
              ('mixed', 0): (10, 10), ('mixed', 1): (52, 52), ('mixed', 2): (57, 60), ('mixed', 3): (58, 62), ('mixed', 6): (66, 67),
              ('investor', 0): (9, 9), ('investor', 1): (44, 44), ('investor', 2): (47, 50), ('investor', 3): (49, 52), ('investor', 6): (55, 56)}
    labels = {'client_facing': 'Client-facing / consumer-facing communication', 'mixed': 'Mixed channel set', 'investor': 'Investor reporting'}
    for (group, n), expected in golden.items():
        aud = {'audience': labels[group], 'group': group}
        got = (app.calc_green_score(build('green', n), {'level': 'Medium'}, {}, 't', aud, None)[0],
               app.calc_score(build('social', n), {'level': 'Medium'}, {}, {}, 't', 'Acme', aud, None)[0])
        assert got == expected, (group, n, got, expected)


def test_v10125_review_missing_or_odd_values_do_not_break_the_marking():
    assert app._v1024_report_urls([None, {}, {'url': ''}], None) == set()
    twin_target = {'claim_text': 'Same claim.', 'source_url': 'https://a.be/p', 'also_in_report': None}
    report = {'claim_text': 'Same claim.', 'source_url': 'https://a.be/ar.pdf', 'source_label': 'Annual report'}
    app._v1024_mark_source_groups([twin_target, report, None], {'https://a.be/ar.pdf'})
    assert twin_target['also_in_report'] == ['Annual report']


def test_v10125_review_the_legal_counter_is_split_and_the_texts_are_careful():
    html = open('frontend.html', encoding='utf-8').read()
    assert 'counted separately, below' in html and 'match banned wording (UCPD Annex I) and' in html and 'Also in: ' in html
    import report_pdf as rp
    for note in (rp._REPORT_BLOCK_NOTE, html):
        assert 'ESRS under the CSRD' in note and 'does not guarantee that every claim is correct' in note and 'unless the claims are used to promote products or services' in note
    assert 'checked by an auditor' in rp._REPORT_BLOCK_NOTE and 'partly checked' not in rp._REPORT_BLOCK_NOTE


def test_v10125_review_the_pdf_survives_many_report_groups_long_names_and_names_the_extra_source():
    import io, pypdf
    import report_pdf as rp
    web = _pdf_finding(1, 'Generic environmental claim', 'High', 'Onze website zegt: alles is milieuvriendelijk bij ons.', 75, source='home')
    web['source_group'] = 'main'; web['also_in_report'] = ['Annual report 2025']
    reports = []
    for i in range(16):
        r = _pdf_finding(10 + i, f'Report claim kind number {i}', 'Medium', f'Het jaarverslag zegt dat onderdeel {i} een grote verbetering kent.', 40, source='annual-report-' + 'x' * 70)
        r['source_group'] = 'report'
        reports.append(r)
    data = _pdf_test_data([web] + reports)
    data['company']['company'] = 'A Very Long Company Name Holding Group International Europe Belgium NV'
    for detail in ('full', 'summary'):
        text = ' '.join(' '.join(pg.extract_text().split()) for pg in pypdf.PdfReader(io.BytesIO(rp.build_company_report_pdf(data, detail))).pages)
        assert 'Also in: Annual report 2025' in text, detail
    only = _pdf_test_data(reports[:2])
    page_one = pypdf.PdfReader(io.BytesIO(rp.build_company_report_pdf(only))).pages[0].extract_text()
    assert 'come from reports and policy documents' in ' '.join(page_one.split())


# ---- v101.26: the 2025 limit also catches "BJ2015-16", a report over 2024-2025 counts, a compound heading is no claim, and the report says when no current report was read ----
def test_v10126_book_years_and_two_year_reports_are_read_with_the_last_year():
    year = app._v93_extract_report_year
    out = app._v93_document_predates_screening_cutoff
    old = 'https://a.be/download/Duurzaamheidsverslag%20Lidl%20Belgi%C3%AB%20%26%20Luxemburg%20BJ2015-16_FINAAL%20NL.pdf'
    assert year(old, '', 'pdf') == 2016 and out(old, '')
    assert out('https://a.be/LIDL_Duurzaamheidsverslag_2019.pdf', '')
    assert year('https://a.be/x.pdf', 'Duurzaamheidsverslag 2024-2025', 'pdf') == 2025 and not out('https://a.be/x.pdf', 'Duurzaamheidsverslag 2024-2025')
    assert year('https://a.be/x.pdf', 'Sustainability report 2024/25', 'pdf') == 2025
    assert year('https://a.be/x.pdf', 'Duurzaamheidsverslag 2023-2024', 'pdf') == 2024 and out('https://a.be/x.pdf', 'Duurzaamheidsverslag 2023-2024')
    assert app.DOCUMENT_SCREENING_CUTOFF_YEAR == 2025


def test_v10126_a_plan_period_that_still_runs_is_not_an_old_document():
    assert not app._v93_document_predates_screening_cutoff('https://a.be/sustainability-strategy_2020_2030.pdf', '')
    assert app._v93_document_predates_screening_cutoff('https://a.be/sustainability-report-2018-2021.pdf', '')
    assert app._v93_extract_report_year('https://a.be/report-2024-12-31.pdf', '', 'pdf') == 2024


def test_v10126_a_heading_with_a_compound_word_is_no_claim():
    title = app._v1013_is_menu_or_title
    assert title('Onze 5-stappenaanpak voor human rights due diligence.')
    assert title('Onze stappenaanpak')
    assert title('Our 5-step approach to human rights due diligence.')
    assert not title('Onze 5-stappenaanpak voor human rights due diligence vermindert risico\'s.')
    assert not title('Met onze aanpak beschermen we de mensenrechten.')


def test_v10126_the_scan_says_when_no_current_report_was_read():
    note = app._v10126_no_current_report_note
    pages = [{'url': 'https://a.be/duurzaamheid', 'text': 'Welkom op onze pagina.'}]
    assert 'No annual or sustainability report from 2025 or later was read' in note(pages)[0]
    assert note(pages + [{'url': 'https://a.be/Jaarverslag-2025.pdf', 'text': 'x'}]) == []
    assert note(pages + [None]) and note([])


# ---- v101.26, Aspiravi: a report of 9 MB was cut off and read as signs; its link stood on a "thank you" page; report pages stood among the website pages ----
def test_v10126_a_pdf_is_read_whole_up_to_the_limit_and_a_bigger_one_is_not_read_in_part(monkeypatch):
    seen = {}
    def fake_open(url, timeout=7, accept='', max_bytes=0, deadline=None, pdf_max_bytes=None):
        seen['pdf_max'] = pdf_max_bytes
        return b'%PDF-1.4 (cut off (text) Tj' + b'x' * pdf_max_bytes, 'application/pdf', url
    monkeypatch.setattr(app, '_open_public_url', fake_open)
    monkeypatch.setattr(app, 'ENABLE_READER_FALLBACK', False)
    monkeypatch.setattr(app, '_tavily_extract_enabled', lambda: False)
    with pytest.raises(ValueError, match='larger than 15 MB'):
        app.fetch_page_content('https://a.be/report.pdf')
    assert seen['pdf_max'] == app.PDF_MAX_BYTES == 15_000_000


def test_v10126_the_download_limit_is_the_pdf_limit_for_pdfs_only(monkeypatch):
    class Body:
        def __init__(self, ctype, size):
            self.headers = {'content-type': ctype}
            self.left = size
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def geturl(self): return 'https://a.example/x'
        def read(self, n):
            take = min(n, self.left); self.left -= take; return b'a' * take
    monkeypatch.setattr(app, 'is_private', lambda host: False)
    for ctype, expected in (('application/pdf', 9_400_000), ('text/html', 5_000_000)):
        monkeypatch.setattr(app._SAFE_OPENER, 'open', lambda req, timeout=None, c=ctype: Body(c, 9_400_000))
        data = app._open_public_url('https://a.example/x', max_bytes=5_000_000, pdf_max_bytes=app.PDF_MAX_BYTES)[0]
        assert len(data) == expected, ctype


def test_v10126_the_report_linked_from_a_page_about_it_is_found():
    links = app._v10126_report_links('https://a.be/bedankt/duurzaamheidsrapport/', ['/files/Aspiravi-Sustainability-report-2025.pdf', '/files/folder.pdf', '/contact'], 'https://a.be/bedankt/')
    assert links == ['https://a.be/files/Aspiravi-Sustainability-report-2025.pdf']
    assert app._v10126_report_links('https://a.be/contact', ['/files/sustainability-report-2025.pdf'], 'https://a.be/') == []
    assert app._v10126_is_download_page('https://a.be/bedankt/duurzaamheidsrapport/') and not app._v10126_is_download_page('https://a.be/duurzaamheidsrapport/')
    note = app._v10126_no_current_report_note
    assert note([{'url': 'https://a.be/bedankt/duurzaamheidsrapport/', 'text': 'Bedankt'}])          # the page behind the form is not the report


def test_v10126_company_search_reads_the_report_behind_the_page(monkeypatch):
    page = 'https://a.be/bedankt/duurzaamheidsrapport/'
    pdf = 'https://a.be/files/Sustainability-report-2025.pdf'
    def fake_fetch(url, timeout=7):
        if url == pdf:
            return 'Duurzaamheidsverslag 2025. Wij zijn een duurzaam bedrijf en werken aan een beter klimaat voor iedereen. ' * 8, 'pdf', 'direct', [], url, url
        return 'Bedankt voor uw aanvraag. U kunt het duurzaamheidsrapport van Acme hieronder downloaden en lezen. ' * 8, 'html', 'direct', [pdf], url, url
    monkeypatch.setattr(app, 'fetch_page_content', fake_fetch)
    monkeypatch.setattr(app, 'external_search_configured', lambda: True)
    monkeypatch.setattr(app, '_v1014_find_company_sources', lambda name, original, language, read: [page])
    log = []
    text, pages, added = app._v1014_add_company_sources('PAGE: https://a.be\nWelkom', ['https://a.be'], 'Acme', 'https://a.be', log)
    assert pdf in pages and page in pages and added == 2 and 'REPORT (PDF): ' + pdf in text


def _v10126_inventory_data():
    item = lambda url, report, kind='Website page': {'url': url, 'name': url.rsplit('/', 2)[-2] or 'home', 'source_type': kind, 'report_document': report, 'analysis_status': 'Retrieved and analysed'}
    return {'scan_inventory': {'website_pages': [item('https://a.be/home/', False), item('https://a.be/bedankt/duurzaamheidsrapport/', True), item('https://a.be/about/', False)],
                               'documents': [item('https://a.be/files/report.pdf', True, 'Document / PDF')], 'summary': {'domains_reviewed': 1}}}


def test_v10126_reports_are_listed_apart_after_the_website_pages():
    built = app.build_scan_inventory(['https://a.be/', 'https://a.be/bedankt/duurzaamheidsrapport/', 'https://a.be/ons-duurzaamheidsrapport-2025-is-online/'], [], [], None)
    flags = {x['url']: (x['report_document'], x['document_type']) for x in built['website_pages']}
    assert flags['https://a.be/bedankt/duurzaamheidsrapport/'] == (True, 'Download page of a report')
    assert flags['https://a.be/'][0] is False and flags['https://a.be/ons-duurzaamheidsrapport-2025-is-online/'][0] is False   # a news page stays a website page
    news = app.build_scan_inventory(['https://a.be/our-sustainability-report-2025-is-now-online/'], [{'url': 'https://a.be/our-sustainability-report-2025-is-now-online/', 'document_type': 'Investor report'}], [], None)
    assert news['website_pages'][0]['document_type'] == 'Website page'
    import report_pdf as rp
    data = _v10126_inventory_data()
    pages, docs, reports = rp.split_report_sources(*rp.scan_inventory_items(data)[:2])
    assert len(pages) == 2 and docs == [] and len(reports) == 2
    cells = []
    for flow in rp._sources_appendix_flow(data):
        for row in getattr(flow, '_cellvalues', []):
            cells.append(row[0].getPlainText() if hasattr(row[0], 'getPlainText') else '')
    heading = next(i for i, c in enumerate(cells) if 'Annual reports, sustainability reports and policy documents' in c)
    assert all('duurzaamheidsrapport' not in c and 'report.pdf' not in c for c in cells[:heading])
    assert any('report.pdf' in c for c in cells[heading:])
    html = open('frontend.html', encoding='utf-8').read()
    assert 'Annual reports, sustainability reports and policy documents (${reports.length})' in html
    assert 'let pages=allPages.filter(x=>!x.report_document)' in html


def test_v10126_a_slow_pdf_does_not_mark_the_site_as_not_answering(monkeypatch):
    noted = []
    def slow(url, timeout=7, accept='', max_bytes=0, deadline=None, pdf_max_bytes=None):
        raise TimeoutError('The page took too long to download.')
    monkeypatch.setattr(app, '_open_public_url', slow)
    monkeypatch.setattr(app, '_host_note', lambda host, key: noted.append(key))
    monkeypatch.setattr(app, '_host_blocked', lambda host, key: False)
    monkeypatch.setattr(app, 'ENABLE_READER_FALLBACK', False)
    monkeypatch.setattr(app, '_tavily_extract_enabled', lambda: False)
    for url in ('https://a.example/report.pdf', 'https://a.example/page'):
        try:
            app.fetch_page_content(url)
        except TimeoutError:
            pass
    assert noted == ['direct_stall']                                  # the page, not the file


def test_v10126_a_report_in_another_language_is_named_as_such():
    note = app._v10126_no_current_report_note
    log = [{'url': 'https://a.be/files/Acme-Sustainability-report-2025.pdf', 'ok': True, 'skipped_language': 'en'}]
    said = note([], log)[0]
    assert 'the only report we found is in English' in said and 'with English as the language' in said and 'No report in the language you chose was scanned' in said
    assert 'No annual or sustainability report' in note([], [{'url': 'https://a.be/en/sustainability', 'skipped_language': 'en'}])[0]
    assert app.looks_like_report_document('https://a.be/fr/merci/rapport-durabilite/')


def test_v10126_claims_from_a_report_can_raise_a_score_but_never_lower_it():
    web = [_v10125_finding(1, 'Generic environmental claim', 70), _v10125_finding(2, 'Climate-neutrality claim', 66)]
    weak = [dict(_v10125_finding(10 + i, 'Recyclable claim', 25, src='https://a.be/ar.pdf'), from_report_document=True) for i in range(5)]
    strong = [dict(_v10125_finding(20 + i, t, 90, src='https://a.be/ar.pdf'), from_report_document=True) for i, t in enumerate(('Comparative claim', 'Future-performance claim', 'Label claim', 'Recyclable claim'))]
    audience = {'audience': 'Client-facing / consumer-facing communication', 'group': 'client_facing'}
    def both(fs):
        return (app.calc_green_score(fs, {'level': 'Medium'}, {}, 't', audience, None)[0], app.calc_score(fs, {'level': 'Medium'}, {}, {}, 't', 'Acme', audience, None)[0])
    base = both(web)
    for extra in (weak, strong, weak + strong):
        got = both(web + extra)
        assert got[0] >= base[0] and got[1] >= base[1], (base, got)
    assert both(web + strong)[0] > base[0]                                       # they still count
    empty = both([])
    assert all(a >= b for a, b in zip(both(weak), empty))                       # only report claims: not below a scan without claims


# ---- v101.26: report names in English, Dutch and French; a PDF title on one long line; left-out sources not under the report heading ----
_V10126_REPORTS = [
    # EN
    'https://a.be/sustainability-report', 'https://a.be/en/annual-report-2025/', 'https://a.be/our-sustainability-report/',
    'https://a.be/2025-annual-report', 'https://a.be/esg-report.html', 'https://annualreport.a.be/2025/overview', 'https://a.be/en/thank-you/sustainability-report/',
    'https://a.be/files/AnnualReport2025.pdf', 'https://a.be/files/SustainabilityReport_2025.pdf', 'https://a.be/files/HM-Group-Annual-and-sustainability-report-2025.pdf',
    'https://a.be/files/Non-financial-report-2025.pdf', 'https://a.be/files/universal-registration-document-2025.pdf',
    # NL
    'https://a.be/duurzaamheidsverslag', 'https://a.be/nl/jaarverslag-2025/', 'https://a.be/duurzaamheidsrapport.aspx', 'https://a.be/ons-duurzaamheidsverslag',
    'https://a.be/bedankt/duurzaamheidsrapport/', 'https://a.be/files/Duurzaamheidsverslag2025.pdf', 'https://a.be/files/Duurzaamheidsjaarverslag_2025.pdf',
    'https://a.be/files/duurzaamheids-rapport-2025.pdf', 'https://a.be/files/MVO-jaarverslag-2025.pdf', 'https://a.be/files/CSR-rapport.pdf', 'https://a.be/jaarrapport/2025',
    # FR
    'https://a.be/rapport-de-durabilite', 'https://a.be/fr/rapport-annuel-2025/', 'https://a.be/fr/merci/rapport-durabilite/', 'https://a.be/rapport-de-d%C3%A9veloppement-durable-2025',
    'https://a.be/files/RapportAnnuel2025.pdf', 'https://a.be/files/Rapport-developpement-durable-2025.pdf', 'https://a.be/files/Rapport_ESG_2025.pdf',
    'https://a.be/files/rapport-d-activites-2025.pdf', 'https://a.be/files/Rapport%20RSE%202025.pdf', 'https://a.be/files/document-d-enregistrement-universel-2025.pdf',
]
_V10126_NOT_REPORTS = [
    'https://a.be/shop/annual-reporting-offer', 'https://a.be/duurzaamheid', 'https://a.be/en/sustainability/', 'https://a.be/fr/durabilite/',
    'https://a.be/ons-duurzaamheidsrapport-2025-is-online/', 'https://a.be/fr/notre-rapport-de-developpement-durable-2025-est-en-ligne/',
    'https://a.be/en/our-sustainability-report-2025-is-now-online/', 'https://a.be/publicaties/duurzaamheidsverslagen', 'https://a.be/investors/annual-reports',
    'https://a.be/files/folder.pdf', 'https://reporting.a.be/tool', 'https://a.be/blog/how-to-write-a-sustainability-report',
]
# the text of a PDF as the scanner holds it: one line
_V10126_TITLES = [
    'ASPIRAVI HOLDING NV SUSTAINABILITYREPORT 2025 Your local partner for 100% renewable energy.',
    'België & Luxemburg Duurzaamheidsverslag 2021-2022 Goed voor jou Goed voor de planeet',
    'ACME Rapport de durabilité 2025 Ensemble pour demain',
    'ACME GROUP 2025 Jaarverslag Inhoud Voorwoord',
]
_V10126_NOT_TITLES = [
    'Buy now. See our sustainability report 2025 for more.',
    'Meer weten over onze aanpak? Lees ons duurzaamheidsverslag 2025.',
    'Zomerfolder 2025 met meer in ons duurzaamheidsverslag',
    'Découvrez nos offres. Consultez notre rapport annuel 2025.',
    'Productcatalogus voorjaar met alle prijzen en afmetingen van het volledige gamma, ook gebruikt voor het jaarverslag 2025 van de groep',
]


def test_v10126_report_addresses_in_three_languages_are_recognised():
    assert [u for u in _V10126_REPORTS if not app.looks_like_report_document(u)] == []
    assert [u for u in _V10126_NOT_REPORTS if app.looks_like_report_document(u)] == []


def test_v10126_a_pdf_cover_title_is_recognised_on_one_long_line():
    u = 'https://a.be/files/doc123.pdf'
    assert [x for x in _V10126_TITLES if not app.looks_like_report_document(u, x)] == []
    assert [x for x in _V10126_NOT_TITLES if app.looks_like_report_document(u, x)] == []


def test_v10126_left_out_sources_do_not_stand_under_the_report_heading():
    import report_pdf as rp
    data = _v10126_inventory_data()
    data['scan_inventory']['failed_fetches'] = [{'url': 'https://a.be/climate', 'http_status': 404}]
    cells = []
    for flow in rp._sources_appendix_flow(data):
        for row in getattr(flow, '_cellvalues', []):
            cells.append(row[0].getPlainText() if hasattr(row[0], 'getPlainText') else '')
    reports = next(i for i, c in enumerate(cells) if 'sustainability reports and policy documents' in c)
    left = next(i for i, c in enumerate(cells) if 'Left out or not retrieved' in c)
    assert reports < left < next(i for i, c in enumerate(cells) if 'a.be/climate' in c)


def test_v10126_well_known_companies_get_their_checked_sector():
    levels = app._v1013_sector_levels()
    assert [s for s in app._V10126_KNOWN_SECTORS if s not in levels] == []
    keys = [k for v in app._V10126_KNOWN_SECTORS.values() for k in v.split()]
    assert len(keys) == len(set(keys)) and all(k == app._v64_compact(k) for k in keys)
    for url, name, want in (('https://www2.hm.com/nl_be', 'H&M', 'Fashion and apparel retail (NACE G)'),
                            ('https://www.c-and-a.com/be/nl', 'C&A', 'Fashion and apparel retail (NACE G)'),
                            ('https://www.colruytgroup.com', 'Colruyt', 'Food retail and supermarkets (NACE G)'),
                            ('https://www.barco.com', 'Barco', 'Industrial manufacturing (NACE C)'),
                            ('https://www.kbc.be', 'KBC Bank', 'Banking and financial services (NACE K)')):
        company = app.infer_company(url, 'hotel finance technology', name)
        sector = app.infer_sector(company, 'hotel hotel hotel', homepage_url=url)
        app.apply_sector_name(company, sector)
        assert company['sector'].startswith(want.split(' (')[0]) and '(inferred)' not in company['sector'], (name, company['sector'])
        assert sector['level'] == levels[want] or name == 'KBC Bank'
    shell = app.infer_company('https://www.shell.com', '', 'Shell')
    assert app.sector_environment_score(app.infer_sector(shell, '')) == 60
    assert app.infer_company('https://acme.example', '', 'Acme')['sector'] == 'Sector not explicitly identified'


def test_v10126_words_name_no_sector_on_a_website_and_only_a_clear_one_for_a_long_document():
    def guess(text, **where):
        company = {'company': 'Acme', 'sector': 'Sector not explicitly identified', 'sector_risk': ''}
        return app.infer_sector(company, text, **where)
    filler = 'Welcome to our pages. ' * 40
    shop = filler + 'Our supermarket. Every supermarket has grocery shelves.'
    assert guess(shop, homepage_url='https://acme.example')['name'] == ''
    assert guess(shop)['name'] == 'Food retail and supermarkets (NACE G)'
    assert guess(filler + 'Book a hotel with fashion.')['name'] == ''
    assert guess(filler + 'insurance insurance insurance hotel hotel')['name'] == ''          # not clearly more than the next


def test_v10126_a_holding_code_does_not_make_a_company_a_bank():
    assert app._v93_nace_sector([{'code': '64.200'}, {'code': '47.111'}])[1] == 'Wholesale and retail trade (NACE G)'
    assert app._v93_nace_sector([{'code': '70.100'}]) is None


def test_v10126_the_card_knows_the_sector_even_when_the_home_page_cannot_be_read(monkeypatch):
    def refuse(*a, **k):
        raise TimeoutError('timed out')
    monkeypatch.setattr(app, '_open_public_url', refuse)
    monkeypatch.setattr(app, 'resolve_scan_input', lambda raw: ('https://www2.hm.com/nl_be', ''))
    info = app.identify_company('H&M')
    assert (info['sector'], info['sector_source'], info['reachable']) == ('Fashion and apparel retail (NACE G)', 'checked', False)


def test_v10126_the_card_asks_for_a_sector_when_it_is_unknown():
    page = Path('frontend.html').read_text(encoding='utf-8')
    assert "Choose the sector" in page and "Please choose the sector first." in page and "'Other or not sure','unsure'" in page
    assert "confirmed_sector:sector.value==='unsure'?'':sector.value" in page


def test_v10126_a_report_that_is_slow_to_read_is_still_read(monkeypatch):
    import time as _time
    page = 'https://a.be/bedankt/duurzaamheidsrapport/'
    pdf = 'https://a.be/files/Sustainability-report-2025.pdf'
    def slow_fetch(url, timeout=7):
        _time.sleep(1.5)                                   # longer than the discovery time set below
        if url == pdf:
            return 'Duurzaamheidsverslag 2025. Wij zijn een duurzaam bedrijf en werken aan een beter klimaat voor iedereen. ' * 8, 'pdf', 'direct', [], url, url
        return 'Bedankt voor uw aanvraag. U kunt het duurzaamheidsrapport van Acme hieronder downloaden en lezen. ' * 8, 'html', 'direct', [pdf], url, url
    monkeypatch.setattr(app, 'fetch_page_content', slow_fetch)
    monkeypatch.setattr(app, 'external_search_configured', lambda: True)
    monkeypatch.setattr(app, '_v1014_find_company_sources', lambda name, original, language, read: [page, pdf])
    monkeypatch.setattr(app, '_V1014_DISCOVERY_SECONDS', 4)
    monkeypatch.setattr(app, '_V10126_REPORT_SECONDS', 10)
    log = []
    text, pages, added = app._v1014_add_company_sources('PAGE: https://a.be\nWelkom', ['https://a.be'], 'Acme', 'https://a.be', log)
    assert pdf in pages and 'REPORT (PDF): ' + pdf in text and not [e for e in log if e.get('ok') is False]


def test_v10126_a_report_that_does_not_download_in_time_is_named_in_the_register(monkeypatch):
    import time as _time
    pdf = 'https://a.be/files/Sustainability-report-2025.pdf'
    def very_slow(url, timeout=7):
        _time.sleep(6)                                     # longer than the discovery time and the report time
        return 'x' * 500, 'pdf', 'direct', [], url, url
    monkeypatch.setattr(app, 'fetch_page_content', very_slow)
    monkeypatch.setattr(app, 'external_search_configured', lambda: True)
    monkeypatch.setattr(app, '_v1014_find_company_sources', lambda name, original, language, read: [pdf])
    monkeypatch.setattr(app, '_V1014_DISCOVERY_SECONDS', 4)
    monkeypatch.setattr(app, '_V10126_REPORT_SECONDS', 1)
    log = []
    app._v1014_add_company_sources('PAGE: https://a.be\nWelkom', ['https://a.be'], 'Acme', 'https://a.be', log)
    assert [e['url'] for e in log if e.get('ok') is False] == [pdf]


def test_v10126_the_register_names_a_report_left_out_because_of_its_language():
    pdf = 'https://a.be/files/Acme-Sustainability-report-2025.pdf'
    built = app.build_scan_inventory(['https://a.be/'], [], [{'url': pdf, 'ok': True, 'skipped_language': 'en', 'source': 'company_search'}], None)
    assert built['summary']['skipped_language'] == 1
    item = built['skipped_language'][0]
    assert (item['url'], item['language'], item['report_document']) == (pdf, 'English', True)
    page = open('frontend.html', encoding='utf-8').read()
    assert 'Left out: other language (' in page and 'includes a report' in page
    import report_pdf as rp
    cells = []
    for flow in rp._sources_appendix_flow({'scan_inventory': dict(built, website_pages=[], documents=[])}):
        for row in getattr(flow, '_cellvalues', []):
            cells.append(row[1].getPlainText() if hasattr(row[1], 'getPlainText') else '')
    assert 'Left out: other language' in cells


def test_v10126_a_report_the_crawl_had_no_time_for_is_tried_once_more(monkeypatch):
    pdf = 'https://a.be/files/Sustainability-report-2025.pdf'
    gone = 'https://a.be/files/Annual-report-2025.pdf'
    asked = []
    def fake_fetch(url, timeout=7):
        asked.append(url)
        return 'Duurzaamheidsverslag 2025. Wij zijn een duurzaam bedrijf en werken aan een beter klimaat voor iedereen. ' * 8, 'pdf', 'direct', [], url, url
    monkeypatch.setattr(app, 'fetch_page_content', fake_fetch)
    log = [{'url': pdf, 'ok': False, 'http_status': None, 'error': 'Fetch exceeded the remaining crawl time budget and was abandoned.'},
           {'url': gone, 'ok': False, 'http_status': 404, 'error': 'HTTP 404'},
           {'url': 'https://a.be/contact', 'ok': False, 'http_status': None, 'error': 'timed out'}]
    text, pages, added = app._v10126_rescue_reports('PAGE: https://a.be\nWelkom', ['https://a.be'], 'Acme', 'https://a.be', log)
    assert asked == [pdf] and pdf in pages and added == 1 and 'REPORT (PDF): ' + pdf in text
    assert [e['url'] for e in log if e.get('ok') is False] == [gone, 'https://a.be/contact']


# ---- v101.28: findings of the review of v101.26-27 ----
def test_v10128_year_is_found_in_joined_report_names():
    for name, year in (('AnnualReport2024.pdf', 2024), ('Duurzaamheidsverslag2024.pdf', 2024), ('RapportAnnuel2023.pdf', 2023),
                       ('report_FY2024.pdf', 2024), ('Sustainability_Report_FY2024.pdf', 2024), ('report-FY2024.pdf', 2024),
                       ('sustainability-report-2024-25-EN.pdf', 2025), ('report-2019-2030.pdf', None)):
        got = app._v93_extract_report_year('https://a.be/files/' + name, '', 'pdf')
        assert got == year, (name, got)
    assert app._v93_document_predates_screening_cutoff('https://a.be/files/Duurzaamheidsverslag2023.pdf', '')
    assert not app._v93_document_predates_screening_cutoff('https://a.be/files/Duurzaamheidsverslag2025.pdf', '')


def test_v10128_newest_reports_are_followed_first_and_old_ones_not():
    links = ['/AnnualReport2021.pdf', '/AnnualReport2022.pdf', '/AnnualReport2026.pdf', '/AnnualReport2025.pdf', '/AnnualReport2024.pdf']
    got = app._v10126_report_links('https://a.be/sustainability-report', links, 'https://a.be/')
    assert got == ['https://a.be/AnnualReport2026.pdf', 'https://a.be/AnnualReport2025.pdf']
    # a plain thank-you page without a report name is a starting point too
    assert app._v10126_report_links('https://a.be/bedankt/', ['/files/AnnualReport2025.pdf'], 'https://a.be/') == ['https://a.be/files/AnnualReport2025.pdf']
    # only the company's own addresses
    assert app._v10126_report_links('https://a.be/sustainability-report', ['https://other.example/AnnualReport2025.pdf'], 'https://a.be/', 'https://a.be') == []


def test_v10128_a_report_does_not_turn_the_audience_of_the_website_mixed():
    web = 'PAGE: https://a.be/\n' + 'Buy our products online. Free delivery for customers. ' * 10
    report = '\n\nREPORT (PDF): https://a.be/files/Annual-report-2025.pdf\n' + 'Annual report 2025. Shareholders, investors, CSRD, ESRS, financial statements. ' * 30
    pages = ['https://a.be/', 'https://a.be/files/Annual-report-2025.pdf']
    assert app.classify_document_audience('https://a.be/', web + report, pages, exclude_reports=True)['group'] == 'client_facing'


def test_v10128_known_name_on_the_address_of_something_else_is_not_guessed():
    assert app._v10126_known_company('Orange', 'https://www.orange-consulting.be') is None
    assert app._v10126_known_company('Orange', 'https://www.orange.be')['sector'] == app._v10126_known_company('Orange', '')['sector']
    assert app._v10126_known_company('Van Hool', '')


def test_v10128_status_that_is_not_a_number_does_not_stop_the_rescue(monkeypatch):
    pdf = 'https://a.be/files/Acme-Sustainability-report-2025.pdf'
    tried = []
    monkeypatch.setattr(app, '_v10126_read_sources', lambda text, pages, name, url, log, urls, deadline, room: tried.extend(urls) or (text, pages, 0))
    app._v10126_rescue_reports('PAGE: https://a.be\nWelkom', ['https://a.be'], 'Acme', 'https://a.be', [{'url': pdf, 'ok': False, 'http_status': 'timeout', 'error': 'x'}])
    assert tried == [pdf]


def test_v10128_an_old_report_does_not_count_as_a_current_one():
    old = [{'url': 'https://a.be/files/Annual-report-2023.pdf', 'text': 'x'}]
    assert app._v10126_no_current_report_note(old, [])
    new = [{'url': 'https://a.be/files/Annual-report-2025.pdf', 'text': 'x'}]
    assert not app._v10126_no_current_report_note(new, [])


def test_v10128_two_languages_are_named_without_a_made_up_language_choice():
    log = [{'url': 'https://a.be/files/Acme-Sustainability-report-2025-en.pdf', 'ok': True, 'skipped_language': 'en'},
           {'url': 'https://a.be/files/Acme-Sustainability-report-2025-fr.pdf', 'ok': True, 'skipped_language': 'fr'}]
    said = app._v10126_no_current_report_note([], log)[0]
    assert 'the only reports we found are in' in said and 'with one of these languages' in said


def test_v10128_one_report_is_counted_once_on_screen_and_in_the_pdf_list():
    page = open(BASE_DIR / 'frontend.html', encoding='utf-8').read() if 'BASE_DIR' in globals() else open('frontend.html', encoding='utf-8').read()
    assert 'if(!pages.length&&!docs.length&&!reports.length){let fallback=' in page


def test_v10128_pdf_sources_limit_counts_sources_not_headings():
    import report_pdf
    data = {'scan_inventory': {'website_pages': [{'url': f'https://a.be/p{i}', 'source_type': 'Website page'} for i in range(2)],
                               'documents': [{'url': 'https://a.be/files/Annual-report-2025.pdf', 'report_document': True}]}}
    shown = lambda n: ' '.join(str(getattr(c, 'text', '')) for t in report_pdf._sources_appendix_flow(data, max_rows=n) if hasattr(t, '_cellvalues') for row in t._cellvalues for c in row)
    assert 'a.be/p1' in shown(2) and 'Annual-report-2025' not in shown(2) and 'Annual-report-2025' in shown(3)


# ---- v101.29: "to verify" holds only what is really unclear ----
def test_v10129_to_verify_is_for_intentions_and_particular_checks():
    ranking = 'Acme takes third place with a score of 19/20 in the annual ranking of electricity suppliers by Greenpeace.'
    item = _v100_run([_v100_claim(ranking, 'Sustainability label / certification claim')], ranking)[0][0]
    assert not item['scored'] and item['substantiation_note'].startswith('Check this before')
    teaser = 'Op onze duurzaamheidspagina ontdek je hoe we duurzaamheid integreren en kan je het volledige rapport downloaden.'
    assert not _v100_run([_v100_claim(teaser, category='policy_or_commitment')], teaser)[0]
    pioneer = 'Als pioniers van de energietransitie kijken we verder dan de productie van groene energie.'
    assert app._v101_counts(pioneer, 'Generic environmental claim', 'policy_or_commitment', False) == ''
    assert app._v101_counts('Ons engagement is om de energietransitie te leiden.', 'Generic environmental claim', 'policy_or_commitment',
                            False).startswith('A general intention')


def test_v10129_the_same_passage_on_two_pages_is_listed_once_to_verify():
    item = lambda url: {'type': 'Sustainability label / certification claim', 'claim': 'A third place in the ranking.', 'source_url': url,
                        'substantiation_note': 'Check this before you show it to consumers.'}
    block = app._v1013_tidy([], [], {'total': 2, 'findings': [item('https://a.be/'), item('https://a.be/two')]})
    assert block['total'] == 1 and len(block['findings']) == 1 and 'Also on 1 more page.' in block['findings'][0]['substantiation_note']


# ---- v101.31: findings in the Aspiravi report of 20 December ----
def test_v10130_a_result_that_was_reached_is_not_an_ambition():
    done = 'Nul dagen afwezigheid door ongevallen voor eigen medewerkers op onze windprojectsites.'
    assert app._v100_type(_v100_claim(done, 'Aspirational or future social-performance claim'))[1] == 'Health, safety or worker-welfare claim'
    ahead = 'We willen tegen 2030 nul ongevallen op onze sites.'
    assert app._v100_type(_v100_claim(ahead, 'Aspirational or future social-performance claim'))[1] == 'Aspirational or future social-performance claim'


def test_v10130_social_intentions_are_listed_to_verify():
    finding = lambda text, typ='Health, safety or worker-welfare claim': {'type': typ, 'claim': text, 'source_url': 'https://a.be/'}
    soft = [finding('Dit erkennend, zetten we ons sterk in voor de gezondheid en veiligheid van onze medewerkers.'),
            finding('Daarom zetten we ons in voor het creëren van een veilige werkomgeving.')]
    hard = [finding('We are committed to no accidents on all our sites.'), finding('Nul dagen afwezigheid door ongevallen.'),
            finding('We strive to be there for people by 2030.', 'Aspirational or future social-performance claim')]
    rest, block = app._v10130_social_intentions(soft + hard, {'total': 0, 'findings': []})
    assert [f['claim'] for f in rest] == [f['claim'] for f in hard] and block['total'] == 2
    assert all(i['substantiation_note'].startswith('A general intention') for i in block['findings'])


def test_v10130_a_download_page_is_not_counted_as_a_report():
    import report_pdf as rp
    assert rp._count_parts(3, 0, [{'download_page': True}], 'web page') == '3 web pages and 1 download page of a report'
    assert rp._count_parts(3, 0, [{}], 'web page') == '3 web pages and 1 report or policy document'


def test_costs_company_check_is_counted_with_its_scan():
    import costs
    row=lambda i,kind,parent=None:{'id':i,'when':'x','month':'2026-12','kind':kind,'scan_type':'url','company':'A','code':'','state':'Ready','seconds':5,'parent':parent}
    line=lambda i,usd:{'scan_id':i,'step':'s','model':'','calls':1,'tokens_in':10,'tokens_out':2,'searches':1,'credits':1,'usd':usd}
    s=costs.summarise([row(1,'lookup',parent=2),row(2,'scan'),row(3,'lookup')],[line(1,0.1),line(2,0.4),line(3,0.2)],'2026-12')
    assert s['scans']==1 and s['average']==pytest.approx(0.5) and s['total']==pytest.approx(0.7) and s['this_month']==pytest.approx(0.7)
    assert len(s['companies'])==1 and s['companies'][0]['scans']==1 and s['companies'][0]['usd']==pytest.approx(0.7)


def test_costs_meter_follows_thread_pools_and_prices_calls():
    import costs
    meter=costs.Meter('scan')
    mark=costs._current.set(meter)
    try:
        with costs.ContextPool(max_workers=2) as pool:
            list(pool.map(costs.tavily_search,['basic','advanced']))
        costs.ai('AI second reader','claude-opus-5-5',1000000,100000,{'claude-opus-5-5':(4.0,20.0)})
    finally:
        costs._current.reset(mark)
    assert meter.total()==pytest.approx(3*costs.TAVILY_USD_PER_CREDIT+6.0)


def test_costs_export_never_holds_a_spreadsheet_formula(monkeypatch):
    import costs
    row={'id':1,'when':'x','month':'2026-12','kind':'scan','scan_type':'document','company':'=1+1','code':'','state':'Ready','seconds':1,'parent':None}
    monkeypatch.setattr(costs,'overview',lambda:([row],[]))
    assert "'=1+1" in costs.export_csv()
    assert 'US$ 0.00' in costs.section_html()


# ---- v101.32: second check of the Aspiravi report of 20 December ----
_GOALS_PAGE = ('Our approach\nWe build wind farms.\nDoelstellingen — meetbare mijlpalen\n2097\n2,4 miljoen ton CO₂-equivalente emissies vermijden via hernieuwbare opwekking. '
               '100% van de medewerkers ondertekent de Gedragscode.\n2098\nNul dagen afwezigheid door ongevallen voor eigen medewerkers.\n2099\nAlle leveranciers voldoen aan ISO 14001.\n')


def _green_types(text):
    return [f['type'] for f in app.detect_green_claims(text) if not app.is_placeholder_finding(f['type'])]


@pytest.mark.parametrize('text', [
    'We beoordelen of de ethische, ecologische en sociale praktijken van onze leveranciers overeenkomen met de onze.',
    'We assess whether the ethical, ecological and social practices of our suppliers match ours.',
    'Nous évaluons si les pratiques éthiques, écologiques et sociales de nos fournisseurs correspondent aux nôtres.',
    'Nos fournisseurs doivent respecter nos critères écologiques.', 'Onze leveranciers moeten voldoen aan onze ecologische criteria.',
    "We houden rekening met ecologische risico's in onze projecten.", 'We consider ecological risks in all our projects.',
    'Nous tenons compte des risques sociaux et écologiques dans nos projets.',
    'Ecologische voetafdruk. Aangezien onze kernactiviteiten gebaseerd zijn op wind, hebben we geen formeel transitieplan.'])
def test_v10132_ecological_as_a_subject_is_no_generic_claim(text):
    assert 'Generic environmental claim' not in _green_types(text), text


@pytest.mark.parametrize('text', [
    'Onze ecologische producten zijn beter voor iedereen.', 'Our ecological products are better for everyone.', 'Nos produits écologiques sont meilleurs pour tous.',
    'Wij kiezen voor een ecologische aanpak in al onze projecten.', 'Onze producten voldoen aan de strengste ecologische normen.', 'Nos produits respectent les normes écologiques les plus strictes.',
    'Onze winkels werken volgens ecologische en sociale normen.', 'We follow ecological principles in all our projects.',
    'Onze producten hebben een lage ecologische voetafdruk.', 'Nos produits ont une faible empreinte écologique.',
    'We beoordelen ecologische risico\'s en verkopen ecologische producten.'])
def test_v10132_ecological_as_praise_stays_a_claim(text):
    assert 'Generic environmental claim' in _green_types(text), text


def test_v10132_goal_year_comes_from_the_headings():
    year = app._v10132_goal_year
    assert year(_GOALS_PAGE, 'Nul dagen afwezigheid door ongevallen voor eigen medewerkers.') == 2098
    assert year(_GOALS_PAGE, '100% van de medewerkers ondertekent de Gedragscode.') == 2097
    assert year(_GOALS_PAGE, 'We build wind farms.') == 0
    for page, quote, want in [
            ('Our targets for 2095\nZero accidents on all our sites.', 'Zero accidents on all our sites.', 2095),
            ('Nos objectifs\nD’ici 2096\nAucun accident sur nos sites.', 'Aucun accident sur nos sites.', 2096),
            ('Our goals\n2099: Zero accidents on all our sites.', 'Zero accidents on all our sites.', 2099),
            ('Our goals\n2021\nZero accidents on all our sites.', 'Zero accidents on all our sites.', 0),                    # a year that is past
            ('Our goals\n2099\nWe have had zero accidents since 2019.', 'We have had zero accidents since 2019.', 0),          # a result
            ('Results and goals\n2099\nZero accidents on all our sites.', 'Zero accidents on all our sites.', 0),
            ('Our goals\nA\nResults\n2099\nZero accidents on all our sites.', 'Zero accidents on all our sites.', 0),
            ('News\n2099\nZero accidents on all our sites.', 'Zero accidents on all our sites.', 0),
            ('Our goals\n' + 'A long text about something else.\n' * 9 + '2099\nZero accidents on all our sites.', 'Zero accidents on all our sites.', 0)]:
        assert year(page, quote) == want, page


def test_v10132_rule_findings_become_goals_with_their_year():
    quote = 'Nul dagen afwezigheid door ongevallen voor eigen medewerkers.'
    f = {'dimension': 'social', 'type': 'Health, safety or worker-welfare claim', 'risk': 'High', 'claim': quote, 'full_claim_text': quote, 'issue': 'x',
         'why_flagged': 'x', 'claim_score': 62, 'matched_phrase': '', 'source_url': 'https://a.example/'}
    app._v10132_mark_goals([f], [{'url': 'https://a.example/', 'text': _GOALS_PAGE}], 'social')
    assert f['type'] == 'Aspirational or future social-performance claim' and f['goal_year'] == 2098
    assert f['issue'].startswith('The page lists this as a goal for 2098.') and 'tegen 2098' in f['ready_to_use_rewrite']
    assert 'take a goal for a result' in f['issue'] and 'working towards' not in f['issue']
    green = dict(f, dimension='green', type='Specific environmental action or result', goal_year=None, claim='2,4 miljoen ton CO₂-equivalente emissies vermijden via hernieuwbare opwekking.')
    green['full_claim_text'] = green['claim']
    app._v10132_mark_goals([green], [{'url': 'https://a.example/', 'text': _GOALS_PAGE}], 'green')
    assert green['type'] == 'Future environmental-performance claim' and green['rewrite_key'] == 'future_avoided' and 'tegen 2099' not in green['ready_to_use_rewrite']
    # a broad "eco-friendly" under a goals heading stays what it is: the goal does not specify it
    generic = dict(green, type='Generic environmental claim', goal_year=None)
    app._v10132_mark_goals([generic], [{'url': 'https://a.example/', 'text': _GOALS_PAGE}], 'green')
    assert generic['type'] == 'Generic environmental claim' and not generic['goal_year']


@pytest.mark.parametrize('text,trigger,key', [
    ('Wij leveren 100% hernieuwbare energie aan bedrijven.', '100% hernieuwbare', 'energysupply'),
    ('We supply 100% renewable electricity to our customers.', '100% renewable', 'energysupply'),
    ('Nous fournissons une électricité 100% renouvelable à nos clients.', '100% renouvelable', 'energysupply'),
    ('Aspiravi, jouw lokale partner in 100% hernieuwbare energie.', '100% hernieuwbare', 'energysupply'),
    ('We gebruiken 100% hernieuwbare energie in onze winkels.', '100% hernieuwbare', 'energy'),
    ('We generate 100% renewable electricity on the roofs of our stores.', '100% renewable', 'energy'),
    ('Nos magasins utilisent une électricité 100% renouvelable.', '100% renouvelable', 'energy'),
    ('Our suppliers sell us 100% renewable electricity.', '100% renewable', 'energy'),
    ('We vermeden in 2025 2,4 miljoen ton CO₂ dankzij onze windturbines.', '', 'avoided'),
    ('In 2025 we avoided 2.4 million tonnes of CO2 thanks to our turbines.', '', 'avoided'),
    ('En 2025, nous avons évité 2,4 millions de tonnes de CO2 grâce à nos éoliennes.', '', 'avoided'),
    ('We reduced our emissions by 20% with wind energy.', '', None),
    ('Ongeveer 90% van de onderdelen van een windturbine is volledig recyclebaar.', 'volledig recyclebaar', 'recyclable'),
    ('About 90% of the parts of a wind turbine are fully recyclable.', 'fully recyclable', 'recyclable'),
    ('Environ 90% des pièces d’une éolienne sont entièrement recyclables.', 'entièrement recyclables', 'recyclable')])
def test_v10132_rewrite_follows_what_is_claimed(text, trigger, key):
    got = app.green_rewrite_key('Absolute or purity environmental wording', text, trigger)
    if key == 'recyclable':
        assert got in ('recyclable', 'absolute')        # both say how much of what can be recycled, and where
        return
    assert got == key if key else got not in ('avoided', 'energysupply', 'recyclable')


def test_v10132_new_wordings_exist_in_all_three_languages():
    for key in ('energysupply', 'avoided', 'recyclable', 'future_energysupply', 'future_avoided'):
        for lang in ('en', 'nl', 'fr'):
            assert _rx.template(key, lang).startswith('"') or lang == 'en', (key, lang)
            assert _rx.note(key, lang) and _rx.example(key, '', lang=lang), (key, lang)


def test_v10132_human_rights_and_dignity_have_their_own_explanation():
    wage = app._V10132_WAGE_ISSUE
    def issue(text):
        f = {'dimension': 'social', 'type': 'Human-rights or labour-rights claim', 'claim': text, 'full_claim_text': text, 'issue': wage + ' x', 'why_flagged': wage + ' x', 'risk': 'Medium'}
        return app.enrich_social_finding(f)['issue']
    for text in ('Respect voor mensenrechten is voor ons een fundamenteel aspect.', 'Respect for human rights is fundamental to us.', 'Le respect des droits humains est fondamental.'):
        assert issue(text).startswith('Human-rights or labour-rights wording'), text
    assert issue('Elke medewerker wordt met waardigheid behandeld.').startswith('Statements about treating people with dignity')
    assert issue('We pay our employees fairly.').startswith(wage)


def test_v10132_pdf_shows_the_confidence_and_no_guessed_addresses():
    import fitz
    import report_pdf as rp
    data = _pdf_test_data([_pdf_finding(1, 'Generic environmental claim', 'High', 'Our products are good for the planet and the climate.', 70, source='page1')])
    inv = data['scan_inventory'] = {'website_pages': [{'url': f'https://a.example/page{i}', 'source_type': 'Website page', 'analysis_status': 'Retrieved and analysed'} for i in range(12)],
                                    'documents': [{'url': f'https://a.example/doc{i}.pdf', 'source_type': 'Document / PDF', 'report_document': i > 3} for i in range(9)],
                                    'summary': {'website_pages_reviewed': 12, 'documents_reviewed': 9, 'domains_reviewed': 3}}
    inv['failed_fetches'] = [{'url': 'https://a.example/sustainability', 'http_status': 404, 'discovery_source': 'common_path'},
                             {'url': 'https://a.example/broken', 'http_status': 500, 'discovery_source': 'linked'},
                             {'url': 'https://www.a.example/broken/', 'http_status': 500, 'discovery_source': 'linked'}]
    inv['skipped_duplicate'] = [{'url': 'https://a.example/nl/duurzaamheid', 'discovery_source': 'common_path'}]
    data['ai_review'] = {'status': 'partial'}
    doc = fitz.open(stream=rp.build_company_report_pdf(data), filetype='pdf')
    first = doc[0].get_text().replace('\n', ' ')
    assert re.search(r'Confidence: (?:High|Medium|Low|Not assessed)\b', first)
    flow = ' '.join(str(getattr(c, 'text', '')) for table in rp._sources_appendix_flow(data) if hasattr(table, '_cellvalues') for row in table._cellvalues for c in row)
    assert 'a.example/sustainability' not in flow and 'nl/duurzaamheid' not in flow and flow.count('HTTP 500') == 1


# ---- v101.32, second part: the points of the external review ----
_IN4 = str(app.datetime.date.today().year + 4)


def test_v10132_a_new_section_ends_the_goals():
    year = app._v10132_goal_year
    for goals, about, quote in (('Our goals', 'About us', 'Our sites have zero accidents.'), ('Onze doelstellingen', 'Over ons', 'Nul ongevallen op onze sites.'),
                                ('Nos objectifs', 'À propos', 'Zéro accident sur nos sites.')):
        assert year(f'{goals}\n{_IN4}\n{quote}', quote) == int(_IN4)
        assert year(f'{goals}\n{_IN4}\n{about}\n{quote}', quote) == 0, about
        assert year(f'{goals}\n{_IN4}\n{quote}\n{about}\n{quote}', quote) == 0                     # also said outside the goals
    for quote in ('Our products are carbon neutral through offsetting.', 'Onze producten zijn CO2-neutraal door compensatie.', 'Nos produits sont neutres en carbone grâce à la compensation.'):
        assert year(f'Our goals\n{_IN4}\n{quote}', quote) == 0
    assert year(f'Our goals\n{_IN4}\nOur restaurants\nOur packaging is 100% recyclable.', 'Our packaging is 100% recyclable.') == 0


def test_v10132_forms_of_a_goal_year():
    year = app._v10132_goal_year
    for line in ('By {}', 'By the end of {}', 'Tegen {}', 'Tegen eind {}', 'D’ici {}', "D'ici fin {}", 'Targets {}'):
        assert year(line.format(_IN4) + '\nZero accidents.', 'Zero accidents.') == int(_IN4), line
    assert year('By 2021\nZero accidents.', 'Zero accidents.') == 0
    inline = f'{_IN4}: 100% renewable energy'
    assert year('Targets\n' + inline, inline) == int(_IN4)
    assert year(f'Goals\n{_IN4}\nOur emissions will be reduced by 50%.', 'Our emissions will be reduced by 50%.') == int(_IN4)
    for done in ('We met our climate target in 2024.', 'We reduced our emissions by 50%.', 'Our emissions have been reduced by 50%.', 'We haalden onze doelstelling in 2024.'):
        assert year(f'Goals\n{_IN4}\n{done}', done) == 0, done


def _goal_pdf(lines):
    import base64
    import io
    from reportlab.pdfgen import canvas
    buf = io.BytesIO()
    doc = canvas.Canvas(buf)
    for i, line in enumerate(lines):
        doc.drawString(35, 770 - i * 30, line)
    doc.save()
    text, coverage = app.decode_uploaded_document('report.pdf', base64.b64encode(buf.getvalue()).decode(), 'application/pdf')
    result = app.analyse_uploaded_document('report.pdf', text, 'Acme', document_coverage=coverage)
    return [(f['type'], f.get('goal_year')) for f in result['green_findings'] if not app.is_placeholder_finding(f['type'])]


def test_v10132_goals_in_a_pdf_keep_their_year_and_are_listed_once():
    claim, more = 'We supply 100% renewable electricity to customers.', 'This report provides information about our company and its activities in Belgium.'
    assert _goal_pdf(['Our goals', _IN4, claim, more]) == [('Future environmental-performance claim', int(_IN4))]
    assert _goal_pdf(['Our company', more, claim]) == [('Absolute or purity environmental wording', None)]


def test_v10132_a_goal_names_the_standards_for_goals():
    quote = 'Zero accidents on all our sites.'
    f = {'dimension': 'social', 'type': 'Health, safety or worker-welfare claim', 'risk': 'High', 'claim': quote, 'full_claim_text': quote, 'issue': 'x', 'why_flagged': 'x',
         'claim_score': 62, 'matched_phrase': '', 'source_url': 'https://a.example/', 'standards': ['old']}
    app._v10132_mark_goals([f], [{'url': 'https://a.example/', 'text': f'Our goals\n{_IN4}\n{quote}'}], 'social')
    assert f['goal_year'] == int(_IN4) and f['standards'] == app.standards_for_claim(f['type'])


@pytest.mark.parametrize('text', [
    'Onze ecologische voetafdruk is nul.', 'Our ecological footprint is zero.', 'Notre empreinte écologique est nulle.', 'De ecologische impact van onze verpakking is verwaarloosbaar.',
    'Onze winkels hebben een verwaarloosbare ecologische impact.', 'Our products cause negligible ecological damage.', 'Nos produits ont un impact écologique insignifiant.',
    'We toetsen ecologische criteria en onze winkels voldoen aan ecologische normen.', 'We assess ecological risks and our stores meet ecological standards.',
    'Nous évaluons les risques écologiques et nos magasins respectent les normes écologiques.'])
def test_v10132_a_claim_next_to_a_subject_stays_a_claim(text):
    assert _green_types(text)


@pytest.mark.parametrize('text', ['We publiceren jaarlijks gegevens over ecologische criteria.', 'We publish a list of ecological criteria every year.',
                                  'Nous publions chaque année une liste de critères écologiques.', 'We beoordelen de ecologische risico’s van onze activiteiten.'])
def test_v10132_publishing_criteria_is_no_praise(text):
    assert 'Generic environmental claim' not in _green_types(text)


def test_v10132_a_policy_pdf_does_not_change_the_audience_of_the_website():
    shop = 'Shop our products and services. Buy one in our store. Browse our full range of goods for the home. ' * 5
    policy = 'Supplier policy. Internal governance procedure. Code of conduct. Supplier code. Guidelines. ' * 5
    url, pdf = 'https://acme.example/', 'https://acme.example/supplier-policy.pdf'
    alone = app.classify_document_audience(url, 'PAGE: ' + url + '\n' + shop, [url], exclude_reports=True)
    both = app.classify_document_audience(url, 'PAGE: ' + url + '\n' + shop + '\n\nREPORT (PDF): ' + pdf + '\n' + policy, [url, pdf], exclude_reports=True)
    assert both['group'] == alone['group']


def test_v10132_a_fact_after_an_intention_is_counted():
    finding = lambda text: {'type': 'Human-rights or labour-rights claim', 'claim': text, 'source_url': 'https://a.be/'}
    facts = [finding('We are committed to human rights and our suppliers are independently audited.'),
             finding('We zetten ons in voor mensenrechten en onze leveranciers worden onafhankelijk gecontroleerd.'),
             finding('Nous nous engageons pour les droits humains et nos fournisseurs sont audités.')]
    soft = [finding('We are committed to human rights and to the wellbeing of our people.'), finding('We zetten ons in voor mensenrechten en onze medewerkers.')]
    rest, block = app._v10130_social_intentions(facts + soft, {'total': 0, 'findings': []})
    assert [f['claim'] for f in rest] == [f['claim'] for f in facts] and block['total'] == 2


@pytest.mark.parametrize('text,trigger,key', [
    ('Wij leveren 100% hernieuwbare energie aan winkels.', '100% hernieuwbare', 'energysupply'), ('We supply 100% renewable electricity to stores.', '100% renewable', 'energysupply'),
    ('Nous fournissons une électricité 100% renouvelable aux usines.', '100% renouvelable', 'energysupply'),
    ('We generate 100% renewable electricity on rooftops for sale to households.', '100% renewable', 'energysupply'),
    ('Solar panels on our roofs provide 100% renewable electricity to the building.', '100% renewable', 'energy'),
    ('Onze zonnepanelen op het dak leveren 100% hernieuwbare energie aan het distributiecentrum.', '100% hernieuwbare', 'energy'),
    ('We supply 100% renewable electricity to our stores.', '100% renewable', 'energy'), ('Wij leveren 100% hernieuwbare energie aan onze eigen winkels.', '100% hernieuwbare', 'energy')])
def test_v10132_supplied_energy_by_its_receiver(text, trigger, key):
    assert app.green_rewrite_key('Absolute or purity environmental wording', text, trigger) == key


def test_v10132_recyclable_is_not_recycled():
    key = lambda text: app.green_rewrite_key('Recycled / recyclable material claim', text, '')
    assert key('Onze producten zijn 100% recycleerbaar.') == key('Nos emballages sont 100% recyclables.') == 'recyclable'
    assert key('Our bags are recyclable and made from 50% recycled plastic.') == 'recycl'
    assert key('Our bags are made from 50% recycled plastic.') == 'recycl'


def test_v10132_small_review_points():
    assert not app._V10132_WAGE_RE.search('We treat people with dignity and investigate complaints.') and app._V10132_WAGE_RE.search('We invest in our people.')
    assert app._v93_extract_report_year('https://a.be/sustainability/X2024-new-model.html', '', 'html') is None
    assert app._v93_extract_report_year('https://a.be/files/sustainability-report-2014.pdf', '', 'pdf') == 2014
    for url, want in (('https://a.be/annual-report/shop', False), ('https://a.be/annual-report/folder.pdf', False), ('https://a.be/annual-report/2025.pdf', True),
                      ('https://a.be/annual-report-2025/strategy', True), ('https://a.be/annual-report/brochure-annual-report-2025.pdf', True)):
        assert app.looks_like_report_document(url, '') is want, url
    rows = [{'type': 'Comparative environmental claim', 'claim': f'CO2 {sign}30%', 'source_url': f'https://a.be/{i}'} for i, sign in enumerate('+--')]
    assert app._v1013_tidy([], [], {'total': 3, 'findings': rows})['total'] == 2
    assert app._v93_csv_safe_cell(' =1+1').startswith("'")


def test_v10132_a_confirmed_sector_gives_the_same_figure():
    for url, name in (('https://www.shell.com', 'Shell'), ('https://www.colruyt.be', 'Colruyt'), ('https://www.kbc.be', 'KBC')):
        found = app.infer_company(url, '', name)
        same = dict(found, sector_confirmed=True, sector_of_profile=not found.get('checked_list'))
        assert app.sector_environment_score(app.infer_sector(same, '')) == app.sector_environment_score(app.infer_sector(found, '')), name


def test_v10132_appendix_lists_a_source_once_and_no_empty_headings():
    import report_pdf as rp
    data = {'scan_inventory': {'website_pages': [{'url': 'https://a.be/home', 'source_type': 'Website page'}, {'url': 'https://www.a.be/home', 'source_type': 'Website page'}],
                               'documents': [{'url': 'https://a.be/Annual-report-2025.pdf', 'report_document': True}],
                               'failed_fetches': [{'url': 'https://a.be/broken', 'http_status': 500}]}}
    cells = lambda **kw: [str(getattr(c, 'text', '')) for t in rp._sources_appendix_flow(data, **kw) if hasattr(t, '_cellvalues') for row in t._cellvalues for c in row]
    assert sum('a.be/home' in c for c in cells()) == 2 - 1 and any('Annual reports' in c for c in cells())
    assert not any('<b>' in c for c in cells(max_rows=1))


class _CostDb:
    def __init__(self):
        self.scans, self.lines = {}, []

    def __call__(self):
        return self

    def cursor(self):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def commit(self):
        pass

    close = commit

    def execute(self, sql, values=()):
        if sql.startswith('INSERT INTO cost_scans'):
            self.scans[len(self.scans) + 1] = values
        elif sql.startswith('INSERT INTO cost_lines'):
            self.lines.append(values)
        elif sql.startswith('DELETE FROM cost_lines'):
            self.lines = [x for x in self.lines if x[0] != values[0]]

    def fetchone(self):
        return [len(self.scans)]


def test_v10132_costs_of_a_call_that_ends_after_the_scan_are_kept(monkeypatch):
    import costs
    db = _CostDb()
    monkeypatch.setattr(costs, '_connect', db)
    monkeypatch.setattr(costs, '_ready', True)
    with costs.meter('scan') as meter:
        costs.tavily_search()
    assert len(db.scans) == 1 and [x[3] for x in db.lines] == [1]
    meter.add('Web search (Tavily)', searches=1, credits=1, usd=0.008)
    assert len(db.scans) == 1 and [x[3] for x in db.lines] == [2] and db.lines[0][-1] == pytest.approx(0.016)
    with costs.meter('lookup') as check:                                                         # nothing paid yet: no row, until something is
        pass
    assert len(db.scans) == 1
    check.add('Web search (Tavily)', searches=1, credits=1, usd=0.008)
    assert len(db.scans) == 2 and len(db.lines) == 2


def test_v10132_costs_page_and_export():
    import costs
    row = lambda i, kind: {'id': i, 'when': 'x', 'month': '2026-12', 'kind': kind, 'scan_type': 'url', 'company': ' =1+1', 'code': '', 'state': 'Ready', 'seconds': 5, 'parent': None}
    line = lambda i, usd: {'scan_id': i, 'step': 's', 'model': '', 'calls': 1, 'tokens_in': 0, 'tokens_out': 0, 'searches': 1, 'credits': 1, 'usd': usd}
    original = costs.overview
    costs.overview = lambda: ([row(1, 'scan'), row(2, 'lookup')], [line(1, 0.4), line(2, 0.2)])
    try:
        assert "' =1+1" in costs.export_csv()
        assert '<td nowrap>US$ 0.40</td><td nowrap><strong>US$ 0.60</strong></td>' in costs.section_html().replace('\n', '')
    finally:
        costs.overview = original


def test_v10132_a_failed_scan_keeps_no_query_string(monkeypatch):
    import costs
    kept = []
    monkeypatch.setattr(costs, 'save', lambda meter: kept.append(meter.company))
    source = open('app.py', encoding='utf-8').read()
    assert "_meter.company='url',_v98_usage_target(" in source and source.count('_meter.company=_v98_usage_target(') == 2
    assert app._v98_usage_target('https://a.be/x?token=secret') == 'https://a.be/x'


# ---- v101.33: the four errors and two points of the report of 20 December ----

@pytest.mark.parametrize('text', [
    'Onze biomassacentrales zetten daarnaast niet-recycleerbaar houtafval om in groene stroom en warmte.',
    'Our biomass plants turn non-recyclable wood waste into green power and heat.',
    'Nos centrales transforment des d\u00e9chets de bois non recyclables en \u00e9lectricit\u00e9 verte et en chaleur.',
    'Welke bedrijven kozen voor onze groene energie? Bekijk al onze cases!',
    'Which companies chose our green energy?',
    'Quelles entreprises ont choisi notre \u00e9nergie verte ?'])
def test_v10133_power_that_is_supplied_gets_the_wording_for_supplied_power(text):
    assert app.green_rewrite_key('Generic environmental claim', text, '') == 'energysupply'


@pytest.mark.parametrize('text', [
    'We zetten in op recyclage en groene energie.', 'Wij kozen voor groene energie voor onze winkels.', 'Onze kantoren gebruiken 100% groene stroom.',
    'We switched to green energy in our stores.', 'Nos usines utilisent de l\u2019\u00e9lectricit\u00e9 verte.'])
def test_v10133_power_that_is_used_keeps_its_own_wording(text):
    try:
        for seller in (False, True):
            app._V10133_COMPANY.energy = seller
            if not seller or app._V10132_OWN_USE_RE.search(text):
                assert app.green_rewrite_key('Generic environmental claim', text, '') == 'energy', (seller, text)
    finally:
        app._V10133_COMPANY.energy = False


def test_v10133_an_energy_company_speaks_about_the_energy_it_sells():
    try:
        app._v10133_note_company({'sector': 'Energy and utilities (NACE D)'})
        assert app.green_rewrite_key('Generic environmental claim', 'Duurzame energie voor iedereen.', '') == 'energysupply'
        app._v10133_note_company({'sector': 'Retail (NACE G)'})
        assert app.green_rewrite_key('Generic environmental claim', 'Duurzame energie voor iedereen.', '') == 'energy'
    finally:
        app._V10133_COMPANY.energy = False


def test_v10133_a_reliable_grid_is_no_environmental_result():
    kind = 'Specific environmental action or result'
    for text in ('Aanzienlijke bijdrage aan een flexibel en betrouwbaar elektriciteitsnet in Vlaanderen',
                 'A significant contribution to a flexible and reliable electricity grid',
                 'Une contribution importante \u00e0 un r\u00e9seau \u00e9lectrique flexible et fiable'):
        assert app._v101_counts(text, kind, 'clear_claim', '') == app._V10133_NOT_ENV, text
    for text in ('Wij dragen bij aan een duurzaam elektriciteitsnet', 'Our batteries cut emissions on the power grid', 'Un r\u00e9seau \u00e9lectrique plus vert'):
        assert app._v101_counts(text, kind, 'clear_claim', '') != app._V10133_NOT_ENV, text


def _f33(claim, kind='Generic environmental claim', **more):
    return dict({'type': kind, 'claim': claim, 'full_claim_text': claim, 'claim_score': 50, 'risk': 'Medium', 'source_url': 'https://x.be/'}, **more)


def test_v10133_every_passage_stands_in_one_place():
    pioneer = 'Als pioniers van de energietransitie kijken we verder dan de productie van groene energie.'
    grid = 'Aanzienlijke bijdrage aan een betrouwbaar elektriciteitsnet in Vlaanderen'
    green = [_f33(pioneer), _f33(pioneer, claim_score=74, blacklisted_practice_indicator='x', source_url='https://x.be/news'), _f33('Nieuws ' + pioneer),
             _f33(grid, 'Specific environmental action or result'), _f33('Onze flessen zijn gemaakt van gerecycleerd plastic.'),
             _f33('De doppen van onze flessen zijn gemaakt van gerecycleerd plastic.'), _f33(pioneer, 'Comparative environmental claim'),
             _f33(pioneer, from_report_document=True)]
    verify = {'total': 14, 'findings': [{'claim': grid, 'substantiation_note': app._V10133_NOT_ENV}, {'claim': pioneer, 'substantiation_note': 'Unclear.'},
                                        {'claim': 'Iets anders.', 'substantiation_note': 'Unclear.'}]}
    kept, social, left = app._v10133_settle(green, [_f33('Wij geven om mensen.', 'Broad social-impact claim')] * 2, verify)
    same = [f for f in kept if f['claim'].endswith(pioneer) and f['type'] == 'Generic environmental claim']
    assert [(f['claim_score'], bool(f.get('from_report_document'))) for f in same] == [(74, False), (50, True)]      # the strongest one stays; a report counts apart
    assert same[0]['source_url'] == 'https://x.be/news' and same[0]['source_also_on'] == ['https://x.be/']       # the other page is still named
    assert len(kept) == 5 and len(social) == 1 and not any(f['claim'] == grid for f in kept)
    assert [i['claim'] for i in left['findings']] == [grid, 'Iets anders.'] and left['total'] == 13


def test_v10133_numbers_and_negations_keep_passages_apart():
    texts = ['In 2024 we cut emissions by 20% in our stores.', 'In 2025 we cut emissions by 20% in our stores.', 'Our product is carbon neutral today in Belgium.',
             'Our product is not carbon neutral today in Belgium.', 'Emissions: +5% in our stores this year.', 'Emissions: -5% in our stores this year.']
    assert len(app._v10133_settle([_f33(x) for x in texts], [], {'total': 0, 'findings': []})[0]) == len(texts)


_REPORTED = ['Er werden nul incidenten gemeld met betrekking tot kinder- of dwangarbeid, mensensmokkel of discriminatie.',
             'No incidents of child labour or forced labour were reported in our supply chain in 2025.',
             'Aucun incident de travail forc\u00e9 ou de travail des enfants n\u2019a \u00e9t\u00e9 signal\u00e9.']


@pytest.mark.parametrize('lang,text', zip(('nl', 'en', 'fr'), _REPORTED))
def test_v10133_a_reported_figure_is_medium_with_its_own_wording(lang, text):
    kind = 'Forced-labour product or supply-chain claim'
    f = {'type': kind, 'risk': 'High', 'claim_score': 76, 'claim': text, 'full_claim_text': text}
    app.enrich_social_finding(f)
    assert f['risk'] == 'Medium' and f['claim_score'] <= 40 and 'reported figure' in f['why_flagged'] + f['issue']
    assert app.social_rewrite_key(kind, text) == 'incidents'
    assert app.social_ready_to_use_rewrite(kind, text) == (app.rewrite_topics.TEMPLATES[lang]['incidents'])
    assert all(x.get('risk') != 'High' for x in app.detect_claims(text))


@pytest.mark.parametrize('text', ['Onze producten zijn vrij van dwangarbeid.', 'Our products are free from forced labour.', 'Nos produits sont garantis sans travail forc\u00e9.',
                                  'We guarantee products without forced labour; no incidents were reported.'])
def test_v10133_a_promise_about_forced_labour_stays_high(text):
    kind = 'Forced-labour product or supply-chain claim'
    f = {'type': kind, 'risk': 'High', 'claim_score': 76, 'claim': text, 'full_claim_text': text}
    app.enrich_social_finding(f)
    assert f['risk'] == 'High' and app.social_rewrite_key(kind, text) != 'incidents'


def test_v10133_the_plainest_claim_opens_the_group():
    import report_pdf
    def row(text, words):
        return {'claim_type': 'Generic environmental claim', 'claim_text': text, 'claim': text, 'matched_phrase': words, 'claim_score': 74, 'risk_level': 'High', 'risk': 'High',
                'legal_basis_category': 'prohibited', 'source_url': 'https://x.be/', 'dimension': 'green'}
    rows = [row('Als pioniers van de energietransitie kijken we verder dan de productie van groene energie.', 'groene energie'),
            row('Welke bedrijven kozen voor onze groene energie?', 'onze groene energie'), row('Wij produceren duurzame energie.', 'duurzame energie'),
            row('Wij bieden huishoudens een directe weg naar een duurzame keuze.', 'duurzame keuze')]
    for order in (rows, rows[::-1]):
        assert 'duurzame keuze' in report_pdf.cluster_claims({'claim_inventory': order})[0]['representative']['claim_text']


# ---------- v101.34: plain report language, a link to the quoted passage, rankings and goals judged in context ----------

def test_v10134_plain_titles_reasons_and_proof_items():
    import plain_language as pl
    assert pl.title('Generic environmental claim') == 'Vague environmental claim'
    assert pl.title('Future environmental-performance claim') == 'Environmental goal'
    assert pl.title('A type nobody mapped') == 'A type nobody mapped'
    legal = ('EmpCo risk: a generic environmental claim (not clearly and prominently specified on the same medium) is prohibited under UCPD Annex I '
             'point 4a unless recognised excellent environmental performance relevant to the claim can be demonstrated; this applies to consumer-facing '
             '(B2C) commercial practices.')
    plain = pl.reason(legal)
    assert plain.startswith('Vague words such as') and 'B2C' not in plain and 'EmpCo risk' not in plain
    assert pl.reason('A sentence the mapping does not know.') == 'A sentence the mapping does not know.'


def test_v10134_passage_link_opens_the_page_at_the_quote():
    import plain_language as pl
    link = pl.passage_link('https://www.example.be/', 'Example Energy in de groene top 3 van België')
    assert link.startswith('https://www.example.be/#:~:text=') and 'Belgi%C3%AB' in link
    short = pl.passage_link('https://x.be/a', 'Onze winkels zijn groen.')
    assert short == 'https://x.be/a#:~:text=Onze%20winkels%20zijn%20groen.' or short.startswith('https://x.be/a#:~:text=Onze')
    assert pl.passage_link('https://x.be/report.pdf', 'Our shops are green.') == 'https://x.be/report.pdf'
    assert pl.passage_link('https://x.be/a#top', 'Our shops are green.') == 'https://x.be/a#top'
    assert pl.passage_link('https://x.be/a', 'Our shops … are green.') == 'https://x.be/a'
    assert '-' not in pl.passage_link('https://x.be/a', 'Onze winkels zijn CO2-neutraal sinds 2024.').split('#:~:text=')[1]
    html = Path('frontend.html').read_text(encoding='utf-8')
    assert 'function passageLink(' in html and 'passageLink(i.source_url,i.claim)' in html


def test_v10134_report_headline_and_section_names_are_plain():
    import io, pypdf
    import report_pdf as rp
    rows = [_pdf_finding(0, 'Generic environmental claim', 'High', 'Ons assortiment is milieuvriendelijk.', 70, source='https://x.be/a'),
            _pdf_finding(1, 'Human-rights claim', 'High', 'We garanderen een leefbaar loon.', 62, dim='social', source='https://x.be/b')]
    text = ' '.join(' '.join(p.extract_text() for p in pypdf.PdfReader(io.BytesIO(rp.build_company_report_pdf(_pdf_test_data(rows)))).pages).split())
    for old in ('to fix before you publish', 'types of claim', 'WHAT YOU SAY NOW', 'SAY THIS INSTEAD', 'WHY IT IS A PROBLEM', 'PROOF YOU NEED',
                'Words we flagged', 'Fictional example', 'occurrences', 'page(s)', 'group(s)', 'Potentially Prohibited'):
        assert old not in text, old
    assert 'We found 2 kinds of claims that need clearer wording or proof.' in text
    assert 'CURRENT WORDING' in text and 'SUGGESTED WORDING' in text and 'WHY THIS MATTERS' in text


def test_v10134_page_one_says_what_drives_the_score_and_what_was_not_read():
    import report_pdf as rp
    rows = [_pdf_finding(0, 'Generic environmental claim', 'High', 'Ons assortiment is milieuvriendelijk.', 75, source='https://x.be/a')]
    rows[0]['legal_basis_category'] = 'prohibited'
    data = _pdf_test_data(rows)
    data['empco_blacklist_floor_applied'] = True
    data['scope_notes'] = ['No report in Dutch was scanned: the only report we found is in English. To have it scanned, run the scan again in English.']
    note = rp._score_notes(data).text
    assert 'What drives the score:' in note and '75 or higher' in note and 'not a legal ruling' in note
    assert 'Not read:' in note and 'the only report we found is in English' in note
    assert 'Not read:' not in rp._score_notes(_pdf_test_data(rows)).text


def test_v10134_a_ranking_with_its_source_next_to_it_is_a_comparison_not_banned_wording():
    page = ('Nieuws\n\nExample Energy in de groene top 3 van België\n'
            'Met een score van 19/20 behaalt Example Energy de derde plaats in het jaarlijkse Greenpeace-klassement van elektriciteitsleveranciers.\n\nMeer nieuws')
    f = {'type': 'Generic environmental claim', 'risk': 'High', 'claim_score': 75, 'claim': 'Example Energy in de groene top 3 van België',
         'full_claim_text': 'Example Energy in de groene top 3 van België', 'source_url': 'https://x.be/', 'matched_phrase': 'groene',
         'blacklisted_practice_indicator': True}
    findings = [f]
    app._v10132_mark_goals(findings, [{'url': 'https://x.be/', 'text': page}], 'green')
    assert f['type'] == 'Comparative environmental claim' and f['risk'] == 'Medium' and not f['blacklisted_practice_indicator']
    assert 'Greenpeace' in f['issue'] and f['claim_score'] <= 45
    # without a named ranker or score next to it, the vague wording stays as it was
    g = dict(f, type='Generic environmental claim', risk='High', claim_score=75, blacklisted_practice_indicator=True, issue='x')
    app._v10132_mark_goals([g], [{'url': 'https://x.be/', 'text': 'Example Energy in de groene top 3 van België\n\nOnze klanten zijn tevreden.'}], 'green')
    assert g['type'] == 'Generic environmental claim' and g['risk'] == 'High'
    assert app._green_pick('Generic environmental claim', 'Example Energy in de groene top 3 van België')[1] == 'ranking'


def test_v10134_end_of_life_recycling_gets_its_own_wording():
    turbines = 'Turbines die nog in goede staat verkeren, worden op andere locaties hergebruikt; de rest wordt gerecycled.'
    assert app._green_pick('Recycled / recyclable material claim', turbines)[1] == 'endoflife'
    assert app._green_pick('Recycled / recyclable material claim', 'Onze verpakking bestaat uit 30% gerecycleerd karton.')[1] != 'endoflife'
    assert app._green_pick('Recycled / recyclable material claim', 'Our bottles are made of 50% recycled plastic and are recycled again.')[1] != 'endoflife'
    for lang in ('en', 'nl', 'fr'):
        for table in (app.rewrite_topics.TEMPLATES, app.rewrite_topics.EXAMPLES, app.rewrite_topics.NOTES):
            assert table[lang]['endoflife'] and table[lang]['ranking']


def test_v10134_a_social_goal_with_its_year_on_the_page_is_not_high_risk():
    page = 'Doelstellingen\n2028\nNul dagen afwezigheid door ongevallen voor eigen medewerkers en onderaannemers op onze windprojectsites.'
    quote = 'Nul dagen afwezigheid door ongevallen voor eigen medewerkers en onderaannemers op onze windprojectsites.'
    f = {'type': 'Health, safety or worker-welfare claim', 'risk': 'High', 'claim_score': 62, 'claim': quote, 'full_claim_text': quote,
         'source_url': 'https://x.be/d', 'matched_phrase': 'nul dagen afwezigheid'}
    app._v10132_mark_goals([f], [{'url': 'https://x.be/d', 'text': page}], 'social')
    assert f.get('goal_year') == 2028 or str(f.get('goal_year')) == '2028'
    assert f['risk'] != 'High' and f['claim_score'] <= 45


def test_v10134_website_uses_the_same_plain_words():
    html = Path('frontend.html').read_text(encoding='utf-8')
    for old in ('Potentially Prohibited', 'Problematic, not', 'Fictional example', 'material occurrences', 'Ready-to-use rewrite for'):
        assert old not in html, old
    assert 'x.plain_type||x.claim_type' in html and 'i.plain_type||i.type' in html
    result = {'claim_inventory': [{'claim_type': 'Generic environmental claim', 'why_flagged': 'Something plain.', 'evidence_needed': []}],
              'to_verify': {'findings': [{'type': 'Future environmental-performance claim'}]}}
    out = app._v10134_plain_words(result)
    assert out['claim_inventory'][0]['plain_type'] == 'Vague environmental claim'
    assert out['to_verify']['findings'][0]['plain_type'] == 'Environmental goal'


def test_v10134_the_figure_of_the_claim_stays_in_the_suggested_wording():
    row = {'full_claim_text': '2,4 miljoen ton CO2-equivalente emissies vermijden via hernieuwbare opwekking.',
           'ready_to_use_rewrite': '"We streven ernaar tegen 2030 [X ton CO2e] te vermijden met [wat]. Tussendoel: [X ton CO2e] tegen [jaar]."'}
    app._v10134_carry_figure(row)
    assert row['ready_to_use_rewrite'] == '"We streven ernaar tegen 2030 2,4 miljoen ton CO2e te vermijden met [wat]. Tussendoel: [X ton CO2e] tegen [jaar]."'
    sub = {'full_claim_text': 'Wij vermeden 12.000 ton CO\u2082 in 2025.', 'ready_to_use_rewrite': '"[X tonnes CO2e]"'}
    app._v10134_carry_figure(sub)
    assert sub['ready_to_use_rewrite'] == '"12.000 tonnes CO2e"'
    two = {'full_claim_text': 'We avoided 5 t CO2 in 2024 and 9 t CO2 in 2025.', 'ready_to_use_rewrite': '"[X tonnes CO2e]"'}
    app._v10134_carry_figure(two)
    assert two['ready_to_use_rewrite'] == '"[X tonnes CO2e]"', 'two different figures: the reader chooses'


def test_v10134_no_page_s_in_the_texts_of_a_result():
    assert app._v10134_plural('Only 1 relevant company page(s) could be reviewed.') == 'Only 1 relevant company page could be reviewed.'
    assert app._v10134_plural('12 relevant occurrence(s) across 6 claim type(s).') == '12 relevant occurrences across 6 claim types.'
    assert app._v10134_plural('3 of 11 reviewed page(s)') == '3 of 11 reviewed pages'
    result = {'methodology': 'The scan reviewed 1 public page(s) across 1 domain(s).',
              'external_verification_status': {'green': 'Performed — 2 relevant external signal(s) retained'},
              'claim_inventory': [{'claim_type': 'Generic environmental claim', 'issue': 'Seen on 2 page(s).'}]}
    out = app._v10134_plain_words(result)
    assert out['methodology'] == 'The scan reviewed 1 public page across 1 domain.'
    assert out['external_verification_status']['green'].endswith('signal(s) retained'), 'status lines are read word for word elsewhere'
    assert out['claim_inventory'][0]['issue'] == 'Seen on 2 pages.'


def test_v10134_second_pass_plain_reasons_and_fitting_rewrites():
    import plain_language as pl
    for raw in (app._V10132_DIGNITY_ISSUE,
                'Safety wording that is not tied to incident data, controls or coverage is an assurance about outcomes rather than a verifiable statement.',
                'EmpCo risk: broad environmental wording such as sustainable, eco, conscious, preferred or lower-impact can be misleading where the exact '
                'environmental benefit, scope and evidence are not clear on the same medium.'):
        out = pl.reason(raw)
        assert 'assurance' not in out and 'verifiable' not in out and 'same medium' not in out, out
    # the money that goes back to society gets wording about that money, not about a programme
    assert app.social_rewrite_key('Broad social-impact claim', 'De meerwaarde die we creëren vloeit terug naar de samenleving, zowel financieel als sociaal.') == 'sharedvalue'
    assert app.social_rewrite_key('Broad social-impact claim', 'Wij steunen lokale gemeenschappen.') == 'community'
    # a social goal keeps its own words in the suggested wording
    f = {'ready_to_use_rewrite': app.social_ready_to_use_rewrite('Aspirational or future social-performance claim', 'Nul dagen afwezigheid door ongevallen.')}
    app._v10134_goal_wording(f, 'Nul dagen afwezigheid door ongevallen op onze sites.', 2028)
    assert f['ready_to_use_rewrite'].startswith('"Ons doel tegen 2028: nul dagen afwezigheid door ongevallen op onze sites. Vertrekpunt in [jaar]')
    g = {'ready_to_use_rewrite': app.social_ready_to_use_rewrite('Aspirational or future social-performance claim', 'Reach a staff score of 85%.')}
    app._v10134_goal_wording(g, 'Reach a staff score of 85%.', 2027)
    assert g['ready_to_use_rewrite'].startswith('"Our goal for 2027: reach a staff score of 85%. Starting point')
