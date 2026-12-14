"""Check a non-editable installation from a clean venv: python -I scripts/smoke_wheel.py."""

import subprocess
import sys
from contextlib import closing
from http.client import HTTPConnection
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

import cognivm
from cognivm.desk import PUBLIC, Desk


def check_server(cwd):
    # Run the actual CLI in a clean working directory and bound the startup wait.
    process = subprocess.Popen(
        [sys.executable, "-I", "-m", "cognivm", "--demo"],
        cwd=cwd,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        text=True,
    )
    output = []

    def read_url():
        output.append(process.stdout.readline().strip())

    try:
        reader = Thread(target=read_url, daemon=True)
        reader.start()
        reader.join(timeout=15)
        if not output or not output[0].startswith("http://127.0.0.1:"):
            raise RuntimeError(f"No startup URL from installed CLI: {process.poll()}")
        host = output[0].removeprefix("http://").rstrip("/")
        with closing(HTTPConnection(host, timeout=5)) as client:
            client.request("GET", "/")
            response = client.getresponse()
            html = response.read().decode("utf-8")
            assert response.status == 200 and 'id="search"' in html
            assert "__NONCE__" not in html and "__INITIAL_CONTEXT__" not in html
    finally:
        process.terminate()
        process.wait(timeout=5)
        process.stdout.close()
    assert not list(cwd.iterdir()), "Demo unexpectedly wrote to its working directory"


def check_replay(db):
    with closing(Desk(db)) as desk:
        draft = desk.dispatch({"op": "inspect", "text": "请保密，饮料少糖"})
        card = desk.dispatch({"op": "consent", "nonce": draft["nonce"]})["cards"][0]
        desk.dispatch({"op": "grant", "id": card["id"], "preview": card["hint"]})
    with closing(Desk(db)) as desk:
        desk.dispatch({"op": "switch", "context": PUBLIC})
        assert desk.recall("下午喝什么？", "food") == ["优先提供少糖或无糖选项。"]


if __name__ == "__main__":
    if not __debug__ or not sys.flags.isolated:
        raise SystemExit("Use python -I scripts/smoke_wheel.py without -O")
    package = Path(cognivm.__file__).resolve().parent
    assert package != Path(__file__).resolve().parents[1] / "cognivm", (
        "Editable checkout"
    )
    assert version("cognivm") == cognivm.__version__
    with TemporaryDirectory() as folder:
        check_server(Path(folder))
        check_replay(Path(folder) / "test.sqlite3")
    print(
        f"Installed CogniVM {cognivm.__version__}: CLI, HTML, SQLite restart and grant OK"
    )
