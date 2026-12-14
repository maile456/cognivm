"""Exercise startup, profile selection and cleanup without using a real user profile."""

import socket
import sqlite3
from pathlib import Path
from unittest.mock import Mock

import pytest

from cognivm import cli
from cognivm.ledger import ImmutableColdLedger
from graduation import desk as legacy


@pytest.fixture(autouse=True)
def sandbox(tmp_path, monkeypatch):
    home = tmp_path / "临时 用户"
    home.mkdir()
    monkeypatch.chdir(tmp_path)
    for var in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(var, str(home))
    assert Path("~").expanduser() == home
    monkeypatch.setattr(
        cli.webbrowser, "open", Mock(side_effect=AssertionError("unexpected --open"))
    )

    # Real SQLite and loopback sockets; simulate Ctrl+C instead of blocking.
    def stop(server):
        raise KeyboardInterrupt

    monkeypatch.setattr("http.server.HTTPServer.serve_forever", stop)
    return home / ".cognivm/desk/personal.sqlite3"


def rejected(args, capsys):
    with pytest.raises(SystemExit) as exc:
        cli.main(args)
    assert exc.value.code == 2
    out, err = capsys.readouterr()
    assert not out and "Traceback" not in err
    return err


def test_default_profile_and_explicit_file_paths(sandbox, tmp_path, capsys):
    assert cli.main(["--port", "0"]) == 0
    assert sandbox.is_file()
    assert str(sandbox.resolve()) in capsys.readouterr().err
    assert not (tmp_path / "build").exists()
    other = "子 目录/another.sqlite3"
    assert cli.main(["--port", "0", "--db", other]) == 0
    assert (tmp_path / other).is_file()


def test_checkout_keeps_existing_db_but_installed_cli_requires_a_choice(
    sandbox, capsys
):
    old = Path("build/personal.sqlite3")
    assert legacy.main(["--port", "0"]) == 0
    assert old.is_file()
    capsys.readouterr()
    before = old.read_bytes()
    error = rejected(["--port", "0"], capsys)
    assert "--db build/personal.sqlite3" in error and "--demo" in error
    assert cli.main(["--demo"]) == 0
    assert old.read_bytes() == before and not sandbox.parent.exists()
    assert cli.main(["--db", str(old), "--port", "0"]) == 0
    assert str(old.resolve()) in capsys.readouterr().err


@pytest.mark.parametrize(
    "args",
    [
        ["--port", "-1"],
        ["--port", "65536"],
        ["--port", "nan"],
        ["--model-url", "https://example.invalid/v1"],
        ["--db", "   "],
        ["--db", "."],
        ["--db", "empty", "--demo"],
    ],
)
def test_invalid_parameters_do_not_open_the_workspace(args, capsys, monkeypatch):
    monkeypatch.setattr(
        cli, "Desk", Mock(side_effect=AssertionError("opened database"))
    )
    assert "error:" in rejected(args, capsys)


def test_unresolvable_home_offers_explicit_path_or_demo(capsys, monkeypatch):
    def missing_home(path):
        raise RuntimeError("home not available")

    monkeypatch.setattr(Path, "expanduser", missing_home)
    error = rejected([], capsys)
    assert "--db" in error and "--demo" in error
    assert cli.main(["--demo"]) == 0


def test_bad_database_reports_startup_error_and_preserves_input(capsys, monkeypatch):
    connections = []
    connect = sqlite3.connect

    def track(*args, **kwargs):
        connection = connect(*args, **kwargs)
        connections.append(connection)
        return connection

    monkeypatch.setattr(sqlite3, "connect", track)
    path = Path("invalid.sqlite3")
    path.write_bytes(b"not a SQLite database")
    assert "Cannot start workspace" in rejected(["--db", str(path)], capsys)
    assert path.read_bytes() == b"not a SQLite database"
    # connect() itself succeeds; the first PRAGMA discovers the invalid header.
    # Holding the handle here rules out accidental cleanup by garbage collection.
    (connection,) = connections
    with pytest.raises(sqlite3.ProgrammingError):
        connection.execute("SELECT 1")


def test_restart_failure_closes_ledger_before_returning_error(monkeypatch, capsys):
    ledgers = []

    def fail_replay(ledger):
        ledgers.append(ledger)
        raise sqlite3.DatabaseError("replay failed")

    monkeypatch.setattr(ImmutableColdLedger, "replay_entries", fail_replay)
    assert "replay failed" in rejected(["--db", "replay.sqlite3"], capsys)
    (ledger,) = ledgers
    with pytest.raises(sqlite3.ProgrammingError):
        ledger.count()


@pytest.mark.parametrize(
    "outcome", [False, OSError("unavailable"), cli.webbrowser.Error("no browser")]
)
def test_demo_fallback_prints_url_and_interrupt_closes_both_resources(
    outcome,
    monkeypatch,
    capsys,
    tmp_path,
):
    opened = cli.webbrowser.open
    opened.side_effect = [outcome]
    factory = cli.make_server
    resources = []

    def capture(desk, port):
        assert port == 0
        assert desk.storage == "temporary" and not desk.cards()
        server = factory(desk, port)
        resources.append((desk, server))
        return server

    monkeypatch.setattr(cli, "make_server", capture)
    assert cli.main(["--demo", "--open"]) == 0
    [(desk, server)] = resources
    out, err = capsys.readouterr()
    url = f"http://127.0.0.1:{server.server_port}/"
    assert server.server_port > 0 and out.splitlines() == [url]
    opened.assert_called_once_with(url)
    assert "discarded on exit" in err and "manually" in err
    assert server.fileno() == -1
    with pytest.raises(sqlite3.ProgrammingError):
        desk.vm.ledger.count()
    assert not list(tmp_path.rglob("*.sqlite3"))


def test_busy_port_reports_recovery_and_closes_workspace(monkeypatch, capsys):
    desk = cli.Desk()
    monkeypatch.setattr(cli, "Desk", lambda *args: desk)
    with socket.socket() as listener:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        port = str(listener.getsockname()[1])
        error = rejected(["--demo", "--port", port], capsys)
        assert port in error and "--port 0" in error
    with pytest.raises(sqlite3.ProgrammingError):
        desk.vm.ledger.count()
