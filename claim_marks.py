"""Which words of a quoted passage are the claim words (v101.4). Used by the report and by the web page, so that both mark the
same words and no quoted claim stays without a mark.

Three steps, the first that finds something wins for the broad lists:
1. the words the rules or the AI reader flagged, plus the unmistakable claim words of the three languages (always marked);
2. when nothing of that stands in the passage: the topic words (climate, emissions, wages, safety ...);
3. when still nothing: the whole passage, because it was retained as a whole."""
import re

_QUOTES = {0x2019: "'", 0x2018: "'", 0x2032: "'", 0x02BC: "'", 0x00A0: " ", 0x202F: " ", 0x2009: " ", 0x2010: "-", 0x2011: "-",
           0x2012: "-", 0x2013: "-"}


def fold(text):
    """Lower case, one kind of apostrophe, space and hyphen. The length stays the same, so positions stay valid."""
    return "".join(c.lower() if len(c.lower()) == 1 else c for c in str(text or "").translate(_QUOTES))


# unmistakable claim words and expressions (matched on folded text)
_CLAIM = re.compile(
    r"(?<![\w])(?:"
    # English
    r"eco[- ]?friendly|environmentally[- ](?:friendly|responsible|conscious)|climate[- ](?:neutral|friendly|positive)|carbon[- ](?:neutral|negative|free)|"
    r"co2[- ]neutral|net[- ]zero|zero[- ](?:emission|waste|carbon)s?|sustainab(?:le|ly|ility)|green(?:er|est)?|ecological(?:ly)?|biodegradable|compostable|recyclable|"
    r"renewable|responsibl[ey](?: sourced)?|ethical(?:ly)?|fair(?:ly)?|human rights|labou?r rights|"
    # Dutch
    r"(?:milieu|klimaat|natuur)(?:vriendelijk\w*|bewust\w*|neutra\w*|positie\w*)|duurza\w+|verduurza\w+|co2[- ]?neutra\w*|klimaatneutra\w*|"
    r"groene?\b|groener\w*|ecologisch\w*|biologisch afbreekba\w+|composteerba\w+|recycle?erba\w+|hernieuwba\w+|verantwoorde?|ethisch\w*|eerlijke?|mensenrechten|arbeidsrechten|"
    # French
    r"respectueu(?:x|se|ses) (?:de l'environnement|du climat|de la nature|de la planete|de la planète)|durables?|durablement|durabilit[eé]|"
    r"[eé]cologiques?|[eé]coresponsables?|neutres? en carbone|neutralit[eé] carbone|biod[eé]gradables?|compostables?|recyclables?|renouvelables?|"
    r"vertes?|responsables?|[eé]thiques?|[eé]quitables?|droits (?:de l'homme|humains|du travail)"
    r")(?![\w])")

# topic words: only when nothing above and no flagged word stands in the passage
_TOPIC = re.compile(
    r"(?<![\w])(?:"
    r"climate|carbon|co2|emissions?|environment\w*|nature|biodiversity|recycl\w+|waste|plastic|energy|water|footprint|impact|organic|natural|"
    r"human rights|labou?r rights|wages?|salar\w+|safe\w*|health\w*|diversity|inclusi\w+|equal\w*|forced labou?r|child labou?r|suppliers?|"
    r"klimaat\w*|uitstoot|emissies?|milieu\w*|natuur|biodiversiteit|gerecycle\w+|afval|plastic|energie|water|voetafdruk|impact|plantaardig\w*|"
    r"mensenrechten|arbeidsrechten|loon|lonen|veilig\w*|gezond\w*|diversiteit|inclusie\w*|gelijk\w*|dwangarbeid|kinderarbeid|leveranciers?|"
    r"climat\w*|carbone|[eé]missions?|environnement\w*|nature|biodiversit[eé]|recycl\w+|d[eé]chets|plastique|[eé]nergie|eau|empreinte|v[eé]g[eé]ta\w+|"
    r"droits (?:de l'homme|humains)|droit du travail|salaires?|s[eé]curit[eé]|s[ûu]rs?|sant[eé]|diversit[eé]|inclusion|[eé]galit[eé]|travail forc[eé]|fournisseurs?|"
    r"(?:moins|minder|less|fewer|lower) (?:de |d')?\w+"
    r")(?![\w])")


# words a flagged phrase may end with and that are no claim words ("respectueuse de l'environnement dans")
_TRAILING = {"a", "and", "at", "dans", "de", "des", "du", "en", "et", "for", "het", "in", "la", "le", "les", "met", "of", "on", "pour", "the", "to",
             "van", "voor"}


def _phrase_pattern(phrase):
    words = [w for w in re.split(r"[\s\-]+", fold(phrase).strip(" .,;:!?\"'()")) if w]
    while len(words) > 1 and words[-1] in _TRAILING:
        words.pop()
    if not words or len("".join(words)) < 2:
        return None
    # an ending for the plural or the adjective form ("durable" - "durables", "ecologisch" - "ecologische")
    return r"(?<![\w])" + r"[\s\-]+".join(re.escape(w) for w in words) + r"(?:e|es|s|en)?(?![\w])"


def find(text, phrase):
    """Position of a phrase in a text, whatever the apostrophes, spaces and hyphens; -1 when it is not there."""
    return fold(text).find(fold(phrase)) if phrase else -1


def spans(text, phrases=()):
    """[(start, end)] of the words to mark in `text`, in order and without overlap. Never empty for a text with letters."""
    low = fold(text)
    found = []
    for phrase in phrases or ():
        pattern = _phrase_pattern(phrase)
        if pattern:
            found += [m.span() for m in re.finditer(pattern, low)]
    found += [m.span() for m in _CLAIM.finditer(low)]
    if not found:
        found = [m.span() for m in _TOPIC.finditer(low)]
    if not found:
        body = re.search(r"\w[\s\S]*\w", low)
        return [body.span()] if body else []
    merged = []
    for start, end in sorted(found):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def has_claim_word(text):
    """True when the text itself contains a claim word (`words` falls back to the whole text when it does not)."""
    return bool(_CLAIM.search(fold(text or "")))


def relevant_phrases(claim_type, phrases):
    """The phrases a report may mark and quote around. For wording that is itself the problem (generic, absolute) a long phrase
    without a claim word of its own ("milieubeleid van Lidl haar eerste duidelijke vruchten") is not one."""
    kept = [re.sub(r"\s+", " ", str(p)).strip() for p in phrases or () if p and str(p).strip()]
    if re.match(r"(?:generic|absolute)", str(claim_type or "").strip(), re.I):
        kept = [x for x in kept if len(x.split()) <= 3 or has_claim_word(x)]
    return kept


def words(text, phrases=()):
    """The marked words as they stand in the text, each once."""
    out = []
    for start, end in spans(text, phrases):
        if text[start:end] not in out:
            out.append(text[start:end])
    return out


def mark(text, phrases, opening, closing, escape):
    """`text` escaped, with every claim word between `opening` and `closing`."""
    out, position = [], 0
    for start, end in spans(text, phrases):
        out += [escape(text[position:start]), opening, escape(text[start:end]), closing]
        position = end
    return "".join(out) + escape(text[position:])
