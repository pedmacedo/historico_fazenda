"""Etapa 'timelapse': vídeo curto (MP4 H.264, 1080x1080) da fazenda de 1985 até hoje,
para mandar pelo WhatsApp.

- Entrada: os mosaicos anuais do Landsat (dados/cache/landsat/AAAA.tif e indice.json).
- Um ano por segundo, com uma transição curta (dissolve) entre os anos, cartão de título
  no começo e o último ano segurado no fim.
- Mesmo esticamento de cor em todos os anos (comparação honesta); pixels sem imagem limpa
  ficam em cinza escuro. Anos "sem imagens" são pulados: o ano escrito é sempre o da imagem.
- Os quadros são montados em memória (Pillow + numpy) e enviados crus ao ffmpeg pelo stdin.

Saídas em saidas/: timelapse.mp4 e timelapse_previa.png (quadro do ano mais recente).
"""
from __future__ import annotations

import contextlib
import functools
import logging
import os
import shutil
import struct
import subprocess
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from pipeline import comum as c

log = logging.getLogger("pipeline.timelapse")

# Quadro e tempo
LADO = 1080                      # quadro quadrado (px)
FPS = 30
QUADROS_ANO = FPS                # ~1 segundo por ano
QUADROS_TRANSICAO = 8            # dissolve de ~0,25 s entre os anos (dentro do segundo do ano)
QUADROS_TITULO = 45              # cartão inicial: 1,5 s
QUADROS_TRANSICAO_TITULO = 12    # dissolve do título para o primeiro ano: 0,4 s
QUADROS_FINAL = 45               # segura o último ano por mais 1,5 s

# Layout
FAIXA_INFERIOR = 128             # faixa escura embaixo, com os textos fixos
MARGEM = 40

# Cores (RGB)
FUNDO = (17, 17, 17)
SEM_DADO = (58, 58, 58)          # cinza escuro: sem pixel limpo naquele ano
AMARELO = (255, 210, 31)         # contorno da fazenda (#ffd21f)
BRANCO = (255, 255, 255)
CINZA_CLARO = (205, 205, 205)

# Contorno
LARGURA_CONTORNO = 4             # px no vídeo final
LARGURA_HALO = 8                 # largura total da sombra escura por baixo do contorno (destaca em solo claro)

# Tamanho máximo (WhatsApp aceita até 16 MB)
LIMITE_BYTES = 15 * 1024 * 1024
CRF_INICIAL = 18
CRF_MAXIMO = 34

FONTES_NEGRITO = [
    "C:/Windows/Fonts/arialbd.ttf",
    "C:/Windows/Fonts/segoeuib.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
]
FONTES_NORMAL = [
    "C:/Windows/Fonts/arial.ttf",
    "C:/Windows/Fonts/segoeui.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
]


# ---------------------------------------------------------------------------
# Fontes e camadas de sobreposição
# ---------------------------------------------------------------------------

def _fonte(tamanho: int, negrito: bool = True):
    for caminho in (FONTES_NEGRITO if negrito else FONTES_NORMAL) + FONTES_NEGRITO:
        if os.path.exists(caminho):
            try:
                return ImageFont.truetype(caminho, tamanho)
            except OSError:
                continue
    try:
        return ImageFont.load_default(size=tamanho)
    except TypeError:  # Pillow antigo
        return ImageFont.load_default()


def _fonte_que_cabe(texto: str, tamanho: int, largura_max: int, negrito: bool = True):
    """Reduz o tamanho da fonte até o texto caber na largura."""
    while True:
        f = _fonte(tamanho, negrito)
        x0, _, x1, _ = ImageDraw.Draw(Image.new("L", (1, 1))).textbbox((0, 0), texto, font=f)
        if x1 - x0 <= largura_max or tamanho <= 12:
            return f
        tamanho -= 2


class _Camada:
    """Sobreposição numa região retangular do quadro, guardada pré-multiplicada
    (cor x alfa, alfa) para compor rápido com numpy."""

    def __init__(self, x: int, y: int, largura: int, altura: int):
        self.x, self.y = x, y
        self.largura, self.altura = largura, altura
        self.cor = np.zeros((altura, largura, 3), np.float32)
        self.alfa = np.zeros((altura, largura, 1), np.float32)

    def pintar(self, mascara, cor, opacidade: float = 1.0) -> None:
        m = (np.asarray(mascara, np.float32) / 255.0 * opacidade)[..., None]
        self.cor = self.cor * (1.0 - m) + np.asarray(cor, np.float32) * m
        self.alfa = self.alfa * (1.0 - m) + m

    def recortar(self) -> "_Camada":
        """Encolhe a região para onde há algo desenhado (compor fica mais rápido)."""
        lin, col = np.nonzero(self.alfa[..., 0] > 0.5 / 255)
        if lin.size == 0:
            return self
        l0, l1, c0, c1 = lin.min(), lin.max() + 1, col.min(), col.max() + 1
        self.cor, self.alfa = self.cor[l0:l1, c0:c1], self.alfa[l0:l1, c0:c1]
        self.x, self.y = self.x + int(c0), self.y + int(l0)
        self.largura, self.altura = int(c1 - c0), int(l1 - l0)
        return self

    def aplicar(self, quadro: np.ndarray) -> None:
        """Compõe sobre o quadro (float32, H x W x 3), no lugar."""
        r = quadro[self.y:self.y + self.altura, self.x:self.x + self.largura]
        r *= 1.0 - self.alfa
        r += self.cor

    def texto(self, xy, texto: str, fonte, cor, ancora: str = "la", contorno: int = 0,
              sombra: int = 0) -> None:
        """Escreve um texto com sombra suave e contorno escuro opcionais (coordenadas do quadro)."""
        pos = (xy[0] - self.x, xy[1] - self.y)
        tam = (self.largura, self.altura)
        if sombra:
            m = Image.new("L", tam, 0)
            ImageDraw.Draw(m).text((pos[0] + sombra // 2, pos[1] + sombra // 2 + 1), texto, font=fonte,
                                   anchor=ancora, fill=255, stroke_width=contorno, stroke_fill=255)
            self.pintar(m.filter(ImageFilter.GaussianBlur(sombra)), (0, 0, 0), 0.65)
        if contorno:
            m = Image.new("L", tam, 0)
            ImageDraw.Draw(m).text(pos, texto, font=fonte, anchor=ancora, fill=255,
                                   stroke_width=contorno, stroke_fill=255)
            self.pintar(m, (0, 0, 0), 0.85)
        m = Image.new("L", tam, 0)
        ImageDraw.Draw(m).text(pos, texto, font=fonte, anchor=ancora, fill=255)
        self.pintar(m, cor)


# ---------------------------------------------------------------------------
# Geometria do quadro
# ---------------------------------------------------------------------------

class _Layout:
    """Onde a imagem do satélite fica no quadro e como converter UTM -> pixel do quadro."""

    def __init__(self, grade: c.Grade):
        self.grade = grade
        area_altura = LADO - FAIXA_INFERIOR
        escala = min(LADO / grade.largura, area_altura / grade.altura)
        self.largura = int(round(grade.largura * escala))
        self.altura = int(round(grade.altura * escala))
        self.x0 = (LADO - self.largura) // 2
        self.y0 = (area_altura - self.altura) // 2

    def utm_para_quadro(self, x: float, y: float) -> tuple[float, float]:
        col = (x - self.grade.xmin) / self.grade.res
        lin = (self.grade.ymax - y) / self.grade.res
        return (self.x0 + col * self.largura / self.grade.largura,
                self.y0 + lin * self.altura / self.grade.altura)


def _aneis(geom):
    """Anéis (externos e internos) de um Polygon ou MultiPolygon."""
    poligonos = getattr(geom, "geoms", [geom])
    for p in poligonos:
        yield p.exterior
        yield from p.interiors


def _camada_contorno(layout: _Layout, geom_utm) -> _Camada:
    """Contorno da fazenda em amarelo, com um halo escuro por baixo. Desenhado em 2x e
    reduzido, para a linha sair suave (sem serrilhado)."""
    fator = 2
    tam = (LADO * fator, LADO * fator)
    halo = Image.new("L", tam, 0)
    linha = Image.new("L", tam, 0)
    dh, dl = ImageDraw.Draw(halo), ImageDraw.Draw(linha)
    for anel in _aneis(geom_utm):
        pts = [layout.utm_para_quadro(x, y) for x, y in anel.coords]
        pts = [(px * fator, py * fator) for px, py in pts]
        if len(pts) < 2:
            continue
        pts = pts + pts[1:2]  # fecha o anel com junção arredondada no primeiro vértice
        dh.line(pts, fill=255, width=LARGURA_HALO * fator, joint="curve")
        dl.line(pts, fill=255, width=LARGURA_CONTORNO * fator, joint="curve")
    cam = _Camada(0, 0, LADO, LADO)
    cam.pintar(halo.resize((LADO, LADO), Image.LANCZOS).filter(ImageFilter.GaussianBlur(1.5)), (0, 0, 0), 0.5)
    cam.pintar(linha.resize((LADO, LADO), Image.LANCZOS), AMARELO)
    return cam.recortar()


# ---------------------------------------------------------------------------
# Textos
# ---------------------------------------------------------------------------

def _linha_local(cfg: dict) -> str:
    f = cfg["fazenda"]
    return f"{f['nome']} · {f['municipio']} ({f['uf']})"


def _janela_texto(info: dict) -> str:
    """Meses da imagem daquele ano, em palavras (alguns anos precisaram de maio a setembro)."""
    janela = (info.get("janela") or "").lower()
    if janela.startswith("maio"):
        return "maio a setembro"
    return "junho a agosto"


def _camada_textos_fixos(cfg: dict) -> _Camada:
    y_topo = LADO - FAIXA_INFERIOR
    cam = _Camada(0, y_topo, LADO, FAIXA_INFERIOR)
    texto = _linha_local(cfg)
    fonte = _fonte_que_cabe(texto, 46, LADO - 2 * MARGEM)
    cam.texto((LADO // 2, y_topo + 56), texto, fonte, BRANCO, ancora="ms")
    return cam.recortar()


def _camada_fonte(janela: str) -> _Camada:
    """Linha da fonte das imagens (muda se o ano precisou de outra janela de meses)."""
    y_topo = LADO - 60
    cam = _Camada(0, y_topo, LADO, 60)
    texto = f"Imagens: Landsat (NASA/USGS), {janela}"
    fonte = _fonte_que_cabe(texto, 33, LADO - 2 * MARGEM, negrito=False)
    cam.texto((LADO // 2, y_topo + 40), texto, fonte, CINZA_CLARO, ancora="ms")
    return cam.recortar()


TAMANHO_ANO = 140
TAMANHO_AVISO = 30
TEXTO_AVISO = "em cinza: sem imagem limpa"   # anos "parcial"
CANTOS = ("superior esquerdo", "superior direito", "inferior esquerdo", "inferior direito")


@functools.lru_cache(maxsize=None)
def _medidas_ano() -> tuple[int, int, int]:
    """(largura máxima, altura das letras, largura do aviso) do rótulo do ano, em px."""
    d = ImageDraw.Draw(Image.new("L", (1, 1)))
    f = _fonte(TAMANHO_ANO)
    caixas = [d.textbbox((0, 0), str(a), font=f, anchor="ls") for a in range(1980, 2040)]
    largura = max(b[2] - b[0] for b in caixas)
    altura = max(-b[1] for b in caixas)  # do topo dos algarismos até a linha de base
    aviso = d.textbbox((0, 0), TEXTO_AVISO, font=_fonte(TAMANHO_AVISO), anchor="ls")
    return largura, altura, aviso[2] - aviso[0]


def _caixa_rotulo(canto: str) -> tuple[int, int, int, int, int]:
    """Caixa (x0, y0, x1, y1) ocupada pelo ano + aviso num canto, e a linha de base do ano."""
    largura, altura, largura_aviso = _medidas_ano()
    largura = max(largura, largura_aviso)
    total = altura + 52  # ano + linha do aviso
    x0 = MARGEM if "esquerdo" in canto else LADO - MARGEM - largura
    if "superior" in canto:
        y0 = 36
        base = y0 + altura
    else:
        y0 = LADO - FAIXA_INFERIOR - 30 - total
        base = y0 + total  # o aviso fica acima do ano
    return x0, y0, x0 + largura, y0 + total, base


def _escolher_canto(layout: _Layout, geom_utm) -> str:
    """Canto para o ano: o que menos cobre a fazenda (empate: superior esquerdo)."""
    mascara = Image.new("L", (LADO, LADO), 0)
    d = ImageDraw.Draw(mascara)
    for p in getattr(geom_utm, "geoms", [geom_utm]):
        d.polygon([layout.utm_para_quadro(x, y) for x, y in p.exterior.coords], fill=1, outline=1)
    m = np.asarray(mascara, bool)
    folga = 16  # px em volta do texto (contorno + sombra)
    melhor = None
    for canto in CANTOS:
        x0, y0, x1, y1, _ = _caixa_rotulo(canto)
        cobre = int(m[max(y0 - folga, 0):y1 + folga, max(x0 - folga, 0):x1 + folga].sum())
        if melhor is None or cobre < melhor[0]:
            melhor = (cobre, canto)
    return melhor[1]


def _camada_ano(ano: int, parcial: bool, canto: str) -> _Camada:
    """O ano bem grande num canto (com contorno e sombra) e, se o mosaico daquele ano
    ficou incompleto, um aviso pequeno."""
    x0, y0, x1, y1, base = _caixa_rotulo(canto)
    cam = _Camada(0, max(y0 - 40, 0), LADO, min(y1 + 40, LADO) - max(y0 - 40, 0))
    x, ancora = (x0, "ls") if "esquerdo" in canto else (x1, "rs")
    cam.texto((x, base), str(ano), _fonte(TAMANHO_ANO), BRANCO, ancora=ancora, contorno=5, sombra=10)
    if parcial:
        _, altura, _ = _medidas_ano()
        y_aviso = base + 44 if "superior" in canto else base - altura - 18
        cam.texto((x, y_aviso), TEXTO_AVISO, _fonte(TAMANHO_AVISO), BRANCO, ancora=ancora,
                  contorno=3, sombra=6)
    return cam.recortar()


def _camada_titulo(cfg: dict, primeiro: int, ultimo: int) -> _Camada:
    cam = _Camada(0, 0, LADO, LADO)
    largura = LADO - 2 * MARGEM
    t1 = "A fazenda vista do espaço"
    cam.texto((LADO // 2, 430), t1, _fonte_que_cabe(t1, 84, largura), BRANCO, ancora="ms", sombra=10)
    t2 = f"{primeiro} a {ultimo}"
    cam.texto((LADO // 2, 580), t2, _fonte_que_cabe(t2, 120, largura), AMARELO, ancora="ms", sombra=10)
    t3 = _linha_local(cfg)
    cam.texto((LADO // 2, 690), t3, _fonte_que_cabe(t3, 46, largura), BRANCO, ancora="ms", sombra=8)
    t4 = "Imagens: Landsat (NASA/USGS)"
    cam.texto((LADO // 2, 750), t4, _fonte_que_cabe(t4, 33, largura, negrito=False), CINZA_CLARO,
              ancora="ms", sombra=6)
    return cam.recortar()


# ---------------------------------------------------------------------------
# Imagens dos anos
# ---------------------------------------------------------------------------

def _anos_disponiveis(cfg: dict) -> tuple[list[tuple[int, dict]], list[str]]:
    """Anos com mosaico no cache, de 1985 até o último disponível; e os pulados (com motivo)."""
    pasta = c.CACHE / "landsat"
    indice: dict = c.ler_json(pasta / "indice.json", {}) or {}
    tifs = {int(p.stem) for p in pasta.glob("*.tif") if p.stem.isdigit()}
    chaves = {int(k) for k in indice if str(k).isdigit()}
    if not (tifs | chaves):
        return [], []
    inicio = int(cfg["landsat"]["inicio"])
    fim = max(tifs | chaves)
    anos, pulados = [], []
    for ano in range(inicio, fim + 1):
        info = indice.get(str(ano))
        if info is None:
            motivo = "ainda não processado" if ano not in tifs else "ainda sendo processado (sem registro no índice)"
            pulados.append(f"{ano} ({motivo})")
        elif info.get("situacao") == "sem imagens":
            pulados.append(f"{ano} (sem imagens)")
        elif ano not in tifs:
            pulados.append(f"{ano} (arquivo {ano}.tif não encontrado)")
        else:
            anos.append((ano, info))
    return anos, pulados


def _imagem_base(caminho: Path, cfg: dict, layout: _Layout) -> np.ndarray | None:
    """Mosaico do ano -> quadro base (uint8, LADO x LADO x 3): fundo escuro e a imagem
    em cor verdadeira ampliada e centralizada."""
    import rasterio
    ls = cfg["landsat"]
    try:
        with rasterio.open(caminho) as src:
            if (src.height, src.width) != (layout.grade.altura, layout.grade.largura):
                log.warning("%s: tamanho %dx%d diferente da grade (%dx%d); ano pulado", caminho.name,
                            src.width, src.height, layout.grade.largura, layout.grade.altura)
                return None
            rgb = src.read([1, 2, 3])  # vermelho, verde, azul
    except Exception as e:  # noqa: BLE001
        log.warning("não consegui ler %s (%s); ano pulado", caminho.name, e)
        return None
    img, valido = c.esticar_rgb(rgb, ls["esticamento_min"], ls["esticamento_max"], ls["gama"])
    img[~valido] = SEM_DADO
    grande = Image.fromarray(img, "RGB").resize((layout.largura, layout.altura), Image.LANCZOS)
    quadro = Image.new("RGB", (LADO, LADO), FUNDO)
    quadro.paste(grande, (layout.x0, layout.y0))
    return np.asarray(quadro, np.uint8)


def _para_bytes(quadro: np.ndarray) -> bytes:
    return np.clip(quadro + 0.5, 0, 255).astype(np.uint8).tobytes()


def _compor(base: np.ndarray, camadas) -> np.ndarray:
    q = base.astype(np.float32)  # sempre uma cópia
    for cam in camadas:
        cam.aplicar(q)
    return q


# ---------------------------------------------------------------------------
# Sequência de quadros e codificação
# ---------------------------------------------------------------------------

class _Roteiro:
    """Prepara as camadas e gera os quadros do vídeo, um de cada vez."""

    def __init__(self, cfg: dict, anos: list[tuple[int, dict]], bases: dict[int, np.ndarray],
                 geom_utm, layout: _Layout):
        self.anos = anos
        self.bases = bases
        self.fixas = [_camada_contorno(layout, geom_utm), _camada_textos_fixos(cfg)]
        self.canto = _escolher_canto(layout, geom_utm)
        fontes_por_janela: dict[str, _Camada] = {}
        self.rotulos: dict[int, list[_Camada]] = {}
        for ano, info in anos:
            janela = _janela_texto(info)
            if janela not in fontes_por_janela:
                fontes_por_janela[janela] = _camada_fonte(janela)
            parcial = info.get("situacao") == "parcial"
            self.rotulos[ano] = [_camada_ano(ano, parcial, self.canto), fontes_por_janela[janela]]
        primeiro, ultimo = anos[0][0], anos[-1][0]
        fundo_titulo = bases[primeiro].astype(np.float32) * 0.3 + np.asarray(FUNDO, np.float32) * 0.7
        self.titulo = _compor(fundo_titulo, [_camada_titulo(cfg, primeiro, ultimo)])

    def quadro_do_ano(self, ano: int) -> np.ndarray:
        return _compor(self.bases[ano], self.fixas + self.rotulos[ano])

    @property
    def total(self) -> int:
        n = len(self.anos)
        return (QUADROS_TITULO + QUADROS_TRANSICAO_TITULO + n * QUADROS_ANO - QUADROS_TRANSICAO
                + QUADROS_FINAL)

    def quadros(self):
        """Gera os quadros (bytes RGB24) na ordem do vídeo."""
        titulo = _para_bytes(self.titulo)
        for _ in range(QUADROS_TITULO):
            yield titulo
        primeiro = self.quadro_do_ano(self.anos[0][0])
        for k in range(1, QUADROS_TRANSICAO_TITULO + 1):
            t = k / (QUADROS_TRANSICAO_TITULO + 1)
            yield _para_bytes(self.titulo * (1 - t) + primeiro * t)
        parado = QUADROS_ANO - QUADROS_TRANSICAO
        for i, (ano, _) in enumerate(self.anos):
            quadro = _para_bytes(primeiro if i == 0 else self.quadro_do_ano(ano))
            ultimo = i == len(self.anos) - 1
            for _ in range(parado + (QUADROS_FINAL if ultimo else 0)):
                yield quadro
            if ultimo:
                break
            proximo = self.anos[i + 1][0]
            for k in range(1, QUADROS_TRANSICAO + 1):
                t = k / (QUADROS_TRANSICAO + 1)
                base = (self.bases[ano].astype(np.float32) * (1 - t)
                        + self.bases[proximo].astype(np.float32) * t)
                # o rótulo troca no meio do dissolve (o ano escrito nunca fica "misturado")
                rotulo = ano if t < 0.5 else proximo
                yield _para_bytes(_compor(base, self.fixas + self.rotulos[rotulo]))


def _ffmpeg_exe() -> str:
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception as e:  # noqa: BLE001
        exe = shutil.which("ffmpeg")
        if exe:
            return exe
        raise RuntimeError("ffmpeg não encontrado (instale o pacote imageio-ffmpeg)") from e


def _ffmpeg_tem_fd(exe: str) -> bool:
    """O ffmpeg sabe gravar num arquivo já aberto (protocolo fd:, ffmpeg 6.1 ou mais novo)?"""
    try:
        r = subprocess.run([exe, "-hide_banner", "-protocols"], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return False
    return "fd" in r.stdout.split("Output:")[-1].split()


# Caixas MP4 que contêm outras caixas, no caminho até as tabelas de posição (stco/co64).
_CONTEINERES_MP4 = {b"moov", b"trak", b"mdia", b"minf", b"stbl"}


def _caixas_mp4(dados, inicio: int, fim: int):
    """Percorre as caixas MP4 de dados[inicio:fim]: (tipo, posição, tamanho do cabeçalho, tamanho)."""
    i = inicio
    while i + 8 <= fim:
        tam, tipo = struct.unpack_from(">I4s", dados, i)
        cab = 8
        if tam == 1:
            tam = struct.unpack_from(">Q", dados, i + 8)[0]
            cab = 16
        elif tam == 0:
            tam = fim - i
        if tam < cab or i + tam > fim:
            raise ValueError("arquivo MP4 malformado")
        yield tipo, i, cab, tam
        i += tam


def _deslocar_posicoes(moov: bytearray, inicio: int, fim: int, delta: int) -> None:
    """Soma delta às posições dos trechos de vídeo (tabelas stco/co64) dentro do moov."""
    for tipo, i, cab, tam in _caixas_mp4(moov, inicio, fim):
        if tipo in _CONTEINERES_MP4:
            _deslocar_posicoes(moov, i + cab, i + tam, delta)
        elif tipo in (b"stco", b"co64"):
            fmt, passo = (">I", 4) if tipo == b"stco" else (">Q", 8)
            n = struct.unpack_from(">I", moov, i + cab + 4)[0]
            for k in range(n):
                pos = i + cab + 8 + passo * k
                valor = struct.unpack_from(fmt, moov, pos)[0] + delta
                if tipo == b"stco" and valor > 0xFFFFFFFF:
                    raise ValueError("vídeo grande demais para mover o índice (stco)")
                struct.pack_into(fmt, moov, pos, valor)


def _mover_indice_para_inicio(caminho: Path) -> None:
    """Equivalente ao "-movflags +faststart": põe o índice (moov) antes dos dados (mdat),
    para o vídeo começar a tocar antes de baixar inteiro (WhatsApp, navegador)."""
    dados = caminho.read_bytes()
    caixas = list(_caixas_mp4(dados, 0, len(dados)))
    tipos = [t for t, *_ in caixas]
    if b"moov" not in tipos or b"mdat" not in tipos:
        raise ValueError("MP4 sem moov/mdat")
    i_moov, i_mdat = tipos.index(b"moov"), tipos.index(b"mdat")
    if i_moov < i_mdat:
        return
    _, pos, _, tam = caixas[i_moov]
    moov = bytearray(dados[pos:pos + tam])
    _deslocar_posicoes(moov, 0, len(moov), tam)
    partes = []
    for k, (_, pos_k, _, tam_k) in enumerate(caixas):
        if k == i_mdat:
            partes.append(bytes(moov))
        if k != i_moov:
            partes.append(dados[pos_k:pos_k + tam_k])
    caminho.write_bytes(b"".join(partes))


def _codificar(roteiro: _Roteiro, destino: Path, crf: int, titulo: str) -> None:
    """Envia os quadros crus ao ffmpeg (stdin) e grava o MP4 em destino.

    Sempre que possível o ffmpeg escreve num arquivo aberto aqui pelo Python (protocolo fd:)
    em vez de criar o arquivo ele mesmo: em algumas máquinas (antivírus, políticas da empresa)
    executáveis não assinados, como o ffmpeg do imageio-ffmpeg, não podem abrir arquivos.
    Nesse caso o "+faststart" é feito em Python, porque o ffmpeg precisaria reabrir a saída.
    """
    exe = _ffmpeg_exe()
    usar_fd = _ffmpeg_tem_fd(exe)
    cmd = [
        exe, "-y", "-hide_banner", "-loglevel", "error", "-nostats",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{LADO}x{LADO}", "-r", str(FPS), "-i", "-",
        "-an",
        "-vf", ("scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,"
                "setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=tv"),
        "-c:v", "libx264", "-preset", "slow", "-crf", str(crf),
        "-profile:v", "high", "-level:v", "4.0", "-pix_fmt", "yuv420p",
        "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709", "-color_range", "tv",
        "-metadata", f"title={titulo}",
        "-f", "mp4",
    ]
    cmd += ["fd:"] if usar_fd else ["-movflags", "+faststart", str(destino)]
    with contextlib.ExitStack() as pilha:
        erros = pilha.enter_context(tempfile.TemporaryFile())
        saida = pilha.enter_context(open(destino, "w+b")) if usar_fd else subprocess.DEVNULL
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=saida, stderr=erros)
        try:
            for q in roteiro.quadros():
                proc.stdin.write(q)
            proc.stdin.close()
        except OSError:  # o ffmpeg parou no meio; a mensagem de erro vem abaixo
            pass
        codigo = proc.wait()
        if codigo != 0:
            erros.seek(0)
            msg = erros.read().decode("utf-8", "replace").strip()
            raise RuntimeError(f"ffmpeg falhou (código {codigo}): {msg[-1500:]}")
    if usar_fd:
        _mover_indice_para_inicio(destino)


def executar(cfg: dict, **_) -> None:
    saidas = c.RAIZ / "saidas"
    saidas.mkdir(parents=True, exist_ok=True)

    anos, pulados = _anos_disponiveis(cfg)
    grade = c.grade_trabalho(cfg, 30.0)
    _, geom_utm, _ = c.carregar_perimetro()
    layout = _Layout(grade)

    bases: dict[int, np.ndarray] = {}
    for ano, _info in anos:
        base = _imagem_base(c.CACHE / "landsat" / f"{ano}.tif", cfg, layout)
        if base is None:
            pulados.append(f"{ano} (arquivo ilegível ou fora da grade)")
        else:
            bases[ano] = base
    anos = [(a, i) for a, i in anos if a in bases]
    pulados.sort()
    log.info("anos pulados: %s", ", ".join(pulados) if pulados else "nenhum")
    if not anos:
        log.warning("nenhum mosaico anual do Landsat no cache; rode antes a etapa 'landsat_historico'")
        return
    log.info("%d anos entram no vídeo (%d a %d)", len(anos), anos[0][0], anos[-1][0])

    roteiro = _Roteiro(cfg, anos, bases, geom_utm, layout)
    previa = saidas / "timelapse_previa.png"
    Image.fromarray(np.clip(roteiro.quadro_do_ano(anos[-1][0]) + 0.5, 0, 255).astype(np.uint8)).save(previa)

    destino = saidas / "timelapse.mp4"
    temporario = saidas / "timelapse.tmp.mp4"
    titulo = f"A fazenda vista do espaço — {anos[0][0]} a {anos[-1][0]}"
    crf = CRF_INICIAL
    try:
        while True:
            _codificar(roteiro, temporario, crf, titulo)
            tamanho = temporario.stat().st_size
            if tamanho < LIMITE_BYTES or crf >= CRF_MAXIMO:
                break
            log.info("vídeo com %.1f MB (CRF %d); refazendo com mais compressão", tamanho / 1e6, crf)
            crf = min(crf + 4, CRF_MAXIMO)
        os.replace(temporario, destino)
    finally:
        if temporario.exists():
            temporario.unlink()

    duracao = roteiro.total / FPS
    if tamanho >= LIMITE_BYTES:
        log.warning("o vídeo ficou com %.1f MB, acima do limite de %.1f MB", tamanho / 1e6, LIMITE_BYTES / 1e6)
    log.info("vídeo: %s (%.1f s, %d quadros, %.1f MB, CRF %d); prévia: %s",
             destino.relative_to(c.RAIZ), duracao, roteiro.total, tamanho / 1e6, crf,
             previa.relative_to(c.RAIZ))
