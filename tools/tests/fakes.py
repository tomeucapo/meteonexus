# -*- coding: utf-8 -*-
"""Fakes y helpers compartidos por los tests.

FakeSerial reproduce el comportamiento del firmware: eco del comando,
lineas de respuesta y prompt ``> `` final.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import meteonexuscl as ws  # noqa: E402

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
    """StationClient con transporte falso inyectado (para tests de ciclo
    de vida y de query() a bajo nivel)."""
    cfg = ws.Config(command_timeout=1.0, **overrides)
    return ws.StationClient(cfg, FakeSerial(responses)), cfg


def make_protocol(responses=RESPONSES, **overrides):
    """StationProtocol sobre un StationClient con transporte falso: es lo
    que consume collect()."""
    client, cfg = make_client(responses, **overrides)
    return ws.StationProtocol(client), cfg
