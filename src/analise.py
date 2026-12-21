"""Confere na parte guardada (2021 a 2024) as previsões da exploração, lendo da trusted.

As menores diferenças que mudariam a decisão ficam escritas logo abaixo, antes de qualquer
conta com os anos guardados. Cada comparação depois recebe a diferença, o intervalo de 95%
por bootstrap, o p-valor por permutação e o veredito: confirmada, não confirmada ou os dados
não decidem.
"""

# ============================================================
# MENORES DIFERENÇAS QUE MUDARIAM A DECISÃO
# ============================================================
# Quem usa o resultado: quem planeja o atendimento a gestantes no estado e distribui equipes e
# consultas entre os municípios.

# P1, taxa: a previsão é que a queda da taxa de registros por mil habitantes no terço de
# municípios que mais cresceu fique perto da queda no terço que menos cresceu. A partir de 3
# pontos percentuais de diferença entre as duas quedas, o crescimento da população passaria a
# valer como critério de distribuição. Abaixo disso, não: num município de 500 registros por
# ano, 3 pontos são 15 registros por ano, pouco mais de um por mês, o que não muda quantas
# equipes ou consultas ele precisa.
MINIMO_P1_TAXA = 3.0  # pontos percentuais, para um lado ou para o outro

# P1, registros: a previsão é que a queda dos registros seja menor no terço que mais cresceu.
# Vale a mesma régua da taxa, pelo mesmo motivo: só uma diferença de 3 pontos ou mais muda o
# número de gestantes a atender o bastante para pesar na distribuição.
MINIMO_P1_REGISTROS = 3.0  # pontos percentuais a favor do terço que mais cresceu

# P2, estado: a previsão é que a participação das mães de 30 anos ou mais, entre os registros
# com idade conhecida, suba de 2018-2020 para 2021-2024. Com mais de 100 mil registros por ano
# no estado, 2 pontos são cerca de 2 mil gestantes a mais por ano nessa idade, o bastante para
# rever o acompanhamento planejado. Uma subida menor cabe no que já está planejado.
MINIMO_P2_SUBIDA = 2.0  # pontos percentuais acima de 2018-2020

# P2, municípios: a previsão é que a participação suba em mais da metade dos municípios. Se a
# subida aparece só em metade ou menos, ela é assunto de alguns municípios, e não do estado.
MINIMO_P2_MUNICIPIOS = 50.0  # % dos municípios em que a participação subiu


# ============================================================
# CONFIGURAÇÕES
# ============================================================

from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

TRUSTED = Path("data/trusted/nascimentos.parquet")
TRUSTED_POPULACAO = Path("data/trusted/populacao.parquet")
QUARENTENA = Path("data/quarentena/rejeitados.parquet")
DIR_SAIDA = Path("data/analise")

SEMENTE = 2026  # a mesma semente dá os mesmos intervalos e p-valores a cada execução
RODADAS = 1000

# Os triênios da exploração: o crescimento vai de 2011-2013 a 2018-2020, e a comparação parte
# de 2018-2020. Os anos guardados com população publicada são 2021 e 2024, testados em separado
# porque a estimativa de 2024 foi refeita pelo IBGE depois do Censo de 2022.
TRIENIO_POS_CENSO = (2011, 2012, 2013)
TRIENIO_FINAL = (2018, 2019, 2020)
GUARDADOS_COM_POPULACAO = (2021, 2024)
GUARDADOS = (2021, 2022, 2023, 2024)

TRINTA_OU_MAIS = ("30 a 34 anos", "35 a 39 anos", "40 a 44 anos", "45 a 49 anos", "50 anos ou mais")
LIMITE_BAIXO, LIMITE_ALTO = 0.25, 3  # a regra da quarentena do transform.py


# ============================================================
# INTERVALO, P-VALOR E VEREDITO
# ============================================================

def intervalo(valores: list[float]) -> tuple[float, float]:
    """As 95% do meio das diferenças recalculadas."""
    inferior, superior = np.percentile(valores, [2.5, 97.5])
    return float(inferior), float(superior)


def p_valor(embaralhadas: list[float], observada: float) -> float:
    """Fração dos embaralhamentos com diferença igual ou maior que a observada, sem o sinal."""
    return float(np.mean(np.abs(embaralhadas) >= abs(observada)))


def veredito_sem_diferenca(inferior: float, superior: float, minimo: float) -> str:
    """Para a previsão de que os grupos não diferem: o intervalo tem de caber entre -mínimo e +mínimo."""
    if -minimo < inferior and superior < minimo:
        return "confirmada"
    if inferior >= minimo or superior <= -minimo:
        return "não confirmada"
    return "os dados não decidem"


def veredito_acima(inferior: float, superior: float, minimo: float) -> str:
    """Para a previsão de uma diferença a favor de um lado: o intervalo tem de ficar acima do mínimo."""
    if inferior > minimo:
        return "confirmada"
    if superior <= minimo:
        return "não confirmada"
    return "os dados não decidem"


# ============================================================
# P1: CRESCIMENTO DA POPULAÇÃO E QUEDA DA TAXA
# ============================================================

def municipios_e_anos(con: duckdb.DuckDBPyConnection) -> pd.DataFrame:
    """Uma linha por município e ano com registros e população: numerador e denominador juntos."""
    return con.sql(f"""
        WITH totais AS (
            SELECT cod_municipio, ano, sum(nascidos)::BIGINT AS registros
            FROM '{TRUSTED.as_posix()}' GROUP BY ALL
        )
        SELECT t.cod_municipio, t.ano, t.registros, p.populacao
        FROM totais t JOIN '{TRUSTED_POPULACAO.as_posix()}' p USING (cod_municipio, ano)
        ORDER BY t.cod_municipio, t.ano
    """).df()


def tercos_de_crescimento(painel: pd.DataFrame) -> pd.DataFrame:
    """O terço de crescimento de cada município, de 2011-2013 a 2018-2020, como na exploração.

    Entram os municípios com os seis anos dos dois triênios; o terço sai de pd.qcut.
    """
    trienios = painel[painel["ano"].isin(TRIENIO_POS_CENSO + TRIENIO_FINAL)].assign(
        final=lambda d: d["ano"].isin(TRIENIO_FINAL))
    completos = trienios.groupby("cod_municipio").filter(lambda d: len(d) == 6)
    somas = completos.pivot_table(index="cod_municipio", columns="final",
                                  values=["registros", "populacao"], aggfunc="sum")
    municipios = pd.DataFrame({
        "registros_final": somas[("registros", True)],
        "populacao_final": somas[("populacao", True)],
        "crescimento_pct": 100 * (somas[("populacao", True)] / somas[("populacao", False)] - 1),
    }).reset_index()
    municipios["terco"] = pd.qcut(municipios["crescimento_pct"], 3,
                                  labels=["menos cresceu", "meio", "mais cresceu"]).astype(str)
    return municipios


def quedas(grupo: pd.DataFrame) -> tuple[float, float]:
    """Queda da taxa e queda dos registros de 2018-2020 para o ano guardado, pela razão das somas.

    O triênio soma três anos, então os registros do triênio entram pela média anual.
    """
    taxa_final = grupo["registros_final"].sum() / grupo["populacao_final"].sum()
    taxa_guardado = grupo["registros_guardado"].sum() / grupo["populacao_guardado"].sum()
    queda_taxa = 100 * (1 - taxa_guardado / taxa_final)
    queda_registros = 100 * (1 - grupo["registros_guardado"].sum() / (grupo["registros_final"].sum() / 3))
    return float(queda_taxa), float(queda_registros)


def comparar_tercos(dados: pd.DataFrame, rng: np.random.Generator) -> dict:
    """Diferenças entre o terço que mais cresceu e o que menos cresceu, com intervalo e p-valor.

    O bootstrap sorteia municípios com reposição dentro de cada terço; a permutação embaralha o
    rótulo de terço entre os municípios dos dois terços, mantendo o tamanho de cada um.
    """
    mais = dados[dados["terco"] == "mais cresceu"].reset_index(drop=True)
    menos = dados[dados["terco"] == "menos cresceu"].reset_index(drop=True)

    def diferencas(a: pd.DataFrame, b: pd.DataFrame) -> tuple[float, float]:
        taxa_a, registros_a = quedas(a)
        taxa_b, registros_b = quedas(b)
        # taxa: a queda do terço que mais cresceu menos a do que menos cresceu;
        # registros: quanto o terço que mais cresceu caiu a menos que o outro
        return taxa_a - taxa_b, registros_b - registros_a

    observada = diferencas(mais, menos)
    reamostradas = []
    for _ in range(RODADAS):
        a = mais.iloc[rng.integers(0, len(mais), len(mais))]
        b = menos.iloc[rng.integers(0, len(menos), len(menos))]
        reamostradas.append(diferencas(a, b))
    juntos = pd.concat([mais, menos], ignore_index=True)
    embaralhadas = []
    for _ in range(RODADAS):
        ordem = rng.permutation(len(juntos))
        embaralhadas.append(diferencas(juntos.iloc[ordem[:len(mais)]], juntos.iloc[ordem[len(mais):]]))
    reamostradas, embaralhadas = np.array(reamostradas), np.array(embaralhadas)

    return {
        "municipios_mais": len(mais), "municipios_menos": len(menos),
        "quedas_mais": quedas(mais), "quedas_menos": quedas(menos),
        "taxa": (observada[0], *intervalo(reamostradas[:, 0]), p_valor(embaralhadas[:, 0], observada[0])),
        "registros": (observada[1], *intervalo(reamostradas[:, 1]), p_valor(embaralhadas[:, 1], observada[1])),
    }


def p1(con: duckdb.DuckDBPyConnection, rng: np.random.Generator) -> list[dict]:
    painel = municipios_e_anos(con)
    tercos = tercos_de_crescimento(painel)
    linhas = []
    for ano in GUARDADOS_COM_POPULACAO:
        guardado = painel.loc[painel["ano"] == ano, ["cod_municipio", "registros", "populacao"]].rename(
            columns={"registros": "registros_guardado", "populacao": "populacao_guardado"})
        dados = tercos.merge(guardado, on="cod_municipio", how="inner")
        r = comparar_tercos(dados, rng)
        fora = len(tercos) - len(dados)
        comum = {"ano_guardado": str(ano), "municipios": r["municipios_mais"] + r["municipios_menos"],
                 "municipios_sem_o_ano": fora}
        diferenca, inferior, superior, p = r["taxa"]
        linhas.append({
            "id": f"p1_taxa_{ano}", "pergunta": "P1",
            "comparacao": "queda da taxa: terço que mais cresceu menos o que menos cresceu",
            "minimo": MINIMO_P1_TAXA, "regra": f"entre -{MINIMO_P1_TAXA:g} e +{MINIMO_P1_TAXA:g}",
            "valor_a": r["quedas_mais"][0], "valor_b": r["quedas_menos"][0],
            "diferenca": diferenca, "inferior": inferior, "superior": superior, "p_valor": p,
            "veredito": veredito_sem_diferenca(inferior, superior, MINIMO_P1_TAXA), **comum,
        })
        diferenca, inferior, superior, p = r["registros"]
        linhas.append({
            "id": f"p1_registros_{ano}", "pergunta": "P1",
            "comparacao": "queda dos registros: quanto o terço que mais cresceu caiu a menos",
            "minimo": MINIMO_P1_REGISTROS, "regra": f"acima de +{MINIMO_P1_REGISTROS:g}",
            "valor_a": r["quedas_mais"][1], "valor_b": r["quedas_menos"][1],
            "diferenca": diferenca, "inferior": inferior, "superior": superior, "p_valor": p,
            "veredito": veredito_acima(inferior, superior, MINIMO_P1_REGISTROS), **comum,
        })
    return linhas


# ============================================================
# P2: AS MÃES DE 30 ANOS OU MAIS
# ============================================================

def p2(con: duckdb.DuckDBPyConnection, rng: np.random.Generator) -> list[dict]:
    """Participação das mães de 30 anos ou mais, entre os registros com idade conhecida.

    Cada município entra com os dois períodos, 2018-2020 e 2021-2024. O bootstrap sorteia
    municípios com reposição, cada um com os seus dois períodos; a permutação troca, município a
    município e ao acaso, qual período é o antigo e qual é o novo, o que imita um cenário em que
    o período não faz diferença.
    """
    periodos = con.sql(f"""
        SELECT cod_municipio,
               sum(nascidos) FILTER (WHERE ano IN {TRIENIO_FINAL} AND faixa_idade_mae IN {TRINTA_OU_MAIS}) AS trinta_antes,
               sum(nascidos) FILTER (WHERE ano IN {TRIENIO_FINAL} AND faixa_idade_mae <> 'Ignorada') AS conhecida_antes,
               sum(nascidos) FILTER (WHERE ano IN {GUARDADOS} AND faixa_idade_mae IN {TRINTA_OU_MAIS}) AS trinta_depois,
               sum(nascidos) FILTER (WHERE ano IN {GUARDADOS} AND faixa_idade_mae <> 'Ignorada') AS conhecida_depois
        FROM '{TRUSTED.as_posix()}' GROUP BY cod_municipio ORDER BY cod_municipio
    """).df()
    periodos = periodos[(periodos["conhecida_antes"] > 0) & (periodos["conhecida_depois"] > 0)]
    m = periodos[["trinta_antes", "conhecida_antes", "trinta_depois", "conhecida_depois"]].to_numpy(float)

    def subida(m: np.ndarray) -> float:
        return 100 * (m[:, 2].sum() / m[:, 3].sum() - m[:, 0].sum() / m[:, 1].sum())

    def subiu_em(m: np.ndarray) -> float:
        return 100 * np.mean(m[:, 2] / m[:, 3] > m[:, 0] / m[:, 1])

    observadas = subida(m), subiu_em(m)
    reamostradas, embaralhadas = [], []
    for _ in range(RODADAS):
        a = m[rng.integers(0, len(m), len(m))]
        reamostradas.append((subida(a), subiu_em(a)))
    for _ in range(RODADAS):
        troca = rng.random(len(m)) < 0.5
        b = m.copy()
        b[troca] = m[troca][:, [2, 3, 0, 1]]
        embaralhadas.append((subida(b), subiu_em(b)))
    reamostradas, embaralhadas = np.array(reamostradas), np.array(embaralhadas)

    antes = 100 * m[:, 0].sum() / m[:, 1].sum()
    depois = 100 * m[:, 2].sum() / m[:, 3].sum()
    inferior, superior = intervalo(reamostradas[:, 0])
    linhas = [{
        "id": "p2_estado", "pergunta": "P2",
        "comparacao": "participação das mães de 30+: 2021-2024 menos 2018-2020",
        "ano_guardado": "2021-2024", "minimo": MINIMO_P2_SUBIDA, "regra": f"acima de +{MINIMO_P2_SUBIDA:g}",
        "valor_a": depois, "valor_b": antes,
        "diferenca": observadas[0], "inferior": inferior, "superior": superior,
        "p_valor": p_valor(embaralhadas[:, 0], observadas[0]),
        "veredito": veredito_acima(inferior, superior, MINIMO_P2_SUBIDA),
        "municipios": len(m), "municipios_sem_o_ano": 217 - len(m),
    }]
    inferior, superior = intervalo(reamostradas[:, 1])
    linhas.append({
        "id": "p2_municipios", "pergunta": "P2",
        "comparacao": "% dos municípios em que a participação das mães de 30+ subiu",
        "ano_guardado": "2021-2024", "minimo": MINIMO_P2_MUNICIPIOS, "regra": f"acima de {MINIMO_P2_MUNICIPIOS:g}%",
        "valor_a": observadas[1], "valor_b": MINIMO_P2_MUNICIPIOS,
        "diferenca": observadas[1], "inferior": inferior, "superior": superior,
        # sem efeito do período, a participação sobe em metade dos municípios
        "p_valor": p_valor(embaralhadas[:, 1] - 50, observadas[1] - 50),
        "veredito": veredito_acima(inferior, superior, MINIMO_P2_MUNICIPIOS),
        "municipios": len(m), "municipios_sem_o_ano": 217 - len(m),
    })
    return linhas


# ============================================================
# A QUARENTENA COM A MEDIANA SÓ ATÉ 2020
# ============================================================

def quarentena_ate_2020(con: duckdb.DuckDBPyConnection) -> pd.DataFrame:
    """Refaz a regra da quarentena com a mediana da série inteira e com a mediana só até 2020.

    Os pares de município e ano saem da trusted e da quarentena juntas, que é o conjunto em que
    o transform.py aplicou a regra. Conta quantos pares mudam de lado com a mediana até 2020.
    """
    pares = con.sql(f"""
        SELECT DISTINCT cod_municipio, ano, total_municipio_ano FROM '{TRUSTED.as_posix()}'
        UNION
        SELECT DISTINCT cod_municipio, ano, total_municipio_ano FROM '{QUARENTENA.as_posix()}'
        WHERE motivo = 'participacao_atipica_no_municipio'
        ORDER BY cod_municipio, ano
    """).df()
    pares["participacao"] = pares["total_municipio_ano"] / pares.groupby("ano")["total_municipio_ano"].transform("sum")
    mediana_serie = pares.groupby("cod_municipio")["participacao"].transform("median")
    mediana_ate_2020 = pares["cod_municipio"].map(
        pares[pares["ano"] <= 2020].groupby("cod_municipio")["participacao"].median())

    def atipico(mediana: pd.Series) -> pd.Series:
        razao = pares["participacao"] / mediana
        return (razao < LIMITE_BAIXO) | (razao > LIMITE_ALTO)

    pares["serie_inteira"] = atipico(mediana_serie)
    pares["ate_2020"] = atipico(mediana_ate_2020)
    em_quarentena = con.sql(f"""SELECT count(DISTINCT (cod_municipio, ano)) FROM '{QUARENTENA.as_posix()}'
                                WHERE motivo = 'participacao_atipica_no_municipio'""").fetchone()[0]
    assert pares["serie_inteira"].sum() == em_quarentena, "a regra refeita não bate com a quarentena gravada"

    pares["parte"] = np.where(pares["ano"] <= 2020, "explorada (2003-2020)", "guardada (2021-2024)")
    return pares.groupby("parte").agg(
        pares=("ano", "size"),
        atipicos_serie_inteira=("serie_inteira", "sum"),
        atipicos_ate_2020=("ate_2020", "sum"),
        entram_na_quarentena=("ate_2020", lambda s: int((s & ~pares.loc[s.index, "serie_inteira"]).sum())),
        saem_da_quarentena=("ate_2020", lambda s: int((~s & pares.loc[s.index, "serie_inteira"]).sum())),
    ).reset_index()


# ============================================================
# EXECUÇÃO PRINCIPAL
# ============================================================

def br(valor: float, casas: int = 1) -> str:
    return f"{valor:,.{casas}f}".replace(",", "_").replace(".", ",").replace("_", ".")


def main() -> None:
    for arquivo in (TRUSTED, TRUSTED_POPULACAO, QUARENTENA):
        if not arquivo.exists():
            raise SystemExit(f"{arquivo} não encontrado: rode antes o src/transform.py")

    print("menores diferenças que mudariam a decisão, escritas antes do cálculo:")
    print(f"  P1, queda da taxa         entre -{MINIMO_P1_TAXA:g} e +{MINIMO_P1_TAXA:g} p.p.")
    print(f"  P1, queda dos registros   acima de +{MINIMO_P1_REGISTROS:g} p.p.")
    print(f"  P2, estado                acima de +{MINIMO_P2_SUBIDA:g} p.p.")
    print(f"  P2, municípios            acima de {MINIMO_P2_MUNICIPIOS:g}% dos municípios")

    con = duckdb.connect()
    rng = np.random.default_rng(SEMENTE)
    resultados = pd.DataFrame(p1(con, rng) + p2(con, rng))
    quarentena = quarentena_ate_2020(con)

    DIR_SAIDA.mkdir(parents=True, exist_ok=True)
    resultados.round(6).to_csv(DIR_SAIDA / "resultados.csv", index=False)
    quarentena.to_csv(DIR_SAIDA / "quarentena.csv", index=False)

    print(f"\n{RODADAS} rodadas de bootstrap e de permutação, semente {SEMENTE}\n")
    for r in resultados.itertuples():
        p = "< 0,001" if r.p_valor == 0 else br(r.p_valor, 3)
        print(f"{r.id:20} {r.comparacao}")
        print(f"{'':20} {br(r.diferenca)} (95%: {br(r.inferior)} a {br(r.superior)}), p = {p}, "
              f"regra: {r.regra}, {r.municipios} municípios -> {r.veredito}")
    print("\nquarentena com a mediana da série inteira e com a mediana só até 2020:")
    print(quarentena.to_string(index=False))
    print(f"\ngravado: {DIR_SAIDA / 'resultados.csv'} e {DIR_SAIDA / 'quarentena.csv'}")


if __name__ == "__main__":
    main()
