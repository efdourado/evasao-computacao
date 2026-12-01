"""Gera a base de perfil dos estudantes (sexo, cor/raca, idade, cotas, FIES...).

Le os microdados brutos de cursos de cada ano em data/raw/<ano>/ e, para cada
curso-ano que ja esta na planilha oficial, soma todas as colunas QT_* e IN_*
que o INEP publica naquele ano. O recorte de cursos e exatamente o da planilha
oficial: nada entra que nao esteja nela.

Saidas em data/processed/perfil/:
  perfil_cursos.csv   uma linha por curso-ano (CH_CURSO_ANO) com todas as colunas
  colunas_por_ano.csv quais colunas existem em cada ano (vazio = INEP nao publicou)
  conferencia.csv     totais por ano: planilha oficial x arquivo bruto

Uso:  python scripts/gerar_perfil.py
Rode depois do pipeline (precisa de data/processed/oficial/planilha_oficial_computacao.csv).
"""
from pathlib import Path
import sys

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from consolidar_cursos import detectar_delimitador, encontrar_arquivo  # noqa: E402


ROOT = Path(__file__).resolve().parents[1]
OFICIAL = ROOT / "data" / "processed" / "oficial" / "planilha_oficial_computacao.csv"
SAIDA = ROOT / "data" / "processed" / "perfil"

CHAVE = ["NU_ANO_CENSO", "CO_IES", "CO_CURSO"]
TOTAIS = ["QT_ING", "QT_MAT", "QT_CONC"]
TAMANHO_BLOCO = 200_000


def nomes_arquivo_cursos(ano):
    return [
        f"MICRODADOS_CADASTRO_CURSOS_{ano}.CSV",
        f"MICRODADOS_ED_SUP_CURSOS_{ano}.CSV",
        f"SUP_CURSO_{ano}.CSV",
        "DM_CURSO.CSV",
    ]


def limpar_chave(serie):
    return (
        serie.fillna("")
        .astype(str)
        .str.replace('"', "", regex=False)
        .str.strip()
        .str.replace(r"\.0$", "", regex=True)
    )


def para_numero(df, colunas):
    for col in colunas:
        df[col] = pd.to_numeric(
            df[col].astype(str).str.replace('"', "", regex=False).str.strip().replace({"": None, ".": None}),
            errors="coerce",
        )
    return df


def carregar_chaves_oficiais():
    oficial = pd.read_csv(
        OFICIAL, sep=";", dtype=str, encoding="utf-8-sig", usecols=CHAVE + TOTAIS
    )
    for col in CHAVE:
        oficial[col] = limpar_chave(oficial[col])
    oficial = para_numero(oficial, TOTAIS)
    oficial["CH_CURSO_ANO"] = oficial[CHAVE].agg("|".join, axis=1)
    return oficial


def ler_ano(ano, chaves_ano):
    arquivo = encontrar_arquivo(ano, nomes_arquivo_cursos(ano))
    if arquivo is None:
        print(f"[{ano}] arquivo de cursos nao encontrado em data/raw/{ano}")
        return None, None

    sep = detectar_delimitador(arquivo)
    cabecalho = pd.read_csv(arquivo, sep=sep, encoding="latin1", dtype=str, nrows=0).columns
    cabecalho = [c.strip().strip('"') for c in cabecalho]
    faltando = [c for c in CHAVE if c not in cabecalho]
    if faltando:
        print(f"[{ano}] {arquivo.name}: sem as colunas {faltando}, ano ignorado")
        return None, (arquivo.name, cabecalho)

    medidas = [c for c in cabecalho if c.startswith(("QT_", "IN_")) and c not in CHAVE]
    partes = []
    leitor = pd.read_csv(
        arquivo,
        sep=sep,
        encoding="latin1",
        dtype=str,
        usecols=lambda c: c.strip().strip('"') in CHAVE + medidas,
        chunksize=TAMANHO_BLOCO,
    )
    for bloco in leitor:
        bloco.columns = [c.strip().strip('"') for c in bloco.columns]
        for col in CHAVE:
            bloco[col] = limpar_chave(bloco[col])
        bloco["CH_CURSO_ANO"] = bloco[CHAVE].agg("|".join, axis=1)
        bloco = bloco[bloco["CH_CURSO_ANO"].isin(chaves_ano)]
        if not bloco.empty:
            partes.append(para_numero(bloco, medidas))

    if not partes:
        print(f"[{ano}] {arquivo.name}: nenhum curso da planilha oficial encontrado")
        return None, (arquivo.name, cabecalho)

    dados = pd.concat(partes, ignore_index=True)
    qt = [c for c in medidas if c.startswith("QT_")]
    ind = [c for c in medidas if c.startswith("IN_")]
    agregado = dados.groupby("CH_CURSO_ANO").agg(
        {**{c: lambda s: s.sum(min_count=1) for c in qt}, **{c: "max" for c in ind}}
    )
    agregado.insert(0, "NU_ANO_CENSO", ano)
    agregado.insert(1, "DS_ARQUIVO_FONTE", arquivo.name)
    print(f"[{ano}] {arquivo.name}: {len(agregado)} cursos, {len(medidas)} colunas")
    return agregado.reset_index(), (arquivo.name, cabecalho)


def main():
    SAIDA.mkdir(parents=True, exist_ok=True)
    oficial = carregar_chaves_oficiais()

    perfis, colunas, conferencia = [], [], []
    for ano, grupo in oficial.groupby("NU_ANO_CENSO"):
        perfil, cab = ler_ano(ano, set(grupo["CH_CURSO_ANO"]))
        if cab is not None:
            colunas.extend({"NU_ANO_CENSO": ano, "ARQUIVO": cab[0], "COLUNA": c} for c in cab[1])
        linha = {
            "NU_ANO_CENSO": ano,
            "CURSOS_OFICIAL": len(grupo),
            "CURSOS_ENCONTRADOS": 0 if perfil is None else len(perfil),
        }
        for t in TOTAIS:
            linha[f"{t}_OFICIAL"] = grupo[t].sum()
            linha[f"{t}_BRUTO"] = None if perfil is None or t not in perfil else perfil[t].sum()
        if perfil is not None:
            for etapa in ["ING", "MAT", "CONC"]:
                fem, masc = f"QT_{etapa}_FEM", f"QT_{etapa}_MASC"
                if fem in perfil and masc in perfil:
                    linha[f"QT_{etapa}_FEM_MAIS_MASC"] = perfil[fem].sum() + perfil[masc].sum()
            perfis.append(perfil)
        conferencia.append(linha)

    if not perfis:
        print("Nenhum ano processado. Confira se data/raw/<ano>/ tem os arquivos de cursos.")
        sys.exit(1)

    base = pd.concat(perfis, ignore_index=True)
    base.to_csv(SAIDA / "perfil_cursos.csv", sep=";", index=False, encoding="utf-8-sig")
    pd.DataFrame(colunas).to_csv(SAIDA / "colunas_por_ano.csv", sep=";", index=False, encoding="utf-8-sig")
    conf = pd.DataFrame(conferencia)
    conf.to_csv(SAIDA / "conferencia.csv", sep=";", index=False, encoding="utf-8-sig")

    print("\nConferencia (oficial x bruto):")
    print(conf.to_string(index=False))
    print(f"\nPronto: {len(base)} cursos-ano, {base.shape[1]} colunas em {SAIDA}")


if __name__ == "__main__":
    main()
