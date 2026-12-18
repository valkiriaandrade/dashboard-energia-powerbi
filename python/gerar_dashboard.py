"""
Gera as páginas do relatório Power BI (formato PBIR, dentro do projeto .pbip)
a partir de código, e acrescenta ao modelo (TMDL) as medidas que os visuais usam.

O script é a fonte da verdade: a cada execução ele apaga as páginas de
energia_ons.Report/definition/pages e escreve tudo de novo. Ajustes feitos
à mão no Power BI Desktop se perdem na próxima execução; para mantê-los,
traga a mudança para cá.

Uso (com o Power BI Desktop FECHADO):
  python python/gerar_dashboard.py
Depois abra energia_ons.pbip.
"""
import json
import os
import re
import shutil

RAIZ = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
PAGINAS_DIR = os.path.join(RAIZ, "energia_ons.Report", "definition", "pages")
TABELAS_DIR = os.path.join(RAIZ, "energia_ons.SemanticModel", "definition", "tables")

SCHEMA_PAGINAS = "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/pagesMetadata/1.1.0/schema.json"
SCHEMA_PAGINA = "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/page/2.1.0/schema.json"
SCHEMA_VISUAL = "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/visualContainer/2.16.0/schema.json"

# cores do tema Energia SIN, fixas por fonte para o leitor não ter que reaprender a legenda
AZUL, VERMELHO, VERDE, LARANJA, ROXO, CINZA, AZUL_CLARO = (
    "#1F5A96", "#C0504D", "#2E9E6B", "#E8A33D", "#7A5195", "#5B6770", "#4FA3D9")
COR = {
    "Hidráulica": AZUL, "Térmica": VERMELHO, "Térmica fóssil": VERMELHO, "Eólica": VERDE,
    "Solar": LARANJA, "Biomassa": ROXO, "Nuclear": CINZA,
}

# ---------------------------------------------------------------------
# Modelo semântico
# ---------------------------------------------------------------------
R = '"R$ "#,0'          # reais sem casas decimais
MI = '"R$ "0.00" mi"'   # milhões de reais
MEDIDAS = {
    # nome: (expressão DAX, formato)  -- medidas que já existem no modelo são puladas
    # página 1
    "GW adicionados": ("DIVIDE ( [MW adicionados], 1000 )", '0.0 "GW"'),
    # página 2 (EAR e CMO são por subsistema: use com o filtro de subsistema)
    "EAR fim do mês %": ("DIVIDE ( AVERAGE ( painel_mensal[ear_pct_fim_mes] ), 100 )", "0%"),
    "CMO médio R$/MWh": ("AVERAGE ( painel_mensal[cmo_medio_rs_mwh] )", R),
    "Correlação EAR × CMO": (
        "VAR _t = FILTER ( painel_mensal, NOT ISBLANK ( painel_mensal[cmo_medio_rs_mwh] ) && NOT ISBLANK ( painel_mensal[ear_pct_fim_mes] ) ) "
        "VAR _mx = AVERAGEX ( _t, painel_mensal[ear_pct_fim_mes] ) "
        "VAR _my = AVERAGEX ( _t, painel_mensal[cmo_medio_rs_mwh] ) "
        "VAR _cov = SUMX ( _t, ( painel_mensal[ear_pct_fim_mes] - _mx ) * ( painel_mensal[cmo_medio_rs_mwh] - _my ) ) "
        "VAR _sx = SQRT ( SUMX ( _t, ( painel_mensal[ear_pct_fim_mes] - _mx ) ^ 2 ) ) "
        "VAR _sy = SQRT ( SUMX ( _t, ( painel_mensal[cmo_medio_rs_mwh] - _my ) ^ 2 ) ) "
        "RETURN DIVIDE ( _cov, _sx * _sy )", "0.00"),
    "CMO mediano com EAR abaixo de 30%": (
        "MEDIANX ( FILTER ( painel_mensal, NOT ISBLANK ( painel_mensal[ear_pct_fim_mes] ) && painel_mensal[ear_pct_fim_mes] < 30 "
        "&& NOT ISBLANK ( painel_mensal[cmo_medio_rs_mwh] ) ), painel_mensal[cmo_medio_rs_mwh] )", R),
    "CMO mediano com EAR acima de 70%": (
        "MEDIANX ( FILTER ( painel_mensal, painel_mensal[ear_pct_fim_mes] > 70 "
        "&& NOT ISBLANK ( painel_mensal[cmo_medio_rs_mwh] ) ), painel_mensal[cmo_medio_rs_mwh] )", R),
    # página 3
    "Corte GWh": ("SUM ( curtailment_usina_mes[corte_gwh] )", "#,0"),
    "Gerado GWh": ("SUM ( curtailment_usina_mes[geracao_gwh] )", "#,0"),
    "Geração possível GWh": ("[Gerado GWh] + [Corte GWh]", "#,0"),
    "% Corte": ("DIVIDE ( [Corte GWh], [Geração possível GWh] )", "0.0%"),
    "% Corte energético": ("DIVIDE ( SUM ( curtailment_usina_mes[corte_energetico_gwh] ), [Corte GWh] )", "0%"),
    "Corte TWh": ("DIVIDE ( [Corte GWh], 1000 )", '0.0 "TWh"'),
    # ranking entre todas as usinas, de qualquer fonte (por isso tira o filtro das duas colunas)
    "Ranking usina por corte": (
        "RANKX ( ALL ( curtailment_usina_mes[nom_usina], curtailment_usina_mes[fonte] ), [Corte GWh], , DESC, DENSE )", "0"),
    "Corte top 10 GWh": ("IF ( [Ranking usina por corte] <= 10, [Corte GWh] )", "#,0"),
    # página 4
    "Carga líquida GW": ("DIVIDE ( AVERAGE ( perfil_horario[carga_liquida_mw] ), 1000 )", "0.0"),
    "Rampa 16h-19h GW": (
        "DIVIDE ( CALCULATE ( AVERAGE ( perfil_horario[carga_liquida_mw] ), perfil_horario[hora] = 19 ) "
        "- CALCULATE ( AVERAGE ( perfil_horario[carga_liquida_mw] ), perfil_horario[hora] = 16 ), 1000 )", '0.0 "GW"'),
    "Meio-dia menos madrugada GW": (
        "DIVIDE ( CALCULATE ( AVERAGE ( perfil_horario[carga_liquida_mw] ), perfil_horario[hora] = 12 ) "
        "- CALCULATE ( AVERAGE ( perfil_horario[carga_liquida_mw] ), perfil_horario[hora] = 3 ), 1000 )",
        '+0.0 "GW";-0.0 "GW";0.0 "GW"'),
    # página 5
    "PLD médio R$/MWh": ("AVERAGE ( preco_mensal[pld_rs_mwh] )", R),
    "CMO médio (preço) R$/MWh": ("AVERAGE ( preco_mensal[cmo_medio_rs_mwh] )", R),
    "PLD SE R$/MWh": ('CALCULATE ( [PLD médio R$/MWh], preco_mensal[id_subsistema] = "SE" )', R),
    "CMO SE R$/MWh": ('CALCULATE ( [CMO médio (preço) R$/MWh], preco_mensal[id_subsistema] = "SE" )', R),
    "Meses com PLD no piso": (
        "CALCULATE ( DISTINCTCOUNT ( preco_mensal[mes] ), preco_mensal[pld_no_piso] = TRUE () )", '0 "meses"'),
    # soma antes de dividir: média de razões daria peso igual a subsistemas de tamanhos diferentes
    "GSF aproximado": ("DIVIDE ( SUM ( gsf_mensal[hidraulica_mwmed] ), SUM ( gsf_mensal[gf_mre_mwmed] ) )", "0.00"),
    # página 6
    "Resultado do mês R$ mi": ("SUM ( portfolio_mensal[resultado_rs_mi] )", MI),
    "Resultado médio mensal R$ mi": ("AVERAGEX ( VALUES ( portfolio_mensal[mes] ), [Resultado do mês R$ mi] )", MI),
    "Desvio padrão mensal R$ mi": ("STDEVX.S ( VALUES ( portfolio_mensal[mes] ), [Resultado do mês R$ mi] )", MI),
    # VaR 95% por simulação histórica: o resultado que só é pior em 5% dos meses
    "VaR 95% R$ mi": ("PERCENTILEX.INC ( VALUES ( portfolio_mensal[mes] ), [Resultado do mês R$ mi], 0.05 )", MI),
    "Desvio padrão juntas R$ mi": (
        'CALCULATE ( [Desvio padrão mensal R$ mi], portfolio_mensal[carteira] = "Hídrica + eólica" )', "0.00"),
    "Desvio padrão separadas R$ mi": (
        'CALCULATE ( [Desvio padrão mensal R$ mi], portfolio_mensal[carteira] = "Só eólica" ) '
        '+ CALCULATE ( [Desvio padrão mensal R$ mi], portfolio_mensal[carteira] = "Só hídrica" )', "0.00"),
    "Correlação vento × GSF": (
        "VAR _t = cenarios_mensais "
        "VAR _mx = AVERAGEX ( _t, cenarios_mensais[fc_potencial] ) "
        "VAR _my = AVERAGEX ( _t, cenarios_mensais[gsf] ) "
        "VAR _cov = SUMX ( _t, ( cenarios_mensais[fc_potencial] - _mx ) * ( cenarios_mensais[gsf] - _my ) ) "
        "VAR _sx = SQRT ( SUMX ( _t, ( cenarios_mensais[fc_potencial] - _mx ) ^ 2 ) ) "
        "VAR _sy = SQRT ( SUMX ( _t, ( cenarios_mensais[gsf] - _my ) ^ 2 ) ) "
        "RETURN DIVIDE ( _cov, _sx * _sy )", "0.00"),
    "GSF do cenário": ("AVERAGE ( cenarios_mensais[gsf] )", "0.00"),
    "Fator de capacidade eólico NE": ("AVERAGE ( cenarios_mensais[fc_potencial] )", "0.00"),
    "Expansão PDE 2025-2035 GW": (
        "CALCULATE ( SUM ( pde_capacidade[capacidade_gw] ), pde_capacidade[ano] = 2035 ) "
        "- CALCULATE ( SUM ( pde_capacidade[capacidade_gw] ), pde_capacidade[ano] = 2025 )", "0.0"),
    # página 7
    "PLD central R$/MWh": ("AVERAGE ( curva_expectativa[pld_central] )", R),
    "PLD cenário seco R$/MWh": ("AVERAGE ( curva_expectativa[pld_seco] )", R),
    "PLD cenário úmido R$/MWh": ("AVERAGE ( curva_expectativa[pld_umido] )", R),
    "Erro médio da curva R$/MWh": (
        "AVERAGEX ( backtest_curva, ABS ( backtest_curva[pld_central] - backtest_curva[pld_realizado] ) )", R),
    "Erro médio da persistência R$/MWh": (
        "AVERAGEX ( backtest_curva, ABS ( backtest_curva[pld_persistencia] - backtest_curva[pld_realizado] ) )", R),
    # calibração: em quantos % dos casos o PLD realizado caiu entre o cenário úmido e o seco
    "% dentro da faixa": (
        "DIVIDE ( COUNTROWS ( FILTER ( backtest_curva, backtest_curva[pld_realizado] >= backtest_curva[pld_umido] "
        "&& backtest_curva[pld_realizado] <= backtest_curva[pld_seco] ) ), COUNTROWS ( backtest_curva ) )", "0%"),
}
FORMATOS = {
    # medidas existentes cujo formato o painel quer diferente
    "Crescimento da carga %": "+0.0%;-0.0%;0.0%",
}


def formato_tmdl(formato):
    """No TMDL, um valor com aspas vai entre aspas e as aspas internas são dobradas."""
    if '"' in formato:
        return '"' + formato.replace('"', '""') + '"'
    return formato


def ler(caminho):
    with open(caminho, encoding="utf-8") as f:
        return f.read()


def escrever(caminho, texto):
    with open(caminho, "w", encoding="utf-8", newline="\n") as f:
        f.write(texto)


def atualizar_medidas():
    caminho = os.path.join(TABELAS_DIR, "_Medidas.tmdl")
    tmdl = ler(caminho)

    for nome, formato in FORMATOS.items():
        padrao = re.compile(r"(\tmeasure '" + re.escape(nome) + r"' = [^\n]*\n)\t\tformatString: [^\n]*\n")
        tmdl, n = padrao.subn(lambda m: m.group(1) + f"\t\tformatString: {formato_tmdl(formato)}\n", tmdl)
        if n != 1:
            raise SystemExit(f"Não achei a medida '{nome}' com formatString em _Medidas.tmdl")

    if "\tcolumn 'Coluna 1'" not in tmdl:
        raise SystemExit("Estrutura inesperada em _Medidas.tmdl (coluna 'Coluna 1' não encontrada)")
    novas = 0
    for nome, (dax, formato) in MEDIDAS.items():
        if f"measure '{nome}'" in tmdl:
            continue
        bloco = f"\tmeasure '{nome}' = {dax}\n\t\tformatString: {formato_tmdl(formato)}\n\n"
        # as medidas ficam antes da coluna oculta criada pelo "Inserir dados"
        tmdl = tmdl.replace("\tcolumn 'Coluna 1'", bloco + "\tcolumn 'Coluna 1'", 1)
        novas += 1

    escrever(caminho, tmdl)
    print(f"_Medidas: {novas} medidas novas")


def corrigir_tipos():
    """cmo_medio_rs_mwh entrou como texto (os primeiros anos não têm CMO, então o
    Power Query não detectou o tipo). Passa a coluna para número decimal."""
    caminho = os.path.join(TABELAS_DIR, "painel_mensal.tmdl")
    tmdl = ler(caminho)
    tmdl = tmdl.replace('{"cmo_medio_rs_mwh", type any}', '{"cmo_medio_rs_mwh", type number}')
    tmdl = tmdl.replace("\tcolumn cmo_medio_rs_mwh\n\t\tdataType: string", "\tcolumn cmo_medio_rs_mwh\n\t\tdataType: double")
    escrever(caminho, tmdl)

    # mes, origem e mes_alvo são datas no Excel e no modelo, mas o passo "Tipo Alterado"
    # do Power Query as convertia para inteiro; no refresh o modelo recusava a conversão.
    # O tipo passa a ser definido uma vez só, na origem: data.
    for arquivo in sorted(os.listdir(TABELAS_DIR)):
        if not arquivo.endswith(".tmdl"):
            continue
        caminho = os.path.join(TABELAS_DIR, arquivo)
        tmdl = ler(caminho)
        novo = re.sub(r'\{"(mes|origem|mes_alvo)", Int64\.Type\}', r'{"\1", type date}', tmdl)
        if novo != tmdl:
            escrever(caminho, novo)
            print(f"{arquivo}: colunas de mês agora são data no Power Query")


# ---------------------------------------------------------------------
# Blocos de construção do PBIR
# ---------------------------------------------------------------------
def lit(valor):
    """Literal no formato das expressões do Power BI."""
    if isinstance(valor, bool):
        texto = "true" if valor else "false"
    elif isinstance(valor, int):
        texto = f"{valor}L"
    elif isinstance(valor, float):
        texto = f"{valor}D"
    else:
        texto = "'" + str(valor).replace("'", "''") + "'"
    return {"expr": {"Literal": {"Value": texto}}}


def coluna(tabela, nome):
    return {"Column": {"Expression": {"SourceRef": {"Entity": tabela}}, "Property": nome}}


def medida(nome, tabela="_Medidas"):
    return {"Measure": {"Expression": {"SourceRef": {"Entity": tabela}}, "Property": nome}}


def projecao(campo, rotulo=None):
    tipo = next(iter(campo))
    tabela = campo[tipo]["Expression"]["SourceRef"]["Entity"]
    nome = campo[tipo]["Property"]
    p = {"field": campo, "queryRef": f"{tabela}.{nome}", "nativeQueryRef": nome}
    if rotulo:
        p["displayName"] = rotulo
    return p


def condicao_lista(tabela, nome, valores):
    return {
        "Version": 2,
        "From": [{"Name": "t", "Entity": tabela, "Type": 0}],
        "Where": [{"Condition": {"In": {
            "Expressions": [{"Column": {"Expression": {"SourceRef": {"Source": "t"}}, "Property": nome}}],
            "Values": [[lit(v)["expr"]] for v in valores],
        }}}],
    }


def filtro_lista(id_filtro, tabela, nome, valores):
    """Filtro de visual do tipo 'é um destes valores' (categórico)."""
    return {
        "name": id_filtro,
        "field": coluna(tabela, nome),
        "type": "Categorical",
        "filter": condicao_lista(tabela, nome, valores),
        "howCreated": "User",
    }


def anos(inicio, fim, id_filtro="f_anos"):
    return filtro_lista(id_filtro, "dCalendario", "Ano", list(range(inicio, fim + 1)))


def container(nome, pos, visual, filtros=None):
    x, y, w, h, z = pos
    v = {
        "$schema": SCHEMA_VISUAL,
        "name": nome,
        "position": {"x": x, "y": y, "z": z, "height": h, "width": w, "tabOrder": z},
        "visual": visual,
    }
    if filtros:
        v["filterConfig"] = {"filters": filtros}
    return v


def caixa_texto(nome, pos, texto, tamanho="20pt"):
    visual = {
        "visualType": "textbox",
        "objects": {"general": [{"properties": {"paragraphs": [{"textRuns": [{
            "value": texto,
            "textStyle": {"fontWeight": "bold", "fontFamily": "Segoe UI Semibold", "fontSize": tamanho, "color": "#1F2933"},
        }]}]}}]},
        "drillFilterOtherVisuals": True,
    }
    return container(nome, pos, visual)


def cartao(nome, pos, campo, rotulo, filtros=None):
    visual = {
        "visualType": "cardVisual",
        "query": {"queryState": {"Data": {"projections": [projecao(campo, rotulo)]}}},
        "drillFilterOtherVisuals": True,
    }
    return container(nome, pos, visual, filtros)


def segmentacao(nome, pos, campo, valor_inicial, tabela, coluna_nome):
    """Segmentação de dados (slicer) em lista suspensa, seleção única, já com um valor marcado."""
    visual = {
        "visualType": "slicer",
        "query": {"queryState": {"Values": {"projections": [projecao(campo)]}}},
        "objects": {
            "data": [{"properties": {"mode": lit("Dropdown")}}],
            "selection": [{"properties": {"singleSelect": lit(True)}}],
            "general": [{"properties": {"filter": {"filter": condicao_lista(tabela, coluna_nome, [valor_inicial])}}}],
        },
        "drillFilterOtherVisuals": True,
    }
    return container(nome, pos, visual)


def ordem(campo, direcao="Ascending"):
    return {"sort": [{"field": campo, "direction": direcao}], "isDefaultSort": True}


def cor_por_medida(pares):
    return [{
        "properties": {"fill": {"solid": {"color": lit(cor)}}},
        "selector": {"metadata": f"_Medidas.{m}"},
    } for m, cor in pares]


def cor_por_valor(campo_serie, pares):
    return [{
        "properties": {"fill": {"solid": {"color": lit(cor)}}},
        "selector": {"data": [{"scopeId": {"Comparison": {
            "ComparisonKind": 0, "Left": campo_serie, "Right": lit(valor)["expr"],
        }}}]},
    } for valor, cor in pares]


def legenda(posicao="Top"):
    return [{"properties": {"show": lit(True), "position": lit(posicao)}}]


def grafico(nome, pos, tipo, papeis, texto_titulo, filtros=None, ordenacao=None, objetos=None):
    """papeis: {'Category': [proj], 'Y': [proj, ...], 'Series': [proj], ...}"""
    query = {"queryState": {papel: {"projections": projs} for papel, projs in papeis.items()}}
    if ordenacao:
        query["sortDefinition"] = ordenacao
    visual = {
        "visualType": tipo,
        "query": query,
        "visualContainerObjects": {
            "title": [{"properties": {"show": lit(True), "text": lit(texto_titulo)}}],
            # o subtítulo automático só repete a legenda
            "subTitle": [{"properties": {"show": lit(False)}}],
        },
        "drillFilterOtherVisuals": True,
    }
    if objetos:
        visual["objects"] = objetos
    return container(nome, pos, visual, filtros)


# ---------------------------------------------------------------------
# Layout comum: título, fila de cartões, fila de gráficos (página de 1920 x 1080)
# ---------------------------------------------------------------------
MARGEM, LARGURA_UTIL = 40, 1840
CARTOES_Y, CARTOES_H = 100, 150
GRAFICOS_Y, GRAFICOS_H = 290, 760


def pos_cartao(i, n):
    w = (LARGURA_UTIL - (n - 1) * 40) / n
    return (MARGEM + i * (w + 40), CARTOES_Y, w, CARTOES_H, 10 + i)


def pos_graficos(proporcoes):
    """Divide a largura útil entre os gráficos, na proporção dada."""
    total, espaco = sum(proporcoes), 40
    livre = LARGURA_UTIL - espaco * (len(proporcoes) - 1)
    x, saida = MARGEM, []
    for i, p in enumerate(proporcoes):
        w = livre * p / total
        saida.append((x, GRAFICOS_Y, w, GRAFICOS_H, 20 + i))
        x += w + espaco
    return saida


def titulo_pagina(prefixo, texto):
    return caixa_texto(f"{prefixo}_titulo", (MARGEM, 20, 1400, 60, 0), texto)


def cartoes(prefixo, definicoes):
    """definicoes: lista de (medida, rótulo, filtros)"""
    n = len(definicoes)
    return [cartao(f"{prefixo}_cartao{i + 1}", pos_cartao(i, n), medida(m), rotulo, filtros)
            for i, (m, rotulo, filtros) in enumerate(definicoes)]


# ---------------------------------------------------------------------
# Páginas
# ---------------------------------------------------------------------
def pagina1():
    ano_2025 = [anos(2025, 2025, "f_ano2025")]
    visuais = [titulo_pagina("p1", "1. Matriz e expansão da oferta (SIN)")]
    visuais += cartoes("p1", [
        ("% Eólica + Solar", "Eólica + solar na geração (2025)", ano_2025),
        ("% Hidráulica", "Hidráulica na geração (2025)", ano_2025),
        ("GW adicionados", "Solar adicionada em 2024", [
            filtro_lista("f_exp_ano", "expansao_capacidade", "ano", [2024]),
            filtro_lista("f_exp_fonte", "expansao_capacidade", "fonte", ["Solar"]),
        ]),
        ("Crescimento da carga %", "Crescimento da carga (2025)", ano_2025),
    ])
    esq, dir_ = pos_graficos([1, 1])

    fontes = ["Hidráulica", "Térmica", "Eólica", "Solar"]
    ano = coluna("dCalendario", "Ano")
    visuais.append(grafico(
        "p1_participacao", esq, "hundredPercentStackedAreaChart",
        {"Category": [projecao(ano)], "Y": [projecao(medida(f"{f} GWh"), f) for f in fontes]},
        "Participação na geração (%)",
        filtros=[anos(2000, 2025)], ordenacao=ordem(ano),
        objetos={
            "dataPoint": cor_por_medida([(f"{f} GWh", COR[f]) for f in fontes]),
            "legend": legenda(),
            # eixo categórico: termina no último ano com dado, sem esticar até 2030
            "categoryAxis": [{"properties": {"axisType": lit("Categorical")}}],
        },
    ))

    ano_exp, fonte_exp = coluna("expansao_capacidade", "ano"), coluna("expansao_capacidade", "fonte")
    visuais.append(grafico(
        "p1_expansao", dir_, "columnChart",
        {"Category": [projecao(ano_exp)], "Series": [projecao(fonte_exp)],
         "Y": [projecao(medida("MW adicionados"), "MW adicionados")]},
        "Capacidade adicionada por ano (MW, unidades em operação)",
        filtros=[filtro_lista("f_anos_exp", "expansao_capacidade", "ano", list(range(2010, 2027)))],
        ordenacao=ordem(ano_exp),
        objetos={
            "dataPoint": cor_por_valor(fonte_exp, [(f, COR[f]) for f in
                                                   ["Biomassa", "Eólica", "Hidráulica", "Nuclear", "Solar", "Térmica fóssil"]]),
            "legend": legenda(),
        },
    ))
    return "pagina1_matriz", "1. Matriz e expansão", visuais


def pagina2():
    visuais = [
        titulo_pagina("p2", "2. Hidrologia e preço"),
        # EAR e CMO são por subsistema: somar ou tirar média entre subsistemas não faz sentido
        segmentacao("p2_subsistema", (1480, 15, 400, 75, 5), coluna("dim_subsistema", "nome_subsistema"),
                    "Sudeste/Centro-Oeste", "dim_subsistema", "nome_subsistema"),
    ]
    visuais += cartoes("p2", [
        ("Correlação EAR × CMO", "Correlação EAR × CMO", None),
        ("CMO mediano com EAR abaixo de 30%", "CMO mediano com EAR < 30%", None),
        ("CMO mediano com EAR acima de 70%", "CMO mediano com EAR > 70%", None),
    ])
    esq, dir_ = pos_graficos([2, 1])
    mes = coluna("painel_mensal", "mes")
    visuais.append(grafico(
        "p2_serie", esq, "lineChart",
        {"Category": [projecao(mes)],
         "Y": [projecao(medida("EAR fim do mês %"), "EAR (%)")],
         "Y2": [projecao(medida("CMO médio R$/MWh"), "CMO (R$/MWh)")]},
        "EAR × CMO mensal", filtros=[anos(2012, 2026)], ordenacao=ordem(mes),
        objetos={"dataPoint": cor_por_medida([("EAR fim do mês %", AZUL), ("CMO médio R$/MWh", VERMELHO)]),
                 "legend": legenda()},
    ))
    visuais.append(grafico(
        "p2_dispersao", dir_, "scatterChart",
        {"Category": [projecao(mes)],
         "X": [projecao(medida("EAR fim do mês %"), "EAR fim do mês")],
         "Y": [projecao(medida("CMO médio R$/MWh"), "CMO")]},
        "Cada ponto é um mês",
        objetos={"dataPoint": [{"properties": {"fill": {"solid": {"color": lit(AZUL)}}}}]},
    ))
    return "pagina2_hidrologia", "2. Hidrologia e preço", visuais


def pagina3():
    ano_2025 = [anos(2025, 2025, "f_ano2025")]
    visuais = [titulo_pagina("p3", "3. Curtailment de eólicas e solares")]
    visuais += cartoes("p3", [
        ("Corte TWh", "Energia cortada em 2025", ano_2025),
        ("% Corte", "Do que poderia ter sido gerado (2025)", ano_2025),
        ("% Corte energético", "Do corte foi por razão energética (2025)", ano_2025),
    ])
    esq, dir_ = pos_graficos([1, 1])
    mes, fonte = coluna("curtailment_usina_mes", "mes"), coluna("curtailment_usina_mes", "fonte")
    visuais.append(grafico(
        "p3_corte_mes", esq, "lineChart",
        {"Category": [projecao(mes)], "Series": [projecao(fonte)], "Y": [projecao(medida("% Corte"), "% de corte")]},
        "% de corte por mês", ordenacao=ordem(mes),
        objetos={"dataPoint": cor_por_valor(fonte, [("Eólica", VERDE), ("Solar", LARANJA)]), "legend": legenda()},
    ))
    usina = coluna("curtailment_usina_mes", "nom_usina")
    top10 = medida("Corte top 10 GWh")
    visuais.append(grafico(
        "p3_top10", dir_, "barChart",
        {"Category": [projecao(usina)], "Series": [projecao(fonte)], "Y": [projecao(top10, "Corte (GWh)")]},
        "Top 10 usinas por corte em 2025 (GWh)", filtros=ano_2025, ordenacao=ordem(top10, "Descending"),
        objetos={"dataPoint": cor_por_valor(fonte, [("Eólica", VERDE), ("Solar", LARANJA)]), "legend": legenda()},
    ))
    return "pagina3_curtailment", "3. Curtailment", visuais


def pagina4():
    def ano_perfil(a, id_filtro):
        return [filtro_lista(id_filtro, "perfil_horario", "ano", [a])]
    visuais = [titulo_pagina("p4", "4. Curva do pato: carga líquida do SIN por hora")]
    visuais += cartoes("p4", [
        ("Rampa 16h-19h GW", "Rampa 16h→19h em 2019", ano_perfil(2019, "f_2019")),
        ("Rampa 16h-19h GW", "Rampa 16h→19h em 2025", ano_perfil(2025, "f_2025")),
        ("Meio-dia menos madrugada GW", "Carga líquida às 12h menos às 3h (2025)", ano_perfil(2025, "f_2025")),
    ])
    hora, ano = coluna("perfil_horario", "hora"), coluna("perfil_horario", "ano")
    (inteiro,) = pos_graficos([1])
    visuais.append(grafico(
        "p4_curva", inteiro, "lineChart",
        {"Category": [projecao(hora)], "Series": [projecao(ano)],
         "Y": [projecao(medida("Carga líquida GW"), "GW médios")]},
        "Carga líquida = carga − solar − eólica (GW médios por hora do dia)",
        filtros=[filtro_lista("f_anos_perfil", "perfil_horario", "ano", [2019, 2023, 2025])],
        ordenacao=ordem(hora),
        objetos={"dataPoint": cor_por_valor(ano, [(2019, CINZA), (2023, AZUL_CLARO), (2025, AZUL)]),
                 "legend": legenda(),
                 "categoryAxis": [{"properties": {"axisType": lit("Categorical")}}]},
    ))
    return "pagina4_curva_pato", "4. Curva do pato", visuais


def pagina5():
    visuais = [titulo_pagina("p5", "5. Preço de liquidação e risco hidrológico (CCEE)")]
    visuais += cartoes("p5", [
        ("Meses com PLD no piso", "PLD no piso em 2023 (CMO ≈ 0)", [anos(2023, 2023, "f_ano2023")]),
        ("PLD SE R$/MWh", "PLD médio do Sudeste em 2025", [anos(2025, 2025, "f_ano2025")]),
        ("GSF aproximado", "GSF aproximado ago-out/2025",
         [filtro_lista("f_ago_out", "dCalendario", "AnoMes", ["2025-08", "2025-09", "2025-10"])]),
    ])
    esq, dir_ = pos_graficos([1, 1])
    mes = coluna("preco_mensal", "mes")
    visuais.append(grafico(
        "p5_cmo_pld", esq, "lineChart",
        {"Category": [projecao(mes)],
         "Y": [projecao(medida("CMO SE R$/MWh"), "CMO (ONS)"), projecao(medida("PLD SE R$/MWh"), "PLD (CCEE)")]},
        "Sudeste: CMO × PLD mensal (2021 sem PLD na API da CCEE)",
        filtros=[anos(2017, 2026)], ordenacao=ordem(mes),
        objetos={"dataPoint": cor_por_medida([("CMO SE R$/MWh", VERMELHO), ("PLD SE R$/MWh", AZUL)]),
                 "legend": legenda()},
    ))
    anomes = coluna("dCalendario", "AnoMes")
    visuais.append(grafico(
        "p5_gsf_pld", dir_, "lineClusteredColumnComboChart",
        {"Category": [projecao(anomes)],
         "Y": [projecao(medida("GSF aproximado"), "GSF aproximado")],
         "Y2": [projecao(medida("PLD SE R$/MWh"), "PLD SE (R$/MWh)")]},
        "GSF aproximado (barras) e PLD do Sudeste (linha)",
        filtros=[anos(2024, 2026)], ordenacao=ordem(anomes),
        # linha do preço em vermelho, como nas outras páginas, para não se confundir com as barras
        objetos={"dataPoint": cor_por_medida([("GSF aproximado", CINZA), ("PLD SE R$/MWh", VERMELHO)]),
                 "legend": legenda()},
    ))
    return "pagina5_preco_gsf", "5. PLD e GSF", visuais


def pagina6():
    visuais = [titulo_pagina("p6", "6. Risco e portfólio")]
    visuais += cartoes("p6", [
        ("Correlação vento × GSF", "Correlação vento NE × GSF (mensal)", None),
        ("Desvio padrão separadas R$ mi", "Desvio padrão das usinas separadas (R$ mi/mês)", None),
        ("Desvio padrão juntas R$ mi", "Desvio padrão das usinas juntas (R$ mi/mês)", None),
    ])
    esq, meio, dir_ = pos_graficos([1, 1, 1])
    carteira = coluna("portfolio_mensal", "carteira")
    visuais.append(grafico(
        "p6_var", esq, "clusteredColumnChart",
        {"Category": [projecao(carteira)],
         "Y": [projecao(medida("Resultado médio mensal R$ mi"), "Média mensal"),
               projecao(medida("VaR 95% R$ mi"), "VaR 95%")]},
        "Resultado médio × VaR 95% (R$ mi por mês)", ordenacao=ordem(medida("Resultado médio mensal R$ mi")),
        objetos={"dataPoint": cor_por_medida([("Resultado médio mensal R$ mi", AZUL), ("VaR 95% R$ mi", VERMELHO)]),
                 "legend": legenda()},
    ))
    visuais.append(grafico(
        "p6_hedge", meio, "scatterChart",
        {"Category": [projecao(coluna("cenarios_mensais", "mes"))],
         "X": [projecao(medida("GSF do cenário"), "GSF aproximado (SIN)")],
         "Y": [projecao(medida("Fator de capacidade eólico NE"), "Fator de capacidade eólico NE")]},
        "Hedge natural: vento × chuva (cada ponto é um mês)",
        objetos={"dataPoint": [{"properties": {"fill": {"solid": {"color": lit(VERDE)}}}}]},
    ))
    expansao = medida("Expansão PDE 2025-2035 GW")
    visuais.append(grafico(
        "p6_pde", dir_, "barChart",
        {"Category": [projecao(coluna("pde_capacidade", "fonte"))], "Y": [projecao(expansao, "GW adicionados")]},
        "PDE 2035 (EPE): GW adicionados de 2025 a 2035", ordenacao=ordem(expansao, "Descending"),
        objetos={"dataPoint": [{"properties": {"fill": {"solid": {"color": lit(AZUL)}}}}]},
    ))
    return "pagina6_risco", "6. Risco e portfólio", visuais


def pagina7():
    visuais = [titulo_pagina("p7", "7. Curva de expectativa do PLD (Sudeste)")]
    visuais += cartoes("p7", [
        ("PLD central R$/MWh", "PLD central médio nos próximos 12 meses", None),
        ("PLD cenário seco R$/MWh", "Cenário seco daqui a 12 meses (P90)",
         [filtro_lista("f_h12", "curva_expectativa", "horizonte", [12])]),
        ("% dentro da faixa", "Do PLD real caiu na faixa (1 a 3 meses, 2022-25)",
         [filtro_lista("f_h1a3", "backtest_curva", "horizonte", [1, 2, 3])]),
    ])
    esq, dir_ = pos_graficos([2, 1])
    anomes = coluna("dCalendario", "AnoMes")
    linhas = [("PLD SE R$/MWh", "PLD realizado", AZUL), ("PLD cenário úmido R$/MWh", "Úmido (P10)", AZUL_CLARO),
              ("PLD central R$/MWh", "Central (P50)", LARANJA), ("PLD cenário seco R$/MWh", "Seco (P90)", VERMELHO)]
    visuais.append(grafico(
        "p7_curva", esq, "lineChart",
        {"Category": [projecao(anomes)], "Y": [projecao(medida(m), r) for m, r, _ in linhas]},
        "PLD do Sudeste: histórico e expectativa para 12 meses (R$/MWh)",
        filtros=[anos(2024, 2027)], ordenacao=ordem(anomes),
        objetos={"dataPoint": cor_por_medida([(m, c) for m, _, c in linhas]), "legend": legenda()},
    ))
    horizonte = coluna("backtest_curva", "horizonte")
    visuais.append(grafico(
        "p7_backtest", dir_, "clusteredColumnChart",
        {"Category": [projecao(horizonte, "Meses à frente")],
         "Y": [projecao(medida("Erro médio da curva R$/MWh"), "Curva (P50)"),
               projecao(medida("Erro médio da persistência R$/MWh"), "Persistência")]},
        "Backtest 2022-2025: erro médio absoluto por antecedência (R$/MWh)", ordenacao=ordem(horizonte),
        objetos={"dataPoint": cor_por_medida([("Erro médio da curva R$/MWh", LARANJA),
                                              ("Erro médio da persistência R$/MWh", CINZA)]),
                 "legend": legenda(),
                 "categoryAxis": [{"properties": {"axisType": lit("Categorical")}}]},
    ))
    return "pagina7_expectativa", "7. Curva de expectativa", visuais


PAGINAS = [pagina1, pagina2, pagina3, pagina4, pagina5, pagina6, pagina7]


# ---------------------------------------------------------------------
def gravar_json(caminho, dados):
    os.makedirs(os.path.dirname(caminho), exist_ok=True)
    with open(caminho, "w", encoding="utf-8", newline="\n") as f:
        json.dump(dados, f, ensure_ascii=False, indent=2)
        f.write("\n")


def main():
    corrigir_tipos()
    atualizar_medidas()

    # o script é dono das páginas: recria a pasta inteira
    if os.path.isdir(PAGINAS_DIR):
        shutil.rmtree(PAGINAS_DIR)

    nomes = []
    for gerar in PAGINAS:
        nome, titulo, visuais = gerar()
        nomes.append(nome)
        pasta = os.path.join(PAGINAS_DIR, nome)
        gravar_json(os.path.join(pasta, "page.json"), {
            "$schema": SCHEMA_PAGINA,
            "name": nome,
            "displayName": titulo,
            "displayOption": "FitToPage",
            "height": 1080,
            "width": 1920,
        })
        for v in visuais:
            gravar_json(os.path.join(pasta, "visuals", v["name"], "visual.json"), v)
        print(f"{titulo}: {len(visuais)} visuais")

    gravar_json(os.path.join(PAGINAS_DIR, "pages.json"), {
        "$schema": SCHEMA_PAGINAS,
        "pageOrder": nomes,
        "activePageName": nomes[0],
    })


if __name__ == "__main__":
    main()
