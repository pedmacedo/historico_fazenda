"""Confere a área do perímetro do CAR (dados/entrada/car/Imovel.kml) com a área declarada."""
from __future__ import annotations

import pytest

from pipeline import comum as c

ARQUIVO_CAR = c.ENTRADA / "car" / "Imovel.kml"
AREA_DECLARADA_HA = 525.6030
EPSG_ESPERADO = 31982  # SIRGAS 2000 / UTM zona 22S

precisa_do_car = pytest.mark.skipif(not ARQUIVO_CAR.exists(), reason="arquivo do CAR não disponível")


def _poligono_utm():
    import shapely
    from pyproj import Transformer
    from shapely.geometry import Polygon

    poligonos = c.ler_kml_poligonos(ARQUIVO_CAR)
    assert poligonos, "o KML do CAR não tem polígonos"
    geoms = [Polygon(p["aneis"][0], p["aneis"][1:]) for p in poligonos]
    geom = max(geoms, key=lambda g: g.area)
    tr = Transformer.from_crs(4326, EPSG_ESPERADO, always_xy=True)
    return geom, shapely.transform(geom, tr.transform, interleaved=False)


@precisa_do_car
def test_area_do_car_bate_com_a_declarada():
    geom, geom_utm = _poligono_utm()
    assert geom.is_valid
    area_ha = c.m2_para_ha(geom_utm.area)
    assert area_ha == pytest.approx(AREA_DECLARADA_HA, abs=0.01)
    assert c.m2_para_alqueires(geom_utm.area) == pytest.approx(108.6, abs=0.01)


@precisa_do_car
def test_zona_utm_do_car_e_22s():
    geom, _ = _poligono_utm()
    assert c.epsg_sirgas_utm(geom.centroid.x, geom.centroid.y) == EPSG_ESPERADO


@precisa_do_car
def test_area_shoelace_igual_a_do_shapely():
    """A fórmula do laço de comum.py dá a mesma área do shapely.

    Com coordenadas UTM grandes a fórmula ingênua perde alguns dígitos por cancelamento
    (diferença de poucos centímetros quadrados), por isso a tolerância relativa de 1e-7."""
    _, geom_utm = _poligono_utm()
    externo = list(geom_utm.exterior.coords)
    buracos = sum(c.area_poligono_m2(list(i.coords)) for i in geom_utm.interiors)
    assert c.area_poligono_m2(externo) - buracos == pytest.approx(geom_utm.area, rel=1e-7)


def test_area_declarada_no_config():
    cfg = c.carregar_config()
    assert cfg["fazenda"]["area_declarada_ha"] == pytest.approx(AREA_DECLARADA_HA)
