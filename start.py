"""Build and open the local demo with no background scheduler or agent dispatch."""
import argparse
import sys
from pathlib import Path

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-open", action="store_true", help="Print a private link instead of opening a browser")
    parser.add_argument("--port", type=int, default=0, help="Local port (default: choose a free one)")
    args = parser.parse_args()
    if sys.version_info < (3, 11):
        parser.error("Progrello needs Python 3.11 or newer.")
    if not 0 <= args.port <= 65535:
        parser.error("Choose a port between 0 and 65535.")
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
    try:
        ZoneInfo("Europe/London")
    except ZoneInfoNotFoundError:
        parser.error("Install your operating system's time zone data (tzdata), then try again.")
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import demo
    demo.main()
    import pi_server
    options = ["--no-scheduler", "--port", str(args.port)]
    if args.no_open:
        options.append("--no-open")
    try:
        pi_server.main(options)
    except OSError as exc:
        parser.error(f"Could not start the local server ({exc}). Try again without --port.")

if __name__ == "__main__":
    main()
