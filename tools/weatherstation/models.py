# -*- coding: utf-8 -*-
"""Modelo de datos: un punto de InfluxDB (medida + tags + campos)."""

from dataclasses import dataclass, field


@dataclass
class Point:
    measurement: str
    tags: dict = field(default_factory=dict)
    fields: dict = field(default_factory=dict)

    def to_dict(self):
        return {"measurement": self.measurement, "tags": self.tags,
                "fields": self.fields}
