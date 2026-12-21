"""Generates methodology.pdf: the short document that explains how the scan works.

v101.3: same look as the company report (fonts, colours and building blocks come from report_pdf.py). Written to be read
quickly by someone who is neither a lawyer nor a technician: four pages, pictures before text, no internal settings.
Everything stated here must match what app.py does; test_v68_pytest.py checks the facts that drift most easily.
methodology.pdf is served as a static file: run `python methodology_pdf.py` after every change and commit the result.
"""
import io

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Flowable, PageBreak, Paragraph, SimpleDocTemplate, Spacer

import report_pdf as rp
from report_pdf import (ACCENT, AMBER, AMBER_SOFT, DISPLAY_BOLD, DISPLAY_REGULAR, FIX, GREEN, INK, LINE, PANEL, RED, RS, R_W, SOFT,
                        WHITE, _box, _Chip, _FRAME_PAD, page_heading, section_title)

# A plain date, not the app's release tag: this file changes only when the explanation itself changes.
LAST_UPDATED = '6 December 2026'

PAGE_W, PAGE_H = A4
MARGIN_X, MARGIN_TOP, MARGIN_BOTTOM = rp.R_MARGIN_X, rp.R_MARGIN_TOP, rp.R_MARGIN_BOTTOM
VERY_HIGH = colors.HexColor('#A8221A')


# larger than in the report: there is little text, so it can be read comfortably
SIZES = {'body': (11.4, 16.6), 'small': (10.2, 15), 'td': (10, 14.2), 'td_ink': (10, 14.2), 'tiny': (9, 12.4), 'item': (11.4, 15),
         'quote_s': (10.4, 15), 'label': (9, 12)}
STYLES = dict(RS, **{name: ParagraphStyle('m_' + name, parent=RS[name], fontSize=size, leading=leading) for name, (size, leading) in SIZES.items()})


def p(markup, style='small'):
    return Paragraph(markup, STYLES[style])


def gap(height=3):
    return Spacer(1, height * mm)


def tiles(items, columns, background=PANEL, space=5):
    """Equal tiles in rows: (edge colour, [flowables]). The tile of each cell is as high as its row."""
    width = R_W / columns
    flow = []
    for start in range(0, len(items), columns):
        row = items[start:start + columns]
        cells = [content for _, content in row] + [''] * (columns - len(row))
        commands = []
        for index, (color, _) in enumerate(row):
            commands += [('BACKGROUND', (index, 0), (index, 0), background), ('LINEABOVE', (index, 0), (index, 0), 3.2, color)]
        commands += [('LINEAFTER', (index, 0), (index, 0), space, WHITE) for index in range(columns - 1)]
        flow.append(_box([cells], [width] * columns, *commands, pad=(9, 11, 8, 10)))
        if start + columns < len(items):
            flow.append(Spacer(1, space))
    return flow


def lines(rows, shares):
    """A quiet two-column list: a bold term and one line about it, separated by thin rules."""
    data = [[p(f'<font name="{DISPLAY_BOLD}">{term}</font>', 'td_ink'), p(text, 'td')] for term, text in rows]
    return _box(data, [R_W * share for share in shares], ('LINEBELOW', (0, 0), (-1, -1), 0.6, LINE),
                ('LINEABOVE', (0, 0), (-1, 0), 0.6, LINE), pad=(2, 7, 4, 5))


def bullets(items):
    rows = [[p('<font color="#2457E6">•</font>'), p(item)] for item in items]
    return _box(rows, [4 * mm, None], pad=(0, 2, 1, 2))


def note(title, text, color=ACCENT, background=PANEL):
    return _box([[[p(title, 'label'), gap(1), p(text)]]], [R_W], ('BACKGROUND', (0, 0), (-1, -1), background),
                ('LINEBEFORE', (0, 0), (0, -1), 3.2, color), pad=(11, 11, 7, 9))


class _Cover(Flowable):
    """The title band of page 1, as in the company report."""

    def __init__(self):
        Flowable.__init__(self)
        self.width, self.height = R_W, 40 * mm

    def wrap(self, availWidth, availHeight):
        return (self.width, self.height)

    def draw(self):
        c = self.canv
        c.saveState()
        top = self.height + MARGIN_TOP + _FRAME_PAD
        c.setFillColor(INK)
        c.rect(-MARGIN_X, 0, PAGE_W, top, stroke=0, fill=1)
        c.setFillColor(ACCENT)
        c.rect(-MARGIN_X, 0, PAGE_W, 1.4 * mm, stroke=0, fill=1)
        c.setFillColor(colors.HexColor('#9DB4FF'))
        c.setFont(DISPLAY_BOLD, 8.6)
        c.drawString(0, top - 11 * mm, 'DURABLY SUSTAINABILITY CLAIMS RISK SCAN')
        c.setFillColor(colors.HexColor('#C9D2EE'))
        c.setStrokeColor(colors.HexColor('#C9D2EE'))
        rp.draw_collaboration_right(c, self.width, top - 11 * mm, DISPLAY_REGULAR, 8.2, relative=1)
        c.setFillColor(WHITE)
        c.setFont(DISPLAY_BOLD, 34)
        c.drawString(0, top - 29 * mm, 'Methodology')
        c.setFillColor(colors.HexColor('#E4E9FA'))
        c.setFont(DISPLAY_REGULAR, 10.5)
        c.drawString(0, 16 * mm, 'What we read, what we flag and what the scores mean')
        c.setFillColor(colors.HexColor('#B7C2E6'))
        c.setFont(DISPLAY_REGULAR, 8.6)
        c.drawString(0, 9 * mm, f'Last updated {LAST_UPDATED}')
        c.restoreState()


class _Bar(Flowable):
    """A share of 100% as a rounded horizontal bar."""

    def __init__(self, share, width):
        Flowable.__init__(self)
        self.share, self.width, self.height = share, width, 4.2 * mm

    def wrap(self, availWidth, availHeight):
        return (self.width, self.height)

    def draw(self):
        c = self.canv
        c.saveState()
        c.setFillColor(LINE)
        c.roundRect(0, 0, self.width, self.height, 2.1 * mm, stroke=0, fill=1)
        c.setFillColor(ACCENT)
        c.roundRect(0, 0, max(self.height, self.width * self.share), self.height, 2.1 * mm, stroke=0, fill=1)
        c.restoreState()


def step_strip():
    steps = (('Confirm', 'You check that we found the right company.'),
             ('Read', 'We read its website or your document.'),
             ('Find', 'We pick out the sustainability claims.'),
             ('Weigh', 'We rate the wording and the proof.'),
             ('Report', 'You get scores, reasons and better wording.'))
    width = R_W / len(steps)
    cells = [[_Chip(str(number), ACCENT, 8.4 * mm), gap(2), p(title, 'item'), p(text, 'tiny')] for number, (title, text) in enumerate(steps, 1)]
    commands = [('BACKGROUND', (0, 0), (-1, -1), PANEL)] + [('LINEAFTER', (i, 0), (i, 0), 4, WHITE) for i in range(len(steps) - 1)]
    return _box([cells], [width] * len(steps), *commands, pad=(8, 8, 9, 10))


def band_row():
    bands = (('0 – 24', 'Low', GREEN, 'Little or nothing to change.'),
             ('25 – 49', 'Medium', AMBER, 'Some points to review.'),
             ('50 – 74', 'High', RED, 'Review these first.'),
             ('75 – 100', 'Very high', VERY_HIGH, 'Act before publishing again.'))
    return tiles([(color, [p(f'<font color="{rp._hex(color)}">{span}</font>', 'lead'), p(label, 'item'), p(text, 'tiny')])
                  for span, label, color, text in bands], 4, space=4)


def claim_tiles():
    kinds = ((FIX, 'Generic green words', '“eco-friendly”, “sustainable product”', 'Too vague, unless explained right there or backed by recognised excellent performance.'),
             (FIX, 'Climate and offsetting', '“carbon neutral”, “climate neutral”', 'High risk when it rests on offsetting.'),
             (FIX, 'Labels and logos', '“our Eco Promise label”', 'A label needs a certification scheme or a public authority behind it.'),
             (FIX, 'Future goals', '“plastic-free packaging by 2028”', 'Needs a realistic plan that is independently checked.'),
             (ACCENT, 'Supply chain', '“responsibly sourced”, “audited suppliers”', 'Show what is covered and how it is checked.'),
             (ACCENT, 'Forced labour', '“free from forced labour”', 'A very strong promise that needs very strong proof.'),
             (ACCENT, 'Social ambitions', '“we are working towards living wages”', 'Empty without a starting point, a date or a result.'),
             (ACCENT, 'Assurances', '“safety is our top priority”', 'Flagged when the page gives no proof.'))
    return tiles([(color, [p(title, 'item'), p(example, 'quote_s'), gap(1), p(why, 'tiny')]) for color, title, example, why in kinds], 2)


# --- the four pages ----------------------------------------------------------------------------------------------------------

def page_overview():
    return [_Cover(), gap(8),
            p('A quick first check of your sustainability claims, before someone else checks them.', 'lead'), gap(3),
            p('The scan reads what a company says in public about the environment and people. It shows which wording could cause '
              'trouble, why, and how to say it better.', 'body'), gap(5),
            section_title('From website to report'), step_strip(), gap(5),
            section_title('Three scores'),
            p('<b>Green</b>, <b>Social</b> and <b>Global</b> (overall). They measure the <b>risk of a claim</b>, not how sustainable a '
              'company is: the higher the score, the more there is to review.'),
            gap(3), *band_row(), gap(6),
            note('GOOD TO KNOW', 'This is a first screening, not legal advice, a certification or an audit. Have a person check the '
                 'results before you act on them or share them.', AMBER, AMBER_SOFT)]


def page_read_and_flag():
    flow = page_heading('Reading', 'What we read')
    flow += tiles([
        (ACCENT, [p('Your website', 'item'), p('First you see the company we found and are asked to confirm it. We focus on pages for consumers and the '
                                               'sustainability report: home page, up to 10 further pages, linked PDFs and, with an external search, up to '
                                               '8 more company sources. A large site is sampled. Other countries are left out.')]),
        (ACCENT, [p('Your document', 'item'), p('Upload a report or text of up to about 400 pages. It is read and then discarded: its content and '
                                                'file name are not saved, and it is not sent to an AI model or a search engine.')])], 2)
    flow += [gap(2.5),
             p('We assess <b>Dutch, French and English</b>: all three in one report, or only the language you choose, to check one language '
               'at a time. On websites, an AI model (Claude, by Anthropic) can read along to catch wording that fixed rules miss. Images and '
               'pages behind a log-in are not read.'),
             gap(4), section_title('What we flag'),
             p('<font color="#08703F"><b>Green claims</b></font> and <font color="#2457E6"><b>social claims</b></font>: wording that presents '
               'the company, its products or its supply chain as good or responsible.'), gap(2.5)]
    flow += claim_tiles()
    flow += [gap(4), note('WHAT WE LEAVE OUT', 'Menus and headings, general information, advice to consumers, job adverts and legal or privacy '
                          'text. Proof on the same page that really concerns the claim is taken into account. A claim that is repeated or '
                          'translated counts once.')]
    return flow


def page_labels_and_scores():
    flow = page_heading('Rating', 'Labels and scores')
    flow += tiles([
        (RED, [p('Potentially prohibited', 'item'), gap(1), p('Looks like a practice on the EU list of practices that are always unfair '
                                                              '(“Annex I”). Counts heavily.')]),
        (AMBER, [p('Problematic', 'item'), gap(1), p('Not on that list, but it can still mislead. Judged case by case. Counts in the score.')]),
        (ACCENT, [p('To verify', 'item'), gap(1), p('Not clear enough to rate, such as a general intention. You check it. '
                                                    '<b>Not in the score.</b>')])], 3)
    flow += [gap(3),
             p('<b>Typical “potentially prohibited” wording:</b> a vague green word without explanation; “climate neutral” for a product '
               'because of offsetting; a self-made sustainability label; a legal duty presented as a special benefit. The scan recognises '
               'the wording only. Whether the legal conditions are met needs a person.'),
             gap(5), section_title('What makes up a score')]
    bar = R_W * 0.24
    weights = (('Wording', 0.50, '50%', 'How serious and absolute the claim is'),
               ('Missing evidence', 0.22, '22%', 'No scope, method, date or verification'),
               ('Outside reports', 0.20, '20%', 'Criticism, complaints or enforcement'),
               ('Sector and audience', 0.08, '8%', 'Consumer exposure and sector risk'))
    rows = [[p(name, 'item'), _Bar(share, bar), p(percent, 'item'), p(text, 'tiny')] for name, share, percent, text in weights]
    flow.append(_box(rows, [R_W * 0.25, R_W * 0.27, R_W * 0.08, R_W * 0.40], ('LINEBELOW', (0, 0), (-1, -2), 0.6, LINE),
                     ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'), pad=(0, 6, 6, 7)))
    flow += [gap(4),
             bullets(['The <b>Global</b> score mainly follows the higher of the Green and Social scores.',
                      'Material for <b>consumers</b> weighs most; material for investors or internal use scores lower. <b>Reports and policy documents</b> are shown apart and count lighter; the higher score, with or without them, is kept.',
                      'A few claims alone do not reach the top band, unless they match the EU list or outside reports support them.',
                      'A match with the EU list in consumer material normally puts the Global score, and the Green or Social score it belongs to, at <b>75 or higher</b>.',
                      'If no material claim is found, a low starting score applies: no problem claim was found in what was read, which is not a check of the company’s practices.',
                      'If about 40% or more of the pages could not be read and no claim was found, the result is <b>Inconclusive</b>.']),
             gap(5), section_title('The law behind it'),
             lines([('EmpCo', 'Directive (EU) 2024/825, which amends the Unfair Commercial Practices Directive (UCPD). The main framework for '
                              'green claims; it also applies to misleading social claims. Applies since 27 September 2026.'),
                    ('Forced Labour Regulation', 'Regulation (EU) 2024/3015. It bans products made with forced labour; main rules apply from 14 December 2027. '
                                                 'It is an extra lens on forced-labour risk: misleading claims are judged under consumer law.'),
                    ('Good practice', 'OECD, UN (UNGPs), ILO and GRI standards help to judge whether a social claim is well supported.')],
                   [0.24, 0.76])]
    return flow


def page_report_and_limits():
    flow = page_heading('Using the result', 'Your report')
    flow += tiles([
        (FIX, [p('Claims that need attention', 'item'), p('Each claim with a link to its source, why it matters and the three steps to take first.')]),
        (FIX, [p('Suggested wording', 'item'), p('A sentence in the language of the claim. Fill in each [bracket] with your own facts.')]),
        (FIX, [p('Made-up example', 'item'), p('The same sentence filled in for an invented company, to show what good looks like.')]),
        (FIX, [p('Evidence to keep', 'item'), p('A short checklist of the evidence to have ready before you publish.')])], 2)
    flow += [gap(4), section_title('Outside reports'),
             p('Where an external search is available, we also look in news and with non-governmental organisations (NGOs), regulators and unions '
               'for negative reports about the company.'),
             gap(2),
             lines([('Candidate', 'Found, but not through all checks. Not shown and not counted.'),
                    ('Retained', 'About this company and relevant. Can count; check it before you use it.'),
                    ('Verified', 'Checked by a person.'),
                    ('Excluded', 'Own, positive, duplicate or unrelated sources. Not counted.')], [0.2, 0.8]),
             gap(4), section_title('Coverage, confidence and source status'),
             p('The report lists which pages and documents were read, partly read or skipped, and how confident we are in that coverage. '
               'Company material clearly dated before 2025 is left out. <b>A low score with limited coverage does not prove there is no '
               'risk</b>, and unusual wording can be missed.'),
             gap(4), section_title('Abbreviations and terms explained')]
    terms = (('Annex I', 'EU list of always unfair practices'), ('B2C', 'Business-to-consumer'),
             ('EmpCo', 'Empowering Consumers Directive'), ('UCPD', 'Unfair Commercial Practices Directive'),
             ('NGO', 'Non-governmental organisation'), ('OECD', 'Organisation for Economic Co-operation and Development'),
             ('ILO', 'International Labour Organization'), ('GRI', 'Global Reporting Initiative'),
             ('UNGPs', 'UN Guiding Principles on Business and Human Rights'), ('Offsetting', 'Compensating emissions elsewhere'))
    half = (len(terms) + 1) // 2
    cell = lambda term: [p(f'<font name="{DISPLAY_BOLD}">{term[0]}</font>', 'tiny'), p(term[1], 'tiny')]
    rows = [cell(left) + cell(right) for left, right in zip(terms[:half], terms[half:])]
    flow.append(_box(rows, [R_W * 0.12, R_W * 0.38, R_W * 0.12, R_W * 0.38], ('LINEBELOW', (0, 0), (-1, -1), 0.6, LINE), pad=(0, 6, 2, 3)))
    return flow


def _footer(canvas, doc):
    canvas.saveState()
    canvas.setFillColor(WHITE)
    canvas.rect(0, 0, PAGE_W, PAGE_H, stroke=0, fill=1)
    canvas.setStrokeColor(LINE)
    canvas.setLineWidth(.8)
    page = canvas.getPageNumber()
    if page > 1:
        canvas.setFont(DISPLAY_BOLD, 8)
        canvas.setFillColor(INK)
        canvas.drawString(MARGIN_X, PAGE_H - 11 * mm, 'Methodology')
        canvas.setFont(DISPLAY_REGULAR, 8)
        canvas.setFillColor(SOFT)
        canvas.drawRightString(PAGE_W - MARGIN_X, PAGE_H - 11 * mm, 'Durably Sustainability Claims Risk Scan')
        canvas.line(MARGIN_X, PAGE_H - 13.5 * mm, PAGE_W - MARGIN_X, PAGE_H - 13.5 * mm)
    canvas.line(MARGIN_X, 12 * mm, PAGE_W - MARGIN_X, 12 * mm)
    canvas.setFont(DISPLAY_REGULAR, 6.8)
    canvas.setFillColor(SOFT)
    canvas.drawString(MARGIN_X, 8.4 * mm, 'Indicative screening only — not legal advice. Results require legal, compliance and subject-matter review before external use.')
    canvas.setStrokeColor(SOFT)
    rp.draw_credit(canvas, MARGIN_X, 5 * mm, DISPLAY_REGULAR, 6.8)
    canvas.drawRightString(PAGE_W - MARGIN_X, 5 * mm, f'Page {page} of {doc.total_pages_hint}' if doc.total_pages_hint else f'Page {page}')
    canvas.restoreState()


def _build_once(total_pages=None):
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=MARGIN_X - _FRAME_PAD, rightMargin=MARGIN_X - _FRAME_PAD,
                            topMargin=MARGIN_TOP, bottomMargin=MARGIN_BOTTOM - _FRAME_PAD, title='Sustainability Claims Risk Scan Methodology',
                            author='Durably', subject='Durably Sustainability Claims Risk Scan methodology')
    doc.total_pages_hint = total_pages
    flow = page_overview()
    for part in (page_read_and_flag, page_labels_and_scores, page_report_and_limits):
        flow += [PageBreak()] + part()
    doc.build(flow, onFirstPage=_footer, onLaterPages=_footer)
    return buf.getvalue(), doc.page


def build_methodology_pdf():
    """Built twice, so that the footer can say "Page X of N"."""
    _, pages = _build_once()
    return _build_once(pages)[0]


if __name__ == '__main__':
    pdf_bytes = build_methodology_pdf()
    open('methodology.pdf', 'wb').write(pdf_bytes)
    print('Generated', len(pdf_bytes), 'bytes')
