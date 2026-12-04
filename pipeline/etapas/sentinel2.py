"""Etapa 'sentinel2': mosaicos mensais de vigor (NDVI, mediana dos pixels sem nuvem)
de 2017 até o último mês completo, e a imagem recente em cor verdadeira.

Saídas em dados/cache/sentinel2/:
  ndvi_AAAA-MM.tif   NDVI mediano do mês (NaN = sem observação limpa)
  indice.json        por mês: datas usadas, % de pixels válidos, situação
  cor_verdadeira.tif reflectância RGB (x10000) da data limpa mais recente
"""
from __future__ import annotations

import datetime as dt
import logging
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from pipeline import comum as c

log = logging.getLogger("pipeline.sentinel2")


def _data_item(it) -> dt.date:
    return dt.date.fromisoformat(it.properties["datetime"][:10])


def _dedup(itens: list) -> list:
    """Mantém um item por (data, tile), o de processamento mais novo."""
    melhor = {}
    for it in itens:
        chave = (_data_item(it), it.properties.get("s2:mgrs_tile"))
        base = float(it.properties.get("s2:processing_baseline") or 0)
        if chave not in melhor or base > melhor[chave][0]:
            melhor[chave] = (base, it)
    return [v[1] for v in melhor.values()]


def _ler_data(itens_data: list, grade: c.Grade, validos: list[int], masc_aoi: np.ndarray,
              bandas: tuple[str, ...] = ("B04", "B08"), min_frac: float = 0.01):
    """Lê uma data (um ou mais tiles) e devolve (mascara_valida, {banda: reflectancia}, frac_valida).

    A fração válida é medida dentro de masc_aoi.
    """
    valido = np.zeros((grade.altura, grade.largura), dtype=bool)
    usado = np.zeros_like(valido)
    camadas = {b: np.full(valido.shape, np.nan, dtype=np.float32) for b in bandas}
    for it in itens_data:
        scl = c.ler_no_grade(it.assets["SCL"].href, grade, "nearest")
        if scl is None:
            continue
        novo = (scl > 0) & ~usado  # pixels ainda não cobertos por outro tile da mesma data
        ok = novo & c.mascara_scl(scl, validos)
        usado |= scl > 0
        if ok.sum() == 0:
            continue
        aplicar = c.s2_precisa_harmonizar(it.properties.get("s2:processing_baseline"), _data_item(it))
        for b in bandas:
            dn = c.ler_no_grade(it.assets[b].href, grade, "nearest")
            if dn is None:
                ok[:] = False
                break
            r = c.s2_harmonizar(dn, aplicar)
            camadas[b][ok] = r[ok]
        valido |= ok & np.all([np.isfinite(camadas[b]) for b in bandas], axis=0)
    frac = float(valido[masc_aoi].mean()) if masc_aoi.any() else 0.0
    if frac < min_frac:
        return None, None, frac
    return valido, camadas, frac


def executar(cfg: dict, desde: str | None = None, **_) -> None:
    s2 = cfg["sentinel2"]
    grade = c.grade_trabalho(cfg, 10.0)
    _, geom_utm, _ = c.carregar_perimetro()
    masc = c.mascara_poligono(grade, geom_utm)
    validos = list(s2["scl_validos"]) + list(s2.get("scl_extras") or [])
    pasta = c.pasta_cache("sentinel2")
    caminho_indice = pasta / "indice.json"
    indice: dict = c.ler_json(caminho_indice, {})

    ultimo = c.ultimo_mes_completo()
    meses = c.meses_entre(s2["inicio"], ultimo)
    pendentes = [m for m in meses
                 if m not in indice or (desde and m >= desde) or not (pasta / f"ndvi_{m}.tif").exists()]
    log.info("Sentinel-2: %d meses na série, %d a processar", len(meses), len(pendentes))

    cliente = c.cliente_stac(cfg)
    aoi = c.aoi_lonlat(grade)
    por_ano = defaultdict(list)
    for m in pendentes:
        por_ano[m[:4]].append(m)

    for ano, meses_ano in sorted(por_ano.items()):
        inicio, fim = f"{meses_ano[0]}-01", c.fim_do_mes(meses_ano[-1])
        itens = c.buscar_itens(cliente, s2["colecao"], aoi, inicio, fim,
                               query={"eo:cloud_cover": {"lt": s2["max_nuvem_cena_pct"]}})
        itens = _dedup(itens)
        log.info("%s: %d cenas encontradas", ano, len(itens))
        por_mes = defaultdict(lambda: defaultdict(list))
        for it in itens:
            d = _data_item(it)
            por_mes[f"{d.year:04d}-{d.month:02d}"][d].append(it)
        for mes in meses_ano:
            indice[mes] = _processar_mes(mes, por_mes.get(mes, {}), grade, validos, masc, pasta, cfg)
            c.salvar_json(caminho_indice, indice)

    _cor_verdadeira(cfg, cliente, grade, validos, pasta)


def _processar_mes(mes, datas: dict, grade, validos, masc, pasta, cfg) -> dict:
    s2 = cfg["sentinel2"]
    info = {"mes": mes, "n_cenas": sum(len(v) for v in datas.values()), "datas": [],
            "processado_em": dt.date.today().isoformat()}
    pilha = []
    with ThreadPoolExecutor(max_workers=cfg["stac"]["processos"]) as ex:
        futuros = {d: ex.submit(_ler_data, itens, grade, validos, masc) for d, itens in sorted(datas.items())}
        for d, fut in futuros.items():
            valido, camadas, frac = fut.result()
            info["datas"].append({"data": d.isoformat(), "valido_pct": round(100 * frac, 1)})
            if valido is None:
                continue
            v = c.ndvi(camadas["B08"], camadas["B04"])
            v[~valido] = np.nan
            pilha.append(v)

    if pilha:
        with np.errstate(all="ignore"):
            import warnings
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", RuntimeWarning)
                med = np.nanmedian(np.stack(pilha), axis=0).astype(np.float32)
                n_obs = np.isfinite(np.stack(pilha)).sum(axis=0)
    else:
        med = np.full((grade.altura, grade.largura), np.nan, dtype=np.float32)
        n_obs = np.zeros(med.shape, dtype=int)
    c.salvar_tif(pasta / f"ndvi_{mes}.tif", med, grade, nodata=np.nan)

    valido_pct = 100.0 * float(np.isfinite(med[masc]).mean())
    info["datas_usadas"] = len(pilha)
    info["valido_pct"] = round(valido_pct, 1)
    info["obs_medias"] = round(float(n_obs[masc].mean()), 2)
    if not datas:
        info["situacao"] = "sem imagens"
    elif valido_pct < s2["min_valido_pct"]:
        info["situacao"] = "sem dados"
    else:
        info["situacao"] = "ok"
    log.info("%s: %d datas, %d usadas, %.0f%% válido -> %s", mes, len(datas), len(pilha), valido_pct,
             info["situacao"])
    return info


def _cor_verdadeira(cfg, cliente, grade, validos, pasta) -> None:
    """Procura, de trás para frente, a data mais recente com a área quase toda limpa."""
    s2 = cfg["sentinel2"]
    hoje = dt.date.today()
    inicio = (hoje - dt.timedelta(days=31 * s2["imagem_recente_meses"])).isoformat()
    itens = _dedup(c.buscar_itens(cliente, s2["colecao"], c.aoi_lonlat(grade), inicio, hoje.isoformat(),
                                  query={"eo:cloud_cover": {"lt": 60}}))
    por_data = defaultdict(list)
    for it in itens:
        por_data[_data_item(it)].append(it)
    info_atual = c.ler_json(pasta / "cor_verdadeira.json", {})
    caixa = np.ones((grade.altura, grade.largura), dtype=bool)
    for d in sorted(por_data, reverse=True):
        if info_atual.get("data") == d.isoformat() and (pasta / "cor_verdadeira.tif").exists():
            log.info("Imagem em cor verdadeira já está em dia (%s)", d)
            return
        valido, camadas, frac = _ler_data(por_data[d], grade, validos, caixa, bandas=("B04", "B03", "B02"))
        log.info("cor verdadeira: %s com %.1f%% limpo", d, 100 * frac)
        if valido is None or 100 * frac < s2["imagem_recente_min_valido_pct"]:
            continue
        rgb = np.stack([camadas["B04"], camadas["B03"], camadas["B02"]])
        rgb = np.where(np.isfinite(rgb), np.clip(rgb * 10000, 0, 65535), 0).astype(np.uint16)
        c.salvar_tif(pasta / "cor_verdadeira.tif", rgb, grade, nodata=0)
        c.salvar_json(pasta / "cor_verdadeira.json",
                      {"data": d.isoformat(), "limpo_pct": round(100 * frac, 1),
                       "itens": [it.id for it in por_data[d]]})
        log.info("Imagem recente em cor verdadeira: %s", d)
        return
    log.warning("Nenhuma data limpa nos últimos %d meses; mantendo a anterior.", s2["imagem_recente_meses"])
