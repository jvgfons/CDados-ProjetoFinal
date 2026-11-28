"""Coleta as tabelas finais da Série A usando crawler e web scraping."""

from __future__ import annotations

import argparse
import csv
import hashlib
import re
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import unquote, urljoin, urlparse
from urllib.robotparser import RobotFileParser

import requests
from bs4 import BeautifulSoup


# O crawler começa em 2025 e segue os links para as temporadas anteriores.
# Assim, as URLs visitadas são descobertas nas páginas, e não montadas manualmente.
BASE = "https://pt.wikipedia.org"
INICIO = BASE + "/wiki/Campeonato_Brasileiro_de_Futebol_de_2025_-_S%C3%A9rie_A"
ANOS = set(range(2018, 2026))
PASTA = Path(__file__).resolve().parent
HTML = PASTA / "dados" / "html"
BRUTOS = PASTA / "dados" / "brutos"
CAMPOS = [
    "temporada", "posicao", "equipe", "pontos", "jogos", "vitorias",
    "empates", "derrotas", "gols_pro", "gols_contra", "saldo_gols", "url_fonte",
]
PADRAO = re.compile(r"^/wiki/Campeonato_Brasileiro_de_Futebol_de_(20\d{2})_-_Série_A$")


def temporada_da_url(url: str) -> int | None:
    """Aceita apenas URLs das temporadas da Série A na Wikipédia em português."""
    parsed = urlparse(url)
    # O filtro evita sair do site ou visitar variações da URL com parâmetros.
    if parsed.netloc != "pt.wikipedia.org" or parsed.query or parsed.fragment:
        return None
    match = PADRAO.fullmatch(unquote(parsed.path))
    return int(match.group(1)) if match else None


def tabela_classificacao(soup: BeautifulSoup):
    """Localiza a tabela certa pelo título da seção e pelas colunas esperadas."""
    for heading in soup.find_all("h2"):
        if heading.get_text(" ", strip=True) != "Classificação":
            continue
        section = heading.find_parent("section")
        if section is None:
            continue
        # A página tem outras tabelas; por isso conferimos Pos, Pts, GP e GC.
        for table in section.find_all("table", class_="wikitable"):
            cabecalho = table.find("tr")
            if not cabecalho:
                continue
            nomes = [c.get_text(" ", strip=True).split()[0] for c in cabecalho.find_all("th", recursive=False)]
            if all(x in nomes for x in ("Pos", "Pts", "GP", "GC")):
                return table
    raise ValueError("Tabela de classificação não localizada")


def extrair(soup: BeautifulSoup, ano: int, url: str) -> list[dict[str, str | int]]:
    """Transforma cada linha da classificação em um registro do CSV bruto."""
    tabela = tabela_classificacao(soup)
    linhas = []
    for tr in tabela.find_all("tr"):
        colunas = tr.find_all(["th", "td"], recursive=False)
        if len(colunas) < 10:
            continue
        posicao = colunas[0].get_text(" ", strip=True)
        # Cabeçalhos e notas também usam <tr>, mas só clubes têm posição numérica.
        if not posicao.isdigit():
            continue
        # O primeiro link com texto na célula identifica o clube; a bandeira não tem texto.
        links_equipe = [a.get_text(" ", strip=True) for a in colunas[1].find_all("a")]
        equipe = next((nome for nome in links_equipe if nome), "")
        if not equipe:
            raise ValueError(f"Equipe sem nome em {ano}, posição {posicao}")
        # Aqui os números ainda são texto, como aparecem no HTML. O Pandas trata depois.
        numeros = [c.get_text(" ", strip=True) for c in colunas[2:10]]
        linhas.append(dict(zip(CAMPOS, [ano, posicao, equipe, *numeros, url], strict=True)))
    # Uma tabela incompleta não deve virar um CSV aparentemente válido.
    if len(linhas) != 20 or {int(l["posicao"]) for l in linhas} != set(range(1, 21)):
        raise ValueError(f"{ano}: esperado 20 clubes nas posições 1 a 20; obtidos {len(linhas)}")
    return linhas


def descobrir_anterior(soup: BeautifulSoup, ano: int) -> str | None:
    """Procura no HTML o link para o ano anterior; esta é a parte de crawler."""
    anterior = ano - 1
    if anterior not in ANOS:
        return None
    for a in soup.find_all("a", href=True):
        # urljoin converte links relativos em endereços completos.
        url = urljoin(BASE, a["href"])
        if temporada_da_url(url) == anterior:
            return url
    raise ValueError(f"Não encontrei no HTML de {ano} um link para {anterior}")


def coletar(contact: str, pausa: float = 5.0) -> None:
    """Visita as páginas com cuidado, guarda o HTML e gera os dados brutos."""
    if "@" not in contact and not contact.startswith("https://"):
        raise ValueError("Informe um email ou URL de contato no parâmetro --contact")
    HTML.mkdir(parents=True, exist_ok=True)
    BRUTOS.mkdir(parents=True, exist_ok=True)
    # Identificamos o projeto e um contato no User-Agent, conforme a política da Wikimedia.
    agente = f"CdadosTrabalhoBot/1.0 ({contact})"
    sessao = requests.Session()
    sessao.headers.update({"User-Agent": agente, "Accept-Language": "pt-BR,pt;q=0.9"})

    # Antes de visitar as temporadas, verificamos as regras publicadas pelo site.
    resposta = sessao.get(BASE + "/robots.txt", timeout=30)
    resposta.raise_for_status()
    (HTML / "robots.txt").write_bytes(resposta.content)
    regras = RobotFileParser()
    regras.parse(resposta.text.splitlines())
    ultimo_acesso = time.monotonic()

    # A fila guarda os links descobertos; o conjunto evita visitar a mesma página duas vezes.
    fila = [INICIO]
    visitadas: set[str] = set()
    registros = []
    fontes = []
    while fila and len(visitadas) < len(ANOS):
        url = fila.pop(0)
        ano = temporada_da_url(url)
        if ano not in ANOS or url in visitadas:
            continue
        if not regras.can_fetch(agente, url):
            raise RuntimeError(f"robots.txt não permite acessar {url}")

        arquivo = HTML / f"{ano}.html"
        if arquivo.exists():
            # O cache permite refazer a análise sem repetir pedidos ao servidor.
            conteudo = arquivo.read_bytes()
            origem = "cache"
        else:
            # A pausa limita a frequência das requisições, inclusive após robots.txt.
            time.sleep(max(0.0, pausa - (time.monotonic() - ultimo_acesso)))
            resposta = sessao.get(url, timeout=30)
            ultimo_acesso = time.monotonic()
            # Em caso de bloqueio ou limite de acesso, paramos em vez de insistir.
            if resposta.status_code in (403, 429):
                raise RuntimeError(f"Acesso interrompido: HTTP {resposta.status_code} em {url}")
            resposta.raise_for_status()
            conteudo = resposta.content
            arquivo.write_bytes(conteudo)
            origem = "rede"

        soup = BeautifulSoup(conteudo, "html.parser")
        linhas = extrair(soup, ano, url)
        registros.extend(linhas)
        # O hash permite conferir depois se o HTML guardado foi alterado.
        fontes.append({
            "temporada": ano,
            "url": url,
            "arquivo_html": arquivo.relative_to(PASTA).as_posix(),
            "sha256": hashlib.sha256(conteudo).hexdigest(),
            "processado_em": datetime.now().astimezone().isoformat(timespec="seconds"),
        })
        visitadas.add(url)
        anterior = descobrir_anterior(soup, ano)
        if anterior and anterior not in visitadas and anterior not in fila:
            fila.append(anterior)
        print(f"{ano}: {len(linhas)} clubes ({origem})")

    # Só gravamos o resultado final se as oito temporadas estiverem presentes.
    anos_coletados = {int(l["temporada"]) for l in registros}
    if anos_coletados != ANOS:
        raise ValueError(f"Temporadas incompletas: {sorted(anos_coletados)}")
    registros.sort(key=lambda x: (int(x["temporada"]), int(x["posicao"])))
    # utf-8-sig facilita a abertura dos CSVs com acentos no Excel.
    with (BRUTOS / "classificacao_2018_2025.csv").open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=CAMPOS)
        writer.writeheader()
        writer.writerows(registros)
    with (BRUTOS / "fontes.csv").open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=list(fontes[0]))
        writer.writeheader()
        writer.writerows(sorted(fontes, key=lambda x: x["temporada"]))
    print(f"CSV bruto salvo: {len(registros)} linhas")


if __name__ == "__main__":
    # Os argumentos deixam o contato e a pausa configuráveis sem editar o código.
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--contact", required=True, help="Email ou URL para identificar o coletor")
    parser.add_argument("--pausa", type=float, default=5.0, help="Segundos mínimos entre requisições")
    args = parser.parse_args()
    if args.pausa < 5:
        parser.error("A pausa mínima deste projeto é de 5 segundos")
    coletar(args.contact, args.pausa)
