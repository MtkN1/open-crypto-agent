"""The user's repository, where Open Crypto Agent works."""

from pathlib import Path

# The top folders of the user's repository, and what goes in each.
FOLDERS = {
    "knowledge": "Markdown notes about the crypto domain and the user's policy.",
    "strategies": "Source code of the trading strategies.",
    "app": "How Open Crypto Agent runs here: settings, plugins, dashboards.",
}


def inspect(path: Path) -> dict[str, object]:
    """Tell what the repository has now."""
    return {
        "path": str(path),
        "git": (path / ".git").exists(),
        "folders": {name: (path / name).is_dir() for name in FOLDERS},
    }
