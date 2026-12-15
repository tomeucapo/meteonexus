# -*- coding: utf-8 -*-
"""Formato de salida: Line Protocol de InfluxDB (y NDJSON para depurar),
esquemas wide/narrow y escritura a stdout."""

import json
import sys
import time

from .models import Point


def _escape_component(text):
    return (str(text).replace("\\", "\\\\").replace(" ", "\\ ")
            .replace(",", "\\,").replace("=", "\\="))


def _format_value(value):
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return "{}i".format(value)
    if isinstance(value, float):
        return repr(value)
    return '"{}"'.format(str(value).replace("\\", "\\\\").replace('"', '\\"')
                         .replace("\n", "\\n"))


def render_influx(points, timestamp_ns=None):
    lines = []
    for point in points:
        if not point.fields:
            continue
        head = _escape_component(point.measurement)
        if point.tags:
            head += "," + ",".join(
                "{}={}".format(_escape_component(k), _escape_component(v))
                for k, v in sorted(point.tags.items()))
        body = ",".join("{}={}".format(_escape_component(k), _format_value(v))
                        for k, v in sorted(point.fields.items()))
        line = "{} {}".format(head, body)
        if timestamp_ns is not None:
            line += " {}".format(timestamp_ns)
        lines.append(line)
    return lines


def render_json(points, timestamp_ns=None):
    lines = []
    for point in points:
        if not point.fields:
            continue
        obj = point.to_dict()
        if timestamp_ns is not None:
            obj["timestamp_ns"] = timestamp_ns
            obj["timestamp"] = time.strftime(
                "%Y-%m-%dT%H:%M:%SZ", time.gmtime(timestamp_ns // 10 ** 9))
        lines.append(json.dumps(obj, ensure_ascii=False, separators=(",", ":")))
    return lines


def narrow_points(points):
    """Convierte esquema wide a estrecho: un punto por campo, con el nombre
    del campo en el tag ``field`` y un unico campo ``value``.

    En Grafana todas las metricas se ven entonces como series de una sola
    consulta (agrupando por ``field``). Los tipos (float/int/bool/string)
    quedan por serie, asi que no hay conflictos de tipo entre metricas.
    """
    out = []
    for point in points:
        for name in sorted(point.fields):
            tags = dict(point.tags)
            tags["field"] = name
            out.append(Point(point.measurement, tags,
                             {"value": point.fields[name]}))
    return out


def emit(points, cfg, out=None):
    out = out if out is not None else sys.stdout
    ts = time.time_ns() if cfg.include_timestamp else None
    render = render_influx if cfg.output_format == "influx" else render_json
    if cfg.schema == "narrow":
        points = narrow_points(points)
    for line in render(points, ts):
        print(line, file=out, flush=True)
