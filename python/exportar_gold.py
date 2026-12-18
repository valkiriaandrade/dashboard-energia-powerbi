"""
Exporta as views da camada gold do PostgreSQL (projeto sql-setor-eletrico-ons)
para um Excel com uma aba por tabela, que o Power BI lê sem problema de
separador decimal (CSV com ponto decimal costuma virar número errado no
Power BI em português).

Uso:
  pip install "psycopg[binary]" pandas openpyxl
  set PGPASSWORD=sua_senha
  python python/exportar_gold.py
"""
import os

import pandas as pd
import psycopg

CONSULTAS = {
    "dim_subsistema": "SELECT * FROM silver.dim_subsistema WHERE id_subsistema <> 'SIN' ORDER BY 1",
    "painel_mensal": "SELECT * FROM gold.painel_mensal ORDER BY mes, id_subsistema",
    "curtailment_usina_mes": """
        SELECT fonte, id_subsistema, id_estado, nom_usina, mes,
               round(geracao_mwh / 1000, 3)              AS geracao_gwh,
               round(corte_total_mwh / 1000, 3)          AS corte_gwh,
               round(corte_energetico_mwh / 1000, 3)     AS corte_energetico_gwh,
               round(corte_confiabilidade_mwh / 1000, 3) AS corte_confiabilidade_gwh,
               round(corte_eletrico_mwh / 1000, 3)       AS corte_eletrico_gwh
        FROM silver.curtailment_mensal ORDER BY mes, fonte, nom_usina""",
    "perfil_horario": "SELECT * FROM gold.perfil_horario_sin ORDER BY ano, hora",
    "expansao_capacidade": "SELECT * FROM gold.expansao_capacidade WHERE ano >= 2000 ORDER BY ano, fonte",
    # dados da CCEE (carregados com python/ingestao_ccee.py no projeto SQL)
    "preco_mensal": "SELECT * FROM gold.preco_mensal ORDER BY mes, id_subsistema",
    "gsf_mensal": "SELECT * FROM gold.gsf_aproximado ORDER BY mes, id_subsistema",
    # risco e portfólio (sql/05_risco_portfolio.sql no projeto SQL)
    "cenarios_mensais": "SELECT * FROM gold.cenarios_mensais ORDER BY mes",
    "portfolio_mensal": "SELECT * FROM gold.portfolio_mensal ORDER BY mes, carteira",
    "pde_capacidade": "SELECT * FROM gold.pde_capacidade_fonte ORDER BY ano, fonte",
    # curva de expectativa do PLD (sql/06_curva_expectativa.sql no projeto SQL)
    "curva_expectativa": "SELECT * FROM gold.curva_expectativa_atual ORDER BY mes_alvo",
    "backtest_curva": "SELECT * FROM gold.backtest_expectativa ORDER BY origem, mes_alvo",
}

SAIDA = os.path.join(os.path.dirname(__file__), "..", "dados", "energia_ons.xlsx")


def main():
    with psycopg.connect(
        host=os.getenv("PGHOST", "localhost"),
        port=int(os.getenv("PGPORT", "5433")),
        dbname=os.getenv("PGDATABASE", "ons"),
        user=os.getenv("PGUSER", "postgres"),
        password=os.getenv("PGPASSWORD"),
    ) as conn, pd.ExcelWriter(SAIDA) as excel:
        for aba, sql in CONSULTAS.items():
            with conn.cursor() as cur:
                cur.execute(sql)
                colunas = [c.name for c in cur.description]
                df = pd.DataFrame(cur.fetchall(), columns=colunas)
            for col in df.columns:
                if df[col].dtype == object and col not in ("fonte", "id_subsistema", "nome_subsistema", "id_estado", "nom_usina", "mes", "carteira", "origem", "mes_alvo", "pld_no_piso"):
                    df[col] = pd.to_numeric(df[col])
            for col in ("mes", "origem", "mes_alvo"):
                if col in df.columns:
                    df[col] = pd.to_datetime(df[col])
            if "pld_no_piso" in df.columns:
                df["pld_no_piso"] = df["pld_no_piso"].fillna(False).astype(bool)
            df.to_excel(excel, sheet_name=aba, index=False)
            print(f"{aba}: {len(df)} linhas")


if __name__ == "__main__":
    main()
