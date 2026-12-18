"""Desktop launcher. The server stays on loopback and stops with this terminal."""
import sys

if sys.version_info < (3, 10):
    raise SystemExit("MockPier requires Python 3.10 or newer.")
from mockpier.__main__ import main

if __name__ == "__main__":
    main(["serve", "--open", *sys.argv[1:]])
