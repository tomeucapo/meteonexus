# -*- coding: utf-8 -*-
"""Tests de Config / load_config (weatherstation.config)."""

import unittest

try:
    from .fakes import ws
except ImportError:
    from fakes import ws


class ConfigTest(unittest.TestCase):
    def test_defaults(self):
        cfg = ws.load_config(None)
        self.assertEqual(cfg.port, "/dev/ttyUSB0")
        self.assertEqual(cfg.remote_nodes, (1, 2))

    def test_cli_overrides_env_and_ini(self):
        cfg = ws.load_config(None, {"port": "/dev/ttyUSB9", "interval": 5})
        self.assertEqual(cfg.port, "/dev/ttyUSB9")
        self.assertEqual(cfg.interval, 5.0)


if __name__ == "__main__":
    unittest.main()
