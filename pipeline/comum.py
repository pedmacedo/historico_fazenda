"""Funções compartilhadas pelo pipeline: configuração, área de interesse, grade,
leitura de imagens STAC, máscaras e índices.

As funções "puras" (sem rede) ficam no topo e têm testes em tests/.
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import math
import os
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import yaml

RAIZ = Path(__file__).resolve().parent.parent
CACHE = RAIZ / "dados" / "cache"
ENTRADA = RAIZ / "dados" / "entrada"

ALQUEIRE_GOIANO_M2 = 48_400.0  # 1 alqueire goiano = 4,84 ha

log = logging.getLogger("pipeline")

# Leitura remota de COGs: evita listar diretórios e tenta de novo em falhas de rede.
os.environ.setdefault("GDAL_DISABLE_READDIR_ON_OPEN", "EMPTY_DIR")
os.environ.setdefault("GDAL_HTTP_MULTIRANGE", "YES")
os.environ.setdefault("GDAL_HTTP_MERGE_CONSECUTIVE_RANGES", "YES")
os.environ.setdefault("GDAL_HTTP_MAX_RETRY", "5")
os.environ.setdefault("GDAL_HTTP_RETRY_DELAY", "2")
os.environ.setdefault("GDAL_HTTP_TIMEOUT", "60")
os.environ.setdefault("VSI_CACHE", "TRUE")


def _configurar_certificados() -> None:
    """O curl do GDAL não abre o arquivo de certificados se o caminho tiver acento
    (a pasta do projeto se chama "Histórico..."). Copia o arquivo para um caminho sem acento."""
    if os.environ.get("CURL_CA_BUNDLE"):
        return
    try:
        import certifi
    except ImportError:
        return
    origem = Path(certifi.where())
    if str(origem).isascii():
        os.environ["CURL_CA_BUNDLE"] = str(origem)
        return
    import shutil
    import tempfile
    for base in (Path.home() / ".cache" / "historico_fazenda", Path(tempfile.gettempdir()) / "historico_fazenda"):
        if not str(base).isascii():
            continue
        try:
            base.mkdir(parents=True, exist_ok=True)
            destino = base / "cacert.pem"
            if not destino.exists() or destino.stat().st_size != origem.stat().st_size:
                shutil.copyfile(origem, destino)
            os.environ["CURL_CA_BUNDLE"] = str(destino)
            return
        except OSError:
            continue


_configurar_certificados()


# ---------------------------------------------------------------------------
# Configuração e arquivos
# ---------------------------------------------------------------------------

def carregar_config(caminho: Path | None = None) -> dict:
    caminho = caminho or (RAIZ / "config.yaml")
    with open(caminho, encoding="utf-8") as f:
        return yaml.safe_load(f)


def pasta_cache(*partes: str) -> Path:
    p = CACHE.joinpath(*partes)
    p.mkdir(parents=True, exist_ok=True)
    return p


def salvar_json(caminho: Path, dados, compacto: bool = False) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    with open(caminho, "w", encoding="utf-8") as f:
        if compacto:
            json.dump(dados, f, ensure_ascii=False, separators=(",", ":"), default=_json_padrao)
        else:
            json.dump(dados, f, ensure_ascii=False, indent=1, default=_json_padrao)


def ler_json(caminho: Path, padrao=None):
    if not caminho.exists():
        return padrao
    with open(caminho, encoding="utf-8") as f:
        return json.load(f)


def _json_padrao(o):
    if isinstance(o, (np.floating,)):
        return None if not np.isfinite(o) else float(o)
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (dt.date, dt.datetime)):
        return o.isoformat()
    raise TypeError(type(o))


def arredondar(x, casas=3):
    if x is None:
        return None
    x = float(x)
    if not math.isfinite(x):
        return None
    return round(x, casas)


# ---------------------------------------------------------------------------
# Áreas e projeção (puras)
# ---------------------------------------------------------------------------

def epsg_sirgas_utm(lon: float, lat: float) -> int:
    """Código EPSG da zona UTM SIRGAS 2000 para um ponto.

    SIRGAS 2000 / UTM zonas 17S a 25S = EPSG 31977 a 31985;
    zonas 17N a 22N = EPSG 31971 a 31976 (pouco usadas no Brasil).
    """
    zona = int(math.floor((lon + 180.0) / 6.0)) + 1
    if lat < 0:
        if not 17 <= zona <= 25:
            raise ValueError(f"Zona UTM {zona}S fora do Brasil")
        return 31960 + zona
    if not 17 <= zona <= 22:
        raise ValueError(f"Zona UTM {zona}N fora do Brasil")
    return 31954 + zona


def area_poligono_m2(coords: list[tuple[float, float]]) -> float:
    """Área (fórmula do laço / shoelace) de um anel em coordenadas planas."""
    if len(coords) < 3:
        return 0.0
    xs = np.asarray([c[0] for c in coords], dtype=float)
    ys = np.asarray([c[1] for c in coords], dtype=float)
    return float(abs(np.dot(xs, np.roll(ys, -1)) - np.dot(ys, np.roll(xs, -1))) / 2.0)


def m2_para_ha(m2: float) -> float:
    return m2 / 10_000.0


def m2_para_alqueires(m2: float) -> float:
    return m2 / ALQUEIRE_GOIANO_M2


# ---------------------------------------------------------------------------
# Índices e máscaras (puras)
# ---------------------------------------------------------------------------

def s2_precisa_harmonizar(baseline: str | float | None, data: dt.date | None = None) -> bool:
    """Itens com processing baseline >= 04.00 (a partir de 25/01/2022) têm +1000 nos DNs."""
    if baseline not in (None, ""):
        try:
            return float(baseline) >= 4.0
        except (TypeError, ValueError):
            pass
    if data is not None:
        return data >= dt.date(2022, 1, 25)
    return False


def s2_harmonizar(dn: np.ndarray, aplicar_offset: bool) -> np.ndarray:
    """Converte DN do Sentinel-2 L2A em reflectância (0-1), removendo o offset de 1000.

    DN 0 é "sem dado" e vira NaN.
    """
    x = dn.astype(np.float32)
    sem_dado = dn == 0
    if aplicar_offset:
        x = x - 1000.0
    x = np.clip(x, 0, None) / 10_000.0
    x[sem_dado] = np.nan
    return x


def mascara_scl(scl: np.ndarray, validos) -> np.ndarray:
    return np.isin(scl, list(validos))


def ndvi(nir: np.ndarray, red: np.ndarray) -> np.ndarray:
    nir = nir.astype(np.float32)
    red = red.astype(np.float32)
    soma = nir + red
    with np.errstate(invalid="ignore", divide="ignore"):
        v = (nir - red) / soma
    v[~np.isfinite(v)] = np.nan
    v[soma <= 0] = np.nan
    return np.clip(v, -1, 1)


def landsat_reflectancia(dn: np.ndarray) -> np.ndarray:
    """Landsat Collection 2 L2: SR = DN * 0,0000275 - 0,2 (DN 0 = sem dado)."""
    x = dn.astype(np.float32) * 0.0000275 - 0.2
    x[dn == 0] = np.nan
    return x


def landsat_mascara_limpa(qa: np.ndarray) -> np.ndarray:
    """Pixel limpo: sem preenchimento (bit 0), nuvem dilatada (1), cirrus (2),
    nuvem (3) e sombra de nuvem (4)."""
    bits = (1 << 0) | (1 << 1) | (1 << 2) | (1 << 3) | (1 << 4)
    return (qa.astype(np.uint32) & bits) == 0


# Roy et al. (2016), regressão OLS de reflectância de superfície ETM+ -> OLI.
# Usado também para o TM (Landsat 4/5), que é quase igual ao ETM+.
ROY_ETM_PARA_OLI = {
    "blue": (0.8474, 0.0003),
    "green": (0.8483, 0.0088),
    "red": (0.9047, 0.0061),
    "nir08": (0.8462, 0.0412),
}


def harmonizar_tm_etm_para_oli(banda: str, sr: np.ndarray) -> np.ndarray:
    a, b = ROY_ETM_PARA_OLI[banda]
    return sr * a + b


def esticar_rgb(rgb: np.ndarray, vmin: float, vmax: float, gama: float = 1.0) -> tuple[np.ndarray, np.ndarray]:
    """Reflectância (3, H, W) -> imagem 8 bits (H, W, 3) com o MESMO esticamento para todas
    as imagens (comparação honesta entre anos). Devolve (imagem, mascara_valida)."""
    x = np.moveaxis(rgb.astype(np.float32), 0, -1)
    valido = np.all(np.isfinite(x), axis=-1)
    y = np.clip((np.nan_to_num(x, nan=0.0) - vmin) / (vmax - vmin), 0, 1)
    if gama and gama != 1.0:
        y = y ** (1.0 / gama)
    img = (y * 255 + 0.5).astype(np.uint8)
    img[~valido] = 0
    return img, valido


def linear_para_db(x: np.ndarray) -> np.ndarray:
    x = x.astype(np.float32)
    with np.errstate(invalid="ignore", divide="ignore"):
        d = 10.0 * np.log10(x)
    d[~np.isfinite(d)] = np.nan
    return d


def media_movel(x: np.ndarray, raio: int = 1) -> np.ndarray:
    """Média em janela (2r+1)x(2r+1) ignorando NaN (filtro simples de speckle)."""
    v = np.where(np.isfinite(x), x, 0.0).astype(np.float64)
    n = np.isfinite(x).astype(np.float64)
    k = 2 * raio + 1
    pad_v = np.pad(v, raio, mode="constant")
    pad_n = np.pad(n, raio, mode="constant")
    soma = np.zeros_like(v)
    cont = np.zeros_like(n)
    for dy in range(k):
        for dx in range(k):
            soma += pad_v[dy:dy + v.shape[0], dx:dx + v.shape[1]]
            cont += pad_n[dy:dy + v.shape[0], dx:dx + v.shape[1]]
    with np.errstate(invalid="ignore", divide="ignore"):
        r = soma / cont
    r[~np.isfinite(x)] = np.nan
    return r.astype(np.float32)


def limiar_otsu(valores: np.ndarray, bins: int = 256) -> float:
    """Limiar de Otsu (maximiza a variância entre classes)."""
    v = valores[np.isfinite(valores)]
    if v.size < 10:
        raise ValueError("poucos valores para Otsu")
    hist, bordas = np.histogram(v, bins=bins)
    centros = (bordas[:-1] + bordas[1:]) / 2
    peso1 = np.cumsum(hist)
    peso2 = np.cumsum(hist[::-1])[::-1]
    media1 = np.cumsum(hist * centros) / np.maximum(peso1, 1)
    media2 = (np.cumsum((hist * centros)[::-1]) / np.maximum(peso2[::-1], 1))[::-1]
    var_entre = peso1[:-1] * peso2[1:] * (media1[:-1] - media2[1:]) ** 2
    i = int(np.argmax(var_entre))
    return float(centros[i])


def classificar_agua(db: np.ndarray, limiar: float) -> np.ndarray:
    """1 = água, 0 = não água, 255 = sem dado."""
    out = np.full(db.shape, 255, dtype=np.uint8)
    ok = np.isfinite(db)
    out[ok] = (db[ok] < limiar).astype(np.uint8)
    return out


# ---------------------------------------------------------------------------
# Perímetro (KML do CAR)
# ---------------------------------------------------------------------------

def ler_kml_poligonos(caminho: Path) -> list[dict]:
    """Lê os polígonos de um KML. Devolve [{nome, aneis:[[(lon,lat),...], ...]}]."""
    ns = {"k": "http://www.opengis.net/kml/2.2"}
    raiz = ET.parse(caminho).getroot()
    saida = []
    for pm in raiz.iter("{http://www.opengis.net/kml/2.2}Placemark"):
        nome_el = pm.find("k:name", ns)
        nome = nome_el.text.strip() if nome_el is not None and nome_el.text else ""
        for pol in pm.iter("{http://www.opengis.net/kml/2.2}Polygon"):
            aneis = []
            for tag in ("outerBoundaryIs", "innerBoundaryIs"):
                for b in pol.findall(f"k:{tag}", ns):
                    c = b.find(".//k:coordinates", ns)
                    pts = []
                    for tok in c.text.split():
                        partes = tok.split(",")
                        pts.append((float(partes[0]), float(partes[1])))
                    aneis.append(pts)
            saida.append({"nome": nome, "aneis": aneis})
    return saida


# ---------------------------------------------------------------------------
# Grade de trabalho
# ---------------------------------------------------------------------------

@dataclass
class Grade:
    epsg: int
    xmin: float
    ymin: float
    xmax: float
    ymax: float
    res: float

    @property
    def largura(self) -> int:
        return int(round((self.xmax - self.xmin) / self.res))

    @property
    def altura(self) -> int:
        return int(round((self.ymax - self.ymin) / self.res))

    @property
    def transform(self):
        from rasterio.transform import from_origin
        return from_origin(self.xmin, self.ymax, self.res, self.res)

    @property
    def crs(self):
        from rasterio.crs import CRS
        return CRS.from_epsg(self.epsg)

    def com_res(self, res: float) -> "Grade":
        return Grade(self.epsg, self.xmin, self.ymin, self.xmax, self.ymax, res)


def carregar_perimetro():
    """Devolve (poligono_lonlat, poligono_utm, epsg) a partir de perimetro.geojson."""
    from shapely.geometry import shape
    from shapely.ops import transform as sh_transform
    from pyproj import Transformer

    caminho = ENTRADA / "perimetro.geojson"
    if not caminho.exists():
        raise FileNotFoundError("Rode antes a etapa 'perimetro'.")
    gj = ler_json(caminho)
    geom = shape(gj["features"][0]["geometry"])
    epsg = int(gj["features"][0]["properties"]["epsg_utm"])
    tr = Transformer.from_crs(4326, epsg, always_xy=True)
    geom_utm = sh_transform(tr.transform, geom)
    return geom, geom_utm, epsg


def grade_trabalho(cfg: dict, res: float = 10.0) -> Grade:
    """Caixa da área de interesse (perímetro + margem), alinhada a múltiplos de 30 m."""
    _, geom_utm, epsg = carregar_perimetro()
    margem = float(cfg["area_interesse"]["margem_m"])
    x0, y0, x1, y1 = geom_utm.buffer(margem).bounds
    passo = 30.0
    x0 = math.floor(x0 / passo) * passo
    y0 = math.floor(y0 / passo) * passo
    x1 = math.ceil(x1 / passo) * passo
    y1 = math.ceil(y1 / passo) * passo
    return Grade(epsg, x0, y0, x1, y1, res)


def mascara_poligono(grade: Grade, geom_utm) -> np.ndarray:
    """True dentro do polígono (centro do pixel)."""
    from rasterio.features import geometry_mask
    return geometry_mask([geom_utm.__geo_interface__], out_shape=(grade.altura, grade.largura),
                         transform=grade.transform, invert=True)


def aoi_lonlat(grade: Grade):
    """Polígono da caixa da área de interesse em lon/lat (para busca STAC)."""
    from pyproj import Transformer
    from shapely.geometry import box
    from shapely.ops import transform as sh_transform
    tr = Transformer.from_crs(grade.epsg, 4326, always_xy=True)
    return sh_transform(tr.transform, box(grade.xmin, grade.ymin, grade.xmax, grade.ymax))


# ---------------------------------------------------------------------------
# STAC e leitura remota
# ---------------------------------------------------------------------------

def cliente_stac(cfg: dict, fonte: str = "planetary_computer"):
    import pystac_client
    return pystac_client.Client.open(cfg["stac"][fonte])


def buscar_itens(cliente, colecao: str, geom_lonlat, inicio: str, fim: str, query: dict | None = None,
                 tentativas: int = 4) -> list:
    """Busca itens STAC; tenta de novo em falhas temporárias da API."""
    for t in range(tentativas):
        try:
            busca = cliente.search(collections=[colecao], intersects=geom_lonlat.__geo_interface__,
                                   datetime=f"{inicio}/{fim}", query=query, limit=500)
            return list(busca.items())
        except Exception as e:  # noqa: BLE001
            espera = 5 * (t + 1)
            log.warning("busca STAC falhou (%s); nova tentativa em %ss", e, espera)
            time.sleep(espera)
    raise RuntimeError(f"busca STAC falhou: {colecao} {inicio}/{fim}")


def assinar(href: str) -> str:
    import planetary_computer
    return planetary_computer.sign(href)


def ler_no_grade(href: str, grade: Grade, reamostragem: str = "nearest", assinar_url: bool = True,
                 banda: int = 1, tentativas: int = 4) -> np.ndarray | None:
    """Lê uma banda de um COG remoto já recortada e reprojetada na grade de trabalho.

    Pixels fora da imagem ficam com o valor nodata da imagem (ou 0).
    """
    import rasterio
    from rasterio.enums import Resampling
    from rasterio.vrt import WarpedVRT

    metodo = getattr(Resampling, reamostragem)
    ultimo_erro = None
    for t in range(tentativas):
        try:
            url = assinar(href) if assinar_url else href
            with rasterio.open(url) as src:
                nodata = src.nodata
                with WarpedVRT(src, crs=grade.crs, transform=grade.transform, width=grade.largura,
                               height=grade.altura, resampling=metodo,
                               src_nodata=nodata, nodata=nodata if nodata is not None else 0) as vrt:
                    return vrt.read(banda)
        except Exception as e:  # noqa: BLE001
            ultimo_erro = e
            time.sleep(3 * (t + 1))
    log.warning("falha ao ler %s: %s", href.split("?")[0][-80:], ultimo_erro)
    return None


# ---------------------------------------------------------------------------
# GeoTIFF local (cache)
# ---------------------------------------------------------------------------

def salvar_tif(caminho: Path, dados: np.ndarray, grade: Grade, nodata=None) -> None:
    import rasterio
    caminho.parent.mkdir(parents=True, exist_ok=True)
    arr = dados if dados.ndim == 3 else dados[np.newaxis]
    with rasterio.open(caminho, "w", driver="GTiff", width=grade.largura, height=grade.altura,
                       count=arr.shape[0], dtype=arr.dtype, crs=grade.crs, transform=grade.transform,
                       nodata=nodata, compress="deflate", predictor=2 if arr.dtype.kind == "f" else 1) as dst:
        dst.write(arr)


def ler_tif(caminho: Path) -> np.ndarray:
    import rasterio
    with rasterio.open(caminho) as src:
        a = src.read()
    return a[0] if a.shape[0] == 1 else a


# ---------------------------------------------------------------------------
# Datas
# ---------------------------------------------------------------------------

def meses_entre(inicio: str, fim: str) -> list[str]:
    """Lista 'AAAA-MM' de inicio a fim (inclusive)."""
    a, m = map(int, inicio.split("-"))
    a2, m2 = map(int, fim.split("-"))
    out = []
    while (a, m) <= (a2, m2):
        out.append(f"{a:04d}-{m:02d}")
        m += 1
        if m > 12:
            a, m = a + 1, 1
    return out


def ultimo_mes_completo(hoje: dt.date | None = None) -> str:
    hoje = hoje or dt.date.today()
    primeiro = hoje.replace(day=1)
    ultimo = primeiro - dt.timedelta(days=1)
    return f"{ultimo.year:04d}-{ultimo.month:02d}"


def fim_do_mes(mes: str) -> str:
    a, m = map(int, mes.split("-"))
    if m == 12:
        prox = dt.date(a + 1, 1, 1)
    else:
        prox = dt.date(a, m + 1, 1)
    return (prox - dt.timedelta(days=1)).isoformat()


NOMES_MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto",
               "setembro", "outubro", "novembro", "dezembro"]
