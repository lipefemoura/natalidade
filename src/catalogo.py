"""O catálogo de métricas: as views da gold, todas as métricas e a consulta, num lugar só.

É o único lugar onde uma métrica se define. O src/painel.py e o analises/relatorio.qmd importam
daqui e nenhum deles escreve uma fórmula: uma métrica nova entra aqui, uma vez, e os dois passam
a vê-la.

Rodado sozinho, confere cada métrica contra a gold, lida direto dos arquivos:

    uv run python src/catalogo.py

Importado de outro script da pasta src/:

    from catalogo import CATALOGO, consulta
"""

import re
from pathlib import Path

import duckdb

DIR_GOLD = Path("data/gold")

if not (DIR_GOLD / "fato_registros.parquet").exists():
    raise SystemExit(f"{DIR_GOLD}/ não encontrado: rode antes o src/transform.py e o src/model.py")

con = duckdb.connect()


# 1. Uma view por fato, com as dimensões ao lado ------------------------------------------

# Granularidade: um município, um ano e uma faixa de idade da mãe. Toda junção é de muitos para um.
con.sql("""
    CREATE VIEW registros AS
    SELECT a.ano, a.decada, m.cod_municipio, m.municipio, m.porte_2003,
           fi.faixa_idade_mae, fi.grupo_idade, f.nascidos
    FROM 'data/gold/fato_registros.parquet' f
    JOIN 'data/gold/dim_ano.parquet' a USING (ano_sk)
    JOIN 'data/gold/dim_municipio.parquet' m USING (municipio_sk)
    JOIN 'data/gold/dim_faixa_idade.parquet' fi USING (faixa_sk)
""")

# Granularidade: um município em um ano (a fato agregada). Toda junção é de muitos para um.
con.sql("""
    CREATE VIEW municipio_ano AS
    SELECT a.ano, a.decada, m.cod_municipio, m.municipio, m.porte_2003,
           f.registros, f.registros_idade_ignorada
    FROM 'data/gold/fato_registros_municipio_ano.parquet' f
    JOIN 'data/gold/dim_ano.parquet' a USING (ano_sk)
    JOIN 'data/gold/dim_municipio.parquet' m USING (municipio_sk)
""")

# Granularidade: um município em um ano com estimativa de população. A população é
# semiaditiva: soma entre municípios do mesmo ano, nunca entre anos.
con.sql("""
    CREATE VIEW populacao AS
    SELECT a.ano, a.decada, m.cod_municipio, m.municipio, m.porte_2003, f.populacao
    FROM 'data/gold/fato_populacao.parquet' f
    JOIN 'data/gold/dim_ano.parquet' a USING (ano_sk)
    JOIN 'data/gold/dim_municipio.parquet' m USING (municipio_sk)
""")

# Granularidade: um município em um ano com registros e com estimativa de população. As duas
# fatos têm a mesma granularidade, então a junção entre elas é de um para um e não repete
# linha. Ela deixa só os pares que estão nas duas, para que o numerador e o denominador da
# taxa tenham os mesmos municípios e anos: fora ficam os anos sem estimativa (2007, 2010, 2022
# e 2023) e os pares em quarentena, que têm população e não têm registros.
#
# O terço de crescimento divide os municípios pela variação da população de 2011-2013 a
# 2018-2020, entre os que têm os seis anos; os demais ficam como 'sem os dois triênios'.
con.sql("""
    CREATE VIEW registros_e_populacao AS
    WITH pares AS (
        SELECT r.municipio_sk, r.ano_sk, r.registros, p.populacao
        FROM 'data/gold/fato_registros_municipio_ano.parquet' r
        JOIN 'data/gold/fato_populacao.parquet' p USING (municipio_sk, ano_sk)
    ),
    crescimento AS (
        SELECT municipio_sk,
               sum(populacao) FILTER (WHERE ano_sk BETWEEN 2018 AND 2020)
                 / sum(populacao) FILTER (WHERE ano_sk BETWEEN 2011 AND 2013) - 1 AS crescimento
        FROM pares WHERE ano_sk BETWEEN 2011 AND 2013 OR ano_sk BETWEEN 2018 AND 2020
        GROUP BY municipio_sk HAVING count(*) = 6
    ),
    tercos AS (
        SELECT municipio_sk,
               ['menos cresceu', 'meio', 'mais cresceu'][ntile(3) OVER (ORDER BY crescimento)] AS terco_crescimento
        FROM crescimento
    )
    SELECT a.ano, a.decada, m.cod_municipio, m.municipio, m.porte_2003,
           coalesce(t.terco_crescimento, 'sem os dois triênios') AS terco_crescimento,
           p.registros, p.populacao
    FROM pares p
    JOIN 'data/gold/dim_ano.parquet' a USING (ano_sk)
    JOIN 'data/gold/dim_municipio.parquet' m USING (municipio_sk)
    LEFT JOIN tercos t USING (municipio_sk)
""")


# 2. O catálogo de métricas ---------------------------------------------------------------

TRINTA_OU_MAIS = "grupo_idade = '30 anos ou mais'"
TRINTA_E_CINCO_OU_MAIS = ("faixa_idade_mae IN ('35 a 39 anos', '40 a 44 anos', '45 a 49 anos',"
                          " '50 anos ou mais')")
IDADE_CONHECIDA = "grupo_idade <> 'Ignorada'"

CATALOGO = {
    "fatos": {
        "registros": {"granularidade": "um município, um ano e uma faixa de idade da mãe",
                      "dimensoes": ["ano", "decada", "cod_municipio", "municipio", "porte_2003",
                                    "faixa_idade_mae", "grupo_idade"]},
        "municipio_ano": {"granularidade": "um município em um ano",
                          "dimensoes": ["ano", "decada", "cod_municipio", "municipio", "porte_2003"]},
        "populacao": {"granularidade": "um município em um ano com estimativa de população",
                      "dimensoes": ["ano", "decada", "cod_municipio", "municipio", "porte_2003"]},
        "registros_e_populacao": {
            "granularidade": "um município em um ano com registros e estimativa de população",
            "dimensoes": ["ano", "decada", "cod_municipio", "municipio", "porte_2003",
                          "terco_crescimento"]},
    },
    # Toda métrica tem fato, fórmula e filtro ("TRUE" quando a definição não tem filtro). As
    # razões saem pela razão das somas, nunca pela média de razões já calculadas. "kpi" marca o
    # que a gestão acompanha para um objetivo, com o objetivo escrito; o resto é métrica.
    "metricas": {
        "registros": {
            "descricao": "nascidos vivos registrados no ano",
            "fato": "municipio_ano", "formula": "SUM(registros)", "filtro": "TRUE",
            "kpi": "dimensionar o atendimento a gestantes de cada município"},
        "registros_30_mais": {
            "descricao": "registros de filhos de mães com 30 anos ou mais",
            "fato": "registros", "formula": "SUM(nascidos)", "filtro": TRINTA_OU_MAIS},
        "registros_35_mais": {
            "descricao": "registros de filhos de mães com 35 anos ou mais",
            "fato": "registros", "formula": "SUM(nascidos)", "filtro": TRINTA_E_CINCO_OU_MAIS,
            "kpi": "dimensionar o pré-natal de alto risco de cada município"},
        "participacao_30_mais": {
            "descricao": "participação das mães com 30 anos ou mais, entre os registros com idade conhecida",
            "fato": "registros",
            "formula": f"SUM(nascidos) FILTER (WHERE {TRINTA_OU_MAIS}) / SUM(nascidos)",
            "filtro": IDADE_CONHECIDA,
            "kpi": "planejar o acompanhamento das gestações depois dos 30 anos"},
        "participacao_35_mais": {
            "descricao": "participação das mães com 35 anos ou mais, entre os registros com idade conhecida",
            "fato": "registros",
            "formula": f"SUM(nascidos) FILTER (WHERE {TRINTA_E_CINCO_OU_MAIS}) / SUM(nascidos)",
            "filtro": IDADE_CONHECIDA},
        "participacao_menos_20": {
            "descricao": "participação das mães com menos de 20 anos, entre os registros com idade conhecida",
            "fato": "registros",
            "formula": "SUM(nascidos) FILTER (WHERE grupo_idade = 'menos de 20 anos') / SUM(nascidos)",
            "filtro": IDADE_CONHECIDA},
        "participacao_idade_ignorada": {
            "descricao": "participação dos registros sem a idade da mãe",
            "fato": "municipio_ano", "formula": "SUM(registros_idade_ignorada) / SUM(registros)",
            "filtro": "TRUE"},
        "populacao": {
            "descricao": "população residente estimada",
            "fato": "populacao", "formula": "SUM(populacao)", "filtro": "TRUE",
            "semiaditiva_em": "ano"},
        "taxa_por_mil": {
            "descricao": "registros por mil habitantes, nos municípios e anos com as duas medidas",
            "fato": "registros_e_populacao",
            "formula": "1000.0 * SUM(registros) / SUM(populacao)", "filtro": "TRUE"},
        # Métricas derivadas: a métrica base contra ela mesma no ano anterior. A proporção varia
        # em pontos percentuais (p.p.); a contagem, em %.
        "registros_yoy": {"base": "registros", "deslocamento_anos": 1, "comparacao": "%"},
        "registros_30_mais_yoy": {"base": "registros_30_mais", "deslocamento_anos": 1, "comparacao": "%"},
        "participacao_30_mais_yoy": {"base": "participacao_30_mais", "deslocamento_anos": 1,
                                     "comparacao": "p.p."},
        "participacao_menos_20_yoy": {"base": "participacao_menos_20", "deslocamento_anos": 1,
                                      "comparacao": "p.p."},
        "participacao_idade_ignorada_yoy": {"base": "participacao_idade_ignorada", "deslocamento_anos": 1,
                                            "comparacao": "p.p."},
    },
}


def sql_simples(metrica, agrupamento, recorte, nome):
    m = CATALOGO["metricas"][metrica]
    dimensoes = CATALOGO["fatos"][m["fato"]]["dimensoes"]
    assert set(agrupamento) <= set(dimensoes), f"{metrica} não se agrupa por {agrupamento}"
    if "semiaditiva_em" in m:
        assert m["semiaditiva_em"] in agrupamento, (
            f"{metrica} não se soma entre valores de {m['semiaditiva_em']}: agrupe por ele")
    colunas = ", ".join([*agrupamento, f"{m['formula']} AS {nome}"])
    return f"""SELECT {colunas} FROM {m['fato']}
        WHERE ({m['filtro']}) AND ({recorte}) GROUP BY ALL"""


def sql_derivada(metrica, agrupamento, recorte):
    # A variação se pede com o ano no agrupamento, nunca no recorte: com o recorte "ano = 2024",
    # o ano anterior sairia da conta antes da comparação.
    m = CATALOGO["metricas"][metrica]
    assert "ano" in agrupamento, f"{metrica}: agrupe por ano e escolha a linha do ano depois"
    assert not re.search(r"\b(ano|decada)\b", recorte), (
        f"{metrica}: o período vai no agrupamento, e não no recorte; escolha a linha depois")
    outras = [d for d in agrupamento if d != "ano"]
    juncao = " AND ".join([f"ant.ano = atual.ano - {m['deslocamento_anos']}",
                           *[f"ant.{d} = atual.{d}" for d in outras]])
    if m["comparacao"] == "p.p.":
        variacao = "100 * (atual.v - ant.v)"
    else:
        variacao = "100 * (atual.v / ant.v - 1)"
    colunas = ", ".join([f"atual.{d}" for d in agrupamento] + [f"{variacao} AS {metrica}"])
    return f"""WITH b AS ({sql_simples(m['base'], agrupamento, recorte, 'v')})
        SELECT {colunas} FROM b atual LEFT JOIN b ant ON {juncao}"""


def consulta(metricas, agrupamento=(), recorte="TRUE"):
    """As métricas pedidas, agrupadas e recortadas; uma métrica sem agrupamento volta como número."""
    if isinstance(metricas, str):
        metricas = [metricas]
    agrupamento = list(agrupamento)
    partes = []
    for metrica in metricas:
        if "base" in CATALOGO["metricas"][metrica]:
            partes.append(f"({sql_derivada(metrica, agrupamento, recorte)})")
        else:
            partes.append(f"({sql_simples(metrica, agrupamento, recorte, metrica)})")
    juncao = " NATURAL JOIN " if agrupamento else " CROSS JOIN "
    resultado = con.sql("SELECT * FROM " + juncao.join(partes) + " ORDER BY ALL").df()
    if agrupamento or len(metricas) > 1:
        return resultado
    return resultado[metricas[0]].item()


# 3. A conferência antes de entrar no catálogo --------------------------------------------

def na_gold(sql):
    """Um número lido direto dos arquivos da gold, sem as views."""
    return con.sql(sql).fetchone()[0]


def perto(a, b, tolerancia=1e-9):
    return abs(a - b) <= tolerancia * max(1.0, abs(b))


# A contagem se confere contra a fato atômica, lida direto: a agregada tem de dar o mesmo total.
assert consulta("registros") == na_gold(
    "SELECT SUM(nascidos) FROM 'data/gold/fato_registros.parquet'"), "registros não batem com a gold"

# As partes somam o todo: os quatro grupos de idade somam os registros, ano a ano.
por_ano = consulta("registros", ["ano"]).set_index("ano")["registros"]
por_grupo = con.sql("SELECT ano, SUM(nascidos) AS n FROM registros GROUP BY ano").df().set_index("ano")["n"]
assert (por_ano == por_grupo.reindex(por_ano.index)).all(), "a agregada e a atômica diferem em algum ano"

trinta = na_gold("""SELECT SUM(nascidos) FROM 'data/gold/fato_registros.parquet'
                    JOIN 'data/gold/dim_faixa_idade.parquet' USING (faixa_sk)
                    WHERE faixa_sk BETWEEN 5 AND 9""")
assert consulta("registros_30_mais") == trinta, "registros de mães com 30+ não batem com a gold"

# A razão se confere pelas partes: numerador e denominador lidos direto da gold.
conhecida = na_gold("""SELECT SUM(nascidos) FROM 'data/gold/fato_registros.parquet'
                       WHERE faixa_sk <> 10""")
assert perto(consulta("participacao_30_mais"), trinta / conhecida), "participação 30+ não bate"
trinta_e_cinco = na_gold("""SELECT SUM(nascidos) FROM 'data/gold/fato_registros.parquet'
                            WHERE faixa_sk BETWEEN 6 AND 9""")
assert perto(consulta("participacao_35_mais"), trinta_e_cinco / conhecida), "participação 35+ não bate"
assert consulta("registros_35_mais") == trinta_e_cinco, "registros de mães com 35+ não batem com a gold"
menos_20 = na_gold("SELECT SUM(nascidos) FROM 'data/gold/fato_registros.parquet' WHERE faixa_sk IN (1, 2)")
assert perto(consulta("participacao_menos_20"), menos_20 / conhecida), "participação abaixo de 20 não bate"
ignorada = na_gold("SELECT SUM(nascidos) FROM 'data/gold/fato_registros.parquet' WHERE faixa_sk = 10")
assert perto(consulta("participacao_idade_ignorada"), ignorada / (conhecida + ignorada)), (
    "participação da idade ignorada não bate")

# A população só se soma dentro do ano: o total de cada ano confere com a fato, e sem o ano no
# agrupamento a consulta para.
populacao = consulta("populacao", ["ano"]).set_index("ano")["populacao"]
direto = con.sql("""SELECT ano_sk AS ano, SUM(populacao) AS p FROM 'data/gold/fato_populacao.parquet'
                    GROUP BY ano_sk""").df().set_index("ano")["p"]
assert (populacao == direto.reindex(populacao.index)).all(), "população não bate com a gold"
try:
    consulta("populacao")
    raise RuntimeError("a população foi somada entre anos")
except AssertionError:
    pass

# A taxa, pelas partes: registros e população dos mesmos pares, lidos direto das duas fatos.
registros_pares, populacao_pares = con.sql("""
    SELECT SUM(r.registros), SUM(p.populacao)
    FROM 'data/gold/fato_registros_municipio_ano.parquet' r
    JOIN 'data/gold/fato_populacao.parquet' p USING (municipio_sk, ano_sk)""").fetchone()
assert perto(consulta("taxa_por_mil"), 1000 * registros_pares / populacao_pares), "taxa não bate"

# Os terços: três grupos de tamanhos iguais (diferença de no máximo um município).
tamanhos = con.sql("""SELECT terco_crescimento, COUNT(DISTINCT cod_municipio) AS n
                      FROM registros_e_populacao WHERE terco_crescimento <> 'sem os dois triênios'
                      GROUP BY ALL""").df()["n"]
assert len(tamanhos) == 3 and tamanhos.max() - tamanhos.min() <= 1, "os terços de crescimento não fecham"

# A derivada contra a conta feita à mão sobre a base, no último ano.
anos = consulta(["registros", "registros_yoy", "participacao_30_mais", "participacao_30_mais_yoy"],
                ["ano"]).set_index("ano")
ultimo = anos.index.max()
assert perto(anos.at[ultimo, "registros_yoy"],
             100 * (anos.at[ultimo, "registros"] / anos.at[ultimo - 1, "registros"] - 1)), "registros_yoy"
assert perto(anos.at[ultimo, "participacao_30_mais_yoy"],
             100 * (anos.at[ultimo, "participacao_30_mais"] - anos.at[ultimo - 1, "participacao_30_mais"])), (
    "participacao_30_mais_yoy")

if __name__ == "__main__":
    simples = [k for k, m in CATALOGO["metricas"].items() if "base" not in m]
    kpis = [k for k in simples if "kpi" in CATALOGO["metricas"][k]]
    print(f"catálogo conferido contra a gold: {len(CATALOGO['fatos'])} fatos, "
          f"{len(simples)} métricas, {len(CATALOGO['metricas']) - len(simples)} derivadas")
    print(f"KPI: {', '.join(kpis)}")
    print(f"\nvalores de {ultimo} e variação contra {ultimo - 1}:")
    for nome in ("registros", "participacao_30_mais"):
        unidade = CATALOGO["metricas"][f"{nome}_yoy"]["comparacao"]
        print(f"  {nome:24} {anos.at[ultimo, nome]:>12.4f}   {anos.at[ultimo, f'{nome}_yoy']:+.2f} {unidade}")
