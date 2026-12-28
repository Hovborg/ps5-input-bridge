from pathlib import Path
import tempfile
import tomllib
import unittest

from ps5_input_bridge.config import Config, ConfigError, load

ROOT = Path(__file__).resolve().parent.parent


class ConfigTest(unittest.TestCase):
    def read(self, text):
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder, "config.toml")
            file.write_text(text, encoding="utf-8")
            return load(str(file))

    def test_without_a_file_the_defaults_apply(self):
        self.assertEqual(load("/does/not/exist.toml"), Config())

    def test_reads_what_is_there(self):
        c = self.read('idle_off_minutes = 0\nwake_host = "192.0.2.10"\n')
        self.assertEqual((c.idle_off_minutes, c.wake_host, c.max_controllers), (0, "192.0.2.10", 2))

    def test_mistakes_are_named(self):
        for text, word in (("idle = 5", "idle"), ('max_controllers = "2"', "max_controllers"), ("max_controllers = 1.5", "max_controllers"),
                           ("max_controllers = true", "max_controllers"), ("wake_host = 5", "wake_host"), ("idle_off_minutes = -1", "idle_off_minutes"),
                           ("port = ", "config.toml")):
            with self.subTest(text), self.assertRaisesRegex(ConfigError, word):
                self.read(text)

    def test_the_example_matches_the_settings(self):
        lines = [line[2:] for line in (ROOT / "config.example.toml").read_text(encoding="utf-8").splitlines() if line.startswith("# ") and " = " in line and line[2:3].islower()]
        self.assertEqual(set(tomllib.loads("\n".join(lines))), set(Config.__dataclass_fields__))


if __name__ == "__main__":
    unittest.main()
