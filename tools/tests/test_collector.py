# -*- coding: utf-8 -*-
"""Tests de collect() (weatherstation.collector): construccion de
puntos a partir de StationProtocol."""

import unittest

try:
    from .fakes import RESPONSES, make_protocol, ws
except ImportError:
    from fakes import RESPONSES, make_protocol, ws


class CollectTest(unittest.TestCase):
    def test_collect_all_sensors(self):
        protocol, cfg = make_protocol(get_forecast=True)
        points = {p.measurement: p for p in ws.collect(protocol, cfg)}

        local = points["weather"]
        self.assertEqual(local.tags, {"station": "base"})
        self.assertAlmostEqual(local.fields["wind_kmh"], 12.345)
        self.assertEqual(local.fields["rain_count"], 123)
        self.assertAlmostEqual(local.fields["rain_mm"], 36.90)
        self.assertTrue(local.fields["ds18b20_ok"])
        self.assertAlmostEqual(local.fields["ds18b20_temp_c"], 21.3)
        self.assertEqual(local.fields["forecast"], "PRED: TIEMPO ESTABLE")

        bme = points["weather_bme"]
        self.assertEqual(bme.tags["location"], "indoor")
        self.assertAlmostEqual(bme.fields["pressure_hpa"], 1013.25)
        self.assertAlmostEqual(bme.fields["dewpoint_c"], 10.10)

        # (points es un dict por medida: los remotos se cuentan aparte abajo)

    def test_remote_fields_and_types(self):
        protocol, cfg = make_protocol()
        points = ws.collect(protocol, cfg)
        remote = [p for p in points if p.measurement == "weather_remote"]
        node1 = [p for p in remote if p.tags["node"] == "1"][0]
        node2 = [p for p in remote if p.tags["node"] == "2"][0]

        self.assertTrue(node1.fields["link_ok"])
        self.assertEqual(node1.fields["age_s"], 12)
        self.assertAlmostEqual(node1.fields["temp_c"], 8.3)
        self.assertAlmostEqual(node1.fields["battery_v"], 3.28)
        self.assertEqual(node1.fields["bad_frames"], 2)
        self.assertFalse(node2.fields["link_ok"])
        self.assertNotIn("temp_c", node2.fields)

    def test_sensor_errors_do_not_drop_point(self):
        responses = dict(RESPONSES)
        responses["GET LOCAL DS18B20"] = ["TEMP_ERR"]
        responses["GET LOCAL BME"] = ["BME280_NOT_FOUND"]
        responses["GET REMOTE 1 BME"] = ["LORA_NOT_FOUND"]
        protocol, cfg = make_protocol(responses)
        all_points = ws.collect(protocol, cfg)
        points = {p.measurement: p for p in all_points}

        self.assertFalse(points["weather"].fields["ds18b20_ok"])
        self.assertNotIn("ds18b20_temp_c", points["weather"].fields)
        self.assertFalse(points["weather_bme"].fields["present"])
        node1 = [p for p in all_points
                 if p.measurement == "weather_remote" and p.tags["node"] == "1"][0]
        self.assertFalse(node1.fields["lora_present"])
        self.assertFalse(node1.fields["link_ok"])

    def test_disabled_sensors_are_not_queried(self):
        protocol, cfg = make_protocol(get_bme=False, get_remote=False,
                                      remote_nodes=())
        ws.collect(protocol, cfg)
        self.assertNotIn("GET LOCAL BME", protocol.client.ser.written)
        self.assertFalse(any("REMOTE" in c for c in protocol.client.ser.written))


if __name__ == "__main__":
    unittest.main()
