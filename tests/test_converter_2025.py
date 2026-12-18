import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import converter_tabelas_agregadas as conv  # noqa: E402

ATRIB = dict(NU_ANO_CENSO="2025", CO_IES="1", TP_ORGANIZACAO_ACADEMICA="1", TP_REDE="2", TP_CATEGORIA_ADMINISTRATIVA="4",
             NO_CINE_ROTULO="Ciência da computação", CO_CINE_ROTULO="0613C01", CO_CINE_AREA_GERAL="06",
             NO_CINE_AREA_GERAL="Computação e TIC", CO_CINE_AREA_ESPECIFICA="061", NO_CINE_AREA_ESPECIFICA="x",
             CO_CINE_AREA_DETALHADA="0613", NO_CINE_AREA_DETALHADA="y", TP_GRAU_ACADEMICO="1", TP_NIVEL_ACADEMICO="1")


def linha(nivel, curso, mod, mun="", uf="", ext="0", ing=0, mat=0, conc=0, desv=0, fem="-"):
    return {**ATRIB, "TP_NIVEL_AGREGACAO": nivel, "CO_CURSO": curso, "NO_CURSO": f"Curso {curso}", "TP_MODALIDADE_ENSINO": mod,
            "NO_REGIAO_LO": "Sul" if mun else "", "CO_UF_LO": "41" if mun else "", "SG_UF_LO": uf, "NO_MUNICIPIO_LO": mun,
            "CO_MUNICIPIO_LO": "4106902" if mun else "", "IN_LO_EXTERIOR": ext,
            "QT_ING": ing, "QT_MAT": mat, "QT_CONC": conc, "QT_SIT_ALUNO_MAT_TRANCADA": 0, "QT_SIT_ALUNO_DESVINCULADO": desv,
            "QT_SIT_ALUNO_TRANSFERIDO": 0, "QT_SIT_ALUNO_FALECIDO": 0, "QT_SIT_ALUNO_CURSANDO": 0, "QT_SIT_ALUNO_FORMADO": 0,
            "QT_MAT_FEM": fem, "QT_MAT_PCD": 1 if nivel == "2" else "-", "QT_MAT_DIURNO": 2 if nivel == "2" else "-",
            "QT_MAT_INTEGRAL": 3 if nivel == "2" else "-"}


def test_converte_niveis_e_fecha_totais(tmp_path):
    pasta = tmp_path / "2025" / "dados"
    pasta.mkdir(parents=True)
    aluno = pd.DataFrame([
        linha("1", "", "", ing=30, mat=90, conc=9),                      # nível IES: ignorado
        linha("2", "10", "1", ing=10, mat=40, conc=4, desv=5, fem=12),   # presencial
        linha("3", "10", "1", "Curitiba", "PR", ing=10, mat=40, conc=4, desv=5),
        linha("2", "20", "2", ing=20, mat=1050, conc=5, desv=7, fem="1.020"),   # EaD com dois polos e um no exterior
        linha("3", "20", "2", "Curitiba", "PR", ing=15, mat=1030, conc=3, desv=4),
        linha("3", "20", "2", "Curitiba", "PR", ing=3, mat=15, conc=2, desv=3),
        linha("3", "20", "2", "", "", ext="1", ing=2, mat=5, conc=0, desv=0),
    ])
    aluno.to_csv(pasta / "ces2025_microdados_tabela_aluno.csv", sep=";", index=False, encoding="utf-8-sig")
    pd.DataFrame([{"CO_IES": "1", "NO_IES": "Universidade Ç", "SG_IES": "U", "CO_CURSO": "10", "TP_ATRIBUTO_CURSO": "0",
                   "QT_VAGA_TOTAL": 50, "QT_INSCRITO_TOTAL": 80},
                  {"CO_IES": "1", "NO_IES": "Universidade Ç", "SG_IES": "U", "CO_CURSO": "20", "TP_ATRIBUTO_CURSO": "0",
                   "QT_VAGA_TOTAL": 900, "QT_INSCRITO_TOTAL": 300}]).to_csv(
        pasta / "ces2025_microdados_tabela_curso.csv", sep=";", index=False, encoding="utf-8-sig")

    assert conv.converter("2025", raw=tmp_path)
    out = pd.read_csv(pasta / "MICRODADOS_CADASTRO_CURSOS_2025.CSV", sep=";", encoding="latin1", dtype=str)
    num = lambda c: pd.to_numeric(out[c]).fillna(0)
    assert num("QT_MAT").sum() == 1090 and num("QT_ING").sum() == 30 and num("QT_SIT_DESVINCULADO").sum() == 12
    assert num("QT_VG_TOTAL").sum() == 950
    dims = out.groupby("CO_CURSO")["TP_DIMENSAO"].apply(lambda s: sorted(s)).to_dict()
    assert dims == {"10": ["1"], "20": ["2", "3", "4"]}           # polos do mesmo município viram uma linha
    ead_nacional = out[(out.CO_CURSO == "20") & (out.TP_DIMENSAO == "3")].iloc[0]
    assert float(ead_nacional.QT_MAT) == 0 and float(ead_nacional.QT_VG_TOTAL) == 900
    assert float(ead_nacional.QT_MAT_FEM) == 1020                 # perfil vem do nível 2; "1.020" = mil e vinte
    pres = out[out.CO_CURSO == "10"].iloc[0]
    assert float(pres.QT_MAT_DEFICIENTE) == 1                     # _PCD -> _DEFICIENTE
    assert float(pres.QT_MAT_DIURNO) == 5                         # diurno volta a incluir o integral
    ies = pd.read_csv(pasta / "MICRODADOS_CADASTRO_IES_2025.CSV", sep=";", encoding="latin1", dtype=str)
    assert ies.NO_IES.iloc[0] == "Universidade Ç"


def test_financiamento_da_ies_volta_ao_nome_antigo_e_sai_de_outros():
    for e in ["ING", "MAT", "CONC"]:
        n2 = pd.DataFrame([{
            "CO_CURSO": "10", f"QT_{e}_FINANC_REEMB": "116", f"QT_{e}_FIES": "1", f"QT_{e}_FIN_REEMB_ESTADUAL": "2",
            f"QT_{e}_FIN_REEMB_MUNICIPAL": "3", f"QT_{e}_FIN_REEMB_ENT_EXTERNA": "10", f"QT_{e}_FIN_REEMB_PROG_IES": "100",
            f"QT_{e}_FINANC_NREEMB": "1.037", f"QT_{e}_PROUNII": "4", f"QT_{e}_PROUNIP": "3", f"QT_{e}_FIN_NAOREEMB_ESTADUAL": "5",
            f"QT_{e}_FIN_NAOREEMB_MUNICIPAL": "-", f"QT_{e}_FIN_NAOREEMB_ENT_EXTERNA": "25", f"QT_{e}_FIN_NAOREEMB_PROG_IES": "1.000"}])
        p = conv.perfil_layout_antigo(n2).iloc[0]
        assert p[f"QT_{e}_RPFIES"] == 100 and p[f"QT_{e}_NRPFIES"] == 1000
        assert p[f"QT_{e}_FINANC_REEMB_OUTROS"] == 15 and p[f"QT_{e}_FINANC_NREEMB_OUTROS"] == 30
        assert not [c for c in p.index if c.endswith("_PROG_IES")]
        # as partes fecham com o total, como no layout antigo
        assert p[f"QT_{e}_FINANC_REEMB"] == sum(p[f"QT_{e}_{s}"] for s in ["FIES", "RPFIES", "FINANC_REEMB_OUTROS"])
        assert p[f"QT_{e}_FINANC_NREEMB"] == sum(p[f"QT_{e}_{s}"] for s in ["PROUNII", "PROUNIP", "NRPFIES", "FINANC_NREEMB_OUTROS"])
