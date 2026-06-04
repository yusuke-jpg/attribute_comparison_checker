import argparse

from app.cli import main as cli_main
from app.gui import main as gui_main


if __name__ == "__main__":
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--gui", action="store_true")
    args, _ = parser.parse_known_args()
    if args.gui:
        raise SystemExit(gui_main())
    raise SystemExit(cli_main())

