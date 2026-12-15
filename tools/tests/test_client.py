# -*- coding: utf-8 -*-
"""Tests del ciclo de vida del puerto en StationClient
(weatherstation.client): abre, cierra y reabre; dueno del transporte."""

import unittest

try:
    from .fakes import RESPONSES, FakeSerial, make_client, ws
except ImportError:
    from fakes import RESPONSES, FakeSerial, make_client, ws


class ClientLifecycleTest(unittest.TestCase):
    """StationClient es dueno del puerto: lo abre, lo cierra y lo reabre."""

    def test_lazy_open_with_owned_transport(self):
        from unittest import mock
        import types

        import weatherstation.client as client_mod

        created = []

        def factory(**kwargs):
            fake = FakeSerial(RESPONSES)
            fake.opened_with = kwargs
            created.append(fake)
            return fake

        fake_serial = types.SimpleNamespace(
            Serial=factory, EIGHTBITS=8, PARITY_NONE="N", STOPBITS_ONE=1)
        cfg = ws.Config(command_timeout=1.0, port="/dev/fake0", baudrate=19200)
        with mock.patch.object(client_mod, "serial", fake_serial):
            client = ws.StationClient(cfg)
            self.assertIsNone(client.ser)          # aun no abierto
            protocol = ws.StationProtocol(client)
            self.assertEqual(protocol.get_wind(), 12.345)  # abre al primer uso
            self.assertEqual(len(created), 1)
            self.assertEqual(created[0].opened_with["port"], "/dev/fake0")
            self.assertEqual(created[0].opened_with["baudrate"], 19200)
            client.query("GET LOCAL WIND")          # no reabre si ya esta
            self.assertEqual(len(created), 1)
            client.close()
            self.assertIsNone(client.ser)
            client.query("GET LOCAL WIND")          # reapertura perezosa
            self.assertEqual(len(created), 2)
            client.close()

    def test_context_manager(self):
        client, _ = make_client()
        with client as entered:
            self.assertIs(entered, client)
            self.assertIsNotNone(client.ser)

    def test_injected_transport_is_not_owned(self):
        fake = FakeSerial(RESPONSES)
        client = ws.StationClient(ws.Config(command_timeout=1.0), fake)
        client.close()  # no debe cerrar ni soltar el transporte inyectado
        self.assertIs(client.ser, fake)
        self.assertEqual(ws.StationProtocol(client).get_wind(), 12.345)

    def test_open_failure_propagates(self):
        cfg = ws.Config(command_timeout=0.1, port="/dev/ttyUSB9999")
        client = ws.StationClient(cfg)
        with self.assertRaises(Exception):
            client.query("GET LOCAL WIND")


if __name__ == "__main__":
    unittest.main()
