"""Etapa 'relevo': recorte do Copernicus DEM (30 m), sombreamento e alturas para o 3D.

Atenção: é um modelo de SUPERFÍCIE (inclui árvores e construções), não do terreno nu.

Saídas em dados/cache/relevo/: dem.tif (metros), sombreamento.tif, resumo.json
"""
from __future__ import annotations

import logging

import numpy as np

from pipeline import comum as c

log = logging.getLogger("pipeline.relevo")


def sombreamento(dem: np.ndarray, res: float, azimute: float = 315.0, altitude: float = 45.0,
                 exagero: float = 1.0) -> np.ndarray:
    """Sombreamento clássico (0-1)."""
    z = dem.astype(np.float64) * exagero
    gy, gx = np.gradient(z, res)
    declividade = np.pi / 2 - np.arctan(np.hypot(gx, gy))
    aspecto = np.arctan2(gy, -gx)  # linha 0 = norte (gy cresce para o sul), convenção da ESRI
    az = np.radians(360 - azimute + 90)
    alt = np.radians(altitude)
    s = np.sin(alt) * np.sin(declividade) + np.cos(alt) * np.cos(declividade) * np.cos(az - aspecto)
    return np.clip(s, 0, 1).astype(np.float32)


def executar(cfg: dict, **_) -> None:
    grade = c.grade_trabalho(cfg, 30.0)
    _, geom_utm, _ = c.carregar_perimetro()
    masc = c.mascara_poligono(grade, geom_utm)
    pasta = c.pasta_cache("relevo")
    cliente = c.cliente_stac(cfg)
    itens = c.buscar_itens(cliente, cfg["relevo"]["colecao"], c.aoi_lonlat(grade), "2000-01-01", "2030-01-01")
    if not itens:
        raise RuntimeError("Nenhum item do Copernicus DEM para a área.")
    dem = np.full((grade.altura, grade.largura), np.nan, dtype=np.float32)
    for it in itens:
        a = c.ler_no_grade(it.assets["data"].href, grade, "bilinear")
        if a is None:
            continue
        a = a.astype(np.float32)
        a[a < -100] = np.nan
        vazio = ~np.isfinite(dem)
        dem[vazio] = a[vazio]
    if not np.isfinite(dem).all():
        raise RuntimeError("O modelo de elevação ficou com buracos.")
    c.salvar_tif(pasta / "dem.tif", dem, grade, nodata=np.nan)
    c.salvar_tif(pasta / "sombreamento.tif", sombreamento(dem, grade.res, exagero=3.0), grade)

    dentro = dem[masc]
    p = np.percentile(dentro, [0, 5, 50, 95, 100])
    resumo = {
        "fonte": "Copernicus DEM GLO-30",
        "itens": [it.id for it in itens],
        "res_m": grade.res,
        "min_m": round(float(p[0]), 1),
        "p05_m": round(float(p[1]), 1),
        "mediana_m": round(float(p[2]), 1),
        "p95_m": round(float(p[3]), 1),
        "max_m": round(float(p[4]), 1),
        "desnivel_m": round(float(p[4] - p[0]), 1),
    }
    c.salvar_json(pasta / "resumo.json", resumo)
    log.info("Relevo: %s", resumo)
