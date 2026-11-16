CREATE EXTENSION IF NOT EXISTS vector;
CREATE OR REPLACE FUNCTION json_extract(document text, path text) RETURNS text
LANGUAGE SQL IMMUTABLE PARALLEL SAFE AS $$ SELECT document::jsonb #>> string_to_array(substr(path,3),'.') $$;
CREATE OR REPLACE FUNCTION json_each(document text) RETURNS TABLE(value text)
LANGUAGE SQL IMMUTABLE PARALLEL SAFE AS $$ SELECT jsonb_array_elements_text(document::jsonb) $$;
CREATE OR REPLACE FUNCTION instr(document text, needle text) RETURNS integer
LANGUAGE SQL IMMUTABLE PARALLEL SAFE AS $$ SELECT strpos(document,needle) $$;
CREATE OR REPLACE FUNCTION unixepoch(value text) RETURNS double precision
LANGUAGE SQL STABLE PARALLEL SAFE AS $$ SELECT EXTRACT(EPOCH FROM value::timestamptz)::double precision $$;
