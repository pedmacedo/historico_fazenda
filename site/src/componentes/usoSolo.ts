// Uso da terra por ano (MapBiomas): organiza as classes numa ordem fixa, com as cores oficiais.
import type { MapBiomas } from "../dados";

// Ordem fixa: usos agropecuários primeiro, depois vegetação nativa e áreas úmidas.
const ORDEM = [15, 39, 41, 19, 20, 36, 9, 21, 3, 4, 12, 11, 6, 33, 26, 24, 25, 22];
const MINIMO_HA = 2; // classes que nunca passam disso viram "Outros"

export interface SerieUso { nome: string; cor: string; areas: (number | null)[] }

export function seriesUsoSolo(mb: MapBiomas): { anos: string[]; series: SerieUso[] } {
  const cob = mb.cobertura ?? {};
  const anos = Object.keys(cob).sort();
  const info = new Map<number, { nome: string; cor: string; max: number }>();
  for (const a of anos) for (const c of cob[a]) {
    const i = info.get(c.classe) ?? { nome: c.nome, cor: c.cor, max: 0 };
    i.max = Math.max(i.max, c.area_ha);
    info.set(c.classe, i);
  }
  const posicao = (k: number) => (ORDEM.includes(k) ? ORDEM.indexOf(k) : 100 + k);
  const principais = [...info.entries()].filter(([, i]) => i.max >= MINIMO_HA).map(([k]) => k).sort((a, b) => posicao(a) - posicao(b));
  const area = (a: string, k: number) => cob[a].find((c) => c.classe === k)?.area_ha ?? 0;
  const series: SerieUso[] = principais.map((k) => ({
    nome: info.get(k)!.nome, cor: info.get(k)!.cor, areas: anos.map((a) => Math.round(area(a, k) * 10) / 10),
  }));
  const outros = anos.map((a) => cob[a].filter((c) => !principais.includes(c.classe)).reduce((s, c) => s + c.area_ha, 0));
  if (outros.some((v) => v > 0.05)) series.push({ nome: "Outros", cor: "#9a9a9a", areas: outros.map((v) => Math.round(v * 10) / 10) });
  return { anos, series };
}

/** "236 ha de pastagem, 161 ha de soja e 95 ha de floresta" (as 3 maiores classes do ano). */
export function resumoAno(mb: MapBiomas, ano: string, quantas = 3): string | null {
  const c = mb.cobertura?.[ano];
  if (!c?.length) return null;
  const partes = [...c].sort((a, b) => b.area_ha - a.area_ha).slice(0, quantas)
    .map((x) => `${Math.round(x.area_ha).toLocaleString("pt-BR")} ha de ${x.nome.toLowerCase()}`);
  return partes.length > 1 ? `${partes.slice(0, -1).join(", ")} e ${partes[partes.length - 1]}` : partes[0];
}
