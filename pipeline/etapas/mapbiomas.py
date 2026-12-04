"""Etapa 'mapbiomas': uso do solo por ano e classe de vigor das pastagens.

A Coleção 11 do MapBiomas só é distribuída pelo Google Earth Engine, que exige uma conta
Google. Por isso o recorte é feito no notebook notebooks/mapbiomas_colab.ipynb, que o Pedro
roda no Colab e que gera dados/entrada/mapbiomas.json. Esta etapa só valida e organiza esse
arquivo; se ele não existir, registra "aguardando" (sem inventar dados).
"""
from __future__ import annotations

import logging

from pipeline import comum as c

log = logging.getLogger("pipeline.mapbiomas")

# Legenda resumida da Coleção 11 (códigos -> nome simples e cor oficial)
LEGENDA = {
    3: ("Floresta", "#1f8d49"), 4: ("Cerrado (savana)", "#7dc975"), 5: ("Mangue", "#04381d"),
    6: ("Floresta alagável", "#026975"), 11: ("Brejo / área úmida", "#519799"),
    12: ("Campo nativo", "#d6bc74"), 15: ("Pastagem", "#edde8e"), 18: ("Agricultura", "#e974ed"),
    19: ("Lavoura temporária", "#c27ba0"), 39: ("Soja", "#f5b3c8"), 20: ("Cana", "#db7093"),
    40: ("Arroz", "#c71585"), 62: ("Algodão", "#ff69b4"), 41: ("Outras lavouras temporárias", "#f54ca9"),
    36: ("Lavoura perene", "#d082de"), 46: ("Café", "#d68fe2"), 47: ("Citros", "#9932cc"),
    35: ("Dendê", "#9065d0"), 48: ("Outras lavouras perenes", "#e6ccff"), 9: ("Silvicultura", "#7a5900"),
    21: ("Mosaico de usos", "#ffefc3"), 22: ("Área não vegetada", "#d4271e"), 23: ("Praia / areia", "#ffa07a"),
    24: ("Área urbanizada", "#d4271e"), 30: ("Mineração", "#9c0027"), 25: ("Outras áreas não vegetadas", "#db4d4f"),
    26: ("Água", "#2532e4"), 33: ("Rio, lago e oceano", "#2532e4"), 31: ("Aquicultura", "#091077"),
    29: ("Afloramento rochoso", "#ffaa5f"), 50: ("Restinga herbácea", "#ad5100"), 49: ("Restinga arbórea", "#02d659"),
    32: ("Apicum", "#fc8114"), 27: ("Não observado", "#ffffff"),
}
VIGOR = {1: "baixo", 2: "médio", 3: "alto"}


def executar(cfg: dict, **_) -> None:
    pasta = c.pasta_cache("mapbiomas")
    origem = c.RAIZ / cfg["mapbiomas"]["arquivo"]
    dados = c.ler_json(origem)
    if not dados:
        c.salvar_json(pasta / "mapbiomas.json", {
            "situacao": "aguardando",
            "mensagem": "Rode notebooks/mapbiomas_colab.ipynb no Google Colab e salve o resultado em "
                        "dados/entrada/mapbiomas.json.",
        })
        log.warning("MapBiomas: %s não encontrado; seção fica 'aguardando'.", origem)
        return
    # Completa nomes e cores das classes a partir dos códigos
    for ano in dados.get("cobertura", {}).values():
        for item in ano:
            nome, cor = LEGENDA.get(int(item["classe"]), (f"Classe {item['classe']}", "#999999"))
            item.setdefault("nome", nome)
            item.setdefault("cor", cor)
    dados["situacao"] = "ok"
    c.salvar_json(pasta / "mapbiomas.json", dados)
    log.info("MapBiomas: %d anos de cobertura, %d anos de vigor", len(dados.get("cobertura", {})),
             len(dados.get("vigor", {})))
