// Seção 2 — O ano da fazenda: 12 meses de vigor (Sentinel-2), seletor de ano e chuva do mês.
import { carregar, preCarregarImagem, url, type Manifesto, type MesVigor, type Perimetro, type Vigor } from "../dados";
import { Quadro } from "../componentes/quadro";
import { legendaVigor } from "../componentes/legendaVigor";
import { CORES, Chart, linhaGuia } from "../graficos";
import { ICONES, MESES, MESES_CURTOS, classeVigor, el, maiuscula, num, reduzirMovimento } from "../util";

export async function montar(secao: HTMLElement, man: Manifesto, perimetro: Perimetro) {
  const vigor = await carregar<Vigor>("vigor.json");
  const porMes = new Map(vigor.meses.map((m) => [m.mes, m]));
  const anos = [...new Set(vigor.meses.map((m) => Number(m.mes.slice(0, 4))))].sort();
  const completos = anos.filter((a) => vigor.meses.filter((m) => m.mes.startsWith(`${a}-`)).length === 12);
  let ano = completos.length ? completos[completos.length - 1] : anos[anos.length - 1];
  let mes = 1;

  const q = new Quadro(man, perimetro, {
    fundo: url("imagens/recente.jpg"), fundoEscuro: true, escala: true,
    rotulo: "Mapa do vigor do pasto no mês escolhido, sobre a imagem de satélite",
  });
  const titulo = el("p", { class: "titulo-mes", "aria-live": "polite" });
  const detalhe = el("p", { class: "dado-grande" });
  const botaoPlay = el("button", { class: "botao principal", type: "button" });
  const anterior = el("button", { class: "botao", type: "button", "aria-label": "Mês anterior", html: ICONES.anterior });
  const proximo = el("button", { class: "botao", type: "button", "aria-label": "Próximo mês", html: ICONES.proximo });
  const fichas = el("div", { class: "fichas", role: "group", "aria-label": "Escolher o ano" });
  const botoesAno = anos.map((a) => {
    const b = el("button", { class: "botao", type: "button", "aria-pressed": String(a === ano) }, String(a));
    b.addEventListener("click", () => { ano = a; parar(); atualizarAno(); });
    fichas.append(b);
    return b;
  });
  const tira = el("div", { class: "tira", role: "group", "aria-label": "Os 12 meses do ano escolhido" });
  tira.style.setProperty("--proporcao", `${man.limites.largura_px / man.limites.altura_px}`);

  const canvasVigor = el("canvas", { role: "img", "aria-label": "Vigor médio da fazenda em cada mês do ano escolhido, comparado com a média de todos os anos" });
  const canvasChuva = el("canvas", { role: "img", "aria-label": "Chuva de cada mês do ano escolhido" });
  const coluna = el("div", {},
    titulo, detalhe,
    el("div", { class: "controles" }, botaoPlay, anterior, proximo),
    el("p", { class: "rotulo" }, "Ano:"), fichas,
    legendaVigor(man),
    el("div", { class: "cartao" },
      el("h3", {}, "Este ano e a média"),
      el("div", { class: "grafico" }, canvasVigor),
      el("div", { class: "grafico baixo" }, canvasChuva),
      el("p", { class: "fonte" }, "Vigor: Sentinel-2 (mediana do mês, só pixels sem nuvem). Chuva: CHIRPS v3. "
        + "A faixa cinza mostra o que é normal para cada mês (média ± desvio de todos os anos).")));
  secao.append(el("div", { class: "grade-2" }, q.raiz, coluna), tira);

  // ---------- gráficos ----------
  const clim = vigor.climatologia;
  const media = clim.map((c) => c.media);
  const sup = clim.map((c) => (c.media !== null && c.dp !== null ? c.media + c.dp : c.media));
  const inf = clim.map((c) => (c.media !== null && c.dp !== null ? c.media - c.dp : c.media));
  const gVigor = new Chart(canvasVigor, {
    type: "line",
    data: {
      labels: MESES_CURTOS,
      datasets: [
        { label: "normal (máx.)", data: sup, borderWidth: 0, pointRadius: 0, fill: "+1", backgroundColor: "rgba(184,178,164,0.18)" },
        { label: "normal (mín.)", data: inf, borderWidth: 0, pointRadius: 0, fill: false },
        { label: "Média de todos os anos", data: media, borderColor: CORES.media, borderDash: [6, 5], borderWidth: 2, pointRadius: 0 },
        { label: "Ano escolhido", data: [], borderColor: CORES.verde, backgroundColor: CORES.verde, borderWidth: 3, pointRadius: 4, pointHoverRadius: 8, spanGaps: false },
      ],
    },
    options: {
      interaction: { mode: "index", intersect: false },
      plugins: {
        legend: { labels: { filter: (i) => !String(i.text).startsWith("normal") } },
        tooltip: {
          filter: (i) => !String(i.dataset.label).startsWith("normal"),
          callbacks: { label: (c) => `${c.dataset.label}: ${c.parsed.y === null ? "sem dados" : num(c.parsed.y, 2)}` },
        },
      },
      scales: { y: { suggestedMin: 0.2, suggestedMax: 0.85, title: { display: true, text: "vigor" } }, x: { grid: { display: false } } },
      onClick: (_e, els) => { if (els.length) { parar(); mostrar(els[0].index + 1); } },
    },
    plugins: [linhaGuia],
  });
  const gChuva = new Chart(canvasChuva, {
    type: "bar",
    data: { labels: MESES_CURTOS, datasets: [{ label: "Chuva (mm)", data: [] as (number | null)[], backgroundColor: CORES.chuva, borderRadius: 4, borderSkipped: "start" }] },
    options: {
      interaction: { mode: "index", intersect: false },
      plugins: { legend: { display: false }, tooltip: { callbacks: { label: (c) => `Chuva: ${num(c.parsed.y)} mm` } } },
      scales: { y: { title: { display: true, text: "chuva (mm)" }, beginAtZero: true }, x: { grid: { display: false } } },
      onClick: (_e, els) => { if (els.length) { parar(); mostrar(els[0].index + 1); } },
    },
  });

  const registro = (m: number): MesVigor | undefined => porMes.get(`${ano}-${String(m).padStart(2, "0")}`);

  function textoSemDados(r: MesVigor | undefined): string {
    if (!r) return "Este mês ainda não aconteceu ou ainda não foi processado";
    if (r.situacao === "sem imagens") return "Sem imagens do satélite neste mês";
    return "Sem dados: nuvens demais neste mês";
  }

  async function mostrar(m: number) {
    mes = ((m - 1 + 12) % 12) + 1;
    const r = registro(mes);
    titulo.textContent = `${maiuscula(MESES[mes - 1])} de ${ano}`;
    const temImagem = r?.imagem;
    if (temImagem) {
      q.definirSemDados(null);
      await q.definirCamada(url(r!.imagem!), `Vigor do pasto em ${MESES[mes - 1]} de ${ano}`);
    } else {
      await q.definirCamada(null);
      q.definirSemDados(textoSemDados(r));
    }
    q.definirSelo(maiuscula(MESES_CURTOS[mes - 1]), String(ano));
    detalhe.innerHTML = "";
    const chuva = r?.chuva_mm;
    detalhe.append(
      "Chuva no mês: ", el("strong", {}, chuva === null || chuva === undefined ? "sem dados" : `${num(chuva)} mm`),
      el("br"),
      "Vigor médio: ", el("strong", {}, r?.media != null ? `${num(r.media, 2)} — ${classeVigor(r.media, man.classes_vigor).toLowerCase()}` : "sem dados"));
    tira.querySelectorAll("button").forEach((b, i) => b.setAttribute("aria-current", String(i + 1 === mes)));
  }

  function atualizarAno() {
    botoesAno.forEach((b, i) => b.setAttribute("aria-pressed", String(anos[i] === ano)));
    tira.innerHTML = "";
    for (let m = 1; m <= 12; m++) {
      const r = registro(m);
      const mini = el("div", { class: "mini" });
      if (r?.imagem) mini.append(el("img", { src: url(r.imagem), alt: "", loading: "lazy", decoding: "async" }));
      else mini.append(el("div", { class: "sem-dados", style: "position:absolute;inset:0;display:grid;place-items:center" }, r ? "nuvens" : "—"));
      const b = el("button", { type: "button", "aria-label": `${MESES[m - 1]} de ${ano}` }, mini, el("span", {}, maiuscula(MESES_CURTOS[m - 1])));
      b.addEventListener("click", () => { parar(); mostrar(m); });
      tira.append(b);
    }
    const ds = gVigor.data.datasets[3];
    ds.label = `Ano de ${ano}`;
    ds.data = Array.from({ length: 12 }, (_, i) => registro(i + 1)?.media ?? null);
    gVigor.update();
    gChuva.data.datasets[0].data = Array.from({ length: 12 }, (_, i) => registro(i + 1)?.chuva_mm ?? null);
    gChuva.update();
    mostrar(mes);
    // pré-carrega os 12 meses
    for (let m = 1; m <= 12; m++) { const r = registro(m); if (r?.imagem) preCarregarImagem(url(r.imagem)); }
  }

  let timer: number | undefined;
  const tocando = () => timer !== undefined;
  function atualizarBotao() {
    botaoPlay.innerHTML = tocando() ? `${ICONES.pausa} Pausar` : `${ICONES.play} Tocar o ano`;
  }
  function parar() { if (timer !== undefined) clearInterval(timer); timer = undefined; atualizarBotao(); }
  function tocar() { timer = window.setInterval(() => mostrar(mes + 1), 1100); atualizarBotao(); }
  botaoPlay.addEventListener("click", () => (tocando() ? parar() : tocar()));
  anterior.addEventListener("click", () => { parar(); mostrar(mes - 1); });
  proximo.addEventListener("click", () => { parar(); mostrar(mes + 1); });

  atualizarAno();
  atualizarBotao();
  // Começa a tocar sozinho quando a seção aparece (a não ser que a pessoa prefira menos movimento).
  if (!reduzirMovimento()) {
    const obs = new IntersectionObserver((es) => {
      if (es.some((e) => e.isIntersecting)) { obs.disconnect(); if (!tocando()) tocar(); }
    }, { threshold: 0.5 });
    obs.observe(q.raiz);
  }
}
