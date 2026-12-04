"""Etapa 'estatisticas_pastos': vigor (NDVI) por pasto e por mês, média histórica do mesmo
mês, desvio e ranking.

Sem dados/entrada/pastos.geojson, a fazenda inteira vira um único "pasto".

Saída: dados/cache/estatisticas/pastos.json e pastos_lonlat.geojson
"""
from __future__ import annotations

import logging
import re
import unicodedata

import numpy as np
import yaml

from pipeline import comum as c

log = logging.getLogger("pipeline.estatisticas")

MIN_VALIDO_PASTO_PCT = 50.0


def identificador(nome: str) -> str:
    s = unicodedata.normalize("NFKD", nome).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-") or "pasto"


def estatisticas_valores(v: np.ndarray) -> dict:
    """Média, p10, p90 e % válido de um conjunto de pixels (NaN = sem dado)."""
    total = v.size
    ok = v[np.isfinite(v)]
    valido = 100.0 * ok.size / total if total else 0.0
    if ok.size == 0:
        return {"media": None, "p10": None, "p90": None, "valido_pct": round(valido, 1)}
    return {"media": round(float(ok.mean()), 4), "p10": round(float(np.percentile(ok, 10)), 4),
            "p90": round(float(np.percentile(ok, 90)), 4), "valido_pct": round(valido, 1)}


def climatologia(serie: list[dict], meses_ok: set[str]) -> list[dict]:
    """Média e desvio-padrão do vigor por mês do ano (1-12), só com meses válidos."""
    out = []
    for m in range(1, 13):
        vals = [s["media"] for s in serie
                if s["media"] is not None and int(s["mes"][5:7]) == m and s["mes"] in meses_ok
                and s["valido_pct"] >= MIN_VALIDO_PASTO_PCT]
        out.append({"mes": m, "media": round(float(np.mean(vals)), 4) if vals else None,
                    "dp": round(float(np.std(vals)), 4) if len(vals) > 1 else None, "n": len(vals)})
    return out


def carregar_pastos(geom_lonlat, geom_utm, epsg: int) -> tuple[list[dict], bool]:
    from pyproj import Transformer
    from shapely.geometry import shape
    from shapely.ops import transform as sh_transform

    info_yaml = {}
    caminho_yaml = c.ENTRADA / "pastos.yaml"
    if caminho_yaml.exists():
        for p in yaml.safe_load(caminho_yaml.read_text(encoding="utf-8")) or []:
            info_yaml[p["nome"]] = p

    caminho = c.ENTRADA / "pastos.geojson"
    if not caminho.exists():
        return [{"id": "fazenda", "nome": "Fazenda inteira", "geom_ll": geom_lonlat, "geom_utm": geom_utm,
                 **{k: v for k, v in info_yaml.get("Fazenda inteira", {}).items() if k != "nome"}}], False

    tr = Transformer.from_crs(4326, epsg, always_xy=True)
    pastos = []
    usados = set()
    for f in c.ler_json(caminho)["features"]:
        nome = (f.get("properties") or {}).get("nome") or f"Pasto {len(pastos) + 1}"
        g = shape(f["geometry"])
        g_utm = sh_transform(tr.transform, g).intersection(geom_utm)
        if g_utm.is_empty:
            log.warning("Pasto '%s' fora do perímetro; ignorado.", nome)
            continue
        pid = identificador(nome)
        while pid in usados:
            pid += "-2"
        usados.add(pid)
        extra = {k: v for k, v in info_yaml.get(nome, {}).items() if k != "nome"}
        pastos.append({"id": pid, "nome": nome, "geom_ll": g, "geom_utm": g_utm, **extra})
    return pastos, True


def executar(cfg: dict, **_) -> None:
    from shapely.geometry import mapping

    grade = c.grade_trabalho(cfg, 10.0)
    geom_ll, geom_utm, epsg = c.carregar_perimetro()
    pastos, divididos = carregar_pastos(geom_ll, geom_utm, epsg)
    indice = c.ler_json(c.CACHE / "sentinel2" / "indice.json", {})
    if not indice:
        raise RuntimeError("Rode antes a etapa 'sentinel2'.")
    meses = sorted(indice)
    meses_ok = {m for m in meses if indice[m]["situacao"] == "ok"}

    masc_fazenda = c.mascara_poligono(grade, geom_utm)
    mascaras = {p["id"]: c.mascara_poligono(grade, p["geom_utm"]) for p in pastos}
    series = {p["id"]: [] for p in pastos}
    serie_fazenda = []
    for mes in meses:
        a = c.ler_tif(c.CACHE / "sentinel2" / f"ndvi_{mes}.tif")
        serie_fazenda.append({"mes": mes, **estatisticas_valores(a[masc_fazenda])})
        for p in pastos:
            series[p["id"]].append({"mes": mes, **estatisticas_valores(a[mascaras[p["id"]]])})

    ranking = {}
    for i, mes in enumerate(meses):
        if mes not in meses_ok:
            continue
        com_dado = [(p["id"], series[p["id"]][i]["media"]) for p in pastos
                    if series[p["id"]][i]["media"] is not None
                    and series[p["id"]][i]["valido_pct"] >= MIN_VALIDO_PASTO_PCT]
        ranking[mes] = [pid for pid, _ in sorted(com_dado, key=lambda x: -x[1])]

    saida_pastos = []
    for p in pastos:
        area = p["geom_utm"].area
        saida_pastos.append({
            "id": p["id"], "nome": p["nome"],
            "capim": p.get("capim"), "observacoes": p.get("observacoes"), "reformas": p.get("reformas") or [],
            "area_ha": round(c.m2_para_ha(area), 2), "area_alqueires": round(c.m2_para_alqueires(area), 2),
            "serie": series[p["id"]],
            "climatologia": climatologia(series[p["id"]], meses_ok),
        })
    dados = {
        "divididos": divididos,
        "min_valido_pasto_pct": MIN_VALIDO_PASTO_PCT,
        "fazenda": {"serie": serie_fazenda, "climatologia": climatologia(serie_fazenda, meses_ok)},
        "pastos": saida_pastos,
        "ranking": ranking,
    }
    pasta = c.pasta_cache("estatisticas")
    c.salvar_json(pasta / "pastos.json", dados)
    c.salvar_json(pasta / "pastos_lonlat.geojson", {
        "type": "FeatureCollection",
        "features": [{"type": "Feature", "properties": {"id": p["id"], "nome": p["nome"]},
                      "geometry": mapping(p["geom_ll"])} for p in pastos],
    })
    log.info("%d pasto(s), %d meses (%d com dados)", len(pastos), len(meses), len(meses_ok))
