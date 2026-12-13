#!/usr/bin/env python3
"""Tests del script weatherstation_telegraf.py (sin hardware).

Un FakeSerial reproduce el comportamiento del firmware: eco del comando,
lineas de respuesta y prompt ``> `` final.

Ejecutar:  python3 -m unittest tools/test_weatherstation_telegraf.py
       o:  python3 tools/test_weatherstation_telegraf.py
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import weatherstation_telegraf as ws  # noqa: E402


RESPONSES = {
    "GET LOCAL WIND": ["WIND SPEED=  12.345 km/h"],
    "GET LOCAL RAIN": ["RAIN_COUNT=123", "RAIN_MM=36.90",
                       "RAIN_RATE=0.00 mm/h"],
    "GET LOCAL DS18B20": ["TEMP=  21.300 C"],
    "GET LOCAL BME": ["BME_TEMP=22.50 C", "BME_HUM=48.0 %RH",
                      "BME_PRESS=1013.25 hPa", "DEWPOINT=10.10 C"],
    "GET LOCAL FORECAST": ["PRED: TIEMPO ESTABLE"],
    "GET REMOTE 1 BME": ["EXT1_LINK=OK", "EXT1_AGE=12 s", "EXT1_TEMP=8.30 C",
                         "EXT1_HUM=55.00 %RH", "EXT1_PRESS=1013.00 hPa",
                         "EXT1_BATTERY=3.28 V", "EXT1_SEQ=42", "EXT_BAD=2"],
    "GET REMOTE 2 BME": ["EXT2_LINK=NO"],
}


class FakeSerial:
    def __init__(self, responses):
        self.responses = responses
        self.buffer = bytearray()
        self.written = []

    @property
    def in_waiting(self):
        return len(self.buffer)

    def reset_input_buffer(self):
        self.buffer.clear()

    def write(self, data):
        command = data.decode("ascii").strip()
        self.written.append(command)
        lines = ["> " + command] + self.responses.get(command, ["ERR"])
        self.buffer += ("\r\n".join(lines) + "\r\n> ").encode("ascii")
        return len(data)

    def read(self, size=1):
        out = bytes(self.buffer[:size])
        del self.buffer[:size]
        return out

    def close(self):
        pass


def make_client(responses=RESPONSES, **overrides):
    cfg = ws.Config(command_timeout=1.0, **overrides)
    return ws.StationClient(FakeSerial(responses), cfg), cfg


class CollectTest(unittest.TestCase):
    def test_collect_all_sensors(self):
        client, cfg = make_client(get_forecast=True)
        points = {p.measurement: p for p in ws.collect(client, cfg)}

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
        client, cfg = make_client()
        points = ws.collect(client, cfg)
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
        client, cfg = make_client(responses)
        all_points = ws.collect(client, cfg)
        points = {p.measurement: p for p in all_points}

        self.assertFalse(points["weather"].fields["ds18b20_ok"])
        self.assertNotIn("ds18b20_temp_c", points["weather"].fields)
        self.assertFalse(points["weather_bme"].fields["present"])
        node1 = [p for p in all_points
                 if p.measurement == "weather_remote" and p.tags["node"] == "1"][0]
        self.assertFalse(node1.fields["lora_present"])
        self.assertFalse(node1.fields["link_ok"])

    def test_disabled_sensors_are_not_queried(self):
        client, cfg = make_client(get_bme=False, get_remote=False,
                                   remote_nodes=())
        ws.collect(client, cfg)
        self.assertNotIn("GET LOCAL BME", client.ser.written)
        self.assertFalse(any("REMOTE" in c for c in client.ser.written))


class RenderTest(unittest.TestCase):
    def test_influx_line_protocol(self):
        point = ws.Point("weather", {"station": "base"},
                         {"wind_kmh": 12.345, "rain_count": 123,
                          "ok": True, "note": 'a "b", c=d'})
        (line,) = ws.render_influx([point], timestamp_ns=1700000000000000000)
        self.assertEqual(
            line,
            'weather,station=base note="a \\"b\\", c=d",ok=true,'
            'rain_count=123i,wind_kmh=12.345 1700000000000000000')

    def test_influx_escapes_tags(self):
        point = ws.Point("weather", {"station": "my station,1"}, {"v": 1.0})
        (line,) = ws.render_influx([point])
        self.assertTrue(line.startswith(r"weather,station=my\ station\,1 v=1.0"))

    def test_drop_points_without_fields(self):
        self.assertEqual(ws.render_influx([ws.Point("weather")]), [])

    def test_narrow_schema_one_point_per_metric(self):
        point = ws.Point("weather", {"station": "base"},
                         {"wind_kmh": 12.345, "rain_count": 123})
        lines = ws.render_influx(ws.narrow_points([point]))
        self.assertEqual(lines, [
            "weather,field=rain_count,station=base value=123i",
            "weather,field=wind_kmh,station=base value=12.345",
        ])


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
