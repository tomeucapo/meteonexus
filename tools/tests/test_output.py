# -*- coding: utf-8 -*-
"""Tests de salida (weatherstation.output): Line Protocol, escapes y
esquema narrow."""

import unittest

try:
    from .fakes import ws
except ImportError:
    from fakes import ws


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


if __name__ == "__main__":
    unittest.main()
