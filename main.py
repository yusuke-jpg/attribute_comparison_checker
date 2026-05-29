import argparse

from attribute_comparison_checker.cli import main as cli_main
from attribute_comparison_checker.gui import main as gui_main


if __name__ == "__main__":
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--gui", action="store_true")
    args, _ = parser.parse_known_args()
    if args.gui:
        raise SystemExit(gui_main())
    raise SystemExit(cli_main())
