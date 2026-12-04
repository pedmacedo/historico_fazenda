"""Etapa 'perimetro': lê o CAR, valida a geometria, calcula a área e grava
dados/entrada/perimetro.geojson (só o perímetro da fazenda)."""
from __future__ import annotations

import logging

from pyproj import Transformer
from shapely.geometry import Polygon, mapping
from shapely.ops import transform as sh_transform
from shapely.validation import explain_validity, make_valid

from pipeline import comum as c

log = logging.getLogger("pipeline.perimetro")


def executar(cfg: dict, **_) -> dict:
    origem = c.RAIZ / cfg["fazenda"]["arquivo_car"]
    poligonos = c.ler_kml_poligonos(origem)
    if not poligonos:
        raise ValueError(f"Nenhum polígono em {origem}")
    if len(poligonos) > 1:
        log.warning("O KML tem %d polígonos; usando o maior.", len(poligonos))

    geoms = [Polygon(p["aneis"][0], p["aneis"][1:]) for p in poligonos]
    geom = max(geoms, key=lambda g: g.area)
    if not geom.is_valid:
        log.warning("Geometria inválida (%s); corrigindo.", explain_validity(geom))
        geom = make_valid(geom)

    cx, cy = geom.centroid.x, geom.centroid.y
    epsg = c.epsg_sirgas_utm(cx, cy)
    tr = Transformer.from_crs(4326, epsg, always_xy=True)
    geom_utm = sh_transform(tr.transform, geom)
    area_m2 = geom_utm.area
    area_ha = c.m2_para_ha(area_m2)
    declarada = float(cfg["fazenda"]["area_declarada_ha"])
    dif_ha = area_ha - declarada

    props = {
        "nome": cfg["fazenda"]["nome"],
        "municipio": cfg["fazenda"]["municipio"],
        "uf": cfg["fazenda"]["uf"],
        "epsg_utm": epsg,
        "area_ha": round(area_ha, 4),
        "area_alqueires": round(c.m2_para_alqueires(area_m2), 2),
        "area_declarada_ha": declarada,
        "diferenca_ha": round(dif_ha, 4),
        "diferenca_pct": round(100 * dif_ha / declarada, 3),
        "perimetro_km": round(geom_utm.length / 1000, 3),
        "centroide": [round(cx, 6), round(cy, 6)],
    }
    gj = {
        "type": "FeatureCollection",
        "features": [{"type": "Feature", "properties": props, "geometry": _arredondar(mapping(geom))}],
    }
    c.salvar_json(c.ENTRADA / "perimetro.geojson", gj)
    log.info("Perímetro: %.4f ha calculados x %.4f ha declarados (diferença %.4f ha, %.3f%%), EPSG:%d",
             area_ha, declarada, dif_ha, props["diferenca_pct"], epsg)
    return props


def _arredondar(geom: dict, casas: int = 7) -> dict:
    def r(coords):
        if isinstance(coords[0], (int, float)):
            return [round(coords[0], casas), round(coords[1], casas)]
        return [r(x) for x in coords]
    return {"type": geom["type"], "coordinates": r(geom["coordinates"])}
