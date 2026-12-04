// Formatação em português do Brasil e pequenas utilidades.
import type { Manifesto } from "./dados";

export const MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto",
  "setembro", "outubro", "novembro", "dezembro"];
export const MESES_CURTOS = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"];

export const maiuscula = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

export function num(v: number | null | undefined, casas = 0): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return "—";
  return v.toLocaleString("pt-BR", { minimumFractionDigits: casas, maximumFractionDigits: casas });
}

/** "2024-07" -> "julho de 2024" */
export function mesPorExtenso(mes: string): string {
  const [a, m] = mes.split("-").map(Number);
  return `${MESES[m - 1]} de ${a}`;
}

/** "2024-07" -> "jul/24" */
export function mesCurto(mes: string): string {
  const [a, m] = mes.split("-").map(Number);
  return `${MESES_CURTOS[m - 1]}/${String(a).slice(2)}`;
}

/** "2026-12-02" -> "2 de dezembro de 2026" */
export function dataPorExtenso(data: string): string {
  const [a, m, d] = data.split("-").map(Number);
  return `${d} de ${MESES[m - 1]} de ${a}`;
}

export function hectares(ha: number, casas = 1): string {
  return `${num(ha, casas)} ha`;
}

export function alqueires(ha: number, casas = 1): string {
  return `${num(ha / 4.84, casas)} alqueires`;
}

/** Interpola a paleta do vigor (mesma do pipeline). */
export function corVigor(v: number | null | undefined, paleta: Manifesto["paleta_vigor"]): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return "#555";
  const p = paleta;
  if (v <= p[0].ndvi) return p[0].cor;
  if (v >= p[p.length - 1].ndvi) return p[p.length - 1].cor;
  for (let i = 1; i < p.length; i++) {
    if (v <= p[i].ndvi) {
      const t = (v - p[i - 1].ndvi) / (p[i].ndvi - p[i - 1].ndvi);
      const a = hexRgb(p[i - 1].cor), b = hexRgb(p[i].cor);
      return `rgb(${a.map((x, k) => Math.round(x + (b[k] - x) * t)).join(",")})`;
    }
  }
  return p[p.length - 1].cor;
}

export function hexRgb(h: string): number[] {
  const s = h.replace("#", "");
  return [0, 2, 4].map((i) => parseInt(s.slice(i, i + 2), 16));
}

export function classeVigor(v: number | null | undefined, classes: Manifesto["classes_vigor"]): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return "Sem dados";
  return (classes.find((c) => v <= c.ate) ?? classes[classes.length - 1]).nome;
}

export function el<K extends keyof HTMLElementTagNameMap>(tag: K, atributos: Record<string, string> = {},
  ...filhos: (Node | string | null | undefined)[]): HTMLElementTagNameMap[K] {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(atributos)) {
    if (k === "class") e.className = v;
    else if (k === "html") e.innerHTML = v;
    else e.setAttribute(k, v);
  }
  for (const f of filhos) if (f !== null && f !== undefined) e.append(f);
  return e;
}

export const reduzirMovimento = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;

export const ICONES = {
  play: '<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M7 4.5v15l13-7.5z"/></svg>',
  pausa: '<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M6 4h4.5v16H6zM13.5 4H18v16h-4.5z"/></svg>',
  anterior: '<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="none" stroke="currentColor" stroke-width="3" d="M15 4l-8 8 8 8"/></svg>',
  proximo: '<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="none" stroke="currentColor" stroke-width="3" d="M9 4l8 8-8 8"/></svg>',
};
