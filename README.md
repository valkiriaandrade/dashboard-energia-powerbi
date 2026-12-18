# Painel Power BI: matriz, preço e curtailment no SIN

Painel em Power BI construído sobre a camada gold do projeto [sql-setor-eletrico-ons](https://github.com/valkiriaandrade/sql-setor-eletrico-ons), com dados abertos do ONS (2000 a 2026) e da CCEE (PLD e garantia física) e da EPE (Plano Decenal 2035).
Ele responde, em sete páginas, às perguntas que um time de preços e estudos energéticos faz toda semana: como a oferta está mudando, como a hidrologia mexe no preço, quanto de renovável está sendo cortado, o que a solar fez com a ponta, como o preço de liquidação e o risco hidrológico se comportam, quanto risco cada carteira de usinas carrega e o que esperar do PLD nos próximos 12 meses.

O relatório é mantido como código: as sete páginas e as medidas são geradas por um script Python no formato de projeto do Power BI (.pbip). A explicação detalhada das análises por trás de cada página está em [ANALISES.md](https://github.com/valkiriaandrade/sql-setor-eletrico-ons/blob/main/ANALISES.md), no projeto SQL.

## Páginas

### 1. Matriz e expansão da oferta
Participação de cada fonte na geração, capacidade adicionada por ano e crescimento da carga.
![Página 1](img/pagina1_matriz.png)

### 2. Hidrologia e preço
EAR do fim do mês contra CMO médio, com filtro de subsistema. Com EAR abaixo de 30% o CMO mediano do Sudeste foi R$ 335/MWh; acima de 70%, R$ 25/MWh.
![Página 2](img/pagina2_hidrologia_preco.png)

### 3. Curtailment de eólicas e solares
Percentual de corte por mês, razão do corte (energética, confiabilidade, externa) e ranking de usinas, com filtros de fonte, subsistema, estado e ano.
![Página 3](img/pagina3_curtailment.png)

### 4. Curva do pato
Carga líquida (carga − solar − eólica) por hora do dia, comparando anos. A rampa entre 16h e 19h passou de 1,1 GW em 2019 para 13,9 GW em 2025.
![Página 4](img/pagina4_curva_do_pato.png)

### 5. Preço de liquidação e risco hidrológico (CCEE)
CMO (ONS) contra PLD (CCEE) e GSF aproximado (geração hidráulica ÷ garantia física do MRE). Em 2023 o CMO ficou perto de zero, mas o PLD ficou 8 meses no piso de R$ 69/MWh. De agosto a outubro de 2025 o GSF aproximado caiu para 0,63 com o PLD do Sudeste acima de R$ 250/MWh.
![Página 5](img/pagina5_preco_gsf.png)

### 6. Risco e portfólio
Três carteiras hipotéticas (só eólica no Nordeste, só hídrica no MRE, as duas juntas), com contrato entregue no Sudeste, avaliadas mês a mês de out/2023 a out/2026 com PLD, GSF, vento e corte reais. O vento do Nordeste e o GSF têm correlação de −0,68 (hedge natural): juntas, as usinas têm desvio padrão de R$ 2,56 mi/mês, contra R$ 4,57 mi somando os riscos separados. Mostra também resultado médio × VaR 95% e a expansão prevista no PDE 2035.
![Página 6](img/pagina6_risco_portfolio.png)

### 7. Curva de expectativa do PLD
A curva forward de mercado não é dado aberto, então esta página mostra uma curva de expectativa própria para o PLD do Sudeste: o armazenamento anda como andou em cada ano do histórico, e o preço reage ao armazenamento como reagiu desde 2017. Mostra os cenários úmido, central e seco e o teste contra o passado: de 1 a 3 meses à frente, o PLD real caiu dentro da faixa em 82% dos casos, mas a linha central errou um pouco mais que simplesmente repetir o último preço.
![Página 7](img/pagina7_curva_expectativa.png)

## Modelo de dados

Esquema estrela (star schema):

| Tabela | Tipo | Grão | Origem |
|--------|------|------|--------|
| `dCalendario` | dimensão | dia | DAX (`CALENDAR`) |
| `dim_subsistema` | dimensão | subsistema | silver.dim_subsistema |
| `painel_mensal` | fato | subsistema × mês | gold.painel_mensal |
| `curtailment_usina_mes` | fato | usina × mês | silver.curtailment_mensal |
| `perfil_horario` | fato | ano × hora (SIN) | gold.perfil_horario_sin |
| `expansao_capacidade` | fato | ano × fonte | gold.expansao_capacidade |
| `preco_mensal` | fato | subsistema × mês | gold.preco_mensal (CMO do ONS + PLD da CCEE) |
| `gsf_mensal` | fato | subsistema × mês | gold.gsf_aproximado |
| `cenarios_mensais` | fato | mês | gold.cenarios_mensais (PLD SE/NE, GSF, vento, corte) |
| `portfolio_mensal` | fato | carteira × mês | gold.portfolio_mensal |
| `pde_capacidade` | fato (solta) | ano × fonte | gold.pde_capacidade_fonte (EPE) |
| `curva_expectativa` | fato | mês à frente | gold.curva_expectativa_atual |
| `backtest_curva` | fato (solta) | origem × mês à frente | gold.backtest_expectativa |

Relacionamentos (um para muitos, filtro em direção única):
- `dCalendario[Date]` → `painel_mensal[mes]`, `curtailment_usina_mes[mes]`, `preco_mensal[mes]`, `gsf_mensal[mes]`, `cenarios_mensais[mes]`, `portfolio_mensal[mes]` e `curva_expectativa[mes_alvo]`
- `dim_subsistema[id_subsistema]` → `painel_mensal[id_subsistema]`, `curtailment_usina_mes[id_subsistema]`, `preco_mensal[id_subsistema]` e `gsf_mensal[id_subsistema]`

As medidas estão em [`dax/medidas.dax`](dax/medidas.dax): participação por fonte, crescimento da carga com `SAMEPERIODLASTYEAR`, % de corte, corte acumulado no ano com `TOTALYTD`, ranking de usinas com `RANKX`, rampa de carga líquida com `CALCULATE`, spread PLD − CMO, meses no piso, GSF aproximado e, na página 6, VaR e CVaR 95% com `PERCENTILEX.INC`, coeficiente de variação e correlação de Pearson escrita em DAX; na página 7, erro do backtest e % dentro da faixa.

## Como abrir

1. Clone o repositório em `C:\dados\dashboard-energia-powerbi`. Se usar outra pasta, troque o caminho do Excel em **Transformar dados > Configurações da fonte de dados**.
2. Abra `energia_ons.pbip` no Power BI Desktop e clique em **Atualizar**.

Para atualizar o Excel a partir do banco do projeto SQL:

```bat
pip install "psycopg[binary]" pandas openpyxl
set PGPASSWORD=sua_senha
python python/exportar_gold.py
```

Para recriar as páginas e as medidas depois de mudar o script (com o Power BI Desktop fechado):

```bat
python python/gerar_dashboard.py
```

Alternativa sem Excel: **Obter dados > Banco de dados PostgreSQL**, servidor `localhost:5433`, banco `ons`, e escolha as views das camadas silver e gold.

## Como foi construído

**Fluxo.** PostgreSQL (camada gold) → `python/exportar_gold.py` → `dados/energia_ons.xlsx` (uma aba por tabela) → Power Query → modelo estrela → medidas DAX → sete páginas.

**Por que Excel, e não CSV.** O Excel guarda o tipo de cada coluna (data é data, número é número) e não depende de separador decimal nem de codificação de texto. Num Windows em português, um CSV com "223.46" pode virar 22346, e "Hidráulica" pode chegar como "HidrÃ¡ulica". Um arquivo com doze abas também é uma conexão só.

**Relatório como código.** O projeto está salvo no formato .pbip:
- o relatório fica em JSON (PBIR), em `energia_ons.Report/definition/pages`;
- o modelo semântico fica em texto (TMDL), em `energia_ons.SemanticModel/definition`.

`python/gerar_dashboard.py` é a fonte da verdade do relatório. Ele recria as sete páginas a cada execução e acrescenta ao modelo as medidas que os visuais usam: 53 no total, contando as de `dax/medidas.dax`. Por isso o painel pode ser versionado, revisado linha a linha e reproduzido sem refazer cliques. As cores são fixas por fonte em todas as páginas (hidráulica azul, eólica verde, solar laranja, térmica vermelha), para o leitor não ter que reaprender a legenda.

**Um problema real e como foi resolvido.** Na primeira atualização, uma tabela falhou com "conversão não suportada" e todas as outras apareceram como "operação cancelada". As canceladas eram só efeito em cascata: o Power BI aborta a atualização inteira quando uma tabela falha.

A causa era um desvio de esquema (schema drift) na coluna de mês, que tinha três tipos ao longo do caminho:
- data no Excel;
- inteiro no passo "Tipo Alterado" do Power Query;
- data de novo no modelo.

A correção foi definir o tipo uma vez só, na origem (`type date`), em 10 colunas de 8 tabelas. A regra entrou no script, para não voltar.

**Validação.** Depois de corrigido, o resultado foi conferido no motor do Power BI, e não só no visual:
- as tabelas de sistema (DMV `$SYSTEM.TMSCHEMA_PARTITIONS`) mostraram as 14 partições carregadas sem erro;
- consultas DAX (`EVALUATE ROW(...)`) com os 18 números dos cartões bateram com os resultados do projeto SQL.

## Cuidados

- EAR, ENA e CMO são por subsistema: use o filtro de subsistema na página 2 (somar porcentagens de subsistemas diferentes não faz sentido).
- CMO não é PLD: o PLD tem piso e teto regulatórios e, desde 2021, vem do modelo horário. A página 5 mostra os dois lado a lado. Não há PLD de 2021 nos dados (a API da CCEE não tem esse ano).
- O GSF da página 5 é uma aproximação (a geração hidráulica do ONS inclui usinas fora do MRE). O oficial é publicado pela CCEE.
- A geração solar e a carga mudam de patamar em 2023 (inclusão da geração distribuída nas séries do ONS).
- As carteiras da página 6 são hipotéticas (premissas em gold.premissas_portfolio) e cobrem só 37 meses: o VaR mensal é ilustrativo, não um número para decisão.
- A curva da página 7 é um modelo estatístico com dados abertos, não a curva forward de mercado (BBCE). Serve para comparar com ela.
- 2026 vai até a data da última atualização do ONS, então o ano está incompleto.

## Fonte

Dados abertos do ONS: <https://dados.ons.org.br>.
Dados abertos da CCEE: <https://dadosabertos.ccee.org.br>.
Plano Decenal de Expansão de Energia 2035 (EPE): <https://www.epe.gov.br>.
