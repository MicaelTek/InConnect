import json
import tempfile
import unittest
from pathlib import Path

import pandas as pd

import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from inconnect import core as bot_linkedin


class TestBotLinkedIn(unittest.TestCase):
    def test_limpar_url_variacoes(self):
        self.assertEqual(
            bot_linkedin.limpar_url("https://www.linkedin.com/in/joao-silva/?utm_source=share"),
            "https://www.linkedin.com/in/joao-silva/",
        )
        self.assertEqual(
            bot_linkedin.limpar_url("www.linkedin.com/in/maria-santos"),
            "https://www.linkedin.com/in/maria-santos/",
        )
        self.assertEqual(
            bot_linkedin.limpar_url("br.linkedin.com/in/joão_pereira/"),
            "https://www.linkedin.com/in/joão_pereira/",
        )
        self.assertIsNone(bot_linkedin.limpar_url("Alair Brito | LinkedIn"))
        self.assertIsNone(bot_linkedin.limpar_url(""))
        self.assertIsNone(bot_linkedin.limpar_url(None))

    def test_converter_url_sheets_para_csv(self):
        url_com_gid = (
            "https://docs.google.com/spreadsheets/d/"
            "1D_ApkEssz8eW5UveOYNxzgwMeMB6RdKWS5hbqkOIA_8/edit?gid=0#gid=0"
        )
        self.assertEqual(
            bot_linkedin.converter_url_sheets_para_csv(url_com_gid),
            "https://docs.google.com/spreadsheets/d/1D_ApkEssz8eW5UveOYNxzgwMeMB6RdKWS5hbqkOIA_8/export?format=csv&gid=0",
        )

        url_sem_gid = (
            "https://docs.google.com/spreadsheets/d/"
            "1D_ApkEssz8eW5UveOYNxzgwMeMB6RdKWS5hbqkOIA_8/edit"
        )
        self.assertEqual(
            bot_linkedin.converter_url_sheets_para_csv(url_sem_gid),
            "https://docs.google.com/spreadsheets/d/1D_ApkEssz8eW5UveOYNxzgwMeMB6RdKWS5hbqkOIA_8/export?format=csv&gid=0",
        )

    def test_extrair_primeiro_nome_e_montar_mensagem(self):
        self.assertEqual(bot_linkedin.extrair_primeiro_nome("  🚀 maria clara  "), "Maria")
        self.assertEqual(bot_linkedin.extrair_primeiro_nome(""), "")

        msg_com_nome = bot_linkedin.montar_mensagem("carlos eduardo")
        self.assertIn("Fala, Carlos!", msg_com_nome)
        self.assertLessEqual(len(msg_com_nome), 300)

        msg_sem_nome = bot_linkedin.montar_mensagem("")
        self.assertTrue(msg_sem_nome.startswith("Olá!"))
        self.assertNotIn("{primeiro_nome}", msg_sem_nome)

        template_longo = "Olá, {primeiro_nome}! " + ("x" * 400)
        self.assertEqual(len(bot_linkedin.montar_mensagem("Ana", template_longo)), 300)

    def test_detectar_colunas_e_carregar_planilha_ponto_virgula(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            csv_file = Path(tmpdir) / "turma.csv"
            csv_file.write_text(
                "Nome Completo;Perfil LinkedIn\n"
                "Ana Paula;www.linkedin.com/in/ana-paula\n"
                "Alair Brito;Alair Brito | LinkedIn\n",
                encoding="utf-8",
            )
            df = bot_linkedin.carregar_planilha(csv_file)
            col_nome, col_link = bot_linkedin.detectar_colunas(df)
            self.assertEqual(col_nome, "Nome Completo")
            self.assertEqual(col_link, "Perfil LinkedIn")

    def test_estado_novo_e_migracao_legada(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            state_file = Path(tmpdir) / "enviados.json"
            state_file.write_text(
                json.dumps(["https://www.linkedin.com/in/Joao-Silva/"]),
                encoding="utf-8",
            )
            migrado = bot_linkedin.carregar_estado(state_file)
            self.assertIn("https://www.linkedin.com/in/joao-silva/", migrado)
            self.assertEqual(
                migrado["https://www.linkedin.com/in/joao-silva/"]["status"],
                bot_linkedin.STATUS_SENT_WITH_NOTE,
            )

            bot_linkedin.registrar_resultado(
                migrado,
                state_file,
                "https://www.linkedin.com/in/Maria-Luz/",
                "Maria Luz",
                bot_linkedin.STATUS_SENT_WITHOUT_NOTE,
                "Fallback",
            )
            recarregado = bot_linkedin.carregar_estado(state_file)
            self.assertEqual(
                recarregado["https://www.linkedin.com/in/maria-luz/"]["status"],
                bot_linkedin.STATUS_SENT_WITHOUT_NOTE,
            )

    def test_resolver_executavel_navegador_explicito(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            fake_brave = Path(tmpdir) / "brave.exe"
            fake_brave.write_text("", encoding="utf-8")

            self.assertEqual(
                bot_linkedin.resolver_executavel_navegador(str(fake_brave)),
                str(fake_brave),
            )

            ausente = Path(tmpdir) / "nao_existe.exe"
            with self.assertRaises(FileNotFoundError):
                bot_linkedin.resolver_executavel_navegador(str(ausente))


if __name__ == "__main__":
    unittest.main()
