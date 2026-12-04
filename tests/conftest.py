"""Configuração comum dos testes: põe a raiz do projeto no sys.path para que
`import pipeline` funcione mesmo rodando `pytest` de outra pasta."""
from __future__ import annotations

import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))
