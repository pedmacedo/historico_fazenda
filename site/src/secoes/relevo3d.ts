/**
 * Seção "Relevo em 3D".
 *
 * Mostra o modelo de elevação (Copernicus DEM 30 m) com a imagem de satélite
 * por cima e um exagero vertical ajustável, para a baixada ao norte da
 * fazenda (a parte que alaga) ficar evidente.
 *
 * Unidades da cena: 1 unidade = 1 km.
 * Eixos: X aponta para o leste, Y para cima e Z para o sul (o norte fica em -Z).
 *
 * Renderiza sob demanda: só desenha um quadro quando algo muda (câmera,
 * exagero, tamanho da tela), nunca num laço contínuo.
 */
import {
  BufferAttribute,
  BufferGeometry,
  CanvasTexture,
  Color,
  DirectionalLight,
  DoubleSide,
  HemisphereLight,
  MathUtils,
  Mesh,
  MeshBasicMaterial,
  MeshLambertMaterial,
  PerspectiveCamera,
  PlaneGeometry,
  Scene,
  Shape,
  ShapeGeometry,
  Spherical,
  SRGBColorSpace,
  Sprite,
  SpriteMaterial,
  Texture,
  TextureLoader,
  TOUCH,
  Vector3,
  WebGLRenderer,
} from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import "./relevo3d.css";

export interface OpcoesRelevo {
  interativo?: boolean;
  exageroInicial?: number;
}

export interface Relevo3D {
  destruir(): void;
  /** dataURL PNG do quadro atual ("" se o 3D não pôde ser mostrado). */
  imagem(): string;
}

// ---------------------------------------------------------------------------
// Dados
// ---------------------------------------------------------------------------

interface ResumoRelevo {
  min_m: number;
  max_m: number;
  desnivel_m: number;
}

interface DadosRelevo {
  largura: number;
  altura: number;
  res_m: number;
  alturas_dm: number[];
  /** Estatísticas só DENTRO do perímetro da fazenda. */
  resumo: ResumoRelevo;
}

function ehNumero(valor: unknown): valor is number {
  return typeof valor === "number" && Number.isFinite(valor);
}

function validarDados(bruto: unknown): DadosRelevo {
  const d = bruto as Partial<DadosRelevo> | null;
  const r = d?.resumo as Partial<ResumoRelevo> | undefined;
  if (
    !d ||
    !ehNumero(d.largura) ||
    !ehNumero(d.altura) ||
    !ehNumero(d.res_m) ||
    d.largura < 2 ||
    d.altura < 2 ||
    !Array.isArray(d.alturas_dm) ||
    d.alturas_dm.length !== d.largura * d.altura ||
    !r ||
    !ehNumero(r.min_m) ||
    !ehNumero(r.max_m) ||
    !ehNumero(r.desnivel_m)
  ) {
    throw new Error("alturas.json em formato inesperado");
  }
  return d as DadosRelevo;
}

// ---------------------------------------------------------------------------
// Constantes
// ---------------------------------------------------------------------------

const EXAGERO_MINIMO = 1;
const EXAGERO_MAXIMO = 10;
const EXAGERO_PADRAO = 4;

/** Espessura do "bloco" abaixo do ponto mais baixo (km, já na escala da cena). */
const ESPESSURA_BASE_KM = 0.12;

/** Vista inicial: de sul-sudoeste, olhando para o norte, inclinada ~45°. */
const AZIMUTE_INICIAL = MathUtils.degToRad(-25); // a partir do sul, negativo = para oeste
/** Em tela "em pé" (celular), vem mais do sul: o bloco fica mais estreito e aparece maior. */
const AZIMUTE_INICIAL_RETRATO = MathUtils.degToRad(-12);
const INCLINACAO_INICIAL = MathUtils.degToRad(45); // acima do horizonte

/** Limites da câmera nos controles. */
const ANGULO_POLAR_MAXIMO = MathUtils.degToRad(72); // nunca abaixo do terreno
const DISTANCIA_MINIMA_KM = 1.5;
const RAIO_MAXIMO_DO_ALVO_KM = 1.8;

const DURACAO_TRANSICAO_MS = 700;

const COR_DESTAQUE = "#ffd21f";
const COR_FUNDO = "#12140f";
const COR_SAIA_TOPO = 0x8a6142;
const COR_SAIA_BASE = 0x2e2015;

const TEXTO_FONTES = "Imagem: Sentinel-2 (ESA/Copernicus) · Relevo: Copernicus DEM 30 m";

const formatoInteiro = new Intl.NumberFormat("pt-BR", { maximumFractionDigits: 0 });
const formatoExagero = new Intl.NumberFormat("pt-BR", { maximumFractionDigits: 1 });

// ---------------------------------------------------------------------------
// Utilidades
// ---------------------------------------------------------------------------

function criar<K extends keyof HTMLElementTagNameMap>(
  etiqueta: K,
  classe: string,
  texto?: string,
): HTMLElementTagNameMap[K] {
  const elemento = document.createElement(etiqueta);
  elemento.className = classe;
  if (texto !== undefined) elemento.textContent = texto;
  return elemento;
}

/** "cerca de 60 m": arredonda para 5 m quando o valor é grande. */
function arredondarDesnivel(metros: number): number {
  return metros < 20 ? Math.round(metros) : Math.round(metros / 5) * 5;
}

function textoExplicacao(exagero: number, desnivelM: number): string {
  const inicio =
    "O relevo de verdade é suave: na fazenda, a diferença entre o ponto mais baixo " +
    `e o mais alto é de cerca de ${formatoInteiro.format(arredondarDesnivel(desnivelM))} m.`;
  if (exagero <= 1) return `${inicio} Agora você está vendo as alturas no tamanho real.`;
  return `${inicio} Aqui as alturas aparecem ${formatoExagero.format(exagero)} vezes maiores, só para enxergar melhor.`;
}

function prefereMenosMovimento(): boolean {
  return window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;
}

/** Compara a média das alturas do terço norte com a do terço sul da caixa. */
function descreverInclinacao(dados: DadosRelevo): string {
  const { largura, altura, alturas_dm } = dados;
  const terco = Math.max(1, Math.floor(altura / 3));
  const media = (linhaInicial: number): number => {
    let soma = 0;
    for (let i = linhaInicial * largura; i < (linhaInicial + terco) * largura; i++) soma += alturas_dm[i];
    return soma / (terco * largura) / 10;
  };
  const norte = media(0);
  const sul = media(altura - terco);
  if (sul - norte > 3) {
    return "O terreno é mais baixo ao norte, onde fica a baixada, e sobe em direção ao sul.";
  }
  if (norte - sul > 3) return "O terreno é mais alto ao norte e desce em direção ao sul.";
  return "";
}

// ---------------------------------------------------------------------------
// Geometria
// ---------------------------------------------------------------------------

interface Terreno {
  geometria: PlaneGeometry;
  saia: BufferGeometry;
  /** Para cada vértice da saia: índice do vértice do terreno (borda de cima) ou -1 (base). */
  ligacaoSaia: Int32Array;
  /** Altura de cada vértice acima do ponto mais baixo, em km, sem exagero. */
  alturasKm: Float32Array;
  larguraKm: number;
  profundidadeKm: number;
  alturaMaximaKm: number;
}

function criarTerreno(dados: DadosRelevo): Terreno {
  const { largura, altura, res_m } = dados;
  // Os vértices ficam nos CENTROS das células de 30 m.
  const larguraKm = ((largura - 1) * res_m) / 1000;
  const profundidadeKm = ((altura - 1) * res_m) / 1000;

  const geometria = new PlaneGeometry(larguraKm, profundidadeKm, largura - 1, altura - 1);
  // Deita o plano: a linha 0 (norte) vai para -Z.
  geometria.rotateX(-Math.PI / 2);

  // A textura cobre a caixa inteira (inclusive a meia célula de cada borda).
  const uv = geometria.getAttribute("uv");
  for (let linha = 0; linha < altura; linha++) {
    for (let coluna = 0; coluna < largura; coluna++) {
      uv.setXY(linha * largura + coluna, (coluna + 0.5) / largura, 1 - (linha + 0.5) / altura);
    }
  }
  uv.needsUpdate = true;

  const alturasKm = new Float32Array(dados.alturas_dm.length);
  let alturaMaximaKm = 0;
  for (let i = 0; i < alturasKm.length; i++) {
    alturasKm[i] = dados.alturas_dm[i] / 10000; // decímetros -> km
    if (alturasKm[i] > alturaMaximaKm) alturaMaximaKm = alturasKm[i];
  }

  // "Saia": as quatro laterais do bloco, cor de terra, do terreno até a base.
  // Cada lado é percorrido no sentido em que (direção × cima) aponta para fora,
  // para os triângulos ficarem virados para fora.
  const sequencia = (n: number, indice: (k: number) => number): number[] =>
    Array.from({ length: n }, (_, k) => indice(k));
  const lados: { indices: number[]; normal: [number, number, number] }[] = [
    // sul: última linha, de oeste para leste
    { indices: sequencia(largura, (k) => (altura - 1) * largura + k), normal: [0, 0, 1] },
    // norte: primeira linha, de leste para oeste
    { indices: sequencia(largura, (k) => largura - 1 - k), normal: [0, 0, -1] },
    // leste: última coluna, de sul para norte
    { indices: sequencia(altura, (k) => (altura - 1 - k) * largura + largura - 1), normal: [1, 0, 0] },
    // oeste: primeira coluna, de norte para sul
    { indices: sequencia(altura, (k) => k * largura), normal: [-1, 0, 0] },
  ];

  const totalVertices = lados.reduce((soma, lado) => soma + lado.indices.length * 2, 0);
  const posicoes = new Float32Array(totalVertices * 3);
  const normais = new Float32Array(totalVertices * 3);
  const cores = new Float32Array(totalVertices * 3);
  const ligacaoSaia = new Int32Array(totalVertices);
  const triangulos: number[] = [];
  const corTopo = new Color(COR_SAIA_TOPO);
  const corBase = new Color(COR_SAIA_BASE);
  const posicaoTerreno = geometria.getAttribute("position");

  let v = 0;
  for (const lado of lados) {
    const primeiro = v;
    for (const indice of lado.indices) {
      const x = posicaoTerreno.getX(indice);
      const z = posicaoTerreno.getZ(indice);
      // vértice de cima (acompanha o terreno)
      posicoes.set([x, 0, z], v * 3);
      normais.set(lado.normal, v * 3);
      cores.set([corTopo.r, corTopo.g, corTopo.b], v * 3);
      ligacaoSaia[v] = indice;
      v++;
      // vértice da base
      posicoes.set([x, -ESPESSURA_BASE_KM, z], v * 3);
      normais.set(lado.normal, v * 3);
      cores.set([corBase.r, corBase.g, corBase.b], v * 3);
      ligacaoSaia[v] = -1;
      v++;
    }
    for (let k = 0; k < lado.indices.length - 1; k++) {
      const topo = primeiro + k * 2;
      const base = topo + 1;
      const topoSeguinte = topo + 2;
      const baseSeguinte = topo + 3;
      triangulos.push(base, baseSeguinte, topo, topo, baseSeguinte, topoSeguinte);
    }
  }

  const saia = new BufferGeometry();
  saia.setAttribute("position", new BufferAttribute(posicoes, 3));
  saia.setAttribute("normal", new BufferAttribute(normais, 3));
  saia.setAttribute("color", new BufferAttribute(cores, 3));
  saia.setIndex(triangulos);

  return { geometria, saia, ligacaoSaia, alturasKm, larguraKm, profundidadeKm, alturaMaximaKm };
}

/** Desloca os vértices pela altura × exagero (sem recriar nada). */
function aplicarExagero(terreno: Terreno, exagero: number): void {
  const posicao = terreno.geometria.getAttribute("position");
  for (let i = 0; i < terreno.alturasKm.length; i++) {
    posicao.setY(i, terreno.alturasKm[i] * exagero);
  }
  posicao.needsUpdate = true;
  terreno.geometria.computeVertexNormals();
  terreno.geometria.computeBoundingSphere();

  const posicaoSaia = terreno.saia.getAttribute("position");
  for (let v = 0; v < terreno.ligacaoSaia.length; v++) {
    const indice = terreno.ligacaoSaia[v];
    if (indice >= 0) posicaoSaia.setY(v, terreno.alturasKm[indice] * exagero);
  }
  posicaoSaia.needsUpdate = true;
  terreno.saia.computeBoundingSphere();
}

/** Seta amarela "N" deitada ao norte do bloco (aparece também na imagem exportada). */
interface IndicadorNorte {
  seta: Mesh<ShapeGeometry, MeshBasicMaterial>;
  letra: Sprite;
  texturaLetra: CanvasTexture;
  /** Pontos que precisam aparecer no enquadramento. */
  pontos: Vector3[];
}

function criarIndicadorNorte(profundidadeKm: number, familiaFonte: string): IndicadorNorte {
  // Seta com haste (cabeça triangular + haste), apontando para +Y da forma.
  const comprimento = 0.8;
  const cabeca = 0.36;
  const meiaLargura = 0.26; // cabeça
  const meiaHaste = 0.08;
  const forma = new Shape();
  forma.moveTo(0, comprimento);
  forma.lineTo(meiaLargura, comprimento - cabeca);
  forma.lineTo(meiaHaste, comprimento - cabeca);
  forma.lineTo(meiaHaste, 0);
  forma.lineTo(-meiaHaste, 0);
  forma.lineTo(-meiaHaste, comprimento - cabeca);
  forma.lineTo(-meiaLargura, comprimento - cabeca);
  forma.closePath();
  const geometriaSeta = new ShapeGeometry(forma);
  geometriaSeta.rotateX(-Math.PI / 2); // deita a seta; +Y da forma vira -Z (norte)

  const inicioZ = -profundidadeKm / 2 - 0.25;
  const seta = new Mesh(
    geometriaSeta,
    new MeshBasicMaterial({ color: COR_DESTAQUE, side: DoubleSide }),
  );
  seta.position.set(0, 0.002, inicioZ);

  const tela = document.createElement("canvas");
  tela.width = 128;
  tela.height = 128;
  const contexto = tela.getContext("2d");
  if (contexto) {
    contexto.beginPath();
    contexto.arc(64, 64, 58, 0, Math.PI * 2);
    contexto.fillStyle = COR_DESTAQUE;
    contexto.fill();
    contexto.lineWidth = 8;
    contexto.strokeStyle = COR_FUNDO;
    contexto.stroke();
    contexto.fillStyle = COR_FUNDO;
    contexto.font = `700 76px ${familiaFonte || "sans-serif"}`;
    contexto.textAlign = "center";
    contexto.textBaseline = "middle";
    contexto.fillText("N", 64, 68);
  }
  const texturaLetra = new CanvasTexture(tela);
  texturaLetra.colorSpace = SRGBColorSpace;
  const letra = new Sprite(new SpriteMaterial({ map: texturaLetra, depthTest: false }));
  const tamanhoLetra = 0.45;
  letra.scale.set(tamanhoLetra, tamanhoLetra, 1);
  const letraZ = inicioZ - comprimento - 0.3;
  letra.position.set(0, 0.22, letraZ);
  letra.renderOrder = 10;

  const pontos = [
    new Vector3(-meiaHaste, 0, inicioZ),
    new Vector3(meiaHaste, 0, inicioZ),
    new Vector3(-meiaLargura, 0, inicioZ - comprimento + cabeca),
    new Vector3(meiaLargura, 0, inicioZ - comprimento + cabeca),
    new Vector3(0, 0, inicioZ - comprimento),
    new Vector3(0, 0.22 + tamanhoLetra / 2, letraZ),
    new Vector3(0, 0.22 - tamanhoLetra / 2, letraZ),
  ];
  return { seta, letra, texturaLetra, pontos };
}

// ---------------------------------------------------------------------------
// Enquadramento da câmera
// ---------------------------------------------------------------------------

interface Vista {
  posicao: Vector3;
  alvo: Vector3;
}

/**
 * Procura a menor distância em que todos os pontos cabem na tela, olhando
 * na direção pedida, e recentraliza o alvo no meio do que aparece.
 */
function enquadrar(
  camera: PerspectiveCamera,
  pontos: Vector3[],
  alvoInicial: Vector3,
  direcao: Vector3,
): Vista {
  const margemX = 0.92;
  const margemY = 0.9;
  const alvo = alvoInicial.clone();
  const naCamera = new Vector3();
  const projetado = new Vector3();
  const direita = new Vector3();
  const cima = new Vector3();

  const posicionar = (distancia: number): void => {
    camera.position.copy(alvo).addScaledVector(direcao, distancia);
    camera.lookAt(alvo);
    camera.updateMatrixWorld();
  };

  const medir = (): { minX: number; maxX: number; minY: number; maxY: number } | null => {
    let minX = Infinity;
    let maxX = -Infinity;
    let minY = Infinity;
    let maxY = -Infinity;
    for (const ponto of pontos) {
      naCamera.copy(ponto).applyMatrix4(camera.matrixWorldInverse);
      if (naCamera.z > -camera.near) return null; // atrás da câmera
      projetado.copy(ponto).project(camera);
      minX = Math.min(minX, projetado.x);
      maxX = Math.max(maxX, projetado.x);
      minY = Math.min(minY, projetado.y);
      maxY = Math.max(maxY, projetado.y);
    }
    return { minX, maxX, minY, maxY };
  };

  let distancia = 10;
  for (let rodada = 0; rodada < 3; rodada++) {
    let perto = 0.2;
    let longe = 80;
    for (let passo = 0; passo < 40; passo++) {
      const meio = (perto + longe) / 2;
      posicionar(meio);
      const caixa = medir();
      const cabe =
        caixa !== null &&
        Math.max(-caixa.minX, caixa.maxX) <= margemX &&
        Math.max(-caixa.minY, caixa.maxY) <= margemY;
      if (cabe) longe = meio;
      else perto = meio;
    }
    distancia = longe;
    posicionar(distancia);
    const caixa = medir();
    if (!caixa) break;
    // Desloca o alvo para o centro do que aparece na tela.
    const meiaAltura = Math.tan(MathUtils.degToRad(camera.fov) / 2) * distancia;
    const meiaLargura = meiaAltura * camera.aspect;
    direita.setFromMatrixColumn(camera.matrixWorld, 0);
    cima.setFromMatrixColumn(camera.matrixWorld, 1);
    alvo
      .addScaledVector(direita, ((caixa.minX + caixa.maxX) / 2) * meiaLargura)
      .addScaledVector(cima, ((caixa.minY + caixa.maxY) / 2) * meiaAltura);
  }
  posicionar(distancia);
  return { posicao: camera.position.clone(), alvo };
}

// ---------------------------------------------------------------------------
// Montagem
// ---------------------------------------------------------------------------

export async function montarRelevo3D(
  container: HTMLElement,
  baseDados: string,
  opcoes: OpcoesRelevo = {},
): Promise<Relevo3D> {
  const interativo = opcoes.interativo !== false;
  const exageroPedido = Number(opcoes.exageroInicial ?? EXAGERO_PADRAO);
  let exagero = MathUtils.clamp(
    Number.isFinite(exageroPedido) ? exageroPedido : EXAGERO_PADRAO,
    EXAGERO_MINIMO,
    EXAGERO_MAXIMO,
  );
  if (interativo) exagero = Math.round(exagero); // o controle anda de 1 em 1

  const urlAlturas = `${baseDados}relevo/alturas.json`;
  const urlTextura = `${baseDados}relevo/textura.jpg`;

  // --- Estrutura da página ---------------------------------------------------
  const raiz = criar("div", interativo ? "relevo" : "relevo relevo-estatico");
  const palco = criar("div", "relevo-palco");
  const aviso = criar("p", "relevo-aviso", "Carregando o relevo…");
  aviso.setAttribute("role", "status");
  palco.append(aviso);
  raiz.append(palco);
  container.append(raiz);

  const semRelevo: Relevo3D = { destruir: () => raiz.remove(), imagem: () => "" };
  const mostrarErro = (mensagem: string): void => {
    aviso.textContent = mensagem;
    aviso.classList.add("relevo-aviso-erro");
  };

  // A imagem começa a baixar junto com as alturas.
  const promessaTextura: Promise<Texture | null> = new TextureLoader()
    .loadAsync(urlTextura)
    .then(
      (textura) => textura,
      (erro: unknown) => {
        console.error("Relevo 3D: falha ao carregar a textura", erro);
        return null;
      },
    );

  let dados: DadosRelevo;
  try {
    const resposta = await fetch(urlAlturas);
    if (!resposta.ok) throw new Error(`HTTP ${resposta.status} em ${urlAlturas}`);
    dados = validarDados(await resposta.json());
  } catch (erro) {
    console.error("Relevo 3D: falha ao carregar as alturas", erro);
    mostrarErro("Não foi possível carregar o relevo. Verifique a internet e recarregue a página.");
    void promessaTextura.then((textura) => textura?.dispose());
    return semRelevo;
  }
  const { resumo } = dados;

  // --- Textos fixos (alturas, nota e fontes) ----------------------------------
  const informacoes = criar("div", "relevo-informacoes");
  const listaAlturas = criar("ul", "relevo-alturas");
  listaAlturas.setAttribute("aria-label", "Altitudes acima do nível do mar");
  const itemAltura = (rotulo: string, valor: string, classe: string): HTMLLIElement => {
    const item = criar("li", `relevo-altura ${classe}`);
    item.append(`${rotulo} `, criar("strong", "relevo-valor", valor));
    return item;
  };
  listaAlturas.append(
    itemAltura(
      "Ponto mais alto da fazenda:",
      `${formatoInteiro.format(resumo.max_m)} m`,
      "relevo-altura-alto",
    ),
    itemAltura("Baixada (ao norte):", `~${formatoInteiro.format(resumo.min_m)} m`, "relevo-altura-baixo"),
  );
  const explicacao = criar("p", "relevo-explicacao", textoExplicacao(exagero, resumo.desnivel_m));
  const nota = criar(
    "p",
    "relevo-nota",
    "Atenção: o satélite mede a altura da superfície, incluindo a copa das árvores. " +
      "Por isso as matas, como a da beira d'água, aparecem um pouco mais altas que o chão de verdade.",
  );
  const fontes = criar("p", "relevo-fontes", TEXTO_FONTES);
  informacoes.append(listaAlturas, nota, fontes);
  raiz.append(informacoes);

  // --- WebGL -------------------------------------------------------------------
  let renderizador: WebGLRenderer;
  try {
    renderizador = new WebGLRenderer({
      antialias: true,
      alpha: true,
      preserveDrawingBuffer: !interativo,
    });
  } catch (erro) {
    console.warn("Relevo 3D: WebGL indisponível", erro);
    palco.classList.add("relevo-palco-plano");
    aviso.textContent =
      "Este aparelho não consegue mostrar o relevo em 3D. Abaixo está a fazenda vista de cima.";
    const imagemPlana = criar("img", "relevo-imagem-plana");
    imagemPlana.src = urlTextura;
    imagemPlana.alt =
      "Imagem de satélite da fazenda vista de cima, com o contorno da propriedade em amarelo. O norte fica para cima.";
    palco.append(imagemPlana);
    void promessaTextura.then((textura) => textura?.dispose());
    return semRelevo;
  }

  const textura = await promessaTextura;
  if (!textura) {
    renderizador.dispose();
    renderizador.forceContextLoss();
    mostrarErro("Não foi possível carregar a imagem do relevo. Verifique a internet e recarregue a página.");
    return semRelevo;
  }
  textura.colorSpace = SRGBColorSpace;
  textura.anisotropy = Math.min(8, renderizador.capabilities.getMaxAnisotropy());

  renderizador.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderizador.setClearColor(0x000000, 0);

  const tela = renderizador.domElement;
  tela.classList.add("relevo-tela");
  tela.setAttribute("role", "img");
  const inclinacao = descreverInclinacao(dados);
  const atualizarDescricao = (): void => {
    tela.setAttribute(
      "aria-label",
      "Relevo da fazenda em 3D, com a imagem de satélite por cima e o contorno da fazenda em amarelo. " +
        `As alturas estão exageradas ${formatoExagero.format(exagero)} vezes. ${inclinacao}`.trim(),
    );
  };
  atualizarDescricao();
  palco.prepend(tela);

  // --- Cena ----------------------------------------------------------------------
  const cena = new Scene();
  const terreno = criarTerreno(dados);
  aplicarExagero(terreno, exagero);

  const materialTerreno = new MeshLambertMaterial({ map: textura });
  const malhaTerreno = new Mesh(terreno.geometria, materialTerreno);
  const materialSaia = new MeshLambertMaterial({ vertexColors: true });
  const malhaSaia = new Mesh(terreno.saia, materialSaia);
  const norte = criarIndicadorNorte(
    terreno.profundidadeKm,
    getComputedStyle(raiz).fontFamily,
  );
  cena.add(malhaTerreno, malhaSaia, norte.seta, norte.letra);

  // Luz suave do céu + "sol" vindo do noroeste (como num mapa de relevo sombreado).
  cena.add(new HemisphereLight(0xfff6e0, 0x4a3b2a, 2.1));
  const sol = new DirectionalLight(0xffffff, 1.9);
  sol.position.set(-3, 4, -2.5);
  cena.add(sol);

  const camera = new PerspectiveCamera(40, 1, 0.05, 200);
  const cameraAuxiliar = camera.clone();

  const pontosParaEnquadrar = (): Vector3[] => {
    const x = terreno.larguraKm / 2;
    const z = terreno.profundidadeKm / 2;
    const topo = terreno.alturaMaximaKm * exagero;
    const pontos: Vector3[] = [];
    for (const px of [-x, x]) {
      for (const pz of [-z, z]) {
        pontos.push(new Vector3(px, -ESPESSURA_BASE_KM, pz), new Vector3(px, topo, pz));
      }
    }
    return pontos.concat(norte.pontos);
  };

  const calcularVistaInicial = (): Vista => {
    cameraAuxiliar.aspect = camera.aspect;
    cameraAuxiliar.updateProjectionMatrix();
    const azimute = camera.aspect < 0.85 ? AZIMUTE_INICIAL_RETRATO : AZIMUTE_INICIAL;
    const direcao = new Vector3().setFromSpherical(
      new Spherical(1, Math.PI / 2 - INCLINACAO_INICIAL, azimute),
    );
    const alvo = new Vector3(0, (terreno.alturaMaximaKm * exagero - ESPESSURA_BASE_KM) / 2, 0);
    return enquadrar(cameraAuxiliar, pontosParaEnquadrar(), alvo, direcao);
  };

  // --- Desenho sob demanda ----------------------------------------------------------
  let destruido = false;
  let quadroPedido = 0;
  let usuarioMexeu = false;
  let controles: OrbitControls | null = null;

  interface Transicao {
    inicio: number;
    de: Spherical;
    para: Spherical;
    alvoDe: Vector3;
    alvoPara: Vector3;
  }
  let transicao: Transicao | null = null;

  const renderizar = (): void => {
    if (!destruido) renderizador.render(cena, camera);
  };

  const quadro = (agora: number): void => {
    quadroPedido = 0;
    if (destruido) return;
    let continuar = false;
    if (transicao) {
      continuar = passoTransicao(transicao, agora);
      if (!continuar) {
        transicao = null;
        if (controles) {
          controles.enabled = true;
          controles.update();
        }
      }
    } else if (controles) {
      continuar = controles.update(); // inércia do giro
    }
    renderizar();
    if (continuar) pedirQuadro();
  };

  function pedirQuadro(): void {
    if (!quadroPedido && !destruido) quadroPedido = requestAnimationFrame(quadro);
  }

  const relativo = new Vector3();
  function passoTransicao(t: Transicao, agora: number): boolean {
    const progresso = Math.min(1, (agora - t.inicio) / DURACAO_TRANSICAO_MS);
    const suave = 1 - Math.pow(1 - progresso, 3);
    let deltaTheta = t.para.theta - t.de.theta;
    deltaTheta = Math.atan2(Math.sin(deltaTheta), Math.cos(deltaTheta)); // caminho mais curto
    const atual = new Spherical(
      MathUtils.lerp(t.de.radius, t.para.radius, suave),
      MathUtils.lerp(t.de.phi, t.para.phi, suave),
      t.de.theta + deltaTheta * suave,
    );
    const alvo = new Vector3().lerpVectors(t.alvoDe, t.alvoPara, suave);
    camera.position.copy(alvo).add(relativo.setFromSpherical(atual));
    camera.lookAt(alvo);
    if (controles) controles.target.copy(alvo);
    return progresso < 1;
  }

  const irParaVistaInicial = (animar: boolean): void => {
    const vista = calcularVistaInicial();
    usuarioMexeu = false;
    if (controles) {
      controles.cursor.copy(vista.alvo);
      controles.maxDistance = Math.max(vista.posicao.distanceTo(vista.alvo) * 2, DISTANCIA_MINIMA_KM * 3);
    }
    if (animar && controles && !prefereMenosMovimento()) {
      // Zera a inércia que estiver sobrando antes de animar.
      controles.enableDamping = false;
      controles.update();
      controles.enableDamping = true;
      controles.enabled = false;
      transicao = {
        inicio: performance.now(),
        de: new Spherical().setFromVector3(relativo.copy(camera.position).sub(controles.target)),
        para: new Spherical().setFromVector3(relativo.copy(vista.posicao).sub(vista.alvo)),
        alvoDe: controles.target.clone(),
        alvoPara: vista.alvo.clone(),
      };
      pedirQuadro();
      return;
    }
    transicao = null;
    camera.position.copy(vista.posicao);
    camera.lookAt(vista.alvo);
    if (controles) {
      controles.enabled = true;
      controles.target.copy(vista.alvo);
      controles.update();
    }
  };

  // --- Tamanho -------------------------------------------------------------------------
  let larguraAtual = 0;
  let alturaAtual = 0;
  const ajustarTamanho = (): void => {
    if (destruido) return;
    const largura = Math.max(1, Math.round(palco.clientWidth || 960));
    const altura = Math.max(1, Math.round(palco.clientHeight || 720));
    if (largura === larguraAtual && altura === alturaAtual) return;
    larguraAtual = largura;
    alturaAtual = altura;
    renderizador.setSize(largura, altura, false);
    camera.aspect = largura / altura;
    camera.updateProjectionMatrix();
    if (!usuarioMexeu && !transicao) irParaVistaInicial(false);
    renderizar(); // já no mesmo quadro, para não piscar
  };
  const observador = new ResizeObserver(ajustarTamanho);
  observador.observe(palco);

  const aoRestaurarContexto = (): void => pedirQuadro();
  tela.addEventListener("webglcontextrestored", aoRestaurarContexto);

  // --- Controles (só no modo interativo) --------------------------------------------------
  if (interativo) {
    controles = new OrbitControls(camera, tela);
    controles.enableDamping = true;
    controles.dampingFactor = 0.12;
    controles.rotateSpeed = 0.8;
    controles.screenSpacePanning = false; // arrastar com dois dedos anda no plano, sem afundar
    controles.minPolarAngle = 0;
    controles.maxPolarAngle = ANGULO_POLAR_MAXIMO;
    controles.minDistance = DISTANCIA_MINIMA_KM;
    controles.maxTargetRadius = RAIO_MAXIMO_DO_ALVO_KM;
    controles.touches = { ONE: TOUCH.ROTATE, TWO: TOUCH.DOLLY_PAN };
    controles.cursorStyle = "grab";
    controles.addEventListener("start", () => {
      usuarioMexeu = true;
    });
    controles.addEventListener("change", pedirQuadro);

    // Barra com a dica e o botão de voltar.
    const barra = criar("div", "relevo-barra");
    const dica = criar(
      "p",
      "relevo-dica",
      "Para girar, arraste sobre a imagem. Para aproximar ou afastar, use dois dedos (no computador, a rodinha do mouse).",
    );
    const botaoVoltar = criar("button", "relevo-botao", "Voltar à vista inicial");
    botaoVoltar.type = "button";
    botaoVoltar.addEventListener("click", () => irParaVistaInicial(true));
    barra.append(dica, botaoVoltar);

    // Controle do exagero.
    const caixaExagero = criar("div", "relevo-exagero");
    const idDeslizante = `relevo-exagero-${Math.random().toString(36).slice(2, 9)}`;
    const rotulo = criar("label", "relevo-rotulo");
    rotulo.htmlFor = idDeslizante;
    const valorRotulo = criar("strong", "relevo-valor");
    rotulo.append("Exagero do relevo: ", valorRotulo);
    const deslizante = criar("input", "relevo-deslizante");
    deslizante.type = "range";
    deslizante.id = idDeslizante;
    deslizante.min = String(EXAGERO_MINIMO);
    deslizante.max = String(EXAGERO_MAXIMO);
    deslizante.step = "1";
    deslizante.value = String(exagero);
    const escala = criar("div", "relevo-escala");
    escala.setAttribute("aria-hidden", "true");
    escala.append(criar("span", "", "1× (real)"), criar("span", "", `${EXAGERO_MAXIMO}×`));

    const atualizarRotulo = (): void => {
      valorRotulo.textContent = exagero <= 1 ? "1× (tamanho real)" : `${formatoExagero.format(exagero)}×`;
      deslizante.setAttribute(
        "aria-valuetext",
        exagero <= 1 ? "1 vez, tamanho real" : `${formatoExagero.format(exagero)} vezes`,
      );
      deslizante.style.setProperty(
        "--relevo-preenchimento",
        `${((exagero - EXAGERO_MINIMO) / (EXAGERO_MAXIMO - EXAGERO_MINIMO)) * 100}%`,
      );
    };
    atualizarRotulo();
    deslizante.addEventListener("input", () => {
      const valor = Number(deslizante.value);
      if (!Number.isFinite(valor) || valor === exagero) return;
      exagero = valor;
      aplicarExagero(terreno, exagero);
      atualizarRotulo();
      explicacao.textContent = textoExplicacao(exagero, resumo.desnivel_m);
      atualizarDescricao();
      pedirQuadro();
    });

    caixaExagero.append(rotulo, deslizante, escala, explicacao);
    palco.after(barra, caixaExagero);
  } else {
    informacoes.prepend(explicacao);
  }

  // --- Primeiro quadro -------------------------------------------------------------------
  ajustarTamanho(); // posiciona a câmera na vista inicial e desenha
  aviso.remove();

  return {
    destruir(): void {
      if (destruido) return;
      destruido = true;
      if (quadroPedido) cancelAnimationFrame(quadroPedido);
      quadroPedido = 0;
      observador.disconnect();
      tela.removeEventListener("webglcontextrestored", aoRestaurarContexto);
      controles?.dispose();
      terreno.geometria.dispose();
      terreno.saia.dispose();
      norte.seta.geometry.dispose();
      norte.seta.material.dispose();
      norte.letra.material.dispose();
      norte.texturaLetra.dispose();
      materialTerreno.dispose();
      materialSaia.dispose();
      textura.dispose();
      renderizador.dispose();
      renderizador.forceContextLoss();
      raiz.remove();
    },
    imagem(): string {
      if (destruido) return "";
      renderizar(); // desenha e lê no mesmo instante (funciona mesmo sem preserveDrawingBuffer)
      return tela.toDataURL("image/png");
    },
  };
}
