"""v101.34: plain wording for what a reader sees, in the report and on the website.

The scan keeps its own type names and legal sentences inside (the rules, the scores and the tests rest on them). Before a result is shown,
the names of the kinds of claim, the reasons and the proof lists are put in plain words here, in one place, for every company.
"""
import re
from urllib.parse import quote

# the kind of claim, as a reader says it
TITLES = {
    'Generic environmental claim': 'Vague environmental claim',
    'Absolute or purity environmental wording': 'Absolute environmental claim (100%, fully, only)',
    'Future environmental-performance claim': 'Environmental goal',
    'Climate-neutrality or offsetting claim': 'Climate-neutral or offsetting claim',
    'Comparative environmental claim': 'Environmental comparison or ranking',
    'Sustainability label / certification claim': 'Label, rating or certificate',
    'Recycled / recyclable material claim': 'Recycled or recyclable claim',
    'Specific environmental action or result': 'Environmental action or result',
    'Legal requirement presented as green benefit': 'Legal obligation presented as a green extra',
    'Visual green-claim indicator': 'Green image or symbol',
    'Aspirational or future social-performance claim': 'Social goal',
    'Broad social-impact claim': 'Broad social-impact claim',
    'Forced-labour product or supply-chain claim': 'Forced or child labour claim',
    'Human-rights or labour-rights claim': 'Human-rights claim',
    'Human-rights / labour-rights claim': 'Human-rights claim',
    'Supply-chain or supplier-responsibility claim': 'Supplier claim',
    'Supplier-responsibility / sourcing claim': 'Supplier or sourcing claim',
    'Health, safety or worker-welfare claim': 'Health and safety claim',
    'Diversity, equality and inclusion claim': 'Diversity and inclusion claim',
}


def title(claim_type):
    """The plain name of a kind of claim; an unknown name is shown as it is."""
    name = ' '.join(str(claim_type or '').split())
    return TITLES.get(name, name)


_PREFIX = r"(?:(?:EmpCo|Social-claim|UCPD|Forced Labour Regulation) risk:\s*)?"

# (the sentence the rules write, the plain sentence a reader gets)
_REASONS = [
    ("a generic environmental claim (not clearly and prominently specified on the same medium) is prohibited under UCPD Annex I point 4a unless "
     "recognised excellent environmental performance relevant to the claim can be demonstrated; this applies to consumer-facing (B2C) commercial practices.",
     "Vague words such as ‘green’, ‘sustainable’ or ‘eco-friendly’ are banned towards consumers (UCPD Annex I, point 4a), unless the same text "
     "says clearly what they mean, or you can prove recognised excellent environmental performance."),
    ("a generic environmental claim is prohibited under UCPD Annex I point 4a.",
     "Vague words such as ‘green’, ‘sustainable’ or ‘eco-friendly’ are banned towards consumers (UCPD Annex I, point 4a), unless the same text "
     "says clearly what they mean."),
    ("product-level claims that state or imply neutral, reduced or positive climate impact based on greenhouse-gas offsetting are high-priority "
     "blacklisted-practice indicators.",
     "Saying that a product has a neutral, lower or positive climate impact because emissions are offset elsewhere is banned towards consumers "
     "(UCPD Annex I, point 4c)."),
    ("environmental comparisons require information on the comparison method, comparator, products and suppliers compared, data sources and update process.",
     "A comparison or ranking must say what is compared with what, how it was measured, which data were used and how it is kept up to date."),
    ("self-declared sustainability labels are blacklisted unless based on an independent, transparent certification scheme or public-authority label. "
     "Icons, symbols and trust marks may fall within this category.",
     "A sustainability label you made yourself is banned, unless it rests on an independent certification scheme or comes from a public authority. "
     "Icons, symbols and seals can count as a label."),
    ("future environmental-performance claims require clear, objective, publicly available and verifiable commitments supported by a realistic "
     "implementation plan.",
     "A promise about future environmental results needs clear, public and checkable commitments and a realistic plan to reach them."),
    ("absolute environmental wording creates a high evidence burden and can mislead when scope, conditions or limitations are missing.",
     "Words such as ‘100%’, ‘fully’ or ‘only’ promise a lot. Without what they cover, the conditions and the limits next to them, they can mislead."),
    ("presenting a requirement imposed by law on all products of the category on the Union market as a distinctive feature of the trader’s offer "
     "is a blacklisted-practice indicator (Annex I point 10a).",
     "Presenting something the law requires of every product as a special feature of your offer is banned (UCPD Annex I, point 10a)."),
    ("pictorial, graphic or symbolic representations can imply environmental benefits and should be assessed like written claims.",
     "Pictures, icons and symbols can suggest an environmental benefit; they are judged like written claims."),
    ("the wording may imply product, supplier or supply-chain assurance against forced labour. Such claims require strong traceability, risk "
     "assessment, mitigation, remediation and withdrawal/customs response readiness.",
     "The wording suggests that your products or suppliers are free of forced labour. That needs strong proof: tracing the supply chain, "
     "checking the risks, and a plan for when a problem is found."),
    ("Forced-labour or modern-slavery assurance wording can create a product/supply-chain compliance impression under the EU Forced Labour Regulation lens.",
     "Wording about forced labour or modern slavery can suggest that your products or supply chain are guaranteed free of it."),
    ("The wording may imply broad supplier control or responsible value-chain coverage. It is problematic where supplier tiers, audit quality, "
     "worker voice, findings and remediation are not clear.",
     "The wording suggests that you control what happens at your suppliers. It does not say which suppliers were checked, how, and what was "
     "found and fixed."),
    ("Supplier and sourcing claims can imply control over supply-chain conduct, audit quality, traceability, due diligence or compliance. They "
     "require scope, coverage, methodology, limitations and remediation evidence.",
     "Statements about suppliers and sourcing suggest control over what happens in the supply chain. Say which suppliers are covered, how they "
     "were checked, the limits and what was fixed."),
    ("The claim refers to sensitive rights topics and may overstate outcomes or control without due diligence, grievance channels, tracking and remedy.",
     "Statements about rights at work are sensitive. They can promise more than you control when it is not shown how risks are found, how "
     "people can raise a concern and what is done about it."),
    ("Human-rights or labour-rights wording is a high-sensitivity social claim where due diligence, salient risks, grievance channels and remedy "
     "are not visible.",
     "Statements about rights at work are sensitive. They can promise more than you control when it is not shown how risks are found, how "
     "people can raise a concern and what is done about it."),
    ("Absolute safety or welfare wording creates a high evidence burden and can overstate outcomes, particularly where contractors or suppliers are involved.",
     "Strong words about safety or well-being are hard to prove, especially where contractors or suppliers are involved."),
    ("Absolute inclusion, equality or pay-gap wording may overstate outcomes unless backed by data, scope, baseline and progress evidence.",
     "Strong words about inclusion, equality or equal pay can promise too much without figures, what they cover, a starting point and progress."),
    ('The wording describes an ambition or ongoing effort ("working towards", "wish to build a world where") rather than an achieved, '
     'current-state outcome. Aspirational, forward-looking commitments on wages, human rights or working conditions are treated as a relevant '
     'social-washing risk indicator whenever no baseline, timeline or achieved result is given -- not as evidence of a specific academic finding '
     'about how common or dominant this pattern is in any sector.',
     "The wording describes an ambition, not a result. Without a starting point, a date and what has been reached so far, readers can take it "
     "for something already done."),
    ("Broad community or social-impact wording can overstate outcomes where stakeholders, geography, metrics and limitations are not defined.",
     "Broad words about social impact can promise more than was done when they do not say for whom, where and how much."),
    ("Recycled, recyclable or circular-material wording is a claim where conditions, percentage, certification, local recyclability or material "
     "scope are unclear.",
     "A claim about recycled or recyclable material can mislead when it does not say how much, which part, checked against what, or where it "
     "can really be recycled."),
    ("Recycled, recyclable or circular-material wording can be a sustainability claim where conditions, percentage, certification, local "
     "recyclability or material scope are unclear.",
     "A claim about recycled or recyclable material can mislead when it does not say how much, which part, checked against what, or where it "
     "can really be recycled."),
    # v101.34 (second pass): the remaining rule texts in plain words
    ("generic environmental claims are high-sensitivity claims and may be prohibited if they are not specified clearly and prominently or backed "
     "by recognised excellent environmental performance.",
     "Vague green words can be banned towards consumers when the same text does not say clearly what they mean, unless you can prove "
     "recognised excellent environmental performance."),
    ("broad environmental wording such as sustainable, eco, conscious, preferred or lower-impact can be misleading where the exact environmental "
     "benefit, scope and evidence are not clear on the same medium.",
     "Broad green words such as ‘sustainable’, ‘eco’ or ‘conscious’ can mislead when the same text does not say which environmental benefit is "
     "meant, what it covers and where the proof is."),
    ("Safety wording that is not tied to incident data, controls or coverage is an assurance about outcomes rather than a verifiable statement.",
     "Words about safety promise a result. Without accident figures, the checks you do and who is covered, readers cannot check them."),
    ("A statement that forced or child labour is not tolerated or does not occur is an assurance about conduct, not a measured result.",
     "Saying that forced or child labour is not tolerated, or does not occur, is a promise about conduct, not a measured result."),
    ("Community-support wording without a programme, stakeholder group, place or result is a broad impact claim.",
     "Words about supporting communities are a broad claim when they do not name a programme, the people reached, the place or the result."),
    ("Diversity and inclusion wording without data, scope or progress indicators is an assurance about culture rather than a verifiable statement.",
     "Words about diversity and inclusion promise a culture. Without figures, the groups covered and the progress made, readers cannot check them."),
    ("Statements about wages, trade-union freedom or training and development are assurances about working conditions.",
     "Statements about wages, union freedom or training are promises about working conditions."),
    ("Statements about treating people with dignity, respect or fairness are assurances about how the company behaves.",
     "Statements about treating people with dignity, respect or fairness are promises about how the company behaves."),
    ("The scan did not retain a direct EmpCo blacklisted-practice indicator or high-sensitivity environmental claim. General sustainability context "
     "is not scored as a problematic claim unless it contains specific claim wording.",
     "The scan found no green claim with banned or high-risk wording. General text about sustainability only counts when it makes a real claim."),
    ("The scan did not retain a material high-risk social claim. Neutral references to suppliers, people, communities or employees are not scored "
     "unless they imply assurance, control, full coverage, certification, traceability, due diligence, forced-labour assurance or other high-stakes "
     "social performance.",
     "The scan found no high-risk social claim. Plain mentions of suppliers, staff or communities only count when they promise a result, such as "
     "full control, a certificate or a supply chain free of forced labour."),
    ("A concrete environmental action or result can mislead when its scope, baseline, size or evidence is not stated (UCPD Articles 6 and 7).",
     "A concrete action or result can mislead when it does not say what it covers, compared with what, how big it is, or where the proof is "
     "(UCPD Articles 6 and 7)."),
]
_REASON_RES = [(re.compile(_PREFIX + "(?i:" + re.escape(old[:1]) + ")" + re.escape(old[1:])), new) for old, new in _REASONS]
_LEFT_PREFIX_RE = re.compile(r"^(?:EmpCo|Social-claim|UCPD) risk:\s*")


def reason(text):
    """The explanation of a finding with the legal sentences of the rules in plain words. What the scan added (a goal year, a hint
    about proof nearby) stays as it is."""
    out = str(text or '')
    for pattern, new in _REASON_RES:
        out = pattern.sub(lambda _m, _new=new: _new, out)
    out = _LEFT_PREFIX_RE.sub('', out.strip())
    return out[:1].upper() + out[1:]


# the proof to keep, as a reader says it
PROOF = {
    'scope of the claim': 'what the claim covers',
    'specific environmental benefit and the figures behind it': 'the environmental benefit and the figures behind it',
    'reporting period': 'the period it covers',
    'methodology': 'how it was measured or calculated',
    'limitations and exclusions': 'what it does not cover',
    'verification or certification basis': 'who checked it (audit, verification or certificate)',
    'objective evidence': 'measurements, tests or audit reports',
    'publicly accessible substantiation': 'proof that readers can find (a page or report)',
    'underlying policy or process': 'the policy or process behind it',
    'metrics or kpis': 'the figures you track',
    'evidence trail': 'the records behind the figures',
    'governance owner': 'who is responsible for it',
    'product part covered': 'which part of the product it is about',
    'percentage content': 'the percentage of recycled material',
    'local recycling/repair conditions': 'where it can really be recycled or repaired',
    'testing standard': 'the test or standard used',
    'comparator product/service': 'what it is compared with',
    'equivalent comparison basis': 'that both are compared in the same way',
    'data date': 'how recent the data are',
    'maintenance of updated information': 'how the comparison is kept up to date',
    'emission scopes': 'which emissions are counted',
    'baseline': 'the starting point',
    'actual reductions vs offsets': 'real reductions, apart from offsetting',
    'residual emissions': 'the emissions that are left',
    'transition-plan milestones': 'the steps of the plan, with dates',
    'certification scheme owner': 'who owns the label or scheme',
    'criteria': 'the criteria of the label',
    'audit basis': 'how it is audited',
    'validity period': 'how long it is valid',
    'supplier-tier coverage': 'which suppliers are covered (direct suppliers only, or further)',
    'audit/assessment methodology': 'how suppliers are checked',
    'corrective-action closure rate': 'how many problems found were fixed',
    'remediation examples': 'examples of problems that were put right',
    'worker voice or grievance mechanism': 'how workers can raise a concern',
    'grievance channels': 'how people can raise a concern',
    'tracking of outcomes': 'how outcomes are followed up',
    'remedy process': 'how harm is put right',
    'salient human-rights risk assessment': 'the main human-rights risks you found',
    'due-diligence steps': 'the steps you take to find and prevent risks',
    'supplier and product traceability': 'tracing products and suppliers back to their origin',
    'import/export and withdrawal response procedure': 'what you do when a product must be withdrawn',
    'remediation and disengagement criteria': 'when you put things right and when you stop working with a supplier',
}


def proof_item(item):
    text = ' '.join(str(item or '').split())
    plain = PROOF.get(text.lower().rstrip('.'))
    return plain or text


def passage_link(url, passage):
    """The web address with a text fragment, so that the browser (Chrome, Edge, Safari, Firefox) opens the page at the quoted passage and
    marks it. A PDF, an address that already has a fragment, or a passage that is not the literal page text gets the plain address."""
    url = str(url or '')
    text = ' '.join(str(passage or '').split()).strip(' "“”‘’')
    if (not re.match(r'https?://', url, re.I) or '#' in url or re.search(r'\.pdf(?:$|\?)', url, re.I)
            or not text or '…' in text or '...' in text or text.lower().startswith('context:')):
        return url
    words = text.split()
    words[0] = words[0].lstrip('([{\'"“‘—–-')
    words[-1] = words[-1].rstrip('.,;:!?)]}\'"”’—–-')
    words = [w for w in words if w]
    if len(words) < 3:
        return url
    enc = lambda s: quote(s, safe='').replace('-', '%2D')
    part = enc(' '.join(words)) if len(words) <= 8 else enc(' '.join(words[:5])) + ',' + enc(' '.join(words[-4:]))
    return f'{url}#:~:text={part}'
