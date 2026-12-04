"""Testes das funções puras (sem rede) das etapas do pipeline."""
from __future__ import annotations

import datetime as dt

import numpy as np
import pytest

from pipeline.etapas import alagamento, estatisticas_pastos, landsat_historico, relevo


# ---------------------------------------------------------------------------
# alagamento
# ---------------------------------------------------------------------------

LIMITES = {"as_vezes": 0.05, "sempre": 0.30, "permanente": 0.50}


def test_classificar_frequencia():
    A = alagamento
    freq_chuva = np.array([np.nan, 0.0, 0.04, 0.05, 0.29, 0.30, 0.90, 0.10, 0.0], dtype=np.float32)
    freq_seca = np.array([np.nan, 0.0, 0.00, 0.00, 0.00, 0.00, 0.60, np.nan, 0.50], dtype=np.float32)
    r = A.classificar_frequencia(freq_chuva, freq_seca, LIMITES)
    assert r.dtype == np.uint8
    assert r.tolist() == [
        0,              # sem dado
        A.NUNCA,
        A.NUNCA,        # abaixo de 5%
        A.AS_VEZES,     # exatamente 5%
        A.AS_VEZES,
        A.SEMPRE,       # exatamente 30%
        A.PERMANENTE,   # água também na seca
        A.AS_VEZES,     # sem dado na seca: fica pela chuva
        A.PERMANENTE,   # exatamente 50% na seca
    ]


def test_classificar_frequencia_preserva_forma_2d():
    fc = np.zeros((3, 4), dtype=np.float32)
    fs = np.zeros((3, 4), dtype=np.float32)
    fc[0, 0] = 0.5
    r = alagamento.classificar_frequencia(fc, fs, LIMITES)
    assert r.shape == (3, 4)
    assert r[0, 0] == alagamento.SEMPRE
    assert (r.ravel()[1:] == alagamento.NUNCA).all()


def test_classes_tem_nome_em_portugues():
    A = alagamento
    assert set(A.CLASSES) == {A.NUNCA, A.AS_VEZES, A.SEMPRE, A.PERMANENTE}
    assert 0 not in A.CLASSES  # 0 é o "sem dado" (nodata) do classes.tif


def _d(s: str) -> dt.date:
    return dt.date.fromisoformat(s)


def test_agrupar_eventos_junta_passagens_proximas():
    datas = [_d("2020-01-01"), _d("2020-01-13"), _d("2020-01-25"), _d("2020-02-06"),
             _d("2020-04-01"), _d("2020-04-13")]
    pcts = [5.0, 10.123, 1.0, 3.0, 4.0, None]
    eventos = alagamento.agrupar_eventos(datas, pcts, min_pct=2.0)
    assert eventos == [
        {"inicio": "2020-01-01", "fim": "2020-02-06", "pico_data": "2020-01-13",
         "pico_pct": 10.12, "passagens": 3},
        {"inicio": "2020-04-01", "fim": "2020-04-01", "pico_data": "2020-04-01",
         "pico_pct": 4.0, "passagens": 1},
    ]


def test_agrupar_eventos_limite_do_intervalo():
    datas = [_d("2021-01-01"), _d("2021-01-31"), _d("2021-03-03")]
    eventos = alagamento.agrupar_eventos(datas, [3.0, 3.0, 3.0], min_pct=2.0, intervalo_dias=30)
    # 01/01 -> 31/01: 30 dias (junta); 31/01 -> 03/03: 31 dias (separa)
    assert [(e["inicio"], e["fim"], e["passagens"]) for e in eventos] == [
        ("2021-01-01", "2021-01-31", 2), ("2021-03-03", "2021-03-03", 1)]


def test_agrupar_eventos_minimo_inclusivo_e_vazio():
    assert alagamento.agrupar_eventos([], [], 2.0) == []
    assert alagamento.agrupar_eventos([_d("2022-12-01")], [1.99], 2.0) == []
    ev = alagamento.agrupar_eventos([_d("2022-12-01")], [2.0], 2.0)
    assert len(ev) == 1 and ev[0]["pico_pct"] == 2.0


def test_agrupar_eventos_pico_fica_no_maior_valor():
    datas = [_d("2023-01-01"), _d("2023-01-10"), _d("2023-01-20")]
    ev = alagamento.agrupar_eventos(datas, [8.0, 3.0, 8.0], 2.0)
    assert len(ev) == 1
    assert ev[0]["pico_data"] == "2023-01-01"   # empate: mantém o primeiro
    assert ev[0]["fim"] == "2023-01-20"


# ---------------------------------------------------------------------------
# estatisticas_pastos
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("nome, esperado", [
    ("Pasto da Baixada", "pasto-da-baixada"),
    ("  Capão  Grande!! ", "capao-grande"),
    ("Açude / Represa", "acude-represa"),
    ("MANGUEIRA", "mangueira"),
    ("Pasto 3", "pasto-3"),
    ("Retiro_do_Zé", "retiro-do-ze"),
    ("", "pasto"),
    ("!!!", "pasto"),
])
def test_identificador(nome, esperado):
    assert estatisticas_pastos.identificador(nome) == esperado


def test_estatisticas_valores():
    v = np.array([np.nan, 0.2, 0.4, 0.6, 0.8])
    r = estatisticas_pastos.estatisticas_valores(v)
    assert r["media"] == pytest.approx(0.5)
    assert r["p10"] == pytest.approx(0.26)
    assert r["p90"] == pytest.approx(0.74)
    assert r["valido_pct"] == 80.0
    assert isinstance(r["media"], float)


def test_estatisticas_valores_sem_dados():
    vazio = estatisticas_pastos.estatisticas_valores(np.array([], dtype=np.float32))
    assert vazio == {"media": None, "p10": None, "p90": None, "valido_pct": 0.0}
    tudo_nan = estatisticas_pastos.estatisticas_valores(np.full(10, np.nan))
    assert tudo_nan == {"media": None, "p10": None, "p90": None, "valido_pct": 0.0}


def test_estatisticas_valores_matriz_e_arredondamento():
    v = np.array([[1 / 3, 1 / 3], [1 / 3, np.nan]], dtype=np.float32)
    r = estatisticas_pastos.estatisticas_valores(v)
    assert r["media"] == 0.3333
    assert r["valido_pct"] == 75.0


def _ponto(mes, media, valido=90.0):
    return {"mes": mes, "media": media, "valido_pct": valido}


def test_climatologia():
    serie = [
        _ponto("2020-01", 0.5),
        _ponto("2021-01", 0.7),
        _ponto("2022-01", 0.9),          # mês fora de meses_ok (ex.: "sem dados" na fazenda)
        _ponto("2023-01", 0.1, 40.0),    # pasto com pouca área válida: não entra
        _ponto("2024-01", None),
        _ponto("2020-02", 0.3),
    ]
    meses_ok = {"2020-01", "2021-01", "2023-01", "2024-01", "2020-02"}
    clim = estatisticas_pastos.climatologia(serie, meses_ok)
    assert [x["mes"] for x in clim] == list(range(1, 13))
    assert clim[0] == {"mes": 1, "media": 0.6, "dp": 0.1, "n": 2}
    assert clim[1] == {"mes": 2, "media": 0.3, "dp": None, "n": 1}
    for x in clim[2:]:
        assert x == {"mes": x["mes"], "media": None, "dp": None, "n": 0}


def test_climatologia_limite_de_valido():
    minimo = estatisticas_pastos.MIN_VALIDO_PASTO_PCT
    serie = [_ponto("2020-07", 0.4, minimo), _ponto("2021-07", 0.6, minimo - 0.1)]
    clim = estatisticas_pastos.climatologia(serie, {"2020-07", "2021-07"})
    assert clim[6]["n"] == 1 and clim[6]["media"] == 0.4


# ---------------------------------------------------------------------------
# landsat_historico
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("ano, esperado", [
    (1985, ["landsat-4", "landsat-5"]),
    (1998, ["landsat-4", "landsat-5"]),
    (1999, ["landsat-5", "landsat-7"]),
    (2003, ["landsat-5", "landsat-7"]),
    (2011, ["landsat-5", "landsat-7"]),
    (2012, ["landsat-7"]),               # só o Landsat 7 (com faixas falhadas)
    (2013, ["landsat-8", "landsat-9"]),
    (2025, ["landsat-8", "landsat-9"]),
])
def test_plataformas_do_ano(ano, esperado):
    assert landsat_historico.plataformas_do_ano(ano) == esperado


def test_plataformas_cobrem_todos_os_anos():
    for ano in range(1985, 2031):
        plats = landsat_historico.plataformas_do_ano(ano)
        assert plats and all(p.startswith("landsat-") for p in plats)


# ---------------------------------------------------------------------------
# relevo
# ---------------------------------------------------------------------------

def test_sombreamento_plano_e_constante():
    dem = np.full((20, 30), 520.0)
    s = relevo.sombreamento(dem, 30.0)
    assert s.shape == dem.shape
    assert s.dtype == np.float32
    # superfície plana: só depende da altura do sol -> sen(45°)
    np.testing.assert_allclose(s, np.sin(np.radians(45.0)), rtol=1e-6)
    np.testing.assert_allclose(relevo.sombreamento(dem, 30.0, altitude=90.0), 1.0, rtol=1e-6)
    np.testing.assert_allclose(relevo.sombreamento(dem, 30.0, altitude=30.0), 0.5, rtol=1e-6)
    # o exagero vertical não muda nada numa superfície plana
    np.testing.assert_allclose(relevo.sombreamento(dem, 30.0, exagero=3.0), s, rtol=1e-6)


def test_sombreamento_entre_zero_e_um():
    rng = np.random.default_rng(1)
    dem = np.cumsum(rng.normal(0, 5, (40, 40)), axis=0)
    s = relevo.sombreamento(dem, 30.0, exagero=3.0)
    assert np.isfinite(s).all()
    assert s.min() >= 0.0 and s.max() <= 1.0


def test_sombreamento_rampa_muito_suave_fica_quase_igual_ao_plano():
    _, col = np.mgrid[0:15, 0:15].astype(float)
    suave = relevo.sombreamento(col * 0.001, 30.0)
    np.testing.assert_allclose(suave, np.sin(np.radians(45.0)), atol=1e-3)


def _rampa(sobe_para: str, n: int = 21, res: float = 30.0, inclinacao: float = 0.5) -> np.ndarray:
    """Superfície inclinada. A linha 0 da matriz é o NORTE (como nos GeoTIFFs do pipeline,
    em que a grade começa em ymax) e a coluna 0 é o OESTE."""
    lin, col = np.mgrid[0:n, 0:n].astype(float)
    norte, leste = -lin * res, col * res          # coordenadas: norte cresce para cima
    direcoes = {"N": norte, "S": -norte, "L": leste, "O": -leste,
                "NO": norte - leste, "SE": leste - norte}
    return inclinacao * direcoes[sobe_para]


def test_sombreamento_encosta_virada_para_o_sol_e_mais_clara():
    """Com o sol a noroeste (azimute 315°), a encosta virada para noroeste (o terreno sobe
    para sudeste) tem que ficar mais clara que o plano, e a virada para sudeste mais escura."""
    plano = float(np.sin(np.radians(45.0)))
    meio = (10, 10)
    virada_no = relevo.sombreamento(_rampa("SE"), 30.0)[meio]   # sobe para SE = face para NO
    virada_se = relevo.sombreamento(_rampa("NO"), 30.0)[meio]   # sobe para NO = face para SE
    virada_n = relevo.sombreamento(_rampa("S"), 30.0)[meio]     # sobe para S = face para N
    virada_s = relevo.sombreamento(_rampa("N"), 30.0)[meio]
    assert virada_no > plano > virada_se
    assert virada_n > plano > virada_s


def test_sombreamento_girar_o_sol_180_graus_inverte_claro_e_escuro():
    """Girar o sol 180° troca as encostas claras e escuras (vale com ou sem o bug)."""
    dem = _rampa("L", inclinacao=0.5)
    a = float(relevo.sombreamento(dem, 30.0, azimute=315.0)[10, 10])
    b = float(relevo.sombreamento(dem, 30.0, azimute=135.0)[10, 10])
    # parte que não depende do azimute: sen(altura do sol) * cos(declividade)
    fixo = np.sin(np.radians(45.0)) * np.cos(np.arctan(0.5))
    assert (a + b) / 2 == pytest.approx(fixo, abs=1e-6)
    assert abs(a - b) > 0.1


def test_detectar_alagamento_so_na_baixada_e_mais_escuro_que_parte_alta():
    """Alagado = na baixada, bem mais escuro que o normal do pixel, que a parte alta e abaixo do teto."""
    import numpy as np
    from pipeline.etapas.alagamento import detectar_alagamento

    p = {"queda_pixel_db": 3.0, "queda_parte_alta_db": 3.0, "teto_db": -12.0}
    ref_pixel = np.full((1, 4), -9.0)
    baixada = np.array([[True, True, True, False]])
    db = np.array([[-14.0, -11.0, -14.0, -20.0]])
    # 0: alagado; 1: acima do teto; 3: fora da baixada
    assert detectar_alagamento(db, ref_pixel, -9.0, baixada, p).tolist() == [[True, False, True, False]]
    # Se a parte alta também escureceu (solo seco/queimado), não conta como cheia
    assert detectar_alagamento(db, ref_pixel, -12.0, baixada, p).tolist() == [[False, False, False, False]]
    # NaN (sem dado) nunca é água
    db_nan = np.array([[np.nan, -14.0, -14.0, -14.0]])
    assert not detectar_alagamento(db_nan, ref_pixel, -9.0, baixada, p)[0, 0]
