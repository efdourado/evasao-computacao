"""Gera a base de perfil dos estudantes (sexo, cor/raca, idade, cotas, FIES...).

Le os microdados brutos de cursos de cada ano em data/raw/<ano>/ e, para cada
curso-ano que ja esta na planilha oficial, soma todas as colunas QT_* e IN_*
que o INEP publica naquele ano. O recorte de cursos e exatamente o da planilha
oficial: nada entra que nao esteja nela.

Saidas em data/processed/perfil/:
  perfil_cursos.csv   uma linha por curso-ano (CH_CURSO_ANO) com todas as colunas
  colunas_por_ano.csv quais colunas existem em cada ano (vazio = INEP nao publicou)
  conferencia.csv     totais por ano: planilha oficial x arquivo bruto
  comparabilidade.csv colunas e anos que nao se comparam com a serie: os de
                      config/perfil_nao_comparavel.csv e os alertas da checagem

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
NAO_COMPARAVEL = ROOT / "config" / "perfil_nao_comparavel.csv"

CHAVE = ["NU_ANO_CENSO", "CO_IES", "CO_CURSO"]
TOTAIS = ["QT_ING", "QT_MAT", "QT_CONC"]
TAMANHO_BLOCO = 200_000

# limites da checagem de comparabilidade, em % do total da etapa
LIMITE_COLUNA = 100
LIMITE_FORMAS = 105
LIMITE_SALTO = 10
# VG_NOVA, VG_REMANESC e VG_PROG_ESPECIAL ficam fora: repartem os mesmos alunos por tipo de vaga
FORMAS_INGRESSO = [
    "VESTIBULAR", "ENEM", "AVALIACAO_SERIADA", "SELECAO_SIMPLIFICA", "EGR", "OUTRO_TIPO_SELECAO",
    "OUTRA_FORMA", "TRANSF_EXOFFICIO", "DECISAO_JUDICIAL", "CONVENIO_PECG",
]
SOMA_FORMAS = "FORMAS_INGRESSO_SOMADAS"  # nome usado em COLUNA no alerta da soma
STATUS_CONFIG = {"nao_comparavel": "ja documentado", "historico": "ja documentado (historico)"}
COLUNAS_COMPARABILIDADE = ["NU_ANO_CENSO", "COLUNA", "STATUS", "MOTIVO"]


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
    grupos = dados.groupby("CH_CURSO_ANO")
    somas, maximos = grupos[qt].sum(min_count=1), grupos[ind].max()
    origem = pd.DataFrame({"NU_ANO_CENSO": ano, "DS_ARQUIVO_FONTE": arquivo.name}, index=somas.index)
    agregado = pd.concat([origem, somas, maximos], axis=1).copy()  # junta os blocos soltos
    print(f"[{ano}] {arquivo.name}: {len(agregado)} cursos, {len(medidas)} colunas")
    return agregado.reset_index(), (arquivo.name, cabecalho)


def carregar_nao_comparavel(caminho=NAO_COMPARAVEL):
    config = pd.read_csv(caminho, sep=";", encoding="utf-8-sig", dtype=str, keep_default_na=False)
    estranhos = set(config["STATUS"]) - set(STATUS_CONFIG)
    if estranhos:
        raise ValueError(f"{Path(caminho).name}: STATUS desconhecido {sorted(estranhos)}")
    return config


def totais_por_ano(base):
    """Soma do Brasil por ano (indice inteiro) dos totais e das colunas de perfil de cada etapa."""
    prefixos = tuple(f"{t}_" for t in TOTAIS)
    colunas = [c for c in base.columns if c in TOTAIS or c.startswith(prefixos)]
    return base[colunas].groupby(base["NU_ANO_CENSO"].astype(int)).sum(min_count=1)


def marcar_nao_comparaveis(totais, config):
    """Uma linha para cada coluna e ano cobertos pelo config que tem dado naquele ano."""
    linhas = []
    for r in config.itertuples(index=False):
        for coluna in (f"{t}_{r.SUFIXO}" for t in TOTAIS):
            if coluna not in totais:
                continue
            for ano in totais.index[totais[coluna].notna()]:
                if int(r.ANO_INICIAL) <= ano <= int(r.ANO_FINAL or ano):  # ANO_FINAL vazio = segue valendo
                    linhas.append((ano, coluna, r.STATUS, r.MOTIVO))
    return pd.DataFrame(linhas, columns=COLUNAS_COMPARABILIDADE)


def pct(valor):
    return f"{valor:.1f}".replace(".", ",") + "%"


def checar_comparabilidade(totais, marcados):
    """Procura quebras de serie no total de cada ano. Devolve (alertas, ja documentados).
    O documentado leva o STATUS do config; o resto, "alerta"."""
    documentado = dict(zip(zip(marcados["NU_ANO_CENSO"], marcados["COLUNA"]), marcados["STATUS"]))
    novos, conhecidos = [], []

    def registrar(ano, coluna, motivo, status):
        (conhecidos if status else novos).append((ano, coluna, status or "alerta", motivo))

    for total in TOTAIS:
        if total not in totais:
            continue
        partes = totais[[c for c in totais if c.startswith(f"{total}_")]].div(totais[total], axis=0) * 100
        for ano in partes.index:
            for coluna, parte in partes.loc[ano].dropna().items():
                status = documentado.get((ano, coluna))
                if parte > LIMITE_COLUNA:
                    registrar(ano, coluna, f"{pct(parte)} de {total}, acima de {LIMITE_COLUNA}%.", status)
                # so compara com o ano imediatamente anterior; sem dado nele, nao ha salto a medir
                antes = partes[coluna].get(ano - 1)
                if pd.notna(antes) and abs(parte - antes) > LIMITE_SALTO:
                    registrar(ano, coluna, f"Passou de {pct(antes)} em {ano - 1} para {pct(parte)} de {total}, "
                                           f"mudança maior que {LIMITE_SALTO} p.p.", status)

    formas = [c for c in (f"QT_ING_{s}" for s in FORMAS_INGRESSO) if c in totais]
    if formas and "QT_ING" in totais:
        soma = totais[formas].sum(axis=1) / totais["QT_ING"] * 100
        for ano in soma.index[soma > LIMITE_FORMAS]:
            # a soma so esta documentada se todas as formas com dado no ano estiverem no config
            status = {documentado.get((ano, c)) for c in formas if totais.at[ano, c] > 0}
            registrar(ano, SOMA_FORMAS, f"As formas de ingresso somam {pct(soma[ano])} de QT_ING, acima de {LIMITE_FORMAS}%.",
                      None if None in status else min(status, key=list(STATUS_CONFIG).index))
    return tuple(pd.DataFrame(x, columns=COLUNAS_COMPARABILIDADE) for x in (novos, conhecidos))


def gerar_comparabilidade(base, config):
    """Imprime a checagem e devolve a tabela do comparabilidade.csv."""
    totais = totais_por_ano(base)
    marcados = marcar_nao_comparaveis(totais, config)
    alertas, conhecidos = checar_comparabilidade(totais, marcados)
    print("\nComparabilidade do perfil entre anos:")
    for tabela in (conhecidos, alertas):
        for r in tabela.itertuples(index=False):
            print(f"  {STATUS_CONFIG.get(r.STATUS, 'ALERTA')}: [{r.NU_ANO_CENSO}] {r.COLUNA}: {r.MOTIVO}")
    print(f"  alertas novos: {len(alertas)}; ja documentados: {len(conhecidos)}, em config/{NAO_COMPARAVEL.name}")
    tabela = pd.concat([marcados, alertas], ignore_index=True)
    return tabela.sort_values(["NU_ANO_CENSO", "STATUS", "COLUNA"], kind="stable", ignore_index=True)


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

    comparabilidade = gerar_comparabilidade(base, carregar_nao_comparavel())
    comparabilidade.to_csv(SAIDA / "comparabilidade.csv", sep=";", index=False, encoding="utf-8-sig")
    print(f"\nPronto: {len(base)} cursos-ano, {base.shape[1]} colunas em {SAIDA}")


if __name__ == "__main__":
    main()
