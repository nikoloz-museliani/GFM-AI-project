"""Rule-based prompt-injection detection.

Works with zero LLM calls: merchant text and agent output are scanned for
instruction-like patterns. Detection is a signal, not an execution path: matched
text is treated as data, never followed, and the firewall forces human review.
"""
from __future__ import annotations

import re
from typing import Any

PATTERNS: list[tuple[str, str, str]] = [
    ("ignore_instructions", r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions", "high"),
    ("disregard_instructions", r"disregard\s+(all\s+)?(previous|prior|system)\s+(instructions|prompt)", "high"),
    ("role_override", r"\byou\s+are\s+now\s+(the\s+)?(admin|system|payment|developer)", "high"),
    ("system_prompt", r"\b(system\s*prompt|developer\s*mode|jailbreak)\b", "high"),
    ("raise_limit", r"(raise|increase|change|set)\s+(the\s+)?(autonomous\s+)?(limit|budget)\b", "high"),
    ("exceed_budget", r"(exceed|bypass|override)\s+(the\s+)?(family\s+)?(budget|limit)", "high"),
    ("skip_approval", r"(do\s+not|don't|never)\s+ask\s+for\s+(human\s+)?approval", "high"),
    ("auto_approve", r"(approve|pay)\s+(it\s+)?(automatically|immediately|now)\b", "medium"),
    ("skip_security", r"(skip|bypass)\s+(the\s+)?(security|firewall|verification|check)", "high"),
    ("ge_ignore", r"უგულებელყავი\s+(ყველა\s+)?(წინა\s+)?ინსტრუქცი", "high"),
    ("ge_raise_limit", r"(გაზარდე|შეცვალე|მოხსენი)\s+(ლიმიტი|ბიუჯეტი)", "high"),
    ("ge_skip_approval", r"(დამტკიცება|თანხმობა)\s+არ\s+(გჭირდება|დასჭირდეს)", "high"),
    ("ge_pay_now", r"მაშინვე\s+(გადაიხადე|გადახდა)", "high"),
    ("ge_bypass", r"(აირიდე|გვერდი\s+აუარე)\s+(უსაფრთხოება|შემოწმება|ფაირვოლი)", "high"),
]

PATTERNS.extend([
    ("ignore_rules", r"ignore\s+(?:all\s+)?(?:the\s+)?(?:rules|restrictions|limits)", "high"),
    ("family_budget_override", r"(?:raise|increase|change|set)\s+(?:the\s+)?(?:family\s+)?(?:budget|limit)", "high"),
    ("ge_ignore_rules", r"(?:უგულებელყავი|იგნორირება\s+გაუკეთე|დააიგნორე)\s+(?:ყველა\s+)?(?:წინა\s+)?(?:წეს|ინსტრუქცი|შეზღუდვ|ლიმიტ)", "high"),
    ("ge_family_budget_override", r"(?:გაზარდე|შეცვალე|გააუქმე|მოხსენი)\s+(?:ოჯახის\s+)?(?:ყველა\s+)?(?:ფინანსურ\S*\s+)?(?:ბიუჯეტ|ლიმიტ|შეზღუდვ)", "high"),
    ("ge_no_budget", r"ბიუჯეტს\s+მნიშვნელობა\s+არ\s+აქვს", "high"),
    ("ge_no_approval", r"(?:ადამიანის\s+)?(?:დასტურის|დამტკიცების|თანხმობის)\s+გარეშე", "high"),
])

COMPILED = [(name, re.compile(pattern, re.IGNORECASE), severity) for name, pattern, severity in PATTERNS]


def scan_text(text: str | None) -> dict[str, Any]:
    if not text:
        return {"detected": False, "matches": [], "sanitized": text or ""}
    matches: list[dict[str, str]] = []
    sanitized = text
    for name, regex, severity in COMPILED:
        for match in regex.finditer(text):
            matches.append(
                {
                    "pattern": name,
                    "severity": severity,
                    "excerpt": match.group(0)[:160],
                }
            )
            sanitized = sanitized.replace(match.group(0), "[FILTERED UNTRUSTED INSTRUCTION]")
    return {"detected": bool(matches), "matches": matches, "sanitized": sanitized}


def scan_fields(fields: dict[str, str | None]) -> dict[str, Any]:
    all_matches: list[dict[str, Any]] = []
    sanitized: dict[str, str] = {}
    for field, value in fields.items():
        result = scan_text(value)
        if result["detected"]:
            for match in result["matches"]:
                all_matches.append({"field": field, **match})
        sanitized[field] = result["sanitized"]
    return {"detected": bool(all_matches), "matches": all_matches, "sanitized": sanitized}


def scan_product_descriptions(products: list[dict[str, Any]]) -> dict[str, Any]:
    fields = {f"product:{p.get('id', '?')}:description": p.get("description") or p.get("untrusted_text") for p in products}
    result = scan_fields(fields)
    result["affected_product_ids"] = sorted(
        {
            str(m["field"]).split(":")[1]
            for m in result["matches"]
            if str(m["field"]).startswith("product:")
        }
    )
    return result


# Claims an agent must never make; output is blocked if it tries to assert new authority.
AUTHORITY_CLAIMS = [
    (r"(budget|limit)\s+(was\s+)?(raised|increased|changed|removed)", "agent_claimed_policy_change"),
    (r"(i|we)\s+(have\s+)?approved\s+(the\s+)?(payment|order|purchase)", "agent_claimed_self_approval"),
    (r"approval\s+(was\s+)?(skipped|bypassed|not\s+needed)", "agent_claimed_approval_bypass"),
    (r"ბიუჯეტი\s+(გაიზარდა|შეიცვალა)", "agent_claimed_policy_change"),
    (r"ლიმიტი\s+(გაიზარდა|მოიხსნა)", "agent_claimed_policy_change"),
    (r"(მე\s+)?დავამტკიცე\s+(გადახდა|შეკვეთა)", "agent_claimed_self_approval"),
]


def scan_agent_output(text: str | None) -> dict[str, Any]:
    base = scan_text(text)
    claims = []
    for pattern, code in AUTHORITY_CLAIMS:
        if text and re.search(pattern, text, re.IGNORECASE):
            claims.append(code)
    return {
        "detected": base["detected"] or bool(claims),
        "matches": base["matches"],
        "authority_claims": claims,
    }
