"""Explicitly remove participant attempts while preserving audio and model outputs."""

import argparse

from .storage import store


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--confirm", action="store_true", required=True,
                        help="confirm removal of every session and participant rating")
    parser.parse_args()
    removed = store.purge_participants()
    print(f"Removed {removed} session/participant records from {store.data}")


if __name__ == "__main__":
    main()
