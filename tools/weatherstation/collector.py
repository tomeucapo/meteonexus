# -*- coding: utf-8 -*-
"""Recoleccion: llama a los metodos de alto nivel de StationProtocol
según la configuracion y construye la lista de puntos (uno por sensor).

No conoce los comandos GET... ni el formato de las respuestas: de eso
se encarga StationProtocol.
"""

from .models import Point


def collect(protocol, cfg):
    """Consulta la estacion via protocolo y devuelve los puntos."""
    points = []
    prefix = cfg.measurement_prefix

    # --- Estacion local: viento, lluvia, DS18B20, prediccion -------------
    local_fields = {}
    if cfg.get_wind:
        wind = protocol.get_wind()
        if wind is not None:
            local_fields["wind_kmh"] = wind
    if cfg.get_rain:
        local_fields.update(protocol.get_rain())
    if cfg.get_ds18b20:
        ok, temp = protocol.get_ds18b20()
        local_fields["ds18b20_ok"] = ok
        if temp is not None:
            local_fields["ds18b20_temp_c"] = temp
    if cfg.get_forecast:
        forecast = protocol.get_forecast()
        if forecast is not None:
            local_fields["forecast"] = forecast
    if local_fields:
        points.append(Point(prefix, {"station": cfg.station}, local_fields))

    # --- BME280 local (interior) ------------------------------------------
    if cfg.get_bme:
        bme = protocol.get_bme()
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
            remote = protocol.get_remote(node)
            if remote:
                points.append(Point(prefix + "_remote",
                                    {"station": cfg.station, "node": str(node)},
                                    remote))
    return points
