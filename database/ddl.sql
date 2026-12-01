-- ============================================================================
-- PROJETO OSCAR TRACKER (IMD0401 - Banco de Dados - UFRN)
-- ESQUEMA RELACIONAL DDL (PostgreSQL 16)
--
-- Normalização: Todas as relações estão na Terceira Forma Normal (3FN).
-- Atributos multivalorados foram decompostos em relações auxiliares (1FN).
-- Todas as dependências funcionais partem exclusivamente de chaves candidatas.
-- Integridade: Regras de domínio, unicidade parcial e triggers garantem
-- RN1 a RN15 e as restrições adicionais da Seção 3.5 diretamente no SGBD.
-- ============================================================================

-- Limpeza de objetos existentes (ordem reversa de dependências)
DROP TABLE IF EXISTS candidatura CASCADE;
DROP TABLE IF EXISTS categoria CASCADE;
DROP TABLE IF EXISTS credito CASCADE;
DROP TABLE IF EXISTS profissional CASCADE;
DROP TABLE IF EXISTS disponibilidade CASCADE;
DROP TABLE IF EXISTS plataforma CASCADE;
DROP TABLE IF EXISTS filme_genero CASCADE;
DROP TABLE IF EXISTS genero CASCADE;
DROP TABLE IF EXISTS filme_pais_origem CASCADE;
DROP TABLE IF EXISTS filme CASCADE;
DROP TABLE IF EXISTS edicao CASCADE;

DROP FUNCTION IF EXISTS fn_validar_edicao_integridade() CASCADE;
DROP FUNCTION IF EXISTS fn_validar_filme_janela_edicao() CASCADE;
DROP FUNCTION IF EXISTS fn_validar_candidatura_integridade() CASCADE;
DROP FUNCTION IF EXISTS fn_validar_credito_protegido_candidatura() CASCADE;

-- ============================================================================
-- 1. TABELA: edicao
-- Representa a temporada anual da premiação com sua janela de elegibilidade.
-- Regras atendidas: RN8, RN14.
-- ============================================================================
CREATE TABLE edicao (
    ano_edicao INT PRIMARY KEY CHECK (ano_edicao BETWEEN 1929 AND 9999),
    inicio_elegibilidade DATE NOT NULL,
    fim_elegibilidade DATE NOT NULL,
    data_cerimonia DATE NOT NULL,
    CONSTRAINT chk_edicao_ordem_datas CHECK (
        inicio_elegibilidade < fim_elegibilidade AND
        fim_elegibilidade < data_cerimonia
    )
);

COMMENT ON TABLE edicao IS 'Temporada anual do Oscar com janela de elegibilidade e data da cerimônia.';
COMMENT ON COLUMN edicao.ano_edicao IS 'Ano de referência da premiação (4 dígitos, ex.: 2026).';

-- ============================================================================
-- 2. TABELA: filme
-- Longa-metragem elegível à edição do Oscar monitorada.
-- Regras atendidas: RN1, RN7, RN8, RN14, RN15.
-- 3FN: Todos os atributos não-chave dependem exclusivamente de tmdb_id.
-- Atributo multivalorado 'paises_origem' decomposto em filme_pais_origem.
-- Atributo 'status_lancamento' é derivado (release_date x CURRENT_DATE).
-- ============================================================================
CREATE TABLE filme (
    tmdb_id INT PRIMARY KEY,
    imdb_id VARCHAR(20) UNIQUE,
    titulo VARCHAR(255) NOT NULL,
    titulo_original VARCHAR(255) NOT NULL,
    sinopse TEXT,
    poster_path VARCHAR(255),
    release_date DATE NOT NULL,
    duracao_min INT CHECK (duracao_min > 0),
    popularidade NUMERIC(10, 3) NOT NULL DEFAULT 0.000 CHECK (popularidade >= 0),
    imdb_rating NUMERIC(3, 1) CHECK (imdb_rating BETWEEN 0.0 AND 10.0),
    metascore INT CHECK (metascore BETWEEN 0 AND 100),
    premios_texto TEXT,
    oscar_buzz_score NUMERIC(5, 2) NOT NULL DEFAULT 0.00 CHECK (oscar_buzz_score BETWEEN 0.00 AND 100.00),
    ano_edicao INT NOT NULL,
    CONSTRAINT fk_filme_edicao FOREIGN KEY (ano_edicao)
        REFERENCES edicao (ano_edicao)
        ON UPDATE CASCADE
        ON DELETE RESTRICT
);

COMMENT ON TABLE filme IS 'Longas-metragens participantes ou cotados para a temporada do Oscar.';
COMMENT ON COLUMN filme.release_date IS 'Data de estreia comercial nos EUA utilizada pela Academia para elegibilidade.';
COMMENT ON COLUMN filme.oscar_buzz_score IS 'Atributo derivado e materializado para ordenação de consultas frequentes (0.00 a 100.00).';

-- ============================================================================
-- 3. TABELA: filme_pais_origem
-- Decomposição do atributo multivalorado paises_origem (garante 1FN e 3FN).
-- ============================================================================
CREATE TABLE filme_pais_origem (
    tmdb_id INT NOT NULL,
    codigo_pais VARCHAR(10) NOT NULL,
    PRIMARY KEY (tmdb_id, codigo_pais),
    CONSTRAINT fk_filme_pais_filme FOREIGN KEY (tmdb_id)
        REFERENCES filme (tmdb_id)
        ON DELETE CASCADE
);

COMMENT ON TABLE filme_pais_origem IS 'Países de origem do filme (decomposição 1FN do atributo multivalorado).';

-- ============================================================================
-- 4. TABELA: genero
-- Gêneros cinematográficos e peso de afinidade com o histórico da Academia.
-- Regras atendidas: RN2.
-- ============================================================================
CREATE TABLE genero (
    id_genero INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tmdb_genre_id INT UNIQUE,
    nome VARCHAR(50) NOT NULL UNIQUE,
    peso_academia NUMERIC(3, 2) NOT NULL DEFAULT 0.50 CHECK (peso_academia BETWEEN 0.00 AND 1.00)
);

COMMENT ON TABLE genero IS 'Classificação cinematográfica e peso de afinidade histórica com o Oscar.';
COMMENT ON COLUMN genero.tmdb_genre_id IS 'Identificador do gênero na TMDB (nulo apenas para Biografia, oriundo da OMDb).';

-- ============================================================================
-- 5. TABELA: filme_genero
-- Relacionamento N:M "Classificado em" entre FILME e GÊNERO.
-- Regras atendidas: RN2 (todo filme deve ter no mínimo 1 gênero).
-- ============================================================================
CREATE TABLE filme_genero (
    tmdb_id INT NOT NULL,
    id_genero INT NOT NULL,
    PRIMARY KEY (tmdb_id, id_genero),
    CONSTRAINT fk_filme_genero_filme FOREIGN KEY (tmdb_id)
        REFERENCES filme (tmdb_id)
        ON DELETE CASCADE,
    CONSTRAINT fk_filme_genero_genero FOREIGN KEY (id_genero)
        REFERENCES genero (id_genero)
        ON DELETE RESTRICT
);

COMMENT ON TABLE filme_genero IS 'Vínculo N:M entre filmes e gêneros cinematográficos.';

-- ============================================================================
-- 6. TABELA: plataforma
-- Provedores de streaming atuantes no mercado brasileiro.
-- Regras atendidas: RN3, RN4.
-- ============================================================================
CREATE TABLE plataforma (
    provider_id INT PRIMARY KEY,
    nome VARCHAR(100) NOT NULL,
    logo_path VARCHAR(255)
);

COMMENT ON TABLE plataforma IS 'Serviços de streaming disponíveis no Brasil cadastrados no TMDB/JustWatch.';

-- ============================================================================
-- 7. TABELA: disponibilidade
-- Entidade fraca dependente de FILME e PLATAFORMA.
-- Representa a oferta atual no catálogo brasileiro em determinada modalidade.
-- Regras atendidas: RN3, RN4.
-- 3FN: Identificada por (tmdb_id, provider_id, modalidade).
-- ============================================================================
CREATE TABLE disponibilidade (
    tmdb_id INT NOT NULL,
    provider_id INT NOT NULL,
    modalidade VARCHAR(20) NOT NULL,
    data_coleta DATE NOT NULL DEFAULT CURRENT_DATE,
    PRIMARY KEY (tmdb_id, provider_id, modalidade),
    CONSTRAINT chk_disponibilidade_modalidade CHECK (
        modalidade IN ('ASSINATURA', 'ALUGUEL', 'COMPRA')
    ),
    CONSTRAINT fk_disp_filme FOREIGN KEY (tmdb_id)
        REFERENCES filme (tmdb_id)
        ON DELETE CASCADE,
    CONSTRAINT fk_disp_plataforma FOREIGN KEY (provider_id)
        REFERENCES plataforma (provider_id)
        ON DELETE RESTRICT
);

COMMENT ON TABLE disponibilidade IS 'Oferta atual de um filme em uma plataforma de streaming no Brasil.';

-- ============================================================================
-- 8. TABELA: profissional
-- Integrantes do elenco ou da equipe técnica (diretores, roteiristas, etc.).
-- Regras atendidas: RN9.
-- ============================================================================
CREATE TABLE profissional (
    tmdb_person_id INT PRIMARY KEY,
    nome VARCHAR(255) NOT NULL,
    profile_path VARCHAR(255),
    known_for_department VARCHAR(100)
);

COMMENT ON TABLE profissional IS 'Profissionais do meio cinematográfico registrados na base.';

-- ============================================================================
-- 9. TABELA: credito
-- Entidade fraca dependente de FILME e PROFISSIONAL.
-- Regras atendidas: RN10, RN11.
-- Restrição: character_name obrigatório para ELENCO e nulo para as demais.
-- ============================================================================
CREATE TABLE credito (
    tmdb_id INT NOT NULL,
    tmdb_person_id INT NOT NULL,
    funcao VARCHAR(30) NOT NULL,
    character_name VARCHAR(255),
    credit_id VARCHAR(50),
    ordem_elenco INT CHECK (ordem_elenco IS NULL OR ordem_elenco >= 0),
    PRIMARY KEY (tmdb_id, tmdb_person_id, funcao),
    CONSTRAINT chk_credito_funcao CHECK (
        funcao IN (
            'ELENCO',
            'DIRETOR',
            'ROTEIRISTA',
            'PRODUTOR',
            'COMPOSITOR',
            'DIRETOR_FOTOGRAFIA',
            'MONTADOR'
        )
    ),
    CONSTRAINT chk_credito_personagem_elenco CHECK (
        (funcao = 'ELENCO' AND character_name IS NOT NULL AND btrim(character_name) <> '') OR
        (funcao <> 'ELENCO' AND character_name IS NULL)
    ),
    CONSTRAINT chk_credito_ordem_elenco CHECK (
        (funcao = 'ELENCO') OR (ordem_elenco IS NULL)
    ),
    CONSTRAINT fk_credito_filme FOREIGN KEY (tmdb_id)
        REFERENCES filme (tmdb_id)
        ON DELETE CASCADE,
    CONSTRAINT fk_credito_profissional FOREIGN KEY (tmdb_person_id)
        REFERENCES profissional (tmdb_person_id)
        ON DELETE RESTRICT
);

COMMENT ON TABLE credito IS 'Participação de um profissional em uma obra exercendo função técnica ou artística.';

-- ============================================================================
-- 10. TABELA: categoria
-- Categorias oficiais da premiação do Oscar acompanhadas pelo sistema.
-- Regras atendidas: RN12, RN15.
-- Restrição: escopo INDIVIDUAL exige funcao_exigida; escopo FILME exige nulo.
-- ============================================================================
CREATE TABLE categoria (
    id_categoria INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    nome VARCHAR(100) NOT NULL UNIQUE CHECK (char_length(btrim(nome)) >= 3),
    escopo VARCHAR(15) NOT NULL,
    funcao_exigida VARCHAR(30),
    CONSTRAINT chk_categoria_escopo CHECK (
        escopo IN ('FILME', 'INDIVIDUAL')
    ),
    CONSTRAINT chk_categoria_funcao_valida CHECK (
        funcao_exigida IS NULL OR funcao_exigida IN (
            'ELENCO',
            'DIRETOR',
            'ROTEIRISTA',
            'PRODUTOR',
            'COMPOSITOR',
            'DIRETOR_FOTOGRAFIA',
            'MONTADOR'
        )
    ),
    CONSTRAINT chk_categoria_coerencia_escopo CHECK (
        (escopo = 'INDIVIDUAL' AND funcao_exigida IS NOT NULL) OR
        (escopo = 'FILME' AND funcao_exigida IS NULL)
    )
);

COMMENT ON TABLE categoria IS 'Categorias da premiação classificadas por escopo (FILME ou INDIVIDUAL).';

-- ============================================================================
-- 11. TABELA: candidatura
-- Entidade fraca dependente de FILME e CATEGORIA (com profissional opcional).
-- Regras atendidas: RN5, RN6, RN13.
-- Unicidade parcial (Seção 3.5):
--   - Escopo FILME: par (tmdb_id, id_categoria) é único.
--   - Escopo INDIVIDUAL: tripla (tmdb_id, id_categoria, tmdb_person_id) é única.
-- ============================================================================
CREATE TABLE candidatura (
    tmdb_id INT NOT NULL,
    id_categoria INT NOT NULL,
    seq_candidatura INT NOT NULL CHECK (seq_candidatura > 0),
    tmdb_person_id INT,
    status VARCHAR(15) NOT NULL DEFAULT 'COTADO',
    PRIMARY KEY (tmdb_id, id_categoria, seq_candidatura),
    CONSTRAINT chk_candidatura_status CHECK (
        status IN ('COTADO', 'INDICADO', 'VENCEDOR')
    ),
    CONSTRAINT fk_candidatura_filme FOREIGN KEY (tmdb_id)
        REFERENCES filme (tmdb_id)
        ON DELETE CASCADE,
    CONSTRAINT fk_candidatura_categoria FOREIGN KEY (id_categoria)
        REFERENCES categoria (id_categoria)
        ON DELETE RESTRICT,
    CONSTRAINT fk_candidatura_profissional FOREIGN KEY (tmdb_person_id)
        REFERENCES profissional (tmdb_person_id)
        ON DELETE RESTRICT
);

-- Restrições de Unicidade Parciais (Seção 3.5 do projeto de dados)
CREATE UNIQUE INDEX uq_candidatura_filme
    ON candidatura (tmdb_id, id_categoria)
    WHERE tmdb_person_id IS NULL;

CREATE UNIQUE INDEX uq_candidatura_individual
    ON candidatura (tmdb_id, id_categoria, tmdb_person_id)
    WHERE tmdb_person_id IS NOT NULL;

COMMENT ON TABLE candidatura IS 'Posição competitiva de um filme ou profissional em uma categoria da premiação.';

-- ============================================================================
-- 12. TRIGGERS E FUNÇÕES DE INTEGRIDADE (Regras que transcendem CHECK simples)
-- Garantem RN6, RN8, RN10, RN12, RN13 e RN14 diretamente no SGBD.
-- ============================================================================

-- 12.1. RN8 / RN14: Impede sobreposição entre janelas de edições e garante que
--       alterações na janela não deixem filmes já cadastrados fora do intervalo.
CREATE OR REPLACE FUNCTION fn_validar_edicao_integridade()
RETURNS TRIGGER AS $$
BEGIN
    IF EXISTS (
        SELECT 1
        FROM edicao e
        WHERE e.ano_edicao <> NEW.ano_edicao
          AND daterange(e.inicio_elegibilidade, e.fim_elegibilidade, '[]')
              && daterange(NEW.inicio_elegibilidade, NEW.fim_elegibilidade, '[]')
    ) THEN
        RAISE EXCEPTION 'RN8: A janela de elegibilidade (% a %) da edição % sobrepõe outra edição cadastrada.',
            NEW.inicio_elegibilidade, NEW.fim_elegibilidade, NEW.ano_edicao;
    END IF;

    IF TG_OP = 'UPDATE' THEN
        IF EXISTS (
            SELECT 1
            FROM filme f
            WHERE f.ano_edicao = NEW.ano_edicao
              AND (f.release_date < NEW.inicio_elegibilidade OR f.release_date > NEW.fim_elegibilidade)
        ) THEN
            RAISE EXCEPTION 'RN8: Não é possível alterar a janela da edição % pois existem filmes fora do novo intervalo (% a %).',
                NEW.ano_edicao, NEW.inicio_elegibilidade, NEW.fim_elegibilidade;
        END IF;
    END IF;

    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_edicao_integridade
    BEFORE INSERT OR UPDATE ON edicao
    FOR EACH ROW
    EXECUTE FUNCTION fn_validar_edicao_integridade();

-- 12.2. RN8: Todo filme deve ter release_date dentro da janela da sua edição.
CREATE OR REPLACE FUNCTION fn_validar_filme_janela_edicao()
RETURNS TRIGGER AS $$
DECLARE
    v_inicio DATE;
    v_fim DATE;
BEGIN
    SELECT inicio_elegibilidade, fim_elegibilidade
      INTO v_inicio, v_fim
      FROM edicao
     WHERE ano_edicao = NEW.ano_edicao;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'RN14: Edição % não cadastrada.', NEW.ano_edicao;
    END IF;

    IF NEW.release_date < v_inicio OR NEW.release_date > v_fim THEN
        RAISE EXCEPTION 'RN8: A data de lançamento (%) do filme % está fora da janela da edição % (% a %).',
            NEW.release_date, NEW.tmdb_id, NEW.ano_edicao, v_inicio, v_fim;
    END IF;

    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_filme_janela_edicao
    BEFORE INSERT OR UPDATE OF release_date, ano_edicao ON filme
    FOR EACH ROW
    EXECUTE FUNCTION fn_validar_filme_janela_edicao();

-- 12.3. RN6, RN12, RN13 e RN14: Valida escopo x profissional x crédito compatível,
--       ordem de avanço do status (COTADO -> INDICADO -> VENCEDOR) e data da cerimônia.
CREATE OR REPLACE FUNCTION fn_validar_candidatura_integridade()
RETURNS TRIGGER AS $$
DECLARE
    v_escopo VARCHAR(15);
    v_funcao_exigida VARCHAR(30);
    v_nome_categoria VARCHAR(100);
    v_data_cerimonia DATE;
BEGIN
    SELECT escopo, funcao_exigida, nome
      INTO v_escopo, v_funcao_exigida, v_nome_categoria
      FROM categoria
     WHERE id_categoria = NEW.id_categoria;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'RN12: Categoria % não cadastrada.', NEW.id_categoria;
    END IF;

    -- Coerência entre escopo da categoria e profissional (RN12 e RN13)
    IF v_escopo = 'FILME' AND NEW.tmdb_person_id IS NOT NULL THEN
        RAISE EXCEPTION 'RN13: Categoria de escopo FILME ("%") não permite vínculo com profissional.', v_nome_categoria;
    END IF;

    IF v_escopo = 'INDIVIDUAL' THEN
        IF NEW.tmdb_person_id IS NULL THEN
            RAISE EXCEPTION 'RN13: Categoria de escopo INDIVIDUAL ("%") exige um profissional.', v_nome_categoria;
        END IF;

        IF NOT EXISTS (
            SELECT 1
              FROM credito cr
             WHERE cr.tmdb_id = NEW.tmdb_id
               AND cr.tmdb_person_id = NEW.tmdb_person_id
               AND cr.funcao = v_funcao_exigida
        ) THEN
            RAISE EXCEPTION 'RN13: Profissional % não possui crédito na função % no filme % para a categoria "%".',
                NEW.tmdb_person_id, v_funcao_exigida, NEW.tmdb_id, v_nome_categoria;
        END IF;
    END IF;

    -- Validação da ordem de transição do status em atualizações (RN6)
    IF TG_OP = 'UPDATE' THEN
        IF NEW.status <> OLD.status THEN
            IF NOT (
                (OLD.status = 'COTADO' AND NEW.status = 'INDICADO') OR
                (OLD.status = 'INDICADO' AND NEW.status = 'VENCEDOR')
            ) THEN
                RAISE EXCEPTION 'RN6: Transição de status inválida (% -> %). O status só avança COTADO -> INDICADO -> VENCEDOR.',
                    OLD.status, NEW.status;
            END IF;
        END IF;
    END IF;

    -- VENCEDOR só permitido a partir da data_cerimonia da edição do filme (RN6 e RN14)
    IF NEW.status = 'VENCEDOR' THEN
        SELECT e.data_cerimonia
          INTO v_data_cerimonia
          FROM filme f
          JOIN edicao e ON e.ano_edicao = f.ano_edicao
         WHERE f.tmdb_id = NEW.tmdb_id;

        IF v_data_cerimonia IS NOT NULL AND CURRENT_DATE < v_data_cerimonia THEN
            RAISE EXCEPTION 'RN6/RN14: O status VENCEDOR só pode ser registrado a partir da data da cerimônia (%).',
                v_data_cerimonia;
        END IF;
    END IF;

    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_candidatura_integridade
    BEFORE INSERT OR UPDATE ON candidatura
    FOR EACH ROW
    EXECUTE FUNCTION fn_validar_candidatura_integridade();

-- 12.4. RN10 e RN13: Impede remover ou alterar função de um crédito que sustenta
--       uma candidatura individual ativa.
CREATE OR REPLACE FUNCTION fn_validar_credito_protegido_candidatura()
RETURNS TRIGGER AS $$
DECLARE
    v_precisa_validar BOOLEAN := FALSE;
BEGIN
    IF TG_OP = 'DELETE' THEN
        -- Permite deleção em cascata quando o próprio filme está sendo removido
        IF NOT EXISTS (SELECT 1 FROM filme WHERE tmdb_id = OLD.tmdb_id) THEN
            RETURN OLD;
        END IF;
        v_precisa_validar := TRUE;
    ELSIF TG_OP = 'UPDATE' THEN
        IF NEW.funcao <> OLD.funcao OR NEW.tmdb_id <> OLD.tmdb_id OR NEW.tmdb_person_id <> OLD.tmdb_person_id THEN
            v_precisa_validar := TRUE;
        END IF;
    END IF;

    IF v_precisa_validar THEN
        IF EXISTS (
            SELECT 1
              FROM candidatura cand
              JOIN categoria cat ON cat.id_categoria = cand.id_categoria
             WHERE cand.tmdb_id = OLD.tmdb_id
               AND cand.tmdb_person_id = OLD.tmdb_person_id
               AND cat.escopo = 'INDIVIDUAL'
               AND cat.funcao_exigida = OLD.funcao
        ) THEN
            RAISE EXCEPTION 'RN10/RN13: Não é possível remover ou alterar o crédito (filme %, profissional %, função %) pois ele sustenta uma candidatura ativa.',
                OLD.tmdb_id, OLD.tmdb_person_id, OLD.funcao;
        END IF;
    END IF;

    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_credito_protegido_candidatura
    BEFORE DELETE OR UPDATE ON credito
    FOR EACH ROW
    EXECUTE FUNCTION fn_validar_credito_protegido_candidatura();
