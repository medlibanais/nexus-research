"""Deterministic behaviours for the mock provider, one per agent purpose.

Each handler derives its output only from the ``<research_data>`` block the real model would
receive, so demo reports are grounded in (synthetic) fixture text and fully reproducible.

Test/demo markers placed in the research objective exercise specific paths:
  ``[[mock:cyclic-plan]]``         first plan contains a dependency cycle (tests re-planning)
  ``[[mock:fabricate-citation]]``  first draft cites a non-existent source (tests citation guard)
  ``[[mock:low-quality]]``         judge scores the first draft below threshold (tests revision)
  ``[[mock:unsupported-claim]]``   analysis adds a critical claim with no evidence
"""

from __future__ import annotations

import re
from typing import Any

from app.evidence.normalize import split_sentences
from app.providers.base import GenerationRequest
from app.providers.mock import MockHandler
from app.tools.fixtures import tokenize

OPINION_WORDS = ("argue", "believe", "suggest", "should", "may ", "might", "likely", "opinion", "view")
ESTIMATE_WORDS = ("estimate", "forecast", "projected", "expected to", "could reach", "approximately")
CONTRAST_WORDS = ("however", "in contrast", "disputes", "contradict", "on the other hand", "critics")

TASK_TEMPLATES = [
    ("Background and key concepts", "What are the core concepts, definitions and mechanisms of {t}?"),
    (
        "Current landscape and developments",
        "What is the current state of {t}, and what has changed recently?",
    ),
    (
        "Advantages, limitations and trade-offs",
        "What are the main advantages, limitations and trade-offs of {t}?",
    ),
    ("Quantitative evidence", "What measurable data or statistics describe {t}?"),
    ("Risks and open problems", "What risks, failure modes or unresolved problems affect {t}?"),
    ("Adoption and practical considerations", "What practical considerations govern adoption of {t}?"),
    (
        "Comparative assessment and outlook",
        "How do the main approaches to {t} compare, and what is the outlook?",
    ),
]


def _topic(objective: str) -> str:
    cleaned = re.sub(r"\[\[mock:[a-z-]+\]\]", "", objective).strip().rstrip(".?!")
    cleaned = re.sub(
        r"^(compare|analy[sz]e|investigate|research|evaluate|assess|explain|describe)\s+(the\s+)?",
        "",
        cleaned,
        flags=re.IGNORECASE,
    )
    return cleaned[:120] or "the topic"


def _overlap(a: str, b: str) -> float:
    ta, tb = set(tokenize(a)), set(tokenize(b))
    return len(ta & tb) / len(ta) if ta else 0.0


def planner(req: GenerationRequest, data: dict[str, Any]) -> dict[str, Any]:
    objective = str(data.get("objective", ""))
    topic = _topic(objective)
    n = max(1, min(int(data.get("max_tasks", 3)), len(TASK_TEMPLATES)))
    chosen = [*TASK_TEMPLATES[: n - 1], TASK_TEMPLATES[-1]] if n >= 3 else TASK_TEMPLATES[:n]
    tasks: list[dict[str, Any]] = []
    for i, (title, question) in enumerate(chosen, start=1):
        is_final = n >= 3 and i == len(chosen)
        tasks.append(
            {
                "id": f"T{i}",
                "title": f"{title}: {topic}"[:200],
                "description": f"Research {title.lower()} for: {topic}.",
                "questions": [question.format(t=topic)],
                "depends_on": [f"T{j}" for j in range(1, min(i, 3))] if is_final else [],
                "priority": 1 if i <= 2 else 2,
                "required_evidence": ["At least two independent sources"],
                "suggested_tools": ["web_search", "fetch_page"],
                "deliverable": f"Evidence-backed findings on {title.lower()}",
                "completion_criteria": ["Findings cite retrieved sources"],
                "estimated_searches": 1,
            }
        )
    if "[[mock:cyclic-plan]]" in objective and not data.get("previous_plan_problems") and len(tasks) >= 2:
        tasks[0]["depends_on"] = [tasks[1]["id"]]
        tasks[1]["depends_on"] = [tasks[0]["id"]]
    return {
        "objective": objective,
        "scope": {"included": [topic], "excluded": ["Topics unrelated to the stated objective"]},
        "research_questions": [t["questions"][0] for t in tasks],
        "constraints": [str(data["date_constraints"])] if data.get("date_constraints") else [],
        "tasks": tasks,
        "expected_deliverables": ["Structured research report with verified citations"],
        "completion_criteria": ["Every key claim is linked to retrieved evidence"],
        "estimated_model_calls": 2 * len(tasks) + 6,
    }


def worker_queries(req: GenerationRequest, data: dict[str, Any]) -> dict[str, Any]:
    task = data.get("task", {})
    topic = _topic(str(data.get("objective", "")))
    focus = str(task.get("title", "")).split(":")[0]
    queries = [f"{topic} {focus}".strip()]
    for q in task.get("questions", [])[:2]:
        queries.append(q)
    return {"queries": queries[: int(data.get("max_queries", 2))], "rationale": "Topic plus task focus."}


def _classify(sentence: str) -> str:
    lowered = sentence.lower()
    if any(w in lowered for w in ESTIMATE_WORDS):
        return "estimate"
    if any(w in lowered for w in OPINION_WORDS):
        return "opinion"
    if re.search(r"\d", sentence):
        return "statistic"
    return "fact"


def _task_index(task_id: str) -> int:
    digits = "".join(c for c in task_id if c.isdigit())
    return int(digits) if digits else sum(map(ord, task_id))


def worker_extract(req: GenerationRequest, data: dict[str, Any]) -> dict[str, Any]:
    task = data.get("task", {})
    topic = _topic(str(data.get("objective", "")))
    topic_terms = set(tokenize(topic))
    focus_text = " ".join([str(task.get("title", "")).split(":")[0], *map(str, task.get("questions", []))])
    focus_terms = set(tokenize(focus_text)) - topic_terms
    offset = _task_index(str(task.get("id", "T1"))) - 1
    findings = []
    for src in data.get("sources", []):
        scored = []
        for sentence in split_sentences(str(src.get("text", ""))):
            terms = set(tokenize(sentence))
            focus, top = len(terms & focus_terms), len(terms & topic_terms)
            if focus or top:
                scored.append((focus, top, sentence))
        focused = sorted((x for x in scored if x[0] > 0), key=lambda x: (-x[0], -x[1], x[2]))
        pool = sorted(scored, key=lambda x: (-x[1], x[2]))
        picks = [x[2] for x in focused[:1]]
        if pool:
            # Deterministic rotation so different tasks surface different parts of shared sources.
            rotated = pool[offset % len(pool) :] + pool[: offset % len(pool)]
            picks += [x[2] for x in rotated if x[2] not in picks][: 2 - len(picks)]
        for sentence in picks:
            cls = _classify(sentence)
            findings.append(
                {
                    "statement": sentence,
                    "evidence": [{"source": src["handle"], "quote": sentence, "classification": cls}],
                    "confidence": "medium" if cls in {"opinion", "estimate"} else "high",
                    "is_opinion": cls == "opinion",
                }
            )
    n_src = len(data.get("sources", []))
    return {
        "summary": f"Reviewed {n_src} source(s) for '{task.get('title', '')}' and extracted {len(findings)} finding(s).",
        "findings": findings[:10],
        "unresolved_questions": []
        if n_src >= 2
        else [f"Independent corroboration for: {task.get('title', '')}"],
        "decision_summary": f"Selected task-relevant sentences from {n_src} source(s) by term overlap.",
    }


def analysis(req: GenerationRequest, data: dict[str, Any]) -> dict[str, Any]:
    objective = str(data.get("objective", ""))
    evidence = {e["handle"]: e for e in data.get("evidence", [])}
    themes: list[dict[str, Any]] = []
    claims: list[dict[str, Any]] = []
    contradictions: list[dict[str, Any]] = []
    for result in data.get("task_results", []):
        handles = [h for f in result.get("findings", []) for h in f.get("evidence", []) if h in evidence]
        if not handles:
            continue
        statements = list(dict.fromkeys(f["statement"] for f in result["findings"] if f.get("evidence")))
        title = str(result.get("title", result["task"])).split(":")[0]
        themes.append({"title": title, "summary": " ".join(statements[:3]), "evidence": handles[:6]})
        used = {c["text"] for c in claims}
        first = next(
            (f for f in result["findings"] if f.get("evidence") and f["statement"] not in used), None
        )
        if first is None:
            continue
        cls = evidence[first["evidence"][0]]["classification"]
        claims.append(
            {
                "text": first["statement"],
                "claim_type": {"opinion": "opinion", "estimate": "estimate"}.get(cls, "fact"),
                "importance": "critical" if len(claims) < 2 else "normal",
                "evidence": first["evidence"],
                "section": title,
            }
        )
    for handle, ev in evidence.items():
        if any(w in ev["quote"].lower() for w in CONTRAST_WORDS):
            contradictions.append(
                {"description": f"Competing perspective: {ev['quote'][:240]}", "evidence": [handle]}
            )
    if len(themes) >= 2:
        claims.append(
            {
                "text": f"Taken together, the evidence on {themes[0]['title'].lower()} and {themes[1]['title'].lower()} "
                f"indicates that {_topic(objective)} involves trade-offs rather than a single best option.",
                "claim_type": "inference",
                "importance": "normal",
                "evidence": themes[0]["evidence"][:1] + themes[1]["evidence"][:1],
                "section": "Analysis",
            }
        )
    if "[[mock:unsupported-claim]]" in objective:
        claims.append(
            {
                "text": "Adoption grew by exactly 400% in a single year.",
                "claim_type": "fact",
                "importance": "critical",
                "evidence": [],
                "section": "Analysis",
            }
        )
    failed = [r["task"] for r in data.get("task_results", []) if r.get("status") != "completed"]
    return {
        "themes": themes,
        "comparisons": [],
        "contradictions": contradictions[:4],
        "calculations": [],
        "key_claims": claims,
        "limitations": [
            f"Task {t} did not complete, so its questions are not fully covered." for t in failed
        ],
        "decision_summary": f"Grouped findings into {len(themes)} themes and selected {len(claims)} key claims.",
    }


def verification(req: GenerationRequest, data: dict[str, Any]) -> dict[str, Any]:
    assessments, recommended = [], []
    for claim in data.get("claims", []):
        quotes = " ".join(e["quote"] for e in claim.get("evidence", []))
        score = _overlap(claim["text"], quotes)
        status = (
            "supported"
            if score >= 0.5
            else "partially_supported"
            if score >= 0.25
            else "insufficient_evidence"
        )
        if claim.get("type") == "inference" and claim.get("evidence"):
            status = "partially_supported"  # an inference goes beyond any single quote
        assessments.append(
            {
                "claim": claim["handle"],
                "status": status,
                "rationale": f"{round(score * 100)}% of the claim's key terms appear in the cited quotes.",
            }
        )
        if status != "supported":
            recommended.append(
                {
                    "question": f"Find corroborating evidence for: {claim['text'][:200]}",
                    "reason": "Claim is not fully supported by the collected quotes.",
                }
            )
    return {"assessments": assessments, "recommended_research": recommended[:3]}


def synthesis(req: GenerationRequest, data: dict[str, Any]) -> dict[str, Any]:
    objective = str(data.get("objective", ""))
    topic = _topic(objective)
    src_of = {e["handle"]: e["source"] for e in data.get("evidence", [])}

    def cite(handles: list[str]) -> str:
        srcs = sorted({src_of[h] for h in handles if h in src_of}, key=lambda s: int(s[1:]))
        return f" [{', '.join(srcs)}]" if srcs else ""

    claims = data.get("claims", [])
    good = [c for c in claims if c["status"] in {"supported", "partially_supported"}]

    def claim_line(c: dict[str, Any]) -> str:
        hedge = "" if c["status"] == "supported" else " (partially supported)"
        sources = c.get("sources", [])
        return str(c["text"]).rstrip(".") + hedge + "." + (f" [{', '.join(sources)}]" if sources else "")

    analysis_data = data.get("analysis", {}) or {}
    sections = [
        {"heading": t["title"], "markdown": t["summary"] + cite(t.get("evidence", []))}
        for t in analysis_data.get("themes", []) or []
    ]
    contradictions = analysis_data.get("contradictions") or []
    if contradictions:
        sections.append(
            {
                "heading": "Competing perspectives",
                "markdown": "\n".join(
                    f"- {c['description']}{cite(c.get('evidence', []))}" for c in contradictions
                ),
            }
        )
    if not sections:
        sections = [
            {
                "heading": "Findings",
                "markdown": "The collected evidence was insufficient for a detailed analysis.",
            }
        ]
    if "[[mock:fabricate-citation]]" in objective and not data.get("revision_instructions"):
        sections[0]["markdown"] += " Independent analysts report rapid growth [S99]."
    weak = [c for c in claims if c["status"] in {"insufficient_evidence", "contradicted", "unverified"}]
    return {
        "title": f"Research report: {topic}"[:200],
        "executive_summary": (
            f"This report examines {topic}. " + " ".join(claim_line(c) for c in good[:3])
            if good
            else f"This report examines {topic}. The available evidence did not support firm conclusions."
        ),
        "key_findings": [claim_line(c) for c in good[:6]],
        "sections": sections,
        "recommendations": [],
        "limitations": [
            *(analysis_data.get("limitations") or []),
            *(f"Not established by the evidence: {c['text'][:160]}" for c in weak),
        ],
        "open_questions": [f"What further evidence would confirm: {c['text'][:150]}?" for c in weak[:3]],
    }


def judge(req: GenerationRequest, data: dict[str, Any]) -> dict[str, Any]:
    objective = str(data.get("objective", ""))
    report = str(data.get("report_markdown", ""))
    checks = data.get("automated_checks", {}) or {}
    planned = data.get("planned_tasks", [])
    done = sum(1 for t in planned if t.get("status") == "completed")
    completeness = round(60 + 35 * done / len(planned)) if planned else 50
    sections = report.count("\n## ")
    depth = min(95, 60 + 4 * sections)
    uncertainty = 85 if "## Limitations" in report else 50
    first_round = "Revision rounds completed: 0." in report
    requests: list[dict[str, Any]] = []
    deficiencies: list[str] = []
    if checks.get("invalid_citations"):
        deficiencies.append("The draft cited sources that were never retrieved.")
        requests.append(
            {"target": "synthesis", "instruction": "Remove citations to sources that were not retrieved."}
        )
    for handle in checks.get("unresolved_critical_claims", []) or []:
        claim = next((c for c in data.get("claims", []) if c["handle"] == handle), None)
        if claim:
            requests.append(
                {
                    "target": "research",
                    "instruction": f"Find evidence for critical claim {handle}.",
                    "question": f"Evidence for: {claim['text'][:200]}",
                }
            )
    clarity = 85
    if "[[mock:low-quality]]" in objective and first_round:
        completeness, depth, clarity, uncertainty = 30, 30, 60, 50
        deficiencies.append("Coverage of the objective is too thin.")
        requests.append(
            {
                "target": "research",
                "instruction": "Broaden the evidence base.",
                "question": f"Additional independent sources on {_topic(objective)}",
            }
        )
    if checks.get("sections_without_citations"):
        deficiencies.append(
            "Some sections have no citations: " + ", ".join(checks["sections_without_citations"][:3])
        )
    return {
        "scores": {
            "research_completeness": completeness,
            "analytical_depth": depth,
            "clarity": clarity,
            "uncertainty_handling": uncertainty,
        },
        "rationales": {
            "research_completeness": f"{done} of {len(planned)} planned tasks completed.",
            "analytical_depth": f"The report has {sections} sections.",
            "clarity": "Sections follow the plan structure.",
            "uncertainty_handling": "Limitations are stated."
            if uncertainty > 50
            else "Limitations are missing.",
        },
        "deficiencies": deficiencies,
        "unsupported_claims": [
            c["handle"]
            for c in data.get("claims", [])
            if c["status"] in {"insufficient_evidence", "contradicted"}
        ],
        "missing_requirements": [],
        "revision_requests": requests[:5],
    }


def baseline(req: GenerationRequest, data: dict[str, Any]) -> dict[str, Any]:
    topic = _topic(str(data.get("objective", "")))
    sections = []
    findings = []
    for src in data.get("sources", [])[:6]:
        sentences = split_sentences(str(src.get("text", "")))
        best = sorted(sentences, key=lambda s: (-_overlap(topic, s), s))[:2]
        if best:
            sections.append(
                {
                    "heading": str(src.get("title") or src["handle"])[:140],
                    "markdown": " ".join(best) + f" [{src['handle']}]",
                }
            )
            findings.append(best[0] + f" [{src['handle']}]")
    return {
        "title": f"Research report: {topic}"[:200],
        "executive_summary": f"This report summarises {len(sections)} retrieved sources on {topic}.",
        "key_findings": findings[:5],
        "sections": sections or [{"heading": "Findings", "markdown": "No relevant sources were retrieved."}],
        "recommendations": [],
        "limitations": ["Single-pass summary without claim verification or revision."],
        "open_questions": [],
    }


MOCK_HANDLERS: dict[str, MockHandler] = {
    "planner": planner,
    "worker.queries": worker_queries,
    "worker.extract": worker_extract,
    "analysis": analysis,
    "verification": verification,
    "synthesis": synthesis,
    "judge": judge,
    "baseline": baseline,
}
