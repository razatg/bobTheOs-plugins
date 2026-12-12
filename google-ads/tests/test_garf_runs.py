"""The data pull: every fetch runs garf's command line from the plugin's own environment (tools/platform/core.py,
garf_command). Its libraries must load together, or every fetch fails before it reaches Google."""

import subprocess
import sys
import unittest


class GarfLoadsTests(unittest.TestCase):
    def test_garfs_command_line_loads_with_the_locked_libraries(self):
        # In a fresh process, as a fetch starts it: an import error here (e.g. OpenTelemetry) breaks every pull.
        loaded = subprocess.run([sys.executable, "-c", "from garf.executors.entrypoints.cli import main"],
                                capture_output=True, text=True)
        self.assertEqual(loaded.returncode, 0, loaded.stderr[-2000:])


if __name__ == "__main__":
    unittest.main()
