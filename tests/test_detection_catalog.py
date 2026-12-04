"""El catalogo de reglas debe coincidir con la configuracion del motor."""

import unittest

from backend.app.detection import config
from backend.app.detection.catalog import describe_rules


class DetectionCatalogTests(unittest.TestCase):
    def test_lists_the_six_rules(self):
        types = [rule["type"] for rule in describe_rules()["rules"]]
        self.assertEqual(
            types,
            ["MASS_DELETE", "MASS_UPDATE", "HIGH_FREQUENCY",
             "REPEATED_FAILURES", "UNUSUAL_HOUR", "BEHAVIOR_DEVIATION"],
        )

    def test_uses_configured_thresholds(self):
        rules = {r["type"]: r for r in describe_rules()["rules"]}
        self.assertIn(str(config.HIGH_FREQUENCY_THRESHOLD), rules["HIGH_FREQUENCY"]["levels"][0]["condition"])
        self.assertIn(str(config.FAILURE_THRESHOLD), rules["REPEATED_FAILURES"]["levels"][0]["condition"])

    def test_every_level_has_a_score(self):
        for rule in describe_rules()["rules"]:
            for level in rule["levels"]:
                self.assertTrue(0 < level["score"] <= 100)


if __name__ == "__main__":
    unittest.main()
