"""Etapa 'chuva': chuva mensal do CHIRPS v3 (~5 km) para a fazenda.

A resolução é grosseira, então vale um único número por mês para a fazenda toda:
a média das células do CHIRPS que tocam o perímetro.

Saída: dados/cache/chuva/serie.json  {"AAAA-MM": mm ou null}
"""
from __future__ import annotations

import logging
import math

import numpy as np

from pipeline import comum as c

log = logging.getLogger("pipeline.chuva")


def _ler_mes(url: str, bbox) -> float | None:
    import rasterio
    from rasterio.windows import from_bounds
    try:
        with rasterio.open(url) as src:
            x0, y0, x1, y1 = bbox
            res_x, res_y = src.res
            # amplia para pegar células inteiras
            x0 = math.floor((x0 - src.bounds.left) / res_x) * res_x + src.bounds.left
            x1 = math.ceil((x1 - src.bounds.left) / res_x) * res_x + src.bounds.left
            y1 = src.bounds.top - math.floor((src.bounds.top - y1) / res_y) * res_y
            y0 = src.bounds.top - math.ceil((src.bounds.top - y0) / res_y) * res_y
            janela = from_bounds(x0, y0, x1, y1, src.transform).round_offsets().round_lengths()
            a = src.read(1, window=janela).astype(np.float32)
            if src.nodata is not None:
                a[a == src.nodata] = np.nan
            a[a < 0] = np.nan
    except Exception as e:  # noqa: BLE001
        log.debug("sem arquivo %s (%s)", url, e)
        return None
    if not np.isfinite(a).any():
        return None
    return float(np.nanmean(a))


def executar(cfg: dict, desde: str | None = None, **_) -> None:
    ch = cfg["chuva"]
    geom, _, _ = c.carregar_perimetro()
    pasta = c.pasta_cache("chuva")
    caminho = pasta / "serie.json"
    serie: dict = c.ler_json(caminho, {})
    meses = c.meses_entre(ch["inicio"], c.ultimo_mes_completo())
    for mes in meses:
        if serie.get(mes) is not None and not (desde and mes >= desde):
            continue
        ano, m = map(int, mes.split("-"))
        url = ch["url_modelo"].format(ano=ano, mes=m)
        v = _ler_mes(url, geom.bounds)
        serie[mes] = None if v is None else round(v, 1)
        log.info("%s: %s", mes, "sem dados" if v is None else f"{v:.0f} mm")
    c.salvar_json(caminho, dict(sorted(serie.items())))
