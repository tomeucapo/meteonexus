#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Colector de la estacion meteorologica ATmega328P hacia Telegraf.

Este es el script ejecutable que llama Telegraf (inputs.execd con
``--loop`` o inputs.exec con ``--once``) y tambien el punto de entrada
stand-alone. Contiene la linea de comandos (``build_parser``/``main``);
la implementacion vive en el paquete ``weatherstation/``:

  config.py    clase Config y carga INI/entorno/CLI
  models.py    clase Point (medida + tags + campos)
  client.py    clase StationClient (dueno del puerto serie; solo transporte)
  protocol.py  clase StationProtocol (consultas GET... ya parseadas,
               construida sobre un StationClient)
  collector.py llama a StationProtocol y construye los puntos
  output.py    Line Protocol/JSON, esquemas wide/narrow
  log.py       trazas a stderr (I!/W!/E! para Telegraf)
  runner.py    bucles once/loop

Uso:

    python3 meteonexuscl.py --once --debug
    python3 meteonexuscl.py --loop --interval 60

La estacion responde a comandos CR/LF:

    GET LOCAL WIND      -> WIND SPEED=  12.345 km/h
    GET LOCAL RAIN      -> RAIN_COUNT=123 / RAIN_MM=... / RAIN_RATE=... mm/h
    GET LOCAL DS18B20   -> TEMP=... C        (o TEMP_ERR)
    GET LOCAL BME       -> BME_TEMP=/BME_HUM=/BME_PRESS=/DEWPOINT=
    GET LOCAL FORECAST  -> PRED: ...
    GET REMOTE 1 BME    -> EXT1_LINK=/EXT1_TEMP=/... (o EXT1_LINK=NO)

Salida (Line Protocol), un punto por sensor:

    weather,station=base wind_kmh=12.345,rain_mm=36.90,rain_count=123i,...
    weather_bme,station=base,location=indoor temp_c=21.5,...
    weather_remote,station=base,node=1 link_ok=true,temp_c=8.3,...

Configuracion (defecto < INI < entorno WEATHERSTATION_* < CLI); ejemplo en
meteonexuscl.ini. Requiere pyserial; compatible con Python >=3.8.
"""

import argparse
import sys

# Reexporta la API publica del paquete para compatibilidad con imports y
# scripts previos (`import meteonexuscl as ws`).
from weatherstation import *  # noqa: F401,F403
from weatherstation.config import default_config_path, load_config
from weatherstation.runner import run_loop, run_once


def build_parser():
    p = argparse.ArgumentParser(
        description="Estacion meteorologica -> InfluxDB Line Protocol "
                    "(para Telegraf).")
    p.add_argument("--config", help="fichero INI de configuracion")
    p.add_argument("--port", help="puerto serie")
    p.add_argument("--baudrate", type=int, help="baudios (defecto: 9600)")
    p.add_argument("--station", help="valor de la etiqueta station")
    p.add_argument("--once", action="store_true",
                   help="una sola lectura y salir (para inputs.exec)")
    p.add_argument("--loop", action="store_true",
                   help="residente, leyendo cada --interval s (para inputs.execd)")
    p.add_argument("--interval", type=float,
                   help="intervalo entre lecturas en modo loop (s)")
    p.add_argument("--format", choices=("influx", "json"),
                   help="formato de salida (defecto: influx)")
    p.add_argument("--schema", choices=("wide", "narrow"),
                   help="wide: varios campos por punto (defecto); "
                        "narrow: un punto por metrica (todas visibles en Grafana)")
    p.add_argument("--remote-nodes",
                   help="nodos remotos a consultar, p. ej. '1' o '1,2'")
    p.add_argument("--no-timestamp", action="store_true",
                   help="no emitir timestamp; Telegraf usara la hora de recepcion")
    p.add_argument("--debug", action="store_true",
                   help="volcar respuestas crudas a stderr")
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    cli = {
        "port": args.port,
        "baudrate": args.baudrate,
        "station": args.station,
        "mode": "once" if args.once else ("loop" if args.loop else None),
        "interval": args.interval,
        "output_format": args.format,
        "schema": args.schema,
        "remote_nodes": args.remote_nodes,
        "include_timestamp": False if args.no_timestamp else None,
        "debug": True if args.debug else None,
    }
    cfg = load_config(args.config or default_config_path(), cli)
    try:
        return run_loop(cfg) if cfg.mode == "loop" else run_once(cfg)
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
