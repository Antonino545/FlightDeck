import glob
import os
import unittest
import tests
from core.services.database_service import DEFAULT_DB_PATH


class TestUserDataIsolation(unittest.TestCase):
    def test_database_lives_in_throwaway_home(self):
        self.assertTrue(DEFAULT_DB_PATH.startswith(tests.TEST_HOME))

    def test_every_test_module_imports_the_isolation_package(self):
        for path in glob.glob(os.path.join(os.path.dirname(__file__), "test_*.py")):
            with open(path, encoding="utf-8") as f:
                self.assertIn("\nimport tests", "\n" + f.read(), os.path.basename(path))


if __name__ == "__main__":
    unittest.main()
