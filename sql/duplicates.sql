-- Repeated transaction IDs per file: every repeat after the first counts.
-- Blank IDs are left to the missing values check.
SELECT
    file_source,
    file_date,
    SUM(copies - 1) AS rows_failed
FROM (
    SELECT file_source, file_date, transaction_id, COUNT(*) AS copies
    FROM raw
    WHERE TRIM(transaction_id) <> ''
    GROUP BY file_source, file_date, transaction_id
)
GROUP BY file_source, file_date
HAVING SUM(copies - 1) > 0
ORDER BY file_date, file_source;
