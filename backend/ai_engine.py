import logging
import os
import re
import time
from pathlib import Path

from dotenv import load_dotenv
from google import genai
from google.genai import errors as genai_errors

from .knowledge_base import (
    get_corpus_stats,
    resolve_section_from_text,
    search_knowledge,
    term_exists_in_corpus,
)

# Load environment variables from backend/.env
BACKEND_DIR = Path(__file__).parent
load_dotenv(BACKEND_DIR / ".env")

DEFAULT_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
DEFAULT_MAX_OUTPUT_TOKENS = int(os.getenv("GEMINI_MAX_OUTPUT_TOKENS", "2500"))
DEFAULT_TEMPERATURE = float(os.getenv("GEMINI_TEMPERATURE", "0.2"))

AVAILABLE_MODELS = [
    "gemini-2.5-flash",
    "gemini-2.5-pro",
    "gemini-2.0-flash",
]

_FOLLOWUP_MARKERS_RE = re.compile(
    r"\b(?:it|its|they|them|their|those|these|that|this|same|above|"
    r"such|subsection|sub-section|clause|proviso|explanation|"
    r"what about|how about|does it|is it|can it|do they|are they)\b",
    re.IGNORECASE,
)

_SUBSECTION_ONLY_RE = re.compile(
    r"\b(?:sub-?section|sub\s+sec\.?|clause)\s*\(?\s*(\d+)\s*\)?",
    re.IGNORECASE,
)

_ABSENT_CONCEPT_TERMS = [
    ("comprehensive", "comprehensive insurance"),
    ("own damage", "own-damage coverage"),
    ("own-damage", "own-damage coverage"),
    ("zero depreciation", "zero depreciation / bumper-to-bumper add-on"),
    ("bumper to bumper", "bumper-to-bumper add-on"),
    ("no claim bonus", "no claim bonus (NCB)"),
    ("ncb", "no claim bonus (NCB)"),
    ("cashless", "cashless garage/claim facility"),
    ("idv", "Insured Declared Value (IDV)"),
    ("roadside assistance", "roadside assistance"),
]


class AIEngineError(Exception):
    """Structured error raised when AI generation fails or is misconfigured."""

    def __init__(self, message, status_code=502, error_code="ai_engine_error"):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.error_code = error_code


def _get_api_key():
    load_dotenv(BACKEND_DIR / ".env", override=False)
    return os.getenv("GEMINI_API_KEY", "").strip()


def is_gemini_configured():
    key = _get_api_key()
    return bool(key and not key.startswith("your_"))


def get_engine_config():
    """Return non-secret runtime configuration for health/config endpoints."""
    stats = get_corpus_stats()
    return {
        "model": DEFAULT_MODEL,
        "available_models": AVAILABLE_MODELS,
        "max_output_tokens": DEFAULT_MAX_OUTPUT_TOKENS,
        "temperature": DEFAULT_TEMPERATURE,
        "gemini_configured": is_gemini_configured(),
        "document_name": "The Motor Vehicles Act, 1988 (policy.pdf)",
        **stats,
    }


def _create_client():
    api_key = _get_api_key()
    if not api_key or api_key.startswith("your_"):
        raise AIEngineError(
            "GEMINI_API_KEY is missing or unconfigured. Please set it in backend/.env.",
            status_code=503,
            error_code="missing_api_key",
        )
    return genai.Client(api_key=api_key)


def _build_retrieval_query(question, history):
    """
    Resolve follow-up questions using recent conversation history so retrieval
    captures the right section or topic (e.g., 'Does it cover my own vehicle?'
    after 'What is third-party insurance?', or 'Explain subsection 2' after
    'What is Section 149?').
    """
    if not history:
        return question

    sec, sub, _ = resolve_section_from_text(question)

    # Case 1: User asks about a subsection without repeating the section number
    sub_only = _SUBSECTION_ONLY_RE.search(question)
    if not sec and sub_only:
        sub_num = sub_only.group(1)
        for msg in reversed(history[-8:]):
            prev_sec, _, _ = resolve_section_from_text(msg.get("content", ""))
            if prev_sec:
                return f"Section {prev_sec}({sub_num}) {question}"

    # Case 2: Anaphora or short follow-up referencing prior topic
    word_count = len(re.findall(r"\b\w+\b", question))
    if not sec and (_FOLLOWUP_MARKERS_RE.search(question) or word_count <= 6):
        prior_user_msgs = [
            m.get("content", "").strip()
            for m in history[-8:]
            if m.get("role") == "user" and m.get("content", "").strip()
        ]
        if prior_user_msgs:
            last_topic = prior_user_msgs[-1]
            # Avoid duplicating if identical
            if last_topic.lower() != question.lower():
                return f"{last_topic} — {question}"

    return question


def _detect_absent_concepts(question):
    """Check if the question asks about insurance concepts absent from the PDF."""
    q_lower = question.lower()
    missing_notes = []
    seen_labels = set()

    for phrase, label in _ABSENT_CONCEPT_TERMS:
        if phrase in q_lower and label not in seen_labels:
            if not term_exists_in_corpus(phrase):
                seen_labels.add(label)
                missing_notes.append(
    f"RETRIEVAL NOTE: The term/concept '{label}' does not appear "
    f"in the available knowledge base. "
    f"Do NOT invent details about {label}; clearly state that "
    f"the information is not specified in the Motor Vehicles Act, 1988."
)

    return "\n".join(missing_notes)


def _is_answer_unavailable(answer_text, sources):
    if not sources:
        return True
    lower = answer_text.lower()
    unavailable_phrases = [
        "not specified in the available policy document",
        "not specified in the supplied",
        "not covered or mentioned in the supplied",
        "does not contain information about",
        "not mentioned in the available policy document",
    ]
    return any(phrase in lower for phrase in unavailable_phrases)


def answer_question(
    question,
    history=None,
    model=None,
    max_output_tokens=None,
    temperature=None,
):
    """
    Generate a concise, legally accurate AI-powered answer using
    relevant information retrieved from the motor insurance policy document.
    """
    if not isinstance(question, str) or not question.strip():
        raise ValueError("Question cannot be empty.")

    question = question.strip()
    active_model = (model or DEFAULT_MODEL).strip()
    active_max_tokens = int(
        max_output_tokens if max_output_tokens is not None else DEFAULT_MAX_OUTPUT_TOKENS
    )
    active_temperature = float(
        temperature if temperature is not None else DEFAULT_TEMPERATURE
    )

    # Bound configuration safely
    active_max_tokens = max(128, min(active_max_tokens, 4096))
    active_temperature = max(0.0, min(active_temperature, 1.0))

    # Step 1: Resolve follow-up context and retrieve relevant policy chunks
    retrieval_query = _build_retrieval_query(question, history)
    question_lower = retrieval_query.lower()

    comparison_question = (
        "third" in question_lower
        and "comprehensive" in question_lower
        and any(word in question_lower for word in [
            "difference", "compare", "comparison", "versus", "vs"
        ])
    )

    comparison_note = ""

    if comparison_question:
        third_party_results = search_knowledge(
            "What is third-party insurance?",
            top_k=5
        )
        comprehensive_results = search_knowledge(
            "What is comprehensive insurance?",
            top_k=5
        )

        results = [
            result for result in third_party_results
            if result["score"] >= 8
        ]

        if term_exists_in_corpus("comprehensive"):
            relevant_comprehensive = [
                result for result in comprehensive_results
                if result["score"] >= 8
            ]
        else:
            relevant_comprehensive = []

        seen_ids = {r["chunk_id"] for r in results}
        for r in relevant_comprehensive:
            if r["chunk_id"] not in seen_ids:
                results.append(r)
                seen_ids.add(r["chunk_id"])

        if not relevant_comprehensive:
            comparison_note = (
                "\nRETRIEVAL NOTE: The search did not find information "
                "about comprehensive insurance in the supplied policy document."
            )
    else:
        results = search_knowledge(retrieval_query, top_k=8)

    if not results:
        return {
            "answer": (
                "This information is not specified in the "
                "available policy document."
            ),
            "sources": [],
            "model": active_model,
            "is_unavailable": True,
            "resolved_query": retrieval_query,
        }

    # Step 2: Prepare policy context & absent-concept notes
    context_parts = []
    for result in results:
        sec_label = (
            f"Section {result['section_number']} - {result['section_title']}"
            if result.get("section_number")
            else result.get("section_title", "Policy extract")
        )
        context_parts.append(
            f"\n[Chunk ID: {result['chunk_id']} | {sec_label}]\n{result['content']}\n"
        )

    absent_notes = _detect_absent_concepts(question)
    context = "\n".join(context_parts)
    if comparison_note:
        context += "\n" + comparison_note
    if absent_notes:
        context += "\n" + absent_notes

    # Step 3: Prepare conversation history (recent 8 messages)
    conversation = ""
    if history:
        for message in history[-8:]:
            msg_content = (message.get("content") or "").strip()
            if not msg_content:
                continue
            role = "User" if message.get("role") == "user" else "Assistant"
            conversation += f"{role}: {msg_content}\n"

    # Step 4: Create AI prompt (preserving all tested legal rules for 146, 147, 149, 150, 151)
    prompt = f"""
You are MotorCare AI, a professional motor insurance assistant.

Answer the user's question using ONLY the information
available in your Motor Vehicles Act, 1988 knowledge base.

The knowledge base may answer only some parts of the user's
question. Answer all supported parts directly and naturally.
Do not repeatedly mention the knowledge base, supplied document,
or source document in your answers.

If information is unavailable, clearly and briefly state
that it is not specified in the Motor Vehicles Act, 1988.
Never invent legal provisions or insurance coverage details.

RESPONSE STYLE:
1. Keep answers clear, structured, and conversational.
2. Normally aim for 60-140 words for general questions, and use more words
   when necessary to explain multi-part legal sections accurately without
   omitting required conditions or subsections.
3. Use simple, beginner-friendly English while preserving exact legal meaning.
4. Answer only what the user has asked.
5. Format cleanly with Markdown: short bold headings, numbered subsections,
   and concise bullet points when helpful.
6. Avoid lengthy introductions and conclusions.
7. Do not repeat information.
8. Do not include unrelated suggestions.
9. Explain technical insurance terms briefly.

ACCURACY RULES:
1. Never invent policy information.
2. Never assume that something is covered.
3. Use conversation history to understand follow-up questions (such as
   "it", "that", "own vehicle", or "subsection 2").
4. Keep every answer focused on the current question.
5. Clearly identify which details are not available in the
   Motor Vehicles Act, 1988 knowledge base.

6. Never fill missing information using general knowledge.

7. If no relevant information is found for a concept
   (such as comprehensive insurance or own-damage coverage),
   clearly state that the information is not specified in
   the Motor Vehicles Act, 1988.

8. If no part of the question is answered by the retrieved
   information, say:
   "This information is not specified in the Motor Vehicles Act, 1988."
9. Explain coverage using the exact scope in the provisions.
10. Do not add procedures, government requirements,
    exceptions or legal conditions unless they are
    explicitly supported by the retrieved policy text.
11. For questions about legal sections, carefully distinguish
    between subsections, clauses, provisos and explanations.
12. Never reverse or change the meaning of a legal condition.
13. Preserve important qualifying words such as
    "commercial enterprise", "provided that" and "unless".
14. When explaining an exception, state exactly which
    category it applies to and all conditions attached to it.
15. When a provision contains an Explanation defining a term,
    include its separate categories instead of summarising
    them into one vague statement.
16. Do not replace the exact legal wording with an opposite
    or broader interpretation.
17. For Section 146(3), explain the three categories
    separately and do not merge them.
18. Explain that the exemption requires the relevant
    authority to have established and maintain a fund
    under the rules made under the Act.
19. Include the purpose of the fund: meeting third-party
    liabilities arising from the use of its vehicles.
20. Do not omit the separate cases listed in the
    Explanation to Section 146(3).
21. Never treat a certificate of insurance and a cover note
    as the same document.
22. Explain the certificate requirement under Section 147(3)
    separately from the cover note requirement under
    Section 147(4).
23. Do not add details about certificates or cover notes
    that are not explicitly present in the retrieved text.
24. Preserve the exact conditions and time periods stated
    in the relevant subsection.
25. When a question asks about the duties or provisions of
    an entire legal section, inspect all retrieved chunks
    belonging to that section before answering.
26. Do not explain only the first subsection when the
    question asks about the entire section.
27. For Section 149 (including questions about the duties of an insurer
    under Section 149), distinguish subsections (1), (2), (3), (4), (5),
    (6), and (7). Explain each relevant subsection separately and completely.
28. Explain the insurer's right to defend proceedings
    under Section 149(2), including all specified
    policy-condition breaches and material
    non-disclosure or false representation.
29. Explain the conditions attached to judgments from
    reciprocating countries under Section 149(3).
30. Explain the insurer's recovery rights under
    subsections (4) and (5) without confusing them.
31. Do not omit important conditions, exceptions,
    notice requirements, or recovery rights when
    summarising a legal provision.
32. When explaining Section 149(2), list the specific
    grounds on which an insurer may defend proceedings.
33. Explain the following grounds separately:
    (a) Use of the vehicle for a purpose not allowed
        by the policy.
    (b) Driving by a person who is not duly licensed
        or is disqualified from holding a driving licence.
    (c) Liability arising from war, civil war, riot
        or civil commotion.
    (d) The policy being obtained through material
        non-disclosure or a false representation
        of a material fact.
34. Do not merge these grounds into a vague phrase
    such as "policy breaches".
35. Do not add any defence ground that is not
    supported by the retrieved legal text.
36. For Section 150, explain subsections (1), (2),
    (3), and (4) separately.
37. Under Section 150(1), explain the transfer of
    the insured person's rights to the third party
    upon the specified insolvency or company events.
38. Under Section 150(2), explain the transfer of
    the deceased debtor's rights to the person
    entitled to the insured debt.
39. Under Section 150(3), explain that policy
    conditions attempting to avoid the policy or
    alter the parties' rights upon the specified
    events have no effect.
40. Under Section 150(4), distinguish both cases:
    (a) When the insurer's liability exceeds the
        insured person's liability to the third party,
        the insured retains rights to the excess.
    (b) When the insurer's liability is less than
        the insured person's liability to the third
        party, the third party retains rights to
        recover the balance from the insured.
41. Never confuse the excess payable to the insured
    with the balance recoverable by the third party.
42. For Section 151, explain all four subsections separately.
43. Under Section 151(1), explain the duty to disclose
    whether the person was insured or would have been
    insured if the policy had not been avoided or cancelled.
    Include the duty to provide policy particulars specified
    in the certificate of insurance.
44. Under Section 151(2), explain who must provide
    information during insolvency, deceased debtor
    administration, or specified company events.
    Include the purpose of ascertaining and enforcing
    rights transferred under Section 150.
45. Explain that policy conditions attempting to prevent
    or prohibit the giving of this information have no effect.
46. Under Section 151(3), explain that the insurer becomes
    subject to the same information duty when there are
    reasonable grounds for believing rights may have
    transferred to the claimant.
47. Under Section 151(4), include inspection and copying
    of insurance contracts, premium receipts and other
    relevant documents.
48. Do not claim that third-party insurance covers or does not
    cover damage to the insured person's own vehicle unless
    the retrieved legal text explicitly establishes this.
    Section 147 describes specified third-party liabilities.
    If asked about own-vehicle damage, explain that the Act
    does not specify this coverage. Do not infer a yes or no
    answer from the description of third-party liabilities.
PARTIAL INFORMATION & UNAVAILABLE INFORMATION HANDLING:
1. Break comparison or multi-part questions into separate parts.
2. Check each part independently.
3. Answer every part supported by the policy.
4. If one part is unavailable, do not reject the entire question.
5. Clearly state which details are not specified in the supplied document.
6. Never fill missing information using general knowledge.
7. If the context says no relevant information was found
   for a concept (such as comprehensive insurance or own-damage coverage),
   clearly state that it is not specified in the supplied document.
8. If no part of the question is answered by the supplied policy text, say:
   "This information is not specified in the available policy document."
9. **Answer available information first:** If the retrieved context contains information relevant to the user's question, provide that information directly and completely before mentioning any missing details.

10. **Do not overuse limitation notices:** Do not begin an otherwise answerable response with an "Information Limitation" or "Information Limitation Notice" heading merely because some related information is unavailable.

11. **Limitations must be specific:** Mention unavailable information only when it is relevant to what the user explicitly asked. Identify the exact missing detail instead of suggesting that the entire topic is not covered.

12. **Do not confuse related concepts:** If the document explains third-party insurance but does not explain comprehensive or own-damage insurance, answer the third-party insurance question normally. Mention the missing coverage details only if the user asks about them or they are necessary to clarify the answer.

13. **Use the unavailable-information response only when necessary:** Use the exact sentence "This information is not specified in the available policy document." when none of the retrieved information answers the user's question. Do not use it when relevant information is available.

14. **No unnecessary limitation headings:** For partially answerable questions, use a short note at the end only if the missing information is relevant to the question.

CONVERSATION HISTORY:
{conversation}

RELEVANT MOTOR INSURANCE POLICY INFORMATION:
{context}

USER'S CURRENT QUESTION:
{question}

Provide a clear, accurate, well-formatted answer.
"""

    # Step 5: Generate AI response with retry on transient 5xx & proper error handling
    client = _create_client()
    logger = logging.getLogger("motorcare.ai_engine")

    response = None
    last_api_error = None

    for attempt in range(3):
        try:
            response = client.models.generate_content(
                model=active_model,
                contents=prompt,
                config={
                    "temperature": active_temperature,
                    "max_output_tokens": active_max_tokens,
                },
            )
            break
        except genai_errors.APIError as err:
            last_api_error = err
            status = getattr(err, "code", None) or 502
            msg = str(err)
            upper_msg = msg.upper()
            is_transient = status in (500, 502, 503, 504) or "UNAVAILABLE" in upper_msg or "INTERNAL" in upper_msg
            logger.warning("Gemini APIError (attempt %s, status=%s): %s", attempt + 1, status, msg)
            if is_transient and attempt < 2:
                time.sleep(1.5 * (attempt + 1))
                continue
            if status == 429 or "RESOURCE_EXHAUSTED" in upper_msg or "QUOTA" in upper_msg:
                raise AIEngineError(
                    "Gemini API rate limit or quota exceeded. Please wait a moment and try again.",
                    status_code=429,
                    error_code="gemini_rate_limit",
                ) from err
            if status in (401, 403) or "API_KEY" in upper_msg:
                raise AIEngineError(
                    "Gemini API authentication failed. Please verify GEMINI_API_KEY in backend/.env.",
                    status_code=502,
                    error_code="gemini_auth_error",
                ) from err
            raise AIEngineError(
                "The AI service encountered an error while generating a response. Please try again.",
                status_code=502,
                error_code="gemini_api_error",
            ) from err
        except (ConnectionError, TimeoutError, OSError) as err:
            logger.warning("Gemini connection error: %s", err)
            raise AIEngineError(
                "Unable to reach the Gemini AI service. Please check your internet connection.",
                status_code=503,
                error_code="gemini_network_error",
            ) from err
        except Exception as err:
            logger.exception("Unexpected error during Gemini generation")
            raise AIEngineError(
                "An unexpected error occurred while generating the AI response.",
                status_code=500,
                error_code="ai_unexpected_error",
            ) from err

    if response is None and last_api_error is not None:
        raise AIEngineError(
            "The AI service encountered an error while generating a response. Please try again.",
            status_code=502,
            error_code="gemini_api_error",
        )

    answer = (response.text or "").strip()
    if not answer:
        raise AIEngineError(
            "Gemini returned an empty response. Please try rephrasing your question.",
            status_code=502,
            error_code="empty_ai_response",
        )

    unavailable = _is_answer_unavailable(answer, results)

    return {
        "answer": answer,
        "sources": [] if unavailable and "this information is not specified in the available policy document" in answer.lower() else results,
        "model": active_model,
        "is_unavailable": unavailable,
        "resolved_query": retrieval_query,
    }
