"""The command line.

harvest   copy new and changed transcripts, compressed, into an archive, and load their text
          into a database
check     compare every transcript with its copy, byte by byte
search    find sessions by the words in their prompts, replies, commands and summaries
summarise write a summary of a session with a Claude model, which costs money; with --digest, one
          account of many sessions from their summaries
ls        list sessions, one line for each, or their summaries by project (list is the same); like
          search, it can print JSON for scripts
show      print one session in full, and the command that resumes it
rm        delete sessions for good, here and in Claude Code's own folder; without -i or --yes, only
          list what would go
status    say when the last harvest was, what isn't archived, and how many sessions have a summary;
          also what runs when no command is given
"""

import argparse
import fcntl
import os
import shutil
import sqlite3
import sys
from collections import Counter
from collections.abc import Callable, Collection, Iterator, Mapping, Sequence
from contextlib import closing, contextmanager
from datetime import UTC, date, datetime
from pathlib import Path

import gleanings
from gleanings import archive, as_json, claude, database, digest, removing
from gleanings.ids import FEWEST, enough, fitting, starting
from gleanings.listing import (
    Listing,
    counted,
    describe_all,
    describe_briefly,
    list_summaries,
    totals,
)
from gleanings.outcome import Outcome, Style, dollars, shorten, style_for, styled, visible
from gleanings.search import Result, names, one_line, search
from gleanings.selection import as_day
from gleanings.showing import describe_session, find_session
from gleanings.status import (
    count_summaries,
    describe_harvest,
    describe_status,
    describe_summaries,
    describe_waiting,
    last_harvest,
    record_harvest,
)
from gleanings.summaries import Summary, as_text
from gleanings.summarise import (
    BETTER,
    DEFAULT,
    VERY_LONG,
    Session,
    better_apart,
    estimate,
    plan,
    summarise_all,
)

SOURCE = "~/.claude/projects"
SUMMARISING = ".summarising"  # a lock that summarise shares with itself, and rm doesn't share
HOME = "~/.local/share/gleanings"
NARROWEST, WIDEST = 40, 100  # columns, for text that is wrapped
NAMED = 5  # sessions, when an id fits several
PROJECT = "part of the project folder's path, or all of it from the first /"
AS_JSON = "print a JSON array for scripts, with an object for each session"
NO_FILES = (
    "no files are named after {}, though the database has something of it. "
    "That most likely came from the transcript of a session forked or resumed from it"
)
NOT_LISTED = (
    "left out, as ls doesn't list them for this --project, though they have files in a folder that "
    "fits it: {}. To delete them, give their ids"
)
NOT_LOADED = (
    "left out, as the database doesn't have them: {}. Run harvest first. Any still named after that "
    "may be only leftovers, or may have a transcript that harvest couldn't read or put under another "
    "session, so look at their files before you delete them by id"
)
CHANGED = (
    "left out, as the database doesn't have the latest of their transcripts, so they may have ended "
    "after the day that it gives: {}. Run harvest first. If it can't load one, it says why"
)
NO_DAY = (
    "other session has files but isn't in the database, so the day it ended isn't known",
    "other sessions have files but aren't in the database, so the day they ended isn't known",
)
YES, ALL, QUIT = {"y": "y", "yes": "y"}, {"a": "a", "all": "a"}, {"q": "q", "quit": "q"}
ONLY_YES, NOT_ALL = ("[y/N]", YES), ("[y/N/q]", YES | QUIT)
ANSWERS = ("[y/N/a/q]", YES | ALL | QUIT)
HOW_TO_ANSWER = (
    "y deletes the session, and Enter keeps it. a, if offered, deletes it and the rest of its project. "
    "q\nkeeps it and all that follow. Nothing is deleted until the questions end. Ctrl-C ends them, "
    "and\ndeletes nothing."
)
INTERRUPTED = 130  # the exit code that a shell gives a command that Ctrl-C stopped
UNREAD_DATABASE = "not known, as the database can't be read."


class Refused(Exception):
    """A command that can't go ahead, and why."""


def within(inner: Path, outer: Path) -> bool:
    """Whether inner is outer or below it, however the two are spelt (case may not matter)."""
    return outer.exists() and any(
        path.exists() and path.samefile(outer) for path in (inner, *inner.parents)
    )


def check_apart(source: Path, home: Path) -> None:
    """Refuse to work where output could land among the transcripts, or be taken for one."""
    if not source.is_dir():
        raise Refused(f"no such folder: {source}")
    for output in (home, (home / "archive").resolve()):
        if within(output, source) or within(source, output):
            raise Refused(f"{output} and {source} must not be inside one another")


@contextmanager
def sole_use(home: Path) -> Iterator[None]:
    """Hold the lock that stops harvest and rm from running at the same time, or twice at once."""
    with locked(home, ".lock", fcntl.LOCK_EX, "another harvest or rm is running"):
        yield


@contextmanager
def locked(home: Path, name: str, kind: int, otherwise: str) -> Iterator[None]:
    try:
        home.mkdir(parents=True, exist_ok=True)
        lock = (home / name).open("w")
    except OSError as error:
        raise Refused(f"can't write to {home}: {error.strerror}") from error
    with lock:
        try:
            fcntl.flock(lock, kind | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise Refused(otherwise) from error
        yield


def harvest(source: Path, home: Path) -> Outcome:
    os.umask(0o077)  # everything created from here on is private to its owner
    copies = (home / "archive").resolve()
    with sole_use(home):
        copied = archive.harvest(source, copies, f"{datetime.now():%Y%m%dT%H%M%S}")
        failed = copied.counts["failed"]
        recorded = record(home) if copied.counts.total() > failed else Outcome()
        updated = database.update(copies, home / "gleanings.db")
        return or_nothing_found(copied, source) + recorded + updated


def record(home: Path) -> Outcome:
    try:
        record_harvest(home, datetime.now(UTC))
    except OSError as error:
        return Outcome(problems=(f"the time of this harvest wasn't recorded: {error.strerror}",))
    return Outcome()


def check(source: Path, home: Path) -> Outcome:
    return or_nothing_found(archive.check(source, (home / "archive").resolve()), source)


def or_nothing_found(outcome: Outcome, source: Path) -> Outcome:
    """An empty folder is a problem: most likely the wrong one was given."""
    if outcome.counts.total() or outcome.problems:
        return outcome
    return Outcome(problems=(f"no files found in {source}",))


def report(outcome: Outcome) -> int:
    """Print an outcome, and return the exit code."""
    for line in outcome.problems + outcome.notes:
        print(visible(line), file=sys.stderr)
    counts = [f"{number} {what}" for what, number in outcome.counts.items() if number]
    print(", ".join(counts) or "nothing done")
    return 1 if outcome.problems else 0


def chosen(options: argparse.Namespace) -> tuple[str, date, date]:
    """The project and dates that sessions are chosen by."""
    if options.since > options.until:
        raise Refused(f"--since {options.since} is later than --until {options.until}")
    return options.project, options.since, options.until


def describe(result: Result, style: Style) -> str:
    name, *below = names(result.title, result.headline)
    late = one_line(result.headline) and result.out_of_date
    stale = "Headline out of date: the session has gone on since." if late else ""
    extract = "".join(
        styled(style.match if part.matched else "", part.text) for part in result.extract
    )
    directory = shorten(one_line(result.directory))
    lines = (*below, stale, directory, extract, visible(result.session))
    heading = styled(style.heading, f"{result.ended[:10]}  {name}")
    return "\n    ".join((heading, *filter(None, lines)))


def run_harvest(options: argparse.Namespace) -> int:
    check_apart(options.source, options.home)
    return report(harvest(options.source, options.home))


def run_check(options: argparse.Namespace) -> int:
    check_apart(options.source, options.home)
    return report(check(options.source, options.home))


def run_search(options: argparse.Namespace) -> int:
    filters = chosen(options)
    try:
        with closing(database.open_to_read(options.home / "gleanings.db")) as opened:
            results = search(opened, " ".join(options.words), *filters)
            if options.json:
                copies = (options.home / "archive").resolve()
                print_long(as_json.describe_results(opened, copies, results))
                return 0 if results else 1
    except (database.Unusable, sqlite3.Error) as error:
        raise Refused(str(error)) from error
    style = own_style()
    print("\n\n".join(describe(result, style) for result in results) or "nothing found")
    return 0 if results else 1


def show_summary(session: Session, summary: Summary, style: Style) -> None:
    lines = [visible(line) for line in as_text(summary).splitlines()]
    name, *below = names(session.title, summary.headline)
    heading = styled(style.heading, f"{session.day}  {name}")
    print(
        "\n    ".join((heading, *below, visible(session.id), *lines)),
        end="\n\n",
        flush=True,
    )


def proposal(
    sessions: Sequence[Session], replaced: Sequence[Summary], model: str, again: bool
) -> str:
    """What going ahead would send, replace and cost."""
    sent = (
        f"This would send the masked text of {len(sessions)} session(s) to Anthropic, "
        f"for {model} to summarise."
    )
    writers = ", ".join(sorted({visible(one.model) for one in replaced}))
    replacing = (
        f"Up-to-date summaries it would replace: {len(replaced)}, by {writers}. "
        "An old one is kept if its new one fails."
    )
    cost = (
        f"Estimated cost: {dollars(estimate(model, sessions))}, at list prices read on "
        f"{claude.PRICES_READ}. A request that is refused or fails may still be charged."
    )
    apart = better_apart(model, sessions)
    # Once they are up to date, this command would skip them, but not if it has --again.
    how = (
        f"run these ids on their own with --model {BETTER} --again, and leave them out of this run"
        if again
        else f"first run these ids on their own with --model {BETTER}"
    )
    better = (
        f"Sessions over {VERY_LONG:,} characters, where {BETTER} did better in a trial: "
        f"{len(apart)}. To use it there, at about {dollars(estimate(BETTER, apart))}, {how}:"
    )
    return "\n".join(
        (
            sent,
            *([replacing] if replaced else []),
            cost,
            *([better, *(f"    {visible(one.id)}" for one in apart)] if apart else []),
            "Nothing has been sent. Add --yes to go ahead.",
        )
    )


def whole_id(found: Sequence[str], given: str) -> str:
    """The id that a session was given by the start of, out of those that fit. If none does, it is
    left as it is."""
    if given not in found and len(given) < FEWEST:
        raise Refused(f"give at least the first {FEWEST} characters of an id, not '{given}'")
    if len(found) > 1:
        more = f" and {len(found) - NAMED} more" if len(found) > NAMED else ""
        fitting = f"{', '.join(found[:NAMED])}{more}"
        raise Refused(f"{given} fits {len(found)} sessions, so give more of the id: {fitting}")
    return found[0] if found else given


def run_summarise(options: argparse.Namespace) -> int:
    run = run_digest if options.digest else summarise_chosen
    # Before the lock, which is a file. Sessions can still be summarised once their transcripts have
    # gone.
    if options.source.exists():
        check_apart(options.source, options.home)
    if not (options.yes and options.home.is_dir()):
        return run(options)
    os.umask(0o077)  # as in harvest
    # Several can run at once, but not with rm, or one could store or send a summary of a session
    # that has been deleted.
    with locked(options.home, SUMMARISING, fcntl.LOCK_SH, "rm is running, so try again after it"):
        return run(options)


def run_digest(options: argparse.Namespace) -> int:
    """Print one account of the sessions chosen, from their summaries. Nothing is saved."""
    if options.sessions or options.again:
        raise Refused("--digest takes --project, --since and --until, not ids or --again")
    filters, model = chosen(options), options.model or digest.WRITER
    if filters == ("", date.min, date.max):
        raise Refused("say which sessions: give --project, --since or --until")
    found = read_listing(options.home, filters)
    # They hold trials more than work. Someone who names a project gets it, wherever it is.
    listing, temporary = (found, 0) if options.project else digest.without_temporary(found)
    reach, unchecked = harvested(options)
    problems = (*(one.line for one in listing.unread), *unchecked)
    for line in problems:
        print(visible(line), file=sys.stderr)
    covers = f"{digest.gaps(listing, temporary)}\n{reach}"
    if not listing.projects:
        print(covers)
        return 1
    if not options.yes:
        print(digest_proposal(listing, model, covers))
        return 1 if problems else 0
    need_claude()
    reply = claude.ask(model, digest.INSTRUCTIONS, digest.describe_sources(listing))
    cost = "not known" if reply.cost is None else dollars(reply.cost)
    print(f"cost, as claude reports it: {cost}", file=sys.stderr)
    if reply.answer is None:
        print(f"no digest: {one_line(reply.problem)}", file=sys.stderr)
        return 1
    try:
        written = digest.accept(reply.answer, listing)
    except ValueError as error:  # it has been paid for, and can still be read
        print(
            f"the digest came back in the wrong form, so here it is as it came: {error}",
            file=sys.stderr,
        )
        as_it_came = "\n".join(visible(line) for line in reply.answer.splitlines())
        print_long(f"{as_it_came}\n\n{covers}")
        return 1
    text = digest.describe_digest(written, listing, width(), own_style())
    print_long(f"{text}\n\n{covers}")
    return 1 if problems else 0


def harvested(options: argparse.Namespace) -> tuple[str, tuple[str, ...]]:
    """How far the archive goes, as what has been finished since then can still look open, and a line
    for each thing that couldn't be checked."""
    last, problems = read_last_harvest(options.home)
    if not options.source.exists():
        return f"Last harvest: {last}", problems
    waiting = archive.find_waiting(options.source, (options.home / "archive").resolve())
    lines = f"Last harvest: {last}\nNot archived: {describe_waiting(waiting)}"
    return lines, (*problems, *waiting.problems)


def digest_proposal(listing: Listing, model: str, covers: str) -> str:
    """What going ahead with a digest would send and cost."""
    number = counted(sum(len(one.entries) for one in listing.projects), "summary", "summaries")
    sent = (
        f"This would send {number} to Anthropic, with their sessions' names, dates and folders but "
        f"no transcripts, for {model} to write one digest from."
    )
    cost = (
        f"Estimated cost: {dollars(digest.estimate(model, listing))}, at list prices read on "
        f"{claude.PRICES_READ}. A request that is refused or fails may still be charged."
    )
    return f"{sent}\n{covers}\n{cost}\nNothing has been sent. Add --yes to go ahead."


def need_claude() -> None:
    if not shutil.which(claude.COMMAND):
        raise Refused(f"the {claude.COMMAND} command isn't installed, or isn't on the PATH")


def summarise_chosen(options: argparse.Namespace) -> int:
    model = options.model or DEFAULT
    if options.again and not options.sessions:  # a second try would pay for every one again
        raise Refused("--again needs the ids of the sessions to summarise again")
    filters = chosen(options)
    if not options.sessions and filters == ("", date.min, date.max):
        raise Refused("say which sessions: give their ids, --project, --since or --until")
    path, copies = options.home / "gleanings.db", (options.home / "archive").resolve()
    try:
        with closing(database.open_to_read(path)) as opened:
            ids = [whole_id(starting(opened, given), given) for given in options.sessions]
            planned = plan(opened, copies, ids, *filters)
    except (database.Unusable, sqlite3.Error) as error:
        raise Refused(str(error)) from error
    if planned.unknown:
        raise Refused(f"no such session among those chosen: {', '.join(planned.unknown)}")
    for line in planned.unread:
        print(visible(line), file=sys.stderr)
    current, redone = ((), planned.current) if options.again else (planned.current, ())
    needed = (*planned.needed, *(session for session, _ in redone))
    if options.sessions:
        for session, summary in current:
            show_summary(session, summary, own_style())
    already = Counter(
        {"already up to date": len(current), "with nothing to summarise": planned.empty}
    )
    if not needed:
        return report(Outcome(already))
    if not options.yes:
        replacing = [summary for _, summary in redone]
        print(proposal(needed, replacing, model, options.again))
        return report(Outcome(already)) if already.total() else 0
    need_claude()
    replaced = {session.id for session, _ in redone}
    return report(Outcome(already) + send(needed, replaced, copies, path, model))


def send(
    sessions: tuple[Session, ...], replaced: Collection[str], copies: Path, path: Path, model: str
) -> Outcome:
    """Summarise sessions, show each summary as it comes, and load them into the database."""
    os.umask(0o077)
    costs, problems = [], []
    with closing(summarise_all(sessions, copies, model)) as results:  # so that Ctrl-C stops them
        for result in results:
            costs.append(result.cost)
            if result.summary:
                show_summary(result.session, result.summary, own_style())
            else:
                problem = one_line(result.problem)
                kept = "; its old summary is kept" if result.session.id in replaced else ""
                problems.append(f"not summarised: {result.session.id}: {problem}{kept}")
    known = [cost for cost in costs if cost is not None]
    uncounted = len(costs) - len(known)
    but = f", not counting {uncounted} session(s) whose cost isn't known" if uncounted else ""
    done = Outcome(
        Counter(summarised=len(sessions) - len(problems)),
        tuple(problems),
        (f"cost, as claude reports it: {dollars(sum(known))}{but}",),
    )
    try:
        with sole_use(path.parent):
            return done + database.update(copies, path)
    except Refused as error:
        return done + Outcome(notes=(f"{error}, so the next one will load the summaries",))


def print_long(text: str) -> None:
    """Print something long, which may go to a pager or head that stops reading early."""
    try:
        print(text, flush=True)
    except BrokenPipeError:  # leave nothing to be written on exit, which would fail again
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())


def own_style() -> Style:
    """The style for what is printed now."""
    terminal = sys.stdout is not None and sys.stdout.isatty()  # it is None if it was closed
    return style_for(terminal, os.environ)


def width() -> int:
    """How many columns to wrap text to."""
    return max(NARROWEST, min(shutil.get_terminal_size((WIDEST, 24)).columns, WIDEST))


def read_listing(home: Path, filters: tuple[str, date, date]) -> Listing:
    try:
        with closing(database.open_to_read(home / "gleanings.db")) as opened:
            return list_summaries(opened, (home / "archive").resolve(), *filters)
    except (database.Unusable, sqlite3.Error) as error:
        raise Refused(str(error)) from error


def run_list(options: argparse.Namespace) -> int:
    listing = read_listing(options.home, chosen(options))
    for one in listing.unread:
        print(visible(one.line), file=sys.stderr)
    if options.json:
        if listing.strays:  # which an array of sessions has no place for
            number = counted(listing.strays, "summary is", "summaries are")
            print(f"{number} for sessions not in the database", file=sys.stderr)
        print_long(as_json.describe_listing(listing))
        listed = listing.projects or listing.missing or listing.empty
        return 0 if listed and not listing.unread else 1
    if not (listing.projects or listing.missing or listing.empty or listing.strays):
        print("nothing found", file=sys.stdout if options.long else sys.stderr)
        return 1
    if not options.long:
        listed = listing.projects or listing.missing or listing.empty
        if listed:
            # A terminal's own width, and none when the output goes elsewhere, unless COLUMNS is set.
            print_long(describe_briefly(listing, shutil.get_terminal_size((0, 0)).columns or None))
        # Only sessions go to stdout, so that another command can read them.
        print(f"{'\n' if listed else ''}{totals(listing)}", file=sys.stderr)
    else:
        print_long(describe_all(listing, options.long > 1, width(), own_style()))
        listed = listing.projects
    return 0 if listed and not listing.unread else 1


def run_show(options: argparse.Namespace) -> int:
    copies = (options.home / "archive").resolve()
    try:
        with closing(database.open_to_read(options.home / "gleanings.db")) as opened:
            session = whole_id(starting(opened, options.session), options.session)
            record = find_session(opened, copies, session)
    except (database.Unusable, sqlite3.Error) as error:
        raise Refused(str(error)) from error
    if not record:
        raise Refused(f"no such session: {options.session}")
    for line in record.unread:
        print(visible(line), file=sys.stderr)
    print_long(describe_session(record, options.source, copies, width(), own_style()))
    return 1 if record.unread else 0


def refuse_if_running(sessions: Collection[str], others: Path) -> None:
    """Refuse if any session is in use, or if the claude command can't tell. It speaks only for the
    folder that it uses itself, which has to be the one that would be deleted from."""
    asked = claude.own_folder()
    if not (asked.is_absolute() and asked.exists() and asked.samefile(others)):
        usual = Path(claude.FOLDER).expanduser()
        is_usual = usual.exists() and usual.samefile(others)
        change = "unset CLAUDE_CONFIG_DIR" if is_usual else f"set CLAUDE_CONFIG_DIR to {others}"
        raise Refused(
            f"can't tell whether a session is in use: {claude.COMMAND} looks in {asked}, and these "
            f"are in {others}. To go ahead, {change}"
        )
    try:
        running = claude.running()
    except claude.Unanswered as error:
        raise Refused(f"can't tell whether a session is in use: {error}") from error
    if used := [session for session in sessions if session in running]:
        raise Refused(
            f"in use, so nothing was deleted: {', '.join(used)}. Close it in the terminal, or archive "
            "or delete it in the desktop app, which keeps it running for a while after its last turn"
        )


def recall(path: Path, sessions: Sequence[str]) -> dict[str, removing.Known | None]:
    """What the database says of sessions, if it can be read. They can be deleted all the same."""
    try:
        return removing.recall(path, sessions)
    except (database.Unusable, sqlite3.Error) as error:
        print(visible(f"the database can't say more about them: {error}"), file=sys.stderr)
        return dict.fromkeys(sessions)


@contextmanager
def nothing_unread() -> Iterator[None]:
    """Refuse to delete anything of a session if part of it can't be read, or is a symlink."""
    try:
        yield
    except removing.Unsafe as error:
        raise Refused(str(error)) from error
    except OSError as error:
        raise Refused(f"can't read {error.filename}: {error.strerror}") from error


def ask_about(session: str, question: str, details: str, letters: Mapping[str, str]) -> str:
    """Show a session, ask about it, and return the letter that the answer stands for, if any."""
    print(f"\n{details}")
    try:
        return letters.get(input(question).strip().lower(), "")
    except EOFError:  # nobody is there to say yes
        print()
        print(
            f"The input ended before an answer about {session}, so it is kept, and so are any after "
            "it. Any that you said yes to still go. If this was run by xargs, give that -o.",
            file=sys.stderr,
        )
        return "q"


def agreed(
    known: Mapping[str, removing.Known | None], details: Callable[[str, Collection[str]], str]
) -> Sequence[str]:
    """Those of some sessions that the user says to delete, asked about one at a time, by project."""
    groups, shown = removing.by_project(known), enough(known)
    order = [session for group in groups for session in group.sessions]
    if len(order) > 1:
        print(f"\n{HOW_TO_ANSWER}")

    def ask(session: str, chosen: Collection[str]) -> str:
        at = f" ({order.index(session) + 1} of {len(order)})" if len(order) > 1 else ""
        # Sessions that the database lacks may be of several projects, so there is no "all" of one.
        choices, letters = NOT_ALL if known[session] is None else ANSWERS
        if len(order) == 1:
            choices, letters = ONLY_YES
        question = visible(f"Delete {session[:shown]}{at}? {choices} ")
        return ask_about(session, question, details(session, chosen), letters)

    return removing.agreed(groups, ask)


def beside(source: Path) -> Path:
    """The folder that Claude Code's folder of transcripts is in, even if that is a symlink to
    somewhere else, which has been followed by now."""
    usual = (Path(claude.FOLDER).expanduser(), claude.own_folder())
    linked = (one for one in usual if one.is_absolute() and (one / "projects").resolve() == source)
    return next(linked, source.parent)


def has_none(copies: Path) -> bool:
    """Whether there is no archive, or an empty one. Raises OSError if it can't be read."""
    return not copies.exists() or not any(copies.iterdir())


def refuse_if_away(home: Path) -> None:
    """Refuse if the archive or the database seems to be on a disk that isn't connected, as what is
    there would outlive the session. A disk's folder can be there without it, and is then empty."""
    copies, path = home / "archive", home / "gleanings.db"
    if not path.resolve().parent.exists() and path.is_symlink():
        raise Refused(f"the database isn't at {path.resolve()}. If its disk is away, connect it")
    broken, loaded = copies.is_symlink() and not copies.exists(), path.exists() and has_files(path)
    if has_none(copies) and (broken or loaded):
        remedies = (
            *([f"remove the symlink {copies}"] if broken else []),
            *([f"move {path} somewhere safe"] if path.exists() else []),
        )
        warning = (
            ". That database may be the only copy of old sessions, and it keeps the text of these"
        )
        raise Refused(
            f"there is no archive at {copies.resolve()}, or it is empty. If its disk is away, connect "
            f"it. If it has gone for good, {' and '.join(remedies)}, then run this again"
            f"{warning if path.exists() else ''}"
        )


def has_files(path: Path) -> bool:
    """Whether the database was loaded from an archive with anything in it, as far as can be told."""
    try:
        return removing.was_loaded(path)
    except database.Unusable, sqlite3.Error:
        return True


def ids_in(path: Path) -> frozenset[str]:
    """The ids that the database has. None if it can't be read, which recall says."""
    try:
        return removing.known_ids(path)
    except database.Unusable, sqlite3.Error:
        return frozenset()


def pick_ids(given: Sequence[str], ids: Collection[str], loaded: Collection[str]) -> Sequence[str]:
    """The sessions whose ids, or the start of them, were given. Ids are those that have files, and
    loaded those that the database has."""
    both = {*ids, *loaded}
    chosen = tuple(dict.fromkeys(whole_id(fitting(both, one), one) for one in given))
    if unknown := [session for session in chosen if session not in both]:
        raise Refused(f"no files of such a session: {', '.join(unknown)}")
    if without := [session for session in chosen if session not in ids]:
        raise Refused(NO_FILES.format(", ".join(without)))
    return chosen


def is_dated(options: argparse.Namespace) -> bool:
    """Whether --since or --until leaves out any day."""
    return (options.since, options.until) != (date.min, date.max)


def describe_choice(options: argparse.Namespace) -> str:
    """The options that choose sessions, with the dates that they stand for."""
    parts = (
        *([f"--project {options.project}"] if options.project is not None else []),
        *([f"--since {options.since}"] if options.since != date.min else []),
        *([f"--until {options.until}"] if options.until != date.max else []),
    )
    return " ".join(parts)


def describe_days(since: date, until: date) -> str:
    """The days that sessions are chosen by, as 4w stands for another day tomorrow."""
    if since == until:
        days = f"on {since}"
    elif since == date.min:
        days = f"on {until} or before"
    elif until == date.max:
        days = f"on {since} or after"
    else:
        days = f"from {since} to {until}"
    return f"Sessions that ended {days}, in UTC."


def pick_matching(
    options: argparse.Namespace, path: Path, every: removing.Named, copies: Path
) -> tuple[Sequence[str], tuple[str, ...], tuple[str, ...]]:
    """The sessions that match part of a project's path, some days or both, and have files. Then a
    line about those that seem to belong to the project but aren't among them, and one that counts
    those that may have ended on such a day."""
    project, days, choice = (
        options.project,
        (options.since, options.until),
        describe_choice(options),
    )
    roots = (options.source, copies)
    try:
        # In this order, or a harvest in between could hide a session: those that are late, then all
        # that they may be among, then those that match.
        late = removing.unharvested(every, *roots, path) if is_dated(options) else frozenset()
        by_then = removing.matching(path, project or "", date.min, options.until)
        listed, loaded = removing.matching(path, project or "", *days), removing.known_ids(path)
        ended_then = removing.matching(path, "", *days)
        known = {} if project is None else removing.fitting(path, project)
    except (database.Unusable, sqlite3.Error) as error:
        raise Refused(f"can't tell which sessions match {choice}: {error}") from error
    ids = removing.sessions(every)
    # A session can have ended later than the database says, but not earlier. So one that is late may
    # have gone past --until, or on to --since.
    settled = listed if options.until == date.max else ()
    unsure = [session for session in by_then if session in late and session not in settled]
    without = [session for session in listed if session not in ids]
    in_folders = () if project is None else removing.in_folders(every, project, roots, known)
    others = sorted(set(in_folders).difference(listed))
    reasons = (
        (f"left out: {NO_FILES}", without),
        (CHANGED, unsure),
        (NOT_LISTED, [session for session in others if session in ended_then]),
        (NOT_LOADED, [session for session in others if session not in loaded]),
    )
    left = tuple(reason.format(", ".join(those)) for reason, those in reasons if those)
    # Without a project, these can be many, and nothing says that they were meant.
    unknown = len(ids - loaded) if project is None else 0
    noted = (counted(unknown, *NO_DAY),) if unknown else ()
    if not (chosen := tuple(session for session in listed if session in ids.difference(unsure))):
        raise Refused(". ".join((f"no session to delete matches {choice}", *left, *noted)))
    return chosen, left, noted


def refuse_if_later(
    options: argparse.Namespace,
    found: removing.Named,
    chosen: Sequence[str],
    copies: Path,
    path: Path,
) -> None:
    """Refuse if a session chosen by --until may have gone past it since then, as while -i asked."""
    if options.until == date.max:
        return
    try:
        with nothing_unread():
            late = removing.unharvested(found, options.source, copies, path)
        still = removing.matching(path, options.project or "", options.since, options.until)
    except (database.Unusable, sqlite3.Error) as error:
        raise Refused(f"can't tell if any has changed, so nothing was deleted: {error}") from error
    if gone := [session for session in chosen if session in late or session not in still]:
        raise Refused(
            f"changed since they were chosen, so nothing was deleted: {', '.join(gone)}. Run harvest, "
            "then try again"
        )


def refuse_unless_told_which(options: argparse.Namespace) -> None:
    """Refuse rm unless it was given either ids, or enough of a project's path or some days, and can
    ask if it is to."""
    chosen(options)  # which refuses days in the wrong order
    matched = options.project is not None or is_dated(options)
    if not matched and not options.sessions:
        raise Refused("say which sessions: give their ids, --project, --since or --until")
    if matched and options.sessions:
        raise Refused("give either ids, or --project, --since and --until, not both")
    if options.interactive and (sys.stdin is None or sys.stdout is None):
        raise Refused("-i can't ask anything, as its input or output is closed")
    if options.project is not None and removing.is_too_little(options.project):
        raise Refused(
            f"--project '{options.project}' has no letter or digit in it, so it could fit any project"
        )


def run_rm(options: argparse.Namespace) -> int:
    refuse_unless_told_which(options)
    check_apart(options.source, options.home)
    copies, path = (options.home / "archive").resolve(), options.home / "gleanings.db"
    others = beside(options.source)
    with nothing_unread():
        refuse_if_away(options.home)
        every = removing.look(options.source, others, copies)
        if options.sessions:
            ids = removing.sessions(every)
            chosen, left, noted = pick_ids(options.sessions, ids, ids_in(path)), (), ()
        else:
            chosen, left, noted = pick_matching(options, path, every, copies)
        found = removing.only(every, chosen)
        missing = copies if has_none(copies) else None
        known = recall(path, chosen)
        whole = removing.describe_whole(found, known, others, missing)
        if is_dated(options):
            whole = f"{describe_days(options.since, options.until)}\n{whole}"
        if options.interactive:
            described, details = whole, removing.questions(found, known)
        else:
            described = f"{removing.describe_projects(found, known)}\n\n{whole}"
    for line in (*found.skipped, *left, *noted):
        print(visible(line), file=sys.stderr)
    incomplete = 1 if found.skipped or left else 0
    if not (options.yes or options.interactive):
        print_long(
            f"{described}\n\nNothing has been deleted. Add --yes to go ahead, or -i to be asked "
            "about each session."
        )
        return incomplete
    print(described, flush=True)
    refuse_if_running(chosen, others)
    if options.interactive:
        try:
            chosen = agreed(known, details)
        except KeyboardInterrupt:
            print("\n\nNothing has been deleted.")
            return INTERRUPTED
        if not chosen:
            kept = "the session was" if len(known) == 1 else f"all {len(known)} sessions were"
            print(f"\nNothing has been deleted: {kept} kept.")
            return incomplete
    os.umask(0o077)  # as in harvest
    summarising = "summarise is running, and could store or send a summary. Try again after it"
    alone = locked(options.home, SUMMARISING, fcntl.LOCK_EX, summarising)
    with sole_use(options.home), alone:
        with nothing_unread():  # looked for again, as a harvest may just have added a copy
            refuse_if_away(options.home)
            found = removing.only(removing.look(options.source, others, copies), chosen)
        refuse_if_running(chosen, others)  # asked again, as one may have been opened since
        refuse_if_later(options, found, chosen, copies, path)  # or opened and closed
        number = counted(len(chosen), "session", "sessions")
        kept = f" and keeping {len(known) - len(chosen)}" if options.interactive else ""
        print(f"\nDeleting {number}{kept}, then building the database again.", flush=True)
        return report(removing.remove(found, chosen, copies, path)) or incomplete


def read_last_harvest(home: Path) -> tuple[str, tuple[str, ...]]:
    """When the last harvest was, in words, and a line if that couldn't be read."""
    try:
        last = last_harvest(home)
    except OSError as error:
        problem = f"the time of the last harvest can't be read: {error.strerror}"
        return "not known, as its record can't be read.", (problem,)
    return describe_harvest(last, datetime.now(UTC), (home / "archive").exists()), ()


def read_summaries(home: Path) -> tuple[str, tuple[str, ...]]:
    """How many sessions have a summary, in words, and a line for each thing that couldn't be read."""
    path = home / "gleanings.db"
    try:
        path.stat()  # as exists would say no if it couldn't tell
    except FileNotFoundError:
        if not (home / "archive").exists():
            return "none yet.", ()
        return "not known, as there is no database. Run `gleanings harvest` to build it.", ()
    except OSError as error:
        return UNREAD_DATABASE, (f"the database can't be read: {error.strerror}",)
    try:
        with closing(database.open_to_read(path)) as opened:
            listing = list_summaries(opened, (home / "archive").resolve())
    except (database.Unusable, sqlite3.Error) as error:
        return UNREAD_DATABASE, (f"the database can't be read: {error}",)
    return describe_summaries(count_summaries(listing)), tuple(one.line for one in listing.unread)


def run_status(options: argparse.Namespace) -> int:
    check_apart(options.source, options.home)
    waiting = archive.find_waiting(options.source, (options.home / "archive").resolve())
    looked_at = Outcome(Counter(files=waiting.files), waiting.problems)
    harvested, unread = read_last_harvest(options.home)
    summaries, unreadable = read_summaries(options.home)
    problems = (*or_nothing_found(looked_at, options.source).problems, *unread, *unreadable)
    for line in problems:
        print(visible(line), file=sys.stderr)
    print_long(describe_status(harvested, waiting, summaries))
    return 1 if problems else 0


def folder(text: str) -> Path:
    return Path(text).expanduser().resolve()


def day(text: str) -> date:
    try:
        return as_day(text, datetime.now(UTC).date())
    except ValueError as error:
        raise argparse.ArgumentTypeError(
            f"'{visible(text)}' isn't a date such as 2026-01-31, today, yesterday, 7d or 2w"
        ) from error


def parse(arguments: list[str] | None) -> tuple[argparse.ArgumentParser, argparse.Namespace]:
    parser = argparse.ArgumentParser(prog="gleanings", description=gleanings.__doc__)
    commands = parser.add_subparsers(required=True, metavar="command")

    def add(
        name: str, run: Callable[[argparse.Namespace], int], about: str, *aliases: str
    ) -> argparse.ArgumentParser:
        command = commands.add_parser(name, aliases=aliases, help=about, description=about)
        command.set_defaults(run=run)
        command.add_argument("--home", type=folder, default=HOME, help=f"default: {HOME}")
        return command

    copier = add("harvest", run_harvest, "copy new and changed transcripts, and load their text")
    checker = add("check", run_check, "compare every transcript with its copy")
    finder = add("search", run_search, "find sessions by the words in them")
    finder.add_argument("words", nargs="+", help="any of these; rarer words count for more")
    finder.add_argument("--json", action="store_true", help=AS_JSON)
    writer = add(
        "summarise",
        run_summarise,
        "summarise sessions with a Claude model, which costs money and sends their text to "
        "Anthropic; without --yes, only say what it would cost",
    )
    writer.add_argument(
        "sessions", nargs="*", metavar="session", help="a session's id, or the start of it"
    )
    writer.add_argument("--yes", action="store_true", help="go ahead: send the text")
    writer.add_argument(
        "--again",
        action="store_true",
        help="replace the summaries of the sessions given, even if they are up to date",
    )
    writer.add_argument(
        "--model",
        choices=claude.PRICES,
        help=f"default: {DEFAULT}, or {digest.WRITER} with --digest",
    )
    writer.add_argument(
        "--digest",
        action="store_true",
        help="print one account of the sessions chosen instead, written from the summaries that "
        "they have: what may still be open, and what was done in each project",
    )
    lister = add("ls", run_list, "list sessions, one line for each", "list")
    form = lister.add_mutually_exclusive_group()
    form.add_argument(
        "-l",
        "--long",
        action="count",
        default=0,
        help="print summaries instead, by project, and only count the sessions without one; "
        "-ll gives each summary in full",
    )
    form.add_argument("--json", action="store_true", help=AS_JSON)
    shower = add("show", run_show, "print one session in full, and the command that resumes it")
    shower.add_argument("session", help="its id, or the start of it")
    remover = add(
        "rm",
        run_rm,
        "delete sessions for good, from the archive and from Claude Code's own folder; without -i "
        "or --yes, only list what would go",
    )
    remover.add_argument(
        "sessions", nargs="*", metavar="session", help="a session's id, or the start of it"
    )
    remover.add_argument(
        "--project",
        help=f"instead of ids, {PROJECT}: the sessions that ls lists for it, "
        "and for --since and --until, which can also be given alone",
    )
    consent = remover.add_mutually_exclusive_group()
    consent.add_argument(
        "-f", "--yes", action="store_true", help="go ahead: delete them all, without asking"
    )
    consent.add_argument(
        "-i",
        "--interactive",
        action="store_true",
        help="ask about each session, by project, before deleting any",
    )
    teller = add(
        "status",
        run_status,
        "say when the last harvest was, what isn't archived, and how many sessions have a summary; "
        "also what runs when no command is given",
    )
    for command in (copier, checker, writer, shower, remover, teller):
        command.add_argument(
            "--source",
            type=folder,
            default=SOURCE,
            help=f"where the transcripts are; default: {SOURCE}",
        )
    for command in (finder, writer, lister):
        command.add_argument("--project", default="", help=PROJECT)
    for command in (finder, writer, lister, remover):
        command.add_argument(
            "--since",
            type=day,
            default=date.min,
            metavar="DATE",
            help="leave out sessions that ended before this day: YYYY-MM-DD, today, yesterday, or "
            "a number of days or weeks ago, such as 7d or 2w",
        )
        command.add_argument(
            "--until",
            type=day,
            default=date.max,
            metavar="DATE",
            help="leave out sessions that ended after this day",
        )
    given = sys.argv[1:] if arguments is None else arguments
    return parser, parser.parse_args(given or ["status"])


def main(arguments: list[str] | None = None) -> int:
    parser, options = parse(arguments)
    try:
        return options.run(options)
    except Refused as error:
        parser.error(visible(str(error)))
