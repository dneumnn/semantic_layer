###############################################################################
#
# Dieses Skript nutzt DuckDB als In-Memory-Engine. 
# Es bereinigt Leerzeichen (TRIM), vereinheitlicht Gross-/Kleinschreibung (UPPER), 
# wandelt Strings in saubere SQL-Datentypen (DATE, TIMESTAMP, DECIMAL) um und 
# schreibt die normalisierten Dimensionen und Fakten direkt als Snappy-komprimierte 
# Parquet-Dateien nach s3://silver/.
#
###############################################################################
import duckdb


def get_duckdb_s3_connection() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(database=":memory:")
    con.execute("INSTALL httpfs; LOAD httpfs;")
    con.execute("""
        CREATE SECRET rustfs_secret (
            TYPE s3,
            KEY_ID 'stackitadmin',
            SECRET 'stackitsecret123',
            REGION 'eu01',
            ENDPOINT 'localhost:9000',
            URL_STYLE 'path',
            USE_SSL false
        );
    """)
    return con


def main():
    con = get_duckdb_s3_connection()

    # 1. Dimension: Service Centers bereinigen
    con.execute("""
        COPY (
            SELECT
                TRIM(center_id) AS center_id,
                TRIM(center_name) AS center_name,
                UPPER(TRIM(country_code)) AS country_code,
                TRIM(region) AS region
            FROM read_csv('s3://bronze/service_centers.csv', delim=';', header=true)
        ) TO 's3://silver/dim_service_centers.parquet' (FORMAT PARQUET, COMPRESSION 'SNAPPY');
    """)
    print("Erstellt: s3://silver/dim_service_centers.parquet")

    # 2. Dimension: Employers bereinigen & Typisieren
    con.execute("""
        COPY (
            SELECT
                TRIM(employer_id) AS employer_id,
                TRIM(full_name) AS full_name,
                TRIM(service_center_id) AS service_center_id,
                CAST(hire_date AS DATE) AS hire_date
            FROM read_csv('s3://bronze/employers.csv', delim=';', header=true)
        ) TO 's3://silver/dim_employers.parquet' (FORMAT PARQUET, COMPRESSION 'SNAPPY');
    """)
    print("Erstellt: s3://silver/dim_employers.parquet")

    # 3. Dimension: Products bereinigen & Preis als DECIMAL casten
    con.execute("""
        COPY (
            SELECT
                TRIM(product_id) AS product_id,
                TRIM(product_name) AS product_name,
                TRIM(category) AS category,
                CAST(unit_price_eur AS DECIMAL(10, 2)) AS unit_price_eur
            FROM read_csv('s3://bronze/products.csv', delim=';', header=true)
        ) TO 's3://silver/dim_products.parquet' (FORMAT PARQUET, COMPRESSION 'SNAPPY');
    """)
    print("Erstellt: s3://silver/dim_products.parquet")

    # 4. Fakten: Orders normalisieren & Gesamtbetrag berechnen
    con.execute("""
        COPY (
            SELECT
                TRIM(o.order_id) AS order_id,
                TRIM(o.employer_id) AS employer_id,
                TRIM(o.product_id) AS product_id,
                CAST(o.quantity AS INTEGER) AS quantity,
                CAST(p.unit_price_eur AS DECIMAL(10, 2)) AS unit_price_eur,
                CAST(o.quantity AS INTEGER) * CAST(p.unit_price_eur AS DECIMAL(10, 2)) AS total_amount_eur,
                CAST(o.order_timestamp AS TIMESTAMP) AS order_timestamp,
                UPPER(TRIM(o.status)) AS status
            FROM read_csv('s3://bronze/orders.csv', delim=';', header=true) o
            LEFT JOIN read_csv('s3://bronze/products.csv', delim=';', header=true) p
                ON TRIM(o.product_id) = TRIM(p.product_id)
        ) TO 's3://silver/fact_orders.parquet' (FORMAT PARQUET, COMPRESSION 'SNAPPY');
    """)
    print("Erstellt: s3://silver/fact_orders.parquet")


if __name__ == "__main__":
    main()
