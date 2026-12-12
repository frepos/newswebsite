"""Local account provisioning and optional oneI data migration."""
import argparse
import sqlite3
from contextlib import closing
from getpass import getpass
from pathlib import Path
from shutil import copytree
from tempfile import TemporaryDirectory

from newsreader.identity import Identity
from newsreader.main import data_path


def existing_db(path):
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)


def import_onei(source, destination):
    source, destination = source.resolve(), destination.resolve()
    if source == destination or source in destination.parents or destination in source.parents:
        raise ValueError("Choose a new destination outside the oneI data directory.")
    if destination.exists():
        raise FileExistsError(f"Destination already exists: {destination}")

    source_reports = source / "newsreader" / "reports.sqlite"
    source_archive = source_reports.with_name("reports.archive")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent, prefix=".irannews-import-") as temporary:
        stage = Path(temporary) / "data"
        reports = stage / "newsreader"
        reports.mkdir(parents=True)
        identity = Identity(stage / "identity.sqlite")
        with closing(existing_db(source / "shell.sqlite")) as old, identity.connect() as new:
            accounts = old.execute("""
                SELECT id, username, name, salt, hash, is_admin FROM user
                WHERE active AND (is_admin OR EXISTS (
                    SELECT 1 FROM app_access WHERE user_id=user.id AND app_id='newsreader'
                ))
            """).fetchall()
            if not any(account[-1] for account in accounts):
                raise ValueError("The snapshot needs an active administrator.")
            new.executemany("INSERT INTO user(id, username, name, salt, hash, is_admin) VALUES (?, ?, ?, ?, ?, ?)", accounts)
            sequence = old.execute("SELECT seq FROM sqlite_sequence WHERE name='user'").fetchone()
            if sequence:
                new.execute("UPDATE sqlite_sequence SET seq=MAX(seq, ?) WHERE name='user'", sequence)
        with closing(existing_db(source_reports)) as old, closing(sqlite3.connect(reports / source_reports.name)) as new:
            old.backup(new)
        if source_archive.exists():
            if source_archive.is_symlink() or any(path.is_symlink() for path in source_archive.rglob("*")):
                raise ValueError("The source report archive contains a symbolic link.")
            copytree(source_archive, reports / source_archive.name)
        # The destination is intentionally new. No existing standalone store is merged or replaced.
        if destination.exists():
            raise FileExistsError(f"Destination already exists: {destination}")
        stage.rename(destination)
    return len(accounts)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=data_path(), help="Iran News data directory")
    commands = parser.add_subparsers(dest="command", required=True)
    add = commands.add_parser("add-user", help="Create a standalone account")
    add.add_argument("username")
    add.add_argument("--name")
    add.add_argument("--admin", action="store_true")
    migrate = commands.add_parser("import-onei", help="Import from a stopped oneI data directory or its backup")
    migrate.add_argument("source", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "import-onei":
            count = import_onei(args.source, args.data)
            print(f"Imported reports, archive, and {count} eligible accounts into {args.data}.")
            return
        password = getpass("New password: ")
        if password != getpass("Confirm password: "):
            raise ValueError("Passwords do not match.")
        args.data.mkdir(parents=True, exist_ok=True)
        identity = Identity(args.data / "identity.sqlite")
        with identity.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            if not args.admin and not connection.execute("SELECT 1 FROM user WHERE is_admin LIMIT 1").fetchone():
                raise ValueError("Create an administrator with --admin before adding other accounts.")
            identity.insert_user(connection, args.username, password, args.name or args.username, args.admin)
        print(f"Created account {args.username}.")
    except (OSError, ValueError, sqlite3.Error) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
