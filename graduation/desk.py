"""Source-checkout compatibility entry point. New installs use python -m cognivm."""

from cognivm.cli import main as launch
from cognivm.desk import DOMAINS, PRIVATE, PUBLIC, Desk
from cognivm.server import make_server

__all__ = ["DOMAINS", "PRIVATE", "PUBLIC", "Desk", "main", "make_server"]


def main(argv=None):
    return launch(argv, default_db="build/personal.sqlite3")


if __name__ == "__main__":
    raise SystemExit(main())
