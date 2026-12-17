CREATE EXTENSION IF NOT EXISTS vector;
CREATE TABLE IF NOT EXISTS chunks (id text PRIMARY KEY, meta jsonb NOT NULL, body text NOT NULL, digest text NOT NULL, embedding vector(384) NOT NULL);
CREATE TABLE IF NOT EXISTS balances (owner text, yr int, kind text, granted int, taken int, eligible boolean, PRIMARY KEY(owner,yr,kind));
CREATE TABLE IF NOT EXISTS tickets (id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, owner text NOT NULL, action uuid UNIQUE NOT NULL, category text NOT NULL, summary text NOT NULL, status text DEFAULT 'Open');
ALTER TABLE tickets ADD COLUMN IF NOT EXISTS created_at timestamptz;
ALTER TABLE tickets ALTER COLUMN created_at SET DEFAULT now();
CREATE INDEX IF NOT EXISTS tickets_owner ON tickets (owner,id DESC);
CREATE TABLE IF NOT EXISTS ticket_cancellations (
 ticket_id bigint PRIMARY KEY REFERENCES tickets(id), action uuid UNIQUE NOT NULL, cancelled_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS accounts (
 owner text PRIMARY KEY, name text NOT NULL, email text UNIQUE, password_hash text, muted boolean NOT NULL DEFAULT false
);
CREATE TABLE IF NOT EXISTS equipment (
 asset text PRIMARY KEY, owner text NOT NULL REFERENCES accounts, model text NOT NULL, kind text NOT NULL, warranty date
);
CREATE INDEX IF NOT EXISTS by_employee ON equipment(owner);
CREATE TABLE IF NOT EXISTS turns (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 owner text NOT NULL REFERENCES accounts, thread text NOT NULL, request text NOT NULL,
 digest text NOT NULL, answer jsonb NOT NULL, recorded timestamptz DEFAULT now(),
 UNIQUE(owner,thread,request)
);
CREATE INDEX IF NOT EXISTS recent_turns ON turns(owner,id DESC);
CREATE INDEX IF NOT EXISTS by_thread ON turns(owner,thread,id DESC);
GRANT SELECT ON accounts, chunks TO workspace;
GRANT UPDATE(muted) ON accounts TO workspace;
GRANT SELECT, INSERT ON turns TO workspace;
GRANT SELECT ON balances,equipment TO records;
GRANT SELECT(owner) ON accounts TO records;
GRANT SELECT,INSERT ON tickets,ticket_cancellations TO records;
GRANT UPDATE(status) ON tickets TO records;

