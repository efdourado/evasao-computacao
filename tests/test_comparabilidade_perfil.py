import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import gerar_perfil as perfil  # noqa: E402

VAZIO = pd.DataFrame(columns=["SUFIXO", "ANO_INICIAL", "ANO_FINAL", "STATUS", "MOTIVO"])
CONFIG = pd.DataFrame([{"SUFIXO": "VESTIBULAR", "ANO_INICIAL": "2025", "ANO_FINAL": "", "STATUS": "nao_comparavel",
                        "MOTIVO": "mudou a contagem"}])


def base(**colunas_2025):
    """Dois cursos por ano; 2024 sem nada estranho e 2025 com o que o teste pedir."""
    normal = {"QT_ING": 50, "QT_MAT": 100, "QT_CONC": 10, "QT_ING_VESTIBULAR": 40, "QT_ING_ENEM": 10, "QT_MAT_FEM": 20}
    return pd.DataFrame([{"NU_ANO_CENSO": "2024", **normal}] * 2 + [{"NU_ANO_CENSO": "2025", **normal, **colunas_2025}] * 2)


def test_serie_estavel_nao_gera_nada(capsys):
    assert perfil.gerar_comparabilidade(base(), VAZIO).empty
    assert "ALERTA" not in capsys.readouterr().out


def test_forma_de_ingresso_acima_de_100_gera_alerta(capsys):
    tabela = perfil.gerar_comparabilidade(base(QT_ING_VESTIBULAR=90), VAZIO)
    assert set(tabela.STATUS) == {"alerta"} and set(tabela.NU_ANO_CENSO) == {2025}
    motivos = tabela.groupby("COLUNA")["MOTIVO"].apply(" ".join)
    assert "180,0% de QT_ING, acima de 100%" in motivos["QT_ING_VESTIBULAR"]
    assert "somam 200,0%" in motivos[perfil.SOMA_FORMAS]            # 90 do vestibular + 10 do Enem, sobre 50
    assert "ALERTA: [2025] QT_ING_VESTIBULAR" in capsys.readouterr().out


def test_caso_no_config_aparece_como_ja_documentado(capsys):
    tabela = perfil.gerar_comparabilidade(base(QT_ING_VESTIBULAR=90, QT_ING_ENEM=0), CONFIG)
    texto = capsys.readouterr().out
    assert "ja documentado: [2025] QT_ING_VESTIBULAR" in texto
    assert f"ja documentado: [2025] {perfil.SOMA_FORMAS}" in texto  # a única forma com dado está no config
    vestibular = tabela[tabela.COLUNA == "QT_ING_VESTIBULAR"]
    assert vestibular.values.tolist() == [[2025, "QT_ING_VESTIBULAR", "nao_comparavel", "mudou a contagem"]]
    assert "ALERTA: [2025] QT_ING_ENEM" in texto                    # o que não está no config continua alertando


def test_salto_de_mais_de_10_pontos_gera_alerta():
    tabela = perfil.gerar_comparabilidade(base(QT_MAT_FEM=31), VAZIO)  # de 20% para 31%
    assert tabela[["NU_ANO_CENSO", "COLUNA", "STATUS"]].values.tolist() == [[2025, "QT_MAT_FEM", "alerta"]]
    assert "20,0% em 2024 para 31,0%" in tabela.MOTIVO.iloc[0]
    assert perfil.gerar_comparabilidade(base(QT_MAT_FEM=30), VAZIO).empty  # exatamente 10 p.p. não alerta


def historico(inicio, fim):
    return pd.DataFrame([{"SUFIXO": "FEM", "ANO_INICIAL": inicio, "ANO_FINAL": fim, "STATUS": "historico", "MOTIVO": "antigo"}])


def test_historico_aparece_como_ja_documentado_e_mantem_o_status(capsys):
    tabela = perfil.gerar_comparabilidade(base(QT_MAT_FEM=31), historico("2025", "2025"))
    texto = capsys.readouterr().out
    assert "ja documentado (historico): [2025] QT_MAT_FEM" in texto and "ALERTA" not in texto
    assert tabela.values.tolist() == [[2025, "QT_MAT_FEM", "historico", "antigo"]]


def test_salto_depois_do_ano_final_volta_a_alertar():
    tabela = perfil.gerar_comparabilidade(base(QT_MAT_FEM=31), historico("2024", "2024"))
    assert tabela[["NU_ANO_CENSO", "STATUS"]].values.tolist() == [[2024, "historico"], [2025, "alerta"]]


def test_config_do_projeto_e_valido():
    config = perfil.carregar_nao_comparavel()
    assert (config.ANO_INICIAL.astype(int) <= config.ANO_FINAL.where(config.ANO_FINAL != "", "9999").astype(int)).all()
    assert (config.loc[config.STATUS == "historico", "ANO_FINAL"] != "").all()  # sem fim, calaria alertas novos
