"""Synthetic controls for the privacy check, including a real temporary index."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from private_data import issues, personal_defaults


def address(a, b):
    return ".".join(map(str, (a, b, 0, 0)))


class Privacy(unittest.TestCase):
    def test_networks(self):
        for a, b in [(10, 0), (10, 255), (172, 16), (172, 31), (192, 168)]:
            self.assertIn("private IPv4", issues("README.md", "http://" + address(a, b) + ":1234"))
        for a, b in [(172, 15), (172, 32), (192, 0), (192, 169), (10, 256)]:
            self.assertFalse(list(issues("example.md", address(a, b))))

    def test_serials(self):
        for value in ["G0" + "X" * 14, "B0" + "0" * 14, 'device_serial: ' + "FAKE-" + "0" * 6,
                      '"dsn": "' + "MOCK" + "9" * 8 + '"']:
            self.assertIn("device serial", issues("tests/fixture.py", value))
        self.assertFalse(list(issues("docs.md", "serial: <serial>")))

    def test_names(self):
        fake = "Fictitious" + "TestSubject"
        for key in ["voice_2_name: ", "full_name=", "my name is ", "person.", "owner: "]:
            self.assertIn("personal name", issues("example.md", key + fake))
        self.assertIn("personal name", issues("tools/broker_test.py", '("voice_1_name", "' + fake + '")'))
        self.assertIn("personal name", issues("settings.yaml", "name: " + fake))
        self.assertFalse(list(issues(".github/workflows/test.yml", "name: Build")))
        self.assertFalse(list(issues("settings.yaml", "voice_1_name: Voice 1")))

    def test_manifest(self):
        field = {"name": "voice_1_name", "default": "Voice 1"}
        self.assertFalse(personal_defaults({"settings": [field]}))
        field["default"] = "FictitiousTestSubject"
        self.assertTrue(personal_defaults({"settings": [field]}))

    def test_git_and_redaction(self):
        script = Path(__file__).with_name("private_data.py").resolve()
        with tempfile.TemporaryDirectory() as root:
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            file = Path(root, "example.md")
            value = address(10, 0)
            file.write_text("test\n" + value + "\n")
            cmd = [sys.executable, script]
            subprocess.run(cmd, cwd=root, capture_output=True, check=True)
            subprocess.run(["git", "add", "example.md"], cwd=root, check=True)
            result = subprocess.run(cmd, cwd=root, capture_output=True, text=True)
            self.assertEqual(result.returncode, 1)
            self.assertIn(":2: possible private IPv4", result.stdout)
            self.assertNotIn(value, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
