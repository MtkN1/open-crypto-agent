import stat
from typing import TYPE_CHECKING

import pytest
from open_crypto_agent.secrets_store import (
    FILE_MODE,
    NoSecretError,
    SecretError,
    SecretStore,
)

if TYPE_CHECKING:
    from pathlib import Path


def test_save_list_get_delete(tmp_path: Path) -> None:
    store = SecretStore(tmp_path / "config" / "secrets.json")
    assert store.all() == []
    store.set("binance-main", "k3y", "Binance API key")
    store.set("wallet", "s3cret")
    assert [s.name for s in store.all()] == ["binance-main", "wallet"]
    assert store.all()[0].note == "Binance API key"
    assert store.get("binance-main") == "k3y"
    assert sorted(store.values()) == ["k3y", "s3cret"]
    store.delete("wallet")
    with pytest.raises(NoSecretError):
        store.get("wallet")
    with pytest.raises(NoSecretError):
        store.delete("wallet")


def test_file_is_only_for_the_owner(tmp_path: Path) -> None:
    store = SecretStore(tmp_path / "secrets.json")
    store.set("a", "1")
    assert stat.S_IMODE(store.path.stat().st_mode) == FILE_MODE


@pytest.mark.parametrize("name", ["", "Upper", "a b", "../x", "-a", "a" * 64])
def test_bad_names(tmp_path: Path, name: str) -> None:
    with pytest.raises(SecretError):
        SecretStore(tmp_path / "secrets.json").set(name, "v")


def test_bad_file(tmp_path: Path) -> None:
    path = tmp_path / "secrets.json"
    path.write_text("not json")
    with pytest.raises(SecretError):
        SecretStore(path).all()
