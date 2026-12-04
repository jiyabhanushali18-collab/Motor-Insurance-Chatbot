import difflib
import json
import math
import re
from collections import Counter
from pathlib import Path

# Paths
BACKEND_DIR = Path(__file__).parent
CHUNKS_PATH = BACKEND_DIR / "policy_chunks.json"
CLEANED_TEXT_PATH = BACKEND_DIR / "cleaned_policy.txt"

with open(CHUNKS_PATH, "r", encoding="utf-8") as file:
    chunks = json.load(file)

if CLEANED_TEXT_PATH.exists():
    _FULL_CORPUS_TEXT = CLEANED_TEXT_PATH.read_text(encoding="utf-8").lower()
else:
    _FULL_CORPUS_TEXT = "\n".join(c["content"] for c in chunks).lower()

STOP_WORDS = {
    "what", "is", "are", "the", "a", "an", "of",
    "in", "on", "to", "for", "and", "or", "my",
    "me", "does", "do", "can", "how", "who",
    "when", "where", "why", "it", "this", "that",
    "its", "their", "with", "by", "from", "about",
    "under", "tell", "explain", "please", "give",
    "would", "could", "should", "be", "been", "being",
    "have", "has", "had", "if", "any", "all", "no",
    "not", "only", "also", "more", "some", "which"
}

# Domain terms that may be asked about even if absent from the Act;
# never fuzzy-correct these into unrelated corpus words.
PROTECTED_DOMAIN_TERMS = {
    "comprehensive", "owndamage", "bumper", "cashless", "depreciation",
    "deductible", "add", "addon", "addons", "roadside", "theft",
    "flood", "earthquake", "fire", "windshield", "bonus", "ncb", "idv",
    "renewal", "premium", "own", "self", "personal"
}

_FOOTNOTE_START_RE = re.compile(
    r"^\s*\d{1,3}[A-Z]?\.\s+(?:(?:Ins|Subs|Omitted|Added|Rep)\b|"
    r".*?\b(?:by Act|by s\.|ibid\.|omitted|renumbered|inserted|substituted))",
    re.IGNORECASE,
)

_SECTION_START_RE = re.compile(r"^\s*(\d{1,3}[A-Z]?)\.\s+(.+)", re.DOTALL)
_BODY_START_RE = re.compile(
    r"^\s*1\.\s+Short title, extent and commencement\.—", re.IGNORECASE
)
_SCHEDULE_START_RE = re.compile(
    r"(?m)^\s*(?:\d+\[)?THE\s+(?:FIRST|SECOND)\s+SCHEDULE\b"
)
_UNIT_FOLLOWED_RE = re.compile(
    r"^(?:days?|months?|years?|weeks?|hours?|rupees|rs\.?|km|cc|"
    r"percent|%|persons?|people|vehicles?|times?)\b",
    re.IGNORECASE,
)


def tokenize(text):
    words = re.findall(r"\b[a-zA-Z0-9]+\b", text.lower())
    normalized_words = []

    for word in words:
        if word in STOP_WORDS:
            continue

        if word.endswith("ies") and len(word) > 4:
            word = word[:-3] + "y"
        elif word.endswith("s") and not word.endswith("ss") and len(word) > 3:
            word = word[:-1]

        normalized_words.append(word)

    return normalized_words


def _extract_section_title(content):
    """Extract a clean section title from the first lines of a section chunk."""
    first_two_lines = " ".join(content.splitlines()[:2]).strip()
    match = re.match(r"^\s*\d{1,3}[A-Z]?\.\s+(.+?)(?:—|–)", first_two_lines)
    if match:
        return re.sub(r"\s+", " ", match.group(1)).strip().rstrip(".")
    first_line = content.splitlines()[0].strip()
    match_line = re.match(r"^\s*\d{1,3}[A-Z]?\.\s+(.+)", first_line)
    if match_line:
        return match_line.group(1).strip().rstrip(".")
    return "Policy extract"


def _build_index():
    """Precompute BM25 corpus statistics and legal section metadata once."""
    body_started = False
    schedule_started = False
    current_section = None
    current_title = "Policy extract"

    document_data = []
    document_frequency = Counter()
    section_index = {}  # section_number_lower -> list of doc indices
    chunk_meta = {}     # chunk_id -> metadata dict
    vocabulary = set()

    for chunk in chunks:
        chunk_id = chunk["chunk_id"]
        content = chunk["content"]

        # Skip Table of Contents (Arrangement of Sections) before Section 1 body
        if not body_started:
            if _BODY_START_RE.match(content):
                body_started = True
            else:
                continue

        # Skip multi-heading index blocks if any remain
        section_headings = re.findall(r"(?m)^\s*\d{1,3}[A-Z]?\.\s+[A-Z]", content)
        if len(section_headings) >= 8:
            continue

        if _SCHEDULE_START_RE.search(content):
            schedule_started = True

        is_continuation = True
        if not schedule_started:
            if not _FOOTNOTE_START_RE.match(content):
                sec_match = _SECTION_START_RE.match(content)
                if sec_match:
                    current_section = sec_match.group(1).lower()
                    current_title = _extract_section_title(content)
                    is_continuation = False
        else:
            current_section = None
            current_title = "Schedule"

        words = tokenize(content)
        word_counts = Counter(words)

        doc_idx = len(document_data)
        meta = {
            "chunk_id": chunk_id,
            "section_number": current_section.upper() if current_section else None,
            "section_title": current_title,
            "is_continuation": is_continuation,
            "is_schedule": schedule_started,
        }
        chunk_meta[chunk_id] = meta

        document_data.append({
            "chunk": chunk,
            "meta": meta,
            "words": words,
            "counts": word_counts,
        })

        for word in set(words):
            document_frequency[word] += 1
            if len(word) >= 5 and not word.isdigit():
                vocabulary.add(word)

        if current_section:
            section_index.setdefault(current_section, []).append(doc_idx)

    total_documents = len(document_data)
    average_length = (
        sum(len(doc["words"]) for doc in document_data) / total_documents
        if total_documents
        else 0.0
    )

    return {
        "document_data": document_data,
        "document_frequency": document_frequency,
        "total_documents": total_documents,
        "average_length": average_length,
        "section_index": section_index,
        "chunk_meta": chunk_meta,
        "vocabulary": sorted(vocabulary),
    }


_INDEX = _build_index()


def _correct_typos(words):
    """Apply conservative fuzzy spelling correction against corpus vocabulary."""
    vocab = _INDEX["vocabulary"]
    df = _INDEX["document_frequency"]
    corrected = []
    for word in words:
        if (
            len(word) >= 5
            and not word.isdigit()
            and word not in df
            and word not in PROTECTED_DOMAIN_TERMS
        ):
            matches = difflib.get_close_matches(word, vocab, n=1, cutoff=0.84)
            if matches:
                corrected.append(matches[0])
                continue
        corrected.append(word)
    return corrected


def expand_query(question):
    words = _correct_typos(tokenize(question))
    expanded = list(words)

    question_lower = re.sub(r"[-–—]", " ", question.lower())
    corrected_text = " ".join(words)

    def has_phrase(phrase):
        return phrase in question_lower or phrase in corrected_text

    if has_phrase("motor insurance"):
        expanded.extend([
            "vehicle", "policy", "insurance",
            "third", "party", "liability"
        ])

    if has_phrase("third party"):
        expanded.extend([
            "liability", "insurance", "bodily",
            "injury", "property", "damage",
            "death", "policy", "risk"
        ])

    if any(has_phrase(term) for term in [
        "what is third party insurance",
        "meaning of third party insurance",
        "explain third party insurance",
        "third party insurance",
    ]):
        expanded.extend([
            "necessity", "requirements", "authorised",
            "insurer", "public", "vehicle", "coverage"
        ])

    if has_phrase("own vehicle") or has_phrase("own damage"):
        expanded.extend([
            "third", "party", "property", "liability",
            "policy", "insured", "requirement"
        ])

    if has_phrase("cover note"):
        expanded.extend([
            "cover", "note", "certificate", "registering",
            "authority", "expiry", "prescribed"
        ])

    if has_phrase("certificate of insurance") or has_phrase("certificate insurance"):
        expanded.extend([
            "certificate", "insurance", "prescribed", "form",
            "particular", "transfer", "produce"
        ])

    if "146" in question_lower or (
        has_phrase("exception") and has_phrase("insurance")
    ):
        expanded.extend([
            "necessity", "government", "commercial",
            "enterprise", "local", "authority",
            "transport", "undertaking", "exempt",
            "fund", "vehicle", "hazardous", "goods"
        ])

    if has_phrase("claims tribunal") or has_phrase("claim procedure"):
        expanded.extend([
            "accident", "compensation", "claim",
            "procedure", "power", "adjudicate",
            "inquiry", "establish", "tribunal", "award"
        ])

    if has_phrase("hit and run"):
        expanded.extend(["compensation", "grievous", "hurt", "death", "solatium"])

    if has_phrase("no fault"):
        expanded.extend(["disablement", "permanent", "compensation", "liability"])

    if has_phrase("function"):
        expanded.extend([
            "procedure", "power", "duty",
            "responsibility", "role"
        ])

    if has_phrase("exclusion") or has_phrase("exclude") or has_phrase("exception"):
        expanded.extend([
            "excluding", "exempt", "exception", "proviso",
            "breach", "condition", "void", "146", "147", "149"
        ])

    return expanded


def resolve_section_from_text(text):
    """
    Extract (section_number, subsection_number, explicit) from user text.
    Avoids false positives on durations/amounts like '14 days' or years like '1988'.
    """
    text_lower = text.lower()

    # 1. Explicit "section 149(2)", "sec. 147 subsection 3", "s. 146"
    explicit_match = re.search(
        r"\b(?:sections?|secs?\.?|s\.)\s*(\d{1,3}[a-z]?)\b"
        r"(?:\s*(?:\(\s*(\d+)\s*\)|(?:sub-?sections?|sub\s+sec\.?)\s*\(?(\d+)\)?))?",
        text_lower,
    )
    if explicit_match:
        sec = explicit_match.group(1)
        sub = explicit_match.group(2) or explicit_match.group(3)
        return sec, sub, True

    # 2. Compact notation like "149(2)" or "146(3)" or "149 subsection 2"
    compact_match = re.search(
        r"\b(\d{1,3}[a-z]?)\s*"
        r"(?:\(\s*(\d+)\s*\)|sub-?sections?\s*\(?(\d+)\)?)",
        text_lower,
    )
    if compact_match:
        sec = compact_match.group(1)
        sub = compact_match.group(2) or compact_match.group(3)
        if sec in _INDEX["section_index"]:
            return sec, sub, True

    # 3. Standalone section number (e.g. "Explain 149"), only if known section,
    # not preceded by subsection/clause markers, and not followed by units
    for num_match in re.finditer(r"\b(\d{1,3}[a-z]?)\b", text_lower):
        sec = num_match.group(1)
        if sec not in _INDEX["section_index"]:
            continue
        preceding = text_lower[:num_match.start()].rstrip()
        if re.search(r"(?:sub-?sections?|sub\s+sec\.?|clauses?|para(?:graph)?s?|items?|rules?|\()\s*$", preceding):
            continue
        trailing = text_lower[num_match.end():].lstrip()
        if _UNIT_FOLLOWED_RE.match(trailing):
            continue
        return sec, None, False

    return None, None, False


def term_exists_in_corpus(phrase):
    """Check whether a phrase/word appears in the supplied policy text."""
    return phrase.lower() in _FULL_CORPUS_TEXT


def get_corpus_stats():
    """Return summary metadata about the indexed policy knowledge base."""
    return {
        "total_chunks": len(chunks),
        "indexed_chunks": _INDEX["total_documents"],
        "total_sections": len(_INDEX["section_index"]),
    }


def _compute_bm25_score(query_words, doc):
    total_documents = _INDEX["total_documents"]
    average_length = _INDEX["average_length"]
    document_frequency = _INDEX["document_frequency"]

    if total_documents == 0 or average_length == 0:
        return 0.0

    k1 = 1.5
    b = 0.75
    score = 0.0
    document_length = len(doc["words"])

    for word in query_words:
        frequency = doc["counts"].get(word, 0)
        if frequency == 0:
            continue

        doc_freq = document_frequency[word]
        idf = math.log(
            1 + (total_documents - doc_freq + 0.5) / (doc_freq + 0.5)
        )
        numerator = frequency * (k1 + 1)
        denominator = frequency + k1 * (
            1 - b + b * (document_length / average_length)
        )
        score += idf * (numerator / denominator)

    return score


def _format_result(doc, score):
    meta = doc["meta"]
    return {
        "chunk_id": meta["chunk_id"],
        "content": doc["chunk"]["content"],
        "score": round(score, 3),
        "section_number": meta["section_number"],
        "section_title": meta["section_title"],
        "is_continuation": meta["is_continuation"],
    }


def search_knowledge(question, top_k=5):
    query_words = expand_query(question)
    document_data = _INDEX["document_data"]
    section_index = _INDEX["section_index"]

    if not document_data:
        return []

    target_section, target_subsection, is_explicit = resolve_section_from_text(
        question
    )

    # If user explicitly asked for a section number that does not exist in the document
    if target_section and is_explicit and target_section not in section_index:
        return []

    # Exact whole-section or subsection retrieval
    if target_section and target_section in section_index:
        sec_doc_indices = section_index[target_section]

        if not target_subsection:
            # Return all chunks of the section (up to 12) in document order
            # so complete sections like Section 149 (8 chunks) are never truncated
            # and unrelated sections are not mixed in as filler.
            if len(sec_doc_indices) <= max(top_k, 12):
                return [
                    _format_result(
                        document_data[idx],
                        1000.0 + _compute_bm25_score(query_words, document_data[idx]),
                    )
                    for idx in sec_doc_indices
                ]
            # Very large section (e.g. Section 2 Definitions): rank within section
            scored = [
                (
                    document_data[idx],
                    1000.0 + _compute_bm25_score(query_words, document_data[idx]),
                )
                for idx in sec_doc_indices
            ]
            scored.sort(key=lambda item: item[1], reverse=True)
            return [_format_result(d, s) for d, s in scored[: max(top_k, 10)]]

        # Specific subsection requested (e.g. Section 149(2), 149(3)):
        subsection_pattern = re.compile(
            rf"(?m)^\s*\(\s*{re.escape(target_subsection)}\s*\)"
        )
        next_subsection_pattern = re.compile(r"(?m)^\s*\(\s*\d+\s*\)")

        matched_indices = []
        capturing_continuation = False

        for idx in sec_doc_indices:
            content = document_data[idx]["chunk"]["content"]
            # Strip repeated section heading line when checking subsection start
            body_lines = content.splitlines()
            check_text = (
                "\n".join(body_lines[1:])
                if body_lines and not document_data[idx]["meta"]["is_continuation"]
                else content
            )

            if subsection_pattern.search(content):
                matched_indices.append(idx)
                capturing_continuation = True
                continue

            if capturing_continuation:
                # Stop once a different numbered subsection begins
                if next_subsection_pattern.search(check_text):
                    capturing_continuation = False
                else:
                    matched_indices.append(idx)

        if matched_indices:
            return [
                _format_result(
                    document_data[idx],
                    1050.0 + _compute_bm25_score(query_words, document_data[idx]),
                )
                for idx in matched_indices
            ]

        # Fallback: return all chunks of that section if subsection marker wasn't isolated
        return [
            _format_result(
                document_data[idx],
                1000.0 + _compute_bm25_score(query_words, document_data[idx]),
            )
            for idx in sec_doc_indices[: max(top_k, 10)]
        ]

    if not query_words:
        return []

    # Standard BM25 search across all indexed body chunks
    results = []
    for doc in document_data:
        score = _compute_bm25_score(query_words, doc)
        if score > 0:
            results.append(_format_result(doc, score))

    results.sort(key=lambda item: item["score"], reverse=True)
    return results[:top_k]
