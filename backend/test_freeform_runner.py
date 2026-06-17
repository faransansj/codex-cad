import unittest

from freeform_runner import FreeformSafetyError, validate_freeform_code


class FreeformSafetyTests(unittest.TestCase):
    def test_rejects_forbidden_import(self):
        with self.assertRaises(FreeformSafetyError):
            validate_freeform_code("import os\nresult = None")

    def test_rejects_file_io(self):
        with self.assertRaises(FreeformSafetyError):
            validate_freeform_code("from build123d import *\nopen('x', 'w')\nresult = Box(1, 1, 1)")

    def test_rejects_missing_result(self):
        with self.assertRaises(FreeformSafetyError):
            validate_freeform_code("from build123d import *\nbox = Box(1, 1, 1)")

    def test_rejects_builtin_file_io_bypass(self):
        with self.assertRaises(FreeformSafetyError):
            validate_freeform_code(
                "from build123d import *\ngetattr(__builtins__, 'open')('x', 'w')\nresult = Box(1, 1, 1)"
            )

    def test_rejects_network_and_subprocess_imports(self):
        for code in [
            "import subprocess\nfrom build123d import Box\nresult = Box(1, 1, 1)",
            "import urllib.request\nfrom build123d import Box\nresult = Box(1, 1, 1)",
            "from pathlib import Path\nfrom build123d import Box\nresult = Box(1, 1, 1)",
        ]:
            with self.assertRaises(FreeformSafetyError):
                validate_freeform_code(code)

    def test_accepts_constrained_build123d(self):
        validate_freeform_code("from build123d import Box\nimport math\nresult = Box(1, 2, math.sqrt(9))")


if __name__ == "__main__":
    unittest.main()
