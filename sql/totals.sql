-- Row counts and amount totals per file, raw against processed.
-- An amount counts when it looks like a plain number: digits with an optional
-- leading sign and at most one decimal point. Anything else adds nothing.
WITH amounts AS (
    SELECT 'raw' AS side, file_source, file_date, amount FROM raw
    UNION ALL
    SELECT 'processed', file_source, file_date, amount FROM processed
),
parsed AS (
    SELECT
        side,
        file_source,
        file_date,
        CASE
            WHEN amount GLOB '*[0-9]*'
             AND amount NOT GLOB '*[^0-9.+-]*'
             AND amount NOT GLOB '?*[+-]*'
             AND amount NOT GLOB '*.*.*'
            THEN CAST(amount AS REAL)
        END AS value
    FROM amounts
),
per_file AS (
    SELECT
        side,
        file_source,
        file_date,
        COUNT(*) AS row_count,
        COALESCE(SUM(value), 0) AS amount_total
    FROM parsed
    GROUP BY side, file_source, file_date
)
SELECT
    r.file_source,
    r.file_date,
    r.row_count AS raw_rows,
    COALESCE(p.row_count, 0) AS processed_rows,
    r.amount_total AS raw_total,
    COALESCE(p.amount_total, 0) AS processed_total
FROM per_file AS r
LEFT JOIN per_file AS p
    ON p.side = 'processed'
   AND p.file_source = r.file_source
   AND p.file_date = r.file_date
WHERE r.side = 'raw'
ORDER BY r.file_date, r.file_source;
