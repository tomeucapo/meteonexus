#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Lee la estacion meteorologica ATmega328P por UART y emite metricas
en formato InfluxDB Line Protocol (el que consume Telegraf).

La estacion responde a comandos de texto terminados en CR/LF, p. ej.:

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

Con ``output.schema = narrow`` se emite un punto por metrica
(``weather,field=wind_kmh,station=base value=12.345``), pensado para ver
todas las series a la vez en Grafana; el esquema ``wide`` por defecto es
el habitual en InfluxDB y se consulta filtrando por ``_field``.

Modos de uso con Telegraf:

  * execd (recomendado): el script queda residente --loop y Telegraf lo
    supervisa/rearranca. Ver tools/telegraf/weatherstation.conf.
  * exec: Telegraf ejecuta el script una vez por intervalo (--once),
    recoge stdout y lo apaga; debe caber en el timeout configurado.

Uso standalone (sin Telegraf, para depurar):

    python3 weatherstation_telegraf.py --once --debug
    python3 weatherstation_telegraf.py --loop --interval 60

Configuracion (precedencia: valores por defecto < fichero INI < variables
de entorno WEATHERSTATION_* < argumentos de linea de comandos). Ejemplo de
fichero INI en weatherstation_telegraf.ini. Si no se pasa --config se busca
./weatherstation_telegraf.ini, el .ini junto a este script y
~/.config/weatherstation/telegraf.ini, en ese orden.

Requiere pyserial (``python3 -m pip install pyserial`` o el paquete
``python3-serial`` del sistema). Solo biblioteca estandar ademas de eso.
Compatible con Python >= 3.8.
"""

import argparse
import configparser
import json
import os
import re
import signal
import sys
import time
from dataclasses import dataclass, field

try:
    import serial
except ImportError:  # pragma: no cover - dependencia ausente
    serial = None

# ---------------------------------------------------------------------------
# Configuracion
# ---------------------------------------------------------------------------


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
    candidates = [
        os.path.join(os.getcwd(), "weatherstation_telegraf.ini"),
        os.path.join(os.path.dirname(os.path.abspath(__file__)),
                     "weatherstation_telegraf.ini"),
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


def log(cfg, message):
    """Trazas a stderr: nunca a stdout, que es el canal de metricas."""
    print(message, file=sys.stderr, flush=True)


def debug(cfg, message):
    if cfg.debug:
        print(message, file=sys.stderr, flush=True)


# ---------------------------------------------------------------------------
# Cliente serie de la estacion
# ---------------------------------------------------------------------------

_NUM = r"(-?\d+(?:\.\d+)?)"


class StationClient:
    """Habla con el firmware: envia un comando y recoge las lineas hasta
    el prompt ``> `` (o hasta agotar el timeout).

    El firmware hace eco de lo tecleado y antepone cada respuesta de un
    prompt; hay que descartar el eco y el prompt al parsear.
    """

    def __init__(self, transport, cfg):
        self.ser = transport
        self.cfg = cfg

    def drain(self):
        try:
            self.ser.reset_input_buffer()
        except Exception:
            pass

    def query(self, command):
        """Devuelve la lista de lineas limpias de respuesta al comando."""
        self.drain()
        self.ser.write((command + "\r\n").encode("ascii"))
        raw = self._read_until_prompt()
        debug(self.cfg, "< {} | {}".format(command, raw.replace("\r", "\\r")
                                           .replace("\n", "\\n")))
        return _clean_lines(raw, command)

    def _read_until_prompt(self):
        deadline = time.monotonic() + self.cfg.command_timeout
        buf = b""
        while time.monotonic() < deadline:
            waiting = getattr(self.ser, "in_waiting", 0)
            if waiting:
                chunk = self.ser.read(waiting)
                if chunk:
                    buf += chunk
                    if buf.rstrip().endswith(b">"):
                        break
                continue
            time.sleep(0.02)
        return buf.decode("ascii", errors="ignore")


def _clean_lines(raw, command):
    lines = []
    for line in raw.splitlines():
        line = line.strip()
        # Quita el prompt inicial/final y el eco del comando enviado.
        while line.startswith(">"):
            line = line[1:].strip()
        if not line or line == command or line.startswith(command):
            continue
        lines.append(line)
    return lines


# ---------------------------------------------------------------------------
# Parseo de respuestas -> puntos (medida, tags, campos)
# ---------------------------------------------------------------------------


@dataclass
class Point:
    measurement: str
    tags: dict = field(default_factory=dict)
    fields: dict = field(default_factory=dict)

    def to_dict(self):
        return {"measurement": self.measurement, "tags": self.tags,
                "fields": self.fields}


def _find(lines, pattern):
    rx = re.compile(pattern)
    for line in lines:
        m = rx.search(line)
        if m:
            return m
    return None


def parse_wind(lines):
    m = _find(lines, r"(?:WIND SPEED|ANEMO)=\s*" + _NUM)
    return float(m.group(1)) if m else None


def parse_rain(lines):
    out = {}
    m = _find(lines, r"RAIN_COUNT=\s*(\d+)")
    if m:
        out["rain_count"] = int(m.group(1))
    m = _find(lines, r"RAIN_MM=\s*" + _NUM)
    if m:
        out["rain_mm"] = float(m.group(1))
    m = _find(lines, r"RAIN_RATE=\s*" + _NUM)
    if m:
        out["rain_rate_mm_h"] = float(m.group(1))
    return out


def parse_ds18b20(lines):
    """Devuelve (ok, temperatura|None)."""
    if any("TEMP_ERR" in line for line in lines):
        return False, None
    m = _find(lines, r"(?<![A-Z_])TEMP=\s*" + _NUM)
    return (True, float(m.group(1))) if m else (False, None)


def parse_bme(lines):
    if any("BME280_NOT_FOUND" in line for line in lines):
        return None
    out = {}
    for key, name in (("temp_c", "BME_TEMP"), ("humidity_pct", "BME_HUM"),
                      ("pressure_hpa", "BME_PRESS"), ("dewpoint_c", "DEWPOINT")):
        m = _find(lines, name + r"=\s*" + _NUM)
        if m:
            out[key] = float(m.group(1))
    return out


def parse_forecast(lines):
    m = _find(lines, r"(PRED:.*)$")
    return m.group(1).strip() if m else None


def parse_remote(lines, node):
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
            m = _find(lines, r"{}={}".format(head + suffix, pattern))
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
    for field_name, suffix in (("temp_c", "_TEMP"), ("humidity_pct", "_HUM"),
                               ("pressure_hpa", "_PRESS"),
                               ("battery_v", "_BATTERY")):
        m = grab(suffix, _NUM)
        if m:
            out[field_name] = float(m.group(1))
    m = grab("_SEQ", r"(\d+)")
    if m:
        out["seq"] = int(m.group(1))
    m = _find(lines, r"EXT_BAD=\s*(\d+)")
    if m:
        out["bad_frames"] = int(m.group(1))
    return out


def collect(client, cfg):
    """Consulta la estacion segun la configuracion y devuelve los puntos."""
    points = []
    prefix = cfg.measurement_prefix

    # --- Estacion local: viento, lluvia, DS18B20, prediccion -------------
    local_fields = {}
    if cfg.get_wind:
        wind = parse_wind(client.query("GET LOCAL WIND"))
        if wind is not None:
            local_fields["wind_kmh"] = wind
    if cfg.get_rain:
        local_fields.update(parse_rain(client.query("GET LOCAL RAIN")))
    if cfg.get_ds18b20:
        ok, temp = parse_ds18b20(client.query("GET LOCAL DS18B20"))
        local_fields["ds18b20_ok"] = ok
        if temp is not None:
            local_fields["ds18b20_temp_c"] = temp
    if cfg.get_forecast:
        forecast = parse_forecast(client.query("GET LOCAL FORECAST"))
        if forecast is not None:
            local_fields["forecast"] = forecast
    if local_fields:
        points.append(Point(prefix, {"station": cfg.station}, local_fields))

    # --- BME280 local (interior) ------------------------------------------
    if cfg.get_bme:
        bme = parse_bme(client.query("GET LOCAL BME"))
        if bme is None:
            points.append(Point(prefix + "_bme",
                                {"station": cfg.station, "location": "indoor"},
                                {"present": False}))
        elif bme:
            bme["present"] = True
            points.append(Point(prefix + "_bme",
                                {"station": cfg.station, "location": "indoor"},
                                bme))

    # --- Nodos remotos LoRa -------------------------------------------------
    if cfg.get_remote:
        for node in cfg.remote_nodes:
            remote = parse_remote(client.query("GET REMOTE {} BME".format(node)),
                                  node)
            if remote:
                points.append(Point(prefix + "_remote",
                                    {"station": cfg.station, "node": str(node)},
                                    remote))
    return points


# ---------------------------------------------------------------------------
# Formato de salida
# ---------------------------------------------------------------------------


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


# ---------------------------------------------------------------------------
# Apertura del puerto y bucles once/loop
# ---------------------------------------------------------------------------


def open_serial(cfg):
    if serial is None:
        raise SystemExit("ERROR: falta pyserial (pip install pyserial o "
                         "apt install python3-serial)")
    return serial.Serial(port=cfg.port, baudrate=cfg.baudrate,
                         bytesize=serial.EIGHTBITS, parity=serial.PARITY_NONE,
                         stopbits=serial.STOPBITS_ONE, timeout=0.1,
                         xonxoff=False, rtscts=False, dsrdtr=False)


_stop = False


def _on_signal(signum, frame):
    global _stop
    _stop = True


def run_once(cfg):
    try:
        ser = open_serial(cfg)
    except Exception as exc:
        log(cfg, "E! no se puede abrir {}: {}".format(cfg.port, exc))
        return 1
    try:
        client = StationClient(ser, cfg)
        points = collect(client, cfg)
    finally:
        ser.close()
    if not points:
        log(cfg, "W! sin datos de la estacion en {}".format(cfg.port))
        return 1
    emit(points, cfg)
    return 0


def run_loop(cfg):
    signal.signal(signal.SIGTERM, _on_signal)
    signal.signal(signal.SIGINT, _on_signal)
    ser = None
    next_tick = time.monotonic()
    while not _stop:
        if ser is None:
            try:
                ser = open_serial(cfg)
                log(cfg, "I! puerto serie abierto: {} @ {} baudios"
                    .format(cfg.port, cfg.baudrate))
            except Exception as exc:  # puerto ausente/desconectado: reintentar
                log(cfg, "W! no se puede abrir {} ({}); reintentando en {} s"
                    .format(cfg.port, exc, cfg.interval))
                if _sleep(cfg.interval):
                    break
                continue
        try:
            points = collect(StationClient(ser, cfg), cfg)
            if points:
                emit(points, cfg)
            else:
                log(cfg, "W! sin datos en este ciclo")
        except Exception as exc:  # p. ej. USB serie desenchufado a mitad
            log(cfg, "W! error de comunicacion ({}); cerrando y reintentando"
                .format(exc))
            try:
                ser.close()
            except Exception:
                pass
            ser = None
            if _sleep(min(cfg.interval, 5.0)):
                break
            continue

        next_tick += cfg.interval
        delay = next_tick - time.monotonic()
        if delay <= 0:  # el ciclo duró más que el intervalo: no acumular deuda
            next_tick = time.monotonic()
            delay = 0
        if _sleep(delay):
            break
    if ser is not None:
        try:
            ser.close()
        except Exception:
            pass
    return 0


def _sleep(seconds):
    """Duerme en trozos para responder a SIGTERM/SIGINT; True si hay que parar."""
    end = time.monotonic() + max(0.0, seconds)
    while not _stop and time.monotonic() < end:
        time.sleep(min(0.2, end - time.monotonic()))
    return _stop


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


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
