"""Trata os dados coletados e agrupa campanhas parecidas com K-Means."""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib

# O backend Agg salva os gráficos em PNG sem precisar abrir uma janela na tela.
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.metrics import davies_bouldin_score, silhouette_score
from sklearn.preprocessing import StandardScaler


PASTA = Path(__file__).resolve().parent
BRUTO = PASTA / "dados" / "brutos" / "classificacao_2018_2025.csv"
CORRECOES = PASTA / "dados" / "brutos" / "correcoes.csv"
TRATADO = PASTA / "dados" / "tratados" / "classificacao_2018_2025.csv"
RESULTADOS = PASTA / "resultados"
GRAFICOS = RESULTADOS / "graficos"
# Estas colunas vêm do HTML como texto e precisam virar números para a análise.
NUMERICAS = [
    "temporada", "posicao", "pontos", "jogos", "vitorias", "empates",
    "derrotas", "gols_pro", "gols_contra", "saldo_gols",
]
# O algoritmo usa três medidas de desempenho de cada clube em uma temporada.
ATRIBUTOS = ["gols_pro_por_jogo", "gols_contra_por_jogo", "taxa_vitorias"]


def preparar() -> tuple[pd.DataFrame, dict]:
    """Limpa o CSV bruto, aplica correções documentadas e valida os dados."""
    # Lemos tudo como texto para preservar exatamente o que o scraper registrou.
    bruto = pd.read_csv(BRUTO, dtype=str, encoding="utf-8-sig")
    duplicatas = int(bruto.duplicated(subset=["temporada", "equipe"]).sum())
    faltantes = {col: int(n) for col, n in bruto.isna().sum().items() if n}
    df = bruto.drop_duplicates(subset=["temporada", "equipe"]).copy()
    df["equipe"] = df["equipe"].str.strip()
    # Algumas células têm notas de rodapé ou um sinal de menos diferente do teclado.
    # Removemos esses caracteres antes de converter as colunas para inteiros.
    for coluna in NUMERICAS:
        texto = df[coluna].str.replace("−", "-", regex=False).str.replace("–", "-", regex=False)
        texto = texto.str.replace(r"[^0-9+-]", "", regex=True)
        df[coluna] = pd.to_numeric(texto, errors="raise").astype(int)

    # O CSV de correções registra os dois valores de 2024 conferidos na CBF.
    # O valor extraído da Wikipédia continua preservado no arquivo bruto.
    correcoes_aplicadas = []
    for correcao in pd.read_csv(CORRECOES).to_dict("records"):
        alvo = (df["temporada"] == correcao["temporada"]) & (df["equipe"] == correcao["equipe"])
        if alvo.sum() != 1:
            raise ValueError(f"Correção sem clube único: {correcao}")
        atual = int(df.loc[alvo, correcao["coluna"]].iloc[0])
        if atual == correcao["valor_original"]:
            df.loc[alvo, correcao["coluna"]] = correcao["valor_corrigido"]
            correcoes_aplicadas.append(correcao)
        elif atual != correcao["valor_corrigido"]:
            raise ValueError(f"Valor inesperado na correção: {correcao}; encontrado {atual}")

    # Conferências simples ajudam a detectar erros de extração antes do modelo.
    if len(df) != 160 or df.groupby("temporada").size().to_dict() != {ano: 20 for ano in range(2018, 2026)}:
        raise ValueError("Base incompleta: são esperados 20 clubes por ano, de 2018 a 2025")
    if df[NUMERICAS + ["equipe"]].isna().any().any():
        raise ValueError("Há valores ausentes nos campos necessários")
    if not (df["jogos"] == 38).all():
        raise ValueError("Algum clube não disputou 38 jogos")
    if not (df["vitorias"] + df["empates"] + df["derrotas"] == df["jogos"]).all():
        raise ValueError("Vitórias, empates e derrotas não somam os jogos")
    if not (df["gols_pro"] - df["gols_contra"] == df["saldo_gols"]).all():
        raise ValueError("O saldo de gols não confere")
    # Em 2018, o Sport perdeu três pontos por punição; por isso não forçamos
    # pontos = 3 × vitórias + empates. Guardamos a diferença para explicar o caso.
    df["ajuste_pontos"] = df["pontos"] - (3 * df["vitorias"] + df["empates"])
    # No total da liga, todo gol marcado deve corresponder a um gol sofrido.
    totais_gols = df.groupby("temporada")[["gols_pro", "gols_contra"]].sum()
    divergencias_gols = {
        str(ano): int(linha["gols_pro"] - linha["gols_contra"])
        for ano, linha in totais_gols.iterrows()
        if linha["gols_pro"] != linha["gols_contra"]
    }

    # As taxas por jogo tornam as variáveis mais fáceis de comparar e interpretar.
    df["gols_pro_por_jogo"] = df["gols_pro"] / df["jogos"]
    df["gols_contra_por_jogo"] = df["gols_contra"] / df["jogos"]
    df["taxa_vitorias"] = df["vitorias"] / df["jogos"]
    df["aproveitamento_pct"] = 100 * df["pontos"] / (3 * df["jogos"])
    diagnostico = {
        "linhas_brutas": len(bruto),
        "linhas_tratadas": len(df),
        "duplicatas_removidas": duplicatas,
        "faltantes_brutos": faltantes,
        "temporadas": sorted(df["temporada"].unique().tolist()),
        "divergencia_gols_liga": divergencias_gols,
        "correcoes_aplicadas": correcoes_aplicadas,
        "ajustes_pontos": df.loc[df["ajuste_pontos"] != 0, ["temporada", "equipe", "ajuste_pontos"]].to_dict("records"),
    }
    return df, diagnostico


def agrupar(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """Testa valores de k, escolhe o melhor e resume os grupos formados."""
    # O K-Means usa distâncias. A padronização impede que uma escala maior
    # tenha peso excessivo no agrupamento.
    escala = StandardScaler()
    dados = escala.fit_transform(df[ATRIBUTOS])
    testes = []
    # Comparamos de dois a seis grupos usando a silhouette: maior é melhor.
    for k in range(2, 7):
        modelo = KMeans(n_clusters=k, random_state=42, n_init=20)
        rotulos = modelo.fit_predict(dados)
        testes.append({
            "k": k,
            "silhouette": round(float(silhouette_score(dados, rotulos)), 4),
            "inercia": round(float(modelo.inertia_), 4),
        })
    # Se houver empate, ficamos com o menor número de grupos.
    melhor = max(testes, key=lambda x: (x["silhouette"], -x["k"]))
    modelo = KMeans(n_clusters=melhor["k"], random_state=42, n_init=20)
    originais = modelo.fit_predict(dados)
    # Os números que o K-Means atribui aos grupos são arbitrários. Ordenamos
    # pelo percentual médio de vitórias para facilitar a leitura dos resultados.
    medias_vitorias = pd.Series(df["taxa_vitorias"].values).groupby(originais).mean()
    ordem = {rotulo: i + 1 for i, rotulo in enumerate(medias_vitorias.sort_values().index)}
    df = df.copy()
    df["grupo"] = [ordem[int(r)] for r in originais]
    # O perfil mostra em números como são as campanhas de cada grupo.
    perfil = df.groupby("grupo").agg(
        clubes_temporada=("equipe", "size"),
        media_pontos=("pontos", "mean"),
        media_vitorias=("vitorias", "mean"),
        media_gols_pro=("gols_pro", "mean"),
        media_gols_contra=("gols_contra", "mean"),
        media_aproveitamento_pct=("aproveitamento_pct", "mean"),
        media_posicao=("posicao", "mean"),
    ).round(2).reset_index()
    metricas = {
        "atributos_modelo": ATRIBUTOS,
        "padronizacao": "StandardScaler",
        "criterio_k": "maior silhouette entre k=2 e k=6",
        "testes_k": testes,
        "k_escolhido": melhor["k"],
        "silhouette": round(float(silhouette_score(dados, originais)), 4),
        "davies_bouldin": round(float(davies_bouldin_score(dados, originais)), 4),
        "inercia": round(float(modelo.inertia_), 4),
    }
    return df, perfil, metricas


def graficos(df: pd.DataFrame, perfil: pd.DataFrame, metricas: dict) -> None:
    """Gera os quatro gráficos usados para apresentar os resultados."""
    GRAFICOS.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update({"figure.dpi": 140, "font.size": 10, "axes.spines.top": False, "axes.spines.right": False})
    cores = plt.get_cmap("tab10")

    # Cada ponto representa um clube em uma temporada.
    fig, ax = plt.subplots(figsize=(8, 6))
    for grupo, parte in df.groupby("grupo"):
        ax.scatter(parte["gols_pro_por_jogo"], parte["gols_contra_por_jogo"],
                   s=48, alpha=0.75, color=cores((grupo - 1) % 10), label=f"Grupo {grupo}")
    ax.set(xlabel="Gols marcados por jogo", ylabel="Gols sofridos por jogo",
           title="Perfis de desempenho, Série A 2018–2025")
    ax.legend(title="K-Means")
    fig.tight_layout()
    fig.savefig(GRAFICOS / "grupos_gols.png")
    plt.close(fig)

    # Comparação das médias de ataque, defesa e aproveitamento dos grupos.
    fig, axes = plt.subplots(1, 2, figsize=(10, 4))
    x = np.arange(len(perfil))
    axes[0].bar(x - 0.18, perfil["media_gols_pro"], width=0.36, label="Pró", color="#247ba0")
    axes[0].bar(x + 0.18, perfil["media_gols_contra"], width=0.36, label="Contra", color="#f25f5c")
    axes[0].set(ylabel="Gols médios na temporada", title="Ataque e defesa por grupo", xticks=x,
                xticklabels=[f"Grupo {i}" for i in perfil["grupo"]])
    axes[0].legend()
    axes[1].bar(x, perfil["media_aproveitamento_pct"], color="#70c1b3")
    axes[1].set(ylabel="Aproveitamento médio (%)", title="Pontos conquistados por grupo", xticks=x,
                xticklabels=[f"Grupo {i}" for i in perfil["grupo"]])
    fig.tight_layout()
    fig.savefig(GRAFICOS / "perfil_grupos.png")
    plt.close(fig)

    # Este gráfico mostra por que escolhemos o valor final de k.
    testes = metricas["testes_k"]
    fig, ax = plt.subplots(figsize=(7, 4))
    ax.plot([t["k"] for t in testes], [t["silhouette"] for t in testes], marker="o", color="#247ba0")
    ax.axvline(metricas["k_escolhido"], color="#f25f5c", linestyle="--", label="k escolhido")
    ax.set(xlabel="Número de grupos (k)", ylabel="Coeficiente de silhouette",
           title="Escolha do número de grupos", xticks=[2, 3, 4, 5, 6])
    ax.legend()
    fig.tight_layout()
    fig.savefig(GRAFICOS / "escolha_k.png")
    plt.close(fig)

    # A tabela cruzada conta quantos clubes de cada ano ficaram em cada grupo.
    contagens = pd.crosstab(df["temporada"], df["grupo"])
    fig, ax = plt.subplots(figsize=(8, 4))
    contagens.plot(kind="bar", stacked=True, ax=ax, color=[cores((i - 1) % 10) for i in contagens.columns], width=0.75)
    ax.set(xlabel="Temporada", ylabel="Clubes", title="Composição dos grupos por temporada")
    ax.legend(title="Grupo", bbox_to_anchor=(1.01, 1), loc="upper left")
    fig.tight_layout()
    fig.savefig(GRAFICOS / "grupos_por_temporada.png")
    plt.close(fig)


def conclusoes(df: pd.DataFrame, perfil: pd.DataFrame, metricas: dict) -> str:
    """Monta um resumo em Markdown com números calculados nesta execução."""
    menor, maior = perfil.iloc[0], perfil.iloc[-1]
    return (
        "# Conclusões\n\n"
        f"Foram analisadas {len(df)} participações de clubes em {df['temporada'].nunique()} temporadas "
        "encerradas da Série A (2018–2025). Cada linha representa um clube em uma temporada.\n\n"
        f"O K-Means separou a base em {metricas['k_escolhido']} grupos. O coeficiente de silhouette "
        f"foi {metricas['silhouette']:.3f}; ele mede a separação dos grupos na escala padronizada "
        "dos três atributos escolhidos.\n\n"
        f"O grupo {int(menor['grupo'])}, com menor taxa média de vitórias, teve aproveitamento médio "
        f"de {menor['media_aproveitamento_pct']:.1f}% e {menor['media_gols_contra']:.1f} gols sofridos "
        f"por temporada. O grupo {int(maior['grupo'])}, com maior taxa média de vitórias, teve "
        f"aproveitamento médio de {maior['media_aproveitamento_pct']:.1f}% e "
        f"{maior['media_gols_contra']:.1f} gols sofridos.\n\n"
        "Esses grupos descrevem padrões dos resultados finais. Não são previsões de campeões, "
        "rebaixados ou partidas futuras. Como vitórias e gols são resultados da própria temporada, "
        "as relações observadas não demonstram causalidade. A base considera apenas a Série A "
        "e as temporadas selecionadas. Os dados vieram da Wikipédia, com uma correção documentada "
        "pela tabela oficial da CBF para o Juventude em 2024. O Sport teve desconto de três pontos "
        "em 2018, preservado no campo de pontos da classificação.\n"
    )


def main() -> None:
    """Executa as etapas na ordem: preparação, modelo e arquivos de saída."""
    TRATADO.parent.mkdir(parents=True, exist_ok=True)
    RESULTADOS.mkdir(parents=True, exist_ok=True)
    df, diagnostico = preparar()
    df, perfil, metricas = agrupar(df)
    df.to_csv(TRATADO, index=False, encoding="utf-8-sig", float_format="%.4f")
    perfil.to_csv(RESULTADOS / "perfil_grupos.csv", index=False, encoding="utf-8-sig")
    (RESULTADOS / "metricas.json").write_text(
        json.dumps({**diagnostico, **metricas}, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    graficos(df, perfil, metricas)
    (RESULTADOS / "conclusoes.md").write_text(conclusoes(df, perfil, metricas), encoding="utf-8")
    print(f"{len(df)} linhas tratadas; k={metricas['k_escolhido']}; silhouette={metricas['silhouette']:.3f}")


if __name__ == "__main__":
    main()
