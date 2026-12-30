"""Command line: python -m app.cli <command>"""

import argparse
import getpass
import json
import logging
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def migrate() -> None:
    from alembic import command
    from alembic.config import Config

    command.upgrade(Config(str(ROOT / "alembic.ini")), "head")


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("migrate", help="create or update the database")
    commands.add_parser("worker", help="process documents in a separate process")
    commands.add_parser("seed-demo", help="add a clearly marked demo organization with synthetic documents")
    admin = commands.add_parser("create-admin", help="create an organization and its first administrator")
    admin.add_argument("--organization", required=True)
    admin.add_argument("--email", required=True)
    admin.add_argument("--name", required=True)
    openapi = commands.add_parser("openapi", help="write the API description used by the UI project")
    openapi.add_argument("path", type=Path)
    score = commands.add_parser("evaluate", help="measure accuracy on labelled packages")
    score.add_argument("folder", type=Path, help="one folder per package, each with a labels.json")
    score.add_argument("--example", action="store_true", help="first write a synthetic example package there")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

    if args.command == "migrate":
        migrate()
    elif args.command == "evaluate":
        from evaluation.score import main as evaluate

        sys.exit(evaluate(args.folder, example=args.example))
    elif args.command == "worker":
        import app.agents.supervisor.agent  # noqa: F401
        from app.core.jobs import work_forever

        try:
            work_forever(threading.Event())
        except KeyboardInterrupt:
            logging.info("worker stopped")
    elif args.command == "seed-demo":
        from app.demo.seed import seed

        seed()
    elif args.command == "create-admin":
        password = getpass.getpass("Password (at least 12 characters): ")
        if len(password) < 12 or password != getpass.getpass("Repeat password: "):
            sys.exit("The passwords do not match or are too short.")
        from app.demo.seed import create_organization

        create_organization(args.organization, args.email, args.name, password)
        print("Administrator created. Sign in and turn on two-step verification.")
    elif args.command == "openapi":
        from app.main import app

        args.path.write_text(json.dumps(app.openapi(), indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
