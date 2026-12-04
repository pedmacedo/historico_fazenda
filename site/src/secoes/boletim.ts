// Seção 3 — Boletim dos pastos: mapa colorido pelo vigor do mês e cartão de cada pasto.
import "maplibre-gl/dist/maplibre-gl.css";
import { FullscreenControl, Map as Mapa, NavigationControl, setWorkerUrl, type ImageSource } from "maplibre-gl";
// O MapLibre 6 procura o "worker" ao lado do próprio arquivo; empacotado pelo Vite, é preciso indicar onde ele ficou.
import urlWorkerMapa from "maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url";

setWorkerUrl(urlWorkerMapa);
import {
  carregar, url, type MapBiomas, type Manifesto, type Pasto, type Pastos, type Perimetro, type Vigor,
} from "../dados";
import { legendaVigor } from "../componentes/legendaVigor";
import { CORES, Chart, linhaGuia } from "../graficos";
import { ICONES, MESES, classeVigor, corVigor, el, hectares, maiuscula, mesCurto, mesPorExtenso, num } from "../util";

export const LOCALE_MAPA = {
  "NavigationControl.ZoomIn": "Aproximar",
  "NavigationControl.ZoomOut": "Afastar",
  "NavigationControl.ResetBearing": "Apontar para o norte",
  "FullscreenControl.Enter": "Tela cheia",
  "FullscreenControl.Exit": "Sair da tela cheia",
  "CooperativeGesturesHandler.WindowsHelpText": "Use Ctrl + rolagem para aproximar o mapa",
  "CooperativeGesturesHandler.MacHelpText": "Use ⌘ + rolagem para aproximar o mapa",
  "CooperativeGesturesHandler.MobileHelpText": "Use dois dedos para mover o mapa",
  "AttributionControl.ToggleAttribution": "Mostrar créditos",
};

export async function montar(secao: HTMLElement, man: Manifesto, perimetro: Perimetro) {
  const [pastos, vigor, geo, mb] = await Promise.all([
    carregar<Pastos>("pastos.json"),
    carregar<Vigor>("vigor.json"),
    carregar<GeoJSON.FeatureCollection>("pastos.geojson"),
    carregar<MapBiomas>("mapbiomas.json").catch(() => ({ situacao: "aguardando" }) as MapBiomas),
  ]);
  const mesesOk = vigor.meses.filter((m) => m.situacao === "ok").map((m) => m.mes);
  let mes = mesesOk[mesesOk.length - 1];
  let selecionado: Pasto = pastos.pastos[0];
  let detalhe = !pastos.divididos;

  if (!pastos.divididos) {
    secao.append(el("p", { class: "nota-aviso" },
      "A divisão dos pastos ainda não foi cadastrada. Por enquanto o boletim mostra a fazenda inteira; "
      + "quando os pastos forem desenhados, cada um ganha sua cor, seu cartão e sua posição no ranking."));
  }

  // ---------- controles do mês ----------
  const sel = el("select", { class: "escolha", "aria-label": "Mês do boletim" },
    ...[...mesesOk].reverse().map((m) => el("option", { value: m }, maiuscula(mesPorExtenso(m)))));
  const ant = el("button", { class: "botao", type: "button", "aria-label": "Mês anterior", html: ICONES.anterior });
  const prox = el("button", { class: "botao", type: "button", "aria-label": "Próximo mês", html: ICONES.proximo });
  const botaoDetalhe = el("button", { class: "botao", type: "button", "aria-pressed": String(detalhe) }, "Ver o mapa detalhado");
  const caixaMapa = el("div", { class: "mapa", role: "region", "aria-label": "Mapa dos pastos. Toque num pasto para abrir o cartão." });
  const cartao = el("div", { class: "cartao cartao-pasto", "aria-live": "polite" });
  secao.append(
    el("div", { class: "controles" }, el("label", { class: "rotulo" }, "Mês:", sel), ant, prox, botaoDetalhe),
    el("div", { class: "grade-2" }, el("div", {}, caixaMapa, legendaVigor(man),
      el("p", { class: "fonte" }, "Fundo: imagem Sentinel-2 recente. Cores: vigor médio de cada pasto no mês (Sentinel-2).")), cartao));

  // ---------- mapa ----------
  const cantos = man.limites.cantos as [[number, number], [number, number], [number, number], [number, number]];
  const mapa = new Mapa({
    container: caixaMapa,
    style: {
      version: 8,
      sources: {
        recente: { type: "image", url: url("imagens/recente.jpg"), coordinates: cantos },
        detalhe: { type: "image", url: url(`vigor/${mes}.png`), coordinates: cantos },
        pastos: { type: "geojson", data: geo, promoteId: "id" },
        perimetro: { type: "geojson", data: perimetro as unknown as GeoJSON.FeatureCollection,
          attribution: "Imagens: Sentinel-2 (ESA/Copernicus) · Perímetro: CAR" },
      },
      layers: [
        { id: "fundo", type: "background", paint: { "background-color": "#0b0c09" } },
        { id: "recente", type: "raster", source: "recente", paint: { "raster-opacity": 1 } },
        { id: "detalhe", type: "raster", source: "detalhe", paint: { "raster-opacity": 0.95 },
          layout: { visibility: detalhe ? "visible" : "none" } },
        { id: "pastos-cor", type: "fill", source: "pastos",
          paint: { "fill-color": ["coalesce", ["feature-state", "cor"], "#666666"], "fill-opacity": detalhe ? 0 : 0.78 } },
        { id: "pastos-linha", type: "line", source: "pastos", paint: { "line-color": "#ffffff", "line-width": 1.5, "line-opacity": 0.8 } },
        { id: "selecionado", type: "line", source: "pastos", filter: ["==", ["get", "id"], selecionado.id],
          paint: { "line-color": "#ffd21f", "line-width": 4 } },
        { id: "perimetro", type: "line", source: "perimetro", paint: { "line-color": "#ffd21f", "line-width": 2.5 } },
      ],
    },
    bounds: [cantos[3], cantos[1]] as [[number, number], [number, number]],
    fitBoundsOptions: { padding: 10 },
    cooperativeGestures: true,
    attributionControl: { compact: true },
    locale: LOCALE_MAPA,
    maxZoom: 17,
    dragRotate: false,
    pitchWithRotate: false,
  });
  mapa.addControl(new NavigationControl({ showCompass: false }), "top-right");
  mapa.addControl(new FullscreenControl(), "top-right");
  mapa.touchZoomRotate.disableRotation();
  await new Promise<void>((ok) => mapa.on("load", () => ok()));
  mapa.on("click", "pastos-cor", (e) => {
    const id = e.features?.[0]?.properties?.id as string | undefined;
    const p = pastos.pastos.find((x) => x.id === id);
    if (p) selecionar(p);
  });
  mapa.on("mouseenter", "pastos-cor", () => (mapa.getCanvas().style.cursor = "pointer"));
  mapa.on("mouseleave", "pastos-cor", () => (mapa.getCanvas().style.cursor = ""));

  // ---------- gráfico do cartão ----------
  const canvas = el("canvas", { role: "img", "aria-label": "Série do vigor do pasto desde 2017" });
  let grafico: Chart | null = null;

  function pintar() {
    const i = pastos.fazenda.serie.findIndex((s) => s.mes === mes);
    for (const p of pastos.pastos) {
      const v = p.serie[i]?.media ?? null;
      mapa.setFeatureState({ source: "pastos", id: p.id }, { cor: corVigor(v, man.paleta_vigor) });
    }
    (mapa.getSource("detalhe") as ImageSource).updateImage({ url: url(`vigor/${mes}.png`), coordinates: cantos });
  }

  function selecionar(p: Pasto) {
    selecionado = p;
    mapa.setFilter("selecionado", ["==", ["get", "id"], p.id]);
    desenharCartao();
  }

  function desenharCartao() {
    const p = selecionado;
    const i = p.serie.findIndex((s) => s.mes === mes);
    const ponto = p.serie[i];
    const m = Number(mes.slice(5, 7));
    const clim = p.climatologia[m - 1];
    const v = ponto?.media ?? null;
    cartao.innerHTML = "";
    cartao.append(el("h3", {}, p.nome));
    const info = [hectares(p.area_ha), `${num(p.area_alqueires, 1)} alqueires goianos`];
    if (p.capim) info.unshift(`Capim: ${p.capim}`);
    cartao.append(el("p", { class: "linha-info" }, info.join(" · ")));

    const bolinha = el("span", { class: "bolinha" });
    bolinha.style.background = corVigor(v, man.paleta_vigor);
    cartao.append(el("div", { class: "indicador" }, bolinha,
      el("div", {}, el("div", { class: "valor" }, classeVigor(v, man.classes_vigor)),
        el("div", { class: "sub" }, `Vigor em ${mesPorExtenso(mes)}: ${num(v, 2)}`))));

    if (v !== null && clim?.media !== null && clim) {
      const dif = v - clim.media!;
      const tol = Math.max(0.02, (clim.dp ?? 0) * 0.5);
      const [classe, texto, seta] = dif > tol ? ["melhor", "Melhor que o normal", "▲"]
        : dif < -tol ? ["pior", "Pior que o normal", "▼"] : ["normal", "Dentro do normal", "●"];
      cartao.append(el("div", { class: "comparacao" },
        el("span", { class: `etiqueta ${classe}` }, `${seta} ${texto}`),
        el("span", {}, `para ${MESES[m - 1]}: a média de ${clim.n} anos é ${num(clim.media, 2)} `
          + `(${dif >= 0 ? "+" : ""}${num(dif, 2)})`)));
    }

    const ranking = pastos.ranking[mes] ?? [];
    if (pastos.pastos.length > 1 && ranking.length) {
      const pos = ranking.indexOf(p.id) + 1;
      cartao.append(el("p", { class: "dado-grande" }, pos ? el("strong", {}, `${pos}º lugar`) : "Sem posição",
        ` entre ${ranking.length} pastos neste mês`));
    } else {
      cartao.append(el("p", { class: "nota" }, "O ranking entre os pastos aparece quando a divisão for cadastrada."));
    }
    if (p.observacoes) cartao.append(el("p", {}, p.observacoes));
    if (p.reformas?.length) cartao.append(el("p", { class: "nota" }, "Reformas: " + p.reformas.map((r) => `${r.ano}: ${r.o_que}`).join("; ")));

    cartao.append(el("h3", {}, "Desde 2017"), el("div", { class: "grafico" }, canvas),
      el("p", { class: "fonte" }, "Linha verde: vigor médio do mês (meses com nuvem demais ficam em branco). "
        + "Faixa: do pior ao melhor décimo do pasto. Tracejado: o normal de cada mês. Fonte: Sentinel-2."));
    desenharGrafico(p);
    cartao.append(blocoMapBiomas(p));
  }

  function desenharGrafico(p: Pasto) {
    const rotulos = p.serie.map((s) => mesCurto(s.mes));
    const usar = (s: (typeof p.serie)[number]) => s.valido_pct >= pastos.min_valido_pasto_pct && mesesOk.includes(s.mes);
    const media = p.serie.map((s) => (usar(s) ? s.media : null));
    const p10 = p.serie.map((s) => (usar(s) ? s.p10 : null));
    const p90 = p.serie.map((s) => (usar(s) ? s.p90 : null));
    const normal = p.serie.map((s) => p.climatologia[Number(s.mes.slice(5, 7)) - 1].media);
    const iSel = p.serie.findIndex((s) => s.mes === mes);
    const raio = p.serie.map((_, i) => (i === iSel ? 7 : 0));
    if (grafico) grafico.destroy();
    grafico = new Chart(canvas, {
      type: "line",
      data: {
        labels: rotulos,
        datasets: [
          { label: "p90", data: p90, borderWidth: 0, pointRadius: 0, fill: "+1", backgroundColor: CORES.verdeFaixa, spanGaps: false },
          { label: "p10", data: p10, borderWidth: 0, pointRadius: 0, fill: false, spanGaps: false },
          { label: "Normal do mês", data: normal, borderColor: CORES.media, borderDash: [5, 5], borderWidth: 1.5, pointRadius: 0 },
          { label: "Vigor médio", data: media, borderColor: CORES.verde, backgroundColor: CORES.verde, borderWidth: 2,
            pointRadius: raio, pointBackgroundColor: CORES.destaque, pointHoverRadius: 6, spanGaps: false },
        ],
      },
      options: {
        interaction: { mode: "index", intersect: false },
        plugins: {
          legend: { labels: { filter: (i) => !["p10", "p90"].includes(String(i.text)) } },
          tooltip: {
            filter: (i) => !["p10", "p90"].includes(String(i.dataset.label)),
            callbacks: {
              title: (it) => maiuscula(mesPorExtenso(p.serie[it[0].dataIndex].mes)),
              label: (c) => `${c.dataset.label}: ${c.parsed.y === null ? "sem dados" : num(c.parsed.y, 2)}`,
            },
          },
        },
        scales: {
          x: { grid: { display: false }, ticks: { maxRotation: 0, autoSkipPadding: 18 } },
          y: { suggestedMin: 0, suggestedMax: 0.9, title: { display: true, text: "vigor" } },
        },
        onClick: (_e, els) => {
          if (!els.length) return;
          const m = p.serie[els[0].index].mes;
          if (mesesOk.includes(m)) definirMes(m);
        },
      },
      plugins: [linhaGuia],
    });
  }

  function blocoMapBiomas(p: Pasto): HTMLElement {
    const caixa = el("div", {}, el("h3", {}, "Vigor das pastagens segundo o MapBiomas"));
    if (mb.situacao !== "ok" || !mb.vigor) {
      caixa.append(el("p", { class: "nota" }, "Aguardando os dados do MapBiomas (eles precisam ser baixados pelo Google Earth Engine; veja “Sobre os dados”)."));
      return caixa;
    }
    const porPasto = mb.vigor_por_pasto?.[p.nome];
    const anos = Object.keys(mb.vigor).sort().reverse();
    const nomeClasse = (k: string) => (k === "medio" ? "médio" : k);
    if (porPasto) {
      // pasto cadastrado: classe predominante do pasto em cada ano
      const linhas = anos.filter((a) => porPasto[a]).map((a) => el("tr", {}, el("td", {}, a), el("td", {}, maiuscula(nomeClasse(porPasto[a])))));
      caixa.append(el("div", { class: "rolagem" }, el("table", { class: "tabela" },
        el("thead", {}, el("tr", {}, el("th", {}, "Ano"), el("th", {}, "Vigor predominante"))), el("tbody", {}, ...linhas))));
    } else {
      // fazenda inteira: área de pastagem em cada classe de vigor
      caixa.append(el("p", { class: "nota" }, "Área de pastagem da fazenda em cada classe de vigor do MapBiomas (a classe com mais área está em negrito)."));
      const linhas = anos.map((a) => {
        const v = mb.vigor![a];
        const valores = [v.baixo ?? 0, v.medio ?? 0, v.alto ?? 0];
        const maior = valores.indexOf(Math.max(...valores));
        return el("tr", {}, el("td", {}, a), ...valores.map((x, i) => el("td", {}, i === maior ? el("strong", {}, `${num(x, 0)} ha`) : `${num(x, 0)} ha`)));
      });
      caixa.append(el("div", { class: "rolagem", style: "max-height:22rem;overflow-y:auto" }, el("table", { class: "tabela" },
        el("thead", {}, el("tr", {}, el("th", {}, "Ano"), el("th", {}, "Baixo"), el("th", {}, "Médio"), el("th", {}, "Alto"))),
        el("tbody", {}, ...linhas))));
    }
    caixa.append(el("p", { class: "fonte" }, `Fonte: ${mb.colecao ?? "MapBiomas"} (vigor das pastagens, uma classificação por ano).`));
    return caixa;
  }

  function definirMes(m: string) {
    mes = m;
    sel.value = m;
    const i = mesesOk.indexOf(m);
    ant.disabled = i <= 0;
    prox.disabled = i >= mesesOk.length - 1;
    pintar();
    desenharCartao();
  }

  sel.addEventListener("change", () => definirMes(sel.value));
  ant.addEventListener("click", () => definirMes(mesesOk[Math.max(0, mesesOk.indexOf(mes) - 1)]));
  prox.addEventListener("click", () => definirMes(mesesOk[Math.min(mesesOk.length - 1, mesesOk.indexOf(mes) + 1)]));
  botaoDetalhe.addEventListener("click", () => {
    detalhe = !detalhe;
    botaoDetalhe.setAttribute("aria-pressed", String(detalhe));
    mapa.setLayoutProperty("detalhe", "visibility", detalhe ? "visible" : "none");
    mapa.setPaintProperty("pastos-cor", "fill-opacity", detalhe ? 0 : 0.78);
  });
  definirMes(mes);
}
