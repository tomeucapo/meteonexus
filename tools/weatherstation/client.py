# -*- coding: utf-8 -*-
"""Cliente serie de la estacion base (clase StationClient).

StationClient es dueno del puerto serie: lo abre (configuracion desde
Config), habla con el firmware y lo cierra. Apertura perezosa: el puerto
real se abre en el primer query() (o con open()/__enter__), y close()
permite reabrirlo en el siguiente query() (reconnexion en el bucle loop).

Para tests se puede inyectar un transporte ya abierto
(``StationClient(cfg, transport=fake)``); en ese caso la clase no es
duena del transporte y close() no lo cierra.
"""

import time

from .log import debug, log

try:
    import serial
except ImportError:  # pragma: no cover - dependencia ausente
    serial = None


class StationClient:
    """Habla con el firmware: envia un comando y recoge las lineas hasta
    el prompt ``> `` (o hasta agotar el timeout).

    El firmware hace eco de lo tecleado y antepone cada respuesta de un
    prompt; hay que descartar el eco y el prompt al parsear.
    """

    def __init__(self, cfg, transport=None):
        self.cfg = cfg
        self._transport = transport
        # Solo cerramos el transporte si lo hemos abierto nosotros.
        self._owns_transport = transport is None

    @property
    def ser(self):
        return self._transport

    @ser.setter
    def ser(self, transport):
        self._transport = transport
        self._owns_transport = transport is None

    # -- Ciclo de vida del puerto -------------------------------------------

    def open(self):
        """Abre el puerto serie si aun no esta abierto. Devuelve self."""
        if self._transport is not None:
            return self
        if serial is None:
            raise SystemExit("ERROR: falta pyserial (pip install pyserial o "
                             "apt install python3-serial)")
        self._transport = serial.Serial(
            port=self.cfg.port, baudrate=self.cfg.baudrate,
            bytesize=serial.EIGHTBITS, parity=serial.PARITY_NONE,
            stopbits=serial.STOPBITS_ONE, timeout=0.1,
            xonxoff=False, rtscts=False, dsrdtr=False)
        self._owns_transport = True
        log(self.cfg, "I! puerto serie abierto: {} @ {} baudios"
            .format(self.cfg.port, self.cfg.baudrate))
        return self

    def close(self):
        """Cierra el puerto si lo abrio esta clase; el siguiente query()
        lo reabrira. Un transporte inyectado no se toca."""
        if self._transport is not None and self._owns_transport:
            try:
                self._transport.close()
            finally:
                self._transport = None

    def __enter__(self):
        return self.open()

    def __exit__(self, exc_type, exc, tb):
        self.close()
        return False

    # -- Comunicacion ---------------------------------------------------------

    def drain(self):
        try:
            self.ser.reset_input_buffer()
        except Exception:
            pass

    def query(self, command):
        """Devuelve la lista de lineas limpias de respuesta al comando."""
        self.open()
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
