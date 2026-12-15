# -*- coding: utf-8 -*-
"""Tests del colector meteonexuscl (sin hardware).

Ejecutar desde la raiz del repo:
    python3 -m unittest discover -s tools/tests -t tools -v

Estructura: un modulo por clase bajo test, fakes/helpers compartidos
en fakes.py.
"""

import os
import sys

# Permite `import meteonexuscl` / `import weatherstation` en cualquier
# modo de ejecucion de unittest (con o sin -t).
_TOOLS_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _TOOLS_DIR not in sys.path:
    sys.path.insert(0, _TOOLS_DIR)
