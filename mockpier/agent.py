"""Absolute entry point for stdio hosts that launch outside the repository."""
from pathlib import Path
import sys


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from mockpier.__main__ import main
    main(["mcp", *sys.argv[1:]])
