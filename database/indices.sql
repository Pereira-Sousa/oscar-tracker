-- ============================================================================
-- PROJETO OSCAR TRACKER (IMD0401 - Banco de Dados - UFRN)
-- ÍNDICES DE PERFORMANCE E OTIMIZAÇÃO (PostgreSQL 16)
--
-- Projetados especificamente para suportar as consultas do catálogo de funções:
--   C1: consultar_linha_do_tempo
--   C2: obter_ficha_tecnica_filme
--   C3: listar_radar_por_categoria
--   C4: listar_opcoes_de_filtro
--
-- Nota sobre não-redundância (prefixo à esquerda em B-Tree):
--   Não são criados índices extras em disponibilidade(tmdb_id),
--   candidatura(tmdb_id) nem filme(imdb_id), pois:
--   - disponibilidade PK (tmdb_id, provider_id, modalidade) já indexa tmdb_id;
--   - candidatura PK (tmdb_id, id_categoria, seq_candidatura) já indexa tmdb_id;
--   - filme.imdb_id possui restrição UNIQUE, que já cria índice B-Tree único.
-- ============================================================================

-- ----------------------------------------------------------------------------
-- ÍNDICES PARA CONSULTA C1 (consultar_linha_do_tempo) e C4 (listar_opcoes_de_filtro)
-- ----------------------------------------------------------------------------

-- Ordenação padrão pelo Oscar Buzz Score (com desempate por popularidade) na edição
CREATE INDEX idx_filme_edicao_buzz
    ON filme (ano_edicao, oscar_buzz_score DESC, popularidade DESC);

-- Ordenação cronológica por data de estreia e filtro por status derivado (LANCADO/FUTURO)
CREATE INDEX idx_filme_edicao_release
    ON filme (ano_edicao, release_date ASC);

-- Ordenação alternativa por popularidade na edição
CREATE INDEX idx_filme_edicao_popularidade
    ON filme (ano_edicao, popularidade DESC);

-- Filtro por plataforma e modalidade em C1 (EXISTS) e listagem de plataformas ativas em C4
-- (incluir tmdb_id favorece Index-Only Scan no join/EXISTS)
CREATE INDEX idx_disponibilidade_provider_mod
    ON disponibilidade (provider_id, modalidade, tmdb_id);

-- Filtro por gênero em C1 (EXISTS) e listagem de gêneros com filmes na edição em C4
CREATE INDEX idx_filme_genero_genero
    ON filme_genero (id_genero, tmdb_id);

-- ----------------------------------------------------------------------------
-- ÍNDICES PARA CONSULTA C2 (obter_ficha_tecnica_filme)
-- ----------------------------------------------------------------------------

-- Busca de créditos do filme filtrando por função (ELENCO vs equipe) e ordenando elenco
CREATE INDEX idx_credito_filme_funcao_ordem
    ON credito (tmdb_id, funcao, ordem_elenco ASC NULLS LAST);

-- ----------------------------------------------------------------------------
-- ÍNDICES PARA CONSULTA C3 (listar_radar_por_categoria) e INTEGRIDADE (FK)
-- ----------------------------------------------------------------------------

-- Busca de candidaturas por categoria e status competitivo (e filtro por categoria em C1)
CREATE INDEX idx_candidatura_cat_status
    ON candidatura (id_categoria, status, tmdb_id);

-- Índice parcial para acelerar validação de FK (ON DELETE RESTRICT) e buscas por profissional
CREATE INDEX idx_candidatura_profissional
    ON candidatura (tmdb_person_id)
    WHERE tmdb_person_id IS NOT NULL;
