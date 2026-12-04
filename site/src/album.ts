// Álbum para imprimir em A3 deitado: capa, uma folha por década, o ano da fazenda, boletim,
// alagamento, relevo, chuva e verde, e sobre os dados.
// O script scripts/album.mjs abre esta página, espera window.__albumPronto e gera o PDF.
import "./album.css";
import {
  BASE_DADOS, carregar, url, type Alagamento, type Chuva, type Historico, type MapBiomas, type Manifesto, type Pastos,
  type Perimetro, type Vigor,
} from "./dados";
import { Quadro } from "./componentes/quadro";
import { legendaVigor } from "./componentes/legendaVigor";
import { resumoAno, seriesUsoSolo } from "./componentes/usoSolo";
import { Chart } from "./graficos";
import { MESES, classeVigor, dataPorExtenso, el, maiuscula, mesCurto, mesPorExtenso, num } from "./util";

declare global { interface Window { __albumPronto?: boolean; __albumErro?: string } }

// Gráficos em tinta escura sobre papel claro, sem animação, nítidos na impressão.
Chart.defaults.color = "#3a3c35";
Chart.defaults.borderColor = "rgba(0,0,0,0.12)";
Chart.defaults.animation = false;
Chart.defaults.devicePixelRatio = 3;
Chart.defaults.font.size = 15;
Chart.defaults.plugins.tooltip.enabled = false;

const raiz = document.getElementById("album")!;
const esperar: Promise<unknown>[] = [];

function folha(...filhos: (Node | string)[]): HTMLElement {
  const f = el("section", { class: "folha" }, ...filhos);
  raiz.append(f);
  return f;
}

function rodape(f: HTMLElement, man: Manifesto, texto: string) {
  f.append(el("div", { class: "rodape-folha" }, el("span", {}, `${man.fazenda.nome} · ${man.fazenda.municipio} (${man.fazenda.uf})`),
    el("span", {}, texto), el("span", {}, `Atualizado em ${dataPorExtenso(man.atualizado_em)}`)));
}

function imagemCarregada(q: Quadro): Promise<void> {
  const imgs = [...q.raiz.querySelectorAll("img")];
  return Promise.all(imgs.map((i) => (i.complete ? Promise.resolve() : new Promise<void>((ok) => {
    i.addEventListener("load", () => ok(), { once: true });
    i.addEventListener("error", () => ok(), { once: true });
  })))).then(() => undefined);
}

async function montar() {
  const [man, perimetro, hist, vigor, pastos, alag, chuva] = await Promise.all([
    carregar<Manifesto>("manifesto.json"), carregar<Perimetro>("perimetro.geojson"), carregar<Historico>("historico.json"),
    carregar<Vigor>("vigor.json"), carregar<Pastos>("pastos.json"), carregar<Alagamento>("alagamento.json"),
    carregar<Chuva>("chuva.json"),
  ]);
  const mb = await carregar<MapBiomas>("mapbiomas.json").catch(() => ({ situacao: "aguardando" }) as MapBiomas);
  raiz.innerHTML = "";
  document.title = `Álbum — ${man.titulo}`;
  const f = man.fazenda;

  // ---------- 1. Capa ----------
  {
    const q = new Quadro(man, perimetro, { escala: true });
    esperar.push(q.definirCamada(url("imagens/recente.jpg")));
    const dataImg = (man.secoes.capa as { data?: string } | undefined)?.data;
    const fl = folha(
      el("div", { class: "imagem" }, q.raiz),
      el("div", {},
        el("p", { class: "sobre" }, "A fazenda vista do espaço"),
        el("h1", {}, f.nome),
        el("p", { style: "font-size:8mm" }, `${f.municipio} (${f.uf}) · de 1985 até hoje`),
        el("div", { class: "numeros" },
          el("div", {}, el("strong", {}, num(f.area_ha, 1)), el("span", {}, "hectares")),
          el("div", {}, el("strong", {}, num(f.area_alqueires, 1)), el("span", {}, "alqueires goianos"))),
        el("p", {}, "Quarenta anos de imagens de satélite gratuitas mostram como a fazenda mudou, como o pasto responde à chuva mês a mês, onde a baixada alaga e como é o relevo."),
        el("p", { class: "pequeno" }, `Imagem Sentinel-2${dataImg ? ` de ${dataPorExtenso(dataImg)}` : ""}. Contorno em amarelo: perímetro do CAR.`)));
    fl.classList.add("capa-album");
    rodape(fl, man, "Capa");
  }

  // ---------- 2. Uma folha por década ----------
  const anos = hist.anos.filter((a) => a.imagem);
  const decadas = new Map<number, typeof anos>();
  for (const a of anos) {
    const d = 1985 + Math.floor((a.ano - 1985) / 10) * 10;
    if (!decadas.has(d)) decadas.set(d, []);
    decadas.get(d)!.push(a);
  }
  for (const [d, lista] of decadas) {
    const grade = el("div", { class: "grade-anos" });
    for (const a of lista) {
      const q = new Quadro(man, perimetro, { norte: false });
      q.definirSelo(String(a.ano), (a.sensores ?? []).join(" e "));
      esperar.push(q.definirCamada(url(a.imagem!)));
      grade.append(q.raiz);
    }
    const fim = lista[lista.length - 1].ano;
    const fl = folha(el("div", {}, el("p", { class: "sobre" }, "A fazenda de 1985 até hoje"),
      el("h2", {}, `${d} a ${fim}`)), grade,
      el("p", { class: "pequeno" }, `${hist.fonte}. Uma imagem por ano, mosaico de junho a agosto, cores reais com o mesmo ajuste em todos os anos. Norte para cima.`));
    rodape(fl, man, `De ${d} a ${fim}`);
  }

  // ---------- 2b. Uso da terra (MapBiomas) ----------
  if (mb.situacao === "ok" && mb.cobertura) {
    const { anos: anosUso, series } = seriesUsoSolo(mb);
    const canvas = el("canvas");
    const primeiro = anosUso[0], ultimo = anosUso[anosUso.length - 1];
    const fl = folha(el("div", {}, el("p", { class: "sobre" }, "A fazenda de 1985 até hoje"), el("h2", {}, "Como o uso da terra mudou")),
      el("p", {}, `Em ${primeiro}: ${resumoAno(mb, primeiro, 4)}. Em ${ultimo}: ${resumoAno(mb, ultimo, 4)}.`),
      el("div", { class: "grafico-album", style: "height:170mm" }, canvas),
      el("p", { class: "pequeno" }, `Fonte: ${mb.colecao ?? "MapBiomas"}, mapas anuais de 30 m; cores oficiais do MapBiomas.`));
    rodape(fl, man, "Uso da terra");
    new Chart(canvas, {
      type: "bar",
      data: { labels: anosUso, datasets: series.map((s) => ({ label: s.nome, data: s.areas, backgroundColor: s.cor, borderColor: "#fbf8f1", borderWidth: 1 })) },
      options: {
        plugins: { legend: { position: "bottom", labels: { font: { size: 17 } } } },
        scales: { x: { stacked: true, grid: { display: false } }, y: { stacked: true, title: { display: true, text: "hectares" } } },
      },
    });
  }

  // ---------- 3. O ano da fazenda ----------
  {
    const anosV = [...new Set(vigor.meses.map((m) => Number(m.mes.slice(0, 4))))];
    const completos = anosV.filter((a) => vigor.meses.filter((m) => m.mes.startsWith(`${a}-`)).length === 12);
    const ano = completos[completos.length - 1] ?? anosV[anosV.length - 1];
    const grade = el("div", { class: "grade-meses" });
    for (let m = 1; m <= 12; m++) {
      const r = vigor.meses.find((x) => x.mes === `${ano}-${String(m).padStart(2, "0")}`);
      const q = new Quadro(man, perimetro, { fundo: url("imagens/recente.jpg"), fundoEscuro: true, norte: false });
      if (r?.imagem) esperar.push(q.definirCamada(url(r.imagem)));
      else q.definirSemDados(r ? "Nuvens demais" : "Sem dados");
      esperar.push(imagemCarregada(q));
      grade.append(el("figure", {}, q.raiz, el("figcaption", {}, el("strong", {}, maiuscula(MESES[m - 1])),
        el("br"), `chuva ${r?.chuva_mm != null ? `${num(r.chuva_mm)} mm` : "—"} · vigor ${num(r?.media ?? null, 2)}`)));
    }
    const fl = folha(el("div", {}, el("p", { class: "sobre" }, "O ano da fazenda"), el("h2", {}, `Os 12 meses de ${ano}`)),
      grade, legendaVigor(man),
      el("p", { class: "pequeno" }, "Vigor do pasto: Sentinel-2, mediana de cada mês só com pixels sem nuvem. Chuva: CHIRPS v3."));
    rodape(fl, man, "O ano da fazenda");
  }

  // ---------- 4. Boletim ----------
  {
    const mesesOk = vigor.meses.filter((m) => m.situacao === "ok").map((m) => m.mes);
    const mes = mesesOk[mesesOk.length - 1];
    const p = pastos.pastos[0];
    const i = p.serie.findIndex((s) => s.mes === mes);
    const v = p.serie[i]?.media ?? null;
    const clim = p.climatologia[Number(mes.slice(5, 7)) - 1];
    const dif = v !== null && clim.media !== null ? v - clim.media : null;
    const tol = Math.max(0.02, (clim.dp ?? 0) * 0.5);
    const avaliacao = dif === null ? "sem dados" : dif > tol ? "melhor que o normal" : dif < -tol ? "pior que o normal" : "dentro do normal";
    const q = new Quadro(man, perimetro, { fundo: url("imagens/recente.jpg"), fundoEscuro: true, escala: true });
    esperar.push(q.definirCamada(url(`vigor/${mes}.png`)));
    const canvas = el("canvas");
    const fl = folha(el("div", {}, el("p", { class: "sobre" }, "Boletim dos pastos"), el("h2", {}, maiuscula(mesPorExtenso(mes)))),
      el("div", { class: "duas-colunas" }, q.raiz, el("div", {},
        pastos.divididos ? "" : el("p", {}, el("strong", {}, "A divisão dos pastos ainda não foi cadastrada. "), "Por enquanto o boletim mostra a fazenda inteira."),
        el("h3", {}, `${p.nome} — ${hectares(p.area_ha)}, ${num(p.area_alqueires, 1)} alqueires`),
        el("p", { style: "font-size:7mm" }, el("strong", {}, classeVigor(v, man.classes_vigor)), ` (vigor ${num(v, 2)}) — ${avaliacao}`),
        el("p", {}, `Para ${MESES[Number(mes.slice(5, 7)) - 1]}, o normal (média de ${clim.n} anos) é ${num(clim.media, 2)}.`),
        el("h3", {}, "Vigor mês a mês desde 2017"), el("div", { class: "grafico-album alto" }, canvas),
        legendaVigor(man),
        el("p", { class: "pequeno" }, "Fonte: Sentinel-2. Meses com nuvem demais ficam em branco."))));
    rodape(fl, man, "Boletim dos pastos");
    const usar = (s: (typeof p.serie)[number]) => s.valido_pct >= pastos.min_valido_pasto_pct && mesesOk.includes(s.mes);
    new Chart(canvas, {
      type: "line",
      data: {
        labels: p.serie.map((s) => mesCurto(s.mes)),
        datasets: [
          { label: "p90", data: p.serie.map((s) => (usar(s) ? s.p90 : null)), borderWidth: 0, pointRadius: 0, fill: "+1", backgroundColor: "rgba(102,144,62,0.22)" },
          { label: "p10", data: p.serie.map((s) => (usar(s) ? s.p10 : null)), borderWidth: 0, pointRadius: 0, fill: false },
          { label: "Normal do mês", data: p.serie.map((s) => p.climatologia[Number(s.mes.slice(5, 7)) - 1].media), borderColor: "#8a8578", borderDash: [5, 5], borderWidth: 1.5, pointRadius: 0 },
          { label: "Vigor médio", data: p.serie.map((s) => (usar(s) ? s.media : null)), borderColor: "#3f7a35", backgroundColor: "#3f7a35", borderWidth: 2.5, pointRadius: 0, spanGaps: false },
        ],
      },
      options: {
        plugins: { legend: { labels: { filter: (it) => !["p10", "p90"].includes(String(it.text)) } } },
        scales: { x: { grid: { display: false }, ticks: { maxRotation: 0, autoSkipPadding: 24 } }, y: { suggestedMin: 0, suggestedMax: 0.9 } },
      },
    });
  }

  // ---------- 5. Onde alaga ----------
  {
    const q = new Quadro(man, perimetro, { fundo: url("imagens/recente.jpg"), escala: true });
    esperar.push(q.definirCamada(url(alag.imagem)));
    const legenda = el("ul", { class: "legenda-classes" }, ...alag.legenda.map((c) => {
      const cor = el("span", { class: "cor" });
      cor.style.background = c.cor ?? "transparent";
      return el("li", {}, cor, `${c.nome}: ${num(alag.area_por_classe_ha[c.nome] ?? 0, 0)} ha`);
    }));
    const eventos = el("ul", { class: "lista" }, ...[...alag.eventos].reverse().slice(0, 14).map((e) => {
      const [a, m] = e.pico_data.split("-").map(Number);
      return el("li", {}, el("strong", {}, `${maiuscula(MESES[m - 1])} de ${a}: `), `~${num(e.pico_ha, 0)} ha (${num(e.pico_pct, 1)}% da fazenda)`);
    }));
    const canvas = el("canvas");
    const fl = folha(el("div", {}, el("p", { class: "sobre" }, "Onde alaga"), el("h2", {}, "A baixada nas cheias")),
      el("div", { class: "duas-colunas" }, q.raiz, el("div", {},
        el("p", {}, `Radar Sentinel-1: ${alag.passagens_cheia} passagens nos meses de cheia, de ${dataPorExtenso(alag.primeira)} a ${dataPorExtenso(alag.ultima)}. `
          + `A baixada (até ~${num(alag.baixada_cota_max_m, 0)} m de altitude) tem cerca de ${num(alag.baixada_ha, 0)} ha.`),
        legenda,
        el("h3", {}, "Área alagada em cada passagem"), el("div", { class: "grafico-album" }, canvas),
        el("h3", {}, `Cheias detectadas (${alag.eventos.length})`), eventos,
        el("p", { class: "pequeno" }, "Estimativa em calibração: precisa ser conferida com as datas de cheia que a família lembra. O radar pode não ver água sob capim alto."))));
    rodape(fl, man, "Onde alaga");
    const pts = alag.serie.filter((s) => s.cheia && s.alagado_pct !== null);
    const picos = new Set(alag.eventos.map((e) => e.pico_data));
    new Chart(canvas, {
      type: "scatter",
      data: { datasets: [{ label: "% alagado", data: pts.map((s) => ({ x: new Date(s.data).getTime(), y: s.alagado_pct! })),
        pointRadius: pts.map((s) => (picos.has(s.data) ? 6 : 2.5)), pointBackgroundColor: pts.map((s) => (picos.has(s.data) ? "#b8860b" : "#3182bd")) }] },
      options: {
        plugins: { legend: { display: false } },
        scales: { x: { type: "linear", ticks: { callback: (v) => String(new Date(Number(v)).getFullYear()), stepSize: 365.25 * 864e5 }, grid: { display: false } },
          y: { beginAtZero: true, title: { display: true, text: "% da fazenda" } } },
      },
    });
  }

  // ---------- 6. Relevo ----------
  {
    const caixa = el("div", { class: "caixa-relevo-album" });
    document.body.append(caixa);
    const img = el("img", { class: "relevo-imagem", alt: "Relevo da fazenda em 3D" });
    const fl = folha(el("div", {}, el("p", { class: "sobre" }, "Relevo em 3D"), el("h2", {}, "O terreno, com o exagero de 4 vezes")),
      img, el("p", { class: "pequeno" }, "Modelo de elevação Copernicus DEM (30 m, inclui as árvores) com a imagem Sentinel-2 por cima. A baixada fica ao norte. O relevo real é suave; o exagero é só para enxergar melhor."));
    rodape(fl, man, "Relevo");
    esperar.push((async () => {
      try {
        caixa.style.setProperty("--relevo-altura", "900px");
        const { montarRelevo3D } = await import("./secoes/relevo3d");
        const r = await montarRelevo3D(caixa, BASE_DADOS, { interativo: false, exageroInicial: 4 });
        const png = r.imagem();
        if (png) { img.src = png; await img.decode().catch(() => undefined); }
        r.destruir();
      } catch (e) { console.error(e); }
      caixa.remove();
    })());
  }

  // ---------- 7. Chuva e verde ----------
  {
    const c1 = el("canvas"), c2 = el("canvas");
    const fl = folha(el("div", {}, el("p", { class: "sobre" }, "Chuva e verde"), el("h2", {}, "O pasto responde à chuva")),
      el("h3", {}, "Chuva no mês (mm) — CHIRPS v3"), el("div", { class: "grafico-album" }, c1),
      el("h3", {}, "Vigor médio dos pastos — Sentinel-2"), el("div", { class: "grafico-album" }, c2),
      el("p", { class: "pequeno" }, "Dois gráficos alinhados pelo mês, cada um com a sua régua."));
    rodape(fl, man, "Chuva e verde");
    const meses = vigor.meses.map((m) => m.mes);
    const mm = new Map(chuva.mensal.map((c) => [c.mes, c.mm]));
    const largura = (e: { width: number }) => { e.width = 60; };
    new Chart(c1, { type: "bar", data: { labels: meses.map(mesCurto), datasets: [{ label: "Chuva", data: meses.map((m) => mm.get(m) ?? null), backgroundColor: "#3b7fc4" }] },
      options: { plugins: { legend: { display: false } }, scales: { x: { grid: { display: false }, ticks: { maxRotation: 0, autoSkipPadding: 24 } }, y: { beginAtZero: true, afterFit: largura } } } });
    new Chart(c2, { type: "line", data: { labels: meses.map(mesCurto), datasets: [{ label: "Vigor", data: vigor.meses.map((m) => (m.situacao === "ok" ? m.media ?? null : null)),
      borderColor: "#3f7a35", borderWidth: 2.5, pointRadius: 0, spanGaps: false }] },
      options: { plugins: { legend: { display: false } }, scales: { x: { grid: { display: false }, ticks: { maxRotation: 0, autoSkipPadding: 24 } }, y: { suggestedMin: 0.2, suggestedMax: 0.9, afterFit: largura } } } });
  }

  // ---------- 8. Sobre os dados ----------
  {
    const fl = folha(el("div", {}, el("p", { class: "sobre" }, "Sobre os dados"), el("h2", {}, "De onde vem tudo isto")),
      el("table", { class: "tabela-album" },
        el("thead", {}, el("tr", {}, el("th", {}, "Fonte"), el("th", {}, "Para quê"), el("th", {}, "Detalhe"))),
        el("tbody", {}, ...man.fontes.map((x) => el("tr", {}, el("td", {}, x.nome), el("td", {}, x.uso), el("td", {}, `${x.resolucao} · ${x.acesso}`))))),
      el("h3", {}, "O que o satélite não consegue"),
      el("ul", { class: "lista" },
        el("li", {}, "Mede vigor, não espécie: não separa com segurança humidícola de capim-capeta."),
        el("li", {}, "Cada ponto tem 10 m (30 m antes de 2017): não dá para ver gado, cercas finas nem plantas sozinhas."),
        el("li", {}, "De outubro a abril há muita nuvem; meses sem imagem boa ficam “sem dados”, sem nada inventado."),
        el("li", {}, "O vigor é relativo: compara pastos e anos, não diz quantos quilos de capim há por hectare."),
        el("li", {}, "O radar pode não detectar água sob capim alto; o mapa de alagamento é uma estimativa."),
        el("li", {}, "A chuva vale para a região (quadrados de ~5 km); o relevo inclui as árvores.")),
      el("p", {}, `Área calculada pelo perímetro do CAR: ${num(f.area_ha, 4)} ha = ${num(f.area_alqueires, 2)} alqueires goianos (1 alqueire goiano = 4,84 ha).`),
      el("p", { class: "pequeno" }, `Site: https://pedmacedo.github.io/historico_fazenda/ · Feito só com dados abertos e gratuitos.`));
    rodape(fl, man, "Sobre os dados");
  }

  await Promise.all(esperar);
  await new Promise((r) => setTimeout(r, 300));
  window.__albumPronto = true;
}

function hectares(ha: number) { return `${num(ha, 1)} ha`; }

montar().catch((e) => {
  console.error(e);
  window.__albumErro = String(e);
  raiz.innerHTML = `<p class="carregando-album">Não foi possível montar o álbum: ${String(e)}</p>`;
});
