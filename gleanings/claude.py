"""Asking a Claude model one question through the `claude` command, and what that costs.

This is the only part of gleanings that uses the network.
"""

import json
import os
import subprocess
import tempfile
from collections.abc import Mapping
from typing import Any, NamedTuple

COMMAND = "claude"
TIMEOUT = 900  # seconds


class Rates(NamedTuple):
    """US dollars for a million tokens."""

    sent: float
    received: float


class Price(NamedTuple):
    usual: Rates
    long: Rates  # for a request that sends more than LONG tokens


LONG = 100_000
PRICES_READ = "2026-12-29"  # from https://platform.claude.com/docs/en/about-claude/pricing
PRICES = {
    "claude-haiku-5-5": Price(Rates(0.10, 0.50), Rates(0.50, 2.50)),
    "claude-sonnet-5-6": Price(Rates(2, 10), Rates(2, 10)),
    "claude-opus-5-6": Price(Rates(4, 20), Rates(4, 20)),
}

CHARACTERS = 2.7  # in a token, measured on prose with some code
OVERHEAD = 1_800  # tokens sent besides the text: instructions, schema and Claude Code's own
ANSWER = 1_500  # tokens received, thinking included


class Reply(NamedTuple):
    answer: Mapping[str, Any] | None
    problem: str  # why there is no answer
    cost: float  # as claude reports it, and not always nothing when there is no answer


def estimate(model: str, characters: int) -> float:
    """Roughly what it costs to ask about a text, in US dollars at list prices."""
    sent = OVERHEAD + characters / CHARACTERS
    rates = PRICES[model].long if sent > LONG else PRICES[model].usual
    return (sent * rates.sent + ANSWER * rates.received) / 1_000_000


def command(model: str, instructions: str, schema: Mapping[str, Any]) -> list[str]:
    """The command to run. The text isn't in it, as other users can see a command's arguments."""
    return [
        *(COMMAND, "--print", "--output-format", "json", "--model", model, "--effort", "medium"),
        *("--tools", "", "--safe-mode", "--no-session-persistence"),
        *("--system-prompt", instructions, "--json-schema", json.dumps(schema)),
    ]


def understand(output: str, errors: str) -> Reply:
    """What claude's output says."""
    try:
        found = json.loads(output)
        cost = float(found.get("total_cost_usd") or 0)
        answer = found.get("structured_output")
        if not found.get("is_error") and isinstance(answer, dict):
            return Reply(answer, "", cost)
        return Reply(None, str(found.get("result") or "no answer"), cost)
    except ValueError, TypeError, AttributeError:
        return Reply(None, errors.strip() or "claude's output wasn't understood", 0)


def ask(model: str, instructions: str, schema: Mapping[str, Any], text: str) -> Reply:
    """Send a text with instructions, for an answer in the form that the schema gives."""
    # Caching would double the price of a text that is only sent once.
    environment = os.environ | {"DISABLE_PROMPT_CACHING": "1"}
    # Claude Code tells the model which folder it is in, so run it in an empty one.
    with tempfile.TemporaryDirectory(prefix="gleanings-") as folder:
        try:
            done = subprocess.run(
                command(model, instructions, schema),
                input=text.encode(errors="replace"),
                capture_output=True,
                cwd=folder,
                env=environment,
                timeout=TIMEOUT,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return Reply(None, f"no answer after {TIMEOUT} seconds", 0)
        except OSError as error:
            return Reply(None, f"can't run {COMMAND}: {error.strerror}", 0)
    return understand(done.stdout.decode(errors="replace"), done.stderr.decode(errors="replace"))
