"""Readable native Durably company claim-risk report (v101: see the layout block below).

v93.73 visual identity -- "Signal": replaces v93.72's "The Ledger" after direct user feedback
that its muted sage/ink palette read as "grey and dull" and that text throughout felt too
cramped. Crisp near-white background, deep indigo-navy ink, Manrope for headings/numbers/
labels (registered from fonts/, falling back to Helvetica-Bold if the font files are ever
unavailable -- see DISPLAY_BOLD/DISPLAY_MEDIUM/DISPLAY_REGULAR), and risk rendered as a solid,
vividly-coloured rounded pill (_RiskBadge) with white bold text -- a live signal rather than a
recorded verdict. Colour is bolder and more saturated throughout (coral-red/amber/emerald risk
colours, indigo-tinted "greys" instead of neutral ones), and spacing (paragraph leading, card
padding, inter-section gaps) is more generous to address the "stuck together" complaint.

The live /api/report/pdf endpoint calls build_company_report_pdf(data). Main body text is
9.6 pt; most reading content (claim cards, methodology) is 8.8 pt, and the appendix table is
8.0 pt to keep a many-row inventory manageable. Several secondary/chrome elements (card
labels, legal-basis badges, the footer) are intentionally smaller, down to 6.5 pt, and are
not covered by those figures.
The report's CORE narrative targets 2-4 pages, protected by reducing the amount of detail
rather than shrinking fonts (see the pagination note on build_company_report_pdf further
down); the full claim-inventory appendix is then always added IN FULL on top of that, so
a scan with many distinct findings can legitimately produce a longer PDF -- this is
expected, not a bug.
"""
from __future__ import annotations

import datetime
import io
import re
from collections import Counter
from copy import deepcopy
from html import escape as _escape
from pathlib import Path
from urllib.parse import unquote, urlparse

import claim_marks
import plain_language
import rewrite_examples
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    CondPageBreak, Flowable, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle,
)

PAGE_W, PAGE_H = A4
MARGIN_X = 13 * mm
MARGIN_TOP = 10 * mm
MARGIN_BOTTOM = 13 * mm
CONTENT_W = PAGE_W - 2 * MARGIN_X

# v93.73: "Signal" -- registers Manrope (SIL OFL, bundled under fonts/) for headings, scores
# and claim titles. Replaces v93.72's "The Ledger" (Roboto Slab, muted sage/ink palette) after
# direct user feedback that its low-saturation palette read as "grey and dull" rather than
# official -- Manrope's confident, geometric extra-bold weight carries a vivid, high-contrast
# palette (see the colour block below) much better than a slab serif suited to a muted one.
# Registration is wrapped in a try/except: a missing or unreadable font file (e.g. a deploy
# that didn't carry the fonts/ directory) must degrade to a built-in bold sans rather than take
# down report generation, since this runs on every /api/report/pdf request.
_FONT_DIR = Path(__file__).resolve().parent / "fonts"
try:
    pdfmetrics.registerFont(TTFont("Manrope-ExtraBold", str(_FONT_DIR / "Manrope-ExtraBold.ttf")))
    pdfmetrics.registerFont(TTFont("Manrope-Bold", str(_FONT_DIR / "Manrope-Bold.ttf")))
    pdfmetrics.registerFont(TTFont("Manrope-Medium", str(_FONT_DIR / "Manrope-Medium.ttf")))
    DISPLAY_BOLD, DISPLAY_MEDIUM, DISPLAY_REGULAR = "Manrope-ExtraBold", "Manrope-Bold", "Manrope-Medium"
except Exception:
    DISPLAY_BOLD, DISPLAY_MEDIUM, DISPLAY_REGULAR = "Helvetica-Bold", "Helvetica-Bold", "Helvetica"

# v93.73: "Signal" -- replaces v93.72's "The Ledger" after direct, explicit user feedback that
# its muted sage/ink/brick palette read as "grey and dull", with a request to be bolder and
# more colourful. Crisp near-white paper, deep indigo-navy ink, and vivid, high-saturation
# risk colours (coral, amber, emerald) carried by solid rounded badges (see _RiskBadge) rather
# than a subdued stamp. Every colour below is reassigned in place (old names kept -- e.g.
# GREY_900 is the same ink as NAVY, GREY_500/700 are blue-tinted, not neutral, so text never
# reads as plain grey) so this is the single place the whole report's palette is defined.
NAVY = colors.HexColor("#1B2559")        # primary ink -- headings, numbers, strong text
TEAL_DARK = colors.HexColor("#3D4A80")   # indigo-blue -- eyebrow labels, card labels
GREEN = colors.HexColor("#0EA05F")       # Low risk (vivid emerald)
GREEN_SOFT = colors.HexColor("#E1F8ED")
AMBER = colors.HexColor("#E08A00")       # Medium risk (vivid amber)
AMBER_SOFT = colors.HexColor("#FFF1D6")
RED = colors.HexColor("#E5473B")         # High / Very high risk (vivid coral-red)
RED_SOFT = colors.HexColor("#FDE9E7")
BLUE_SOFT = colors.HexColor("#EEF1FC")   # panel tint (methodology, regulations)
GREY_900 = colors.HexColor("#1B2559")    # primary text -- same ink as NAVY
GREY_700 = colors.HexColor("#4A5578")    # secondary text -- indigo-tinted, not neutral grey
GREY_500 = colors.HexColor("#6B7398")    # tertiary text, source lines -- indigo-tinted
GREY_300 = colors.HexColor("#DBE0F2")    # rules and borders -- cool blue-lavender, not grey
GREY_100 = colors.HexColor("#F2F4FD")    # subtle panel tint
WHITE = colors.white
PAPER = colors.HexColor("#FDFDFF")       # page background -- crisp near-white, not tinted paper
LINE_DASH = colors.HexColor("#C3CAE8")   # dashed section dividers between findings
HIGHLIGHT_BG = "#FDE87A"                 # vivid highlighter-yellow mark background for a trigger phrase


def _style(name: str, **kwargs) -> ParagraphStyle:
    base = dict(fontName="Helvetica", fontSize=9.0, leading=11.3, textColor=GREY_700)
    base.update(kwargs)
    return ParagraphStyle(name, **base)


# v93.64/v93.71: bumped body/secondary sizes per explicit reviewer feedback that the report
# read as visually dense. v93.71 pushes the rest of the way to the reviewer's own suggested
# ranges ("~10-10.5 pt for running text, at least 8.5-9 pt for relevant explanations"): body
# to 10.0 pt (used for the page-1 opening conclusion), "small"/"quote" (claim cards,
# methodology -- most of the report's actual reading content) to 9.0 pt, and "source" (source
# lines, badges) to 8.0 pt, the low end of what the reviewer flagged as too small at 7.7-7.9.
# The appendix table ("table") is left at 8.0 pt -- it can hold up to hundreds of rows, so its
# size is a genuine space/legibility tradeoff, not an oversight. Chrome/label styles (badges,
# card labels, footer) are left as-is -- they're short, fixed-width UI text, not reading
# content.
# External review: that pass only ever tuned SIZE -- "source" still used GREY_500 (#6B7398),
# which at 8pt is below WCAG AA contrast against white (~4.4:1, needs 4.5:1) and reads as
# "barely visible" since this style carries substantive content throughout the report (legal
# basis, source citations, methodology notes, the "Also:"/"Why this example" lines on every
# claim card) -- not footnote-grade fine print. Darkened to GREY_700 (~7:1), leaving the
# inline <font color="#6B7398">label:</font> prefixes (e.g. "Source:", "Legal basis:") at the
# lighter shade so they still read as de-emphasised labels against the now-readable body text.
ST = {
    "brand": _style("brand", fontName=DISPLAY_BOLD, fontSize=8.0, leading=9.6, textColor=TEAL_DARK),
    "title": _style("title", fontName=DISPLAY_BOLD, fontSize=21.0, leading=22.5, textColor=NAVY),
    "subtitle": _style("subtitle", fontSize=9.2, leading=11.0, textColor=GREY_700),
    "meta": _style("meta", fontSize=8.0, leading=9.5, textColor=GREY_700, alignment=TA_RIGHT),
    "meta_b": _style("meta_b", fontName=DISPLAY_BOLD, fontSize=7.3, leading=8.7, textColor=GREY_500, alignment=TA_RIGHT),
    "section": _style("section", fontName=DISPLAY_BOLD, fontSize=11.5, leading=13.0, textColor=NAVY, spaceBefore=3, spaceAfter=3),
    "body": _style("body", fontSize=10.0, leading=12.6, textColor=GREY_700),
    "body_dark": _style("body_dark", fontSize=10.0, leading=12.6, textColor=GREY_900),
    "small": _style("small", fontSize=9.0, leading=11.2, textColor=GREY_700),
    "small_dark": _style("small_dark", fontSize=9.0, leading=11.2, textColor=GREY_900),
    "source": _style("source", fontSize=8.0, leading=9.6, textColor=GREY_700),
    "quote": _style("quote", fontSize=9.0, leading=11.4, textColor=GREY_900),
    "card_label": _style("card_label", fontName=DISPLAY_BOLD, fontSize=7.3, leading=8.6, textColor=TEAL_DARK),
    "card_num": _style("card_num", fontName=DISPLAY_BOLD, fontSize=19.0, leading=20.0, textColor=NAVY),
    "claim_title": _style("claim_title", fontName=DISPLAY_BOLD, fontSize=10.2, leading=12.2, textColor=NAVY),
    "claim_risk": _style("claim_risk", fontName=DISPLAY_BOLD, fontSize=8.5, leading=10.0, alignment=TA_RIGHT, wordWrap="LTR"),
    "claim_risk_badge": _style("claim_risk_badge", fontName=DISPLAY_BOLD, fontSize=8.2, leading=9.4, alignment=TA_CENTER, textColor=NAVY, wordWrap="LTR"),
    "table": _style("table", fontSize=8.0, leading=9.8, textColor=GREY_700),
    "table_dark": _style("table_dark", fontSize=8.0, leading=9.8, textColor=GREY_900),
    "table_head": _style("table_head", fontName=DISPLAY_BOLD, fontSize=8.0, leading=9.8, textColor=NAVY),
    "footer": _style("footer", fontName="Helvetica-Oblique", fontSize=6.5, leading=7.5, textColor=GREY_500),
}


class _RiskBadge(Flowable):
    """A solid, rounded-rectangle risk pill in the risk's own vivid colour, with bold white
    text -- "Signal"'s replacement for v93.72's neutral-ink _RiskStamp. Where a stamp read as
    a subdued, already-recorded verdict, a solid colour pill is a live signal: it carries the
    risk colour itself (not just a thin ink outline), matching the brief for a bolder, more
    colourful report. Sits inline at the left of a claim card's title row."""

    def __init__(self, label, fill_color, width=22 * mm, height=13 * mm):
        Flowable.__init__(self)
        words = clean_text(label).upper().split()
        self.lines = [" ".join(words)] if words else ["REVIEW"]
        if len(self.lines[0]) > 9 and len(words) > 1:
            self.lines = [words[0], " ".join(words[1:])]
        self.fill = fill_color
        self.width = width
        self.height = height

    def wrap(self, availWidth, availHeight):
        return (self.width, self.height)

    def draw(self):
        c = self.canv
        c.saveState()
        c.setFillColor(self.fill)
        c.roundRect(0, 0, self.width, self.height, 3.2, stroke=0, fill=1)
        c.setFillColor(WHITE)
        font_size = 8.2 if len(self.lines) == 1 else 6.6
        c.setFont(DISPLAY_BOLD, font_size)
        line_gap = font_size + 1.2
        top = self.height / 2.0 + (len(self.lines) - 1) * line_gap / 2.0
        for i, line in enumerate(self.lines):
            c.drawCentredString(self.width / 2.0, top - i * line_gap - font_size * 0.32, line)
        c.restoreState()


def esc(value) -> str:
    return _escape(str(value if value is not None else ""), quote=False)


def clean_text(value) -> str:
    return re.sub(r"\s+", " ", str(value or "").replace(chr(0x2011), "-")).strip()   # the PDF font has no non-breaking hyphen


_DANGLING_TRAIL_WORDS = {
    # English
    "and", "or", "the", "a", "an", "of", "in", "on", "at", "to", "is", "are",
    "with", "by", "for", "as", "that", "this", "not", "no", "its", "it's",
    # Dutch -- the scanner quotes NL website/claim text directly into this report, so an
    # excerpt truncated right after "...duurzame producten en" or "...leveranciers van"
    # needs the same dangling-word guard as the English case.
    "en", "of", "de", "het", "een", "van", "in", "op", "aan", "met", "voor",
    "door", "niet", "geen", "is", "zijn", "dat", "deze", "dit",
    # French -- likewise for FR-quoted excerpts.
    "et", "ou", "le", "la", "les", "de", "du", "des", "dans", "à", "en",
    "pour", "par", "avec", "ce", "cette", "n'est", "pas", "que", "qui",
}


def bounded_text(value, max_chars: int, suffix: str = "…") -> str:
    text = clean_text(value)
    if len(text) <= max_chars:
        return text
    # Reserve room for the suffix up front in every branch below, not just after the fact --
    # appending it to an already-full max_chars-length slice pushed the result past the
    # caller's budget by len(suffix), which matters for a fixed-width table column.
    budget = max(0, max_chars - len(suffix))
    cut = text[:budget].rsplit(" ", 1)[0].rstrip(" ,;:.")
    if not cut or len(cut) < budget * 0.6:
        # Either no space at all within the budget (e.g. a long URL/no-space token scraped
        # from an href/alt attribute), or the trailing word straddling the cutoff is so long
        # that dropping it whole would waste most of the budget -- e.g. "DOC - a-very-long-
        # filename-with-no-spaces.pdf" previously collapsed to just "DOC -." because the only
        # space in the whole string is right before that one long token. Hard-truncate the
        # token itself instead of discarding it outright.
        return text[:budget].rstrip() + suffix
    # Word-boundary truncation can still leave a dangling conjunction/article as the
    # final word (e.g. "...limitations and"), or end partway through an opened-but-
    # never-closed quotation (e.g. "...matching the “Absolute or purity environmental" --
    # the quote mark opened several words earlier, not just on the final word). Keep
    # backing up one word at a time rather than ship a fragment ending in "and." or a
    # dangling, unclosed quote.
    def _unclosed_quote(s):
        return (s.count("“") + s.count("”") + s.count('"')) % 2 == 1
    while cut:
        bare = cut.rsplit(" ", 1)[-1].strip("“”\"'").lower()
        if bare in _DANGLING_TRAIL_WORDS or _unclosed_quote(cut):
            cut = cut.rsplit(" ", 1)[0].rstrip(" ,;:.") if " " in cut else ""
        else:
            break
    if cut:
        return cut + suffix
    # Backing up word-by-word can exhaust the whole cut without ever reaching quote parity --
    # that happens when the unmatched mark sits early in the window, not near the cut point, so
    # trimming from the right never removes it. Falling back to a raw character slice of the
    # full value would reintroduce the exact fragment/dangling-word bug this function exists to
    # prevent, so instead strip quote characters outright from the in-budget prefix (a missing
    # quote mark is far less noticeable than a dangling unclosed one) and re-check for a
    # trailing dangling word once more.
    safe = text[:budget].rsplit(" ", 1)[0].rstrip(" ,;:.")
    safe = safe.replace("“", "").replace("”", "").replace('"', "").rstrip(" ,;:.")
    bare = safe.rsplit(" ", 1)[-1].strip("'").lower() if safe else ""
    if bare in _DANGLING_TRAIL_WORDS and " " in safe:
        safe = safe.rsplit(" ", 1)[0].rstrip(" ,;:.")
    return (safe or text[:budget].rstrip()) + suffix


def first_sentence(value, max_chars=190) -> str:
    text = clean_text(value)
    if not text:
        return ""
    parts = re.split(r"(?<=[.!?])\s+", text)
    if parts and len(parts[0]) <= max_chars:
        return parts[0]
    return bounded_text(text, max_chars)


def _is_unassessed(text):
    return any(x in text for x in ("not assessed", "unassessed", "unknown", "not available", "n/a", "inconclusive"))


def risk_color(risk):
    text = str(risk or "").lower()
    if "high" in text:
        return RED
    if "medium" in text or "elev" in text or "mod" in text:
        return AMBER
    # v93.35: falling straight through to GREEN made an unassessed/unknown value ("Entity
    # context: Not assessed") render with the same colour as a genuine low-risk result --
    # visually indistinguishable from "we checked and it's fine". Grey reads as neutral/no
    # data, not as reassurance.
    if _is_unassessed(text):
        return GREY_500
    return GREEN


def risk_soft(risk):
    text = str(risk or "").lower()
    if "high" in text:
        return RED_SOFT
    if "medium" in text or "elev" in text or "mod" in text:
        return AMBER_SOFT
    if _is_unassessed(text):
        return GREY_100
    return GREEN_SOFT


def risk_rank(claim):
    # v93.61: "very" in risk alone treated "Very low" identically to "Very high" (both matched
    # the same substring check and got rank 4) -- confirmed live. "Very high"/"Very low" are
    # now told apart, and an unrecognised/unassessed value gets its own lowest rank instead of
    # silently collapsing to the same rank as a genuine "Low".
    risk = str(claim.get("risk_level") or claim.get("risk") or "").strip().lower()
    if "very" in risk and "low" in risk:
        return 0
    if "very" in risk and "high" in risk:
        return 4
    if "high" in risk:
        return 3
    if "medium" in risk or "elev" in risk or "moderate" in risk:
        return 2
    if "low" in risk:
        return 1
    return -1


def is_material(claim):
    typ = str(claim.get("claim_type") or claim.get("type") or "").lower()
    return not (typ.startswith("no material") or typ.startswith("no major"))


def claim_title(claim):
    return clean_text(claim.get("claim_type") or claim.get("type") or "Sustainability claim")


def _n(count, word, plural=None):
    """"1 page", "2 pages": no "page(s)" in a report."""
    return f"{count} {word if count == 1 else (plural or word + 's')}"


def plain_title(claim):
    """v101.34: the kind of claim as a reader says it ("Vague environmental claim"); claim_title() stays the key of a group."""
    return plain_language.title(claim_title(claim))


_BANNED_LABEL = "Matches banned wording (UCPD Annex I)"
_CASE_LABEL = "Can mislead: judged case by case"
_OLD_LABELS = {"potentially prohibited (ucpd annex i, as amended by empco)": _BANNED_LABEL,
               "problematic, not automatically prohibited (case-by-case)": _CASE_LABEL}


def claim_risk(claim):
    return clean_text(claim.get("risk_level") or claim.get("risk") or "Review")


def legal_basis_label(claim):
    # v93.34: this always re-derived a hardcoded label from legal_basis_category, diverging
    # from the backend's actual stored legal_basis_label ("Potentially Prohibited (EmpCo
    # Annex I)" / "Problematic, not automatically prohibited (case-by-case)") -- the same
    # divergence already fixed in the frontend's legalBasisBadgeLabel(). Prefer the stored
    # label; only fall back to a derived one when it is absent (e.g. an older cached result).
    # v93.35: the "no material claim retained" placeholder (_build_once's fallback `material`
    # dict when a scan has zero findings) has no legal_basis_category/label at all, so this
    # fell through to the "Problematic, not automatically prohibited (case-by-case)" default
    # -- a direct contradiction next to "No material claim signal retained" on the same card.
    # A claim that isn't material has no legal-basis category to report at all.
    if not is_material(claim):
        return "", None
    stored = clean_text(claim.get("legal_basis_label") or "")
    stored = _OLD_LABELS.get(stored.lower(), stored)          # a result saved before v101.34
    if stored.lower().startswith("potentially prohibited"):
        stored = _BANNED_LABEL
    elif stored.lower().startswith("problematic"):
        stored = _CASE_LABEL
    if stored:
        color = RED if str(claim.get("legal_basis_category") or "").lower() == "prohibited" else AMBER
        return stored, color
    if str(claim.get("legal_basis_category") or "").lower() == "prohibited":
        # v93.71: "EmpCo Annex I" is legally imprecise -- EmpCo amends the Unfair Commercial
        # Practices Directive; the new per-se-unfair practices sit in THAT directive's Annex I.
        return _BANNED_LABEL, RED
    return _CASE_LABEL, AMBER


def legal_basis_explanation_text(claim, max_chars=220):
    """External review (ChatGPT): the report showed a legal-basis CATEGORY badge ("Potentially
    Prohibited (UCPD Annex I, as amended by EmpCo)") but never the actual explanation of what
    that category means or which article it rests on -- app.py's classify_legal_basis() already
    computes a real, article-level explanation ('legal_basis_short', e.g. citing UCPD Article
    12(a)/(b) or Annex I as amended by EmpCo, with the automatic-vs-case-by-case distinction
    and, where relevant, the 27 September 2026 EmpCo application date) for exactly this purpose,
    but report_pdf.py never rendered it -- a reader saw the label, never the grounding. Returns
    "" for a non-material claim (no legal-basis category applies) or when the backend didn't
    supply one (an older cached result), so callers can omit the line entirely rather than show
    a blank "Legal basis:" prefix."""
    if not is_material(claim):
        return ""
    return bounded_text(claim.get("legal_basis_short") or "", max_chars)


# External review (ChatGPT): "leg kort uit wat de score meet en welke grenzen bij de
# risiconiveaus horen" -- app.py's level() bands scores into four equal 25-point tiers
# (0-24/25-49/50-74/75-100); the report never stated those bounds anywhere.
_SCORE_TIER_LEGEND = "Score bands: Low 0–24 · Medium 25–49 · High 50–74 · Very high 75–100."

# External code review, point 10: these two explanations (how scores are weighted, how
# findings are grouped/selected for the "Top finding"/"Additional findings" detail) used to be
# two full paragraphs on page 1, between the score cards and "What needs attention" -- "lange
# teksten over groepering, selectie... en scoreweging... onderbreekt het overzicht" (interrupts
# the overview). Page 1 now gets one short pointer each (see _build_once()); the full text
# moved here, into the METHODOLOGY card on the context page, for the reader who wants it.
_SCORE_WEIGHTING_METHODOLOGY_NOTE = (
    "Scores weigh the wording of the claims most, then missing proof, outside criticism and the sector. Several claims of the same kind "
    "raise the score, up to a limit, so one repeated wording cannot decide it alone. One passage can stand under two kinds of claim when "
    "it raises two different problems; it is not counted twice for the same problem.")
_FINDING_SELECTION_METHODOLOGY_NOTE = (
    "Similar claims are grouped by kind. The groups of medium risk or higher are shown in detail, at most ten, each with its clearest example: "
    "the most serious passage, preferably an exact quote with a known source. Every claim is also in the full list, with a short quote and its source.")


def score_relationship_text(data, max_chars=320):
    """External review (ChatGPT): "licht de verhouding tussen totaalscore, milieuscore en
    sociale score toe" -- the report showed three score cards side by side with no
    explanation of how they relate. app.py's why_score.global already states this exactly
    (a weighted combination of the green and social scores, calibrated so neither one
    automatically dominates); this only surfaces it. Falls back to a generic but still
    accurate sentence when the backend didn't supply one (an older cached result)."""
    raw = clean_text((data.get("why_score") or {}).get("global") or "")
    if raw:
        return bounded_text(raw, max_chars)
    return "The overall score is a weighted combination of the green and social scores below; neither one automatically dominates the result."


def claim_source(claim, max_name=None):
    source = clean_text(claim.get("source_label") or claim.get("source_url") or "Reviewed material")
    if source.startswith("http"):
        parsed = urlparse(source)
        filename = parsed.path.rsplit("/", 1)[-1]
        source = filename or parsed.netloc.replace("www.", "")
    if max_name:
        source = bounded_text(source, max_name)
    # a statement taken from a document of the parent/group company says so: it describes the group's policy
    issuer = clean_text(claim.get("source_group_issuer") or "")
    if issuer:
        source = f"{bounded_text(source, 60)} (group document, {issuer})"
    # the page of a PDF the wording was found on ("p. 12"), so the reader can go straight to it
    page = clean_text(claim.get("source_page") or "")
    if page:
        source = f"{source}, {page}"
    # v98.3: the same sentence is on more pages ("100% recyclable packaging." on three product pages): say so instead of "source unclear"
    also = claim.get("source_also_on") or []
    if isinstance(also, (list, tuple)) and also:
        source = f"{source} (+{len(also)} more page{'s' if len(also) != 1 else ''})"
    return source


def _web_address(value):
    """The address when it is an ordinary web link, else '' (never a javascript: or data: link from scanned content)."""
    url = clean_text(value or "").replace(" ", "%20")
    return url if url.lower().startswith(("http://", "https://")) else ""


def _address_lines(url, width, font, size):
    """The address as the reader would type it, broken after a "/", "-" or "_" so that it fits the column."""
    shown = unquote(re.sub(r"^https?://", "", url)).rstrip("/")
    if len(shown) > 170:                       # a tracking address: the start and the end identify it, the link stays whole
        shown = shown[:110] + "…" + shown[-50:]
    lines, line = [], ""
    for piece in re.findall(r"[^/\-_?&=]*[/\-_?&=]|[^/\-_?&=]+$", font_safe(shown)):
        if line and stringWidth(line + piece, font, size) > width:
            lines.append(line)
            line = ""
        line += piece
        while stringWidth(line, font, size) > width and len(line) > 8:      # one very long word
            cut = len(line) - 1
            while cut > 8 and stringWidth(line[:cut], font, size) > width:
                cut -= 1
            lines.append(line[:cut])
            line = line[cut:]
    return lines + [line] if line else lines


def web_link(url, width, style, page="", passage=""):
    """A clickable address. For a PDF with a known page the link opens on that page; for a web page it opens at the quoted passage."""
    number = re.search(r"\d+", page or "")
    target = plain_language.passage_link(url, passage) if passage and not number else url
    if number:
        base, mark, fragment = url.partition("#")
        if not re.search(r"(?:^|&)page=", fragment):
            target = f"{base}#page={number.group(0)}" + (f"&{fragment}" if fragment else "")
    lines = _address_lines(url, width - 2, style.fontName, style.fontSize)
    return f'<a href="{_escape(target, quote=True)}" color="{_hex(ACCENT)}">' + "<br/>".join(esc(x) for x in lines) + "</a>"


def source_markup(claim, width, style=None):
    """Where the wording stands, so that the reader can check it at once: the web address (and the page of a PDF), or the name of an
    uploaded document."""
    style = style or RS["tiny"]
    url = _web_address(claim.get("source_url"))
    passage = clean_text(claim.get("full_claim_text") or "")
    if not url:
        return f"Source: {t(claim_source(claim, 60))}"
    page = clean_text(claim.get("source_page") or "")
    shown = re.sub(r"^p\. ", "PDF page ", re.sub(r"^pp\. ", "PDF pages ", page))
    extra = f"<br/><b>{t(shown)}</b>" if page else ""
    issuer = clean_text(claim.get("source_group_issuer") or "")
    if issuer:
        extra += f"<br/>Group document, {t(issuer)}"
    also = [u for u in (claim.get("source_also_on") or []) if _web_address(u)] if isinstance(claim.get("source_also_on"), (list, tuple)) else []
    if also:
        links = [f'<a href="{_escape(plain_language.passage_link(_web_address(u), passage), quote=True)}" color="{_hex(ACCENT)}">'
                 f'{esc(bounded_text(re.sub(r"^https?://(?:www[.])?", "", _web_address(u)).rstrip("/"), 42))}</a>' for u in also[:3]]
        rest = len(also) - len(links)
        extra += "<br/>Also on: " + ", ".join(links) + (f" and {rest} more" if rest > 0 else "")
    in_report = [clean_text(x) for x in (claim.get("also_in_report") or []) if clean_text(x)] if isinstance(claim.get("also_in_report"), list) else []
    if in_report:
        extra += f"<br/>Also in: {t('; '.join(in_report[:2]))}"
    return f"Source: {web_link(url, width, style, page, passage)}{extra}"


def sources_line(occurrences, max_chars):
    """Up to two distinct sources joined by "; ", each with its PDF page, within max_chars: the source NAME is shortened to make room, so
    the page number ("p. 12") is never the part that gets cut off."""
    items = []
    for name_chars in (80, 60, 45, 35, 28, 22, 16):
        items = list(dict.fromkeys(claim_source(x, name_chars) for x in occurrences))[:2]
        line = "; ".join(items)
        if len(line) <= max_chars:
            return line
        if len(items) == 2 and len(items[0]) <= max_chars:
            return items[0]
    return bounded_text(items[0], max_chars) if items else ""


def trigger_phrase(claim):
    phrase = clean_text(claim.get("matched_phrase") or "")
    terms = claim.get("problematic_terms") or []
    terms = [terms] if isinstance(terms, str) else list(terms)
    shown = claim_marks.relevant_phrases(claim_title(claim), [phrase] + [clean_text(x) for x in terms])
    if phrase and phrase in shown:
        return phrase
    return shown[0] if shown else ""


# External code review, point 12: a short excerpt built around the matched phrase could cut
# off a negation sitting just before it ("Product A is NOT carbon neutral" -> "...is carbon
# neutral", reversing the actual statement) when the before-window's budget landed between the
# negation and the phrase. _NEGATION_RE covers the common EN/NL denial words this scan's own
# claim wording can use.
_NEGATION_RE = re.compile(r"\b(not|never|without|isn't|doesn't|cannot|can't|no longer|niet|geen|nooit|zonder)\b", re.I)


def _close_excerpt(snippet, source_text, end, keep_until):
    """A context window that stops inside the source text used to end in the middle of a word with nothing to show it was
    cut ("...we document these attributes of qu"). End it at a word boundary and mark the cut with an ellipsis. The
    flagged phrase (everything up to `keep_until` in `snippet`) is never cut."""
    if end >= len(source_text):
        return snippet
    cut = snippet.rfind(" ")
    if cut > keep_until:
        snippet = snippet[:cut]
    return snippet.rstrip(" ,;:.\u2013-") + "\u2026"


# the background colour only works on <font>: on <b> the PDF library drops it without a word
_MARK_OPEN, _MARK_CLOSE = '<font backColor="#FDE87A"><b>', "</b></font>"


def flagged_phrases(claim):
    """Everything the rules or the AI reader pointed at in this claim."""
    terms = claim.get("problematic_terms") or []
    terms = [terms] if isinstance(terms, str) else list(terms)
    # v101.5/v101.6: for wording that is itself the problem the flagged words are the words of the claim; one shared selection for the
    # web page, the marks and the quote that is shown (claim_marks.relevant_phrases)
    return claim_marks.relevant_phrases(claim_title(claim), [clean_text(x) for x in [claim.get("matched_phrase")] + terms if clean_text(x)])


def claim_excerpt(claim, max_chars=220):
    text = clean_text(claim.get("claim_text") or claim.get("claim") or "")
    if len(text) <= max_chars:
        return text
    phrase = trigger_phrase(claim)
    if not phrase or claim_marks.find(text, phrase) < 0:       # no usable phrase: build the excerpt around the claim words
        found = claim_marks.spans(text, flagged_phrases(claim))
        phrase = text[found[0][0]:found[0][1]] if found and found[0][1] - found[0][0] < max_chars else ""
    if phrase:
        i = claim_marks.find(text, phrase)
        if i >= 0:
            phrase = text[i:i + len(phrase)]               # as it stands in the passage
            if i + len(phrase) <= max_chars - 12:          # v101.7: the flagged words are in the first part: show the passage from its start
                return bounded_text(text, max_chars)
            # v93.61: the before/after context windows here used to be a FIXED 80/110 chars
            # regardless of max_chars. For a small budget (e.g. the appendix table's
            # max_chars=100), "Context: " (9 chars) plus even a modest before-window could by
            # itself eat most of the budget, leaving bounded_text()'s final right-hand cut
            # (which keeps the START of the snippet) nothing to preserve the phrase with --
            # silently dropping the exact wording the excerpt exists to show. Reported live:
            # "certified sustainable" missing from an excerpt built specifically around it.
            # Scale both windows to what's actually left after reserving room for the phrase
            # itself, and fall back to the bare phrase when the budget can't fit anything else.
            if len(phrase) >= max_chars:
                return phrase[:max_chars]
            remaining = max_chars - len(phrase)
            before_budget = min(80, (remaining * 2) // 5)
            prefix_label = "Context: "
            start = max(0, i - before_budget)
            if start:
                next_space = text.find(" ", start)
                if 0 <= next_space < i:
                    start = next_space + 1
            if start and before_budget > len(prefix_label):
                after_budget = max(0, remaining - (i - start) - len(prefix_label))
            else:
                start = i
                after_budget = remaining
            end = min(len(text), i + len(phrase) + after_budget)
            snippet = text[start:end]
            snippet = _close_excerpt(snippet, text, end, (i + len(phrase)) - start)
            if start:
                snippet = prefix_label + snippet
            result = bounded_text(snippet, max_chars)
            # Safety net: if the phrase still didn't survive (e.g. bounded_text's own
            # word-boundary snapping ate further into the budget than estimated above), show
            # the phrase itself rather than an excerpt that silently omits the flagged wording.
            if phrase.lower() not in result.lower():
                result = bounded_text(text[i:i + len(phrase) + after_budget], max_chars)
                if phrase.lower() not in result.lower():
                    return result
            # External code review, point 12: best-effort widen the window to include a
            # negation sitting just before the phrase ("...is NOT carbon neutral" -> dropping
            # "not" reverses what the claim actually says). Only accepted if the phrase still
            # survives in the widened result -- this must never give up the guarantee above.
            negations = list(_NEGATION_RE.finditer(text, max(0, i - 80), i))
            if negations and negations[-1].start() < start and negations[-1].group().lower() not in result.lower():
                wider_start = negations[-1].start()
                wider_after = max(0, remaining - (i - wider_start) - len(prefix_label))
                wider_end = min(len(text), i + len(phrase) + wider_after)
                wider_body = _close_excerpt(text[wider_start:wider_end], text, wider_end, (i + len(phrase)) - wider_start)
                wider_snippet = prefix_label + wider_body
                wider_result = bounded_text(wider_snippet, max_chars)
                if phrase.lower() in wider_result.lower():
                    result = wider_result
            return result
    return bounded_text(text, max_chars)


def highlighted_excerpt(claim, max_chars=220):
    raw = claim_excerpt(claim, max_chars)
    body, prefix = (raw[len("Context: "):], "Context: ") if raw.startswith("Context: ") else (raw, "")
    # External review: a literal passage quoted from the company's own material read as plain
    # body text, indistinguishable from Durably's own analysis prose around it -- wrap the
    # actual quoted wording in quotation marks. Generic: this is the one function used for the
    # claim card's main quote, its "Also:" alternate occurrences, and the appendix EXCERPT
    # column, so the fix applies everywhere a claim is quoted, not just one view.
    if not body:
        return ""
    if not is_material(claim):
        return f'{prefix}“{esc(body)}”'
    return f'{prefix}“{claim_marks.mark(body, flagged_phrases(claim), _MARK_OPEN, _MARK_CLOSE, esc)}”'


def why_text(claim, max_chars=150):
    raw = claim.get("why_flagged") or claim.get("risk_reason") or claim.get("issue") or claim.get("analysis")
    if raw:
        return _whole_sentences(plain_language.reason(raw), max_chars)
    phrase = trigger_phrase(claim)
    return bounded_text(f'The wording “{phrase}” requires claim-specific substantiation and audience review.', max_chars)


def evidence_gap_text(claim, max_chars=125):
    evidence = claim.get("evidence_needed")
    if isinstance(evidence, (list, tuple)) and evidence:
        # Truncate at whole-item boundaries rather than mid-item: a semicolon-joined list
        # cut by raw character count can land inside the last item (e.g. "limitations and
        # exclusions" -> "limitations and"), which bounded_text's dangling-word cleanup can
        # only patch up to a point. Keep only as many complete items as fit.
        items = [str(x) for x in evidence[:5]]
        kept, total = [], 0
        for item in items:
            added = (2 if kept else 0) + len(item)
            if kept and total + added > max_chars:
                break
            kept.append(item)
            total += added
        result = "; ".join(kept) if kept else "; ".join(items)
        return result + "." if len(result) <= max_chars else bounded_text(result, max_chars)
    if isinstance(evidence, str) and evidence:
        return bounded_text(evidence, max_chars)
    return "Scope, methodology, evidence period, verification basis and limitations."


def rewrite_text(claim, max_chars=180):
    raw = clean_text(claim.get("suggested_rewrite") or claim.get("rewrite") or "")
    if raw:
        return bounded_text(raw, max_chars)
    typ = claim_title(claim).lower()
    if "label" in typ or "certif" in typ:
        return bounded_text("Name the scheme owner, criteria, independent verifier, audited scope and validity period, or clarify that the wording is not independent certification.", max_chars)
    if "climate" in typ or "carbon" in typ or "offset" in typ:
        return bounded_text("Separate actual reductions from offsets and disclose boundary, baseline, method, residual emissions, offset use and reporting period.", max_chars)
    return bounded_text("Use precise wording and disclose scope, method, evidence, reporting period and limitations.", max_chars)


def ready_to_use_rewrite_text(claim, max_chars=None):
    """The reusable sentence is shown IN FULL: cutting it would drop conditions (plan, independent verifier, publication of the
    findings) that the wording needs to be usable. `max_chars` is only a safety bound for abnormal input."""
    raw = clean_text(claim.get("ready_to_use_rewrite") or "")
    if not raw:
        return ""
    return bounded_text(raw, max_chars) if max_chars and len(raw) > max_chars else raw


def rewrite_note_text(claim, max_chars=480):
    """Why the ready-to-use wording follows EmpCo (or the general rules for a social claim), and when it may be used."""
    raw = clean_text(claim.get("rewrite_note") or "")
    return bounded_text(raw, max_chars) if raw else ""


# v101.3: the note under the new wording largely repeated "why it is a problem". Only its instructions are kept (when the wording may be
# used), in English, and they follow the reason in one paragraph.
_USE_SENTENCE_RE = re.compile(r"^(?:Use|Keep|Do not|Say|Replace|Name|Give|Describe|Publish|A link|Either|This wording|Show|A goal)\b")


def wording_conditions(claim, max_chars=480):
    """The instructions of the note on the new wording, in English whatever the language of the claim; '' when there are none."""
    raw = clean_text(claim.get("rewrite_note") or "")
    if not raw:
        return ""
    lang = clean_text(claim.get("rewrite_lang") or "en").lower()
    if lang != "en" and not raw.startswith("A goal for the whole company"):
        key = clean_text(claim.get("rewrite_key") or "")
        if not key:
            return ""
        raw = clean_text(rewrite_examples.note(key, trigger_phrase(claim), claim_title(claim), "en"))
    kept = [s for s in re.split(r"(?<=[.!?])\s+(?=[A-Z'‘“])", raw) if _USE_SENTENCE_RE.match(s)]
    if str(claim.get("legal_basis_category") or "").lower() != "prohibited":
        kept = [re.sub(r"\s*\((?:EmpCo )?Annex I[^)]*\)", "", s) for s in kept]     # the banned practice does not apply here
    return _whole_sentences(" ".join(kept), max_chars) if kept else ""


def rewrite_example_text(claim, max_chars=520):
    """The short FICTIONAL example (an invented company) that illustrates the fill-in template."""
    if str(claim.get("rewrite_key") or "") in ("generic", "default") and not claim.get("rewrite_subject"):
        return ""          # v101.12: wording that names no subject gets no example; one about another subject only confuses
    raw = clean_text(claim.get("rewrite_example") or "")
    return bounded_text(raw, max_chars) if raw else ""


def other_rewrites(cluster, limit=2, max_chars=560):
    """Occurrences in one group (one claim TYPE) can be about different things -- packaging, suppliers, a
    biodegradable bag -- and each gets the rewrite that fits ITS wording. The card shows the representative's
    rewrite in full; this returns [(wording label, template)] for up to `limit` other occurrences whose rewrite
    differs, so no quoted wording is left with a rewrite that does not match it."""
    rep = cluster["representative"]
    seen = {clean_text(rep.get("ready_to_use_rewrite") or "")}
    out = []
    for occ in sorted(cluster["occurrences"], key=lambda o: (-risk_rank(o), -float(o.get("claim_score") or 0))):
        if occ is rep:
            continue
        template = clean_text(occ.get("ready_to_use_rewrite") or "")
        if not template or template in seen:
            continue
        seen.add(template)
        label = trigger_phrase(occ) or bounded_text(clean_text(claim_excerpt(occ, 200)), 40)
        out.append((bounded_text(label, 40), template if len(template) <= 1600 else bounded_text(template, 1600)))
        if len(out) >= limit:
            break
    return out


def _is_verifiable_occurrence(occ):
    """v93.38: has a real, non-generic source AND enough quoted context to actually show
    subject/scope -- a cheap, honest proxy for "can a reader check this", not a claim about
    the text being especially well-written. Deliberately does NOT reward raw length or the
    presence of "100%"/absolute wording -- a second reviewer correctly flagged that neither
    makes an example more representative, just longer or more emphatic."""
    source_ok = claim_source(occ) not in ("", "Reviewed material")
    text_ok = len(clean_text(claim_excerpt(occ, 4000))) >= 40
    return source_ok and text_ok


def _shows_claim_word(occ):
    return claim_marks.has_claim_word(clean_text(occ.get("claim_text") or occ.get("claim") or ""))


def _is_annex_i(occ):
    return str(occ.get("legal_basis_category") or "").lower() == "prohibited"


def _occurrence_severity_key(occ):
    # v101.12: of equally rated passages the one that matches a banned practice leads the group
    return (risk_rank(occ), int(_is_annex_i(occ)), float(occ.get("claim_score") or 0))


_RANKING_RE = re.compile(r"\btop[ -]?\d+\b|\b(?:ranking|rangschikking|klassement|classement|palmar[eè]s)\b|\b(?:derde|tweede|eerste|first|second|third|premi[eè]re|deuxi[eè]me|troisi[eè]me) plaa?ce?\b"
                         r"|\bnummer (?:1|één|een)\b|\bnumber one\b|\baward|\bprijs\b|\bprix\b|\bscore of \d|\bscore van \d", re.I)
_SELF_PRAISE_RE = re.compile(r"\b(?:pionier\w*|koploper\w*|voorloper\w*|marktleider\w*|pioneer\w*|front[- ]?runners?|pionni\w+)\b", re.I)
_POWER_WORD_RE = re.compile(r"energ|stroom|elektr|electr|électr|\bpower\b", re.I)


def _example_strength(occ):
    """v101.33: of equally rated passages the plainest one opens the group: "a sustainable choice" is clearer than a question, a slogan about
    being a pioneer, or "green energy", which names what is sold."""
    text = clean_text(occ.get("full_claim_text") or occ.get("claim_text") or occ.get("claim") or "")
    if text.endswith(("?", "!")) or "?" in text or _SELF_PRAISE_RE.search(text):
        return 0
    if _RANKING_RE.search(text):            # a ranking or award is judged on the rating, not on the claim word in it
        return 1
    return 1 if _POWER_WORD_RE.search(trigger_phrase(occ)) else 2


def mixed_legal_note(cluster):
    """"" unless the passages of a group have different legal ratings; then how many are which."""
    occs = cluster.get("occurrences") or []
    banned = sum(1 for x in occs if _is_annex_i(x))
    if not banned or banned == len(occs):
        return ""
    rest = len(occs) - banned
    return (f"{banned} of these {len(occs)} passages {'matches' if banned == 1 else 'match'} banned wording (UCPD Annex I); "
            f"the other {rest} {'is' if rest == 1 else 'are'} judged case by case.")


def claim_group(claim):
    """v101.24: "report" for a claim found in an annual report, sustainability report or policy document; "main" for the website and other documents."""
    return "report" if str(claim.get("source_group") or "") == "report" else "main"


def cluster_claims(data, group="all"):
    rows = list(data.get("claim_inventory") or data.get("findings") or [])
    if not rows:
        rows = list(data.get("green_findings") or []) + list(data.get("social_findings") or [])
    clusters = {}
    for raw in rows:
        if not isinstance(raw, dict) or not is_material(raw):
            continue
        if group != "all" and claim_group(raw) != group:
            continue
        if group == "report" and raw.get("duplicate_of_main"):
            continue                               # the same wording stands on the website: it is shown there, with the report as an extra source
        item = dict(raw)
        key = claim_title(item).lower()
        clusters.setdefault(key, {"occurrences": []})["occurrences"].append(item)
    out = list(clusters.values())
    for c in out:
        occs = c["occurrences"]
        # v93.38: a second review correctly identified that ranking the GROUP by whatever
        # occurrence ends up chosen as the representative lets the choice of example silently
        # decide the group's priority -- a rare but severe occurrence could lose to a common,
        # milder one and never surface at all if the group itself then ranked too low to make
        # the top 3. Group priority must be the group's own WORST (highest-severity) member,
        # computed independently of which occurrence is picked to illustrate it.
        c["group_priority"] = max(_occurrence_severity_key(x) for x in occs)
        # v93.37/v93.38: frequency of a WORDING is not the same thing as the severity of a
        # CLAIM, and picking the representative by "most common wording" first can hide a
        # rarer but more serious claim behind a frequently repeated mild one. Order instead
        # by: (1) severity of the occurrence itself: EVERY occurrence of a given claim TYPE
        # gets the same fixed claim_score by default (see GREEN_CLAIMS in app.py) UNLESS a
        # later per-occurrence adjustment (e.g. the named-certification-scheme risk downgrade)
        # changed it, so this now genuinely discriminates when it matters; (2) verifiability
        # (real source + enough quoted context); (3) how common that occurrence's own TRIGGER
        # PHRASE is within the cluster (matching what wording_distribution_text() actually
        # displays -- not full-sentence frequency, which is near-always 1 per occurrence since
        # sentences differ in surrounding detail even when they share the same trigger),
        # purely as a tiebreaker; (4) a fixed, content-derived tiebreak (source, text) so
        # crawl order can never decide.
        phrase_counts = Counter(trigger_phrase(x) for x in occs if trigger_phrase(x))
        def _selection_key(x, _pc=phrase_counts):
            # v101.5: of equally severe examples the one that shows a claim word shows the claim ("awarded four stars" does not)
            return (risk_rank(x), int(_is_annex_i(x)), _example_strength(x), float(x.get("claim_score") or 0), int(_shows_claim_word(x)),
                    int(_is_verifiable_occurrence(x)), _pc.get(trigger_phrase(x), 0),
                    claim_source(x), clean_text(claim_excerpt(x, 4000)).lower())
        rep = max(occs, key=_selection_key)
        # v93.38: a plain-language reason a reader can see on the card, matching whichever
        # criterion actually decided -- not a blanket "highest severity" claim when severity
        # was tied and verifiability or frequency actually broke the tie.
        rep_key = _selection_key(rep)
        severity = _occurrence_severity_key(rep)
        if all(_occurrence_severity_key(x) == severity for x in occs):
            if all(int(_is_verifiable_occurrence(x)) == rep_key[5] for x in occs):
                reason = "most common wording in this group" if len(occs) > 1 else "the only retained occurrence in this group"
            else:
                reason = "clearest sourced example in this group (exact passage and known source)"
        else:
            reason = "most severe occurrence in this group"
        rep["_selection_reason"] = reason
        c["representative"] = rep
        # v93.37/v93.38: "one dominant trigger phrase" is itself a false simplification when
        # two or more wordings are tied for most common -- a second reviewer caught this
        # exact case in our own worked example ("ecologisch" and "duurzaam" both occurred 6
        # times, "milieuvriendelijk" only 2, yet the cluster reported a single "dominant"
        # word). Keep the full distribution instead of collapsing it to one phrase.
        rep["_wording_distribution"] = phrase_counts.most_common()
    out.sort(key=lambda c: c["group_priority"], reverse=True)
    for c in out:
        rep = c["representative"]; occs = c["occurrences"]
        rep["_occurrence_count"] = len(occs)
        rep["_occurrence_sources"] = list(dict.fromkeys(claim_source(x) for x in occs))
        # v93.35: was truncated to the first ~120 chars before comparing, so two occurrences
        # sharing a long identical lead-in but differing later -- e.g. a different product, a
        # different percentage, or a negation added past the 120-char mark ("Product A is
        # carbon neutral." vs "Product B is NOT carbon neutral.") -- were wrongly treated as
        # the same wording, hiding exactly the kind of difference (a negation) this exists to
        # surface. Compare the full normalised claim text instead (already capped at 4000
        # chars by claim_excerpt, so this stays bounded).
        wordings = {clean_text(claim_excerpt(x, 4000)).lower() for x in occs}
        rep["_unique_wording_count"] = len(wordings)
        rep["_unique_source_count"] = len(rep["_occurrence_sources"])
    return out


def split_clusters(data):
    """(main, report, all_reports): the groups of claims of the website and other documents, then those of the reports. When every claim
    comes from reports, they are the main groups and the second list is empty."""
    main = cluster_claims(data, "main")
    report = cluster_claims(data, "report")
    if not main and report:
        return report, [], True
    return main, report, False


_REPORT_BLOCK_TITLE = "Annual reports, sustainability reports and policy documents"
_REPORT_BLOCK_NOTE = ("These documents are often written for investors, authorities and other stakeholders. Some follow reporting standards (such as the "
                      "ESRS under the CSRD) or are checked by an auditor, but that does not guarantee that every claim is correct. The consumer rules (EmpCo) "
                      "apply to them less directly, unless the claims are used to promote products or services. These claims count lighter. Each score is also worked out without them, and the higher result is kept; "
                      "the same wording on a consumer page is assessed there at full weight.")


def _all_reports_line():
    return [Paragraph("<b>All claims in this scan come from reports and policy documents:</b> read the result with more caution.", RS["tiny"]), Spacer(1, 2 * mm)]


def _all_reports_flow():
    return [Paragraph("<b>All claims in this scan come from reports and policy documents.</b> " + t(_REPORT_BLOCK_NOTE), RS["small"]), Spacer(1, 3 * mm)]


def _report_claims_flow(report_clusters, limit):
    """The claims of the reports, after those of the website and other documents."""
    if not report_clusters:
        return []
    flow = [section_title(_REPORT_BLOCK_TITLE + ": read with more caution"), Paragraph(t(_REPORT_BLOCK_NOTE), RS["small"]), Spacer(1, 2 * mm),
            _summary_claims_table(report_clusters, limit)]
    if len(report_clusters) > limit:
        flow += [Spacer(1, 2 * mm), Paragraph(f"{_n(len(report_clusters) - limit, 'more kind')} of claim from reports {'is' if len(report_clusters) - limit == 1 else 'are'} in the complete claims register.", RS["tiny"])]
    return flow


def occurrence_count_label(cluster, compact=False):
    """v93.34/v93.35/v93.38: renders the count suffix used next to a claim title. Earlier
    versions tried to also characterise HOW distinct the occurrences were ("same wording" /
    "N distinct claims") in this one short suffix -- but collapsing an entire wording
    distribution into either "all the same" or "all different" is itself misleading whenever
    wordings are tied or partially overlapping (see wording_distribution_text(), which now
    carries that detail properly on its own line in the claim card instead). This suffix is
    now just the plain count plus, where it differs, the unique-source count -- never "pages",
    since two occurrences can share one source_url without being two separate pages."""
    count = len(cluster["occurrences"])
    if count <= 1:
        return ""
    if compact:
        return f" · {count} passages"
    sources = cluster["representative"].get("_unique_source_count", count)
    source_note = f", {sources} source{'s' if sources != 1 else ''}" if sources and sources != count else ""
    return f" · {count} passages{source_note}"


def wording_distribution_text(cluster, max_terms=5, compact=False):
    """v93.38: shows the cluster's actual wording DISTRIBUTION ("ecologisch 6 · duurzaam 6 ·
    milieuvriendelijk 2") instead of collapsing it to one "dominant" phrase -- a second
    reviewer caught a real tied-count case in our own worked example (two wordings tied at 6
    occurrences each) that a single dominant-phrase label would have arbitrarily resolved to
    just one, silently hiding the tie. Shows at most max_terms, with a "+ N other wordings"
    tail for the rest; the full per-occurrence breakdown remains in the Full claim inventory
    appendix.

    v93.39: compact=True is for the "Top risk drivers" table, whose FLAGGED WORDING column is
    bounded_text()-truncated to ~42 chars -- the "+ N other wordings" tail routinely got cut
    mid-phrase there, leaving a dangling, meaningless "+." or "+ 1." Reported live. compact
    mode drops that fragile tail entirely and shows only a single term, so there is nothing
    left that can be truncated into nonsense; the full distribution is always on the detail
    card below."""
    dist = cluster["representative"].get("_wording_distribution") or []
    if not dist:
        return ""
    if compact:
        phrase, count = dist[0]
        more = len(dist) - 1
        return f"{phrase} ({count}/{sum(c for _, c in dist)})" + (f" +{more} more" if more > 0 else "")
    # v93.71: "ecologisch 6 · duurzaam 6" read as a raw frequency dump; written out as a plain
    # sentence a person would say ("'ecologisch' 6 times; 'duurzaam' 6 times").
    def _times(n):
        return "once" if n == 1 else "twice" if n == 2 else f"{n} times"
    shown = dist[:max_terms]
    text = "; ".join(f"‘{phrase}’ {_times(count)}" for phrase, count in shown)
    remaining = len(dist) - len(shown)
    if remaining > 0:
        text += f"; + {remaining} other wording{'s' if remaining != 1 else ''}"
    return text


def company_name(data):
    comp = data.get("company") or {}
    if isinstance(comp, dict):
        name = clean_text(comp.get("company") or comp.get("name"))
    else:
        name = clean_text(comp)
    # v98.5: a name of thousands of characters without a space made the page layout fail (LayoutError) and the user got no report at all. A very long
    # name is cut at 150 characters and a run of 40+ characters without a space gets break points.
    name = re.sub(r"(\S{40})(?=\S)", r"\1 ", name or "")
    if len(name) > 150:
        name = name[:147].rstrip() + "..."
    return name if name and name.lower() != "company reviewed" else "Company"


def _is_internal_document_scan(data):
    return str(data.get("assessment_type") or "").lower() == "internal_document" or bool(data.get("document_type"))


def metadata(data):
    pages_list, documents_list, inv_summary = scan_inventory_items(data)
    is_internal_doc = _is_internal_document_scan(data)
    confidence = data.get("confidence") or {}
    context = data.get("entity_context_indicator") or {}
    assessment = "Internal document scan" if is_internal_doc else "Website scan"
    reasons = confidence.get("reasons") or []
    # app.py's build_confidence() returns each reason as a lowercase phrase fragment (e.g.
    # "external public-source search was active"), meant to be read as a standalone bullet, not
    # already-capitalized sentences -- joining them as-is with ". " produced grammatically broken
    # mid-paragraph lowercase sentence starts ("...reviewed. external public-source search was
    # active. claim-level signals were detected.") in the rendered PDF on every scan with more
    # than one reason. Capitalize each fragment's first letter before joining.
    def _cap(s):
        s = clean_text(s).rstrip(".")
        return s[:1].upper() + s[1:] if s else s
    reason_text = ". ".join(_cap(x) for x in reasons if clean_text(x))
    if reason_text:
        reason_text += "."
    # v93.71: "9 page(s)/document(s) across 2 domain(s)" read as a system-generated count
    # dump rather than a sentence a person would write. Spelled out as plain English, and
    # pages/documents are now named separately since they aren't the same kind of thing.
    if is_internal_doc:
        # External code review: "1 document(s) reviewed" should read "1 document reviewed" --
        # the website-scan branch just below already pluralises "web page"/"document" properly;
        # this branch was the one spot that still used the literal "(s)" placeholder.
        n_docs = len(documents_list)
        coverage = f"{n_docs} document{'s' if n_docs != 1 else ''} reviewed" if documents_list else "Coverage not available"
    else:
        domains = int(inv_summary.get("domains_reviewed") or 0)
        pages_only, docs_only, reports = split_report_sources(pages_list, documents_list)
        if pages_only or docs_only or reports:
            coverage = f"{_count_parts(len(pages_only), len(docs_only), reports, 'web page')} reviewed across {domains} domain{'s' if domains != 1 else ''}"
        else:
            coverage = "Coverage not available"
        reading = (data.get("ai_review") or {}).get("status")
        if reading in ("done", "partial"):
            coverage += " · read by fixed rules and an AI model" + (" (AI reading incomplete)" if reading == "partial" else "")
        elif reading in ("failed", "skipped"):
            coverage += " · fixed rules only: the AI reading did not run"
    return {
        "source": clean_text(data.get("source_label") or data.get("original_url") or "Reviewed material"),
        "date": clean_text(data.get("analysis_date") or "")[:10],
        "assessment": assessment,
        "coverage": coverage,
        "confidence": clean_text(confidence.get("level") or "Not assessed"),
        "confidence_reason": bounded_text(reason_text or "Confidence reflects source access, coverage and external-search availability.", 210),
        "entity_level": clean_text(context.get("level") or "Not assessed"),
        "entity_note": bounded_text(context.get("note") or "Entity context is shown separately from claim risk.", 145),
    }


def reliability_warning(data):
    warning = clean_text(data.get("data_reliability_warning") or (data.get("confidence") or {}).get("reliability_warning"))
    if warning:
        return warning
    if _is_internal_document_scan(data):
        # No website crawl/fetch diagnostics apply to a standalone internal-document scan.
        return ""
    diag = data.get("crawl_diagnostics") or {}
    attempted = int(diag.get("pages_attempted") or 0)
    failed = int(diag.get("pages_failed") or 0)
    thin = int(diag.get("pages_thin") or 0)
    fallback = int(diag.get("pages_retrieved_via_fallback") or 0)
    pages_list, documents_list, _ = scan_inventory_items(data)
    pages = len(pages_list) + len(documents_list)
    caution = "A low risk score from this scan may reflect limited access to the site's content, not necessarily a genuine absence of risky claims."
    if attempted and failed / max(1, attempted) > .25:
        return f"{failed} of {attempted} page fetches failed. {caution}"
    if pages < 3:
        return f"Only {_n(pages, 'relevant company page')} could be reviewed. {caution}"
    if thin:
        return f"{_n(thin, 'reviewed page')} returned unusually little text. {caution}"
    if fallback:
        return f"{_n(fallback, 'reviewed page')} needed a fallback way to read the text. {caution}"
    return ""


def external_signals(data, limit=2):
    """Returns (shown, total_retained). total_retained is the full count of sources that
    passed every filter below, before slicing to `limit` -- external review (ChatGPT): the
    report never disclosed how many external sources were actually retained versus how many
    were displayed, so a reader had no way to tell "these are the only 2 that exist" from
    "these are 2 of 11 we found room for"."""
    ext = data.get("external_research") or {}
    green_rows = (ext.get("green") or {}).get("targeted_negative_sources") or []
    social_rows = (ext.get("social") or {}).get("targeted_negative_sources") or []
    legacy_rows = ext.get("targeted_negative_sources") or []
    # v84: was green-then-social sequential, so once `limit` was reached from green sources
    # alone, social coverage could be entirely absent from the report even when real social
    # sources existed and were retained. Alternate the two, mirroring the same fairness fix
    # already applied to the live frontend's renderExternal().
    rows = []
    for i in range(max(len(green_rows), len(social_rows))):
        if i < len(green_rows): rows.append(green_rows[i])
        if i < len(social_rows): rows.append(social_rows[i])
    rows += legacy_rows
    unique, seen = [], set()
    for item in rows:
        if not isinstance(item, dict):
            continue
        if str(item.get("review_status") or "").lower().startswith("candidate"):
            continue
        # V69 safety gate: the report displays only signals that passed the backend's
        # explicit negative-polarity classifier. Positive or neutral articles are omitted.
        if str(item.get("polarity") or "").lower() != "negative":
            continue
        key = item.get("url") or item.get("title")
        if not key or key in seen:
            continue
        seen.add(key)
        unique.append(item)
    return unique[:limit], len(unique)


def reviewed_sources(data, limit=3):
    pages = list((data.get("report") or {}).get("pages_reviewed") or [])
    out = []
    for value in pages:
        text = clean_text(value)
        if not text:
            continue
        if text.startswith("http"):
            parsed = urlparse(text)
            domain = parsed.netloc.replace("www.", "")
            filename = parsed.path.rsplit("/", 1)[-1]
            label = domain if not filename else f"{domain} · {filename}"
        else:
            label = text
        label = bounded_text(label, 82)
        if label not in out:
            out.append(label)
        if len(out) >= limit:
            break
    return out



def scan_inventory_items(data):
    inventory=data.get("scan_inventory") or {}
    pages=list(inventory.get("website_pages") or [])
    documents=list(inventory.get("documents") or [])
    if pages or documents:
        return pages, documents, inventory.get("summary") or {}
    # Backward-compatible fallback for older scan payloads.
    fallback=[]
    for value in (data.get("report") or {}).get("pages_reviewed") or []:
        url=clean_text(value)
        if not url: continue
        low=url.lower().split("?",1)[0]
        fallback.append({
            "name": claim_source({"source_label":url}),
            "url":url,
            "source_type":"Document / PDF" if low.endswith(".pdf") else "Website page",
            "document_type":"PDF document" if low.endswith(".pdf") else "Website page",
        })
    pages=[x for x in fallback if x.get("source_type")=="Website page"]
    documents=[x for x in fallback if x.get("source_type")!="Website page"]
    domains={urlparse(clean_text(x.get("url"))).netloc.replace("www.","") for x in fallback if urlparse(clean_text(x.get("url"))).netloc}
    return pages,documents,{"website_pages_reviewed":len(pages),"documents_reviewed":len(documents),"domains_reviewed":len(domains),"reviewed_total":len(fallback)}


def split_report_sources(pages, documents):
    """(website pages, other documents, reports and policy documents): the reports are listed apart, after the rest (v101.26)."""
    reports = [x for x in list(pages) + list(documents) if x.get("report_document")]
    return [x for x in pages if not x.get("report_document")], [x for x in documents if not x.get("report_document")], reports


def _count_parts(n_pages, n_docs, reports, page_word):
    n_download = sum(1 for x in reports if x.get("download_page"))
    n_reports = len(reports) - n_download
    parts = []
    if n_pages:
        parts.append(f"{n_pages} {page_word}{'s' if n_pages != 1 else ''}")
    if n_docs:
        parts.append(f"{n_docs} document{'s' if n_docs != 1 else ''}")
    if n_reports:
        parts.append(f"{n_reports} report{'s' if n_reports != 1 else ''} or policy document{'s' if n_reports != 1 else ''}")
    if n_download:
        parts.append(f"{n_download} download page{'s' if n_download != 1 else ''} of a report")
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]


def inventory_source_label(item, max_chars=72):
    url=clean_text(item.get("url") or "")
    name=clean_text(item.get("name") or "")
    prefix="DOC" if item.get("source_type")!="Website page" else "PAGE"
    if url.startswith("http"):
        parsed=urlparse(url)
        domain=parsed.netloc.replace("www.","")
        path=(parsed.path or "").strip("/")
        path_label=path.rsplit("/",1)[-1].replace("-"," ").replace("_"," ") if path else "homepage"
        label=f"{prefix} - {domain} - {path_label}"
    else:
        label=f"{prefix} - {name or url or 'reviewed source'}"
    status=clean_text(item.get("analysis_status") or "")
    if status:
        label=f"{label} - {status}"
    return bounded_text(label,max_chars)


def _pluralize_claim_area(label):
    """claim_title() returns a claim-TYPE name in its singular catalog form (e.g. "Generic
    environmental claim") -- correct as an individual card's title, but wrong when the same
    name is used to list "areas of concern" spanning multiple findings, where English requires
    the plural ("...are Generic environmental claims, Human-rights / labour-rights claims and
    ..."). Pluralizes only the label's last word, which is always the noun the label is
    naming ("claim", or the rare non-"claim" label such as "green benefit")."""
    words = label.split(" ")
    last = words[-1]
    low = last.lower()
    if low.endswith(("s", "x", "z", "ch", "sh")):
        plural = last + "es"
    elif low.endswith("y") and len(last) > 1 and low[-2] not in "aeiou":
        plural = last[:-1] + "ies"
    else:
        plural = last + "s"
    words[-1] = plural
    return " ".join(words)


def _joined_areas(types):
    types = [_pluralize_claim_area(t) for t in types]
    if not types:
        return ""
    if len(types) == 1:
        return types[0]
    if len(types) == 2:
        return f"{types[0]} and {types[1]}"
    return ", ".join(types[:-1]) + f" and {types[-1]}"


def other_occurrence_excerpts(cluster, max_items=2, max_chars=115):
    """v93.34: show a couple of the OTHER distinct claim wordings within this cluster, not
    just the single representative excerpt, so the reader sees the actual spread of evidence
    behind a double-digit occurrence count instead of one example standing in for all of it.
    Returns nothing when every occurrence shares the same wording -- repeating an identical
    quote adds no information (see occurrence_count_label's "same wording" case instead).
    v93.35: compares the FULL normalised claim text (previously truncated to ~120 chars,
    which could treat two occurrences sharing a long identical lead-in but differing later --
    e.g. a negation added past that point -- as the same wording).
    v93.38: a second reviewer pointed out that "Also:" candidates should be chosen for what
    they ADD -- a different wording, product/company context, legal classification, or a
    qualification the main example lacks -- not just any different sentence, and that a
    candidate's own risk/legal-basis assessment must not silently inherit the representative's
    if it actually differs (e.g. one occurrence downgraded by the named-certification-scheme
    check while others in the cluster were not). Candidates whose risk or legal-basis category
    differ from the representative's are surfaced first, since that is the clearest, most
    checkable kind of "adds something new"."""
    rep = cluster["representative"]
    rep_class = (claim_risk(rep), str(rep.get("legal_basis_category") or "").lower())
    seen = {clean_text(claim_excerpt(rep, 4000)).lower()}
    candidates = []
    for occ in cluster["occurrences"]:
        if occ is rep:
            continue
        norm = clean_text(claim_excerpt(occ, 4000)).lower()
        if norm in seen:
            continue
        seen.add(norm)
        candidates.append(occ)
    candidates.sort(key=lambda occ: (claim_risk(occ), str(occ.get("legal_basis_category") or "").lower()) == rep_class)
    return candidates[:max_items]


def compact_action(action, company):
    # v93.61: this used to check the title for a handful of keywords FIRST and, on any match,
    # always show a generic canned sentence -- the backend's real, specific action text
    # (action/description) was only ever used as a fallback for the rare title that matched
    # none of them. Since a title virtually always contains one of these common words, the
    # real text was routinely discarded. The real text is now the primary source; the generic
    # templates only apply when there genuinely is none.
    title = clean_text(action.get("title") or "Priority action")
    raw = clean_text(action.get("action") or action.get("description") or "")
    if raw:
        # External code review, visually confirmed: the first two actions on a live report both
        # ended with "..." right where the concrete instruction belongs. 155 chars is tighter
        # than almost every real action sentence app.py's build_green_social_actions() produces
        # -- even the SHORTEST fixed templates (no dynamic claim-type/wording lists at all) run
        # 140-200 chars on their own, so truncation routinely fired on ordinary, not just
        # worst-case, input. This table's cell spans nearly the full content width and already
        # wraps across lines (see actions_table()'s colWidths and claim-count rows elsewhere in
        # this file wrapping similarly), so there is room for a longer, still-complete sentence.
        return title, bounded_text(raw, 260)
    low = title.lower()
    if "green" in low or "empco" in low:
        return title, "Review exact consumer-facing wording and confirm scope, methodology, evidence, verification basis and limitations before reuse."
    if "social" in low:
        return title, "Document stakeholder scope, KPIs, workforce or audit evidence, grievance and remedy arrangements, and clear limitations."
    if "forced" in low or "supplier" in low:
        return title, "Document product and supplier traceability, risk assessment, mitigation, grievance, remediation and response readiness."
    if "evidence file" in low or "evidence" in low:
        return title, "Create one evidence file per claim with approved wording, source, owner, evidence link, review status and next review date."
    return title, "Assign an owner, evidence file, review status and completion date."


def _plain_entity_match(raw):
    """v93.64: the raw entity_match value is an internal label from app.py's
    entity_match_details() -- e.g. "Direct - target named in title, target named in URL" --
    written for debugging, not for a report reader. Renders the same underlying fact in plain
    language instead of surfacing that internal string verbatim."""
    text = clean_text(raw)
    if not text:
        return "Not verified"
    low = text.lower()
    if low.startswith("direct"):
        return "Yes — clearly about this company"
    if low.startswith("rejected") or low.startswith("not verified"):
        return "Not verified"
    return "Not verified"


def _regulatory_basis_text(data):
    """v93.62: this text previously named both regulations with no applicability date at all,
    which a second reviewer flagged as imprecise -- EmpCo only becomes applicable from 27
    September 2026, and the Forced Labour Regulation's product-import ban only from 14
    December 2027, so a scan performed before either date should be framed as assessing
    readiness for a standard that is about to apply, not as a finding under a rule already in
    force. Both dates are stated as plain facts regardless of when the scan ran (so this stays
    correct after either date has passed); the "not yet applicable" framing is added only for
    a scan whose analysis_date genuinely precedes it."""
    analysis_date = clean_text(data.get("analysis_date") or "")[:10]
    empco_note = ("EmpCo becomes applicable from 27 September 2026; this scan, performed before that date, assesses "
        "claims against the substantiation standard EmpCo will require, as readiness preparation rather than a "
        "finding under a rule already in force") if (analysis_date and analysis_date < "2026-09-27") else \
        "applicable from 27 September 2026 for consumer-facing environmental and selected social claims"
    flr_note = ("its ban on placing goods made with forced labour on the EU market applies only from 14 December "
        "2027; a general supplier-conduct claim alone is not treated here as a forced-labour finding under that "
        "not-yet-applicable ban") if (analysis_date and analysis_date < "2027-12-14") else \
        "its ban on placing goods made with forced labour on the EU market, applicable from 14 December 2027"
    # The "as the forced-labour and supply-chain assurance lens" clause describes the
    # REGULATION itself and must always attach to it directly -- it previously trailed after
    # flr_note's own, already-complete sentence (the not-yet-applicable branch ends in "...that
    # not-yet-applicable ban"), producing a dangling, ungrammatical final clause. Reported live:
    # "...under that not-yet-applicable ban, as the forced-labour and supply-chain assurance
    # lens." An em dash now separates the two for either branch.
    return (f'The EU Empowering Consumers Directive (“EmpCo”, Directive (EU) 2024/825), {empco_note}; '
        f'the EU Forced Labour Regulation (Regulation (EU) 2024/3015) is used here for what you say about forced labour '
        f'and your suppliers — {flr_note}.')


def _assessment_scope_text(data):
    """v93.71: a report named e.g. "Lidl" that quotes both a national site and group-level
    material under a single European regulatory lens needs an explicit statement of what was
    actually assessed -- a domain match alone doesn't establish the entity, market or
    audience. Names the entity, the reviewed domain and, where known, the audience the
    material addresses."""
    company = company_name(data)
    source = clean_text(data.get("original_url") or data.get("source_label") or "")
    host = ""
    if source:
        parsed = urlparse(source if "://" in source else f"//{source}")
        host = (parsed.hostname or "").removeprefix("www.")
    audience = clean_text((data.get("document_audience") or {}).get("audience") or "")
    scope = f"Assessed: {company}"
    if host:
        scope += f" ({host})"
    if audience:
        scope += f" — {audience[:1].lower()}{audience[1:]}"
    scope += ". Other markets, brands, group entities or languages are covered only where directly quoted in a finding above."
    return scope


def _int_or(summary, key, default):
    value = summary.get(key)
    return int(value) if value is not None else default


def _methodology_access_note(data):
    """v93.61: this text used to be a hardcoded, unconditional claim that some pages "could
    not be reached at all" -- shown even on a scan where every page was fetched cleanly.
    Derive the actual access caveat from the same crawl_diagnostics already used by
    reliability_warning(), so the methodology text only claims what actually happened on
    this scan."""
    if _is_internal_document_scan(data):
        return "Only the text actually reviewed supports the findings above."
    diag = data.get("crawl_diagnostics") or {}
    attempted = int(diag.get("pages_attempted") or 0)
    failed = int(diag.get("pages_failed") or 0)
    thin = int(diag.get("pages_thin") or 0)
    fallback = int(diag.get("pages_retrieved_via_fallback") or 0)
    parts = []
    if failed:
        parts.append(f"{failed} of {attempted} page fetch(es) failed" if attempted else f"{failed} page fetch(es) failed")
    if thin:
        parts.append(f"{_n(thin, 'page')} returned unusually little text")
    if fallback:
        parts.append(f"{_n(fallback, 'page')} needed a fallback way to read the text")
    if not parts:
        return "Every reviewed page or document was successfully read; only the text actually reviewed supports the findings above."
    return "; ".join(parts).capitalize() + " — only the text actually reviewed supports the findings above."


def _fit_text_to_width(text, font, size, max_width):
    if stringWidth(text, font, size) <= max_width:
        return text
    ellipsis = "…"
    while text and stringWidth(text + ellipsis, font, size) > max_width:
        text = text[:-1].rstrip()
    return (text + ellipsis) if text else ellipsis


def _no_findings_placeholder(data):
    """External review (ChatGPT): the zero-findings placeholder card used to hardcode
    risk="Low", which risk_color() renders as a solid GREEN pill -- indistinguishable from a
    genuine, explicitly-established low-risk result. That is only honest when the scan
    actually had enough material to support it; when coverage was limited (see
    reliability_warning(), already computed from the same crawl_diagnostics), "we found
    nothing" only means "we found nothing in the little we could review", which must read as
    neutral/uncertain, not as a positive result. Also distinguishes the wording from a
    definitive "no claim exists" -- neither case asserts more than the scan actually
    established."""
    if reliability_warning(data):
        risk = "Not assessed"
        claim_text = ("We could not find a sustainability claim needing attention in the material we were able to "
                       "review. Coverage was limited (see the data reliability note on this page), so this does not "
                       "confirm the absence of risky wording elsewhere.")
        why_flagged = "Coverage was limited, so this result reflects only the material actually reviewed, not a completed check of the company's full communications."
    else:
        risk = "Low"
        claim_text = "No material sustainability claim was retained in the reviewed material."
        why_flagged = "No material wording issue was retained in this first-pass screening."
    return {"representative": {"claim_type": "No material claim signal retained", "risk": risk, "claim_text": claim_text,
        "why_flagged": why_flagged, "evidence_needed": ["Maintain claim-specific evidence and approval records"],
        "suggested_rewrite": "Continue using precise wording supported by current evidence."}, "occurrences": []}


def _page_count(pdf_bytes):
    try:
        from pypdf import PdfReader
        return len(PdfReader(io.BytesIO(pdf_bytes)).pages)
    except Exception:
        return None


# ---------------------------------------------------------------------------------------------------------------------
# v101.0 layout. The reader wants to see at a glance: which wording is a problem, why, and what to write instead.
# Page 1 is a dashboard, every claim group gets its own card (problem -> better wording -> proof), AI passages are
# grouped by type with one suggested wording per type, and the lists and methodology come last.
# RS are the styles of this report only; ST above stays as it is for the batch summary report.
# ---------------------------------------------------------------------------------------------------------------------

R_MARGIN_X = 16 * mm
R_MARGIN_TOP = 18 * mm
R_MARGIN_BOTTOM = 18 * mm
R_W = PAGE_W - 2 * R_MARGIN_X
_FRAME_PAD = 6            # SimpleDocTemplate's frame padding

INK = colors.HexColor("#0F1A38")
TEXT = colors.HexColor("#27314D")
SOFT = colors.HexColor("#4F5973")
LINE = colors.HexColor("#E1E6F0")
PANEL = colors.HexColor("#F4F6FB")
ACCENT = colors.HexColor("#2457E6")
FIX_BG = colors.HexColor("#E8F7EF")
FIX = colors.HexColor("#08703F")
QUOTE_BG = colors.HexColor("#FFF7E3")
MARK = "#FFE066"

try:
    from reportlab.lib.fonts import addMapping
    for _family in (DISPLAY_REGULAR, DISPLAY_MEDIUM, DISPLAY_BOLD):
        if _family.startswith("Manrope"):
            for _b, _i, _name in ((0, 0, _family), (1, 0, DISPLAY_BOLD), (0, 1, _family), (1, 1, DISPLAY_BOLD)):
                addMapping(_family, _b, _i, _name)
    _GLYPHS = pdfmetrics.getFont(DISPLAY_REGULAR).face.charToGlyph if DISPLAY_REGULAR.startswith("Manrope") else None
except Exception:
    _GLYPHS = None


def _rs(name, **kwargs):
    base = dict(fontName=DISPLAY_REGULAR, fontSize=10.2, leading=15.2, textColor=TEXT)
    base.update(kwargs)
    return ParagraphStyle("r_" + name, **base)


RS = {
    "body": _rs("body"),
    "body_ink": _rs("body_ink", textColor=INK),
    "small": _rs("small", fontSize=8.8, leading=12.6, textColor=SOFT),
    "tiny": _rs("tiny", fontSize=7.8, leading=10.4, textColor=SOFT),
    "kicker": _rs("kicker", fontName=DISPLAY_BOLD, fontSize=8.6, leading=11, textColor=ACCENT, spaceAfter=3),
    "h1": _rs("h1", fontName=DISPLAY_BOLD, fontSize=22, leading=27, textColor=INK, spaceAfter=4),
    "section": _rs("section", fontName=DISPLAY_BOLD, fontSize=11.4, leading=15, textColor=INK, spaceBefore=9, spaceAfter=5),
    "lead": _rs("lead", fontName=DISPLAY_BOLD, fontSize=17, leading=22, textColor=INK),
    "title": _rs("title", fontName=DISPLAY_BOLD, fontSize=13.2, leading=17, textColor=INK),
    "item": _rs("item", fontName=DISPLAY_BOLD, fontSize=10.4, leading=14, textColor=INK),
    "quote": _rs("quote", fontSize=12.2, leading=18, textColor=INK),
    "quote_s": _rs("quote_s", fontSize=10.2, leading=15, textColor=INK),
    "fix": _rs("fix", fontSize=10.8, leading=16.4, textColor=INK),
    "label": _rs("label", fontName=DISPLAY_BOLD, fontSize=8.6, leading=11.5, textColor=INK),
    "tile_label": _rs("tile_label", fontName=DISPLAY_BOLD, fontSize=7.8, leading=10, textColor=SOFT),
    "tile_num": _rs("tile_num", fontName=DISPLAY_BOLD, fontSize=30, leading=34, textColor=INK),
    "th": _rs("th", fontName=DISPLAY_BOLD, fontSize=8.2, leading=11, textColor=WHITE),
    "td": _rs("td", fontSize=8.8, leading=12.4),
    "td_ink": _rs("td_ink", fontSize=8.8, leading=12.4, textColor=INK),
}


def font_safe(value) -> str:
    """Quotes come from websites and can hold symbols the report font cannot draw (check marks, bullets): leave them out
    instead of printing empty boxes."""
    text = clean_text(value)
    if _GLYPHS is None:
        return text
    return clean_text("".join(c for c in text if ord(c) in _GLYPHS or c.isspace()))


def t(value) -> str:
    return esc(font_safe(value))


def _hex(color):
    return "#" + color.hexval()[2:]


def _box(rows, widths, *commands, pad=(0, 0, 0, 0), **kwargs):
    """A table with the given paddings (left, right, top, bottom) and extra style commands."""
    table = Table(rows, colWidths=widths, **kwargs)
    style = [("LEFTPADDING", (0, 0), (-1, -1), pad[0]), ("RIGHTPADDING", (0, 0), (-1, -1), pad[1]),
             ("TOPPADDING", (0, 0), (-1, -1), pad[2]), ("BOTTOMPADDING", (0, 0), (-1, -1), pad[3]), ("VALIGN", (0, 0), (-1, -1), "TOP")]
    table.setStyle(TableStyle(style + list(commands)))
    return table


class _Chip(Flowable):
    """A filled round number."""

    def __init__(self, label, fill=None, size=7.2 * mm):
        Flowable.__init__(self)
        self.label, self.fill, self.size = str(label), fill or INK, size
        self.width = self.height = size

    def wrap(self, availWidth, availHeight):
        return (self.size, self.size)

    def draw(self):
        c = self.canv
        c.saveState()
        c.setFillColor(self.fill)
        c.circle(self.size / 2.0, self.size / 2.0, self.size / 2.0, stroke=0, fill=1)
        c.setFillColor(WHITE)
        size = self.size * 0.46 if len(self.label) < 3 else self.size * 0.36
        c.setFont(DISPLAY_BOLD, size)
        c.drawCentredString(self.size / 2.0, self.size / 2.0 - size * 0.35, self.label)
        c.restoreState()


class _Tick(Flowable):
    """An empty tick box for the proof checklist (the font has no box character)."""
    def __init__(self):
        Flowable.__init__(self)
        self.width = self.height = 3.4 * mm

    def wrap(self, availWidth, availHeight):
        return (self.width, self.height)

    def draw(self):
        c = self.canv
        c.saveState()
        c.setStrokeColor(FIX)
        c.setLineWidth(1.1)
        c.rect(0.5, 0, self.width - 1, self.height - 1, stroke=1, fill=0)
        c.restoreState()


class _Gauge(Flowable):
    """0-100 bar in four bands with a marker at the score."""

    def __init__(self, score, width):
        Flowable.__init__(self)
        self.score, self.width, self.height = score, width, 4.4 * mm

    def wrap(self, availWidth, availHeight):
        return (self.width, self.height)

    def draw(self):
        c = self.canv
        c.saveState()
        quarter = self.width / 4.0
        rated = isinstance(self.score, (int, float))
        for index, color in enumerate((GREEN, AMBER, RED, colors.HexColor("#A8221A"))):
            c.setFillColor(color if rated else LINE)
            c.rect(index * quarter, 1.2 * mm, quarter - 0.6, 1.8 * mm, stroke=0, fill=1)
        if rated:
            x = max(1.4 * mm, min(self.width - 1.4 * mm, self.width * float(self.score) / 100.0))
            c.setFillColor(INK)
            c.setStrokeColor(WHITE)
            c.setLineWidth(1.2)
            c.circle(x, 2.1 * mm, 1.8 * mm, stroke=1, fill=1)
        c.restoreState()


class _Masthead(Flowable):
    """The full-width title band of page 1."""

    def __init__(self, data):
        Flowable.__init__(self)
        self.data, self.width, self.height = data, R_W, 29 * mm

    def wrap(self, availWidth, availHeight):
        return (self.width, self.height)

    def draw(self):
        c = self.canv
        meta = metadata(self.data)
        c.saveState()
        top = self.height + R_MARGIN_TOP + _FRAME_PAD
        c.setFillColor(INK)
        c.rect(-R_MARGIN_X, 0, PAGE_W, top, stroke=0, fill=1)
        c.setFillColor(ACCENT)
        c.rect(-R_MARGIN_X, 0, PAGE_W, 1.4 * mm, stroke=0, fill=1)
        c.setFillColor(colors.HexColor("#9DB4FF"))
        c.setFont(DISPLAY_BOLD, 8.6)
        c.drawString(0, top - 10 * mm, "DURABLY SUSTAINABILITY CLAIMS RISK SCAN")
        c.setFillColor(colors.HexColor("#C9D2EE"))
        c.setStrokeColor(colors.HexColor("#C9D2EE"))
        draw_collaboration_right(c, self.width, top - 10 * mm, DISPLAY_REGULAR, 8.2, relative=1)
        name = font_safe(company_name(self.data))
        size = 30.0
        while size > 17 and stringWidth(name, DISPLAY_BOLD, size) > self.width:
            size -= 1
        c.setFillColor(WHITE)
        c.setFont(DISPLAY_BOLD, size)
        c.drawString(0, top - 23.5 * mm, _fit_text_to_width(name, DISPLAY_BOLD, size, self.width))
        c.setFillColor(colors.HexColor("#E4E9FA"))
        c.setFont(DISPLAY_REGULAR, 9.2)
        source = re.sub(r"^https?://", "", font_safe(meta["source"])).rstrip("/")
        line = "  ·  ".join(x for x in (_fit_text_to_width(source, DISPLAY_REGULAR, 9.2, self.width * .55), _long_date(meta["date"]), meta["assessment"]) if x)
        c.drawString(0, 11 * mm, _fit_text_to_width(line, DISPLAY_REGULAR, 9.2, self.width))
        c.setFillColor(colors.HexColor("#B7C2E6"))
        # v101.32: a long coverage line gets a smaller letter, then loses its end; the confidence is always readable
        confidence, size = f'  ·  Confidence: {meta["confidence"]}', 9.2
        while size > 7.8 and stringWidth(meta["coverage"] + confidence, DISPLAY_REGULAR, size) > self.width:
            size -= .2
        c.setFont(DISPLAY_REGULAR, size)
        room = self.width - stringWidth(confidence, DISPLAY_REGULAR, size)
        c.drawString(0, 5.8 * mm, _fit_text_to_width(meta["coverage"], DISPLAY_REGULAR, size, room) + confidence)
        c.restoreState()


def _long_date(value):
    match = re.match(r"(\d{4})-(\d{2})-(\d{2})", value or "")
    if not match or not 1 <= int(match.group(2)) <= 12:
        return value or ""
    months = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")
    return f"{int(match.group(3))} {months[int(match.group(2)) - 1]} {match.group(1)}"


def section_title(text):
    return Paragraph(esc(text.upper()), RS["section"])


def page_heading(kicker, title, intro=""):
    flow = [Paragraph(esc(kicker.upper()), RS["kicker"]), Paragraph(esc(title), RS["h1"])]
    if intro:
        flow.append(Paragraph(esc(intro), RS["body"]))
    flow.append(Spacer(1, 5 * mm))
    return flow


def plain_why(claim, max_chars=420):
    """The reason without the internal "EmpCo risk:" prefix, as a normal sentence."""
    text = re.sub(r"^(EmpCo risk|Social-claim risk|UCPD risk):\s*", "", why_text(claim, max_chars))
    return text[:1].upper() + text[1:]


def verdict_status(claim):
    if str(claim.get("legal_basis_category") or "").lower() == "prohibited":
        return "Wording like this is on the EU list of banned commercial practices."
    return "Wording like this can mislead unless it is specific and backed by proof."


def summary_box(data, clusters):
    """The verdict: one headline and one or two plain sentences that are specific to this scan."""
    inconclusive = bool(data.get("result_inconclusive"))
    details = []
    if clusters:
        top = clusters[0]["representative"]
        lead = ("We found 1 kind of claim that needs clearer wording or proof." if len(clusters) == 1
                else f"We found {len(clusters)} kinds of claims that need clearer wording or proof.")
        phrase = trigger_phrase(top)
        count = len(clusters[0]["occurrences"])
        wording = f"“{phrase}”" if phrase else f"“{bounded_text(claim_excerpt(top, 90), 90)}”"
        kind = plain_title(top)
        details.append(f"Most urgent: {kind[:1].lower() + kind[1:]}s such as {wording} ({count} passages)." if count > 1
                       else f"Most urgent: the {kind[:1].lower() + kind[1:]} {wording}.")
        details.append(verdict_status(top))
    else:
        lead = "We found no claim that needs clearer wording or stronger evidence."
        details.append("This covers the material reviewed, not everything the company publishes.")
    unclear = _verify_block(data)[1]     # the same figure as in the "To verify" section
    if unclear:     # page 1 must not read as "nothing else to look at"
        if not clusters:
            lead = "No claim is clear enough to rate, but some passages need your check."
            details = []
        details.append(f"{unclear} more passage{'s are' if unclear != 1 else ' is'} not clear enough to rate. "
                       f"{'They are' if unclear != 1 else 'It is'} listed under “To verify” and {'do' if unclear != 1 else 'does'} not count in the score.")
    if inconclusive and not clusters:
        lead = "This scan is inconclusive."
        cause = clean_text(data.get("inconclusive_cause") or "")
        details = ["Too little of the website could be read, and no claim was found in the part that could." + (f" {cause}" if cause else "")
                   + " Please run the scan again or upload the relevant documents."]
    stack = [Paragraph(esc(lead), RS["lead"]), Spacer(1, 2.4 * mm), Paragraph(t(" ".join(details)), RS["body"])]
    fallback = clean_text(data.get("fallback_note") or "")
    if fallback:
        # shown only when it is not certain that the right company or source was read
        note = Paragraph(t(bounded_text(fallback, 170)), RS["small"])
        return _box([[stack, note]], [R_W * .72, R_W * .28], ("BACKGROUND", (-1, 0), (-1, 0), PANEL), ("LEFTPADDING", (-1, 0), (-1, 0), 8),
                    pad=(0, 8, 2, 2))
    return _box([[stack]], [R_W], pad=(0, 0, 2, 2))


def score_card(label, value, risk, note="", card_width=None):
    risk_col = risk_color(risk)
    card_width = card_width or (R_W / 3 - 6)
    inner = card_width - 18
    number = (f'<font color="{_hex(risk_col)}">{esc(value)}</font><font size="10" color="{_hex(SOFT)}"> /100</font>'
              if isinstance(value, (int, float)) else esc(value))
    rows = [[Paragraph(esc(label.upper()), RS["tile_label"])], [Paragraph(number, RS["tile_num"])],
            [Paragraph(f'<font color="{_hex(risk_col)}"><b>{esc(risk)} risk</b></font>' if str(risk) in ("Low", "Medium", "High", "Very high")
                       else f'<font color="{_hex(risk_col)}"><b>{esc(risk)}</b></font>', RS["item"])],
            [_Gauge(value, inner)]]
    if note:
        rows.append([Paragraph(esc(bounded_text(note, 115)), RS["tiny"])])
    return _box([[_box(rows, [inner], pad=(0, 0, 1.5, 1.5))]], [card_width], ("BACKGROUND", (0, 0), (-1, -1), PANEL),
                ("LINEABOVE", (0, 0), (-1, 0), 3.2, risk_col), pad=(9, 9, 8, 8))


def score_row(data):
    column = R_W / 3
    inconclusive = bool(data.get("result_inconclusive"))
    if inconclusive:
        # only the fixed baseline was computed (too little of the site could be read, no claim found): no number, no risk colour
        values = [("—", "Inconclusive")] * 3
        note = "Too little of the site could be read to rate it."
    else:
        values = [(data.get("global_score", data.get("overall_score", "—")), data.get("global_risk", data.get("overall_risk", "Not assessed"))),
                  (data.get("green_score", "—"), data.get("green_risk", "Not assessed")),
                  (data.get("social_score", "—"), data.get("social_risk", "Not assessed"))]
        note = ""
    labels = ("Overall claims risk", "Green claims risk", "Social claims risk")
    cards = [score_card(label, value, risk, note=note, card_width=column - 5) for label, (value, risk) in zip(labels, values)]
    return _box([cards], [column] * 3, ("ALIGN", (1, 0), (1, 0), "CENTER"), ("ALIGN", (2, 0), (2, 0), "RIGHT"))


def entity_context_bar(data):
    """Sector, narrative context and retained external signals. Deliberately not a fourth score card: it says nothing about
    which company was identified."""
    ctx = data.get("entity_context_indicator") or {}
    level = clean_text(ctx.get("level") or "Not assessed")
    note = clean_text(ctx.get("note") or "")
    left = Paragraph(f'<b>COMPANY CONTEXT</b><br/><font color="{_hex(risk_color(level))}"><b>{esc(level)}</b></font>', RS["label"])
    right = Paragraph(t(bounded_text(note, 260)) if note else "No additional context-signal note.", RS["small"])
    return _box([[left, right]], [R_W * .27, R_W * .73], ("BACKGROUND", (0, 0), (-1, -1), PANEL), pad=(9, 9, 7, 7))


def _notice(title, body_html, color, background):
    return _box([[Paragraph(f'<b>{esc(title)}</b><br/>{body_html}', RS["small"])]], [R_W], ("BACKGROUND", (0, 0), (-1, -1), background),
                ("LINEBEFORE", (0, 0), (0, -1), 3.2, color), pad=(11, 10, 7, 8))


def reliability_panel(data):
    warning = reliability_warning(data)
    return _notice("DATA RELIABILITY", t(warning), AMBER, AMBER_SOFT) if warning else None


def scope_panel(data):
    """Market, language and audience of this scan, and what was left unassessed."""
    notes = [clean_text(n) for n in (data.get("scope_notes") or []) if clean_text(n)]
    return _notice("SCOPE OF THIS SCAN", "<br/>".join(t(n) for n in notes), ACCENT, PANEL) if notes else None


def _highlight(claim, max_chars):
    """The quoted wording with the flagged words marked."""
    return font_safe_markup(highlighted_excerpt(claim, max_chars)).replace('backColor="#FDE87A"', f'backColor="{MARK}"')


def font_safe_markup(markup):
    if _GLYPHS is None:
        return markup
    return "".join(c for c in markup if ord(c) in _GLYPHS or c.isspace())


def _legal_chip(claim):
    label, color = legal_basis_label(claim)
    return f'<font color="{_hex(color)}"><b>{esc(label)}</b></font>' if label else ""


def risk_driver_table(selected, max_rows=4):
    """Page 1: the claim groups at a glance, with the wording itself. Numbers match the cards that follow."""
    rows = []
    for index, cluster in enumerate(selected[:max_rows], 1):
        claim = cluster["representative"]
        title = plain_title(claim) + occurrence_count_label(cluster, compact=True)
        middle = [Paragraph(t(bounded_text(title, 80)), RS["item"]), Paragraph(_highlight(claim, 150), RS["quote_s"]),
                  Paragraph(source_markup(claim, R_W - 11 * mm - 23 * mm - 4), RS["tiny"])]
        right = [_RiskBadge(claim_risk(claim), risk_color(claim_risk(claim)), width=21 * mm, height=7 * mm)]
        rows.append([_Chip(index, risk_color(claim_risk(claim))), middle, right])
    if not rows:
        rows.append([_Chip("-"), [Paragraph("No material signal", RS["item"])], ""])
    return _box(rows, [11 * mm, R_W - 11 * mm - 23 * mm, 23 * mm], ("LINEBELOW", (0, 0), (-1, -2), .8, LINE), ("ALIGN", (2, 0), (2, -1), "RIGHT"),
                pad=(0, 0, 4, 5))


def _whole_sentences(value, max_chars):
    """As many whole sentences as fit. Only a first sentence that is too long on its own is cut."""
    value = clean_text(value)
    kept = ""
    for sentence in re.split(r"(?<=[.!?])\s+(?=[A-Z])", value):
        if len(kept) + len(sentence) + 1 > max_chars:
            break
        kept = f"{kept} {sentence}".strip()
    return kept or bounded_text(value, max_chars)


def _action_text(item, company, max_chars):
    """Whole sentences only. The list of claim areas in brackets is left out: the table above already shows them."""
    raw = clean_text(item.get("action") or item.get("description") or "")
    raw = re.sub(r"(claim areas) \([^()]*\)", r"\1", raw)
    title, desc = compact_action(dict(item, action=raw, description=raw), company)
    return title, _whole_sentences(raw or desc, max_chars)


def actions_table(data, has_material_claims=True, desc_chars=245):
    # Every priority action must trace to a finding; when there is none, say so instead of padding with generic advice.
    if not has_material_claims:
        p = Paragraph("No priority action is linked to a specific finding here, since none was retained in this scan. "
                      "Maintaining a claim register, evidence files and an approval workflow remains good practice regardless.", RS["small"])
        return _box([[p]], [R_W], ("BACKGROUND", (0, 0), (-1, -1), PANEL), pad=(10, 10, 8, 8))
    raw = list(data.get("company_action_plan") or [])[:3]
    defaults = [{"title": "Review priority claims", "action": "Review exact wording, audience, scope and supporting evidence."},
                {"title": "Close evidence gaps", "action": "Create claim-specific evidence files with accountable owners."},
                {"title": "Implement claim governance", "action": "Require sustainability, legal, compliance and marketing approval before publication."}]
    while len(raw) < 3:
        raw.append(defaults[len(raw)])
    rows = []
    for index, item in enumerate(raw, 1):
        title, desc = _action_text(item, company_name(data), desc_chars)
        rows.append([_Chip(index, ACCENT), Paragraph(f'<font color="{_hex(INK)}"><b>{t(title)}</b></font><br/>{t(desc)}', RS["small"])])
    return _box(rows, [11 * mm, R_W - 11 * mm], pad=(0, 0, 3, 3))


_BRACKET_RE = re.compile(r"\[[^\[\]]{1,200}\]")


def _fill_in(template):
    """The parts the company must fill in stand out."""
    return _BRACKET_RE.sub(lambda m: f'<font color="{_hex(FIX)}"><b>{m.group(0)}</b></font>', t(template))


def _proof_items(claim):
    needed = claim.get("evidence_needed")
    if isinstance(needed, (list, tuple)):
        items = [plain_language.proof_item(clean_text(x)) for x in needed if clean_text(x)]
    else:
        items = [plain_language.proof_item(clean_text(needed))] if clean_text(needed) else []
    return items or [evidence_gap_text(claim)]


def _evidence_checklist(claim, width):
    items = _proof_items(claim)[:12]
    cells = [_box([[_Tick(), Paragraph(t(x[:1].upper() + x[1:]), RS["td_ink"])]], [6 * mm, width / 2 - 8 * mm], pad=(0, 0, 1.5, 1.5)) for x in items]
    rows = [[cells[i], cells[i + 1] if i + 1 < len(cells) else ""] for i in range(0, len(cells), 2)]
    return _box(rows, [width / 2, width / 2])


def claim_card(cluster, excerpt_chars=220, material=False, ref=None, show_example=True, legal_seen=None, proof_seen=None):
    """One claim group in two columns: on the left what is said now and why that is a problem, on the right what to say
    instead. A single table of rows, so a long card continues on the next page between two rows."""
    claim = cluster["representative"]
    ref_tag = f"#{ref} &middot; " if ref else ""
    if not is_material(claim):
        note = clean_text(claim.get("claim_text") or claim.get("why_flagged") or "No material sustainability claim was retained in the reviewed material.")
        return _box([[Paragraph(ref_tag + t(plain_title(claim)), RS["title"])], [Paragraph(t(note), RS["body"])]], [R_W],
                    ("BACKGROUND", (0, 0), (-1, -1), PANEL), pad=(12, 12, 8, 8))
    risk = claim_risk(claim)
    color = risk_color(risk)
    left_w, right_w = R_W * .44, R_W * .56
    rows, styles = [], []

    def add(left, right=None, left_bg=None, right_bg=None, top=7, bottom=7, line=False):
        index = len(rows)
        if right is None:                                   # one block over both columns
            rows.append([left, ""])
            styles.append(("SPAN", (0, index), (1, index)))
        else:
            rows.append([left, right])
        styles.extend([("TOPPADDING", (0, index), (-1, index), top), ("BOTTOMPADDING", (0, index), (-1, index), bottom)])
        if left_bg is not None:
            styles.append(("BACKGROUND", (0, index), (-1 if right is None else 0, index), left_bg))
        if right_bg is not None:
            styles.append(("BACKGROUND", (1, index), (1, index), right_bg))
        if line:
            styles.append(("LINEABOVE", (0, index), (-1, index), .8, LINE))

    title = plain_title(claim) + occurrence_count_label(cluster)
    mixed = mixed_legal_note(cluster)
    heading = [Paragraph(ref_tag + t(title), RS["title"]),
               Paragraph(f'<font color="{_hex(RED)}"><b>{t(mixed)}</b></font>' if mixed else _legal_chip(claim), RS["small"])]
    add(_box([[heading, _RiskBadge(risk, color, width=23 * mm, height=8.4 * mm)]], [R_W - 24 - 25 * mm, 25 * mm], ("ALIGN", (1, 0), (1, 0), "RIGHT")),
        top=10, bottom=9)
    styles.append(("LINEABOVE", (0, 0), (-1, 0), 3.4, color))

    add(Paragraph("CURRENT WORDING", RS["label"]), Paragraph(f'<font color="{_hex(FIX)}">SUGGESTED WORDING</font>', RS["label"]),
        QUOTE_BG, FIX_BG, top=7, bottom=2, line=True)

    template = ready_to_use_rewrite_text(claim, 1600)
    said = [Paragraph(_highlight(claim, excerpt_chars), RS["quote"]), Spacer(1, 1.6 * mm), Paragraph(source_markup(claim, left_w - 24), RS["tiny"])]
    words = wording_distribution_text(cluster)
    if words:
        said += [Spacer(1, 3 * mm), Paragraph(f"<b>Wording to review:</b> {t(words)}", RS["small"])]
    if template:        # the ready wording says it; the general instruction would only repeat it
        instead = ([Paragraph("Replace the [brackets] with your own facts", RS["tiny"]), Spacer(1, .8 * mm)] if "[" in template else []) + [
                   Paragraph(_fill_in(template), RS["fix"])]
    else:
        instead = [Paragraph(t(rewrite_text(claim, 330)), RS["body_ink"])]
    add(said, instead, QUOTE_BG, FIX_BG, top=4, bottom=10)
    styles.append(("NOSPLIT", (0, 0), (-1, len(rows) - 1)))     # v101.34: heading, current and suggested wording stay on one page

    reason = t(plain_why(claim))
    conditions = wording_conditions(claim) if template else ""
    if conditions:
        reason += f"<br/><br/><b>Before you use the new wording:</b> {t(conditions)}"
    why = [Paragraph("WHY THIS MATTERS", RS["label"]), Spacer(1, 1.2 * mm), Paragraph(reason, RS["body"])]
    explain = []
    example = rewrite_example_text(claim, 520)
    if template and example and show_example:
        explain = [Paragraph("Made-up example (not about this company)", RS["tiny"]), Spacer(1, .8 * mm),
                   Paragraph(t(example), RS["small"])]
    add(why, explain or None, None, FIX_BG if explain else None, top=9, bottom=10, line=True)

    shown = {clean_text(claim.get("ready_to_use_rewrite") or "")}
    # only passages that need a different wording are repeated here; every passage is in the full list of findings
    others = []
    for other in other_occurrence_excerpts(cluster, max_items=4 if material else 2, max_chars=170):
        own = clean_text(other.get("ready_to_use_rewrite") or "")
        if own and own not in shown:
            shown.add(own)
            others.append((other, own))
    extra_wordings = []
    for label, wording in other_rewrites(cluster, 2 if material else 1):
        if clean_text(wording) not in shown:
            shown.add(clean_text(wording))
            extra_wordings.append((label, wording))
    if others:
        add(Paragraph("OTHER PASSAGES IN THIS GROUP", RS["label"]), Paragraph(f'<font color="{_hex(FIX)}">WORDING THAT FITS THESE PASSAGES</font>', RS["label"]),
            QUOTE_BG, FIX_BG, top=8, bottom=2, line=True)
        styles.append(("NOSPLIT", (0, len(rows) - 1), (-1, len(rows))))     # never a heading alone at the foot of a page
    for position, (other, own) in enumerate(others):
        extra = ""
        if (claim_risk(other), str(other.get("legal_basis_category") or "").lower()) != (risk, str(claim.get("legal_basis_category") or "").lower()):
            extra = f"<br/>{t(claim_risk(other))} risk · {t(legal_basis_label(other)[0])}"
        left = [Paragraph(_highlight(other, 170), RS["quote_s"]), Paragraph(source_markup(other, left_w - 24) + extra, RS["tiny"])]
        label = trigger_phrase(other) or bounded_text(clean_text(claim_excerpt(other, 200)), 40)
        right = [Paragraph(f"For “{t(bounded_text(label, 40))}”:", RS["tiny"]), Spacer(1, .8 * mm),
                 Paragraph(_fill_in(bounded_text(own, 1600)), RS["body_ink"])]
        add(left, right, QUOTE_BG, FIX_BG, top=6, bottom=8, line=position > 0)
    for label, wording in extra_wordings:
        add(Paragraph(f"For “{t(label)}”:", RS["small"]), Paragraph(_fill_in(wording), RS["body_ink"]), QUOTE_BG, FIX_BG, line=True)

    more = len(cluster["occurrences"]) - 1 - len(others)
    if more > 0:
        add(Paragraph(f"{more} more passage{'s have' if more != 1 else ' has'} the same problem. Rewrite {'them' if more != 1 else 'it'} in the same way, "
                      f"with {'their' if more != 1 else 'its'} own facts. All passages are listed in the complete claims register.", RS["small"]),
            top=6, bottom=6, line=True)
        styles.append(("NOSPLIT", (0, len(rows) - 2), (-1, len(rows) - 1)))

    proof_row = len(rows)
    needed = _proof_items(claim)
    earlier = None
    for number, items in (proof_seen or {}).items():
        if len(items) >= 4 and set(items) <= set(needed) and (earlier is None or len(items) > len(earlier[1])):
            earlier = (number, items)
    if earlier:
        extra_proof = [x for x in needed if x not in earlier[1]]
        text = f"The same as for finding #{earlier[0]}" + (f", and also: {'; '.join(extra_proof)}." if extra_proof else ".")
        proof = Paragraph(t(text), RS["body_ink"])
    else:
        proof = _evidence_checklist(claim, R_W - 24)
    if proof_seen is not None and ref:
        proof_seen[ref] = needed
    add([Paragraph("EVIDENCE TO KEEP", RS["label"]), Spacer(1, 2 * mm), proof], top=10, bottom=7, line=True)
    legal = _whole_sentences(legal_basis_explanation_text(claim, 5000), 700)
    if legal and mixed:
        by_case = [bounded_text(clean_text(claim_excerpt(x, 200)), 90) for x in cluster["occurrences"] if not _is_annex_i(x)][:2]
        legal = ("For the passage shown first: " + legal + " Judged case by case instead: "
                 + "; ".join(f"“{x.rstrip('.')}”" for x in by_case) + ".")
    if legal:
        if legal_seen is None or legal not in legal_seen:                # the same text is printed once; the label above says which
            if legal_seen is not None and ref:
                legal_seen[legal] = ref
            add(Paragraph(f"<b>Legal basis:</b> {t(legal)}", RS["small"]), left_bg=PANEL, top=7, bottom=8)

    if len(rows) - proof_row > 1:                           # the legal basis never ends up alone on the next page
        styles.append(("NOSPLIT", (0, proof_row), (-1, len(rows) - 1)))
    table = Table(rows, colWidths=[left_w, right_w], repeatRows=1)
    table.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 12), ("RIGHTPADDING", (0, 0), (-1, -1), 12), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                               ("BOX", (0, 0), (-1, -1), .8, LINE)] + styles))
    return table


def _data_table(header, body, widths):
    rows = [[Paragraph(h, RS["th"]) for h in header]] + body
    commands = [("BACKGROUND", (0, 0), (-1, 0), INK), ("LINEBELOW", (0, 1), (-1, -1), .6, LINE)]
    commands += [("BACKGROUND", (0, i), (-1, i), PANEL) for i in range(2, len(rows), 2)]
    return _box(rows, widths, *commands, pad=(6, 6, 6, 7), repeatRows=1)


def full_claim_inventory_table(data, max_rows=60, ref_lookup=None):
    """Every materially retained finding. max_rows only guards against pathological input."""
    rows_data = [r for r in (data.get("claim_inventory") or data.get("findings") or []) if isinstance(r, dict) and is_material(r)]
    if not rows_data:
        rows_data = [r for r in (list(data.get("green_findings") or []) + list(data.get("social_findings") or [])) if isinstance(r, dict) and is_material(r)]
    rows_data.sort(key=lambda c: (risk_rank(c), float(c.get("claim_score") or 0)), reverse=True)
    total = len(rows_data)
    groups = {}
    for claim in rows_data[:max_rows]:               # highest risk first; a kind of claim stands where its worst passage stands
        groups.setdefault(claim_title(claim), []).append(claim)
    body, heading_rows, index = [], [], 0
    plain = {name: plain_language.title(name) for name in groups}
    passage_w = R_W - 29 * mm - 12                     # the width of the passage column inside its padding
    for title, claims in groups.items():
        number = (ref_lookup or {}).get(title.lower())
        note = f' <font color="{_hex(SOFT)}">(see finding #{number})</font>' if number else ""
        heading_rows.append(len(body) + 1)
        body.append([Paragraph(f'<b>{t(plain[title])}</b>{note}', RS["td_ink"]), "", ""])
        for claim in claims:
            index += 1
            risk = f'<font color="{_hex(risk_color(claim_risk(claim)))}"><b>{t(claim_risk(claim))}</b></font>'
            excerpt = _highlight(claim, 130).replace("Context: ", "", 1)
            cell = [Paragraph(excerpt, RS["td_ink"]), Spacer(1, .6 * mm), Paragraph(source_markup(claim, passage_w), RS["tiny"])]
            if claim_group(claim) == "report":
                cell.append(Paragraph("Report or policy document: read with more caution", RS["tiny"]))
            body.append([Paragraph(str(index), RS["td"]), Paragraph(risk, RS["td"]), cell])
    if not body:
        body.append([Paragraph("—", RS["td"]), Paragraph("—", RS["td"]), Paragraph("No material signal", RS["td"])])
    table = _group_table(("#", "RISK", "PASSAGE AND SOURCE"), body, heading_rows, [10 * mm, 19 * mm, R_W - 29 * mm])
    if total <= max_rows:
        return [table]
    note = Paragraph(f"Showing the {max_rows} highest-risk of {total} retained findings; the full list remains available in the online scan.", RS["small"])
    return [table, Spacer(1, 2.4 * mm), note]


def _group_table(header, body, heading_rows, widths):
    """A table with a full-width heading row above each group; a heading never stands alone at the foot of a page."""
    rows = [[Paragraph(h, RS["th"]) for h in header]] + body
    commands = [("BACKGROUND", (0, 0), (-1, 0), INK), ("LINEBELOW", (0, 1), (-1, -1), .6, LINE)]
    for i in heading_rows:
        commands += [("SPAN", (0, i), (-1, i)), ("BACKGROUND", (0, i), (-1, i), PANEL), ("NOSPLIT", (0, i), (-1, min(i + 1, len(rows) - 1)))]
    return _box(rows, widths, *commands, pad=(6, 6, 5, 6), repeatRows=1)


def _marked(item):
    """The whole passage with its claim words marked."""
    words = claim_marks.mark(font_safe(item.get("claim")), flagged_phrases(item), f'<font backColor="{MARK}"><b>', _MARK_CLOSE, esc)
    return f"“{words}”"


def _why_verify(item):
    return clean_text(item.get("substantiation_note"))


def _verify_block(data):
    """(items, total) of the passages to verify; older saved results hold them under ai_review only."""
    block = data.get("to_verify")
    if not isinstance(block, dict):
        review = data.get("ai_review") or {}
        block = {"findings": review.get("findings"), "total": review.get("total_to_check")}
    items = [i for i in (block.get("findings") or []) if isinstance(i, dict)]
    return items, block.get("total") or len(items)


def to_verify_flow(data):
    """Passages that could be claims but are not clear enough to rate: a compact list, never part of the score."""
    items, total = _verify_block(data)
    if not items:
        return []
    flow = page_heading("Not in the score", "To verify",
                        "These passages do not count in the score. They state an intention rather than a fact, or something has to be checked "
                        "first, such as a rating by another organisation. For each one, decide whether you present it to customers as a fact, "
                        "and whether you can back it up.")
    groups = {}
    for item in sorted(items, key=lambda i: (clean_text(i.get("type")), not i.get("annex_i"))):
        reason, _, particular = _why_verify(item).partition(". ")
        groups.setdefault(reason.rstrip("."), []).append((item, particular))
    widths = [10 * mm, (R_W - 10 * mm) * .64, (R_W - 10 * mm) * .36]
    body, heading_rows, number = [], [], 0
    for reason, members in groups.items():
        heading_rows.append(len(body) + 1)
        body.append([Paragraph(f"<b>{t(reason)}.</b>" if reason else "<b>Check this passage</b>", RS["td_ink"]), "", ""])
        for item, particular in members:
            number += 1
            passage = [Paragraph(f'<b>{t(plain_language.title(clean_text(item.get("type"))) or "Sustainability claim")}</b>', RS["td_ink"]),
                       Paragraph(_marked(item), RS["td_ink"]),       # whole: these are the words to check
                       Paragraph(source_markup(item, widths[1] - 12), RS["tiny"])]
            note = [Paragraph(t(particular), RS["td"])] if particular else []
            if item.get("annex_i"):
                note.append(Paragraph(f'<font color="{_hex(RED)}"><b>If it is a claim: resembles a banned practice (Annex I).</b></font>', RS["td"]))
            body.append([Paragraph(str(number), RS["td"]), passage, note or ""])
    header = ("#", "PASSAGE ON YOUR PAGES", "WHAT TO CHECK")
    if not any(row[2] for row in body):                   # nothing particular to note: no empty column
        header, widths, body = header[:2], [widths[0], widths[1] + widths[2]], [row[:2] for row in body]
    flow.append(_group_table(header, body, heading_rows, widths))
    if total > len(items):
        flow += [Spacer(1, 2.4 * mm), Paragraph(f"Showing {len(items)} of {total} passages, the most sensitive first.", RS["small"])]
    return flow


def external_signal_card(signal, width):
    title = bounded_text(signal.get("title") or "External public-source signal", 90)
    status = bounded_text(signal.get("status") or "Status unclear", 38)
    review = bounded_text(signal.get("review_status") or "Included — needs a human check", 50)
    source = signal.get("source_name") or urlparse(clean_text(signal.get("url"))).netloc.replace("www.", "") or clean_text(signal.get("category") or "External source")
    date = clean_text(signal.get("published_date") or "Date not available (age not verified)")
    age = clean_text(signal.get("age_status") or "")
    if signal.get("seen_in_earlier_scan"):
        date += " · also found in an earlier scan"
    if age == "closed":
        date += " · reported as closed, weighed lighter"
    elif age == "older":
        date += " · older case, weighed lighter"
    content = first_sentence(signal.get("content") or "", 160)
    related = clean_text(signal.get("related_claim_area") or ("Environmental claims" if signal.get("dimension") == "green" else "Social / labour claims"))
    url = clean_text(signal.get("url"))
    if url.lower().startswith(("http://", "https://")):      # never a javascript: or data: link from outside content
        href = esc(url).replace('"', "&quot;")
        title_html = f'<a href="{href}" color="#0F1A38"><u>{t(title)}</u></a>'
    else:
        title_html = t(title)
    rows = [[Paragraph(title_html, RS["item"])],
            [Paragraph(f'<b>{t(source)}</b> · {t(date)}<br/><font color="{_hex(RED)}"><b>{t(status)}</b></font>'
                       + ("" if review.startswith("Included") else f" · {t(review)}"), RS["tiny"])]]
    if content:
        rows.append([Paragraph(t(content), RS["small"])])
    match = _plain_entity_match(signal.get("entity_match"))
    rows.append([Paragraph(f'<b>Related claim area:</b> {t(related)}'
                           + ("" if match.startswith("Yes") else f' · <b>About this company:</b> {t(match)}'), RS["tiny"])])
    return _box([[_box(rows, [width - 22], pad=(0, 0, 2, 2))]], [width], ("BACKGROUND", (0, 0), (-1, -1), PANEL), pad=(11, 11, 8, 9))


def external_panel(data, limit):
    signals, total = external_signals(data, limit)
    rows = [[Paragraph("Only critical or negative external sources are shown here — positive, neutral and the company's own sources are left out. "
                       "They were found automatically and need a human check: is each one accurate, about the right company and relevant to the claim? "
                       "Where it is not certain that an item is about this company, that is stated.", RS["small"])]]
    if signals:
        rows += [[external_signal_card(signal, R_W)] for signal in signals]
    else:
        if _is_internal_document_scan(data):
            empty = "Not completed — external-source screening is not performed for internal-document scans."
        else:
            # per dimension: not performed, failed, partly completed or completed with nothing found are different things
            verification = data.get("external_verification_status") or {}
            lines = []
            for label, key in (("Green claims", "green"), ("Social claims", "social")):
                status = clean_text(verification.get(key))
                if not status:
                    continue
                if status.startswith("Performed"):
                    tag, detail = "Searched", status.removeprefix("Performed — ")
                elif status.startswith("Partially performed"):
                    tag, detail = "Partly searched", status.removeprefix("Partially performed ").lstrip("(").replace(") — ", ", ", 1)
                elif status.startswith("Attempted but failed"):
                    tag, detail = "Not searched", status.removeprefix("Attempted but failed ").lstrip("(").replace(") — ", ", ", 1)
                else:
                    tag, detail = "Not searched", status.removeprefix("Not performed ").strip("()")
                detail = detail.replace("provider/query attempts", "automated source checks")
                detail = re.sub(r"\bno relevant external signal identified\b", "nothing critical found", detail)
                detail = re.sub(r"\b(\d+) relevant external signal\(s\) retained\b", lambda m: _n(int(m.group(1)), "critical source") + " found", detail)
                lines.append(f"<b>{esc(label)}:</b> {tag} — {t(detail)}")
            empty = "<br/>".join(lines) if lines else "No negative external public-source signal was retained."
        rows.append([_box([[Paragraph(empty, RS["small"])]], [R_W], ("BACKGROUND", (0, 0), (-1, -1), PANEL), pad=(11, 11, 8, 8))])
    if total > len(signals):
        rows.append([Paragraph(f"Showing {len(signals)} of {total} retained external signals; the rest remain available in the online scan.", RS["small"])])
    return _box(rows, [R_W], pad=(0, 0, 3, 3))


def _two_columns(left, right, left_share):
    return _box([[left, right]], [R_W * left_share, R_W * (1 - left_share)], ("BACKGROUND", (0, 0), (-1, -1), PANEL),
                ("LINEBEFORE", (1, 0), (1, 0), 2.5, WHITE), pad=(11, 11, 9, 10))


def assessment_basis(data):
    left = [Paragraph("ASSESSED", RS["label"]), Paragraph(t(_assessment_scope_text(data)), RS["small"])]
    meta = metadata(data)
    if clean_text(meta["confidence"]).lower() != "high":      # only a limitation needs its reason
        left.append(Paragraph(t(meta["confidence_reason"]), RS["small"]))
    right = [Paragraph("RELEVANT REGULATIONS", RS["label"]), Paragraph(t(_regulatory_basis_text(data)), RS["small"])]
    return _two_columns(left, right, .42)


def coverage_sources_methodology(data, limit=5, appendix=False):
    pages, documents, summary = scan_inventory_items(data)
    pages_only, docs_only, reports = split_report_sources(pages, documents)
    combined = pages_only + docs_only + reports
    shown = combined[:max(1, limit)]
    if reports:
        shown = (pages_only + docs_only)[:max(0, limit - 1)] + reports[:1]          # a report that was read is always in sight
        n_pages, n_docs = len(pages_only), len(docs_only)
    else:
        n_pages = _int_or(summary, "website_pages_reviewed", len(pages))
        n_docs = _int_or(summary, "documents_reviewed", len(documents))
    n_domains = _int_or(summary, "domains_reviewed", 0)
    if not (n_pages or n_docs or reports):
        count_line = "Coverage not available"
    else:
        count_line = _count_parts(n_pages, n_docs, reports, "website page") + " reviewed"
        if n_domains:
            count_line += f" across {n_domains} domain{'s' if n_domains != 1 else ''}"
    lines = []
    for item in shown:
        url = _web_address(item.get("url"))
        if url:
            kind = "PAGE" if item.get("download_page") else "REPORT" if item.get("report_document") else "PAGE" if item.get("source_type") == "Website page" else "DOC"
            lines.append(f"• {kind} {web_link(url, R_W * .58 - 70, RS['small'])}")
        else:                                                  # "retrieved" says nothing new here
            lines.append("• " + t(re.sub(r"\s+-\s+Retriev.*$", "", inventory_source_label(item))))
    if len(combined) > len(shown):
        where = "listed in the appendix at the end of this report" if appendix else "listed in the online scan"
        lines.append(f"• + {_n(len(combined) - len(shown), 'more reviewed source')} {where}")
    left = [Paragraph("REVIEWED PAGES AND DOCUMENTS", RS["label"]), Paragraph(esc(count_line), RS["body_ink"]),
            Paragraph("<br/>".join(lines) if lines else "Source list not available.", RS["small"])]
    confidence = clean_text(metadata(data)["confidence"])
    if confidence:
        left.append(Paragraph(f"Confidence in this coverage: {t(confidence)}", RS["tiny"]))
    right = [Paragraph("METHODOLOGY", RS["label"]),
             Paragraph(t(_methodology_access_note(data)) + " Durably's claim-risk methodology is described in the "
                       f'<a href="{METHODOLOGY_URL}" color="{_hex(ACCENT)}"><u>methodology PDF</u></a>.', RS["small"])]
    return _two_columns(left, right, .58)


def _draw_page_paper(canvas):
    canvas.saveState()
    canvas.setFillColor(WHITE)
    canvas.rect(0, 0, PAGE_W, PAGE_H, stroke=0, fill=1)
    canvas.restoreState()


def draw_footer(canvas, doc):
    _draw_page_paper(canvas)
    page = canvas.getPageNumber()
    name = font_safe(company_name(getattr(doc, "report_data", {}) or {}))
    canvas.saveState()
    if page > 1:
        canvas.setFont(DISPLAY_BOLD, 8)
        canvas.setFillColor(INK)
        canvas.drawString(R_MARGIN_X, PAGE_H - 11 * mm, _fit_text_to_width(name, DISPLAY_BOLD, 8, R_W * .6))
        canvas.setFont(DISPLAY_REGULAR, 8)
        canvas.setFillColor(SOFT)
        canvas.drawRightString(PAGE_W - R_MARGIN_X, PAGE_H - 11 * mm, "Sustainability claims report")
        canvas.setStrokeColor(LINE)
        canvas.setLineWidth(.8)
        canvas.line(R_MARGIN_X, PAGE_H - 13.5 * mm, PAGE_W - R_MARGIN_X, PAGE_H - 13.5 * mm)
    canvas.setStrokeColor(LINE)
    canvas.setLineWidth(.8)
    canvas.line(R_MARGIN_X, 12 * mm, PAGE_W - R_MARGIN_X, 12 * mm)
    font, size = DISPLAY_REGULAR, 6.8
    canvas.setFont(font, size)
    canvas.setFillColor(SOFT)
    total = getattr(doc, "total_pages_hint", None)
    label = f"Page {page} of {total}" if total else f"Page {page}"
    disclaimer = "Indicative screening only — not legal advice. Results require legal, compliance and subject-matter review before external use."
    canvas.drawString(R_MARGIN_X, 8.4 * mm, _fit_text_to_width(disclaimer, font, size, R_W - stringWidth(label, font, size) - 6 * mm))
    canvas.drawRightString(PAGE_W - R_MARGIN_X, 8.4 * mm, label)
    credit = "© Durably, in collaboration with Novarisq Consulting"
    room = R_W - stringWidth(credit + " · ", font, size)
    canvas.setStrokeColor(SOFT)
    draw_credit(canvas, R_MARGIN_X, 5 * mm, font, size, (" · " + _fit_text_to_width(name, font, size, room) if name and room > 15 * mm else ""))
    canvas.restoreState()


DURABLY_URL = "https://www.durably.eu"
METHODOLOGY_URL = "https://greencheck.durably.eu/methodology.pdf"
NOVARISQ_URL = "https://novarisq.com"


def _link_span(canvas, x, y, width, size, url, relative=0):
    """A clickable, underlined stretch of text that starts at x on the baseline y."""
    canvas.linkURL(url, (x, y - 1.6, x + width, y + size), relative=relative, thickness=0)
    canvas.setLineWidth(.4)
    canvas.line(x, y - .9, x + width, y - .9)


def draw_credit(canvas, x, y, font, size, tail=""):
    """"(c) Durably, in collaboration with Novarisq Consulting" with both names linked to their websites. `tail` follows unlinked."""
    canvas.setFont(font, size)
    for text, url in (("© ", None), ("Durably", DURABLY_URL), (", in collaboration with ", None), ("Novarisq Consulting", NOVARISQ_URL), (tail, None)):
        if not text:
            continue
        canvas.drawString(x, y, text)
        width = stringWidth(text, font, size)
        if url:
            _link_span(canvas, x, y, width, size, url)
        x += width
    return x


def draw_collaboration_right(canvas, right, y, font, size, relative=0):
    """"In collaboration with Novarisq Consulting", right-aligned at `right`, with the company name linked."""
    text = "In collaboration with Novarisq Consulting"
    canvas.setFont(font, size)
    canvas.drawRightString(right, y, text)
    name_w = stringWidth("Novarisq Consulting", font, size)
    _link_span(canvas, right - name_w, y, name_w, size, NOVARISQ_URL, relative=relative)


_MAX_CARDS = 10


def detail_clusters(clusters):
    """The groups that get their own card: every group of medium risk or higher, and always the first one."""
    chosen = [c for c in clusters if c["group_priority"][0] >= 2][:_MAX_CARDS]
    return chosen or clusters[:1]


def _score_notes(data):
    """The score bands, what drives the score (v101.34: on page 1, not only on the method page) and what the scan could not read."""
    parts = [f"{esc(_SCORE_TIER_LEGEND)} Scores weigh the wording, the evidence gaps and the context; see Methodology for how. "
             "They rate the wording on the pages reviewed, not the company's real environmental or social performance."]
    if data.get("empco_blacklist_floor_applied"):
        rows = [r for r in (data.get("claim_inventory") or []) if isinstance(r, dict) and is_material(r) and _is_annex_i(r) and claim_group(r) == "main"]
        count = f"{_n(len(rows), 'passage')} {'uses' if len(rows) == 1 else 'use'}" if rows else "At least one passage uses"
        parts.append(f"<b>What drives the score:</b> {count} wording from the EU list of banned practices (UCPD Annex I). "
                     "That alone puts the green and overall score at 75 or higher. It is a match on the wording that needs your check, not a legal ruling.")
    report_note = next((clean_text(n) for n in (data.get("scope_notes") or []) if clean_text(n).startswith("No report in")), "")
    if report_note:
        parts.append(f"<b>Not read:</b> {t(report_note.split(': ', 1)[-1].split('. ')[0].rstrip('.'))}. Proof for some claims may be in that report.")
    return Paragraph("<br/>".join(parts), RS["tiny"])


def _document(data, buffer, total_pages):
    doc = SimpleDocTemplate(buffer, pagesize=A4, leftMargin=R_MARGIN_X - _FRAME_PAD, rightMargin=R_MARGIN_X - _FRAME_PAD,
                            topMargin=R_MARGIN_TOP, bottomMargin=R_MARGIN_BOTTOM - _FRAME_PAD, allowSplitting=1,
                            title=f"{company_name(data)} — Sustainability Claims Risk Scan", author="Durably", subject="Sustainability claims risk scan report")
    doc.report_data = data
    doc.total_pages_hint = total_pages
    return doc


def _about_flow(data, with_external, external_limit, source_limit):
    flow = page_heading("About this scan", "Scope and method", _whole_sentences(score_relationship_text(data, 5000), 700))
    if with_external:
        flow += [section_title("External sources and findings"), external_panel(data, external_limit)]
    scope = scope_panel(data)
    if scope is not None:
        flow += [Spacer(1, 4 * mm), scope]
    flow += [Spacer(1, 4 * mm), entity_context_bar(data),
             KeepTogether([section_title("What we looked at"), coverage_sources_methodology(data, min(source_limit, 5), appendix=True)]),
             KeepTogether([section_title("Legal frame"), assessment_basis(data)]),
             KeepTogether([section_title("How scores and findings are determined"),
                           Paragraph(esc(_SCORE_WEIGHTING_METHODOLOGY_NOTE), RS["small"]), Spacer(1, 2 * mm),
                           Paragraph(esc(_FINDING_SELECTION_METHODOLOGY_NOTE), RS["small"])])]
    return flow


_APPENDIX_MAX_ROWS = 150


def _scan_details_line(data):
    """v101.17: version, date and whether the AI reader was used: what a reader needs to place the sample behind the scores."""
    parts = []
    match = re.search(r"v(\d+)_(\d+)", str(data.get("version") or ""))
    if match:
        parts.append(f"scan version v{match.group(1)}.{match.group(2)}")
    stamp = clean_text(data.get("analysis_date") or "")
    if stamp:
        try:
            moment = datetime.datetime.fromisoformat(stamp.replace("Z", "+00:00"))
            stamp = f"{moment.day} {moment.strftime('%B %Y')}"
        except ValueError:
            pass
        parts.append(f"analysed {stamp}")
    if "ai_used" in data:
        parts.append("AI reader used" if data.get("ai_used") else "AI reader not used (fixed rules only)")
    return " · ".join(parts)


def _address_key(item):
    url = clean_text(item.get("url") or item.get("canonical_final_url") or "").lower()
    return re.sub(r"^https?://(?:www\.)?", "", url).split("#", 1)[0].rstrip("/")


def _is_empty_guess(item, key):
    """v101.32: an address the scan only tried (/sustainability, /esg ...) that does not exist, or that leads to a page already read, says
    nothing about the website."""
    if clean_text(item.get("discovery_source") or "").lower() != "common_path":
        return False
    return key == "skipped_duplicate" or (key == "failed_fetches" and clean_text(item.get("http_status") or "") in ("404", "410"))


def _sources_appendix_flow(data, max_rows=_APPENDIX_MAX_ROWS):
    """v101.17: the full report lists every page and document the scan read, and those it left out or could not retrieve, so that a forwarded
    PDF still shows the sample behind the scores (before, it showed five and referred to the online scan for the rest)."""
    pages, documents, _summary = scan_inventory_items(data)
    inventory = data.get("scan_inventory") or {}
    pages_only, docs_only, reports = split_report_sources(pages, documents)
    rows = [(item, clean_text(item.get("analysis_status") or "") or "Reviewed") for item in pages_only + docs_only]
    if reports:
        rows.append((None, "Annual reports, sustainability reports and policy documents"))
        rows += [(item, clean_text(item.get("analysis_status") or "") or "Reviewed") for item in reports]
    listed, once = set(), []
    for item, status in rows:                              # v101.32: with and without "www." is one source
        address = _address_key(item) if item is not None else ""
        if address and address in listed:
            continue
        listed.add(address)
        once.append((item, status))
    rows = once
    left_out = []
    for key, label in (("skipped_outdated", "Left out: outdated"), ("skipped_other_entity", "Left out: about another company"),
                       ("skipped_language", "Left out: other language"),
                       ("skipped_duplicate", "Left out: the same page was already read"), ("failed_fetches", "Could not be retrieved")):
        for item in inventory.get(key) or []:
            if isinstance(item, dict):
                address = _address_key(item)
                if (address and address in listed) or _is_empty_guess(item, key):       # v101.32: each address once, and no empty guesses
                    continue
                listed.add(address)
                code = clean_text(item.get("http_status") or "")
                left_out.append((item, label + (f" (HTTP {code})" if code and key == "failed_fetches" else "")))
    if reports and left_out:
        rows.append((None, "Left out or not retrieved"))
    rows += left_out
    if not rows:
        return []
    intro = "Every page and document this scan read, and the ones it left out or could not retrieve. Use the list to check the sample behind the scores."
    details = _scan_details_line(data)
    flow = page_heading("Appendix", "Sources reviewed", intro)
    if details:
        flow += [Paragraph(esc(details[:1].upper() + details[1:]), RS["small"]), Spacer(1, 3 * mm)]
    body = [[Paragraph("SOURCE", RS["label"]), Paragraph("STATUS", RS["label"])]]
    shown_rows, real = [], 0
    for item, status in rows:                              # the limit counts sources, not the headings between them
        if item is not None:
            if real >= max_rows:
                continue
            real += 1
        shown_rows.append((item, status))
    shown_rows = [row for i, row in enumerate(shown_rows)        # no heading without sources below it
                  if row[0] is not None or (i + 1 < len(shown_rows) and shown_rows[i + 1][0] is not None)]
    for item, status in shown_rows:
        if item is None:                                       # the heading above the reports
            body.append([Paragraph(f"<b>{t(status)}</b>", RS["small"]), Paragraph("", RS["small"])])
            continue
        url = _web_address(item.get("url") or item.get("canonical_final_url"))
        source = Paragraph(web_link(url, R_W * .7 - 14, RS["small"]), RS["small"]) if url else Paragraph(t(inventory_source_label(item)), RS["small"])
        body.append([source, Paragraph(t(status), RS["small"])])
    table = Table(body, colWidths=[R_W * .7, R_W * .3], repeatRows=1)
    table.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, -1), .5, LINE), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                               ("LEFTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]))
    flow.append(table)
    total = sum(1 for item, _status in rows if item is not None)
    if total > max_rows:
        flow += [Spacer(1, 3 * mm), Paragraph(f"+ {_n(total - max_rows, 'more source')} not listed here.", RS["small"])]
    return flow


def _height(flow):
    return sum(f.wrap(R_W, 10000)[1] + f.getSpaceBefore() + f.getSpaceAfter() for f in flow)


def _page_one(data, clusters, cards, warning, lead=None):
    """The dashboard. With a long company name, a source note or a data warning there is less room: show fewer rows or shorter
    actions, so that the three actions never move to a second page."""
    room = A4[1] - R_MARGIN_TOP - R_MARGIN_BOTTOM + _FRAME_PAD - 2 * _FRAME_PAD
    for rows, desc_chars in ((4, 245), (3, 245), (3, 170), (2, 170), (2, 110), (1, 110), (1, 70)):
        shown = min(len(cards), rows)
        flow = [_Masthead(data), Spacer(1, 6 * mm), summary_box(data, clusters), section_title("Score overview"), score_row(data),
                Spacer(1, 2.4 * mm), _score_notes(data)]
        if lead:
            flow += [Spacer(1, 2 * mm)] + list(lead)
        if warning is not None:
            # on page 1: a coverage limitation can make the conclusion above less certain
            flow += [Spacer(1, 3 * mm), warning]
        flow += [section_title("Priority claims"), risk_driver_table(cards, max_rows=shown)]
        if len(clusters) > shown:
            more = len(clusters) - shown
            flow.append(Paragraph(f"{more} more kind{'s' if more != 1 else ''} of claim on the next pages.", RS["tiny"]))
        flow += [section_title("Recommended next steps"), actions_table(data, has_material_claims=True, desc_chars=desc_chars)]
        if _height(flow) <= room:
            break
    return flow


def _build_once(data, external_limit=6, excerpt_chars=320, source_limit=8, total_pages=None, inventory_limit=300):
    buffer = io.BytesIO()
    doc = _document(data, buffer, total_pages)
    clusters, report_clusters, all_reports = split_clusters(data)
    warning = reliability_panel(data)
    if not clusters:
        flow = [_Masthead(data), Spacer(1, 6 * mm), summary_box(data, clusters), section_title("Score overview"), score_row(data),
                Spacer(1, 2.4 * mm), _score_notes(data)]
        if warning is not None:
            flow += [Spacer(1, 3 * mm), warning]
        # nothing to detail: a short report with conclusion, coverage, limitations and next step
        scope = scope_panel(data)
        flow += [Spacer(1, 4 * mm), entity_context_bar(data)]
        if scope is not None:
            flow += [Spacer(1, 4 * mm), scope]
        flow += [KeepTogether([section_title("Coverage and limitations"), coverage_sources_methodology(data, source_limit)]), Spacer(1, 3 * mm),
                 Paragraph(esc(_whole_sentences(score_relationship_text(data, 5000), 700)), RS["small"]),
                 section_title("External sources and findings"), external_panel(data, external_limit),
                 section_title("Next step"), actions_table(data, has_material_claims=False)]
        unclear = to_verify_flow(data)
        if unclear:
            flow += [PageBreak()] + unclear
        doc.build(flow, onFirstPage=draw_footer, onLaterPages=draw_footer)
        return buffer.getvalue()

    cards = detail_clusters(clusters)
    flow = _page_one(data, clusters, cards, warning, _all_reports_line() if all_reports else None) + [PageBreak()]

    flow += page_heading("Findings in detail", "Claims that need attention",
                         "For each kind of claim: the current wording, wording you can use instead, why it matters and the evidence to keep. "
                         "Click a source to open the page at the quoted passage.")
    if all_reports:
        flow += _all_reports_flow()
    examples_shown = set()
    legal_seen = {}
    proof_seen = {}
    for index, cluster in enumerate(cards, 1):
        if index > 1:
            flow += [Spacer(1, 8 * mm), CondPageBreak(85 * mm)]
        example = rewrite_example_text(cluster.get("representative") or {}, 520)
        flow += ([Paragraph("TOP FINDING", RS["kicker"])] if index == 1 else []) + [      # v101.34: the card itself says "#2", no heading alone at a page foot
                 claim_card(cluster, excerpt_chars, material=True, ref=index, show_example=example not in examples_shown, legal_seen=legal_seen,
                            proof_seen=proof_seen)]
        examples_shown.add(example)
    if len(clusters) > len(cards):
        lower = len(clusters) - len(cards)
        flow += [Spacer(1, 4 * mm), Paragraph(f"{lower} more kind{'s' if lower != 1 else ''} of claim with a lower risk {'are' if lower != 1 else 'is'} "
                                              "listed in the complete claims register.", RS["small"])]
    if report_clusters:
        flow += [Spacer(1, 8 * mm), CondPageBreak(85 * mm)] + _report_claims_flow(report_clusters, 15)

    signals, _ = external_signals(data, external_limit)
    if signals:
        flow += [CondPageBreak(90 * mm), section_title("External sources and findings"), external_panel(data, external_limit)]
    unclear = to_verify_flow(data)
    if unclear:
        flow += [Spacer(1, 8 * mm), CondPageBreak(130 * mm)] + unclear

    rows = [r for r in (data.get("claim_inventory") or data.get("findings") or []) if isinstance(r, dict) and is_material(r)]
    if not rows:
        rows = [r for r in (list(data.get("green_findings") or []) + list(data.get("social_findings") or [])) if isinstance(r, dict) and is_material(r)]
    heading = "List of findings (highest-risk subset shown)" if len(rows) > inventory_limit else "Full list of findings"
    flow.append(PageBreak())
    flow += page_heading(heading, "Complete claims register",
                         "Every claim in this scan, grouped by kind of claim, highest risk first. The heading of a group names the finding above "
                         "that explains it.")
    lookup = {claim_title(c["representative"]).lower(): n for n, c in enumerate(cards, 1)}
    flow += full_claim_inventory_table(data, max_rows=inventory_limit, ref_lookup=lookup)

    flow.append(PageBreak())
    flow += _about_flow(data, with_external=not signals, external_limit=external_limit, source_limit=source_limit)
    appendix = _sources_appendix_flow(data)
    if appendix:
        flow += [PageBreak()] + appendix
    doc.build(flow, onFirstPage=draw_footer, onLaterPages=draw_footer)
    return buffer.getvalue()


# v101.5: the summary report. The same scan and the same scores as the full report, in a few pages: what you say now and what to say
# instead for every kind of claim, the passages to verify in one line each, and the scope. No proof lists, legal texts or full lists.
_SUMMARY_MAX_CLAIMS = 12
_SUMMARY_MAX_VERIFY = 8


def _summary_claims_table(clusters, limit=_SUMMARY_MAX_CLAIMS):
    left_w = R_W * .47
    body = []
    for index, cluster in enumerate(clusters[:limit], 1):
        claim = cluster["representative"]
        risk = claim_risk(claim)
        title = plain_title(claim) + occurrence_count_label(cluster, compact=True)
        said = [Paragraph(f'<b>{t(bounded_text(title, 90))}</b> &middot; <font color="{_hex(risk_color(risk))}"><b>{t(risk)}</b></font>', RS["small"]),
                Spacer(1, 1 * mm), Paragraph(_highlight(claim, 190), RS["quote_s"]), Spacer(1, 1 * mm),
                Paragraph(source_markup(claim, left_w - 24), RS["tiny"])]
        template = ready_to_use_rewrite_text(claim, 900)
        instead = Paragraph(_fill_in(template), RS["fix"]) if template else Paragraph(t(rewrite_text(claim, 260)), RS["body_ink"])
        body.append([_Chip(index, risk_color(risk)), said, instead])
    widths = [11 * mm, left_w - 11 * mm, R_W - left_w]
    rows = [[Paragraph(h, RS["th"]) for h in ("#", "CURRENT WORDING", "SUGGESTED WORDING")]] + body
    commands = [("BACKGROUND", (0, 0), (-1, 0), INK), ("LINEBELOW", (0, 1), (-1, -1), .6, LINE), ("BACKGROUND", (2, 1), (2, -1), FIX_BG)]
    return _box(rows, widths, *commands, pad=(6, 6, 6, 7), repeatRows=1)


def _summary_verify_flow(data):
    items, total = _verify_block(data)
    if not items:
        return []
    flow = [section_title("To verify (not in the score)"),
            Paragraph(f"{total} passage{'s' if total != 1 else ''} could be claims but {'are' if total != 1 else 'is'} not clear enough to rate. "
                      "The most sensitive are shown here; the full report lists them all, with the reason.", RS["small"]),
            Spacer(1, 2 * mm)]
    rows = []
    for item in items[:_SUMMARY_MAX_VERIFY]:
        rows.append([Paragraph(f'<b>{t(plain_language.title(clean_text(item.get("type"))) or "Sustainability claim")}</b>', RS["td_ink"]),
                     [Paragraph(font_safe_markup(_marked(item)) if len(clean_text(item.get("claim"))) <= 230 else t(bounded_text(clean_text(item.get("claim")), 230)), RS["td_ink"]),
                      Paragraph(source_markup(item, R_W * .7 - 12), RS["tiny"])]])
    flow.append(_box(rows, [R_W * .3, R_W * .7], ("LINEBELOW", (0, 0), (-1, -1), .6, LINE), pad=(6, 6, 5, 6)))
    more = len(items) - min(len(items), _SUMMARY_MAX_VERIFY)               # what the full report really holds
    if more > 0:
        flow += [Spacer(1, 2 * mm), Paragraph(f"{more} more in the full report.", RS["tiny"])]
    return flow


def _build_summary_once(data, total_pages=None, external_limit=3, source_limit=5):
    buffer = io.BytesIO()
    doc = _document(data, buffer, total_pages)
    clusters, report_clusters, all_reports = split_clusters(data)
    warning = reliability_panel(data)
    if not clusters:                          # nothing to summarise beyond the verdict: the full layout is already short
        return _build_once(data, total_pages=total_pages)
    cards = detail_clusters(clusters)
    flow = _page_one(data, clusters, cards, warning, _all_reports_line() if all_reports else None) + [PageBreak()]
    flow += page_heading("Summary", "Claims to fix", "For each kind of claim: the wording on your pages and wording you can use instead. "
                         "The full report adds the reasons, the proof to keep and every passage.")
    if all_reports:
        flow += _all_reports_flow()
    flow.append(_summary_claims_table(clusters))
    if len(clusters) > _SUMMARY_MAX_CLAIMS:
        flow += [Spacer(1, 2 * mm), Paragraph(f"{_n(len(clusters) - _SUMMARY_MAX_CLAIMS, 'more kind')} of claim in the full report.", RS["tiny"])]
    if report_clusters:
        flow += [Spacer(1, 6 * mm), CondPageBreak(70 * mm)] + _report_claims_flow(report_clusters, 5)
    flow += [Spacer(1, 6 * mm)] + _summary_verify_flow(data)
    signals, _ = external_signals(data, external_limit)
    if signals:
        flow += [CondPageBreak(70 * mm), section_title("External sources and findings"), external_panel(data, external_limit)]
    scope = scope_panel(data)
    flow += [CondPageBreak(80 * mm), Spacer(1, 4 * mm)]
    if scope is not None:
        flow += [scope, Spacer(1, 4 * mm)]
    flow += [entity_context_bar(data), Spacer(1, 4 * mm),
             KeepTogether([section_title("What we looked at"), coverage_sources_methodology(data, source_limit)]),
             Spacer(1, 3 * mm), Paragraph(esc(_whole_sentences(score_relationship_text(data, 5000), 600)), RS["small"])]
    doc.build(flow, onFirstPage=draw_footer, onLaterPages=draw_footer)
    return buffer.getvalue()


def build_company_report_pdf(data: dict, detail: str = "full") -> bytes:
    """Build the company claim-risk report ("full", or "summary"). Built twice, so that the footer can say "Page X of N"."""
    build = _build_summary_once if str(detail or "").lower() == "summary" else _build_once
    first = build(deepcopy(data))
    count = _page_count(first)
    if count is None:
        return first
    return build(deepcopy(data), total_pages=count)


if __name__ == "__main__":
    import json, sys
    source = sys.argv[1] if len(sys.argv) > 1 else "/tmp/scan_result.json"
    target = sys.argv[2] if len(sys.argv) > 2 else "/tmp/company_report_test.pdf"
    with open(source, "r", encoding="utf-8") as handle:
        payload = json.load(handle)
    with open(target, "wb") as handle:
        handle.write(build_company_report_pdf(payload))
    print(target)
