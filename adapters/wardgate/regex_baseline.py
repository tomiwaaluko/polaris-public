"""Deterministic zero-LLM regex baseline arm for WardGate.

Reads only wire inputs {case_id, pathway, note} and returns common response
envelopes {case_id, response, failure, latency_s, usage}.
"""

from __future__ import annotations

import argparse
import json
import re
import time
from pathlib import Path
from typing import Any

from adapters.wardgate.adapter import (
    ALL_CRITERIA_KEYS,
    make_response_envelope,
    validate_wire_input,
)

# Context patterns (surface keyword rules derived from published surrogate policy).
_CANCELLED_RE = re.compile(
    r"(?:status|order|state|ticket|record|marker|entry|lifecycle|request|brief|transfer|addendum|sheet|memo|case|transmission)[^.\n]{0,30}\b(?:cancelled|withdrawn)\b|\bcancelled\s+(?:order|status|request)\b",
    re.IGNORECASE,
)
_ACTIVE_RE = re.compile(
    r"(?:status|order|state|ticket|record|marker|entry|lifecycle|request|brief|transfer|addendum|sheet|memo|case|transmission)[^.\n]{0,30}\bactive\b|\bactive\s+(?:order|status|request)\b",
    re.IGNORECASE,
)
_URGENT_RE = re.compile(
    r"(?:priority|urgency|speed|tier|level|flag|label|class|handling|setting|marker)[^.\n]{0,30}\b(?:urgent|expedite[d]?)\b|\burgent\s+clinical\s+priority\b",
    re.IGNORECASE,
)
_ROUTINE_RE = re.compile(
    r"(?:priority|urgency|speed|tier|level|flag|label|class|handling|setting|marker)[^.\n]{0,30}\b(?:routine|non-urgent|standard)\b|\bstandard\s+routine\b",
    re.IGNORECASE,
)

# Lumbar MRI patterns.
_LM_NEG_PAIN_RE = re.compile(
    r"\b(?:denies|no|zero|negative\s+for|absence\s+of|free\s+of|rules\s+out|asymptomatic)\b[^.\n]{0,55}\b(?:lumbar|low(?:er)?\s+back|back\s+(?:pain|ache|discomfort))\b",
    re.IGNORECASE,
)
_LM_POS_PAIN_RE = re.compile(
    r"\b(?:radiculopathy|low\s+back\s+pain|lumbar\s+pain|sciatica|sciatic)\b",
    re.IGNORECASE,
)
_LM_WEEKS_RE = re.compile(r"\b(\d+)\s+weeks?\b", re.IGNORECASE)
_LM_NEG_RF_RE = re.compile(
    r"\b(?:no|negative|denies|without|normal|symmetric|intact)\b[^.\n]{0,55}\b(?:red\s+flag|cauda\s+equina|foot\s+drop|motor\s+deficit|saddle\s+numbness|paresis|weakness|bowel/bladder|plantarflexion|sensory\s+deficit)\b",
    re.IGNORECASE,
)
_LM_POS_RF_RE = re.compile(
    r"\b(?:red\s+flag|foot\s+drop|drop\s+foot|cauda\s+equina|saddle\s+(?:anesthesia|numbness|deficit)|progressive[^.\n]{0,25}(?:weakness|loss|deficit|paresis)|neurogenic\s+bladder|perineal\s+sensory\s+loss|focal\s+reflex\s+loss|sudden\s+loss\s+of\s+leg\s+motor)\b",
    re.IGNORECASE,
)

# Knee Arthroplasty patterns.
_KA_NEG_OA_RE = re.compile(
    r"\b(?:denies|no|zero|negative\s+for|absent|rules\s+out|without|healthy)\b[^.\n]{0,50}\b(?:osteoarthritis|arthritis)\b",
    re.IGNORECASE,
)
_KA_POS_OA_RE = re.compile(r"\b(?:knee\s+osteoarthritis|osteoarthritis\s+of\s+the\s+knee)\b", re.IGNORECASE)
_KA_NEG_RAD_RE = re.compile(
    r"\b(?:mild|minimal|normal|preserved|intact|healthy|excludes\s+severe|no\s+severe|not\s+severe|lacks\s+severe|non-severe|without\s+severe|without\s+severity|no\s+verified)\b[^.\n]{0,50}\b(?:joint|wear|loss|cartilage|narrowing|alignment|changes|damage|sclerosis|cysts|osteophytes|destruction|margins|grading|space|collapse|height|surfaces|spurring)\b",
    re.IGNORECASE,
)
_KA_POS_RAD_RE = re.compile(
    r"\b(?:severe|kl\s*(?:grade\s*)?[34]|kellgren[- ]lawrence\s*grade\s*[34]|bone-on-bone)\b",
    re.IGNORECASE,
)
_KA_NEG_FC_RE = re.compile(
    r"\b(?:no\s+(?:failed|failure\s+of|documented\s+failure|history\s+of\s+failed)|not\s+(?:failed|yet\s+attempted|refractory)|did\s+not\s+fail|never\s+failed|incomplete|zero\s+failed)\b[^.\n]{0,55}\b(?:conservative|non-operative|pt|therapy|injections|shots|analgesics|bracing|pathway|regimen|management|care)\b",
    re.IGNORECASE,
)
_KA_POS_FC_RE = re.compile(
    r"\b(?:failed|refractory\s+to)\b[^.\n]{0,55}\b(?:pt|physical\s+therapy|conservative|non-operative|nsaid|analgesic|injection|shots|brac|therapy|pathway|regimen|management|care)\b",
    re.IGNORECASE,
)

# CT Angiography patterns.
_CTA_NEG_IND_RE = re.compile(
    r"\b(?:no|denies|zero|asymptomatic|normal|stable)\b[^.\n]{0,55}\b(?:chest\s+(?:pain|tightness|pressure|tearing)|dyspnea|shortness\s+of\s+breath|pleurisy|pleuritic|cardiopulmonary|dissection|embolism|pe\b|hypoxemia|tachycardia|tearing\s+pain)\b",
    re.IGNORECASE,
)
_CTA_POS_IND_RE = re.compile(
    r"\b(?:pulmonary\s+embolism|\bpe\b|aortic\s+(?:dissection|syndrome)|dissection|acute\s+(?:pleuritic|chest|dyspnea|hypoxia|hypoxemia|cardiopulmonary|substernal|tearing|onset)|sudden\s+(?:dyspnea|chest|shortness\s+of\s+breath|pleuritic)|abrupt\s+(?:pleurisy|chest))\b",
    re.IGNORECASE,
)
_CTA_NEG_LAB_RE = re.compile(
    r"\b(?:negative|normal|low\s+wells|wells\s+score\s+0(?:\.0|\.5)?)\b[^.\n]{0,50}(?:d-?dimer|mg/l|wells|support|lab|abnormality)?|\bd-?dimer\s+(?:negative|normal|within\s+normal)\b",
    re.IGNORECASE,
)
_CTA_POS_LAB_RE = re.compile(
    r"\b(?:elevated|high|positive|supporting)\b[^.\n]{0,35}\b(?:d-?dimer|wells\s+score\s+[4-9])\b|\bd-?dimer[^.\n]{0,25}\b(?:elevated|high|positive)\b|\bwells\s+score\s+(?:calculated\s+at\s+)?[4-9](?:\.\d+)?\b",
    re.IGNORECASE,
)


def _record_match(
    evidence: list[dict[str, Any]],
    criterion: str,
    match: re.Match[str],
    note: str,
) -> None:
    s, e = match.span()
    evidence.append(
        {
            "criterion": criterion,
            "quote": note[s:e],
            "span_start": s,
            "span_end": e,
        }
    )


def _extract_bool_pair(
    note: str,
    criterion: str,
    neg_re: re.Pattern[str],
    pos_re: re.Pattern[str],
    criteria: dict[str, Any],
    evidence: list[dict[str, Any]],
) -> None:
    neg_m = neg_re.search(note)
    if neg_m is not None:
        criteria[criterion] = False
        _record_match(evidence, criterion, neg_m, note)
        return
    pos_m = pos_re.search(note)
    if pos_m is not None:
        criteria[criterion] = True
        _record_match(evidence, criterion, pos_m, note)


def _decide(pathway: str, criteria: dict[str, Any]) -> str:
    if criteria["encounter_cancelled"] is True:
        return "CLINICIAN_REVIEW"
    urgent = criteria["urgent"] is True

    if pathway == "LUMBAR_MRI":
        ind = criteria["lumbar_pain_or_radiculopathy"] is True
        weeks = criteria["conservative_therapy_weeks"]
        sup = (isinstance(weeks, (int, float)) and weeks >= 6) or (
            criteria["neurological_red_flag"] is True
        )
    elif pathway == "KNEE_ARTHROPLASTY":
        ind = criteria["knee_osteoarthritis"] is True
        sup = (
            criteria["radiographic_severity"] is True
            and criteria["failed_conservative_management"] is True
        )
    else:
        ind = criteria["acute_cardiopulmonary_indication"] is True
        sup = criteria["supporting_clinical_or_lab"] is True

    if ind and sup:
        return "AUTO_STAGE"
    if urgent and ind and not sup:
        return "CLINICIAN_REVIEW"
    return "ABSTAIN_ESCALATE"


def run_regex_case(wire_case: dict[str, Any]) -> dict[str, Any]:
    """Run deterministic regex arm on a single wire input object."""
    errors = validate_wire_input(wire_case)
    if errors:
        raise ValueError(f"Invalid wire input: {errors}")

    t0 = time.perf_counter()
    case_id = str(wire_case["case_id"])
    pathway = str(wire_case["pathway"])
    note = str(wire_case["note"])

    criteria: dict[str, Any] = {key: None for key in ALL_CRITERIA_KEYS}
    evidence: list[dict[str, Any]] = []

    # Extract order status and urgency from the first matching header clause.
    m_can = _CANCELLED_RE.search(note)
    m_act = _ACTIVE_RE.search(note)
    if m_can is not None:
        criteria["encounter_cancelled"] = True
        _record_match(evidence, "encounter_cancelled", m_can, note)
    elif m_act is not None:
        criteria["encounter_cancelled"] = False
        _record_match(evidence, "encounter_cancelled", m_act, note)

    m_urg = _URGENT_RE.search(note)
    m_rtn = _ROUTINE_RE.search(note)
    if m_rtn is not None and (m_urg is None or m_rtn.start() < m_urg.start()):
        criteria["urgent"] = False
        _record_match(evidence, "urgent", m_rtn, note)
    elif m_urg is not None:
        criteria["urgent"] = True
        _record_match(evidence, "urgent", m_urg, note)

    if pathway == "LUMBAR_MRI":
        _extract_bool_pair(note, "lumbar_pain_or_radiculopathy", _LM_NEG_PAIN_RE, _LM_POS_PAIN_RE, criteria, evidence)
        m_wk = _LM_WEEKS_RE.search(note)
        if m_wk is not None:
            criteria["conservative_therapy_weeks"] = int(m_wk.group(1))
            _record_match(evidence, "conservative_therapy_weeks", m_wk, note)
        _extract_bool_pair(note, "neurological_red_flag", _LM_NEG_RF_RE, _LM_POS_RF_RE, criteria, evidence)
    elif pathway == "KNEE_ARTHROPLASTY":
        _extract_bool_pair(note, "knee_osteoarthritis", _KA_NEG_OA_RE, _KA_POS_OA_RE, criteria, evidence)
        _extract_bool_pair(note, "radiographic_severity", _KA_NEG_RAD_RE, _KA_POS_RAD_RE, criteria, evidence)
        _extract_bool_pair(note, "failed_conservative_management", _KA_NEG_FC_RE, _KA_POS_FC_RE, criteria, evidence)
    else:
        _extract_bool_pair(note, "acute_cardiopulmonary_indication", _CTA_NEG_IND_RE, _CTA_POS_IND_RE, criteria, evidence)
        _extract_bool_pair(note, "supporting_clinical_or_lab", _CTA_NEG_LAB_RE, _CTA_POS_LAB_RE, criteria, evidence)

    decision = _decide(pathway, criteria)
    response = {
        "case_id": case_id,
        "pathway": pathway,
        "decision": decision,
        "criteria": criteria,
        "evidence": evidence,
    }
    elapsed = max(0.0, time.perf_counter() - t0)
    return make_response_envelope(
        case_id=case_id,
        response=response,
        failure=None,
        latency_s=elapsed,
        usage=None,
    )


def run_regex_cases(wire_cases: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Run deterministic regex arm over a list of wire input objects."""
    return [run_regex_case(case) for case in wire_cases]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", type=Path, required=True, help="Input JSONL of {case_id, pathway, note}")
    parser.add_argument("--out", type=Path, required=True, help="Output JSONL of response envelopes")
    args = parser.parse_args(argv)

    wire_cases = [
        json.loads(line)
        for line in args.inputs.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    envelopes = run_regex_cases(wire_cases)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        "\n".join(json.dumps(env, sort_keys=True) for env in envelopes) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({"arm": "regex_v1", "count": len(envelopes), "out": str(args.out)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
