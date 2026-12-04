// Seção 4 — Onde alaga: frequência de alagamento (radar Sentinel-1) e linha do tempo das cheias.
import { carregar, url, type Alagamento, type Chuva, type Manifesto, type Perimetro } from "../dados";
import { Quadro } from "../componentes/quadro";
import { CORES, Chart } from "../graficos";
import { MESES, dataPorExtenso, el, maiuscula, num } from "../util";

export async function montar(secao: HTMLElement, man: Manifesto, perimetro: Perimetro) {
  const [al, chuva] = await Promise.all([carregar<Alagamento>("alagamento.json"), carregar<Chuva>("chuva.json")]);

  secao.append(el("p", { class: "nota-aviso" },
    el("strong", {}, "Estimativa em calibração. "),
    "O radar dá pistas, não certezas. Para acertar a régua, precisamos de datas de cheias que vocês lembrem "
    + "(por exemplo: “em fevereiro de 2025 a baixada encheu”)."));

  // ---------- mapa ----------
  const q = new Quadro(man, perimetro, {
    fundo: url("imagens/recente.jpg"), escala: true,
    rotulo: "Mapa de onde a fazenda alaga, segundo o radar, sobre a imagem de satélite",
  });
  await q.definirCamada(url(al.imagem), "");
  const legenda = el("ul", { class: "legenda-classes" });
  for (const c of al.legenda) {
    const cor = el("span", { class: "cor" });
    if (c.cor) cor.style.background = c.cor;
    else cor.style.background = "transparent";
    const area = al.area_por_classe_ha[c.nome] ?? 0;
    legenda.append(el("li", {}, cor, el("span", {}, c.cor ? c.nome : `${c.nome} (sem cor)`),
      el("span", { class: "area" }, `${num(area, 0)} ha`)));
  }
  const anos = Object.keys(al.passagens_por_ano);
  const meses = al.parametros.meses_cheia.slice().sort((a, b) => ((a + 1) % 12) - ((b + 1) % 12) || a - b);
  const textoMeses = `${MESES[(meses.find((m) => m >= 10) ?? meses[0]) - 1]} a ${MESES[Math.max(...meses.filter((m) => m < 10)) - 1]}`;
  const coluna = el("div", {},
    el("h3", {}, "Com que frequência cada lugar aparece alagado"),
    el("p", {}, `Contando as ${al.passagens_cheia} passagens do radar nos meses de cheia (de ${textoMeses}), de ${anos[0]} a ${anos[anos.length - 1]}.`),
    legenda,
    el("p", {}, `A baixada — a parte mais baixa da fazenda, até ${num(al.parametros.baixada_ate_m, 0)} m acima do ponto mais baixo `
      + `(cota de ~${num(al.baixada_cota_max_m, 0)} m) — tem cerca de ${num(al.baixada_ha, 0)} ha. É nela que o radar procura a água.`),
    el("p", { class: "fonte" }, `Fonte: Sentinel-1 (radar, ESA/Copernicus), ${dataPorExtenso(al.primeira)} a ${dataPorExtenso(al.ultima)}. `
      + "Relevo: Copernicus DEM."));
  secao.append(el("div", { class: "grade-2" }, q.raiz, coluna));

  // ---------- linha do tempo ----------
  const pontos = al.serie.filter((s) => s.cheia && s.alagado_pct !== null);
  const datasEvento = new Set(al.eventos.map((e) => e.pico_data));
  const canvas = el("canvas", { role: "img", "aria-label": "Área alagada na fazenda em cada passagem do radar nos meses de cheia" });
  const limiar = al.serie.length ? Math.min(...al.eventos.map((e) => e.pico_pct), 99) : 2;
  const lista = el("ul", { class: "eventos" });
  for (const e of [...al.eventos].reverse()) {
    const [a, m] = e.pico_data.split("-").map(Number);
    lista.append(el("li", {}, el("strong", {}, `${maiuscula(MESES[m - 1])} de ${a}`),
      el("span", {}, `cerca de ${num(e.pico_ha, 0)} ha alagados (${num(e.pico_pct, 1)}% da fazenda) em ${dataPorExtenso(e.pico_data)}`
        + (e.passagens > 1 ? ` · visto em ${e.passagens} passagens seguidas` : ""))));
  }
  const mm = new Map(chuva.mensal.map((c) => [c.mes, c.mm]));
  secao.append(
    el("div", { class: "cabecalho" }, el("h3", {}, "Linha do tempo das cheias"),
      el("p", { class: "resumo" }, "Cada ponto é uma passagem do radar no período das chuvas. Os pontos amarelos passaram do limite de cheia; os maiores marcam o pico de cada cheia.")),
    el("div", { class: "cartao" }, el("div", { class: "grafico alto" }, canvas),
      el("p", { class: "fonte" }, "Área alagada fora de represas e lagoas permanentes. Fonte: Sentinel-1. "
        + "Em 2022–2024 há menos passagens porque um dos dois satélites (o Sentinel-1B) parou em dezembro de 2021.")),
    el("h3", {}, `Cheias detectadas (${al.eventos.length})`),
    al.eventos.length ? lista : el("p", {}, "Nenhuma cheia passou do limite nas imagens de radar."),
    el("details", {}, el("summary", {}, "Saiba mais: como o radar vê a água"),
      el("p", {}, "O radar manda um sinal e mede o eco. Água parada funciona como um espelho: o eco vai embora e o lugar fica escuro na imagem. "
        + "Na baixada, quando a água chega, o lugar fica bem mais escuro do que costuma ficar no período das chuvas e bem mais escuro do que a parte alta da fazenda na mesma data. "
        + "É isso que é contado como alagado."),
      el("p", {}, "Limitações: capim alto saindo de uma lâmina d'água pode fazer o eco voltar mais forte (fica claro, não escuro) e passar despercebido. "
        + "Solo muito seco ou queimado também escurece, por isso a conta só usa os meses de cheia e compara com a parte alta. "
        + `Para água aberta (represa, lagoa) o limite usado foi ${num(al.limiar_agua_aberta_db, 0)} dB.`)));

  new Chart(canvas, {
    type: "scatter",
    data: {
      datasets: [{
        label: "% da fazenda alagada",
        data: pontos.map((s) => ({ x: new Date(s.data).getTime(), y: s.alagado_pct! })),
        pointRadius: pontos.map((s) => (datasEvento.has(s.data) ? 7 : 3.5)),
        pointHoverRadius: 9,
        pointBackgroundColor: pontos.map((s) => (s.alagado_pct! >= limiar ? CORES.destaque : CORES.agua)),
        pointBorderColor: "#12140f",
        pointBorderWidth: 1.5,
      }],
    },
    options: {
      plugins: {
        legend: { display: false },
        tooltip: {
          callbacks: {
            title: (it) => dataPorExtenso(pontos[it[0].dataIndex].data),
            label: (c) => {
              const s = pontos[c.dataIndex];
              const ch = mm.get(s.data.slice(0, 7));
              return [`Alagado: ${num(s.alagado_ha, 0)} ha (${num(s.alagado_pct, 1)}%)`,
                `Chuva no mês: ${ch === null || ch === undefined ? "sem dados" : `${num(ch)} mm`}`];
            },
          },
        },
      },
      scales: {
        x: {
          type: "linear",
          ticks: { callback: (v) => String(new Date(Number(v)).getFullYear()), stepSize: 365.25 * 864e5, maxRotation: 0 },
          grid: { display: false },
        },
        y: { beginAtZero: true, title: { display: true, text: "% da fazenda alagada" } },
      },
    },
  });
}
