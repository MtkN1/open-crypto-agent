import json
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

BINANCE = {"api_key": "k3y", "api_secret": "s3cret"}


def test_save_list_get_delete(tmp_path: Path) -> None:
    store = SecretStore(tmp_path / "config" / "secrets.json")
    assert store.all() == []
    store.set("binance-main", "exchange", BINANCE, venue="binance", note="Trade")
    store.set(
        "okx-main",
        "exchange-passphrase",
        {"api_key": "a", "api_secret": "b", "passphrase": "pass-phrase"},
        venue="okx",
    )
    infos = store.all()
    assert [s.name for s in infos] == ["binance-main", "okx-main"]
    assert infos[0].kind == "exchange"
    assert infos[0].venue == "binance"
    assert infos[0].note == "Trade"
    assert infos[0].fields == ["api_key", "api_secret"]
    got = store.get("okx-main")
    assert got.values == {
        "api_key": "a",
        "api_secret": "b",
        "passphrase": "pass-phrase",
    }
    store.delete("okx-main")
    with pytest.raises(NoSecretError):
        store.get("okx-main")
    with pytest.raises(NoSecretError):
        store.delete("okx-main")


def test_wallet_address_is_optional_and_public(tmp_path: Path) -> None:
    store = SecretStore(tmp_path / "secrets.json")
    store.set("hl", "wallet", {"private_key": "0xabc123", "address": ""})
    assert store.get("hl").values == {"private_key": "0xabc123"}
    store.set("hl", "wallet", {"private_key": "0xabc123", "address": "0xpub"})
    assert store.all()[0].fields == ["private_key", "address"]
    assert store.hidden_values() == ["0xabc123"]


def test_values_are_trimmed_and_checked(tmp_path: Path) -> None:
    store = SecretStore(tmp_path / "secrets.json")
    store.set("b", "exchange", {"api_key": " k ", "api_secret": "s\n"})
    assert store.get("b").values == {"api_key": "k", "api_secret": "s"}
    with pytest.raises(SecretError, match="needs passphrase"):
        store.set("o", "exchange-passphrase", BINANCE)
    with pytest.raises(SecretError, match="no field passphrase"):
        store.set("b", "exchange", {**BINANCE, "passphrase": "x"})
    with pytest.raises(SecretError, match="unknown kind"):
        store.set("b", "other", BINANCE)


def test_file_is_only_for_the_owner(tmp_path: Path) -> None:
    store = SecretStore(tmp_path / "secrets.json")
    store.set("a", "exchange", BINANCE)
    assert stat.S_IMODE(store.path.stat().st_mode) == FILE_MODE


@pytest.mark.parametrize("name", ["", "Upper", "a b", "../x", "-a", "a" * 64])
def test_bad_names(tmp_path: Path, name: str) -> None:
    with pytest.raises(SecretError):
        SecretStore(tmp_path / "secrets.json").set(name, "exchange", BINANCE)


def test_bad_file(tmp_path: Path) -> None:
    path = tmp_path / "secrets.json"
    path.write_text("not json")
    with pytest.raises(SecretError):
        SecretStore(path).all()


def test_a_hand_edited_date_reads_as_zero(tmp_path: Path) -> None:
    path = tmp_path / "secrets.json"
    store = SecretStore(path)
    store.set("a", "exchange", {"api_key": "k", "api_secret": "s"})
    data = json.loads(path.read_text())
    data["a"]["updated_at"] = "yesterday"
    path.write_text(json.dumps(data))
    assert [s.updated_at for s in store.all()] == [0]
