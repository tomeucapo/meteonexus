# -*- coding: utf-8 -*-
"""Protocolo de aplicacion de la estacion (clase StationProtocol).

Envuelve a un StationClient (transporte) y expone consultas de alto
nivel ya parseadas: get_wind(), get_rain(), get_ds18b20(), get_bme(),
get_forecast() y get_remote(n). Cada metodo envia su comando GET ...
por el cliente y parsea la respuesta; el collector solo llama a estos
metodos, sin conocer ni los comandos ni el formato de las lineas.

StationClient no sabe nada de este protocolo: solo abre el puerto,
envia una linea y devuelve las lineas de respuesta.
"""

import re

_NUM = r"(-?\d+(?:\.\d+)?)"


class StationProtocol:
    def __init__(self, client):
        self.client = client

    def close(self):
        """Cierra el puerto (delegado en el cliente)."""
        self.client.close()

    # -- Consultas de alto nivel (comando + parseo) ---------------------------

    def get_wind(self):
        """Velocidad del viento en km/h, o None si no hay dato."""
        return self._parse_wind(self.client.query("GET LOCAL WIND"))

    def get_rain(self):
        """{rain_count, rain_mm, rain_rate_mm_h} presentes en la respuesta."""
        return self._parse_rain(self.client.query("GET LOCAL RAIN"))

    def get_ds18b20(self):
        """(ok, temperatura_C|None) del sensor exterior."""
        return self._parse_ds18b20(self.client.query("GET LOCAL DS18B20"))

    def get_bme(self):
        """Campos del BME280 interior, o None si no esta presente."""
        return self._parse_bme(self.client.query("GET LOCAL BME"))

    def get_forecast(self):
        """Texto de prediccion ('PRED: ...') o None."""
        return self._parse_forecast(self.client.query("GET LOCAL FORECAST"))

    def get_remote(self, node):
        """Campos del nodo remoto LoRa `node` (link_ok siempre presente
        si el radio responde); {} si no hubo respuesta utilizable."""
        return self._parse_remote(
            self.client.query("GET REMOTE {} BME".format(node)), node)

    # -- Parseo de respuestas (detalles privados del protocolo) -------------- 

    @staticmethod
    def _find(lines, pattern):
        rx = re.compile(pattern)
        for line in lines:
            m = rx.search(line)
            if m:
                return m
        return None

    @classmethod
    def _parse_wind(cls, lines):
        m = cls._find(lines, r"(?:WIND SPEED|ANEMO)=\s*" + _NUM)
        return float(m.group(1)) if m else None

    @classmethod
    def _parse_rain(cls, lines):
        out = {}
        m = cls._find(lines, r"RAIN_COUNT=\s*(\d+)")
        if m:
            out["rain_count"] = int(m.group(1))
        m = cls._find(lines, r"RAIN_MM=\s*" + _NUM)
        if m:
            out["rain_mm"] = float(m.group(1))
        m = cls._find(lines, r"RAIN_RATE=\s*" + _NUM)
        if m:
            out["rain_rate_mm_h"] = float(m.group(1))
        return out

    @classmethod
    def _parse_ds18b20(cls, lines):
        """Devuelve (ok, temperatura|None)."""
        if any("TEMP_ERR" in line for line in lines):
            return False, None
        m = cls._find(lines, r"(?<![A-Z_])TEMP=\s*" + _NUM)
        return (True, float(m.group(1))) if m else (False, None)

    @classmethod
    def _parse_bme(cls, lines):
        if any("BME280_NOT_FOUND" in line for line in lines):
            return None
        out = {}
        for key, name in (("temp_c", "BME_TEMP"), ("humidity_pct", "BME_HUM"),
                          ("pressure_hpa", "BME_PRESS"),
                          ("dewpoint_c", "DEWPOINT")):
            m = cls._find(lines, name + r"=\s*" + _NUM)
            if m:
                out[key] = float(m.group(1))
        return out

    @classmethod
    def _parse_forecast(cls, lines):
        m = cls._find(lines, r"(PRED:.*)$")
        return m.group(1).strip() if m else None

    @classmethod
    def _parse_remote(cls, lines, node):
        """Extrae EXT<node>_*; admite tambien el alias sin numero (nodo 1)."""
        prefix = "EXT{}".format(node)
        plain = "EXT" if node == 1 else None
        out = {}

        if any("LORA_NOT_FOUND" in line for line in lines):
            out["lora_present"] = False
            out["link_ok"] = False
            return out

        def grab(suffix, pattern):
            for head in [prefix] + ([plain] if plain else []):
                m = cls._find(lines, r"{}={}".format(head + suffix, pattern))
                if m:
                    return m
            return None

        m = grab("_LINK", r"(OK|NO)")
        if not m:
            return out
        out["link_ok"] = m.group(1) == "OK"
        if not out["link_ok"]:
            return out

        m = grab("_AGE", r"(\d+)")
        if m:
            out["age_s"] = int(m.group(1))
        for field_name, suffix in (("temp_c", "_TEMP"),
                                   ("humidity_pct", "_HUM"),
                                   ("pressure_hpa", "_PRESS"),
                                   ("dewpoint_c", "_DEWPOINT"),
                                   ("battery_v", "_BATTERY")):
            m = grab(suffix, _NUM)
            if m:
                out[field_name] = float(m.group(1))
        m = grab("_SEQ", r"(\d+)")
        if m:
            out["seq"] = int(m.group(1))
        m = cls._find(lines, r"EXT_BAD=\s*(\d+)")
        if m:
            out["bad_frames"] = int(m.group(1))
        return out
