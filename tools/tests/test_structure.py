# -*- coding: utf-8 -*-
"""Tests de estructura: cada clase en su modulo del paquete
weatherstation, API reexportada por el script, y CLI/main en el script
ejecutable (no en el paquete)."""

import unittest

try:
    from .fakes import ws
except ImportError:
    from fakes import ws


class StructureTest(unittest.TestCase):
    def test_classes_in_own_modules(self):
        self.assertEqual(ws.Config.__module__, "weatherstation.config")
        self.assertEqual(ws.Point.__module__, "weatherstation.models")
        self.assertEqual(ws.StationClient.__module__,
                         "weatherstation.client")
        self.assertEqual(ws.StationProtocol.__module__,
                         "weatherstation.protocol")

    def test_shim_reexports_package_api(self):
        import weatherstation as pkg

        for name in pkg.__all__:
            self.assertTrue(hasattr(ws, name), name)

    def test_entrypoint_script_owns_cli_and_main(self):
        # El script que llama Telegraf contiene directamente el CLI/main,
        # sin pasar por un modulo cli del paquete.
        import weatherstation as pkg

        self.assertEqual(ws.main.__module__, "meteonexuscl")
        self.assertEqual(ws.build_parser.__module__, "meteonexuscl")
        self.assertFalse(hasattr(pkg, "main"))


if __name__ == "__main__":
    unittest.main()
