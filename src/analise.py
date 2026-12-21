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
