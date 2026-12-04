"""Ponto de entrada do pipeline.

    python -m pipeline.executar                  # todas as etapas
    python -m pipeline.executar --etapa sentinel2
    python -m pipeline.executar --etapa sentinel2 --desde 2025-01
"""
from __future__ import annotations

import argparse
import importlib
import logging
import sys
import time

from pipeline import comum as c

ETAPAS = [
    "perimetro",
    "sentinel2",
    "estatisticas_pastos",
    "landsat_historico",
    "relevo",
    "alagamento",
    "mapbiomas",
    "chuva",
    "exportar_site",
    "timelapse",
]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Pipeline da fazenda vista do espaço")
    ap.add_argument("--etapa", action="append", choices=ETAPAS,
                    help="etapa a rodar (pode repetir). Sem isso, roda todas.")
    ap.add_argument("--desde", help="AAAA-MM: refaz a partir deste mês (ignora o cache)")
    ap.add_argument("-v", "--verboso", action="store_true")
    args = ap.parse_args(argv)

    logging.basicConfig(level=logging.DEBUG if args.verboso else logging.INFO,
                        format="%(asctime)s %(name)s %(levelname)s %(message)s", datefmt="%H:%M:%S",
                        stream=sys.stdout)
    for ruidoso in ("rasterio", "urllib3", "botocore", "pystac_client"):
        logging.getLogger(ruidoso).setLevel(logging.WARNING)

    cfg = c.carregar_config()
    etapas = args.etapa or ETAPAS
    for nome in etapas:
        t0 = time.time()
        logging.getLogger("pipeline").info("=== etapa %s ===", nome)
        mod = importlib.import_module(f"pipeline.etapas.{nome}")
        mod.executar(cfg, desde=args.desde)
        logging.getLogger("pipeline").info("=== %s concluída em %.0f s ===", nome, time.time() - t0)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
