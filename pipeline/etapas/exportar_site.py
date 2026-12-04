"""Etapa 'exportar_site': gera as saídas LEVES do site em site/public/dados/.

- Imagens reprojetadas para EPSG:3857 (Web Mercator), todas com a MESMA caixa, cujos
  4 cantos em lon/lat vão no manifesto.json.
- JSONs pequenos com séries, ranking, chuva e alagamento.
- manifesto.json com datas, fontes, situação de cada seção e a data da atualização.
"""
from __future__ import annotations

import datetime as dt
import logging
import math
import shutil

import numpy as np
from PIL import Image, ImageDraw

from pipeline import comum as c

log = logging.getLogger("pipeline.exportar")

# Paleta do vigor: palha -> verde escuro, luminosidade sempre decrescente (legível para daltônicos).
PALETA_VIGOR = [
    (0.10, "#f1e4c2"), (0.20, "#e4cf96"), (0.30, "#d3b86b"), (0.40, "#b9a84f"), (0.50, "#91a046"),
    (0.60, "#66903e"), (0.70, "#3f7a35"), (0.80, "#24622b"), (0.90, "#0f4520"),
]
CLASSES_VIGOR = [  # legenda em palavras (antes dos números)
    {"ate": 0.30, "nome": "Pasto seco ou fraco"},
    {"ate": 0.50, "nome": "Pasto médio"},
    {"ate": 0.70, "nome": "Pasto bom"},
    {"ate": 1.00, "nome": "Pasto vigoroso"},
]
CORES_ALAGAMENTO = {1: None, 2: "#9ecae1", 3: "#3182bd", 4: "#08306b"}
COR_CONTORNO = (255, 210, 31)

FONTES = [
    {"nome": "Sentinel-2 L2A (ESA/Copernicus)", "uso": "Vigor do pasto mês a mês e imagem atual", "resolucao": "10 m",
     "acesso": "Microsoft Planetary Computer"},
    {"nome": "Landsat Coleção 2 Nível 2 (NASA/USGS)", "uso": "A fazenda de 1985 até hoje", "resolucao": "30 m",
     "acesso": "Microsoft Planetary Computer"},
    {"nome": "Sentinel-1 RTC (ESA/Copernicus)", "uso": "Onde alaga (radar, enxerga através das nuvens)",
     "resolucao": "10 m", "acesso": "Microsoft Planetary Computer"},
    {"nome": "Copernicus DEM GLO-30", "uso": "Relevo em 3D", "resolucao": "30 m",
     "acesso": "Microsoft Planetary Computer"},
    {"nome": "CHIRPS v3 (Climate Hazards Center, UCSB)", "uso": "Chuva do mês", "resolucao": "~5 km",
     "acesso": "data.chc.ucsb.edu"},
    {"nome": "MapBiomas Coleção 11", "uso": "Uso do solo e vigor das pastagens por ano", "resolucao": "30 m",
     "acesso": "Google Earth Engine"},
]


# ---------------------------------------------------------------------------
# Cores (puras)
# ---------------------------------------------------------------------------

def hex_rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def cor_vigor(v: float) -> tuple[int, int, int]:
    """Interpola a paleta do vigor para um NDVI."""
    xs = [p[0] for p in PALETA_VIGOR]
    cores = np.array([hex_rgb(p[1]) for p in PALETA_VIGOR], dtype=float)
    return tuple(int(round(np.interp(v, xs, cores[:, i]))) for i in range(3))


def tabela_vigor(n: int = 64) -> tuple[np.ndarray, np.ndarray]:
    """Devolve (limites, cores) para quantizar o NDVI em n tons."""
    lo, hi = PALETA_VIGOR[0][0], PALETA_VIGOR[-1][0]
    centros = np.linspace(lo, hi, n)
    cores = np.array([cor_vigor(v) for v in centros], dtype=np.uint8)
    return centros, cores


# ---------------------------------------------------------------------------
# Web Mercator
# ---------------------------------------------------------------------------

class Grade3857:
    def __init__(self, grade_utm: c.Grade, res_base: float):
        from rasterio.warp import transform_bounds
        x0, y0, x1, y1 = transform_bounds(grade_utm.crs, "EPSG:3857", grade_utm.xmin, grade_utm.ymin,
                                          grade_utm.xmax, grade_utm.ymax, densify_pts=21)
        self.x0, self.y0, self.x1, self.y1 = x0, y0, x1, y1
        self.res_base = res_base

    def tamanho(self, fator: float = 1.0) -> tuple[int, int, float]:
        res = self.res_base / fator
        w = int(math.ceil((self.x1 - self.x0) / res))
        h = int(math.ceil((self.y1 - self.y0) / res))
        return w, h, res

    def transform(self, fator: float = 1.0):
        from rasterio.transform import from_bounds
        w, h, _ = self.tamanho(fator)
        return from_bounds(self.x0, self.y0, self.x1, self.y1, w, h)

    def cantos_lonlat(self) -> list[list[float]]:
        from pyproj import Transformer
        tr = Transformer.from_crs(3857, 4326, always_xy=True)
        pts = [(self.x0, self.y1), (self.x1, self.y1), (self.x1, self.y0), (self.x0, self.y0)]
        return [[round(v, 7) for v in tr.transform(x, y)] for x, y in pts]

    def para_3857(self, arr: np.ndarray, grade_src: c.Grade, fator: float = 1.0, metodo: str = "nearest",
                  nodata=np.nan) -> np.ndarray:
        from rasterio.crs import CRS
        from rasterio.warp import Resampling, reproject
        w, h, _ = self.tamanho(fator)
        src = arr if arr.ndim == 3 else arr[np.newaxis]
        out = np.full((src.shape[0], h, w), nodata, dtype=np.float32)
        for i in range(src.shape[0]):
            reproject(src[i].astype(np.float32), out[i], src_transform=grade_src.transform, src_crs=grade_src.crs,
                      dst_transform=self.transform(fator), dst_crs=CRS.from_epsg(3857),
                      resampling=getattr(Resampling, metodo), src_nodata=np.nan, dst_nodata=nodata)
        return out if arr.ndim == 3 else out[0]

    def mascara(self, geom_lonlat, fator: float = 1.0) -> np.ndarray:
        from pyproj import Transformer
        from rasterio.features import geometry_mask
        from shapely.ops import transform as sh_transform
        tr = Transformer.from_crs(4326, 3857, always_xy=True)
        g = sh_transform(tr.transform, geom_lonlat)
        w, h, _ = self.tamanho(fator)
        return geometry_mask([g.__geo_interface__], out_shape=(h, w), transform=self.transform(fator), invert=True)


# ---------------------------------------------------------------------------
# Execução
# ---------------------------------------------------------------------------

def executar(cfg: dict, **_) -> None:
    saida = c.RAIZ / cfg["site"]["saida"]
    if saida.exists():
        for sub in ("vigor", "historico", "imagens", "alagamento", "relevo"):
            shutil.rmtree(saida / sub, ignore_errors=True)
    saida.mkdir(parents=True, exist_ok=True)

    geom_ll, geom_utm, epsg = c.carregar_perimetro()
    g10 = c.grade_trabalho(cfg, 10.0)
    g30 = c.grade_trabalho(cfg, 30.0)
    lat = geom_ll.centroid.y
    g3857 = Grade3857(g10, 10.0 / math.cos(math.radians(lat)))
    masc_3857 = g3857.mascara(geom_ll)
    perim = c.ler_json(c.ENTRADA / "perimetro.geojson")
    props = perim["features"][0]["properties"]
    c.salvar_json(saida / "perimetro.geojson", perim, compacto=True)

    secoes = {}
    secoes["capa"] = _imagem_recente(cfg, g3857, g10, saida)
    vigor = _vigor(cfg, g3857, g10, masc_3857, saida)
    secoes["ano_da_fazenda"] = vigor
    secoes["boletim"] = _pastos(saida)
    secoes["linha_do_tempo"] = _historico(cfg, g3857, g30, saida)
    secoes["alagamento"] = _alagamento(g3857, g10, geom_ll, saida)
    secoes["relevo"] = _relevo(cfg, g10, g30, geom_utm, saida)
    secoes["chuva"] = _chuva(saida)
    secoes["mapbiomas"] = _mapbiomas(saida)

    w, h, _ = g3857.tamanho()
    manifesto = {
        "titulo": cfg["fazenda"]["titulo_site"],
        "fazenda": {
            "nome": cfg["fazenda"]["nome"], "municipio": cfg["fazenda"]["municipio"], "uf": cfg["fazenda"]["uf"],
            "area_ha": props["area_ha"], "area_alqueires": props["area_alqueires"],
            "area_declarada_ha": props["area_declarada_ha"], "diferenca_ha": props["diferenca_ha"],
            "perimetro_km": props["perimetro_km"], "centroide": props["centroide"],
        },
        "atualizado_em": dt.date.today().isoformat(),
        "limites": {"cantos": g3857.cantos_lonlat(), "largura_px": w, "altura_px": h},
        "paleta_vigor": [{"ndvi": v, "cor": cor} for v, cor in PALETA_VIGOR],
        "classes_vigor": CLASSES_VIGOR,
        "fontes": FONTES,
        "secoes": {k: {kk: vv for kk, vv in v.items() if kk in ("situacao", "mensagem", "periodo", "data")}
                   for k, v in secoes.items()},
        "sem_dados": {
            "vigor_meses": [m["mes"] for m in vigor.get("meses", []) if m["situacao"] != "ok"],
            "linha_do_tempo_anos": [a["ano"] for a in secoes["linha_do_tempo"].get("anos", []) if not a.get("imagem")],
            "chuva_meses": [m["mes"] for m in secoes["chuva"].get("mensal", []) if m["mm"] is None],
        },
    }
    c.salvar_json(saida / "manifesto.json", manifesto, compacto=True)
    tamanho = sum(f.stat().st_size for f in saida.rglob("*") if f.is_file())
    log.info("Site: %d arquivos, %.1f MB em %s", sum(1 for f in saida.rglob("*") if f.is_file()),
             tamanho / 1e6, saida)


def _salvar_jpg(caminho, img: np.ndarray, qualidade: int = 85) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(img).save(caminho, quality=qualidade, optimize=True, progressive=True)


def _imagem_recente(cfg, g3857: Grade3857, g10, saida) -> dict:
    f = c.CACHE / "sentinel2" / "cor_verdadeira.tif"
    info = c.ler_json(c.CACHE / "sentinel2" / "cor_verdadeira.json", {})
    if not f.exists():
        return {"situacao": "sem dados", "mensagem": "Ainda não há imagem recente sem nuvens."}
    rgb = c.ler_tif(f).astype(np.float32) / 10000.0
    rgb[rgb == 0] = np.nan
    rgb3857 = g3857.para_3857(rgb, g10, fator=2.0, metodo="bilinear")
    ls = cfg["landsat"]
    img, valido = c.esticar_rgb(rgb3857, ls["esticamento_min"], ls["esticamento_max"], ls["gama"])
    img[~valido] = (24, 24, 24)
    _salvar_jpg(saida / "imagens" / "recente.jpg", img, 88)
    return {"situacao": "ok", "arquivo": "imagens/recente.jpg", "data": info.get("data"),
            "fonte": "Sentinel-2 (ESA/Copernicus)"}


def _vigor(cfg, g3857, g10, masc_3857, saida) -> dict:
    indice = c.ler_json(c.CACHE / "sentinel2" / "indice.json", {})
    chuva = c.ler_json(c.CACHE / "chuva" / "serie.json", {})
    est = c.ler_json(c.CACHE / "estatisticas" / "pastos.json", {})
    serie_faz = {s["mes"]: s for s in (est.get("fazenda", {}).get("serie") or [])}
    centros, cores = tabela_vigor(64)
    paleta = [0, 0, 0] + cores.flatten().tolist()  # índice 0 = transparente
    meses = []
    for mes in sorted(indice):
        inf = indice[mes]
        reg = {"mes": mes, "situacao": inf["situacao"], "valido_pct": inf.get("valido_pct"),
               "datas_usadas": inf.get("datas_usadas", 0), "chuva_mm": chuva.get(mes), "imagem": None}
        s = serie_faz.get(mes) or {}
        if inf["situacao"] == "ok":
            reg.update({"media": s.get("media"), "p10": s.get("p10"), "p90": s.get("p90")})
            nd = c.ler_tif(c.CACHE / "sentinel2" / f"ndvi_{mes}.tif")
            nd3857 = g3857.para_3857(nd, g10)
            idx = np.zeros(nd3857.shape, dtype=np.uint8)
            ok = np.isfinite(nd3857) & masc_3857
            idx[ok] = 1 + np.clip(np.searchsorted(centros, nd3857[ok]), 0, len(centros) - 1)
            im = Image.fromarray(idx, mode="P")
            im.putpalette(paleta)
            caminho = saida / "vigor" / f"{mes}.png"
            caminho.parent.mkdir(parents=True, exist_ok=True)
            im.save(caminho, optimize=True, transparency=0)
            reg["imagem"] = f"vigor/{mes}.png"
        meses.append(reg)
    dados = {"situacao": "ok" if meses else "sem dados", "fonte": "Sentinel-2 L2A",
             "periodo": f"{meses[0]['mes']} a {meses[-1]['mes']}" if meses else None,
             "min_valido_pct": cfg["sentinel2"]["min_valido_pct"],
             "climatologia": est.get("fazenda", {}).get("climatologia"),
             "meses": meses}
    c.salvar_json(saida / "vigor.json", dados, compacto=True)
    return dados


def _pastos(saida) -> dict:
    est = c.ler_json(c.CACHE / "estatisticas" / "pastos.json")
    if not est:
        return {"situacao": "sem dados"}
    c.salvar_json(saida / "pastos.json", est, compacto=True)
    shutil.copyfile(c.CACHE / "estatisticas" / "pastos_lonlat.geojson", saida / "pastos.geojson")
    return {"situacao": "ok" if est["divididos"] else "sem divisão",
            "mensagem": None if est["divididos"] else "A divisão dos pastos ainda não foi cadastrada."}


def _historico(cfg, g3857, g30, saida) -> dict:
    indice = c.ler_json(c.CACHE / "landsat" / "indice.json", {})
    ls = cfg["landsat"]
    anos = []
    for ano in sorted(indice, key=int):
        inf = indice[ano]
        reg = {k: inf.get(k) for k in ("situacao", "valido_pct", "janela", "sensores", "datas", "ndvi_medio")}
        reg["ano"] = int(ano)
        reg["imagem"] = None
        f = c.CACHE / "landsat" / f"{ano}.tif"
        if inf["situacao"] != "sem imagens" and f.exists():
            arr = c.ler_tif(f)[:3]
            rgb = g3857.para_3857(arr, g30, metodo="bilinear")
            img, valido = c.esticar_rgb(rgb, ls["esticamento_min"], ls["esticamento_max"], ls["gama"])
            img[~valido] = (40, 40, 40)
            _salvar_jpg(saida / "historico" / f"{ano}.jpg", img, 86)
            reg["imagem"] = f"historico/{ano}.jpg"
        anos.append(reg)
    dados = {"situacao": "ok" if anos else "sem dados", "fonte": "Landsat 4, 5, 7, 8 e 9 (NASA/USGS)",
             "meses": "junho a agosto", "periodo": f"{anos[0]['ano']} a {anos[-1]['ano']}" if anos else None,
             "anos": anos}
    c.salvar_json(saida / "historico.json", dados, compacto=True)
    return dados


def _alagamento(g3857, g10, geom_ll, saida) -> dict:
    serie = c.ler_json(c.CACHE / "alagamento" / "serie.json")
    if not serie:
        return {"situacao": "sem dados"}
    classes = c.ler_tif(c.CACHE / "alagamento" / "classes.tif").astype(np.float32)
    classes[classes == 0] = np.nan
    cl3857 = g3857.para_3857(classes, g10)
    masc = g3857.mascara(geom_ll)
    rgba = np.zeros(cl3857.shape + (4,), dtype=np.uint8)
    for k, cor in CORES_ALAGAMENTO.items():
        if cor is None:
            continue
        sel = (cl3857 == k) & masc
        rgba[sel, :3] = hex_rgb(cor)
        rgba[sel, 3] = 230
    caminho = saida / "alagamento" / "classes.png"
    caminho.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(rgba, mode="RGBA").save(caminho, optimize=True)
    from pipeline.etapas.alagamento import CLASSES
    dados = dict(serie)
    dados["situacao"] = "ok"
    dados["imagem"] = "alagamento/classes.png"
    dados["legenda"] = [{"classe": k, "nome": CLASSES[k], "cor": CORES_ALAGAMENTO[k]} for k in CLASSES]
    dados["periodo"] = f"{serie['primeira']} a {serie['ultima']}"
    c.salvar_json(saida / "alagamento.json", dados, compacto=True)
    return dados


def _relevo(cfg, g10, g30, geom_utm, saida) -> dict:
    f = c.CACHE / "relevo" / "dem.tif"
    if not f.exists():
        return {"situacao": "sem dados"}
    dem = c.ler_tif(f)
    resumo = c.ler_json(c.CACHE / "relevo" / "resumo.json", {})
    pasta = saida / "relevo"
    pasta.mkdir(parents=True, exist_ok=True)
    minimo = float(np.nanmin(dem))
    alturas = np.round((dem - minimo) * 10).astype(int)  # decímetros acima do ponto mais baixo
    c.salvar_json(pasta / "alturas.json", {
        "largura": g30.largura, "altura": g30.altura, "res_m": g30.res,
        "largura_m": g30.xmax - g30.xmin, "altura_m": g30.ymax - g30.ymin,
        "min_m": round(minimo, 1), "max_m": round(float(np.nanmax(dem)), 1),
        "unidade": "decímetros acima do ponto mais baixo; linhas de norte para sul, colunas de oeste para leste",
        "alturas_dm": alturas.flatten().tolist(),
        "resumo": resumo,
    }, compacto=True)
    # Textura: imagem recente em cor verdadeira na mesma caixa (UTM), com o contorno da fazenda.
    ft = c.CACHE / "sentinel2" / "cor_verdadeira.tif"
    if ft.exists():
        rgb = c.ler_tif(ft).astype(np.float32) / 10000.0
        rgb[rgb == 0] = np.nan
        ls = cfg["landsat"]
        img, valido = c.esticar_rgb(rgb, ls["esticamento_min"], ls["esticamento_max"], ls["gama"])
        img[~valido] = (40, 40, 40)
        fator = 3
        im = Image.fromarray(img).resize((img.shape[1] * fator, img.shape[0] * fator), Image.LANCZOS)
        d = ImageDraw.Draw(im)
        pts = [((x - g10.xmin) / g10.res * fator, (g10.ymax - y) / g10.res * fator) for x, y in geom_utm.exterior.coords]
        d.line(pts, fill=COR_CONTORNO, width=4, joint="curve")
        im.save(pasta / "textura.jpg", quality=85, optimize=True, progressive=True)
    info = c.ler_json(c.CACHE / "sentinel2" / "cor_verdadeira.json", {})
    return {"situacao": "ok", "textura_data": info.get("data"), **resumo}


def _chuva(saida) -> dict:
    serie = c.ler_json(c.CACHE / "chuva" / "serie.json", {})
    mensal = [{"mes": m, "mm": v} for m, v in sorted(serie.items())]
    dados = {"situacao": "ok" if any(m["mm"] is not None for m in mensal) else "sem dados",
             "fonte": "CHIRPS v3 (Climate Hazards Center, UCSB)",
             "observacao": "Um valor por mês para a fazenda toda (resolução de ~5 km).",
             "periodo": f"{mensal[0]['mes']} a {mensal[-1]['mes']}" if mensal else None,
             "mensal": mensal}
    c.salvar_json(saida / "chuva.json", dados, compacto=True)
    return dados


def _mapbiomas(saida) -> dict:
    dados = c.ler_json(c.CACHE / "mapbiomas" / "mapbiomas.json", {"situacao": "aguardando"})
    c.salvar_json(saida / "mapbiomas.json", dados, compacto=True)
    return dados
