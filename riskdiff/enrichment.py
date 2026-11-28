"""Explainable risk categories and source-grounded extractive summaries.

No claims are generated from outside the two passages. Categories are heuristic
multi-label tags; the primary tag is a deterministic highest-hit selection.
"""
import re
from difflib import SequenceMatcher

CATEGORY_PATTERNS = {
    'cybersecurity': [r'\bcyber\w*', r'\bransomware\b', r'\bmalware\b', r'\bdata breach\w*', r'\bunauthorized access\b', r'\binformation security\b'],
    'regulatory': [r'\bregulat\w*', r'\blegislat\w*', r'\bcompliance\b', r'\blitigation\b', r'\bantitrust\b', r'\blawsuits?\b', r'\bexport controls?\b', r'\bsanctions?\b', r'\bprivacy laws?\b'],
    'supply_chain': [r'\bsuppl(?:y|ier)\w*', r'\bmanufactur\w*', r'\blogistics\b', r'\bshortages?\b', r'\braw materials?\b', r'\bcomponents?\b', r'\bcontract manufacturers?\b'],
    'competition': [r'\bcompet(?:it\w*|e|es|ing)\b', r'\bmarket share\b', r'\bpricing pressure\b', r'\bsubstitute products?\b'],
    'financial_condition': [r'\bliquidity\b', r'\bcredit\b', r'\bdebt\b', r'\bcash flows?\b', r'\bimpairment\b', r'\bfinancing\b', r'\bcapital requirements?\b', r'\binterest rates?\b'],
    'macroeconomic': [r'\binflation\b', r'\brecession\b', r'\bmacroeconomic\b', r'\beconomic\b', r'\bgeopolitical\b', r'\bforeign exchange\b', r'\bcurrenc\w*', r'\btariffs?\b', r'\bpandemic\b', r'\barmed conflicts?\b'],
}
CATEGORY_NAMES = tuple(CATEGORY_PATTERNS) + ('other',)


def categorize(text):
    evidence = {name: sorted({m.group(0).lower() for pattern in patterns
                             for m in re.finditer(pattern, text, flags=re.I)})
                for name, patterns in CATEGORY_PATTERNS.items()}
    active = sorted((name for name in evidence if evidence[name]), key=lambda name: (-len(evidence[name]), name))
    return {'risk_category': active[0] if active else 'other', 'risk_categories': active or ['other'],
            'category_evidence': {name: evidence[name] for name in active}, 'category_method': 'keyword_rules_v1'}


def sentence_spans(text):
    """Return exact source spans; protect abbreviations, quotes and decimals."""
    marker = '\ue000'
    protected = re.sub(r'\b(?:[A-Za-z]\.){2,}', lambda m: m.group().replace('.', marker), text)
    protected = re.sub(r'\b(?:Inc|Corp|Co|Ltd|No|Mr|Mrs|Dr|vs)\.', lambda m: m.group().replace('.', marker), protected)
    protected = re.sub(r'(?<=\d)\.(?=\d)', marker, protected)
    start = 0
    spans = []
    for boundary in re.finditer(r'[.!?][\"\u201d\u2019)]*\s+', protected):
        end = boundary.end()
        while end > start and text[end-1].isspace():
            end -= 1
        spans.append((start, end))
        start = boundary.end()
    if text[start:].strip():
        spans.append((start, len(text.rstrip())))
    return [(a, b) for a, b in spans if b > a]


def summarize(old, new, label, max_chars=420):
    source = new or old
    side = 'new' if new else 'old'
    spans = sentence_spans(source) or [(0, len(source))]
    if old and new and label not in ('Unchanged', 'Minor rewording'):
        previous = [old[a:b] for a, b in sentence_spans(old)] or [old]
        viable = [(a, b) for a, b in spans if len(source[a:b].split()) >= 6] or spans
        def familiarity(span):
            candidate = source[span[0]:span[1]].lower().split()
            return max(SequenceMatcher(None, candidate, s.lower().split(), autojunk=False).ratio() for s in previous)
        start, end = min(viable, key=familiarity)
    else:
        start, end = spans[0]
    truncated = end-start > max_chars
    end = min(end, start+max_chars)
    return {'summary': source[start:end] + ('…' if truncated else ''), 'summary_kind': 'extractive',
            'summary_evidence': {'side': side, 'start': start, 'end': end, 'truncated': truncated}}


def enrich(row):
    old = (row.get('old') or {}).get('text', '')
    new = (row.get('new') or {}).get('text', '')
    return {**categorize(new or old), **summarize(old, new, row['label'])}
