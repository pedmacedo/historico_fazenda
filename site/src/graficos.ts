// Chart.js com só as peças usadas e o tema escuro do site.
import {
  BarController, BarElement, CategoryScale, Chart, Filler, Legend, LinearScale, LineController, LineElement,
  PointElement, ScatterController, Tooltip,
} from "chart.js";

Chart.register(BarController, BarElement, CategoryScale, Filler, Legend, LinearScale, LineController, LineElement,
  PointElement, ScatterController, Tooltip);

const raiz = parseFloat(getComputedStyle(document.documentElement).fontSize) || 18;
Chart.defaults.font.family = getComputedStyle(document.body).fontFamily;
Chart.defaults.font.size = Math.round(raiz * 0.72);
Chart.defaults.color = "#c9c3b4";
Chart.defaults.borderColor = "rgba(255,255,255,0.08)";
Chart.defaults.maintainAspectRatio = false;
Chart.defaults.plugins.tooltip.backgroundColor = "rgba(20,22,17,0.95)";
Chart.defaults.plugins.tooltip.borderColor = "#555";
Chart.defaults.plugins.tooltip.borderWidth = 1;
Chart.defaults.plugins.tooltip.padding = 10;
Chart.defaults.plugins.tooltip.titleFont = { weight: "bold", size: Math.round(raiz * 0.75) };
Chart.defaults.plugins.tooltip.bodyFont = { size: Math.round(raiz * 0.72) };
Chart.defaults.plugins.legend.labels.boxWidth = 14;
Chart.defaults.plugins.legend.labels.boxHeight = 14;

export const CORES = {
  verde: "#8fbf4f",
  verdeFaixa: "rgba(143,191,79,0.22)",
  media: "#b8b2a4",
  chuva: "#4f9be8",
  agua: "#4f9be8",
  destaque: "#ffd21f",
  grade: "rgba(255,255,255,0.08)",
};

/** Linha vertical que acompanha o mouse/dedo (crosshair). */
export const linhaGuia = {
  id: "linhaGuia",
  afterDraw(chart: Chart) {
    const ativos = chart.tooltip?.getActiveElements();
    if (!ativos || !ativos.length) return;
    const x = ativos[0].element.x;
    const { top, bottom } = chart.chartArea;
    const ctx = chart.ctx;
    ctx.save();
    ctx.strokeStyle = "rgba(255,255,255,0.35)";
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(x, top);
    ctx.lineTo(x, bottom);
    ctx.stroke();
    ctx.restore();
  },
};

export { Chart };
