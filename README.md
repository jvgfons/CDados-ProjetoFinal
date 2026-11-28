# Análise do Brasileirão Série A de 2018 a 2025

Este é o trabalho final da disciplina de Ciência de Dados. Queríamos descobrir se as campanhas dos clubes na Série A podem ser separadas em grupos parecidos.

Analisamos as classificações finais de 2018 a 2025. Cada linha dos dados representa um clube em um ano. Por isso, um mesmo clube pode aparecer mais de uma vez.

## Participantes

- Douglas Sassaron Patroni
- João Vitor Gomes da Hora Fontes
- Jorge Henrique da Silva

## O que encontramos

Reunimos **160 campanhas**: 20 clubes em cada uma das 8 temporadas. Não encontramos linhas repetidas nem dados faltando. O K-Means separou as campanhas em **dois grupos**.

| Grupo | Campanhas | Média de pontos | Média de gols marcados | Média de gols sofridos | Aproveitamento médio |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1 | 102 | 43,67 | 38,77 | 49,59 | 38,30% |
| 2 | 58 | 66,00 | 56,43 | 37,41 | 57,89% |

O grupo 2 teve, em média, mais vitórias, mais gols marcados e menos gols sofridos. Esses grupos resumem resultados de temporadas que já terminaram. Eles não servem para prever jogos ou dizer o que causou o desempenho de um clube.

Os números completos estão em [conclusoes.md](resultados/conclusoes.md), [metricas.json](resultados/metricas.json) e [perfil_grupos.csv](resultados/perfil_grupos.csv).

## Como fizemos a coleta

Usamos as páginas da Wikipédia sobre a Série A. O programa começa na [página de 2025](https://pt.wikipedia.org/wiki/Campeonato_Brasileiro_de_Futebol_de_2025_-_S%C3%A9rie_A) e segue o link do ano anterior até chegar a 2018. Essa parte é o **crawler**. Depois, o **scraper** usa BeautifulSoup para ler a tabela de classificação de cada página.

De cada clube, pegamos posição, pontos, jogos, vitórias, empates, derrotas, gols marcados, gols sofridos e saldo de gols. A coleta foi feita em **28/11/2026**. Guardamos as páginas em `dados/html/` e as URLs e datas em [fontes.csv](dados/brutos/fontes.csv).

Antes de acessar o site, o programa consulta `robots.txt`. Ele se identifica com um contato no `User-Agent`, espera pelo menos cinco segundos entre os acessos e para se receber HTTP 403 ou 429. Não acessamos páginas que exigem login.

## Como preparamos os dados

O [CSV bruto](dados/brutos/classificacao_2018_2025.csv) guarda os dados como vieram das páginas. Com Pandas, transformamos os textos em números e conferimos se havia 20 clubes por ano, 38 jogos por clube e se as contas de jogos e gols fechavam. O [CSV tratado](dados/tratados/classificacao_2018_2025.csv) também traz gols por jogo, taxa de vitórias, aproveitamento e grupo.

Encontramos uma diferença na página de 2024. Para o Juventude, a Wikipédia mostrava 47 gols marcados e saldo de −12. A [tabela da CBF](https://www.cbf.com.br/futebol-brasileiro/tabelas/campeonato-brasileiro/serie-a/2024?documento=Documentos+Gerais) mostra 48 gols e saldo de −11. Mantivemos o CSV bruto como estava e anotamos as duas correções em [correcoes.csv](dados/brutos/correcoes.csv).

Em 2018, o Sport perdeu três pontos por uma punição, como informa a [nota da tabela](https://pt.wikipedia.org/wiki/Campeonato_Brasileiro_de_Futebol_de_2018_-_S%C3%A9rie_A). Mantivemos os 39 pontos publicados e registramos essa diferença na coluna `ajuste_pontos`.

## Como formamos os grupos

Escolhemos o K-Means porque os dados não tinham grupos definidos. Usamos três medidas: gols marcados por jogo, gols sofridos por jogo e proporção de vitórias. O `StandardScaler` coloca as medidas em escalas parecidas, para que uma delas não pese mais só por ter números maiores.

Testamos de dois a seis grupos. O melhor resultado pela **silhouette**, medida que indica a separação dos grupos, foi com dois grupos: **0,409**. O índice Davies–Bouldin foi **0,865**. Essas medidas avaliam os grupos formados; não são medidas de acerto de previsão.

### Gráficos

- [Gols marcados e sofridos por jogo](resultados/graficos/grupos_gols.png)
- [Médias de gols e aproveitamento por grupo](resultados/graficos/perfil_grupos.png)
- [Escolha da quantidade de grupos](resultados/graficos/escolha_k.png)
- [Clubes de cada grupo por temporada](resultados/graficos/grupos_por_temporada.png)

## Como executar

É preciso ter **Python 3.11 ou mais recente**. A internet é necessária para fazer uma nova coleta. Os dados já coletados estão no projeto, então também é possível rodar só a análise.

### Windows (PowerShell)

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe coletar.py --contact seu-email@exemplo.com
.\.venv\Scripts\python.exe analisar.py
```

### Linux ou macOS

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python coletar.py --contact seu-email@exemplo.com
python analisar.py
```

Troque `seu-email@exemplo.com` por um contato seu, como pede a [política da Wikimedia](https://foundation.wikimedia.org/wiki/Policy%3AWikimedia_Foundation_User-Agent_Policy/pt-br). Para usar os dados que já estão na pasta, instale as dependências e execute apenas `analisar.py`.

O `coletar.py` reutiliza as páginas HTML salvas. Para baixar novamente a página de um ano, apague apenas o HTML daquele ano. Os resultados podem mudar se a página tiver sido editada.

## Arquivos principais

| Arquivo | Para que serve |
| --- | --- |
| `coletar.py` | Acessa as páginas e cria o CSV bruto |
| `analisar.py` | Confere os dados, forma os grupos e gera gráficos |
| `requirements.txt` | Lista os pacotes Python necessários |
| `dados/brutos/` | Guarda os dados originais, as fontes e as correções |
| `dados/tratados/` | Guarda os dados limpos e os grupos |
| `resultados/` | Guarda as métricas, as conclusões e os gráficos |

## Limitações

Estudamos apenas a Série A entre 2018 e 2025. Os resultados dependem das três medidas escolhidas e mostram padrões dos dados, sem explicar suas causas. As páginas da Wikipédia podem mudar ou conter erros; por isso, guardamos os HTMLs e registramos a correção conferida na CBF. Um mesmo clube também pode aparecer em várias temporadas.
