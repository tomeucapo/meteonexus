# -*- coding: utf-8 -*-
"""Configuracion del colector: clase Config y carga INI/entorno/CLI.

Precedencia: valores por defecto < fichero INI < variables de entorno
WEATHERSTATION_* < argumentos de linea de comandos.
"""

import configparser
import os
import re
from dataclasses import dataclass


@dataclass
class Config:
    # Puerto serie de la estacion base.
    port: str = "/dev/ttyUSB0"
    baudrate: int = 9600
    # Timeout (s) para esperar la respuesta completa a un comando.
    command_timeout: float = 2.0
    # Modo: "once" (una lectura y salir) o "loop" (residente).
    mode: str = "once"
    interval: float = 60.0
    # Etiqueta "station" y prefijo de nombre de medida.
    station: str = "base"
    measurement_prefix: str = "weather"
    # Nodos remotos LoRa a consultar (el firmware solo acepta 1 y 2).
    remote_nodes: tuple = (1, 2)
    # Sensores/comandos a consultar.
    get_wind: bool = True
    get_rain: bool = True
    get_ds18b20: bool = True
    get_bme: bool = True
    get_remote: bool = True
    get_forecast: bool = False
    # Salida: "influx" (Line Protocol) o "json" (NDJSON, depuracion).
    output_format: str = "influx"
    # Esquema: "wide" (varios campos por punto, el habitual en InfluxDB:
    # en Grafana/Flux se consulta un _field cada vez) o "narrow" (un punto
    # por metrica, con tags field=<nombre> y campo value: todas las metricas
    # aparecen como series en una sola consulta de Grafana).
    schema: str = "wide"
    # Incluir timestamp en ns (epoch) en cada punto; si es False Telegraf
    # usa la hora de recepcion.
    include_timestamp: bool = True
    # Volcar trazas crudas a stderr.
    debug: bool = False


# Valores por defecto del fichero INI: seccion -> clave -> (atributo, tipo).
_INI_SPEC = {
    "serial": {
        "port": ("port", str),
        "baudrate": ("baudrate", int),
        "command_timeout": ("command_timeout", float),
    },
    "polling": {
        "mode": ("mode", str),
        "interval": ("interval", float),
    },
    "station": {
        "name": ("station", str),
        "measurement_prefix": ("measurement_prefix", str),
        "remote_nodes": ("remote_nodes", "nodes"),
    },
    "sensors": {
        "wind": ("get_wind", bool),
        "rain": ("get_rain", bool),
        "ds18b20": ("get_ds18b20", bool),
        "bme": ("get_bme", bool),
        "remote": ("get_remote", bool),
        "forecast": ("get_forecast", bool),
    },
    "output": {
        "format": ("output_format", str),
        "schema": ("schema", str),
        "include_timestamp": ("include_timestamp", bool),
        "debug": ("debug", bool),
    },
}

# Variables de entorno equivalentes: WEATHERSTATION_<SECCION>_<CLAVE>.
_ENV_SPEC = {
    env_key: (section, key, spec)
    for section, keys in _INI_SPEC.items()
    for key, spec in keys.items()
    for env_key in ["WEATHERSTATION_{}_{}".format(section, key).upper()]
}


def _coerce(value, kind):
    if kind is str:
        return str(value)
    if kind is int:
        return int(value)
    if kind is float:
        return float(value)
    if kind is bool:
        if isinstance(value, bool):
            return value
        return str(value).strip().lower() in ("1", "true", "yes", "on")
    if kind == "nodes":
        if isinstance(value, (list, tuple)):
            items = value
        else:
            items = [p for p in re.split(r"[,\s]+", str(value).strip()) if p]
        nodes = []
        for item in items:
            n = int(item)
            if n in (1, 2) and n not in nodes:
                nodes.append(n)
        return tuple(nodes)
    return value


def default_config_path():
    # El .ini de ejemplo vive junto al lanzador: tools/ (directorio padre
    # del paquete weatherstation/).
    tools_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    candidates = [
        os.path.join(os.getcwd(), "meteonexuscl.ini"),
        os.path.join(tools_dir, "meteonexuscl.ini"),
        os.path.expanduser("~/.config/weatherstation/telegraf.ini"),
    ]
    for path in candidates:
        if os.path.isfile(path):
            return path
    return None


def load_config(path=None, cli=None):
    """Aplica por defecto < INI < entorno < CLI y devuelve un Config."""
    cfg = Config()

    if path:
        if not os.path.isfile(path):
            raise SystemExit("ERROR: no existe el fichero de configuracion: "
                             "{}".format(path))
        parser = configparser.ConfigParser(interpolation=None)
        parser.optionxform = str.lower
        parser.read(path, encoding="utf-8")
        for section, keys in _INI_SPEC.items():
            if not parser.has_section(section):
                continue
            for key, (attr, kind) in keys.items():
                if parser.has_option(section, key):
                    setattr(cfg, attr, _coerce(parser.get(section, key), kind))

    for env_key, (section, key, (attr, kind)) in _ENV_SPEC.items():
        if env_key in os.environ:
            setattr(cfg, attr, _coerce(os.environ[env_key], kind))

    if cli:
        for attr, value in cli.items():
            if value is not None:
                setattr(cfg, attr, _coerce(value, type(getattr(cfg, attr)))
                        if attr != "remote_nodes" else _coerce(value, "nodes"))

    _validate(cfg)
    return cfg


def _validate(cfg):
    if cfg.mode not in ("once", "loop"):
        raise SystemExit("ERROR: mode debe ser 'once' o 'loop', no %r" % cfg.mode)
    if cfg.output_format not in ("influx", "json"):
        raise SystemExit("ERROR: output.format debe ser 'influx' o 'json', "
                         "no %r" % cfg.output_format)
    if cfg.schema not in ("wide", "narrow"):
        raise SystemExit("ERROR: output.schema debe ser 'wide' o 'narrow', "
                         "no %r" % cfg.schema)
    if cfg.mode == "loop" and cfg.interval <= 0:
        raise SystemExit("ERROR: polling.interval debe ser > 0 en modo loop")
    if not cfg.measurement_prefix:
        raise SystemExit("ERROR: station.measurement_prefix no puede estar vacio")
