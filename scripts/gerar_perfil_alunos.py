"""Completa a base de perfil nos anos em que so existe o arquivo por aluno (2017-2019).

Nesses anos o cadastro de cursos do INEP nao traz aberturas (sexo, cor, idade...),
mas o arquivo por aluno (DM_ALUNO / SUP_ALUNO) traz, aluno a aluno. Este script:

1. Conta, por curso-ano, ingressantes, matriculas e concluintes em cada categoria,
   com os MESMOS nomes de coluna do cadastro de cursos (QT_MAT_FEM, QT_ING_ENEM...),
   para que 2017-2019 se encaixem na serie de perfil_cursos.csv.
2. Conta a situacao de cada aluno no ano (cursando, trancado, desvinculado,
   transferido, formado, falecido) por grupo (sexo, cor, idade, escola, cota,
   FIES, ProUni, turno). E o que permite ver quem sai do curso em cada grupo.

So entram cursos-ano que estao na planilha oficial (mesmo recorte do pipeline).

Saidas em data/processed/perfil/:
  perfil_alunos.csv          uma linha por curso-ano, mesmas colunas de perfil_cursos.csv
  situacao_por_grupo.csv     CH_CURSO_ANO;GRUPO;CATEGORIA;SITUACAO;QT
  colunas_aluno_por_ano.csv  cabecalho do arquivo por aluno de cada ano
  conferencia_alunos.csv     totais por ano: planilha oficial x contagem por aluno

Uso:  python scripts/gerar_perfil_alunos.py
"""
from pathlib import Path
import sys

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from consolidar_situacao_academica import (  # noqa: E402
    MAPA_SITUACAO,
    detectar_delimitador,
    localizar_arquivo_aluno,
)


ROOT = Path(__file__).resolve().parents[1]
OFICIAL = ROOT / "data" / "processed" / "oficial" / "planilha_oficial_computacao.csv"
SAIDA = ROOT / "data" / "processed" / "perfil"

ANOS = ["2017", "2018", "2019"]
CHAVE = ["NU_ANO_CENSO", "CO_IES", "CO_CURSO"]
TOTAIS = ["QT_ING", "QT_MAT", "QT_CONC"]
TAMANHO_BLOCO = 300_000

NOME_SITUACAO = {
    "2": "Cursando",
    "3": "Trancada",
    "4": "Desvinculado",
    "5": "Transferido",
    "6": "Formado",
    "7": "Falecido",
}

COR = {"1": "BRANCA", "2": "PRETA", "3": "PARDA", "4": "AMARELA", "5": "INDIGENA", "0": "CORND", "9": "CORND"}
NOME_COR = {"BRANCA": "Branca", "PRETA": "Preta", "PARDA": "Parda", "AMARELA": "Amarela",
            "INDIGENA": "Indígena", "CORND": "Não declarada"}
FAIXAS = [(0, 17, "0_17"), (18, 24, "18_24"), (25, 29, "25_29"), (30, 34, "30_34"),
          (35, 39, "35_39"), (40, 49, "40_49"), (50, 59, "50_59"), (60, 200, "60_MAIS")]
NOME_FAIXA = {"0_17": "Até 17", "18_24": "18 a 24", "25_29": "25 a 29", "30_34": "30 a 34",
              "35_39": "35 a 39", "40_49": "40 a 49", "50_59": "50 a 59", "60_MAIS": "60 ou mais"}

# indicador no arquivo por aluno -> sufixo no cadastro de cursos
INDICADORES = {
    "IN_DEFICIENCIA": "DEFICIENTE",
    "IN_FINANCIAMENTO_ESTUDANTIL": "FINANC",
    "IN_FIN_REEMB_FIES": "FIES",
    "IN_FIN_NAOREEMB_PROUNI_INTEGR": "PROUNII",
    "IN_FIN_NAOREEMB_PROUNI_PARCIAL": "PROUNIP",
    "IN_RESERVA_VAGAS": "RESERVA_VAGA",
    "IN_RESERVA_ENSINO_PUBLICO": "RVREDEPUBLICA",
    "IN_RESERVA_ETNICO": "RVETNICO",
    "IN_RESERVA_DEFICIENCIA": "RVPDEF",
    "IN_RESERVA_RENDA_FAMILIAR": "RVSOCIAL_RF",
    "IN_RESERVA_OUTRA": "RVOUTROS",
    "IN_APOIO_SOCIAL": "APOIO_SOCIAL",
    "IN_ATIVIDADE_EXTRACURRICULAR": "ATIV_EXTRACURRICULAR",
    "IN_MOBILIDADE_ACADEMICA": "MOB_ACADEMICA",
}
# formas de ingresso: no cadastro de cursos so existem para ingressantes
INGRESSO = {
    "IN_INGRESSO_VESTIBULAR": "VESTIBULAR",
    "IN_INGRESSO_ENEM": "ENEM",
    "IN_INGRESSO_AVALIACAO_SERIADA": "AVALIACAO_SERIADA",
    "IN_INGRESSO_SELECAO_SIMPLIFICA": "SELECAO_SIMPLIFICA",
    "IN_INGRESSO_EGRESSO": "EGR",
    "IN_INGRESSO_OUTRO_TIPO_SELECAO": "OUTRO_TIPO_SELECAO",
    "IN_INGRESSO_VAGA_REMANESC": "VG_REMANESC",
    "IN_INGRESSO_VAGA_PROG_ESPECIAL": "VG_PROG_ESPECIAL",
    "IN_INGRESSO_OUTRA_FORMA": "OUTRA_FORMA",
    "IN_INGRESSO_VAGA_NOVA": "VG_NOVA",
    "IN_INGRESSO_PROCESSO_SELETIVO": "PROC_SELETIVO",
}
OUTRAS = [
    "TP_SITUACAO", "TP_NIVEL_ACADEMICO", "TP_SEXO", "TP_COR_RACA", "NU_IDADE",
    "TP_NACIONALIDADE", "TP_DEFICIENCIA", "TP_TURNO", "TP_ESCOLA_CONCLUSAO_ENS_MEDIO",
    "IN_MATRICULA", "IN_CONCLUINTE", "IN_INGRESSO_TOTAL", "NU_ANO_INGRESSO",
    "IN_FIN_REEMB_ESTADUAL", "IN_FIN_REEMB_MUNICIPAL", "IN_FIN_REEMB_PROG_IES",
    "IN_FIN_REEMB_ENT_EXTERNA", "IN_FIN_REEMB_OUTRA",
    "IN_FIN_NAOREEMB_ESTADUAL", "IN_FIN_NAOREEMB_MUNICIPAL", "IN_FIN_NAOREEMB_PROG_IES",
    "IN_FIN_NAOREEMB_ENT_EXTERNA", "IN_FIN_NAOREEMB_OUTRA",
]


def limpar(serie):
    return (
        serie.fillna("")
        .astype(str)
        .str.replace('"', "", regex=False)
        .str.strip()
        .str.replace(r"\.0$", "", regex=True)
    )


def chaves_oficiais():
    oficial = pd.read_csv(OFICIAL, sep=";", dtype=str, encoding="utf-8-sig", usecols=CHAVE + TOTAIS)
    for col in CHAVE:
        oficial[col] = limpar(oficial[col])
    for col in TOTAIS:
        oficial[col] = pd.to_numeric(oficial[col], errors="coerce")
    oficial["CH_CURSO_ANO"] = oficial[CHAVE].agg("|".join, axis=1)
    return oficial


def sim(bloco, col):
    return bloco[col].eq("1").astype("int64")


def categorias(bloco, tem):
    """0/1 por aluno em cada categoria, com o sufixo usado no cadastro de cursos."""
    c = pd.DataFrame(index=bloco.index)
    if tem("TP_SEXO"):
        c["FEM"] = bloco["TP_SEXO"].eq("1").astype("int64")
        c["MASC"] = bloco["TP_SEXO"].eq("2").astype("int64")
    if tem("TP_COR_RACA"):
        cor = bloco["TP_COR_RACA"].map(COR)
        for suf in dict.fromkeys(COR.values()):
            c[suf] = cor.eq(suf).astype("int64")
    if tem("NU_IDADE"):
        idade = pd.to_numeric(bloco["NU_IDADE"], errors="coerce")
        for ini, fim, suf in FAIXAS:
            c[suf] = idade.between(ini, fim).astype("int64")
    if tem("TP_NACIONALIDADE"):
        c["NACBRAS"] = bloco["TP_NACIONALIDADE"].isin(["1", "2"]).astype("int64")
        c["NACESTRANG"] = bloco["TP_NACIONALIDADE"].eq("3").astype("int64")
    if tem("TP_TURNO"):
        c["DIURNO"] = bloco["TP_TURNO"].isin(["1", "2", "4"]).astype("int64")
        c["NOTURNO"] = bloco["TP_TURNO"].eq("3").astype("int64")
    if tem("TP_ESCOLA_CONCLUSAO_ENS_MEDIO"):
        esc = bloco["TP_ESCOLA_CONCLUSAO_ENS_MEDIO"]
        c["PROCESCPUBLICA"] = esc.eq("1").astype("int64")
        c["PROCESCPRIVADA"] = esc.eq("2").astype("int64")
        c["PROCNAOINFORMADA"] = (~esc.isin(["1", "2"])).astype("int64")
    for col, suf in INDICADORES.items():
        if tem(col):
            c[suf] = sim(bloco, col)
    if not tem("IN_DEFICIENCIA") and tem("TP_DEFICIENCIA"):  # 2017: 1 sim, 0 nao, 9 nao informado
        c["DEFICIENTE"] = sim(bloco, "TP_DEFICIENCIA")
    reemb = [x for x in ["IN_FIN_REEMB_FIES", "IN_FIN_REEMB_ESTADUAL", "IN_FIN_REEMB_MUNICIPAL",
                         "IN_FIN_REEMB_PROG_IES", "IN_FIN_REEMB_ENT_EXTERNA", "IN_FIN_REEMB_OUTRA"] if tem(x)]
    nreemb = [x for x in ["IN_FIN_NAOREEMB_PROUNI_INTEGR", "IN_FIN_NAOREEMB_PROUNI_PARCIAL",
                          "IN_FIN_NAOREEMB_ESTADUAL", "IN_FIN_NAOREEMB_MUNICIPAL", "IN_FIN_NAOREEMB_PROG_IES",
                          "IN_FIN_NAOREEMB_ENT_EXTERNA", "IN_FIN_NAOREEMB_OUTRA"] if tem(x)]
    if reemb:
        c["FINANC_REEMB"] = bloco[reemb].eq("1").any(axis=1).astype("int64")
    if nreemb:
        c["FINANC_NREEMB"] = bloco[nreemb].eq("1").any(axis=1).astype("int64")
    return c


def grupos(bloco, tem):
    """Uma categoria legivel por aluno em cada grupo, para a tabela de situacao."""
    g = {"Total": pd.Series("Todos", index=bloco.index)}
    if tem("TP_SEXO"):
        g["Sexo"] = bloco["TP_SEXO"].map({"1": "Feminino", "2": "Masculino"}).fillna("Não informado")
    if tem("TP_COR_RACA"):
        g["Cor/raça"] = bloco["TP_COR_RACA"].map(COR).map(NOME_COR).fillna("Não declarada")
    if tem("NU_IDADE"):
        idade = pd.to_numeric(bloco["NU_IDADE"], errors="coerce")
        faixa = pd.Series("Não informada", index=bloco.index)
        for ini, fim, suf in FAIXAS:
            faixa[idade.between(ini, fim)] = NOME_FAIXA[suf]
        g["Faixa etária"] = faixa
    if tem("TP_ESCOLA_CONCLUSAO_ENS_MEDIO"):
        g["Ensino médio"] = bloco["TP_ESCOLA_CONCLUSAO_ENS_MEDIO"].map(
            {"1": "Escola pública", "2": "Escola privada"}).fillna("Não informado")
    if tem("IN_RESERVA_VAGAS"):
        g["Cota"] = bloco["IN_RESERVA_VAGAS"].map({"1": "Cotista"}).fillna("Não cotista")
    if tem("IN_FIN_REEMB_FIES"):
        g["FIES"] = bloco["IN_FIN_REEMB_FIES"].map({"1": "Com FIES"}).fillna("Sem FIES")
    prouni = [x for x in ["IN_FIN_NAOREEMB_PROUNI_INTEGR", "IN_FIN_NAOREEMB_PROUNI_PARCIAL"] if tem(x)]
    if prouni:
        g["ProUni"] = bloco[prouni].eq("1").any(axis=1).map({True: "Com ProUni", False: "Sem ProUni"})
    if tem("TP_TURNO"):
        g["Turno"] = bloco["TP_TURNO"].map(
            {"1": "Diurno", "2": "Diurno", "4": "Diurno", "3": "Noturno"}).fillna("Sem turno (EaD)")
    if tem("IN_APOIO_SOCIAL"):
        g["Apoio social"] = bloco["IN_APOIO_SOCIAL"].map({"1": "Com apoio"}).fillna("Sem apoio")
    return g


def processar_ano(ano, chaves_ano):
    arquivo = localizar_arquivo_aluno(ano)
    if arquivo is None:
        print(f"[{ano}] arquivo por aluno nao encontrado em data/raw/{ano}")
        return None, None, None

    sep = detectar_delimitador(arquivo)
    cab = [c.strip().strip('"') for c in
           pd.read_csv(arquivo, sep=sep, encoding="latin1", dtype=str, nrows=0).columns]
    faltando = [c for c in ["CO_IES", "CO_CURSO"] if c not in cab]
    if faltando:
        print(f"[{ano}] {arquivo.name}: sem {faltando}, ano ignorado")
        return None, None, (arquivo.name, cab)

    desejadas = set(["CO_IES", "CO_CURSO"] + OUTRAS + list(INDICADORES) + list(INGRESSO))
    ler = [c for c in cab if c in desejadas]
    existe = set(ler)
    tem = existe.__contains__
    sem = sorted(desejadas - existe)
    print(f"[{ano}] {arquivo.name}: lendo {len(ler)} colunas"
          + (f" (ausentes: {', '.join(sem)})" if sem else ""), flush=True)

    perfis, situacoes, lidas, recorte = [], [], 0, 0
    leitor = pd.read_csv(arquivo, sep=sep, encoding="latin1", dtype=str,
                         usecols=lambda c: c.strip().strip('"') in existe, chunksize=TAMANHO_BLOCO)
    for bloco in leitor:
        lidas += len(bloco)
        bloco.columns = [c.strip().strip('"') for c in bloco.columns]
        for col in bloco.columns:
            bloco[col] = limpar(bloco[col])
        if tem("TP_NIVEL_ACADEMICO"):
            bloco = bloco[bloco["TP_NIVEL_ACADEMICO"].eq("1")]
        bloco = bloco.assign(CH_CURSO_ANO=ano + "|" + bloco["CO_IES"] + "|" + bloco["CO_CURSO"])
        bloco = bloco[bloco["CH_CURSO_ANO"].isin(chaves_ano)]
        if bloco.empty:
            continue
        recorte += len(bloco)

        sit = bloco["TP_SITUACAO"] if tem("TP_SITUACAO") else pd.Series("", index=bloco.index)
        etapas = {
            "MAT": sim(bloco, "IN_MATRICULA") if tem("IN_MATRICULA") else sit.isin(["2", "6"]).astype("int64"),
            "CONC": sim(bloco, "IN_CONCLUINTE") if tem("IN_CONCLUINTE") else sit.eq("6").astype("int64"),
            "ING": sim(bloco, "IN_INGRESSO_TOTAL") if tem("IN_INGRESSO_TOTAL")
            else bloco.get("NU_ANO_INGRESSO", pd.Series("", index=bloco.index)).eq(ano).astype("int64"),
        }
        cat = categorias(bloco, tem)
        ing = pd.DataFrame({suf: sim(bloco, col) for col, suf in INGRESSO.items() if tem(col)},
                           index=bloco.index)

        partes = []
        for etapa, marca in etapas.items():
            base = cat.join(ing) if etapa == "ING" else cat
            base = base.mul(marca, axis=0)
            base.columns = [f"QT_{etapa}_{c}" for c in base.columns]
            base[f"QT_{etapa}"] = marca
            partes.append(base)
        conta = pd.concat(partes, axis=1)
        conta["CH_CURSO_ANO"] = bloco["CH_CURSO_ANO"]
        perfis.append(conta.groupby("CH_CURSO_ANO").sum())

        if tem("TP_SITUACAO"):
            nome_sit = sit.map(NOME_SITUACAO)
            for grupo, serie in grupos(bloco, tem).items():
                t = (pd.DataFrame({"CH_CURSO_ANO": bloco["CH_CURSO_ANO"], "CATEGORIA": serie,
                                   "SITUACAO": nome_sit})
                     .dropna(subset=["SITUACAO"])
                     .groupby(["CH_CURSO_ANO", "CATEGORIA", "SITUACAO"]).size()
                     .reset_index(name="QT"))
                t.insert(1, "GRUPO", grupo)
                situacoes.append(t)
        print(f"[{ano}]   {lidas:,} linhas lidas, {recorte:,} no recorte", flush=True)

    if not perfis:
        print(f"[{ano}] nenhum aluno dos cursos da planilha oficial encontrado")
        return None, None, (arquivo.name, cab)

    perfil = pd.concat(perfis).groupby(level=0).sum()
    perfil.insert(0, "NU_ANO_CENSO", ano)
    perfil.insert(1, "DS_ARQUIVO_FONTE", arquivo.name)
    situacao = (pd.concat(situacoes).groupby(["CH_CURSO_ANO", "GRUPO", "CATEGORIA", "SITUACAO"])["QT"]
                .sum().reset_index()) if situacoes else None
    return perfil.reset_index(), situacao, (arquivo.name, cab)


def main():
    SAIDA.mkdir(parents=True, exist_ok=True)
    oficial = chaves_oficiais()

    perfis, situacoes, colunas, conferencia = [], [], [], []
    for ano in ANOS:
        grupo = oficial[oficial["NU_ANO_CENSO"].eq(ano)]
        perfil, situacao, cab = processar_ano(ano, set(grupo["CH_CURSO_ANO"]))
        if cab is not None:
            colunas.extend({"NU_ANO_CENSO": ano, "ARQUIVO": cab[0], "COLUNA": c} for c in cab[1])
        linha = {"NU_ANO_CENSO": ano, "CURSOS_OFICIAL": len(grupo),
                 "CURSOS_ENCONTRADOS": 0 if perfil is None else len(perfil)}
        for t in TOTAIS:
            linha[f"{t}_OFICIAL"] = grupo[t].sum()
            linha[f"{t}_ALUNOS"] = None if perfil is None else perfil[t].sum()
        if perfil is not None:
            for etapa in ["ING", "MAT", "CONC"]:
                fem, masc = f"QT_{etapa}_FEM", f"QT_{etapa}_MASC"
                if fem in perfil and masc in perfil:
                    linha[f"QT_{etapa}_FEM_MAIS_MASC"] = perfil[fem].sum() + perfil[masc].sum()
            perfis.append(perfil)
        if situacao is not None:
            situacoes.append(situacao)
        conferencia.append(linha)

    pd.DataFrame(colunas).to_csv(SAIDA / "colunas_aluno_por_ano.csv", sep=";", index=False, encoding="utf-8-sig")
    conf = pd.DataFrame(conferencia)
    conf.to_csv(SAIDA / "conferencia_alunos.csv", sep=";", index=False, encoding="utf-8-sig")
    if perfis:
        pd.concat(perfis, ignore_index=True).to_csv(
            SAIDA / "perfil_alunos.csv", sep=";", index=False, encoding="utf-8-sig")
    if situacoes:
        pd.concat(situacoes, ignore_index=True).to_csv(
            SAIDA / "situacao_por_grupo.csv", sep=";", index=False, encoding="utf-8-sig")

    print("\nConferencia (planilha oficial x contagem por aluno):")
    print(conf.to_string(index=False))
    if not perfis:
        print("\nNenhum ano processado. Confira se data/raw/2017..2019 tem o arquivo por aluno.")
        sys.exit(1)
    print(f"\nPronto. Arquivos em {SAIDA}")


if __name__ == "__main__":
    main()
