"""Do catálogo de métricas ao painel em abas, lendo só da gold.

Importa a consulta do src/catalogo.py, onde ficam todas as métricas, as derivadas (a variação
contra o ano anterior) inclusive. Calcula os números de cada aba e grava painel/visoes.js, que o
painel/painel.html lê. Nem este arquivo nem a página escrevem uma fórmula: a métrica nova entra
no catálogo, e a página só desenha.

Como rodar, da pasta do projeto, depois do model.py:

    uv run python src/painel.py

e abrir painel/painel.html no navegador. As bibliotecas de gráfico estão em painel/lib/, então
o painel abre sem internet.
"""

import json
import unicodedata
from pathlib import Path

import pandas as pd

from catalogo import CATALOGO, consulta

DIR_PAINEL = Path("painel")
RESULTADOS = Path("data/analise/resultados.csv")  # os vereditos gravados pelo src/analise.py
TRIENIO_FINAL = "ano IN (2018, 2019, 2020)"
TERCOS = ["menos cresceu", "meio", "mais cresceu"]

# Os cartões da Visão geral: cada um é uma métrica do catálogo com a sua derivada <nome>_yoy
CARTOES = ["registros", "registros_30_mais", "participacao_30_mais", "participacao_menos_20",
           "participacao_idade_ignorada"]


def registros(df):
    """O DataFrame como lista de dicionários com tipos que o JSON aceita."""
    return json.loads(df.to_json(orient="records"))


def br(valor, casas=0):
    return f"{valor:,.{casas}f}".replace(",", "_").replace(".", ",").replace("_", ".")


def seis_casas(x):
    """Arredonda todo número do arquivo a seis casas decimais.

    O DuckDB soma em paralelo, e a ordem da soma muda a última casa do ponto flutuante de uma
    execução para outra. Com o arredondamento, rodar de novo sobre a mesma gold grava o mesmo
    arquivo.
    """
    if isinstance(x, float):
        return round(x, 6)
    if isinstance(x, dict):
        return {k: seis_casas(v) for k, v in x.items()}
    if isinstance(x, list):
        return [seis_casas(v) for v in x]
    return x


if __name__ == "__main__":

    # 1. Visão geral: os cartões contra o ano anterior e os registros por ano ---------------

    serie = consulta(CARTOES + [f"{k}_yoy" for k in CARTOES] + ["participacao_35_mais"], ["ano"])
    por_ano = serie.set_index("ano")
    ATUAL = int(por_ano.index.max())
    ANTERIOR, PRIMEIRO = ATUAL - 1, int(por_ano.index.min())
    cartoes = {k: {"atual": float(por_ano.at[ATUAL, k]),
                   "anterior": float(por_ano.at[ANTERIOR, k]),
                   "variacao": float(por_ano.at[ATUAL, f"{k}_yoy"]),
                   "unidade": CATALOGO["metricas"][f"{k}_yoy"]["comparacao"]}
               for k in CARTOES}
    menor = int(por_ano["registros"].idxmin())
    trienio_final = consulta("registros", ["ano"], TRIENIO_FINAL)["registros"].mean()
    queda_trienio = 100 * (1 - por_ano.at[ATUAL, "registros"] / trienio_final)

    # 2. Idade das mães: a participação por ano e por porte do município ---------------------

    trinta = por_ano["participacao_30_mais"]
    porte_antes = consulta("participacao_30_mais", ["porte_2003"], TRIENIO_FINAL).set_index("porte_2003")
    porte_atual = consulta("participacao_30_mais", ["porte_2003"], f"ano = {ATUAL}").set_index("porte_2003")
    porte = (porte_antes.rename(columns={"participacao_30_mais": "trienio_final"})
             .join(porte_atual.rename(columns={"participacao_30_mais": "atual"}))
             .reindex(["até 20 mil", "20 a 50 mil", "50 a 100 mil", "mais de 100 mil"]).reset_index())
    # O primeiro ano em que as mães com 30 anos ou mais passam as com menos de 20, sem voltar atrás
    acima = por_ano["participacao_30_mais"] > por_ano["participacao_menos_20"]
    cruzamento = int(acima[~acima].index.max() + 1) if not acima.all() else PRIMEIRO
    subiu_em_todos = bool((porte["atual"] > porte["trienio_final"]).all())

    # 3. População e taxa: a taxa por terço de crescimento -----------------------------------

    taxa = consulta("taxa_por_mil", ["ano", "terco_crescimento"],
                    "terco_crescimento <> 'sem os dois triênios'")
    taxa_trienio = consulta("taxa_por_mil", ["terco_crescimento"],
                            f"{TRIENIO_FINAL} AND terco_crescimento <> 'sem os dois triênios'"
                            ).set_index("terco_crescimento")["taxa_por_mil"]
    taxa_atual = taxa[taxa["ano"] == ATUAL].set_index("terco_crescimento")["taxa_por_mil"]
    queda_taxa = (100 * (1 - taxa_atual / taxa_trienio)).reindex(TERCOS)
    anos_populacao = sorted(int(a) for a in taxa["ano"].unique())

    # O veredito da P1 vem da análise, e não do catálogo; a nota traduz o veredito para quem planeja
    nota_taxa = ""
    if RESULTADOS.exists():
        analise = pd.read_csv(RESULTADOS).set_index("id")
        vereditos = {ano: analise.at[f"p1_taxa_{ano}", "veredito"] for ano in (2021, 2024)}
        if set(vereditos.values()) == {"os dados não decidem"}:
            nota_taxa = ("Nos municípios que mais cresceram, a taxa caiu um pouco menos, mas a diferença é incerta: "
                         "nem em 2021 nem em 2024 os dados permitem dizer se ela chega aos 3 pontos "
                         "que mudariam o planejamento.")
        else:
            nota_taxa = ("Diferença entre os grupos, com 3 pontos como a menor que muda o planejamento: "
                         f"em 2021, {vereditos[2021]}; em 2024, {vereditos[2024]}.")

    # 4. Municípios: registros e idade das mães no último ano --------------------------------

    municipios = consulta(["registros", "registros_yoy", "participacao_30_mais",
                           "participacao_35_mais", "registros_35_mais"],
                          ["ano", "cod_municipio", "municipio", "porte_2003"])
    municipios = municipios[municipios["ano"] == ATUAL].drop(columns="ano")
    # A subida das mães de 30+ contra 2018–2020, a mesma comparação da P2, município a município
    antes = consulta("participacao_30_mais", ["cod_municipio"], TRIENIO_FINAL).set_index("cod_municipio")
    municipios["subida_30_mais"] = 100 * (municipios["participacao_30_mais"]
                                          - municipios["cod_municipio"].map(antes["participacao_30_mais"]))
    sem_acento = lambda nomes: nomes.map(lambda n: unicodedata.normalize("NFKD", n).encode("ascii", "ignore").decode())
    municipios = municipios.sort_values("municipio", key=sem_acento)
    com_variacao = municipios["registros_yoy"].notna()
    caiu = int((municipios.loc[com_variacao, "registros_yoy"] < 0).sum())

    # Quantos municípios, dos que mais têm mães de 35+, somam metade delas no estado
    mais_velhas = municipios["registros_35_mais"].sort_values(ascending=False)
    metade = int((mais_velhas.cumsum() < mais_velhas.sum() / 2).sum()) + 1
    assert mais_velhas.iloc[:metade].sum() >= mais_velhas.sum() / 2 > mais_velhas.iloc[:metade - 1].sum()

    # 5. O arquivo que o painel lê -----------------------------------------------------------

    # Os títulos dizem o achado e são escritos aqui, ao lado do número que os sustenta.
    visoes = {
        "ano": ATUAL, "anterior": ANTERIOR, "primeiro": PRIMEIRO,
        "cartoes": cartoes,
        "serie": registros(serie[["ano", "registros", "participacao_30_mais", "participacao_35_mais",
                                  "participacao_menos_20", "participacao_idade_ignorada"]]),
        "porte": registros(porte),
        "taxa": registros(taxa),
        "anos_populacao": anos_populacao,
        "taxa_resumo": [{"terco": t, "trienio_final": float(taxa_trienio[t]),
                         "ano_2021": float(taxa[(taxa["ano"] == 2021) & (taxa["terco_crescimento"] == t)]
                                           ["taxa_por_mil"].iloc[0]),
                         "atual": float(taxa_atual[t]), "queda": float(queda_taxa[t])} for t in TERCOS],
        "municipios": registros(municipios),
        "nota_taxa": nota_taxa,
        "titulos": {
            "registros": (f"Em {ATUAL}, o estado registrou {br(por_ano.at[ATUAL, 'registros'])} nascimentos, "
                          + (f"o menor número desde {PRIMEIRO}" if menor == ATUAL else f"acima do mínimo de {menor}")
                          + f", {br(queda_trienio)}% abaixo da média de 2018–2020"),
            "idade": f"As mães com 30 anos ou mais passaram de {br(100 * trinta[PRIMEIRO], 1)}% "
                     f"para {br(100 * trinta[ATUAL], 1)}% dos registros, de {PRIMEIRO} a {ATUAL}",
            "porte": ("A subida desde 2018–2020 aparece nos municípios de todos os portes" if subiu_em_todos
                      else "A subida desde 2018–2020 não aparece em todos os portes de município"),
            "taxa": f"De 2018–2020 a {ATUAL}, a taxa caiu {br(queda_taxa['mais cresceu'])}% nos municípios "
                    f"que mais cresceram e {br(queda_taxa['menos cresceu'])}% nos que menos cresceram",
            "taxa_tabela": ("A taxa caiu nos três grupos" if (queda_taxa > 0).all()
                            else "A taxa não caiu em todos os grupos"),
            "anos": f"Desde {cruzamento}, as mães com 30 anos ou mais são mais numerosas que as com menos de 20",
            "municipios": f"Em {ATUAL}, {metade} dos {len(municipios)} municípios concentraram metade das "
                          f"{br(mais_velhas.sum())} mães com 35 anos ou mais",
            "municipios_queda": f"Os registros caíram em {caiu} dos {int(com_variacao.sum())} municípios "
                                f"de {ANTERIOR} para {ATUAL}.",
        },
    }

    DIR_PAINEL.mkdir(exist_ok=True)
    destino = DIR_PAINEL / "visoes.js"
    destino.write_text("window.VISOES = " + json.dumps(seis_casas(visoes), ensure_ascii=False) + ";",
                       encoding="utf-8")

    print(f"gravado: {destino} ({destino.stat().st_size} bytes)")
    for k, v in cartoes.items():
        print(f"  {k:30} {ATUAL}: {br(v['atual'], 4):>12}   {ANTERIOR}: {br(v['anterior'], 4):>12}"
              f"   variação: {br(v['variacao'], 2)} {v['unidade']}")
    for titulo in visoes["titulos"].values():
        print(f"  título: {titulo}")
