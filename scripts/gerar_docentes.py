"""Gera a base de docentes por curso de Computação (a partir de 2025).

Desde a edição de 2025 o INEP publica a tabela de docentes por curso
(ces<ano>_microdados_tabela_docente.csv, TP_NIVEL_AGREGACAO = 2). Antes disso os docentes só
eram publicados por instituição, sem ligação com o curso, então a série começa em 2025.

Cuidados que vêm da própria tabela:
- No nível de curso, o mesmo professor conta em cada curso em que dá aula. A soma dos cursos
  conta vínculos de professores a cursos, não pessoas.
- O INEP troca por traço as contagens de até 3 docentes em algumas aberturas (sexo, idade,
  cor/raça, nacionalidade, deficiência). Titulação e regime de trabalho vêm completos e somam
  o total de cada curso; essas são as aberturas usadas no relatório.

O script para, sem gravar nada, se titulação ou regime não somarem o total de algum curso.
Só entram cursos-ano que estão na planilha oficial (mesmo recorte do pipeline).

Saídas em data/processed/docentes/:
  docentes_curso.csv   uma linha por curso-ano (CH_CURSO_ANO) com as colunas QT_DOC_*
  conferencia.csv      por ano: cursos na planilha oficial, cursos com docentes e totais

Uso:  python scripts/gerar_docentes.py
"""
from pathlib import Path
import sys

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from anos import anos_todos  # noqa: E402
from converter_tabelas_agregadas import numero  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
OFICIAL = ROOT / "data" / "processed" / "oficial" / "planilha_oficial_computacao.csv"
SAIDA = ROOT / "data" / "processed" / "docentes"
CHAVE = ["NU_ANO_CENSO", "CO_IES", "CO_CURSO"]
# aberturas que vêm sem supressão e somam o total do curso
TITULACAO = ["QT_DOC_EX_SEM_GRAD", "QT_DOC_EX_GRAD", "QT_DOC_EX_ESP", "QT_DOC_EX_MEST", "QT_DOC_EX_DOUT"]
REGIME = ["QT_DOC_EX_INT", "QT_DOC_EX_PARC", "QT_DOC_EX_HOR", "QT_DOC_EX_NA"]


def achar(ano):
    pasta = RAW / str(ano)
    if not pasta.exists():
        return None
    alvo = f"ces{ano}_microdados_tabela_docente.csv"
    for c in sorted(pasta.rglob("*")):
        if c.is_file() and c.name.lower() == alvo:
            return c
    return None


def limpar(serie):
    return serie.fillna("").astype(str).str.replace('"', "", regex=False).str.strip().str.replace(r"\.0$", "", regex=True)


def ler_ano(ano, chaves):
    arquivo = achar(ano)
    if arquivo is None:
        return None
    d = pd.read_csv(arquivo, sep=";", encoding="utf-8-sig", dtype=str, keep_default_na=False)
    d = d[d["TP_NIVEL_AGREGACAO"].str.strip() == "2"].copy()
    for c in ["CO_IES", "CO_CURSO"]:
        d[c] = limpar(d[c])
    d["CH_CURSO_ANO"] = str(ano) + "|" + d["CO_IES"] + "|" + d["CO_CURSO"]
    d = d[d["CH_CURSO_ANO"].isin(chaves)]
    qt = [c for c in d.columns if c.startswith("QT_DOC")]
    base = pd.concat([d[["CH_CURSO_ANO"]], d[qt].apply(numero)], axis=1)
    base.insert(1, "NU_ANO_CENSO", str(ano))
    for nome, partes in [("titulação", TITULACAO), ("regime", REGIME)]:
        fecha = (base[partes].sum(axis=1) - base["QT_DOC_TOTAL"]).abs() < 0.5  # total vazio também não fecha
        if not fecha.all():
            raise SystemExit(f"[{ano}] {nome} não soma o total de docentes em {(~fecha).sum()} cursos; nada foi gravado")
    print(f"[{ano}] {arquivo.name}: {len(base)} cursos com docentes")
    return base


def main():
    oficial = pd.read_csv(OFICIAL, sep=";", dtype=str, encoding="utf-8-sig", usecols=CHAVE)
    for c in CHAVE:
        oficial[c] = limpar(oficial[c])
    oficial["CH_CURSO_ANO"] = oficial[CHAVE].agg("|".join, axis=1)

    partes, conferencia = [], []
    for ano in anos_todos():
        grupo = oficial[oficial["NU_ANO_CENSO"] == ano]
        base = ler_ano(ano, set(grupo["CH_CURSO_ANO"]))
        if base is None:
            continue
        partes.append(base)
        conferencia.append({"NU_ANO_CENSO": ano, "CURSOS_OFICIAL": len(grupo), "CURSOS_COM_DOCENTES": len(base),
                            "QT_DOC_TOTAL": base["QT_DOC_TOTAL"].sum(),
                            "QT_DOC_DOUTORADO": base["QT_DOC_EX_DOUT"].sum(),
                            "QT_DOC_TEMPO_INTEGRAL": base["QT_DOC_EX_INT"].sum()})
    if not partes:
        print("Nenhum ano com tabela de docentes por curso (o INEP publica a partir de 2025).")
        return 0
    SAIDA.mkdir(parents=True, exist_ok=True)
    pd.concat(partes, ignore_index=True).to_csv(SAIDA / "docentes_curso.csv", sep=";", index=False, encoding="utf-8-sig")
    conf = pd.DataFrame(conferencia)
    conf.to_csv(SAIDA / "conferencia.csv", sep=";", index=False, encoding="utf-8-sig")
    print(conf.to_string(index=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
