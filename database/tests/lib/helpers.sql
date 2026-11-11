\set ON_ERROR_STOP on
\set SHOW_CONTEXT never
\o /dev/null

CREATE TEMP TABLE test_results (
    id     serial PRIMARY KEY,
    label  text NOT NULL,
    passed boolean NOT NULL,
    detail text
);

CREATE FUNCTION pg_temp.record_result(p_label text, p_passed boolean, p_detail text DEFAULT NULL) RETURNS void
LANGUAGE plpgsql AS $$
BEGIN
    INSERT INTO test_results (label, passed, detail) VALUES (p_label, p_passed, p_detail);
    IF p_passed THEN
        RAISE NOTICE 'ok: %', p_label;
    ELSE
        RAISE WARNING 'fail: % (%)', p_label, p_detail;
    END IF;
END;
$$;

CREATE FUNCTION pg_temp.expect_error(p_label text, p_state text, p_sql text) RETURNS void
LANGUAGE plpgsql AS $$
DECLARE
    v_state   text;
    v_message text;
BEGIN
    BEGIN
        EXECUTE p_sql;
        RAISE EXCEPTION USING ERRCODE = 'P0099', MESSAGE = 'statement succeeded';
    EXCEPTION WHEN OTHERS THEN
        GET STACKED DIAGNOSTICS v_state = RETURNED_SQLSTATE, v_message = MESSAGE_TEXT;
    END;
    IF v_state = p_state THEN
        PERFORM pg_temp.record_result(p_label, true);
    ELSE
        PERFORM pg_temp.record_result(p_label, false, format('expected %s, got %s: %s', p_state, v_state, v_message));
    END IF;
END;
$$;

CREATE FUNCTION pg_temp.expect_constraint(p_label text, p_constraint text, p_sql text) RETURNS void
LANGUAGE plpgsql AS $$
DECLARE
    v_state      text;
    v_message    text;
    v_constraint text;
BEGIN
    BEGIN
        EXECUTE p_sql;
        RAISE EXCEPTION USING ERRCODE = 'P0099', MESSAGE = 'statement succeeded';
    EXCEPTION WHEN OTHERS THEN
        GET STACKED DIAGNOSTICS v_state = RETURNED_SQLSTATE, v_message = MESSAGE_TEXT, v_constraint = CONSTRAINT_NAME;
    END;
    IF v_constraint = p_constraint THEN
        PERFORM pg_temp.record_result(p_label, true);
    ELSE
        PERFORM pg_temp.record_result(p_label, false, format('expected violation of %s, got %s (%s): %s', p_constraint, coalesce(nullif(v_constraint, ''), 'no constraint'), v_state, v_message));
    END IF;
END;
$$;

CREATE FUNCTION pg_temp.expect_ok(p_label text, p_sql text) RETURNS void
LANGUAGE plpgsql AS $$
DECLARE
    v_state   text;
    v_message text;
BEGIN
    BEGIN
        EXECUTE p_sql;
    EXCEPTION WHEN OTHERS THEN
        GET STACKED DIAGNOSTICS v_state = RETURNED_SQLSTATE, v_message = MESSAGE_TEXT;
        PERFORM pg_temp.record_result(p_label, false, format('unexpected %s: %s', v_state, v_message));
        RETURN;
    END;
    PERFORM pg_temp.record_result(p_label, true);
END;
$$;

CREATE FUNCTION pg_temp.assert_true(p_label text, p_condition boolean) RETURNS void
LANGUAGE plpgsql AS $$
BEGIN
    IF p_condition IS TRUE THEN
        PERFORM pg_temp.record_result(p_label, true);
    ELSE
        PERFORM pg_temp.record_result(p_label, false, CASE WHEN p_condition IS NULL THEN 'condition is null' ELSE 'condition is false' END);
    END IF;
END;
$$;

CREATE FUNCTION pg_temp.finish() RETURNS void
LANGUAGE plpgsql AS $$
DECLARE
    v_passed integer;
    v_failed integer;
    v_labels text;
BEGIN
    SELECT count(*) FILTER (WHERE passed),
           count(*) FILTER (WHERE NOT passed),
           string_agg(label, '; ' ORDER BY id) FILTER (WHERE NOT passed)
    INTO v_passed, v_failed, v_labels
    FROM test_results;
    RAISE NOTICE 'summary: % passed, % failed', v_passed, v_failed;
    IF v_failed > 0 THEN
        RAISE EXCEPTION 'tests failed: %', v_labels;
    END IF;
END;
$$;
