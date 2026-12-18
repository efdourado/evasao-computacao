"""Converte o layout novo do INEP (a partir de 2025) para o layout do cadastro de cursos.

A partir da edição de 2025 o INEP deixou de publicar MICRODADOS_CADASTRO_CURSOS e passou a
publicar tabelas separadas (ces<ano>_microdados_tabela_aluno.csv, _curso.csv, _ies.csv...).
A tabela de alunos vem em três níveis de agregação (TP_NIVEL_AGREGACAO):
1 = instituição, 2 = curso, 3 = local de oferta. Os três somam o mesmo total, então somar
a tabela inteira contaria cada aluno três vezes.

Este script monta, a partir dessas tabelas, um MICRODADOS_CADASTRO_CURSOS_<ano>.CSV com as
mesmas linhas e colunas que o pipeline já lê, para que nada mais precise mudar:

- Linhas por município (nível 3): ingressantes, matrículas, concluintes e situação dos alunos.
  Presencial vira TP_DIMENSAO 1; EaD e semipresencial viram 2 (polos no Brasil) ou 4 (exterior).
- Uma linha por curso EaD/semipresencial com TP_DIMENSAO 3, como no layout antigo, levando
  vagas e inscritos (que o INEP só informa por curso). No presencial, vagas e inscritos vão na
  própria linha do curso.
- As aberturas do perfil (sexo, cor, idade, cotas...) vêm do nível 2, porque o nível 3 esconde
  com traço os valores de até 3 alunos. Elas vão na mesma linha que leva vagas e inscritos.

Também gera MICRODADOS_CADASTRO_IES_<ano>.CSV (código, nome e sigla da instituição).

Uso:
    python scripts/converter_tabelas_agregadas.py 2025
O script não sobrescreve arquivos existentes sem --forcar.
"""
import argparse
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
BLOCO = 100_000

CHAVE = ["CO_CURSO"]
CURSO_ATRIB = [
    "NU_ANO_CENSO", "CO_IES", "TP_ORGANIZACAO_ACADEMICA", "TP_REDE", "TP_CATEGORIA_ADMINISTRATIVA",
    "NO_CURSO", "CO_CURSO", "NO_CINE_ROTULO", "CO_CINE_ROTULO", "CO_CINE_AREA_GERAL", "NO_CINE_AREA_GERAL",
    "CO_CINE_AREA_ESPECIFICA", "NO_CINE_AREA_ESPECIFICA", "CO_CINE_AREA_DETALHADA", "NO_CINE_AREA_DETALHADA",
    "TP_GRAU_ACADEMICO", "TP_MODALIDADE_ENSINO", "TP_NIVEL_ACADEMICO",
]
LOCAL = ["NO_REGIAO_LO", "CO_UF_LO", "SG_UF_LO", "NO_MUNICIPIO_LO", "CO_MUNICIPIO_LO", "IN_LO_EXTERIOR"]
LOCAL_ANTIGO = {"NO_REGIAO_LO": "NO_REGIAO", "CO_UF_LO": "CO_UF", "SG_UF_LO": "SG_UF",
                "NO_MUNICIPIO_LO": "NO_MUNICIPIO", "CO_MUNICIPIO_LO": "CO_MUNICIPIO"}
# métricas que existem por município (nível 3, sem supressão) -> nome no layout antigo
METRICAS_LOCAIS = {
    "QT_ING": "QT_ING", "QT_MAT": "QT_MAT", "QT_CONC": "QT_CONC",
    "QT_SIT_ALUNO_MAT_TRANCADA": "QT_SIT_TRANCADA", "QT_SIT_ALUNO_DESVINCULADO": "QT_SIT_DESVINCULADO",
    "QT_SIT_ALUNO_TRANSFERIDO": "QT_SIT_TRANSFERIDO", "QT_SIT_ALUNO_FALECIDO": "QT_SIT_FALECIDO",
    "QT_SIT_ALUNO_CURSANDO": "QT_SIT_CURSANDO", "QT_SIT_ALUNO_FORMADO": "QT_SIT_FORMADO",
}
# vagas e inscritos da tabela de curso -> nome no layout antigo
CURSO_METRICAS = {"QT_VAGA_TOTAL": "QT_VG_TOTAL", "QT_INSCRITO_TOTAL": "QT_INSCRITO_TOTAL",
                  "QT_VAGA_NOVA": "QT_VG_NOVA", "QT_VAGA_REMANESC": "QT_VG_REMANESC",
                  "QT_VAGA_PROG_ESPECIAL": "QT_VG_PROG_ESPECIAL"}
# origens que o layout antigo juntava em FINANC_REEMB_OUTROS e FINANC_NREEMB_OUTROS
FINANC_OUTROS = ["ESTADUAL", "MUNICIPAL", "ENT_EXTERNA"]


def achar(pasta, sufixo):
    for c in sorted(pasta.rglob("*")):
        if c.is_file() and c.name.lower().endswith(sufixo):
            return c
    return None


def numero(serie):
    """Contagem do INEP para número. Traço (suprimido) e ponto sozinho (não aplicável) viram vazio.
    Nas colunas de perfil de 2025 o INEP grava milhares com ponto ("1.646" = 1646)."""
    s = serie.astype(str).str.strip().replace({"-": None, ".": None, "": None, "nan": None})
    milhar = s.str.fullmatch(r"\d{1,3}(\.\d{3})+", na=False)
    s = s.mask(milhar, s.str.replace(".", "", regex=False))
    return pd.to_numeric(s, errors="coerce")


def perfil_layout_antigo(n2):
    """Ajusta os nomes do perfil de 2025 aos do cadastro de cursos (2009-2024)."""
    qt = [c for c in n2.columns if c.startswith("QT_") and c not in METRICAS_LOCAIS]
    p = n2[["CO_CURSO"] + qt].copy()
    for c in qt:
        p[c] = numero(p[c])
    ren = {}
    for c in qt:
        if c.endswith("_PCD"):
            ren[c] = c[:-4] + "_DEFICIENTE"
        elif c.endswith("_RVOUTRA"):
            ren[c] = c[:-8] + "_RVOUTROS"
        elif c.endswith("_FIN_REEMB_PROG_IES"):  # nomes antigos conforme o dicionário de 2025
            ren[c] = c.replace("_FIN_REEMB_PROG_IES", "_RPFIES")
        elif c.endswith("_FIN_NAOREEMB_PROG_IES"):
            ren[c] = c.replace("_FIN_NAOREEMB_PROG_IES", "_NRPFIES")
    p = p.rename(columns=ren).copy()
    for e in ["ING", "MAT", "CONC"]:
        # até 2024 o diurno incluía o integral; em 2025 o INEP separou os dois
        d, i = f"QT_{e}_DIURNO", f"QT_{e}_INTEGRAL"
        if d in p and i in p:
            p[d] = p[d].add(p[i], fill_value=0).where(p[d].notna() | p[i].notna())
        # "outros" não inclui o programa da própria IES, que tem coluna própria (RPFIES e NRPFIES)
        reemb = [c for c in (f"QT_{e}_FIN_REEMB_{o}" for o in FINANC_OUTROS) if c in p]
        nreemb = [c for c in (f"QT_{e}_FIN_NAOREEMB_{o}" for o in FINANC_OUTROS) if c in p]
        novas = {}
        if reemb:
            novas[f"QT_{e}_FINANC_REEMB_OUTROS"] = p[reemb].sum(axis=1, min_count=1)
        if nreemb:
            novas[f"QT_{e}_FINANC_NREEMB_OUTROS"] = p[nreemb].sum(axis=1, min_count=1)
        p = pd.concat([p, pd.DataFrame(novas, index=p.index)], axis=1)
    return p


def converter(ano, raw=RAW, forcar=False):
    ano = str(ano)
    pasta = Path(raw) / ano
    arq_aluno = achar(pasta, f"ces{ano}_microdados_tabela_aluno.csv")
    arq_curso = achar(pasta, f"ces{ano}_microdados_tabela_curso.csv")
    if arq_aluno is None or arq_curso is None:
        print(f"[{ano}] tabelas de aluno/curso do layout novo não encontradas em {pasta}")
        return False
    destino = pasta / "dados"
    saida_cursos = destino / f"MICRODADOS_CADASTRO_CURSOS_{ano}.CSV"
    saida_ies = destino / f"MICRODADOS_CADASTRO_IES_{ano}.CSV"
    if saida_cursos.exists() and not forcar:
        print(f"[{ano}] {saida_cursos.name} já existe; use --forcar para refazer")
        return True

    print(f"[{ano}] lendo {arq_aluno.name}", flush=True)
    n2_partes, n3_partes = [], []
    usar3 = set(CURSO_ATRIB + LOCAL + list(METRICAS_LOCAIS) + ["TP_NIVEL_AGREGACAO"])
    for b in pd.read_csv(arq_aluno, sep=";", encoding="utf-8-sig", dtype=str, chunksize=BLOCO, keep_default_na=False):
        nivel = b["TP_NIVEL_AGREGACAO"].str.strip()
        n2_partes.append(b[nivel == "2"])
        n3_partes.append(b.loc[nivel == "3", [c for c in b.columns if c in usar3]])
    n2 = pd.concat(n2_partes, ignore_index=True)
    n3 = pd.concat(n3_partes, ignore_index=True)
    assert not n2["CO_CURSO"].duplicated().any(), "nível 2 com curso repetido"

    curso = pd.read_csv(arq_curso, sep=";", encoding="utf-8-sig", dtype=str, keep_default_na=False,
                        usecols=lambda c: c in ["CO_IES", "NO_IES", "SG_IES", "CO_CURSO", "TP_ATRIBUTO_CURSO"] + list(CURSO_METRICAS))
    for c in CURSO_METRICAS:
        if c in curso:
            curso[c] = numero(curso[c])
    curso = curso.rename(columns=CURSO_METRICAS)
    assert not curso["CO_CURSO"].duplicated().any(), "tabela de curso com curso repetido"

    atrib = n2[CURSO_ATRIB].merge(curso[["CO_CURSO", "TP_ATRIBUTO_CURSO"]], on="CO_CURSO", how="left") \
                           .rename(columns={"TP_ATRIBUTO_CURSO": "TP_ATRIBUTO_INGRESSO"})
    perfil = perfil_layout_antigo(n2)
    portador = perfil.merge(curso[["CO_CURSO"] + [v for v in CURSO_METRICAS.values() if v in curso]], on="CO_CURSO", how="left")

    # linhas por município
    for c in METRICAS_LOCAIS:
        n3[c] = numero(n3[c])
    n3 = n3.rename(columns={**METRICAS_LOCAIS, **LOCAL_ANTIGO})
    met = list(METRICAS_LOCAIS.values())
    mun = n3.groupby(["CO_CURSO", "NO_REGIAO", "CO_UF", "SG_UF", "NO_MUNICIPIO", "CO_MUNICIPIO", "IN_LO_EXTERIOR"],
                     dropna=False, as_index=False)[met].sum(min_count=1)
    mun = mun.merge(atrib[["CO_CURSO", "TP_MODALIDADE_ENSINO"]], on="CO_CURSO", how="left")
    presencial = mun["TP_MODALIDADE_ENSINO"].eq("1")
    mun["TP_DIMENSAO"] = "2"
    mun.loc[mun["IN_LO_EXTERIOR"].eq("1"), "TP_DIMENSAO"] = "4"
    mun.loc[presencial, "TP_DIMENSAO"] = "1"
    for c in ["NO_REGIAO", "CO_UF", "SG_UF", "NO_MUNICIPIO", "CO_MUNICIPIO"]:
        mun.loc[mun["TP_DIMENSAO"].eq("4"), c] = ""
    mun = mun.drop(columns=["IN_LO_EXTERIOR", "TP_MODALIDADE_ENSINO"])

    # resíduo: o que o nível 2 tem e o nível 3 não (esperado zero)
    tot2 = n2[["CO_CURSO"] + list(METRICAS_LOCAIS)].copy()
    for c in METRICAS_LOCAIS:
        tot2[c] = numero(tot2[c])
    tot2 = tot2.rename(columns=METRICAS_LOCAIS).set_index("CO_CURSO")[met]
    tot3 = mun.groupby("CO_CURSO")[met].sum(min_count=1).reindex(tot2.index)
    residuo = tot2.fillna(0) - tot3.fillna(0)

    # linha que leva vagas, inscritos e perfil: a do curso presencial; nos demais, uma linha nível Brasil (TP_DIMENSAO 3)
    mod = atrib.set_index("CO_CURSO")["TP_MODALIDADE_ENSINO"]
    pres_ids = set(mod[mod.eq("1")].index)
    tem_mun = set(mun["CO_CURSO"])
    mun["_portador"] = False
    primeira = mun[mun["CO_CURSO"].isin(pres_ids)].drop_duplicates("CO_CURSO").index
    mun.loc[primeira, "_portador"] = True
    sem_linha = [c for c in tot2.index if c in pres_ids and c not in tem_mun]
    nacionais = pd.DataFrame({"CO_CURSO": [c for c in tot2.index if c not in pres_ids] + sem_linha})
    nacionais["TP_DIMENSAO"] = ["3"] * (len(nacionais) - len(sem_linha)) + ["1"] * len(sem_linha)
    nacionais["_portador"] = True
    for c in ["NO_REGIAO", "CO_UF", "SG_UF", "NO_MUNICIPIO", "CO_MUNICIPIO"]:
        nacionais[c] = ""
    for c in met:
        nacionais[c] = 0.0
    base = pd.concat([mun, nacionais], ignore_index=True)
    # resíduo de métricas locais vai para a linha portadora
    port = base["_portador"]
    for c in met:
        base.loc[port, c] = base.loc[port, c].fillna(0) + base.loc[port, "CO_CURSO"].map(residuo[c]).fillna(0)

    extra = portador.set_index("CO_CURSO")
    colunas_extra = [c for c in extra.columns if c not in base.columns]
    juntar = extra[colunas_extra]
    base = base.join(juntar, on="CO_CURSO")
    base.loc[~port, colunas_extra] = pd.NA
    base = base.merge(atrib, on="CO_CURSO", how="left").drop(columns="_portador")
    base["NU_ANO_CENSO"] = ano

    # conferência
    soma = base[["QT_ING", "QT_MAT", "QT_CONC", "QT_VG_TOTAL", "QT_INSCRITO_TOTAL"]].sum()
    ref = {"QT_ING": tot2["QT_ING"].sum(), "QT_MAT": tot2["QT_MAT"].sum(), "QT_CONC": tot2["QT_CONC"].sum(),
           "QT_VG_TOTAL": curso["QT_VG_TOTAL"].sum(), "QT_INSCRITO_TOTAL": curso["QT_INSCRITO_TOTAL"].sum()}
    print(f"[{ano}] {len(tot2):,} cursos, {len(base):,} linhas no layout do cadastro")
    for k, v in ref.items():
        ok = abs(soma[k] - v) < 0.5
        print(f"    {k:18s} convertido {soma[k]:>14,.0f}   INEP {v:>14,.0f}   {'ok' if ok else 'DIFERENTE'}")
        if not ok:
            raise SystemExit(f"[{ano}] a conversão não fecha em {k}; nada foi gravado")
    print(f"    resíduo nível 2 - nível 3 (deveria ser 0): {residuo.abs().sum().sum():,.0f}")
    for e in ["ING", "MAT", "CONC"]:
        f, m = f"QT_{e}_FEM", f"QT_{e}_MASC"
        if f in base and m in base:
            sexo = base[f].sum() + base[m].sum()
            ok = abs(sexo - soma[f"QT_{e}"]) < 0.5
            print(f"    {f}+MASC   {sexo:>14,.0f}   total {soma[f'QT_{e}']:>14,.0f}   {'ok' if ok else 'DIFERENTE'}")
            if not ok:
                raise SystemExit(f"[{ano}] o perfil não fecha com o total em {e}; nada foi gravado")

    ordem = CURSO_ATRIB[:1] + ["NO_REGIAO", "CO_UF", "SG_UF", "NO_MUNICIPIO", "CO_MUNICIPIO", "TP_DIMENSAO"] + \
        [c for c in CURSO_ATRIB[1:]] + ["TP_ATRIBUTO_INGRESSO"] + \
        [c for c in base.columns if c.startswith("QT_")]
    destino.mkdir(parents=True, exist_ok=True)
    base[ordem].to_csv(saida_cursos, sep=";", index=False, encoding="latin1", errors="replace")
    ies = curso[["CO_IES", "NO_IES", "SG_IES"]].drop_duplicates("CO_IES")
    ies.insert(0, "NU_ANO_CENSO", ano)
    ies.to_csv(saida_ies, sep=";", index=False, encoding="latin1", errors="replace")
    print(f"[{ano}] gravados {saida_cursos.relative_to(ROOT) if ROOT in saida_cursos.parents else saida_cursos} e {saida_ies.name}")
    return True


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("ano")
    ap.add_argument("--forcar", action="store_true")
    a = ap.parse_args(argv)
    return 0 if converter(a.ano, forcar=a.forcar) else 1


if __name__ == "__main__":
    sys.exit(main())
