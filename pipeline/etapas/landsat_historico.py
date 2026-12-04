"""Etapa 'landsat_historico': um mosaico por ano, de junho a agosto, de 1985 até hoje.

- Landsat 4/5 até 2011, Landsat 7 em 2012 (com faixas falhadas, por isso mediana de várias
  datas) e Landsat 8/9 a partir de 2013.
- TM/ETM+ são harmonizados para OLI (Roy et al., 2016), para não haver salto de cor
  entre os sensores.
- Se junho-agosto não tiver imagem limpa suficiente, tenta incluir as cenas de categoria T2
  e depois amplia a janela para maio-setembro (registrado no índice).

Saídas em dados/cache/landsat/: AAAA.tif (vermelho, verde, azul, infravermelho próximo; reflectância)
e indice.json.
"""
from __future__ import annotations

import datetime as dt
import logging
import warnings
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from pipeline import comum as c

log = logging.getLogger("pipeline.landsat")

BANDAS = ("red", "green", "blue", "nir08")


def plataformas_do_ano(ano: int) -> list[str]:
    if ano >= 2013:
        return ["landsat-8", "landsat-9"]
    if ano == 2012:
        return ["landsat-7"]
    if ano >= 1999:
        return ["landsat-5", "landsat-7"]
    return ["landsat-4", "landsat-5"]


def _ler_item(it, grade: c.Grade, masc: np.ndarray):
    qa = c.ler_no_grade(it.assets["qa_pixel"].href, grade, "nearest")
    if qa is None:
        return None
    limpo = c.landsat_mascara_limpa(qa) & (qa > 0)
    frac = float(limpo[masc].mean())
    if frac < 0.01:
        return {"id": it.id, "frac": frac}
    oli = it.properties.get("platform") in ("landsat-8", "landsat-9")
    camadas = {}
    for b in BANDAS:
        dn = c.ler_no_grade(it.assets[b].href, grade, "nearest")
        if dn is None:
            return {"id": it.id, "frac": 0.0}
        sr = c.landsat_reflectancia(dn)
        if not oli:
            sr = c.harmonizar_tm_etm_para_oli(b, sr)
        sr[~limpo] = np.nan
        camadas[b] = sr
    return {"id": it.id, "frac": frac, "camadas": camadas, "plataforma": it.properties.get("platform"),
            "data": it.properties["datetime"][:10]}


def executar(cfg: dict, desde: str | None = None, **_) -> None:
    ls = cfg["landsat"]
    grade = c.grade_trabalho(cfg, 30.0)
    _, geom_utm, _ = c.carregar_perimetro()
    masc = c.mascara_poligono(grade, geom_utm)
    pasta = c.pasta_cache("landsat")
    caminho_indice = pasta / "indice.json"
    indice: dict = c.ler_json(caminho_indice, {})
    hoje = dt.date.today()
    ultimo_ano = hoje.year if (hoje.month, hoje.day) > (max(ls["meses"]), 31) else hoje.year - 1
    ano_desde = int(desde[:4]) if desde else None

    cliente = c.cliente_stac(cfg)
    aoi = c.aoi_lonlat(grade)
    for ano in range(int(ls["inicio"]), ultimo_ano + 1):
        chave = str(ano)
        if chave in indice and (pasta / f"{ano}.tif").exists() and not (ano_desde and ano >= ano_desde):
            continue
        indice[chave] = _processar_ano(ano, cliente, aoi, grade, masc, pasta, cfg)
        c.salvar_json(caminho_indice, indice)


def _processar_ano(ano, cliente, aoi, grade, masc, pasta, cfg) -> dict:
    ls = cfg["landsat"]
    plats = plataformas_do_ano(ano)
    lidos: dict[str, dict] = {}
    etapas = [
        (ls["meses"], {"T1"}, "junho a agosto"),
        (ls["meses"], {"T1", "T2"}, "junho a agosto (incluindo cenas T2)"),
        (ls["meses_ampliados"], {"T1", "T2"}, "maio a setembro"),
    ]
    resultado = None
    for meses, categorias, rotulo in etapas:
        inicio = f"{ano}-{min(meses):02d}-01"
        fim = c.fim_do_mes(f"{ano}-{max(meses):02d}")
        itens = c.buscar_itens(cliente, ls["colecao"], aoi, inicio, fim,
                               query={"eo:cloud_cover": {"lt": ls["max_nuvem_cena_pct"]}})
        itens = [it for it in itens if it.properties.get("platform") in plats
                 and it.properties.get("landsat:collection_category") in categorias]
        if not itens and ano >= 2013:  # segurança: se faltar L8/9, usa o L7
            itens = [it for it in c.buscar_itens(cliente, ls["colecao"], aoi, inicio, fim)
                     if it.properties.get("platform") == "landsat-7"]
        novos = [it for it in itens if it.id not in lidos]
        with ThreadPoolExecutor(max_workers=cfg["stac"]["processos"]) as ex:
            for r in ex.map(lambda it: _ler_item(it, grade, masc), novos):
                if r is not None:
                    lidos[r["id"]] = r
        usados = [lidos[it.id] for it in itens if it.id in lidos and "camadas" in lidos[it.id]]
        if not usados:
            continue
        mosaico = {}
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            for b in BANDAS:
                mosaico[b] = np.nanmedian(np.stack([u["camadas"][b] for u in usados]), axis=0).astype(np.float32)
        valido = np.all([np.isfinite(mosaico[b]) for b in BANDAS], axis=0)
        valido_pct = 100.0 * float(valido[masc].mean())
        resultado = (mosaico, usados, valido_pct, rotulo, len(itens))
        if valido_pct >= ls["min_valido_pct"]:
            break

    info = {"ano": ano, "processado_em": dt.date.today().isoformat()}
    if resultado is None:
        info.update({"situacao": "sem imagens", "valido_pct": 0.0, "n_cenas": 0, "datas": []})
        log.info("%d: sem imagens", ano)
        return info
    mosaico, usados, valido_pct, rotulo, n_itens = resultado
    arr = np.stack([mosaico[b] for b in BANDAS])
    c.salvar_tif(pasta / f"{ano}.tif", arr, grade, nodata=np.nan)
    sensores = sorted({u["plataforma"] for u in usados})
    ndvi = c.ndvi(mosaico["nir08"], mosaico["red"])
    info.update({
        "situacao": "ok" if valido_pct >= ls["min_valido_pct"] else "parcial",
        "valido_pct": round(valido_pct, 1),
        "janela": rotulo,
        "sensores": [s.replace("landsat-", "Landsat ") for s in sensores],
        "n_cenas": n_itens,
        "datas": sorted(u["data"] for u in usados),
        "ndvi_medio": c.arredondar(np.nanmean(ndvi[masc]) if np.isfinite(ndvi[masc]).any() else None),
    })
    log.info("%d: %s, %d datas, %.0f%% válido (%s)", ano, "/".join(info["sensores"]), len(usados),
             valido_pct, rotulo)
    return info
