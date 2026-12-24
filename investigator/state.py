"""Plain, JSON-serialisable dataclasses holding the state of one investigation (SPEC §3.4)."""

from dataclasses import dataclass, field
from typing import Any


@dataclass
class Evidence:
    """One successful data tool result. Failed calls are never stored."""

    id: str
    agent: str
    tool: str
    args: dict[str, Any]
    result: dict[str, Any]
    purpose: str | None = None


@dataclass
class Finding:
    claim: str
    value: float | None
    unit: str
    evidence_ids: list[str]


@dataclass
class AnalystResult:
    findings: list[Finding] = field(default_factory=list)
    limitations: list[str] = field(default_factory=list)
    defaulted_fields: list[str] = field(default_factory=list)  # keys the reply omitted; the harness used [] (SPEC §4.2)


@dataclass
class Issue:
    claim: str
    problem: str
    evidence_ids: list[str]


@dataclass
class Verdict:
    verdict: str  # accept | revise | reject
    issues: list[Issue] = field(default_factory=list)
    checked_evidence_ids: list[str] = field(default_factory=list)


@dataclass
class Counters:
    """Run totals, updated only by `Budget`."""

    rounds: int = 0
    llm_calls: int = 0
    tool_calls: int = 0


@dataclass
class InvestigationState:
    question: str
    evidence: dict[str, Evidence] = field(default_factory=dict)
    analyst_results: list[AnalystResult] = field(default_factory=list)
    verdicts: list[Verdict] = field(default_factory=list)
    gate_rejections: list[str] = field(default_factory=list)
    counters: Counters = field(default_factory=Counters)
    rounds_at_last_verdict: int = 0
    stop_reason: str | None = None
    stop_detail: dict[str, Any] | None = None  # structured facts recorded with the first stop reason (SPEC §3.8)
    data_version: str | None = None

    def add_verdict(self, verdict: Verdict) -> None:
        """Record a verdict and how many delegations had happened when it was given."""
        self.verdicts.append(verdict)
        self.rounds_at_last_verdict = self.counters.rounds

    def delegated_since_last_verdict(self) -> bool:
        return self.counters.rounds > self.rounds_at_last_verdict
