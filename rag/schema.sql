-- Passages des avis BOAMP (client B). Base distincte de celle du client A (règle 5 de CLAUDE.md).
-- Non destructif : relancer ne supprime rien. Les passages sont synchronisés par rag.ingest.
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS rag_passages (
    passage_id     text PRIMARY KEY,         -- « idweb#ordre »
    idweb          text NOT NULL,            -- avis source
    ordre          integer NOT NULL,
    acheteur       text NOT NULL,
    objet          text NOT NULL,
    secteur        text NOT NULL,
    procedure      text NOT NULL,
    departements   text[] NOT NULL,          -- filtre
    date_parution  date,                     -- filtre
    date_limite    date,                     -- filtre
    url_avis       text NOT NULL,
    header         text NOT NULL,
    texte          text NOT NULL,
    tokens_est     integer NOT NULL,         -- estimation (caractères / 2,8), pas le décompte facturé
    content_hash   text NOT NULL,            -- SHA-256 du texte embeddé (en-tête + corps)
    -- Textes repliés (minuscules, sans accents), calculés par app.exercises.text.fold.
    objet_fold     text NOT NULL,
    acheteur_fold  text NOT NULL,
    texte_fold     text NOT NULL,
    tsv            tsvector GENERATED ALWAYS AS (
        setweight(to_tsvector('french', objet_fold), 'A')
        || setweight(to_tsvector('french', acheteur_fold), 'B')
        || setweight(to_tsvector('french', texte_fold), 'C')
    ) STORED,
    embedding      vector(1024),             -- mistral-embed, NULL tant que non embeddé
    embedding_hash text,                     -- content_hash au moment de l'embedding
    embedding_model text
);
CREATE INDEX IF NOT EXISTS rag_passages_tsv_idx ON rag_passages USING gin (tsv);
CREATE INDEX IF NOT EXISTS rag_passages_idweb_idx ON rag_passages (idweb);
CREATE INDEX IF NOT EXISTS rag_passages_deps_idx ON rag_passages USING gin (departements);
CREATE INDEX IF NOT EXISTS rag_passages_date_idx ON rag_passages (date_parution);
-- Pas d'index vectoriel : quelques centaines de lignes, le scan exact suffit (à revoir si le
-- corpus dépasse quelques dizaines de milliers de passages).
