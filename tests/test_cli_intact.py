import subprocess
import unittest

from tests.helpers import ROOT


class CliIntactTests(unittest.TestCase):
    def test_help_still_works(self):
        env = dict(**{k: v for k, v in __import__("os").environ.items()})
        env["ANI_CLI_PLAYER"] = "debug"
        proc = subprocess.run(
            ["sh", str(ROOT / "ani-cli"), "-h"],
            text=True,
            capture_output=True,
            timeout=10,
            env=env,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("--site", proc.stdout)
        self.assertIn("franime", proc.stdout)

    def test_version_still_works(self):
        env = dict(**{k: v for k, v in __import__("os").environ.items()})
        env["ANI_CLI_PLAYER"] = "debug"
        proc = subprocess.run(
            ["sh", str(ROOT / "ani-cli"), "-V"],
            text=True,
            capture_output=True,
            timeout=10,
            env=env,
        )
        self.assertEqual(proc.returncode, 0)
        self.assertTrue(proc.stdout.strip())


if __name__ == "__main__":
    unittest.main()
