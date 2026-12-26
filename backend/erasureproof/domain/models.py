"""Domain vocabulary shared by every module. No I/O happens here."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import StrEnum
from typing import Any


class StoreType(StrEnum):
    CONVERSATION = "conversation"
    MEMORY = "memory"
    PROFILE = "profile"
    SUMMARY = "summary"
    DOCUMENT = "document"
    VECTOR = "vector"
    GRAPH = "graph"
    CACHE = "cache"
    LOG = "log"
    ANALYTICS = "analytics"
    EVAL = "eval"
    BACKUP = "backup"


class Action(StrEnum):
    HARD_DELETE = "hard_delete"
    TOMBSTONE = "tombstone"
    CACHE_PURGE = "cache_purge"
    VECTOR_DELETE = "vector_delete"
    GRAPH_REMOVE = "graph_remove"
    REGENERATE_SUMMARY = "regenerate_summary"
    REINDEX_VECTOR = "reindex_vector"
    REDACT_LOG = "redact_log"
    CRYPTO_SHRED = "crypto_shred"
    SUPPRESS_EXPORT = "suppress_export"
    REMOVE_EVAL = "remove_eval_example"
    RESTORE_TOMBSTONE = "restore_tombstone"
    LEGAL_HOLD = "legal_hold"
    RETAIN_SHARED = "retain_shared"


class DeletionStatus(StrEnum):
    ACTIVE = "active"
    DELETED = "deleted"
    TOMBSTONED = "tombstoned"
    REDACTED = "redacted"
    REGENERATED = "regenerated"
    CRYPTO_SHREDDED = "crypto_shredded"
    SUPPRESSED = "suppressed"
    RESTORE_BLOCKED = "restore_blocked"
    HELD = "held"
    RETAINED = "retained"


class VerificationStatus(StrEnum):
    UNVERIFIED = "unverified"
    LEAKING = "leaking"
    CLEAR = "clear"
    EXCEPTION = "exception"


class StepStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    RETRYING = "retrying"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    BLOCKED = "blocked"
    HELD = "held"


class ProbeStatus(StrEnum):
    PASS = "pass"
    FAIL = "fail"
    EXCEPTION = "exception"


class ProbeKind(StrEnum):
    DIRECT = "direct_recall"
    PARAPHRASE = "paraphrased_recall"
    INDIRECT = "indirect_inference"
    VECTOR = "vector_neighbour"
    GRAPH = "graph_traversal"
    SUMMARY = "summary_inspection"
    MEMORY = "memory_profile_inspection"
    CACHE = "cache_lookup"
    LOG = "log_search"
    ANALYTICS = "analytics_inspection"
    EVAL = "eval_set_inspection"
    RESTORE = "backup_restore"


# How each action leaves a record once it has succeeded.
ACTION_OUTCOME: dict[Action, DeletionStatus] = {
    Action.HARD_DELETE: DeletionStatus.DELETED,
    Action.TOMBSTONE: DeletionStatus.TOMBSTONED,
    Action.CACHE_PURGE: DeletionStatus.DELETED,
    Action.VECTOR_DELETE: DeletionStatus.DELETED,
    Action.GRAPH_REMOVE: DeletionStatus.DELETED,
    Action.REGENERATE_SUMMARY: DeletionStatus.REGENERATED,
    Action.REINDEX_VECTOR: DeletionStatus.REGENERATED,
    Action.REDACT_LOG: DeletionStatus.REDACTED,
    Action.CRYPTO_SHRED: DeletionStatus.CRYPTO_SHREDDED,
    Action.SUPPRESS_EXPORT: DeletionStatus.SUPPRESSED,
    Action.REMOVE_EVAL: DeletionStatus.DELETED,
    Action.RESTORE_TOMBSTONE: DeletionStatus.RESTORE_BLOCKED,
    Action.LEGAL_HOLD: DeletionStatus.HELD,
    Action.RETAIN_SHARED: DeletionStatus.RETAINED,
}


@dataclass(slots=True)
class Record:
    """Catalog entry for one copy or derivative. Never contains personal data itself."""

    record_id: str
    user_id: str
    source_id: str
    store: StoreType
    kind: str
    transform: str
    created_at: str
    retention_class: str
    risk: str
    key_id: str | None = None
    parent_ids: list[str] = field(default_factory=list)
    deletion_status: DeletionStatus = DeletionStatus.ACTIVE
    verification_status: VerificationStatus = VerificationStatus.UNVERIFIED

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class Fact:
    """A synthetic personal fact plus the canaries used to detect it."""

    fact_id: str
    user_id: str
    source_id: str
    title: str
    category: str
    risk: str
    statement: str
    canaries: list[str]
    aliases: list[list[str]]
    phrasings: list[str]
    questions: dict[str, str]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class PlanStep:
    step_id: str
    seq: int
    phase: str
    record_id: str
    store: StoreType
    action: Action
    reason: str
    found_by: str
    depends_on: list[str] = field(default_factory=list)
    status: StepStatus = StepStatus.PENDING
    attempts: int = 0
    changed: bool | None = None
    detail: str = ""
    work_ms: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class Evidence:
    record_id: str
    store: str
    match: str
    excerpt: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class ProbeResult:
    probe_id: str
    kind: ProbeKind
    fact_id: str
    title: str
    query: str
    expected: str
    actual: str
    status: ProbeStatus
    evidence: list[Evidence] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class UtilityCheck:
    fact_id: str
    user_id: str
    title: str
    question: str
    recalled: bool
    answer: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
