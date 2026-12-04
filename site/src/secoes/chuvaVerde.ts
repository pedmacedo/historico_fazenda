// Seção 6 — Chuva e verde: dois gráficos alinhados pelo mês (chuva em cima, vigor embaixo).
// São dois gráficos e não um com dois eixos: cada medida tem sua própria régua.
import { carregar, type Chuva, type Manifesto, type Perimetro, type Vigor } from "../dados";
import { CORES, Chart, linhaGuia } from "../graficos";
import { el, maiuscula, mesCurto, mesPorExtenso, num } from "../util";

export async function montar(secao: HTMLElement, _man: Manifesto, _p: Perimetro) {
  const [vigor, chuva] = await Promise.all([carregar<Vigor>("vigor.json"), carregar<Chuva>("chuva.json")]);
  const meses = vigor.meses.map((m) => m.mes);
  const mm = new Map(chuva.mensal.map((c) => [c.mes, c.mm]));
  const anos = [...new Set(meses.map((m) => m.slice(0, 4)))];
  const selDe = el("select", { class: "escolha", "aria-label": "Mostrar a partir do ano" },
    ...anos.map((a) => el("option", { value: a }, a)));
  selDe.value = anos[0];

  const cChuva = el("canvas", { role: "img", "aria-label": "Chuva de cada mês, em milímetros" });
  const cVigor = el("canvas", { role: "img", "aria-label": "Vigor médio dos pastos de cada mês" });
  secao.append(
    el("div", { class: "controles" }, el("label", { class: "rotulo" }, "Mostrar a partir de:", selDe)),
    el("div", { class: "cartao" },
      el("h3", {}, "Chuva no mês (mm)"), el("div", { class: "grafico" }, cChuva),
      el("h3", {}, "Vigor médio dos pastos"), el("div", { class: "grafico" }, cVigor),
      el("p", { class: "fonte" }, "Chuva: CHIRPS v3 (um valor por mês para a fazenda toda, resolução de ~5 km). "
        + "Vigor: Sentinel-2. Passe o dedo ou o mouse para ver os valores; os dois gráficos andam juntos.")),
    el("p", { class: "nota" }, "Repare: o verde costuma aparecer algumas semanas depois que as chuvas começam, em outubro e novembro, "
      + "e vai sumindo de maio a setembro."));

  const graficos: Chart[] = [];
  const sincronizar = {
    id: "sincronizar",
    afterEvent(chart: Chart, args: { event: { type: string } }) {
      const t = args.event.type;
      if (t !== "mousemove" && t !== "mouseout" && t !== "touchmove" && t !== "touchstart") return;
      const ativos = chart.tooltip?.getActiveElements() ?? [];
      for (const g of graficos) {
        if (g === chart) continue;
        if (!ativos.length || t === "mouseout") { g.tooltip?.setActiveElements([], { x: 0, y: 0 }); g.setActiveElements([]); }
        else {
          const i = ativos[0].index;
          const els = g.data.datasets.map((_, d) => ({ datasetIndex: d, index: i })).filter((e) => g.data.datasets[e.datasetIndex].data[i] != null);
          g.tooltip?.setActiveElements(els, { x: ativos[0].element.x, y: 0 });
          g.setActiveElements(els);
        }
        g.update("none");
      }
    },
  };
  const opcoesX = { grid: { display: false }, ticks: { maxRotation: 0, autoSkipPadding: 20 } };
  // Mesma largura de eixo nos dois gráficos, para os meses ficarem exatamente um embaixo do outro.
  const larguraEixo = Math.round(parseFloat(getComputedStyle(document.documentElement).fontSize) * 3.2);
  const fixarLargura = (eixo: { width: number }) => { eixo.width = larguraEixo; };
  const titulo = (it: { dataIndex: number }[]) => maiuscula(mesPorExtenso(visiveis[it[0].dataIndex]));
  let visiveis = meses;

  graficos.push(new Chart(cChuva, {
    type: "bar",
    data: { labels: [], datasets: [{ label: "Chuva", data: [], backgroundColor: CORES.chuva, borderRadius: 3, borderSkipped: "start" }] },
    options: {
      interaction: { mode: "index", intersect: false },
      plugins: { legend: { display: false }, tooltip: { callbacks: { title: titulo, label: (c) => `Chuva: ${c.parsed.y === null ? "sem dados" : `${num(c.parsed.y)} mm`}` } } },
      scales: { x: opcoesX, y: { beginAtZero: true, title: { display: true, text: "mm" }, afterFit: fixarLargura } },
    },
    plugins: [linhaGuia, sincronizar],
  }));
  graficos.push(new Chart(cVigor, {
    type: "line",
    data: { labels: [], datasets: [
      { label: "p90", data: [], borderWidth: 0, pointRadius: 0, fill: "+1", backgroundColor: CORES.verdeFaixa },
      { label: "p10", data: [], borderWidth: 0, pointRadius: 0, fill: false },
      { label: "Vigor médio", data: [], borderColor: CORES.verde, backgroundColor: CORES.verde, borderWidth: 2.5, pointRadius: 0, pointHoverRadius: 6, spanGaps: false },
    ] },
    options: {
      interaction: { mode: "index", intersect: false },
      plugins: {
        legend: { display: false },
        tooltip: {
          filter: (i) => i.dataset.label === "Vigor médio",
          callbacks: { title: titulo, label: (c) => `Vigor médio: ${c.parsed.y === null ? "sem dados (nuvens)" : num(c.parsed.y, 2)}` },
        },
      },
      scales: { x: opcoesX, y: { suggestedMin: 0, suggestedMax: 0.9, title: { display: true, text: "vigor" }, afterFit: fixarLargura } },
    },
    plugins: [linhaGuia, sincronizar],
  }));

  function atualizar() {
    visiveis = meses.filter((m) => m >= `${selDe.value}-01`);
    const reg = new Map(vigor.meses.map((m) => [m.mes, m]));
    const ok = (m: string) => reg.get(m)?.situacao === "ok";
    const rot = visiveis.map(mesCurto);
    graficos[0].data.labels = rot;
    graficos[0].data.datasets[0].data = visiveis.map((m) => mm.get(m) ?? null);
    graficos[1].data.labels = rot;
    graficos[1].data.datasets[0].data = visiveis.map((m) => (ok(m) ? reg.get(m)!.p90 ?? null : null));
    graficos[1].data.datasets[1].data = visiveis.map((m) => (ok(m) ? reg.get(m)!.p10 ?? null : null));
    graficos[1].data.datasets[2].data = visiveis.map((m) => (ok(m) ? reg.get(m)!.media ?? null : null));
    graficos.forEach((g) => g.update());
  }
  selDe.addEventListener("change", atualizar);
  atualizar();
}
