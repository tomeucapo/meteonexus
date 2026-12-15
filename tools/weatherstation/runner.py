# -*- coding: utf-8 -*-
"""Bucles de ejecucion: once (una lectura, para inputs.exec) y loop
(residente, para inputs.execd de Telegraf).

Compone las piezas: StationClient (dueno del puerto serie) envuelto en
StationProtocol (consultas GET... ya parseadas), que es lo que consume
collect(). Este modulo solo orquesta lecturas, emision y reintentos.
"""

import signal
import time

from .client import StationClient
from .collector import collect
from .log import log
from .output import emit
from .protocol import StationProtocol


_stop = False


def _on_signal(signum, frame):
    global _stop
    _stop = True


def _make_protocol(cfg):
    return StationProtocol(StationClient(cfg))


def run_once(cfg):
    protocol = _make_protocol(cfg)
    try:
        points = collect(protocol, cfg)
    except Exception as exc:
        log(cfg, "E! error leyendo la estacion en {}: {}".format(cfg.port, exc))
        return 1
    finally:
        protocol.close()
    if not points:
        log(cfg, "W! sin datos de la estacion en {}".format(cfg.port))
        return 1
    emit(points, cfg)
    return 0


def run_loop(cfg):
    signal.signal(signal.SIGTERM, _on_signal)
    signal.signal(signal.SIGINT, _on_signal)
    protocol = _make_protocol(cfg)
    next_tick = time.monotonic()
    while not _stop:
        try:
            # collect() abre el puerto en el primer comando si hace falta
            # (y lo reabre tras un close() por error): reintentar = seguir.
            points = collect(protocol, cfg)
            if points:
                emit(points, cfg)
            else:
                log(cfg, "W! sin datos en este ciclo")
        except Exception as exc:  # puerto ausente, USB desenchufado, ...
            log(cfg, "W! error de comunicacion ({}); reintentando en {} s"
                .format(exc, cfg.interval))
            protocol.close()
            if _sleep(cfg.interval):
                break
            continue

        next_tick += cfg.interval
        delay = next_tick - time.monotonic()
        if delay <= 0:  # el ciclo duró más que el intervalo: no acumular deuda
            next_tick = time.monotonic()
            delay = 0
        if _sleep(delay):
            break
    protocol.close()
    return 0


def _sleep(seconds):
    """Duerme en trozos para responder a SIGTERM/SIGINT; True si hay que parar."""
    end = time.monotonic() + max(0.0, seconds)
    while not _stop and time.monotonic() < end:
        time.sleep(min(0.2, end - time.monotonic()))
    return _stop
