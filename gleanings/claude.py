"""Asking a Claude model one question through the `claude` command, and what that costs.

This is the only part of gleanings that uses the network. It also asks the command which sessions
are running, which sends nothing.
"""

import json
import os
import subprocess
import tempfile
from collections.abc import Mapping
from pathlib import Path
from typing import Any, NamedTuple

COMMAND = "claude"
TIMEOUT = 900  # seconds
FOLDER = "~/.claude"  # where Claude Code keeps everything, unless CLAUDE_CONFIG_DIR says otherwise
SOON = 30  # seconds, for an answer that doesn't need a model


class Rates(NamedTuple):
    """US dollars for a million tokens."""

    sent: float
    received: float


class Price(NamedTuple):
    usual: Rates
    long: Rates  # for a request that sends more than LONG tokens


LONG = 100_000
PRICES_READ = "2026-12-30"  # from https://platform.claude.com/docs/en/about-claude/pricing
PRICES = {
    "claude-haiku-5-5": Price(Rates(0.10, 0.50), Rates(0.50, 2.50)),
    "claude-sonnet-5-6": Price(Rates(2, 10), Rates(2, 10)),
    "claude-opus-5-6": Price(Rates(4, 20), Rates(4, 20)),
    "claude-opus-4-8": Price(Rates(5, 25), Rates(5, 25)),
}

CHARACTERS = 2.7  # in a token, measured on prose with some code
OVERHEAD = 1_800  # tokens sent besides the text: instructions and Claude Code's own
ANSWER = 1_500  # tokens received, thinking included


class Reply(NamedTuple):
    answer: str | None
    problem: str  # why there is no answer
    cost: float | None  # as claude reports it, or None if text was sent and it didn't say


def estimate(
    model: str, characters: int, received: int = ANSWER, in_a_token: float = CHARACTERS
) -> float:
    """Roughly what it costs to ask about a text, in US dollars at list prices."""
    sent = OVERHEAD + characters / in_a_token
    rates = PRICES[model].long if sent > LONG else PRICES[model].usual
    return (sent * rates.sent + received * rates.received) / 1_000_000


def command(model: str, instructions: str) -> list[str]:
    """The command to run. The text isn't in it, as other users can see a command's arguments.

    --json-schema isn't used. When a model gets the form wrong, claude sends everything again, up to
    several times, and a long text costs too much for that.
    """
    return [
        *(COMMAND, "--print", "--output-format", "json", "--model", model, "--effort", "medium"),
        *("--tools", "", "--safe-mode", "--no-session-persistence"),
        *("--system-prompt", instructions),
    ]


def cost_in(found: Mapping[str, Any]) -> float | None:
    """The cost that claude reports, or None if it gives none. An answer is worth having anyway."""
    try:
        return float(found["total_cost_usd"])
    except LookupError, TypeError, ValueError:
        return None


def understand(output: str, errors: str) -> Reply:
    """What claude's output says."""
    try:
        found = json.loads(output)
        # Half a surrogate pair is valid JSON, but can't be stored.
        answer = str(found.get("result") or "").encode(errors="replace").decode()
        cost = cost_in(found)
        if found.get("is_error") or not answer:
            return Reply(None, answer or "no answer", cost)
        return Reply(answer, "", cost)
    except ValueError, AttributeError:
        return Reply(None, errors.strip() or "claude's output wasn't understood", None)


class Unanswered(Exception):
    """The claude command didn't say which sessions are running, and why."""


def own_folder() -> Path:
    """The folder whose sessions the claude command would speak for."""
    given = os.environ.get("CLAUDE_CONFIG_DIR")
    return Path(FOLDER).expanduser() if given is None else Path(given)


def running() -> frozenset[str]:
    """The ids of the sessions that have a process, in a terminal or in the desktop app. Only those
    of own_folder are known."""
    with tempfile.TemporaryDirectory(prefix="gleanings-") as folder:  # which has no settings
        try:
            done = subprocess.run(
                [COMMAND, "agents", "--json"],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                cwd=folder,
                timeout=SOON,
                check=True,
            )
            ids = [one["sessionId"] for one in json.loads(done.stdout)]
        except subprocess.SubprocessError as error:
            raise Unanswered(f"{COMMAND} agents failed: {error}") from error
        except OSError as error:
            raise Unanswered(f"can't run {COMMAND}: {error.strerror}") from error
        except (LookupError, TypeError, ValueError) as error:
            raise Unanswered(f"the answer of {COMMAND} agents wasn't understood") from error
    if not all(isinstance(id_, str) for id_ in ids):
        raise Unanswered(f"the answer of {COMMAND} agents wasn't understood")
    return frozenset(ids)


def ask(model: str, instructions: str, text: str) -> Reply:
    """Send a text with instructions, once."""
    # Caching would double the price of a text that is only sent once.
    environment = os.environ | {"DISABLE_PROMPT_CACHING": "1"}
    # Claude Code tells the model which folder it is in, so run it in an empty one.
    with tempfile.TemporaryDirectory(prefix="gleanings-") as folder:
        try:
            done = subprocess.run(
                command(model, instructions),
                input=text.encode(errors="replace"),
                capture_output=True,
                cwd=folder,
                env=environment,
                timeout=TIMEOUT,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return Reply(None, f"no answer after {TIMEOUT} seconds", None)
        except OSError as error:
            return Reply(None, f"can't run {COMMAND}: {error.strerror}", 0)
    return understand(done.stdout.decode(errors="replace"), done.stderr.decode(errors="replace"))
