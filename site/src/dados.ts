// Tipos e carregamento dos dados gerados pelo pipeline (site/public/dados/).

export const BASE_DADOS = `${import.meta.env.BASE_URL}dados/`;

export interface Manifesto {
  titulo: string;
  fazenda: {
    nome: string; municipio: string; uf: string; area_ha: number; area_alqueires: number;
    area_declarada_ha: number; diferenca_ha: number; perimetro_km: number; centroide: [number, number];
  };
  atualizado_em: string;
  limites: { cantos: [number, number][]; largura_px: number; altura_px: number };
  paleta_vigor: { ndvi: number; cor: string }[];
  classes_vigor: { ate: number; nome: string }[];
  fontes: { nome: string; uso: string; resolucao: string; acesso: string }[];
  secoes: Record<string, { situacao: string; mensagem?: string; periodo?: string }>;
  sem_dados: { vigor_meses: string[]; linha_do_tempo_anos: number[]; chuva_meses: string[] };
}

export interface MesVigor {
  mes: string; situacao: string; valido_pct: number | null; datas_usadas: number; chuva_mm: number | null;
  imagem: string | null; media?: number | null; p10?: number | null; p90?: number | null;
}
export interface Climatologia { mes: number; media: number | null; dp: number | null; n: number }
export interface Vigor { situacao: string; periodo: string; min_valido_pct: number; climatologia: Climatologia[]; meses: MesVigor[] }

export interface AnoHistorico {
  ano: number; situacao: string; valido_pct: number; janela: string | null; sensores: string[] | null;
  datas: string[] | null; ndvi_medio: number | null; imagem: string | null;
}
export interface Historico { situacao: string; fonte: string; meses: string; periodo: string; anos: AnoHistorico[] }

export interface PontoSerie { mes: string; media: number | null; p10: number | null; p90: number | null; valido_pct: number }
export interface Pasto {
  id: string; nome: string; capim: string | null; observacoes: string | null; reformas: { ano: number; o_que: string }[];
  area_ha: number; area_alqueires: number; serie: PontoSerie[]; climatologia: Climatologia[];
}
export interface Pastos {
  divididos: boolean; min_valido_pasto_pct: number;
  fazenda: { serie: PontoSerie[]; climatologia: Climatologia[] };
  pastos: Pasto[]; ranking: Record<string, string[]>;
}

export interface EventoCheia { inicio: string; fim: string; pico_data: string; pico_pct: number; pico_ha: number; passagens: number }
export interface Alagamento {
  situacao: string; imagem: string; limiar_agua_aberta_db: number; baixada_cota_max_m: number; baixada_ha: number;
  passagens: number; passagens_cheia: number; primeira: string; ultima: string;
  passagens_por_ano: Record<string, number>; area_por_classe_ha: Record<string, number>;
  parametros: { meses_cheia: number[]; baixada_ate_m: number };
  legenda: { classe: number; nome: string; cor: string | null }[];
  serie: { data: string; alagado_pct: number | null; alagado_ha: number | null; cheia: boolean }[];
  eventos: EventoCheia[];
}

export interface Chuva { situacao: string; fonte: string; observacao: string; mensal: { mes: string; mm: number | null }[] }

export interface MapBiomas {
  situacao: string; mensagem?: string; colecao?: string;
  cobertura?: Record<string, { classe: number; area_ha: number; nome: string; cor: string }[]>;
  vigor?: Record<string, { baixo?: number; medio?: number; alto?: number }>;
  vigor_por_pasto?: Record<string, Record<string, string>>;
}

export interface Perimetro { type: "FeatureCollection"; features: { geometry: { type: string; coordinates: number[][][] } }[] }

const cache = new Map<string, Promise<unknown>>();

export function carregar<T>(arquivo: string): Promise<T> {
  if (!cache.has(arquivo)) {
    cache.set(arquivo, fetch(BASE_DADOS + arquivo).then((r) => {
      if (!r.ok) throw new Error(`Não consegui carregar ${arquivo} (${r.status})`);
      return r.json();
    }));
  }
  return cache.get(arquivo) as Promise<T>;
}

export const url = (caminho: string) => BASE_DADOS + caminho;

export function preCarregarImagem(src: string): Promise<void> {
  return new Promise((ok) => {
    const im = new Image();
    im.onload = () => ok();
    im.onerror = () => ok();
    im.src = src;
  });
}
