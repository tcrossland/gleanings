"""Keep Claude Code sessions after their transcripts expire.

harvest   copy new and changed transcripts, compressed, into an archive, and load their text
          into a database
check     compare every transcript with its copy, byte by byte

Transcripts are only ever read. The archive mirrors ~/.claude/projects, with ".zst" added to each
name, and `zstd -d --long=27` restores a file. A copy describes itself: its header holds the
original's size and its modification time is the original's.

The database, gleanings.db, is built from the archive alone. Delete it and `harvest` builds it
again. Known kinds of credential are masked in it. Its tables, for use with `sqlite3`:

sessions  one row for each session with a message: project (its folder's name), the directory and
          branch it was last in, title, when it started and ended, and cost in US dollars, which is
          empty when Claude Code recorded none
messages  one row for each prompt, reply or other record, once, even if several transcripts hold it.
          text is empty where there was none to keep, as with tool output and thinking. agent is
          the subagent, if any. origin says where a user message came from: "human", "meta" (added
          by Claude Code), "summary" (of a compacted conversation) or a name of Claude Code's own
calls     one row for each tool call: its command or path, if it had one, and whether it failed
          (1 or 0, empty if it has no result)
passages  the text of messages and the commands of calls together, searched through passages_index:
          SELECT p.* FROM passages_index JOIN passages p ON p.id = passages_index.rowid
          WHERE passages_index MATCH 'word'
files     the copies that have been loaded
"""

import argparse
import fcntl
import hashlib
import json
import os
import re
import sqlite3
import stat
import sys
from collections import Counter, namedtuple
from collections.abc import Iterator
from compression import zstd
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from contextlib import closing
from datetime import datetime
from itertools import count, repeat
from pathlib import Path
from typing import Any, BinaryIO

SOURCE = Path("~/.claude/projects")
HOME = Path("~/.local/share/gleanings")
CHUNK = 1 << 20
WORKERS = 6  # threads to copy, as compressing releases the interpreter lock; processes to parse
OPTIONS = {
    zstd.CompressionParameter.compression_level: 3,
    zstd.CompressionParameter.enable_long_distance_matching: 1,  # images repeat far apart
    zstd.CompressionParameter.window_log: 27,
    zstd.CompressionParameter.checksum_flag: 1,
}

# Types of record that hold nothing the database keeps. Any other type is reported.
IGNORED = frozenset(
    """agent-name api-request api-request-blob api-request-route api-request-shape
    artifact-autoreact-ledger artifact-comment-monitor atis-latch bridge-session call-started
    data-flow-incomplete data-flow-records declined-call denial-counts derived-from
    file-history-delta file-history-snapshot fork-context-ref frame-link last-prompt launched mode
    pr-link queue-operation relocated result session-owner started system tools-used
    worktree-state""".split()  # noqa: SIM905 -- a list would take thirty lines
)
IGNORED_BLOCKS = frozenset(["thinking", "redacted_thinking", "image", "document"])

# Credentials that can be known by their form, as their providers publish it.
CREDENTIAL = re.compile(
    r"""\b(?:
      sk-(?=[\w-]*\d)[\w-]{20,}                         # Anthropic, OpenAI
    | (?:AKIA|ASIA)[A-Z0-9]{16}\b                    # AWS key id
    | (?:gh[opsur]_|github_pat_)[\w.-]{20,}          # GitHub
    | gl(?:agent|cbt|dt|ffct|ft|imt|oas|pat|ptt|rt|rtr|soat|wt)-[\w.-]{20,}  # GitLab
    | xox[a-z]-[\w.-]{10,} | xapp-[\w-]{10,}         # Slack
    | hooks\.slack\.com/services/[\w/]{20,}
    | AIza[\w-]{35} | ya29\.[\w.-]{20,} | GOCSPX-[\w-]{20,}  # Google
    | [rs]k_(?:live|test)_\w{16,} | whsec_[\w+/=]{16,}      # Stripe
    | npm_\w{36} | pypi-[\w-]{50,} | hf_\w{30,}     # npm, PyPI, Hugging Face
    | do[opr]_v1_[a-f0-9]{64}                       # DigitalOcean
    | SG\.[\w-]{16,}\.[\w-]{16,}                    # SendGrid
    | eyJ[\w-]{10,}\.eyJ[\w-]{10,}\.[\w-]*          # JSON Web Token
    )
    | -----BEGIN[ ][A-Z ]*PRIVATE[ ]KEY-----
      (?:.*?-----END[ ][A-Z ]*PRIVATE[ ]KEY----- | [\w+/=\s\\]*)  # whole, or cut short
    """,
    re.VERBOSE | re.DOTALL,
)
# Values known by what comes before them, which is kept: the password in a URL, an Authorization
# header, and a long value with a digit in it that is given a secret's name.
NAMED_SECRET = re.compile(
    r"""(?P<keep>
      ://[^\s:/@]*:(?=[^\s/@]+@)
    | \b(?:bearer|basic)\s+(?=[\w.~+/-]{16})
    | (?:passw(?:or)?d|secret|token|api[_-]?key|access[_-]?key)[\w-]*["']?\s*[:=]\s*["']?
      (?=[A-Za-z_./+-]*\d)(?=[\d_./+-]*[A-Za-z])(?=[\w./+-]{12})
    )[^\s"'@,;&]+""",
    re.VERBOSE | re.IGNORECASE,
)

SCHEMA_VERSION = 1  # raise it when the tables, parser or masking change: the database is rebuilt
SCHEMA = """
CREATE TABLE files (name TEXT PRIMARY KEY, size INTEGER, modified INTEGER);
CREATE TABLE sessions (id TEXT PRIMARY KEY, project TEXT, directory TEXT, branch TEXT, title TEXT,
    started TEXT, ended TEXT, cost REAL);
CREATE TABLE messages (id INTEGER PRIMARY KEY, uuid TEXT UNIQUE, session TEXT, agent TEXT,
    time TEXT, role TEXT, origin TEXT, text TEXT);
CREATE TABLE calls (id INTEGER PRIMARY KEY, call TEXT UNIQUE, session TEXT, agent TEXT,
    time TEXT, tool TEXT, command TEXT, path TEXT, failed INTEGER);
CREATE INDEX messages_by_session ON messages (session, time);
CREATE INDEX calls_by_session ON calls (session, time);
CREATE VIEW passages AS  -- messages and calls take their ids from one sequence
    SELECT id, session, time, text FROM messages WHERE text IS NOT NULL
    UNION ALL SELECT id, session, time, command FROM calls WHERE command IS NOT NULL;
CREATE VIRTUAL TABLE passages_index USING fts5(text, content='passages', content_rowid='id');
"""
ADD_SESSION = """INSERT INTO sessions VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (id) DO UPDATE SET
    cost = max(ifnull(cost, excluded.cost), ifnull(excluded.cost, cost))"""  # a running total
UPDATE_SESSION = f"""{ADD_SESSION}, project = excluded.project, directory = excluded.directory,
    branch = excluded.branch, title = ifnull(excluded.title, title),
    started = min(started, excluded.started), ended = max(ended, excluded.ended)"""


class Damaged(Exception):
    """An archived copy that can't be read back in full."""


def find_files(root: Path) -> tuple[list[Path], list[str]]:
    """Every file under root, relative to it, and a line for each thing left out unread.

    Two things have no line: .DS_Store, and a "memory" folder one level down, which is where
    Claude keeps its notes when root is the folder of projects. Symlinks aren't
    followed, but they are reported, so that nothing is missed in silence.
    """
    files, problems = [], []

    def unreadable(error: OSError) -> None:
        problems.append(f"unreadable ({error.strerror}): {error.filename}")

    for folder, folders, names in os.walk(root, onerror=unreadable):
        here = Path(folder)
        if here.parent == root and "memory" in folders:
            folders.remove("memory")
        for path in (here / name for name in folders + names if name != ".DS_Store"):
            try:
                mode = path.lstat().st_mode
            except FileNotFoundError:
                continue  # deleted since the folder was listed
            except OSError as error:
                unreadable(error)
                continue
            if stat.S_ISLNK(mode):
                problems.append(f"symlink, not followed: {path.relative_to(root)}")
            elif stat.S_ISREG(mode):
                files.append(path.relative_to(root))
            elif not stat.S_ISDIR(mode):
                problems.append(f"not an ordinary file: {path.relative_to(root)}")
    return sorted(files), problems


def copy_path(archive: Path, name: Path) -> Path:
    return archive / name.parent / f"{name.name}.zst"


def read_up_to(file: BinaryIO, size: int) -> Iterator[bytes]:
    """The next size bytes of a file, or fewer if it ends first."""
    while size > 0 and (block := file.read(min(CHUNK, size))):
        size -= len(block)
        yield block


def original_size(copy: Path) -> int:
    """The size of the original, from the copy's header."""
    with copy.open("rb") as file:
        try:
            size = zstd.get_frame_info(file.read(32)).decompressed_size
        except zstd.ZstdError as error:
            raise Damaged(str(error)) from error
    if size is None:
        raise Damaged("the header doesn't give a size")
    return size


def read_copy(copy: Path) -> Iterator[bytes]:
    """The original's contents, raising Damaged unless all of them can be read."""
    left = original_size(copy)
    try:
        with zstd.open(copy, "rb") as file:
            while block := file.read(CHUNK):
                left -= len(block)
                yield block
    except (zstd.ZstdError, EOFError) as error:
        raise Damaged(str(error)) from error
    if left:
        raise Damaged("the contents don't match the size in the header")


def digest(blocks: Iterator[bytes]) -> bytes:
    total = hashlib.sha256()
    for block in blocks:
        total.update(block)
    return total.digest()


def is_current(copy: Path, original: os.stat_result) -> bool:
    try:
        same_time = copy.stat().st_mtime_ns == original.st_mtime_ns
        return same_time and original_size(copy) == original.st_size
    except FileNotFoundError, Damaged:
        return False


def compress(file: BinaryIO, size: int, target: Path) -> bytes:
    """Write size bytes of file to target, flushed to disk, and return their digest."""
    compressor = zstd.ZstdCompressor(options=OPTIONS)
    compressor.set_pledged_input_size(size)
    total, left = hashlib.sha256(), size
    with target.open("wb") as out:
        for block in read_up_to(file, size):
            total.update(block)
            left -= len(block)
            out.write(compressor.compress(block))
        if left:
            raise OSError("the file got shorter while it was being read")
        out.write(compressor.flush())
        out.flush()
        os.fsync(out.fileno())
    return total.digest()


def begins_with(new: Path, old: Path) -> bool:
    """Whether one copy's contents start with everything in another's."""
    with zstd.open(new, "rb") as file:
        return all(file.read(len(block)) == block for block in read_copy(old))


def set_aside(copy: Path, stamp: str) -> None:
    """Rename a copy to a name with the date in it, so that nothing replaces it."""
    base = copy.name.removesuffix(".zst")
    names = (f"{base}.{stamp}{f'-{n}' if n else ''}.zst" for n in range(1000))
    os.rename(copy, next(p for name in names if not (p := copy.with_name(name)).exists()))


def copy_file(original: Path, copy: Path, stamp: str) -> str:
    """Bring one copy up to date, and say what was done."""
    with original.open("rb") as file:
        # Taken before reading, so a file that changes meanwhile looks out of date next time.
        found = os.fstat(file.fileno())
        if is_current(copy, found):
            return "unchanged"
        copy.parent.mkdir(parents=True, exist_ok=True)
        if copy.parent.resolve() != copy.parent:
            raise OSError("its folder in the archive is reached through a symlink")
        temporary = copy.with_name(f".{copy.name}.tmp")
        try:
            written = compress(file, found.st_size, temporary)
            if digest(read_copy(temporary)) != written:
                raise Damaged("the new copy doesn't match what was read")
            os.utime(temporary, ns=(found.st_atime_ns, found.st_mtime_ns))
            result = "copied"
            if copy.exists():
                # Compared with the new copy, not the original, which may have changed since.
                try:
                    result = "updated"
                    if not begins_with(temporary, copy):
                        set_aside(copy, stamp)
                        result = "rewritten, older copy kept"
                except Damaged:
                    set_aside(copy, f"damaged-{stamp}")
                    result = "copied again, damaged copy set aside"
            os.replace(temporary, copy)
            return result
        finally:
            temporary.unlink(missing_ok=True)


def compare(original: Path, copy: Path) -> str:
    """How a copy stands against its original: "good", or what is wrong with it."""
    try:
        with original.open("rb") as file:
            size = os.fstat(file.fileno()).st_size
            if not copy.exists():
                return "no copy"
            copied = 0
            for block in read_copy(copy):
                if file.read(len(block)) != block:
                    return "differs"
                copied += len(block)
            return "good" if copied >= size else "grown since harvest"
    except Damaged as error:
        return f"damaged copy ({error})"
    except OSError as error:
        return f"unreadable ({error.strerror or error})"


def verify(copy: Path) -> str:
    """The state of a copy that no original has the name of."""
    try:
        for _ in read_copy(copy):
            pass
    except Damaged as error:
        if ".damaged-" in copy.name:
            return "damaged copy, set aside by harvest"
        return f"damaged copy ({error}), and no transcript has its name"
    except OSError as error:
        return f"unreadable ({error.strerror or error})"
    return "good"


def harvest(source: Path, archive: Path, stamp: str) -> tuple[Counter[str], list[str]]:
    files, problems = find_files(source)

    def attempt(name: Path) -> tuple[str, str | None]:
        try:
            return copy_file(source / name, copy_path(archive, name), stamp), None
        except (OSError, Damaged) as error:
            return "failed", f"failed: {name}: {error}"

    with ThreadPoolExecutor(WORKERS) as pool:
        results = list(pool.map(attempt, files))
    problems += [problem for _, problem in results if problem]
    return Counter(result for result, _ in results), problems


def check(source: Path, archive: Path) -> tuple[Counter[str], list[str]]:
    files, problems = find_files(source)
    archived, unread = find_files(archive) if archive.exists() else ([], [])
    copies = {copy_path(archive, name) for name in files}
    orphans = [
        p for name in archived if name.suffix == ".zst" and (p := archive / name) not in copies
    ]
    with ThreadPoolExecutor(WORKERS) as pool:
        states = pool.map(lambda name: compare(source / name, copy_path(archive, name)), files)
        found = list(zip(files, states, strict=True))
        kept = list(zip(orphans, pool.map(verify, orphans), strict=True))
    problems += [f"in the archive, {problem}" for problem in unread]
    problems += [f"{state}: {name}" for name, state in found if state != "good"]
    problems += [f"{state}: {copy.relative_to(archive)}" for copy, state in kept if state != "good"]
    counts = Counter({"good": sum(state == "good" for _, state in found)})
    counts["kept after the original went or changed"] = sum(state == "good" for _, state in kept)
    return counts, sorted(problems)


# Rows of the tables of the same names, without the ids that load() adds.
Message = namedtuple("Message", "uuid session agent time role origin text")
Call = namedtuple("Call", "call session agent time tool command path failed", defaults=[None])
Session = namedtuple("Session", "id project directory branch title started ended cost")

# What the database keeps of one line: facts about its session, where a later line's replace an
# earlier one's; a message; calls; for each result, whether the call failed; and a description of
# anything that isn't recognised.
Line = namedtuple(
    "Line", "session facts message calls results unknown", defaults=[None, {}, None, (), {}, ()]
)

# The same for a whole copy. Each session comes with whether this is its own transcript.
Transcript = namedtuple("Transcript", "messages calls sessions unknown problem", defaults=[None])


def mask(text: str | None) -> str | None:
    """Text without the credentials that can be recognised, and safe to store as UTF-8."""
    if not text:
        return None
    text = CREDENTIAL.sub("[masked]", text.encode(errors="replace").decode())
    return NAMED_SECRET.sub(r"\g<keep>[masked]", text)


def parse_record(record: dict[str, Any]) -> Line:
    kind, session = record["type"], record.get("sessionId")
    if kind in IGNORED:
        return Line()
    if kind == "custom-title":
        return Line(session, {"title": mask(record["customTitle"])})
    if kind == "ai-title":
        return Line(session, {"suggested title": mask(record["aiTitle"])})
    if kind == "cost-state":
        # A total that leaves out a model with no known price is no use as a total.
        known = not record.get("hasUnknownModelCost")
        return Line(session, {"cost": float(record["totalCostUSD"]) if known else None})
    if kind == "attachment":
        # A prompt sent while Claude was working is recorded only here.
        if record["attachment"]["type"] != "queued_command":
            return Line()
        source, content = record["attachment"], record["attachment"]["prompt"]
    elif kind in ("user", "assistant"):
        source, content = record, record["message"]["content"]
    else:
        return Line(unknown=(f'record type "{kind}"',))

    blocks = [{"type": "text", "text": content}] if isinstance(content, str) else content
    agent, time = record.get("agentId"), record["timestamp"]
    calls, results, unknown = [], {}, []
    for block in blocks:
        if block["type"] == "tool_use":
            given = {key: value for key, value in block["input"].items() if isinstance(value, str)}
            path = given.get("file_path") or given.get("notebook_path") or given.get("path")
            command = mask(given.get("command"))
            calls.append(
                Call(block["id"], session, agent, time, block["name"], command, mask(path))
            )
        elif block["type"] == "tool_result":
            results[block["tool_use_id"]] = bool(block.get("is_error"))
        elif block["type"] != "text" and block["type"] not in IGNORED_BLOCKS:
            unknown.append(f'block type "{block["type"]}"')
    text = "\n".join(block["text"] for block in blocks if block["type"] == "text")
    origin = (source.get("origin") or {}).get("kind")
    if source.get("isCompactSummary"):
        origin = "summary"
    elif source.get("isMeta"):
        origin = "meta"
    role = "assistant" if kind == "assistant" else "user"
    message = Message(record["uuid"], session, agent, time, role, origin, mask(text))
    facts = {
        "directory": mask(record.get("cwd")),
        "branch": mask(record.get("gitBranch")),
        "version": record.get("version"),
    }
    return Line(session, facts, message, tuple(calls), results, tuple(unknown))


def parse_line(line: bytes) -> Line:
    """What to keep of a line, or a description of what isn't recognised in it."""
    try:
        record = json.loads(line)
    except ValueError:
        return Line(unknown=("line that isn't valid JSON",))
    try:
        return parse_record(record)
    except AttributeError, KeyError, TypeError, ValueError:
        kind = record.get("type") if isinstance(record, dict) else None
        return Line(unknown=(f'record of type "{kind}" in an unfamiliar form',))


def read_lines(copy: Path) -> Iterator[bytes]:
    rest = b""
    for block in read_copy(copy):
        *lines, rest = (rest + block).split(b"\n")
        yield from lines
    if rest:
        yield rest


def read_transcript(archive: Path, name: Path) -> Transcript:
    messages, calls, results, unknown = [], [], {}, Counter()
    sessions: dict[str, dict[str, Any]] = {}
    version = "unknown"
    try:
        for line in map(parse_line, read_lines(archive / name)):
            version = line.facts.get("version") or version
            unknown.update(f"{what}, Claude Code {version}" for what in line.unknown)
            if line.message:
                messages.append(line.message)
            calls += line.calls
            results |= line.results
            if line.session:
                sessions[line.session] = sessions.get(line.session, {}) | line.facts
    except (OSError, Damaged) as error:
        return Transcript([], [], [], Counter(), f"not loaded into the database: {name}: {error}")

    times: dict[str, list[str]] = {}
    for message in messages:
        times.setdefault(message.session, []).append(message.time)
    own = name.name.split(".jsonl")[0] if "subagents" not in name.parts else None
    rows = [
        Session(
            session,
            name.parts[0],
            facts.get("directory"),
            facts.get("branch"),
            facts.get("title") or facts.get("suggested title"),
            min(times[session]),
            max(times[session]),
            facts.get("cost"),
        )
        for session, facts in sessions.items()
        if session in times
    ]
    return Transcript(
        messages,
        [call._replace(failed=results.get(call.call)) for call in calls],
        [(row.id == own, row) for row in rows],
        unknown,
    )


def open_database(path: Path) -> sqlite3.Connection:
    """The database, emptied first if another version of this tool made it."""
    database = sqlite3.connect(path)
    if database.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION:
        database.close()
        path.unlink()
        database = sqlite3.connect(path)
        database.executescript(f"BEGIN; {SCHEMA} PRAGMA user_version = {SCHEMA_VERSION}; COMMIT;")
    return database


def load(archive: Path, database: sqlite3.Connection) -> tuple[int, Counter[str], list[str]]:
    """Add what is new in the archive to the database: all of it, or nothing if it fails."""
    loaded = set(database.execute("SELECT name, size, modified FROM files"))
    found = []
    for name in find_files(archive)[0]:
        if re.search(r"\.jsonl(\..+)?\.zst$", name.name) and "tool-results" not in name.parts:
            now = (archive / name).stat()
            if (row := (str(name), now.st_size, now.st_mtime_ns)) not in loaded:
                found.append((name, row))
    # A forked session repeats records of the one it came from, and the first to be loaded keeps
    # them: sessions before subagents, and older before newer.
    found.sort(key=lambda item: ("subagents" in item[0].parts, item[1][2], item[0]))
    names = [name for name, _ in found if ".damaged-" not in name.name]
    rows = {name: row for name, row in found}

    query = "SELECT max(ifnull(max(id), 0), (SELECT ifnull(max(id), 0) FROM calls)) FROM messages"
    before = database.execute(query).fetchone()[0]
    ids, sessions, unknown, problems = count(before + 1), [], Counter(), []
    with database, ProcessPoolExecutor(WORKERS) as pool:
        few = len(names) < WORKERS  # then starting processes takes longer than it saves
        read = (map if few else pool.map)(read_transcript, repeat(archive), names)
        for name, transcript in zip(names, read, strict=True):
            if transcript.problem:
                problems.append(transcript.problem)
                continue
            database.executemany(
                "INSERT INTO messages VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT DO NOTHING",
                ((next(ids), *message) for message in transcript.messages),
            )
            database.executemany(
                """INSERT INTO calls VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (call)
                DO UPDATE SET failed = ifnull(excluded.failed, failed)""",
                ((next(ids), *call) for call in transcript.calls),
            )
            database.execute("INSERT OR REPLACE INTO files VALUES (?, ?, ?)", rows[name])
            sessions += transcript.sessions
            unknown += transcript.unknown
        for own, session in sorted(sessions, key=lambda item: (not item[0], item[1].ended)):
            database.execute(UPDATE_SESSION if own else ADD_SESSION, session)
        database.execute(
            """INSERT INTO passages_index (rowid, text)
            SELECT id, text FROM passages WHERE id > ?""",
            [before],
        )
    return len(names) - len(problems), unknown, problems


def within(inner: Path, outer: Path) -> bool:
    """Whether inner is outer or below it, however the two are spelt (case may not matter)."""
    return outer.exists() and any(
        path.exists() and path.samefile(outer) for path in (inner, *inner.parents)
    )


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="gleanings", description=__doc__.split("\n")[0])
    parser.add_argument("command", choices=["harvest", "check"])
    parser.add_argument("--source", type=Path, default=SOURCE, help=f"default: {SOURCE}")
    parser.add_argument("--home", type=Path, default=HOME, help=f"default: {HOME}")
    options = parser.parse_args(arguments)
    source = options.source.expanduser().resolve()
    home = options.home.expanduser().resolve()
    archive = (home / "archive").resolve()
    if not source.is_dir():
        parser.error(f"no such folder: {source}")
    for output in (home, archive):
        if within(output, source) or within(source, output):
            parser.error(f"{output} and {source} must not be inside one another")

    unknown = Counter()
    if options.command == "check":
        counts, problems = check(source, archive)
    else:
        os.umask(0o077)  # everything created from here on is private to its owner
        try:
            archive.mkdir(parents=True, exist_ok=True)
            lock = (home / ".lock").open("w")
        except OSError as error:
            parser.error(f"can't write to {home}: {error.strerror}")
        with lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                parser.error("another harvest is running")
            counts, problems = harvest(source, archive, f"{datetime.now():%Y%m%dT%H%M%S}")
            try:
                with closing(open_database(home / "gleanings.db")) as database:
                    loaded, unknown, unloaded = load(archive, database)
                problems += unloaded
            except sqlite3.Error as error:
                problems.append(f"the database wasn't updated: {error}")
                loaded = 0
    if not counts.total() and not problems:
        problems = [f"no files found in {source}"]
    if options.command == "harvest":
        counts["loaded into the database"] = loaded
    for problem in problems:
        print(problem, file=sys.stderr)
    for what, times in sorted(unknown.items()):
        print(f"archived, but not in the database: {what}: {times}", file=sys.stderr)
    print(", ".join(f"{count} {what}" for what, count in counts.items() if count) or "nothing done")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
