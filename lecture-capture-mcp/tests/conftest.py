import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def pytest_configure(config):
    config.addinivalue_line("markers", "req(*ids): requirement IDs from req.md verified by this test")
    config.addinivalue_line("markers", "live: needs real Windows audio output and Whisper (plays sound)")
