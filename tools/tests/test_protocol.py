# -*- coding: utf-8 -*-
"""Tests de StationProtocol (weatherstation.protocol): una consulta ya
parseada por metodo, sin tocar el cliente de bajo nivel desde fuera."""

import unittest

try:
    from .fakes import make_protocol
except ImportError:
    from fakes import make_protocol


class ProtocolTest(unittest.TestCase):
    def test_high_level_queries(self):
        protocol, _ = make_protocol(get_forecast=True)
        self.assertAlmostEqual(protocol.get_wind(), 12.345)
        rain = protocol.get_rain()
        self.assertEqual(rain["rain_count"], 123)
        ok, temp = protocol.get_ds18b20()
        self.assertTrue(ok)
        self.assertAlmostEqual(temp, 21.3)
        self.assertAlmostEqual(protocol.get_bme()["pressure_hpa"], 1013.25)
        self.assertEqual(protocol.get_forecast(), "PRED: TIEMPO ESTABLE")
        self.assertTrue(protocol.get_remote(1)["link_ok"])
        self.assertFalse(protocol.get_remote(2)["link_ok"])


if __name__ == "__main__":
    unittest.main()
