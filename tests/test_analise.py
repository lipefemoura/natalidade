"""Regras de veredito e de intervalo da análise, com números feitos à mão."""

import unittest

import numpy as np

from src.analise import intervalo, p_valor, veredito_acima, veredito_sem_diferenca


class VereditoSemDiferenca(unittest.TestCase):
    """A previsão é de que os grupos não diferem mais que o mínimo, para nenhum lado."""

    def test_intervalo_dentro_do_minimo_confirma(self):
        self.assertEqual(veredito_sem_diferenca(-1.0, 2.0, 3.0), "confirmada")

    def test_intervalo_inteiro_acima_do_minimo_nao_confirma(self):
        self.assertEqual(veredito_sem_diferenca(4.0, 8.0, 3.0), "não confirmada")

    def test_intervalo_inteiro_abaixo_do_menos_minimo_nao_confirma(self):
        self.assertEqual(veredito_sem_diferenca(-9.0, -3.5, 3.0), "não confirmada")

    def test_intervalo_que_atravessa_o_minimo_nao_decide(self):
        self.assertEqual(veredito_sem_diferenca(-10.9, 1.9, 3.0), "os dados não decidem")
        self.assertEqual(veredito_sem_diferenca(1.0, 5.0, 3.0), "os dados não decidem")


class VereditoAcima(unittest.TestCase):
    """A previsão é de uma diferença a favor de um lado, maior que o mínimo."""

    def test_intervalo_acima_do_minimo_confirma(self):
        self.assertEqual(veredito_acima(2.3, 3.3, 2.0), "confirmada")

    def test_intervalo_abaixo_do_minimo_nao_confirma(self):
        self.assertEqual(veredito_acima(-1.0, 1.5, 2.0), "não confirmada")

    def test_intervalo_que_atravessa_o_minimo_nao_decide(self):
        self.assertEqual(veredito_acima(1.0, 4.0, 2.0), "os dados não decidem")


class IntervaloEPValor(unittest.TestCase):
    def test_intervalo_corta_as_pontas_de_2_5_por_cento(self):
        inferior, superior = intervalo(list(range(1001)))
        self.assertAlmostEqual(inferior, 25.0)
        self.assertAlmostEqual(superior, 975.0)

    def test_p_valor_conta_os_dois_lados(self):
        embaralhadas = np.array([-5.0, -1.0, 0.0, 1.0, 5.0])
        self.assertAlmostEqual(p_valor(embaralhadas, 4.0), 0.4)
        self.assertAlmostEqual(p_valor(embaralhadas, -4.0), 0.4)


if __name__ == "__main__":
    unittest.main()
