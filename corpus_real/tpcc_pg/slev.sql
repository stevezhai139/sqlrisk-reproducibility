-- SOURCE: HammerDB pgoltp.tcl (TPC-C PostgreSQL stored procedures, modern PROCEDURE set)
-- URL: https://raw.githubusercontent.com/TPC-Council/HammerDB/master/src/postgresql/pgoltp.tcl
-- LICENSE: GPL-3.0 (HammerDB upstream) — retained for attribution; analysis-only use
-- RETRIEVED: 2026-09-01
-- GROUND_TRUTH: unknown (real-world exploratory corpus; no constructed labels)
CREATE OR REPLACE PROCEDURE SLEV (
                st_w_id			IN INTEGER,
                st_d_id			IN INTEGER,
                threshold		IN INTEGER,
                stock_count		INOUT INTEGER )
                AS $$
                BEGIN
                SELECT COUNT(DISTINCT (s_i_id)) INTO stock_count
                FROM order_line, stock, district
                WHERE ol_w_id = st_w_id
                AND ol_d_id = st_d_id
                AND d_w_id=st_w_id
                AND d_id=st_d_id
                AND (ol_o_id < d_next_o_id)
                AND ol_o_id >= (d_next_o_id - 20)
                AND s_w_id = st_w_id
                AND s_i_id = ol_i_id
                AND s_quantity < threshold;
                END;
                $$
            LANGUAGE 'plpgsql';
