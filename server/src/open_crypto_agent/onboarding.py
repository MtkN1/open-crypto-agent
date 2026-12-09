"""Onboarding: the first chat with a new person.

When the person creates a coordinator and the workspace has no
``knowledge/policy.md`` yet, this is their first time. The app then sends
the coordinator a first message (:func:`onboarding_message`) so it starts
the chat on its own, in the person's language. The steps of the
onboarding are in ``agents/coordinator/ONBOARDING.md``.

The steps go in this message, not in the coordinator's prompt. The
``claude-native`` harness puts the prompt on the ``claude`` command line
in tmux, and tmux refuses a command over about 16 KB ("command too
long"). A message has no such limit. See :data:`MAX_PROMPT_BYTES`.

The person's language comes from the web client (``navigator.language``),
or from the ``Accept-Language`` header of the request.
"""

import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path

GUIDE_FILE = "ONBOARDING.md"
"""The onboarding steps, in the coordinator's folder ``agents/coordinator/``."""

MAX_PROMPT_BYTES = 12_000
"""The most a role's prompt may have, with the shared rules.

``claude-native`` passes the prompt on the command line, with other long
arguments, and tmux takes at most about 16 KB in all. A prompt of about
14 KB failed to start. Put long text that is needed only once in a
message instead, as onboarding does.
"""

POLICY_FILE = "knowledge/policy.md"
"""The person's policy. When it exists, onboarding is done."""

ONBOARDING_PREFIX = "[Onboarding]"
"""How the first message starts. The chat does not show this message."""

DEFAULT_LANGUAGE = "en"

# A BCP 47 language tag, like "ja", "en-US", or "zh-Hant-TW".
_LANGUAGE_TAG = re.compile(r"^[A-Za-z]{2,8}(-[A-Za-z0-9]{1,8})*$")


def needs_onboarding(workspace: Path) -> bool:
    """Return ``True`` if the workspace has no policy yet."""
    return not (workspace / POLICY_FILE).is_file()


def clean_language(value: str | None) -> str | None:
    """Return ``value`` if it is a language tag, else ``None``."""
    if value is None:
        return None
    value = value.strip()
    return value if _LANGUAGE_TAG.match(value) else None


def language_from_header(header: str | None) -> str | None:
    """Return the first language of an ``Accept-Language`` header.

    The browser lists the person's languages, most wanted first, like
    ``ja,en-US;q=0.9,en;q=0.8``. ``*`` means any language, so it is skipped.
    """
    if not header:
        return None
    for part in header.split(","):
        tag = part.split(";")[0].strip()
        if tag != "*" and (language := clean_language(tag)):
            return language
    return None


def onboarding_message(language: str, guide: str) -> str:
    """Return the first message to a new coordinator.

    ``guide`` is the text of :data:`GUIDE_FILE`.
    """
    return (
        f"{ONBOARDING_PREFIX} The person just created you, and this is their "
        f"first time. There is no `{POLICY_FILE}` yet. The language of their "
        f"browser is `{language}`. Speak to them in that language. Start the "
        "onboarding now, with the steps below. This message comes from the "
        "app. The person does not see it.\n\n" + guide.strip() + "\n"
    )
