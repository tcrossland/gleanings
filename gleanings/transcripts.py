"""What the database keeps of a transcript, worked out from its lines alone.

A transcript is a file of JSON records, one to a line. Anthropic calls the format internal and
changes it between releases, so anything unfamiliar is described rather than passed over.
"""

import json
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, NamedTuple

from gleanings.masking import mask

# Types of record, and of block within a message, that hold nothing the database keeps.
IGNORED_RECORDS = frozenset(
    [
        "agent-name",
        "api-request",
        "api-request-blob",
        "api-request-route",
        "api-request-shape",
        "artifact-autoreact-ledger",
        "artifact-comment-monitor",
        "atis-latch",
        "bridge-session",
        "call-started",
        "data-flow-incomplete",
        "data-flow-records",
        "declined-call",
        "denial-counts",
        "derived-from",
        "file-history-delta",
        "file-history-snapshot",
        "fork-context-ref",
        "frame-link",
        "last-prompt",
        "launched",
        "mode",
        "pr-link",
        "queue-operation",
        "relocated",
        "result",
        "session-owner",
        "started",
        "system",
        "tools-used",
        "worktree-state",
    ]
)
IGNORED_BLOCKS = frozenset(["thinking", "redacted_thinking", "image", "document"])


class Message(NamedTuple):
    uuid: str
    session: str
    agent: str | None
    time: str
    role: str
    origin: str | None
    text: str | None


class Call(NamedTuple):
    call: str
    session: str
    agent: str | None
    time: str
    tool: str
    command: str | None
    path: str | None
    failed: bool | None


class Session(NamedTuple):
    id: str
    project: str
    directory: str | None
    branch: str | None
    title: str | None
    started: str
    ended: str
    cost: float | None


@dataclass(frozen=True)
class Line:
    session: str | None = None
    facts: Mapping[str, Any] = field(default_factory=dict)  # about the session, or its version
    message: Message | None = None
    calls: tuple[Call, ...] = ()
    failures: Mapping[str, bool] = field(default_factory=dict)  # by call, for each result
    unfamiliar: tuple[str, ...] = ()


@dataclass(frozen=True)
class Transcript:
    messages: tuple[Message, ...]
    calls: tuple[Call, ...]
    sessions: tuple[Session, ...]
    unfamiliar: Counter[str]


def is_transcript(name: Path) -> bool:
    """Whether a file is one, or part of one, from its name without ".zst"."""
    return ".jsonl" in name.name and "tool-results" not in name.parts


def own_session(name: Path) -> str | None:
    """The session that a transcript is the main record of. A subagent's isn't one."""
    return None if "subagents" in name.parts else name.name.split(".jsonl")[0]


def clean(text: object) -> str | None:
    """Text that is safe to store: masked, and valid as UTF-8. None if there isn't any."""
    if not text or not isinstance(text, str):
        return None
    return mask(text.encode(errors="replace").decode())


def parse_call(block: Mapping[str, Any], message: Message) -> Call:
    given = block["input"]
    path = given.get("file_path") or given.get("notebook_path") or given.get("path")
    return Call(
        block["id"],
        message.session,
        message.agent,
        message.time,
        block["name"],
        clean(given.get("command")),
        clean(path),
        failed=None,  # until its result is found
    )


def parse_message(record: Mapping[str, Any], source: Mapping[str, Any], content: object) -> Line:
    """A line that holds a message. Its content and origin may be in an attachment, the source."""
    blocks = [{"type": "text", "text": content}] if isinstance(content, str) else content
    origin = (source.get("origin") or {}).get("kind")
    if source.get("isCompactSummary"):
        origin = "summary"
    elif source.get("isMeta"):
        origin = "meta"
    message = Message(
        record["uuid"],
        record["sessionId"],
        record.get("agentId"),
        record["timestamp"],
        "assistant" if record["type"] == "assistant" else "user",
        origin,
        clean("\n".join(block["text"] for block in blocks if block["type"] == "text")),
    )
    known = IGNORED_BLOCKS | {"text", "tool_use", "tool_result"}
    return Line(
        message.session,
        {
            "directory": clean(record.get("cwd")),
            "branch": clean(record.get("gitBranch")),
            "version": record.get("version"),
        },
        message,
        tuple(parse_call(block, message) for block in blocks if block["type"] == "tool_use"),
        {
            block["tool_use_id"]: bool(block.get("is_error"))
            for block in blocks
            if block["type"] == "tool_result"
        },
        tuple(f'block type "{b["type"]}"' for b in blocks if b["type"] not in known),
    )


def parse_record(record: Mapping[str, Any]) -> Line:
    match record["type"]:
        case "user" | "assistant":
            return parse_message(record, record, record["message"]["content"])
        case "attachment":
            # Only one kind is kept: a prompt sent while Claude was working is recorded nowhere else.
            attachment = record["attachment"]
            if attachment["type"] == "queued_command":
                return parse_message(record, attachment, attachment["prompt"])
            return Line()
        case "custom-title":
            return Line(record["sessionId"], {"title": clean(record["customTitle"])})
        case "ai-title":
            return Line(record["sessionId"], {"suggested title": clean(record["aiTitle"])})
        case "cost-state":
            # A total that leaves out a model with no known price is no use as a total.
            known = not record.get("hasUnknownModelCost")
            return Line(
                record["sessionId"], {"cost": float(record["totalCostUSD"]) if known else None}
            )
        case kind if kind in IGNORED_RECORDS:
            return Line()
        case kind:
            return Line(unfamiliar=(f'record type "{kind}"',))


def parse_line(line: bytes) -> Line:
    try:
        record = json.loads(line)
    except ValueError:
        return Line(unfamiliar=("line that isn't valid JSON",))
    try:
        return parse_record(record)
    except AttributeError, KeyError, TypeError, ValueError:
        kind = record.get("type") if isinstance(record, dict) else None
        return Line(unfamiliar=(f'record of type "{kind}" in an unfamiliar form',))


def parse_transcript(lines: Iterable[bytes], project: str) -> Transcript:
    messages: list[Message] = []
    calls: list[Call] = []
    failures: dict[str, bool] = {}
    facts: dict[str, dict[str, Any]] = {}  # by session, a later line's replacing an earlier one's
    unfamiliar: Counter[str] = Counter()
    version = "unknown"
    for line in map(parse_line, lines):
        version = line.facts.get("version") or version
        unfamiliar.update(f"{what}, Claude Code {version}" for what in line.unfamiliar)
        if line.message:
            messages.append(line.message)
        calls += line.calls
        failures |= line.failures
        if line.session:
            facts[line.session] = facts.get(line.session, {}) | line.facts
    return Transcript(
        tuple(messages),
        tuple(call._replace(failed=failures.get(call.call)) for call in calls),
        summarise_sessions(messages, facts, project),
        unfamiliar,
    )


def summarise_sessions(
    messages: Iterable[Message], facts: Mapping[str, Mapping[str, Any]], project: str
) -> tuple[Session, ...]:
    """A row for each session with a message. A forked session's transcript can hold two."""
    times: dict[str, list[str]] = {}
    for message in messages:
        times.setdefault(message.session, []).append(message.time)
    return tuple(
        Session(
            session,
            project,
            facts[session].get("directory"),
            facts[session].get("branch"),
            facts[session].get("title") or facts[session].get("suggested title"),
            min(found),
            max(found),
            facts[session].get("cost"),
        )
        for session, found in times.items()
    )
