"""Testes das funções puras (sem rede) de pipeline/comum.py."""
from __future__ import annotations

import datetime as dt
import warnings

import numpy as np
import pytest

from pipeline import comum as c


# ---------------------------------------------------------------------------
# Projeção e áreas
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("lon, lat, esperado", [
    (-51.762188, -16.24664, 31982),   # Piranhas-GO (centróide da fazenda): zona 22S
    (-47.88, -15.79, 31983),          # Brasília: zona 23S
    (-67.81, -9.97, 31979),           # Rio Branco-AC: zona 19S
    (-34.88, -8.05, 31985),           # Recife-PE: zona 25S
    (-60.67, 2.82, 31974),            # Boa Vista-RR: zona 20N
    (-54.0, -16.0, 31982),            # limite exato entre as zonas 21 e 22 -> 22
    (-54.0001, -16.0, 31981),         # logo a oeste do limite -> 21S
])
def test_epsg_sirgas_utm(lon, lat, esperado):
    assert c.epsg_sirgas_utm(lon, lat) == esperado


@pytest.mark.parametrize("lon, lat", [(-51.76, -16.25), (-60.67, 2.82), (-72.5, -8.0), (-35.0, -5.0)])
def test_epsg_sirgas_utm_confere_com_base_epsg(lon, lat):
    """O código devolvido tem que ser de fato a zona SIRGAS 2000 / UTM certa."""
    from pyproj import CRS
    epsg = c.epsg_sirgas_utm(lon, lat)
    zona = int((lon + 180) // 6) + 1
    hemisferio = "S" if lat < 0 else "N"
    assert CRS.from_epsg(epsg).name == f"SIRGAS 2000 / UTM zone {zona}{hemisferio}"


@pytest.mark.parametrize("lon, lat", [(0.0, -10.0), (10.0, 45.0), (-100.0, 40.0), (-40.0, 5.0)])
def test_epsg_sirgas_utm_fora_do_brasil(lon, lat):
    with pytest.raises(ValueError):
        c.epsg_sirgas_utm(lon, lat)


def test_area_poligono_quadrado_e_retangulo():
    assert c.area_poligono_m2([(0, 0), (1, 0), (1, 1), (0, 1)]) == pytest.approx(1.0)
    assert c.area_poligono_m2([(0, 0), (100, 0), (100, 200), (0, 200)]) == pytest.approx(20_000.0)


def test_area_poligono_independe_do_sentido_e_do_fechamento():
    anti_horario = [(0, 0), (4, 0), (4, 3), (0, 3)]
    horario = list(reversed(anti_horario))
    fechado = anti_horario + [anti_horario[0]]
    assert c.area_poligono_m2(anti_horario) == pytest.approx(12.0)
    assert c.area_poligono_m2(horario) == pytest.approx(12.0)
    assert c.area_poligono_m2(fechado) == pytest.approx(12.0)


def test_area_poligono_triangulo_e_degenerados():
    assert c.area_poligono_m2([(0, 0), (10, 0), (0, 6)]) == pytest.approx(30.0)
    assert c.area_poligono_m2([]) == 0.0
    assert c.area_poligono_m2([(0, 0), (1, 1)]) == 0.0
    assert c.area_poligono_m2([(0, 0), (1, 1), (2, 2)]) == pytest.approx(0.0)  # colineares


def test_area_poligono_confere_com_shapely():
    from shapely.geometry import Polygon
    # coordenadas UTM grandes (como as reais), em forma de "L" (não convexo)
    x0, y0 = 600_000.0, 8_200_000.0
    pts = [(x0, y0), (x0 + 900, y0), (x0 + 900, y0 + 300), (x0 + 400, y0 + 300),
           (x0 + 400, y0 + 1100), (x0, y0 + 1100)]
    assert c.area_poligono_m2(pts) == pytest.approx(Polygon(pts).area, rel=1e-12)


def test_conversoes_de_area():
    assert c.m2_para_ha(10_000) == pytest.approx(1.0)
    assert c.m2_para_ha(5_256_030) == pytest.approx(525.603)
    assert c.ALQUEIRE_GOIANO_M2 == 48_400.0
    assert c.m2_para_alqueires(48_400) == pytest.approx(1.0)
    assert c.m2_para_alqueires(4.84 * 10_000) == pytest.approx(1.0)  # 1 alqueire goiano = 4,84 ha
    assert c.m2_para_alqueires(5_256_030) == pytest.approx(108.596, abs=1e-3)


# ---------------------------------------------------------------------------
# Sentinel-2: harmonização, máscara de nuvem e NDVI
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("baseline, esperado", [
    ("04.00", True), ("05.09", True), ("05.11", True), (4.0, True), (4, True),
    ("03.01", False), ("02.14", False), (3.99, False),
])
def test_s2_precisa_harmonizar_pela_baseline(baseline, esperado):
    assert c.s2_precisa_harmonizar(baseline) is esperado


def test_s2_precisa_harmonizar_baseline_tem_prioridade_sobre_a_data():
    assert c.s2_precisa_harmonizar("04.00", dt.date(2021, 6, 1)) is True
    assert c.s2_precisa_harmonizar("03.01", dt.date(2023, 6, 1)) is False


def test_s2_precisa_harmonizar_sem_baseline_usa_a_data():
    assert c.s2_precisa_harmonizar(None, dt.date(2022, 1, 25)) is True
    assert c.s2_precisa_harmonizar(None, dt.date(2022, 1, 24)) is False
    assert c.s2_precisa_harmonizar("", dt.date(2024, 1, 1)) is True
    assert c.s2_precisa_harmonizar("nao-numerica", dt.date(2023, 1, 1)) is True
    assert c.s2_precisa_harmonizar("nao-numerica", dt.date(2020, 1, 1)) is False
    assert c.s2_precisa_harmonizar(None) is False
    assert c.s2_precisa_harmonizar("nao-numerica") is False


def test_s2_harmonizar_com_offset():
    dn = np.array([[0, 500, 1000, 1500, 11000]], dtype=np.uint16)
    r = c.s2_harmonizar(dn, aplicar_offset=True)
    assert r.dtype == np.float32
    assert np.isnan(r[0, 0])                      # DN 0 = sem dado
    assert r[0, 1] == pytest.approx(0.0)          # abaixo do offset: corta em 0
    assert r[0, 2] == pytest.approx(0.0)
    assert r[0, 3] == pytest.approx(0.05)
    assert r[0, 4] == pytest.approx(1.0)


def test_s2_harmonizar_sem_offset():
    dn = np.array([[0, 1000, 1500, 11000]], dtype=np.uint16)
    r = c.s2_harmonizar(dn, aplicar_offset=False)
    assert np.isnan(r[0, 0])
    np.testing.assert_allclose(r[0, 1:], [0.1, 0.15, 1.1], rtol=1e-6)


def test_s2_harmonizar_nao_altera_a_entrada():
    dn = np.array([[0, 2000]], dtype=np.uint16)
    copia = dn.copy()
    c.s2_harmonizar(dn, True)
    np.testing.assert_array_equal(dn, copia)


def test_mascara_scl():
    scl = np.arange(12, dtype=np.uint8).reshape(3, 4)
    m = c.mascara_scl(scl, [4, 5, 6])
    assert m.dtype == bool
    assert m.sum() == 3
    assert m.ravel().tolist() == [v in (4, 5, 6) for v in range(12)]
    # aceita conjunto/tupla e lista vazia
    assert c.mascara_scl(scl, {4, 5, 6, 2, 7}).sum() == 5
    assert not c.mascara_scl(scl, []).any()


def test_ndvi_valores_conhecidos():
    nir = np.array([[0.5, 0.3, 0.4, 0.2]], dtype=np.float32)
    red = np.array([[0.1, 0.3, 0.2, 0.6]], dtype=np.float32)
    v = c.ndvi(nir, red)
    np.testing.assert_allclose(v[0], [0.4 / 0.6, 0.0, 0.2 / 0.6, -0.4 / 0.8], rtol=1e-6)


def test_ndvi_divisao_por_zero_e_soma_negativa_viram_nan_sem_avisos():
    nir = np.array([[0.0, 0.1, -0.3, np.nan]], dtype=np.float32)
    red = np.array([[0.0, -0.1, 0.1, 0.2]], dtype=np.float32)
    with warnings.catch_warnings():
        warnings.simplefilter("error")  # qualquer RuntimeWarning faz o teste falhar
        v = c.ndvi(nir, red)
    assert np.isnan(v).all()


def test_ndvi_limitado_entre_menos_um_e_um():
    # reflectância levemente negativa (acontece após correção atmosférica)
    nir = np.array([[0.5, -0.01]], dtype=np.float32)
    red = np.array([[-0.1, 0.5]], dtype=np.float32)
    v = c.ndvi(nir, red)
    assert v[0, 0] == pytest.approx(1.0)
    assert v[0, 1] == pytest.approx(-1.0)


def test_ndvi_aceita_inteiros():
    v = c.ndvi(np.array([3000, 0], dtype=np.uint16), np.array([1000, 0], dtype=np.uint16))
    assert v[0] == pytest.approx(0.5)
    assert np.isnan(v[1])


# ---------------------------------------------------------------------------
# Landsat
# ---------------------------------------------------------------------------

def test_landsat_reflectancia():
    dn = np.array([0, 7273, 10_000, 43_636], dtype=np.uint16)
    r = c.landsat_reflectancia(dn)
    assert np.isnan(r[0])
    np.testing.assert_allclose(r[1:], [7273 * 2.75e-5 - 0.2, 0.075, 43_636 * 2.75e-5 - 0.2], atol=1e-6)


def test_landsat_mascara_limpa_bits_0_a_4():
    qa = np.array([
        0,        # nada marcado
        21824,    # Landsat 8 "limpo" típico (bits 6, 8, 10, 12, 14)
        5440,     # Landsat 5/7 "limpo" típico (bits 6, 8, 10, 12)
        1,        # bit 0: preenchimento
        2,        # bit 1: nuvem dilatada
        4,        # bit 2: cirrus
        8,        # bit 3: nuvem
        16,       # bit 4: sombra de nuvem
        32,       # bit 5: neve (não é descartada por esta máscara)
        64,       # bit 6: céu limpo
        128,      # bit 7: água
        22280,    # Landsat 8 nuvem com alta confiança (bit 3 ligado)
        21824 | 16,
    ], dtype=np.uint16)
    esperado = [True, True, True, False, False, False, False, False, True, True, True, False, False]
    assert c.landsat_mascara_limpa(qa).tolist() == esperado


def test_harmonizar_tm_etm_para_oli():
    sr = np.array([0.0, 0.1, np.nan], dtype=np.float32)
    for banda, (a, b) in c.ROY_ETM_PARA_OLI.items():
        r = c.harmonizar_tm_etm_para_oli(banda, sr)
        np.testing.assert_allclose(r[:2], [b, 0.1 * a + b], rtol=1e-6)
        assert np.isnan(r[2])
    assert set(c.ROY_ETM_PARA_OLI) == {"blue", "green", "red", "nir08"}
    np.testing.assert_allclose(c.harmonizar_tm_etm_para_oli("red", np.array([0.2])), [0.2 * 0.9047 + 0.0061])
    with pytest.raises(KeyError):
        c.harmonizar_tm_etm_para_oli("swir16", sr)


# ---------------------------------------------------------------------------
# Esticamento de cor
# ---------------------------------------------------------------------------

def test_esticar_rgb_linear():
    # (3, 1, 5): as três bandas iguais
    linha = np.array([-0.1, 0.0, 0.1, 0.2, 0.3], dtype=np.float32)
    rgb = np.stack([linha, linha, linha])[:, np.newaxis, :]
    img, valido = c.esticar_rgb(rgb, 0.0, 0.2, gama=1.0)
    assert img.shape == (1, 5, 3)
    assert img.dtype == np.uint8
    assert valido.all()
    assert img[0, :, 0].tolist() == [0, 0, 128, 255, 255]


def test_esticar_rgb_gama_clareia_os_tons_medios():
    rgb = np.full((3, 1, 1), 0.25, dtype=np.float32)
    img1, _ = c.esticar_rgb(rgb, 0.0, 1.0, gama=1.0)
    img2, _ = c.esticar_rgb(rgb, 0.0, 1.0, gama=2.0)
    assert img1[0, 0, 0] == 64          # 0,25 * 255
    assert img2[0, 0, 0] == 128         # raiz(0,25) = 0,5


def test_esticar_rgb_nan_em_qualquer_banda_invalida_o_pixel():
    rgb = np.full((3, 2, 2), 0.1, dtype=np.float32)
    rgb[1, 0, 1] = np.nan
    img, valido = c.esticar_rgb(rgb, 0.0, 0.2)
    assert valido.tolist() == [[True, False], [True, True]]
    assert img[0, 1].tolist() == [0, 0, 0]
    assert img[0, 0].tolist() == [128, 128, 128]


def test_esticar_rgb_mesmo_esticamento_para_imagens_diferentes():
    """O esticamento é fixo (não depende do conteúdo): o mesmo valor vira a mesma cor."""
    a = np.full((3, 1, 1), 0.08, dtype=np.float32)
    b = np.concatenate([a, np.full((3, 1, 1), 0.5, dtype=np.float32)], axis=2)
    img_a, _ = c.esticar_rgb(a, 0.0, 0.16, 1.25)
    img_b, _ = c.esticar_rgb(b, 0.0, 0.16, 1.25)
    assert img_a[0, 0].tolist() == img_b[0, 0].tolist()


# ---------------------------------------------------------------------------
# Radar: dB, filtro e limiar de água
# ---------------------------------------------------------------------------

def test_linear_para_db():
    x = np.array([1.0, 10.0, 0.1, 0.01, 0.0, -1.0, np.nan], dtype=np.float32)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        d = c.linear_para_db(x)
    np.testing.assert_allclose(d[:4], [0.0, 10.0, -10.0, -20.0], atol=1e-5)
    assert np.isnan(d[4:]).all()


def test_media_movel_sem_nan():
    x = np.arange(1, 10, dtype=np.float32).reshape(3, 3)
    m = c.media_movel(x, 1)
    assert m.dtype == np.float32
    assert m[1, 1] == pytest.approx(5.0)
    assert m[0, 0] == pytest.approx((1 + 2 + 4 + 5) / 4)      # borda: só os vizinhos existentes
    assert m[0, 1] == pytest.approx((1 + 2 + 3 + 4 + 5 + 6) / 6)
    assert m[2, 2] == pytest.approx((5 + 6 + 8 + 9) / 4)


def test_media_movel_ignora_nan():
    x = np.arange(1, 10, dtype=np.float32).reshape(3, 3)
    x[1, 1] = np.nan
    m = c.media_movel(x, 1)
    assert np.isnan(m[1, 1])                                    # sem dado continua sem dado
    assert m[0, 0] == pytest.approx((1 + 2 + 4) / 3)            # o NaN não entra na média
    assert m[0, 1] == pytest.approx((1 + 2 + 3 + 4 + 6) / 5)
    assert np.isfinite(np.delete(m.ravel(), 4)).all()


def test_media_movel_constante_e_raio_zero():
    x = np.full((5, 6), -15.0, dtype=np.float32)
    x[2, 3] = np.nan
    m = c.media_movel(x, 2)
    assert np.nanmax(np.abs(m + 15.0)) < 1e-6
    y = np.random.default_rng(0).normal(size=(4, 4)).astype(np.float32)
    np.testing.assert_allclose(c.media_movel(y, 0), y, rtol=1e-6)


def test_limiar_otsu_bimodal():
    rng = np.random.default_rng(42)
    agua = rng.normal(-22.0, 1.5, 5000)
    terra = rng.normal(-9.0, 1.5, 5000)
    valores = np.concatenate([agua, terra, [np.nan] * 50])
    limiar = c.limiar_otsu(valores)
    assert -19.0 < limiar < -12.0
    assert limiar == pytest.approx(-15.5, abs=1.5)
    # quase toda a água abaixo do limiar e quase toda a terra acima
    assert (agua < limiar).mean() > 0.99
    assert (terra >= limiar).mean() > 0.99


def test_limiar_otsu_classes_desequilibradas():
    rng = np.random.default_rng(7)
    valores = np.concatenate([rng.normal(-22.0, 1.0, 500), rng.normal(-9.0, 1.5, 9500)])
    limiar = c.limiar_otsu(valores)
    assert -20.0 < limiar < -12.0


def test_limiar_otsu_poucos_valores():
    with pytest.raises(ValueError):
        c.limiar_otsu(np.array([1.0, 2.0, np.nan]))
    with pytest.raises(ValueError):
        c.limiar_otsu(np.full(100, np.nan))


def test_classificar_agua():
    db = np.array([[-25.0, -18.0, -17.9, -10.0, np.nan]], dtype=np.float32)
    r = c.classificar_agua(db, -18.0)
    assert r.dtype == np.uint8
    assert r.tolist() == [[1, 0, 0, 0, 255]]   # estritamente abaixo do limiar = água


# ---------------------------------------------------------------------------
# Datas
# ---------------------------------------------------------------------------

def test_meses_entre():
    assert c.meses_entre("2023-11", "2024-02") == ["2023-11", "2023-12", "2024-01", "2024-02"]
    assert c.meses_entre("2024-05", "2024-05") == ["2024-05"]
    assert c.meses_entre("2024-06", "2024-05") == []
    assert len(c.meses_entre("2017-01", "2026-11")) == 9 * 12 + 11


@pytest.mark.parametrize("hoje, esperado", [
    (dt.date(2026, 12, 4), "2026-11"),
    (dt.date(2027, 1, 1), "2026-12"),
    (dt.date(2024, 3, 31), "2024-02"),
    (dt.date(2024, 3, 1), "2024-02"),
])
def test_ultimo_mes_completo(hoje, esperado):
    assert c.ultimo_mes_completo(hoje) == esperado


def test_ultimo_mes_completo_sem_argumento_usa_hoje():
    m = c.ultimo_mes_completo()
    assert len(m) == 7 and m[4] == "-"
    assert m < dt.date.today().isoformat()[:7]


@pytest.mark.parametrize("mes, esperado", [
    ("2024-02", "2024-02-29"),   # bissexto
    ("2023-02", "2023-02-28"),
    ("1900-02", "1900-02-28"),   # 1900 não é bissexto
    ("2000-02", "2000-02-29"),
    ("2025-04", "2025-04-30"),
    ("2025-12", "2025-12-31"),
    ("2025-01", "2025-01-31"),
])
def test_fim_do_mes(mes, esperado):
    assert c.fim_do_mes(mes) == esperado


# ---------------------------------------------------------------------------
# KML
# ---------------------------------------------------------------------------

KML_MINIMO = """<?xml version="1.0" encoding="UTF-8"?>
<kml xmlns="http://www.opengis.net/kml/2.2">
  <Document>
    <name>teste</name>
    <Placemark>
      <name> Área de teste </name>
      <Polygon>
        <outerBoundaryIs><LinearRing><coordinates>
          -51.70,-16.20,0 -51.69,-16.20,0
          -51.69,-16.19,0 -51.70,-16.19,0 -51.70,-16.20,0
        </coordinates></LinearRing></outerBoundaryIs>
        <innerBoundaryIs><LinearRing><coordinates>-51.698,-16.198 -51.697,-16.198 -51.697,-16.197 -51.698,-16.198</coordinates></LinearRing></innerBoundaryIs>
      </Polygon>
    </Placemark>
    <Placemark>
      <MultiGeometry>
        <Polygon><outerBoundaryIs><LinearRing><coordinates>0,0 1,0 1,1 0,0</coordinates></LinearRing></outerBoundaryIs></Polygon>
        <Polygon><outerBoundaryIs><LinearRing><coordinates>2,2 3,2 3,3 2,2</coordinates></LinearRing></outerBoundaryIs></Polygon>
      </MultiGeometry>
    </Placemark>
    <Placemark>
      <name>Só um ponto</name>
      <Point><coordinates>-51.7,-16.2,0</coordinates></Point>
    </Placemark>
  </Document>
</kml>
"""


def test_ler_kml_poligonos(tmp_path):
    arquivo = tmp_path / "teste.kml"
    arquivo.write_text(KML_MINIMO, encoding="utf-8")
    pols = c.ler_kml_poligonos(arquivo)
    assert len(pols) == 3                       # 1 polígono + 2 do MultiGeometry; o ponto é ignorado

    p = pols[0]
    assert p["nome"] == "Área de teste"         # nome sem espaços em volta
    assert len(p["aneis"]) == 2                 # anel externo + 1 buraco
    externo, buraco = p["aneis"]
    assert len(externo) == 5
    assert externo[0] == (-51.70, -16.20)       # (lon, lat), altitude descartada
    assert externo[2] == (-51.69, -16.19)
    assert buraco[0] == (-51.698, -16.198)      # coordenadas sem altitude também funcionam
    assert all(isinstance(v, float) for pt in externo for v in pt)

    assert pols[1]["nome"] == "" and pols[2]["nome"] == ""
    assert pols[1]["aneis"] == [[(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 0.0)]]
    assert pols[2]["aneis"][0][1] == (3.0, 2.0)


def test_ler_kml_sem_poligonos(tmp_path):
    arquivo = tmp_path / "vazio.kml"
    arquivo.write_text('<kml xmlns="http://www.opengis.net/kml/2.2"><Document/></kml>', encoding="utf-8")
    assert c.ler_kml_poligonos(arquivo) == []
