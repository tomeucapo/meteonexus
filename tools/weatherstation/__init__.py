# -*- coding: utf-8 -*-
"""Colector de la estacion meteorologica ATmega328P hacia Telegraf/InfluxDB.

Lee la estacion por UART y emite metricas en formato InfluxDB Line
Protocol (el que consume Telegraf). Ver meteonexuscl.py en el
directorio padre para el uso completo (modos execd/exec, configuracion...).

Modulos:
  config    -- clase Config y carga de configuracion (INI/entorno/CLI)
  models    -- clase Point (medida + tags + campos)
  client    -- clase StationClient (dueno del puerto serie; solo transporte)
  protocol  -- clase StationProtocol (consultas GET... ya parseadas,
               construida sobre un StationClient)
  collector -- llama a StationProtocol y construye los puntos
  output    -- render Line Protocol/JSON, esquema wide/narrow, emision
  log       -- trazas a stderr (I!/W!/E! para Telegraf)
  runner    -- bucles once/loop (el puerto lo gestiona StationClient)

La linea de comandos y main() viven en el script ejecutable
``meteonexuscl.py`` junto a este paquete (es el que llama
Telegraf); este paquete aporta las piezas reutilizables.
"""

from .client import StationClient
from .collector import collect
from .config import Config, default_config_path, load_config
from .log import debug, log
from .models import Point
from .output import emit, narrow_points, render_influx, render_json
from .protocol import StationProtocol
from .runner import run_loop, run_once

__all__ = [
    "Config", "Point", "StationClient", "StationProtocol",
    "load_config", "default_config_path",
    "collect",
    "render_influx", "render_json", "narrow_points", "emit",
    "run_once", "run_loop",
    "log", "debug",
]
