import os

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

pool = ConnectionPool(os.environ['DATABASE_URL'], kwargs={'autocommit': True, 'row_factory': dict_row}, open=True)


def q(sql, params=()):
    with pool.connection() as conn:
        cur = conn.execute(sql, params)
        if cur.description:
            return cur.fetchall()
        return []


SCHEMA = '''
create table if not exists requests (request_id text primary key, dialog_id text, space text, user_id text,
    text text, status text, error text, answer text, versions jsonb, trace jsonb, metrics jsonb,
    created_at timestamptz default now());
create unique index if not exists one_running on requests (dialog_id) where status = 'running';
create table if not exists messages (id bigserial primary key, dialog_id text, role text, content text);
create table if not exists memories (memory_id text primary key, space text, user_id text, key text, value text,
    deleted boolean default false, unique (space, user_id, key));
create table if not exists proposals (proposal_id text primary key, space text, user_id text, dialog_id text,
    body jsonb, status text, ticket_id text, created_at timestamptz default now());
create table if not exists documents (document_id text, version int, title text, text text, status text,
    source_kind text, primary key (document_id, version));
'''
