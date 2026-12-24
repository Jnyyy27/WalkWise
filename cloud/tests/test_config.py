import tempfile
import unittest
from pathlib import Path

from app.config import CLOUD_DIR, load_settings

NO_FILE = Path("does-not-exist.env")


class ConfigTest(unittest.TestCase):
    def test_environment_wins_over_file(self):
        with tempfile.TemporaryDirectory() as folder:
            env_file = Path(folder) / ".env"
            env_file.write_text('# comment\nCLOUD_MQTT_USER="dashboard"\n'
                                "CLOUD_MQTT_PASS=a=b#c\nCLOUD_MQTT_HOST=from-file\n")
            s = load_settings({"CLOUD_MQTT_HOST": "from-env"}, env_file)
        self.assertEqual((s.mqtt_host, s.mqtt_user, s.mqtt_pass),
                         ("from-env", "dashboard", "a=b#c"))

    def test_password_is_not_printed(self):
        s = load_settings({"CLOUD_MQTT_PASS": "secret123"}, NO_FILE)
        self.assertNotIn("secret123", repr(s))

    def test_relative_database_path_starts_in_cloud_folder(self):
        s = load_settings({"CLOUD_DB_PATH": "data/x.db"}, NO_FILE)
        self.assertEqual(s.db_path, CLOUD_DIR / "data" / "x.db")

    def test_bad_values_are_reported(self):
        for env in ({"CLOUD_MQTT_PORT": "abc"}, {"CLOUD_RETENTION_DAYS": "0"},
                    {"CLOUD_LOG_LEVEL": "LOUD"}):
            with self.subTest(env), self.assertRaises(ValueError):
                load_settings(env, NO_FILE)

    def test_example_file_is_valid_and_has_no_password(self):
        s = load_settings({}, CLOUD_DIR / ".env.example")
        self.assertEqual((s.mqtt_user, s.mqtt_pass), ("dashboard", ""))
