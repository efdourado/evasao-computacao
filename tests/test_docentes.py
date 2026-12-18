import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import gerar_docentes as doc  # noqa: E402


def linha(nivel, curso, total, titulacao, regime, fem="-"):
    return {"TP_NIVEL_AGREGACAO": nivel, "CO_IES": "1", "CO_CURSO": curso, "QT_DOC_TOTAL": total, "QT_DOC_EX_FEMI": fem,
            **dict(zip(doc.TITULACAO, titulacao)), **dict(zip(doc.REGIME, regime))}


@pytest.fixture
def rodar(tmp_path, monkeypatch):
    """Roda o script com uma tabela pequena e devolve a pasta de saída."""
    def _rodar(linhas):
        pasta = tmp_path / "raw" / "2025" / "dados"
        pasta.mkdir(parents=True)
        pd.DataFrame(linhas).to_csv(pasta / "ces2025_microdados_tabela_docente.csv", sep=";", index=False, encoding="utf-8-sig")
        oficial = tmp_path / "oficial.csv"
        pd.DataFrame({"NU_ANO_CENSO": ["2024", "2025", "2025", "2025"], "CO_IES": "1", "CO_CURSO": ["10", "10", "20", "30"]}).to_csv(
            oficial, sep=";", index=False, encoding="utf-8-sig")
        monkeypatch.setattr(doc, "RAW", tmp_path / "raw")
        monkeypatch.setattr(doc, "OFICIAL", oficial)
        monkeypatch.setattr(doc, "SAIDA", tmp_path / "docentes")
        monkeypatch.setattr(doc, "anos_todos", lambda: ["2024", "2025"])
        return doc.main()
    return _rodar


def test_titulacao_e_regime_somam_o_total_de_cada_curso(tmp_path, rodar):
    rodar([
        linha("1", "", 25, [0, 0, 5, 10, 10], [10, 10, 5, 0]),               # nível IES: ignorado
        linha("2", "10", 10, [0, 1, 2, 3, 4], [5, 3, 2, 0]),
        linha("2", "20", "1.020", [0, 0, 20, 500, 500], [1000, 10, 10, 0], fem=500),
        linha("2", "99", 8, [0, 0, 0, 4, 4], [8, 0, 0, 0]),                   # fora da planilha oficial
    ])
    d = pd.read_csv(tmp_path / "docentes" / "docentes_curso.csv", sep=";", encoding="utf-8-sig")
    assert d.CH_CURSO_ANO.tolist() == ["2025|1|10", "2025|1|20"]
    assert d.QT_DOC_TOTAL.tolist() == [10, 1020]                              # "1.020" = mil e vinte
    assert (d[doc.TITULACAO].sum(axis=1) == d.QT_DOC_TOTAL).all()
    assert (d[doc.REGIME].sum(axis=1) == d.QT_DOC_TOTAL).all()
    assert pd.isna(d.QT_DOC_EX_FEMI[0])                                       # traço vira vazio, não zero
    conf = pd.read_csv(tmp_path / "docentes" / "conferencia.csv", sep=";", encoding="utf-8-sig").iloc[0]
    assert (conf.CURSOS_OFICIAL, conf.CURSOS_COM_DOCENTES, conf.QT_DOC_TOTAL) == (3, 2, 1030)


@pytest.mark.parametrize("titulacao, regime, nome", [
    ([0, 1, 2, 3, 3], [5, 3, 2, 0], "titulação"),
    ([0, 1, 2, 3, 4], [5, 3, 1, 0], "regime"),
])
def test_para_sem_gravar_quando_nao_soma(tmp_path, rodar, titulacao, regime, nome):
    with pytest.raises(SystemExit, match=f"{nome} não soma"):
        rodar([linha("2", "10", 10, titulacao, regime)])
    assert not (tmp_path / "docentes").exists()
