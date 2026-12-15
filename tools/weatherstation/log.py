# -*- coding: utf-8 -*-
"""Trazas a stderr: nunca a stdout, que es el canal de metricas.

Los prefijos I!/W!/E! hacen que Telegraf (inputs.execd) los recoja con su
nivel de log correcto cuando el colector corre bajo el.
"""

import sys


def log(cfg, message):
    print(message, file=sys.stderr, flush=True)


def debug(cfg, message):
    if cfg.debug:
        print(message, file=sys.stderr, flush=True)
