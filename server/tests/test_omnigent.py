import omnigent_client


def test_omnigent_client_import() -> None:
    assert omnigent_client.OmnigentClient.__name__ == "OmnigentClient"
