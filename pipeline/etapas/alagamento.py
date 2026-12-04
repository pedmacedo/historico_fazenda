"""Etapa 'alagamento': água / não água em cada passagem do radar Sentinel-1 (VV),
frequência de alagamento por pixel e linha do tempo das cheias.

- O retroespalhamento VV (linear) passa por um filtro de média 3x3 (reduz o "chuvisco"
  do radar) e é convertido para dB.
- Água aberta é escura: pixel com dB abaixo do limiar = água. O limiar parte de -18 dB e é
  refinado por Otsu nas passagens dos meses de cheia, dentro de limites de segurança.
- Na baixada (definida pelo modelo de elevação) a lâmina d'água com capim não fica tão escura.
  Ali o pixel conta como alagado quando fica bem mais escuro que o normal dele nos meses de
  cheia e bem mais escuro que a parte alta da fazenda na mesma passagem (ver detectar_alagamento).
- Capim alto saindo de uma lâmina d'água pode ficar CLARO (double bounce) e não é detectado.

Saídas em dados/cache/alagamento/: vv_AAAA-MM-DD.tif (dB x 100), classes.tif,
freq_chuva.tif, freq_seca.tif e serie.json.
"""
from __future__ import annotations

import datetime as dt
import logging
import warnings
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from pipeline import comum as c

log = logging.getLogger("pipeline.alagamento")

# Classes do mapa de frequência
NUNCA, AS_VEZES, SEMPRE, PERMANENTE = 1, 2, 3, 4
CLASSES = {
    NUNCA: "Nunca alagou",
    AS_VEZES: "Alaga às vezes",
    SEMPRE: "Alaga quase sempre nas cheias",
    PERMANENTE: "Água o ano todo (represa, lagoa)",
}


def classificar_frequencia(freq_chuva: np.ndarray, freq_seca: np.ndarray, lim: dict) -> np.ndarray:
    out = np.zeros(freq_chuva.shape, dtype=np.uint8)
    ok = np.isfinite(freq_chuva)
    out[ok] = NUNCA
    out[ok & (freq_chuva >= lim["as_vezes"])] = AS_VEZES
    out[ok & (freq_chuva >= lim["sempre"])] = SEMPRE
    out[ok & np.isfinite(freq_seca) & (freq_seca >= lim["permanente"])] = PERMANENTE
    return out


def agrupar_eventos(datas: list[dt.date], pcts: list[float], min_pct: float, intervalo_dias: int = 30) -> list[dict]:
    """Junta passagens alagadas próximas no tempo num mesmo evento de cheia."""
    eventos: list[dict] = []
    for d, p in zip(datas, pcts):
        if p is None or p < min_pct:
            continue
        if eventos and (d - dt.date.fromisoformat(eventos[-1]["fim"])).days <= intervalo_dias:
            ev = eventos[-1]
            ev["fim"] = d.isoformat()
            ev["passagens"] += 1
            if p > ev["pico_pct"]:
                ev["pico_pct"], ev["pico_data"] = round(p, 2), d.isoformat()
        else:
            eventos.append({"inicio": d.isoformat(), "fim": d.isoformat(), "pico_data": d.isoformat(),
                            "pico_pct": round(p, 2), "passagens": 1})
    return eventos


def _ler_data(itens, grade):
    acum = np.full((grade.altura, grade.largura), np.nan, dtype=np.float32)
    for it in itens:
        a = c.ler_no_grade(it.assets["vv"].href, grade, "nearest")
        if a is None:
            continue
        a = a.astype(np.float32)
        a[(a <= 0) | (a == -32768)] = np.nan
        vazio = ~np.isfinite(acum)
        acum[vazio] = a[vazio]
    if not np.isfinite(acum).any():
        return None
    return c.linear_para_db(c.media_movel(acum, 1))


def executar(cfg: dict, desde: str | None = None, **_) -> None:
    s1 = cfg["sentinel1"]
    grade = c.grade_trabalho(cfg, 10.0)
    _, geom_utm, _ = c.carregar_perimetro()
    masc = c.mascara_poligono(grade, geom_utm)
    pasta = c.pasta_cache("alagamento")
    hoje = dt.date.today()

    cliente = c.cliente_stac(cfg)
    itens = c.buscar_itens(cliente, s1["colecao"], c.aoi_lonlat(grade), f"{s1['inicio']}-01", hoje.isoformat())
    por_data = defaultdict(list)
    for it in itens:
        por_data[dt.date.fromisoformat(it.properties["datetime"][:10])].append(it)
    log.info("Sentinel-1: %d passagens em %d datas", len(itens), len(por_data))

    faltam = [d for d in sorted(por_data)
              if not (pasta / f"vv_{d.isoformat()}.tif").exists() or (desde and d.isoformat()[:7] >= desde)]
    log.info("%d datas a baixar", len(faltam))

    def baixar(d):
        db = _ler_data(por_data[d], grade)
        if db is not None:
            arr = np.where(np.isfinite(db), np.round(db * 100), -32768).astype(np.int16)
            c.salvar_tif(pasta / f"vv_{d.isoformat()}.tif", arr, grade, nodata=-32768)
        return d, db is not None

    with ThreadPoolExecutor(max_workers=cfg["stac"]["processos"]) as ex:
        for i, (d, ok) in enumerate(ex.map(baixar, faltam)):
            if not ok:
                log.warning("%s: sem dados de radar", d)
            if i % 25 == 0:
                log.info("radar: %d/%d", i + 1, len(faltam))

    # ---- carrega a pilha ----
    datas, pilha = [], []
    for d in sorted(por_data):
        f = pasta / f"vv_{d.isoformat()}.tif"
        if not f.exists():
            continue
        a = c.ler_tif(f).astype(np.float32)
        a[a == -32768] = np.nan
        a /= 100.0
        if np.isfinite(a[masc]).mean() < 0.9:
            continue
        datas.append(d)
        pilha.append(a)
    pilha = np.stack(pilha)
    meses_cheia = set(s1["meses_cheia"])
    cheia = np.array([d.month in meses_cheia for d in datas])

    # ---- limiar da água aberta ----
    limiar = float(s1["limiar_db"])
    origem_limiar = "valor inicial"
    if s1.get("usar_otsu", True):
        amostra = pilha[cheia][:, masc]
        try:
            otsu = c.limiar_otsu(amostra[np.isfinite(amostra)])
            if s1["limiar_min_db"] <= otsu <= s1["limiar_max_db"]:
                limiar, origem_limiar = otsu, "Otsu (meses de cheia)"
            else:
                origem_limiar = f"valor inicial (Otsu deu {otsu:.1f} dB, fora dos limites)"
        except ValueError:
            pass
    log.info("Limiar de água aberta: %.2f dB (%s)", limiar, origem_limiar)

    # ---- baixada (pelo modelo de elevação) e referências ----
    dem = _dem_na_grade(cfg, grade)
    cota_min = float(np.nanmin(dem[masc]))
    baixada = dem <= cota_min + float(s1["baixada_ate_m"])
    parte_alta = masc & (dem > np.nanpercentile(dem[masc], 50))
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        ref_pixel = np.nanmedian(pilha[cheia], axis=0)
        ref_alta = np.nanmedian(pilha[:, parte_alta], axis=1)
    params = {k: float(s1[k]) for k in ("queda_pixel_db", "queda_parte_alta_db", "teto_db")}

    agua_aberta = np.stack([c.classificar_agua(p, limiar) for p in pilha])  # 1 água, 0 não, 255 sem dado
    valido = agua_aberta != 255
    eh_aberta = agua_aberta == 1
    eh_agua = np.stack([detectar_alagamento(p, ref_pixel, ra, baixada, params) for p, ra in zip(pilha, ref_alta)])
    eh_agua |= eh_aberta
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        freq_cheia = (eh_agua[cheia].sum(0) / valido[cheia].sum(0)).astype(np.float32)
        freq_seca = (eh_aberta[~cheia].sum(0) / valido[~cheia].sum(0)).astype(np.float32)
    lim = s1["classes"]
    classes = classificar_frequencia(freq_cheia, freq_seca, lim)
    c.salvar_tif(pasta / "classes.tif", classes, grade, nodata=0)
    c.salvar_tif(pasta / "freq_cheia.tif", freq_cheia, grade, nodata=np.nan)
    c.salvar_tif(pasta / "freq_seca.tif", freq_seca, grade, nodata=np.nan)

    # ---- série: % da fazenda alagada em cada passagem dos meses de cheia (sem água permanente) ----
    area_px = grade.res * grade.res
    fora_perm = masc & (classes != PERMANENTE)
    serie, pcts, datas_cheia = [], [], []
    for d, a, v, ch in zip(datas, eh_agua, valido, cheia):
        if not ch:
            serie.append({"data": d.isoformat(), "alagado_pct": None, "alagado_ha": None, "cheia": False})
            continue
        base = (v & fora_perm).sum()
        p = 100.0 * (a & fora_perm).sum() / base if base else None
        pcts.append(p)
        datas_cheia.append(d)
        serie.append({"data": d.isoformat(), "alagado_pct": c.arredondar(p, 2),
                      "alagado_ha": c.arredondar((a & fora_perm).sum() * area_px / 1e4, 1), "cheia": True})
    eventos = agrupar_eventos(datas_cheia, pcts, float(s1["evento_min_area_pct"]))
    for ev in eventos:
        ev["pico_ha"] = next(s["alagado_ha"] for s in serie if s["data"] == ev["pico_data"])

    area_classe = {CLASSES[k]: round(float(((classes == k) & masc).sum()) * area_px / 1e4, 1) for k in CLASSES}
    resumo = {
        "limiar_agua_aberta_db": round(limiar, 2),
        "origem_limiar": origem_limiar,
        "baixada_cota_max_m": round(cota_min + float(s1["baixada_ate_m"]), 1),
        "baixada_ha": round(float((baixada & masc).sum()) * area_px / 1e4, 1),
        "parametros": {**params, "baixada_ate_m": float(s1["baixada_ate_m"]),
                       "meses_cheia": sorted(meses_cheia)},
        "passagens": len(datas),
        "passagens_cheia": int(cheia.sum()),
        "primeira": datas[0].isoformat(),
        "ultima": datas[-1].isoformat(),
        "passagens_por_ano": {str(a): sum(1 for d in datas if d.year == a)
                              for a in sorted({d.year for d in datas})},
        "area_por_classe_ha": area_classe,
        "limites_classes": lim,
        "serie": serie,
        "eventos": eventos,
    }
    c.salvar_json(pasta / "serie.json", resumo)
    log.info("Baixada: %.0f ha (até %.1f m)", resumo["baixada_ha"], resumo["baixada_cota_max_m"])
    log.info("Classes (ha): %s", area_classe)
    log.info("%d eventos de cheia detectados", len(eventos))


def detectar_alagamento(db: np.ndarray, ref_pixel: np.ndarray, ref_alta: float, baixada: np.ndarray,
                        p: dict) -> np.ndarray:
    """Alagamento na baixada numa passagem: o pixel está bem mais escuro que o normal dele nos
    meses de cheia E bem mais escuro que a parte alta da fazenda na mesma data (o que descarta
    solo seco ou queimado, que escurece a fazenda toda) E abaixo de um teto absoluto."""
    with np.errstate(invalid="ignore"):
        return (baixada & np.isfinite(db)
                & (db < ref_pixel - p["queda_pixel_db"])
                & (db < ref_alta - p["queda_parte_alta_db"])
                & (db < p["teto_db"]))


def _dem_na_grade(cfg: dict, grade: c.Grade) -> np.ndarray:
    from rasterio.warp import Resampling, reproject
    f = c.CACHE / "relevo" / "dem.tif"
    if not f.exists():
        raise RuntimeError("Rode antes a etapa 'relevo'.")
    g30 = c.grade_trabalho(cfg, 30.0)
    dem = np.full((grade.altura, grade.largura), np.nan, dtype=np.float32)
    reproject(c.ler_tif(f).astype(np.float32), dem, src_transform=g30.transform, src_crs=g30.crs,
              dst_transform=grade.transform, dst_crs=grade.crs, resampling=Resampling.bilinear)
    return dem
