"""Unit test package for FlightDeck.

Every test module must `import tests` before importing `core` or `ui`: paths under
~/.flightdeck are resolved at import time, so HOME is redirected to a throwaway directory here.
"""
import atexit
import os
import shutil
import tempfile

TEST_HOME = tempfile.mkdtemp(prefix="flightdeck-tests-")
os.environ["HOME"] = TEST_HOME
os.environ["USERPROFILE"] = TEST_HOME
atexit.register(shutil.rmtree, TEST_HOME, ignore_errors=True)
