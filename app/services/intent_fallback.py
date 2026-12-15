"""Translate optional model proposals back through the deterministic intent policy."""
from collections.abc import Callable
from importlib.resources import files
import re

from app.db.catalog import CATALOG
from app.llm.base import IntentProvider
from app.llm.exceptions import ProviderError, ProviderFailure
from app.llm.models import GenerationRequest, IntentProposal
from app.schemas.intent import AmbiguousIntent, ClearIntent, ScopeAmbiguity, UnsupportedIntent
from app.services.intent_analyzer import assess_intent

IntentFactory = Callable[[], IntentProvider]
_PERIOD = re.compile(r"\blast (?:month|quarter|year|30 days)\b")
_UNAVAILABLE = re.compile(r"\b(?:profits?|margins?|refunds?|costs?)\b", re.I)


def _matches_scope(text: str, proposal: IntentProposal) -> bool:
    """Reject lost or invented explicit dates, numbers, catalog filters and groupings."""
    periods = _PERIOD.findall(text)
    if periods != ([proposal.period] if proposal.period else []):
        return False
    rest = _PERIOD.sub("", text)
    if re.search(r"\b(?:today|yesterday|tomorrow|this|next|last|previous|since|before|after|"
                 r"between|excluding|except|without|under|above|below|compare|versus|ties)\b", rest):
        return False
    numbers = re.findall(r"\d+", rest)
    if numbers != ([str(proposal.limit)] if proposal.limit else []):
        return False
    categories = [name for name, _, _ in CATALOG if re.search(rf"\b{re.escape(name.casefold())}\b", text)]
    if categories != ([proposal.category] if proposal.category else []):
        return False
    # Do not silently turn a location or unknown category into an unfiltered request.
    for name in categories:
        rest = rest.replace(name.casefold(), "")
    rest = re.sub(r"\bin (?:the )?category\b", "", rest)
    if re.search(r"\b(?:in|from|for) (?!the\b|our\b|my\b)[a-z]+", rest):
        return False
    if not categories and re.search(r'\bin (?:the )?category\b|"', text):
        return False
    groups = [label for unit, label in (("day", "daily"), ("week", "weekly"), ("month", "monthly"))
              if re.search(rf"\b(?:{label}|(?:by|per|each) {unit})\b", rest)]
    return groups == ([proposal.grouping] if proposal.grouping else [])


def _canonical_question(proposal: IntentProposal) -> str:
    """Only controlled phrases, validated numbers and known catalog names reach the rules."""
    text = proposal.report
    if proposal.limit:
        text = text.replace("top ", f"top {proposal.limit} ", 1)
    if proposal.grouping:
        text = f"{proposal.grouping} {text}"
    if proposal.category:
        text += f' in category "{proposal.category}"'
    if proposal.period:
        text += f" {proposal.period}"
    return text


def propose_intent(question: str, factory: IntentFactory) -> AmbiguousIntent | UnsupportedIntent:
    """Request an interpretation and require human review before generation."""
    unsupported = UnsupportedIntent(reason="outside_policy")
    if not question.strip() or len(question) > 2000:
        return unsupported
    if _UNAVAILABLE.search(question):
        return UnsupportedIntent(reason="unavailable_data")
    request = GenerationRequest(
        system_instruction=files("app.prompts").joinpath("intent_v1.txt").read_text(encoding="utf-8"),
        question=question,
    )
    proposal = factory().extract_intent(request)
    if not isinstance(proposal, IntentProposal):
        raise ProviderError(ProviderFailure.INVALID_RESPONSE)
    text = " ".join(question.casefold().split())
    if proposal.report == "unsupported" or not _matches_scope(text, proposal):
        return unsupported
    assessment = assess_intent(_canonical_question(proposal))
    if isinstance(assessment, UnsupportedIntent):
        return assessment

    review = ScopeAmbiguity(field="confirmation")
    if isinstance(assessment, ClearIntent):
        return AmbiguousIntent(intent=assessment.intent, ambiguity=review)
    return AmbiguousIntent(
        intent=assessment.intent, ambiguity=assessment.ambiguity,
        remaining=(*assessment.remaining, review),
    )
