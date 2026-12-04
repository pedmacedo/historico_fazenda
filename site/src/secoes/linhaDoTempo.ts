// Seção 1 — A fazenda de 1985 até hoje (Landsat, uma imagem por ano, junho a agosto).
import { carregar, preCarregarImagem, url, type AnoHistorico, type Historico, type MapBiomas, type Manifesto, type Perimetro } from "../dados";
import { Quadro } from "../componentes/quadro";
import { resumoAno, seriesUsoSolo } from "../componentes/usoSolo";
import type { ChartDataset } from "chart.js";
import { CORES, Chart, linhaGuia } from "../graficos";
import { ICONES, dataPorExtenso, el, num } from "../util";

export async function montar(secao: HTMLElement, man: Manifesto, perimetro: Perimetro) {
  const [hist, mb] = await Promise.all([
    carregar<Historico>("historico.json"),
    carregar<MapBiomas>("mapbiomas.json").catch(() => ({ situacao: "aguardando" }) as MapBiomas),
  ]);
  const anos = hist.anos;
  const comImagem = anos.filter((a) => a.imagem);
  if (!comImagem.length) {
    secao.append(el("p", { class: "nota-aviso" }, "Ainda não há imagens históricas."));
    return;
  }
  let indice = comImagem.length - 1;

  // ---------- Visor principal ----------
  const q = new Quadro(man, perimetro, { escala: true, rotulo: "Imagem de satélite da fazenda no ano escolhido" });
  const info = el("p", { class: "dado-grande", "aria-live": "polite" });
  const usoAno = el("p", {});
  const botaoPlay = el("button", { class: "botao principal", type: "button", "aria-label": "Tocar a sequência de anos" });
  const anterior = el("button", { class: "botao", type: "button", "aria-label": "Ano anterior", html: ICONES.anterior });
  const proximo = el("button", { class: "botao", type: "button", "aria-label": "Próximo ano", html: ICONES.proximo });
  const barra = el("input", {
    type: "range", class: "barra", min: "0", max: String(comImagem.length - 1), step: "1",
    value: String(indice), "aria-label": "Escolher o ano",
  });
  const controles = el("div", { class: "controles" }, botaoPlay, anterior, barra, proximo);

  const coluna = el("div", {}, controles, info, usoAno,
    el("p", { class: "nota" },
      "As cores são as de verdade (como o olho veria), com o mesmo ajuste de brilho em todos os anos, para a comparação ser justa. "
      + "Antes de 2013 as imagens vêm de satélites mais antigos e são um pouco menos nítidas (cada ponto tem 30 m)."));
  secao.append(el("div", { class: "grade-2" }, q.raiz, coluna));

  async function mostrar(i: number) {
    indice = Math.max(0, Math.min(comImagem.length - 1, i));
    const a = comImagem[indice];
    barra.value = String(indice);
    await q.definirCamada(url(a.imagem!), `Fazenda em ${a.ano}`);
    q.definirSelo(String(a.ano), (a.sensores ?? []).join(" e "));
    info.innerHTML = "";
    info.append(el("strong", {}, String(a.ano)), ` · ${descreverAno(a)}`);
    usoAno.textContent = "";
    if (mb.situacao === "ok" && mb.cobertura) {
      const anosMb = Object.keys(mb.cobertura).sort();
      const ultimoMb = anosMb[anosMb.length - 1];
      const uso = resumoAno(mb, String(a.ano));
      if (uso) usoAno.textContent = `Segundo o MapBiomas, em ${a.ano} a fazenda tinha ${uso}.`;
      else if (ultimoMb && a.ano > Number(ultimoMb)) usoAno.textContent = `O MapBiomas ainda não tem ${a.ano}; em ${ultimoMb} (último ano disponível) a fazenda tinha ${resumoAno(mb, ultimoMb)}.`;
    }
    marcarAnoNoGrafico(a.ano);
    marcarAnoNoUso(a.ano);
  }

  let timer: number | undefined;
  const tocando = () => timer !== undefined;
  function atualizarBotao() {
    botaoPlay.innerHTML = tocando() ? `${ICONES.pausa} Pausar` : `${ICONES.play} Tocar`;
    botaoPlay.setAttribute("aria-label", tocando() ? "Pausar" : "Tocar a sequência de anos");
  }
  function parar() {
    if (timer !== undefined) window.clearInterval(timer);
    timer = undefined;
    atualizarBotao();
  }
  function tocar() {
    if (indice >= comImagem.length - 1) mostrar(0);
    timer = window.setInterval(() => {
      if (indice >= comImagem.length - 1) { parar(); return; }
      mostrar(indice + 1);
    }, 1000);
    atualizarBotao();
  }
  botaoPlay.addEventListener("click", () => (tocando() ? parar() : tocar()));
  anterior.addEventListener("click", () => { parar(); mostrar(indice - 1); });
  proximo.addEventListener("click", () => { parar(); mostrar(indice + 1); });
  barra.addEventListener("input", () => { parar(); mostrar(Number(barra.value)); });
  atualizarBotao();

  // ---------- Gráfico: verde na seca, ano a ano ----------
  const caixaGrafico = el("div", { class: "cartao" },
    el("h3", {}, "O verde da fazenda na seca, ano a ano"),
    el("p", { class: "nota" }, "Vigor médio da área toda da fazenda (pasto, lavoura e mata) de junho a agosto. Toque num ano para ver a imagem."));
  const canvas = el("canvas", { role: "img", "aria-label": "Gráfico do vigor médio da fazenda de junho a agosto, de 1985 até hoje" });
  caixaGrafico.append(el("div", { class: "grafico" }, canvas),
    el("p", { class: "fonte" }, `Fonte: ${hist.fonte}. Mosaico de junho a agosto de cada ano.`));
  coluna.append(caixaGrafico);
  const comNdvi = anos.filter((a) => a.ndvi_medio !== null);
  const grafico = new Chart(canvas, {
    type: "line",
    data: {
      labels: comNdvi.map((a) => String(a.ano)),
      datasets: [{
        label: "Vigor médio (junho a agosto)", data: comNdvi.map((a) => a.ndvi_medio), borderColor: CORES.verde,
        backgroundColor: CORES.verde, borderWidth: 2, pointRadius: 3, pointHoverRadius: 7, tension: 0.25,
      }],
    },
    options: {
      interaction: { mode: "index", intersect: false },
      plugins: {
        legend: { display: false },
        tooltip: { callbacks: { label: (c) => `Vigor médio: ${num(c.parsed.y, 2)}` } },
      },
      scales: {
        x: { grid: { display: false }, ticks: { maxRotation: 0, autoSkipPadding: 12 } },
        y: { title: { display: true, text: "vigor (0 a 1)" }, suggestedMin: 0.2, suggestedMax: 0.6 },
      },
      onClick: (_e, elementos) => {
        if (!elementos.length) return;
        const ano = comNdvi[elementos[0].index].ano;
        parar();
        mostrar(comImagem.findIndex((a) => a.ano === ano));
      },
    },
    plugins: [linhaGuia],
  });
  function marcarAnoNoGrafico(ano: number) {
    const ds = grafico.data.datasets[0] as ChartDataset<"line">;
    ds.pointRadius = comNdvi.map((a) => (a.ano === ano ? 8 : 3));
    ds.pointBackgroundColor = comNdvi.map((a) => (a.ano === ano ? CORES.destaque : CORES.verde));
    grafico.update("none");
  }

  // ---------- Uso da terra (MapBiomas) ----------
  let marcarAnoNoUso = (_ano: number) => {};
  if (mb.situacao === "ok" && mb.cobertura) {
    const { anos: anosUso, series } = seriesUsoSolo(mb);
    const canvasUso = el("canvas", { role: "img", "aria-label": "Gráfico de barras empilhadas com a área de cada uso da terra na fazenda, ano a ano, segundo o MapBiomas" });
    const tabela = el("table", { class: "tabela" },
      el("thead", {}, el("tr", {}, el("th", {}, "Ano"), ...series.map((s) => el("th", {}, s.nome)))),
      el("tbody", {}, ...anosUso.map((a, i) => el("tr", {}, el("td", {}, a), ...series.map((s) => el("td", {}, `${num(s.areas[i], 0)} ha`))))));
    secao.append(el("div", { class: "cartao", style: "margin-top:2rem" },
      el("h3", {}, "Como o uso da terra mudou"),
      el("p", { class: "nota" }, "Área de cada uso dentro da fazenda, ano a ano. Toque numa barra para ver a imagem daquele ano."),
      el("div", { class: "grafico alto" }, canvasUso),
      el("p", { class: "fonte" }, `Fonte: ${mb.colecao ?? "MapBiomas"} (mapas anuais de 30 m, cores oficiais do MapBiomas).`),
      el("details", {}, el("summary", {}, "Ver a tabela com os números"), el("div", { class: "rolagem" }, tabela))));
    const graficoUso = new Chart(canvasUso, {
      type: "bar",
      data: {
        labels: anosUso,
        datasets: series.map((s) => ({ label: s.nome, data: s.areas, backgroundColor: s.cor, borderColor: "#1b1e17", borderWidth: 1, borderSkipped: false })),
      },
      options: {
        interaction: { mode: "index", intersect: false },
        plugins: {
          legend: { position: "bottom" },
          tooltip: { callbacks: { label: (c) => `${c.dataset.label}: ${num(c.parsed.y, 0)} ha` } },
        },
        scales: {
          x: { stacked: true, grid: { display: false }, ticks: { maxRotation: 0, autoSkipPadding: 12 } },
          y: { stacked: true, title: { display: true, text: "hectares" }, max: Math.ceil(man.fazenda.area_ha / 50) * 50 },
        },
        onClick: (_e, els) => {
          if (!els.length) return;
          const ano = Number(anosUso[els[0].index]);
          const i = comImagem.findIndex((a) => a.ano === ano);
          if (i >= 0) { parar(); mostrar(i); q.raiz.scrollIntoView({ behavior: "smooth", block: "center" }); }
        },
      },
    });
    marcarAnoNoUso = (ano: number) => {
      const i = anosUso.indexOf(String(ano));
      graficoUso.setActiveElements(i >= 0 ? series.map((_, d) => ({ datasetIndex: d, index: i })) : []);
      graficoUso.update("none");
    };
  }

  // ---------- Antes × depois ----------
  const opcoes = (sel: number) => comImagem.map((a, i) => {
    const o = el("option", { value: String(i) }, String(a.ano));
    if (i === sel) o.selected = true;
    return o;
  });
  const selAntes = el("select", { class: "escolha", "aria-label": "Ano de antes" }, ...opcoes(0));
  const selDepois = el("select", { class: "escolha", "aria-label": "Ano de depois" }, ...opcoes(comImagem.length - 1));
  const comp = new Quadro(man, perimetro, { rotulo: "Comparação entre dois anos: arraste para revelar" });
  comp.raiz.classList.add("comparador");
  const recorte = el("div", { class: "depois-recorte" });
  const imgDepois = el("img", { alt: "", decoding: "async" });
  imgDepois.style.cssText = "position:absolute;inset:0;width:100%;height:100%";
  recorte.append(imgDepois);
  comp.raiz.insertBefore(recorte, comp.raiz.querySelector("svg"));
  const divisor = el("div", { class: "divisor" });
  const alca = el("div", { class: "alca", "aria-hidden": "true" }, "⇆");
  const rotAntes = el("div", { class: "rotulo-ano" });
  rotAntes.style.left = "0.6rem";
  const rotDepois = el("div", { class: "rotulo-ano" });
  rotDepois.style.right = "0.6rem";
  const deslizador = el("input", { type: "range", min: "0", max: "100", value: "50", step: "0.5",
    "aria-label": "Arraste para comparar os dois anos" });
  comp.raiz.append(divisor, alca, rotAntes, rotDepois, deslizador);
  function posicionar(p: number) {
    recorte.style.clipPath = `inset(0 0 0 ${p}%)`;
    divisor.style.left = `${p}%`;
    alca.style.left = `${p}%`;
  }
  deslizador.addEventListener("input", () => posicionar(Number(deslizador.value)));
  posicionar(50);
  async function atualizarComparacao() {
    const a = comImagem[Number(selAntes.value)], d = comImagem[Number(selDepois.value)];
    rotAntes.textContent = String(a.ano);
    rotDepois.textContent = String(d.ano);
    imgDepois.src = url(d.imagem!);
    await comp.definirCamada(url(a.imagem!), `Fazenda em ${a.ano}`);
  }
  selAntes.addEventListener("change", atualizarComparacao);
  selDepois.addEventListener("change", atualizarComparacao);
  secao.append(
    el("div", { class: "cabecalho" }, el("h3", {}, "Antes e depois"),
      el("p", { class: "resumo" }, "Escolha dois anos e arraste a barra amarela sobre a imagem para revelar as mudanças.")),
    el("div", { class: "grade-2" }, comp.raiz,
      el("div", {}, el("div", { class: "controles" },
        el("label", { class: "rotulo" }, "Antes:", selAntes),
        el("label", { class: "rotulo" }, "Depois:", selDepois)),
        el("p", { class: "nota" }, "Na imagem, o lado esquerdo mostra o ano de antes e o direito, o de depois."))));

  await Promise.all([mostrar(indice), atualizarComparacao()]);
  // Pré-carrega todos os anos em sequência para a animação ficar suave.
  (async () => {
    for (const a of [...comImagem].reverse()) await preCarregarImagem(url(a.imagem!));
  })();
}

function descreverAno(a: AnoHistorico): string {
  const n = a.datas?.length ?? 0;
  const partes = [`${(a.sensores ?? []).join(" e ")}`, `mosaico de ${a.janela ?? "junho a agosto"}`,
    `${n} ${n === 1 ? "imagem" : "imagens"}`];
  if (a.datas?.length) partes.push(`de ${dataPorExtenso(a.datas[0])} a ${dataPorExtenso(a.datas[a.datas.length - 1])}`);
  if (a.situacao === "parcial") partes.push("cobertura parcial (nuvens)");
  return partes.join(" · ");
}
