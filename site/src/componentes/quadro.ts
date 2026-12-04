// Quadro de imagem georreferenciada (EPSG:3857) com o contorno da fazenda desenhado em SVG.
// Todas as imagens do pipeline têm a mesma caixa (manifesto.limites), então um mesmo
// contorno serve para todas.
import type { Manifesto, Perimetro } from "../dados";
import { el } from "../util";

const R = 6378137;
const merc = (lon: number, lat: number): [number, number] => [
  (R * lon * Math.PI) / 180,
  R * Math.log(Math.tan(Math.PI / 4 + (lat * Math.PI) / 360)),
];

export function caminhoContorno(man: Manifesto, geojson: Perimetro): string {
  const { cantos, largura_px: w, altura_px: h } = man.limites;
  const [x0, y1] = merc(cantos[0][0], cantos[0][1]);
  const [x1, y0] = merc(cantos[2][0], cantos[2][1]);
  const partes: string[] = [];
  for (const f of geojson.features) {
    const g = f.geometry;
    const poligonos = g.type === "MultiPolygon" ? (g.coordinates as unknown as number[][][][]) : [g.coordinates];
    for (const pol of poligonos) {
      for (const anel of pol) {
        partes.push(anel.map(([lon, lat], i) => {
          const [x, y] = merc(lon, lat);
          return `${i ? "L" : "M"}${(((x - x0) / (x1 - x0)) * w).toFixed(1)},${(((y1 - y) / (y1 - y0)) * h).toFixed(1)}`;
        }).join("") + "Z");
      }
    }
  }
  return partes.join("");
}

/** Largura do terreno mostrado no quadro, em metros. */
export function larguraTerrenoM(man: Manifesto): number {
  const { cantos } = man.limites;
  const [x0] = merc(cantos[0][0], cantos[0][1]);
  const [x1] = merc(cantos[1][0], cantos[1][1]);
  const lat = (cantos[0][1] + cantos[2][1]) / 2;
  return (x1 - x0) * Math.cos((lat * Math.PI) / 180);
}

export interface OpcoesQuadro {
  fundo?: string;          // imagem de fundo (ex.: imagem recente)
  fundoEscuro?: boolean;   // escurece o fundo para destacar a camada
  norte?: boolean;
  escala?: boolean;
  contorno?: boolean;
  rotulo?: string;         // aria-label do quadro
}

export class Quadro {
  raiz: HTMLDivElement;
  private camada: HTMLImageElement;
  private selo: HTMLDivElement;
  private semDados: HTMLDivElement;

  constructor(man: Manifesto, perimetro: Perimetro, op: OpcoesQuadro = {}) {
    const { largura_px: w, altura_px: h } = man.limites;
    this.raiz = el("div", { class: "quadro", role: "img", "aria-label": op.rotulo ?? "Imagem de satélite da fazenda" });
    this.raiz.style.aspectRatio = `${w} / ${h}`;
    // nunca mais alto que ~85% da tela (TV e celular deitado), mantendo a proporção
    this.raiz.style.maxWidth = `calc(85vh * ${(w / h).toFixed(4)})`;
    if (op.fundo) {
      const f = el("img", { src: op.fundo, alt: "", class: op.fundoEscuro ? "camada-escura" : "", decoding: "async" });
      this.raiz.append(f);
    }
    this.camada = el("img", { alt: "", class: "camada", decoding: "async" });
    this.camada.hidden = true;
    this.raiz.append(this.camada);
    if (op.contorno !== false) {
      const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
      svg.setAttribute("viewBox", `0 0 ${w} ${h}`);
      svg.setAttribute("preserveAspectRatio", "none");
      svg.setAttribute("class", "contorno");
      svg.setAttribute("aria-hidden", "true");
      const p = document.createElementNS("http://www.w3.org/2000/svg", "path");
      p.setAttribute("d", caminhoContorno(man, perimetro));
      svg.append(p);
      this.raiz.append(svg);
    }
    this.selo = el("div", { class: "selo" });
    this.selo.hidden = true;
    this.semDados = el("div", { class: "sem-dados" });
    this.semDados.hidden = true;
    this.raiz.append(this.selo, this.semDados);
    if (op.norte !== false) this.raiz.append(el("div", { class: "norte", title: "Norte para cima" }, "N↑"));
    if (op.escala) {
      const larg = larguraTerrenoM(man);
      const pct = (1000 / larg) * 100;
      const e = el("div", { class: "escala", "aria-hidden": "true" }, "1 km", el("i"));
      e.style.width = `${pct}%`;
      this.raiz.append(e);
    }
  }

  /** Troca a camada principal. Resolve quando a imagem estiver carregada. */
  definirCamada(src: string | null, alt = ""): Promise<void> {
    if (!src) {
      this.camada.hidden = true;
      return Promise.resolve();
    }
    return new Promise((ok) => {
      let feito = false;
      const pronto = () => { if (feito) return; feito = true; this.camada.hidden = false; ok(); };
      const falhou = () => { if (feito) return; feito = true; ok(); };
      this.camada.addEventListener("load", pronto, { once: true });
      this.camada.addEventListener("error", falhou, { once: true });
      this.camada.alt = alt;
      this.camada.src = src;
      if (this.camada.complete && this.camada.naturalWidth) pronto();
    });
  }

  definirSelo(texto: string | null, sub?: string) {
    this.selo.hidden = !texto;
    this.selo.innerHTML = "";
    if (texto) {
      this.selo.append(texto);
      if (sub) this.selo.append(el("small", {}, sub));
    }
  }

  definirSemDados(texto: string | null) {
    this.semDados.hidden = !texto;
    this.semDados.textContent = texto ?? "";
  }
}
