"""Run from the project root with python -B -m tests.offline."""

import os
import sys
import unittest
from unittest.mock import patch

from src.utils import search


def cases(suite):
    for case in suite:
        if isinstance(case, unittest.TestSuite):
            yield from cases(case)
        else:
            yield case.id()


def main():
    os.environ["HF_HUB_OFFLINE"] = "1"
    suite = unittest.defaultTestLoader.discover("tests")
    if not any(name.endswith(".test_offline_dialogues") for name in cases(suite)):
        sys.exit("Missing offline dialogue tests. Check the tests directory and fixtures.")
    runner = unittest.TextTestRunner(verbosity=2)
    if os.getenv("MOKA_TEST_MINILM") == "1":
        result = runner.run(suite)
    else:
        with patch.object(search, "index", return_value=None):
            result = runner.run(suite)
    sys.exit(not result.wasSuccessful())


if __name__ == "__main__":
    main()
