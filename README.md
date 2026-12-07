# Oscar Tracker

> **Monitor Analítico e Rastreador de Filmes para a Temporada do Oscar**  
> Projeto desenvolvido para a disciplina de Banco de Dados (IMD0401) — Bacharelado em Tecnologia da Informação (IMD / UFRN).

---

## Visão Geral

O **Oscar Tracker** resolve a dispersão de informações durante a temporada de premiações cinematográficas. O sistema cataloga longas-metragens elegíveis ao Oscar a partir de dados públicos (**TMDB API** e **OMDb API**), acompanha a disponibilidade atual de cada obra no mercado brasileiro via **JustWatch** (assinatura, aluguel e compra) e calcula o índice proprietário **Oscar Buzz Score** (0 a 100).

### Funcionalidades Implementadas (Etapa 3)
* **C1 — Linha do Tempo da Temporada (`/` e `/api/linha-do-tempo`):** Exibição agrupada mês a mês, separando títulos `LANCADO` e `FUTURO` (atributo derivado RN1), com filtros combinados por edição, mês, status, gênero, plataforma, modalidade, categoria, faixa de nota IMDb (`nota_min`/`nota_max`), busca por título e ordenação via índices.
* **C2 — Ficha Técnica Consolidada (`/api/filmes/{tmdb_id}` e modal interativo):** Executada em uma única transação somente leitura em nível **`REPEATABLE READ`** (Seção 4.3.3), reunindo sinopse, países, notas (IMDb e Metascore), prêmios preliminares, Buzz Score, elenco principal (Top 10), equipe-chave, candidaturas e catálogo onde assistir no Brasil (com atribuição TMDB/JustWatch e `data_coleta`).
* **C3 — Radar por Categoria (`/radar` e `/api/radar`):** Acompanhamento por edição, categoria e status (`VENCEDOR`, `INDICADO`, `COTADO`), exibindo filmes e profissionais ordenados por status e Buzz Score.
* **C4 — Opções de Filtro Dinâmicas (`/api/opcoes-filtro`):** Carrega dinamicamente edições (padrão: edição mais antiga cuja cerimônia ainda não ocorreu), gêneros com filmes na edição, plataformas com ofertas ativas e categorias.
* **A3, A5, A6 e A7 — Ingestão de Fontes Públicas (`scripts/executar_carga.py`):** Sincronização real via TMDB e OMDb com PostgreSQL *advisory lock*, transação por filme, retry exponencial (HTTP 429/5xx), checkpoint e fila de quarentena (disjuntor >20%).
* **A8 e A9 — Curadoria Transacional (`POST /api/candidaturas` e `PATCH /api/candidaturas/status`):** Registro com `SELECT ... FOR UPDATE` na linha do filme (e busca de crédito fora do recorte na TMDB antes de abrir a transação) e atualização otimista condicionada ao status anterior (`WHERE status = status_anterior`).

---

## Stack Tecnológica

* **Banco de Dados:** PostgreSQL 16 (esquema relacional em 3FN, índices não-redundantes e triggers PL/pgSQL garantindo RN6, RN8, RN10, RN12, RN13 e RN14).
* **Backend:** Python 3.11+ com FastAPI e driver nativo `psycopg` (SQL explícito, sem ORM).
* **Frontend:** HTML5 + Jinja2 + Tailwind CSS + Lucide Icons + JavaScript assíncrono para o modal C2.
* **Infraestrutura:** Docker Compose.

---

## Estrutura do Projeto

```text
oscar-tracker/
├── app/
│   ├── static/
│   │   ├── css/style.css        # Estilos auxiliares
│   │   └── js/main.js           # Modal assíncrono da função C2 e fallback de pôster
│   ├── templates/
│   │   ├── base.html            # Layout base com navegação e atribuição TMDB/JustWatch/OMDb
│   │   ├── index.html           # Painel C1 (Linha do Tempo mês a mês + filtros C4)
│   │   ├── radar.html           # Painel C3 (Radar por Categoria)
│   │   └── erro_db.html         # Tela explícita HTTP 503 quando o PostgreSQL está offline
│   ├── config.py                # Leitura de variáveis do .env
│   ├── database.py              # Conexão PostgreSQL e controle de isolamento (REPEATABLE READ)
│   └── main.py                  # Aplicação FastAPI (C1–C4 e A8–A9)
├── database/
│   ├── ddl.sql                  # Esquema DDL (3FN), chaves, CHECKs, unicidade parcial e triggers
│   ├── indices.sql              # Índices B-Tree não-redundantes alinhados a C1–C4
│   └── seed.sql                 # Carga de referência: edições (2024–2027), 20 gêneros e 20 categorias
├── scripts/
│   ├── buzz_score.py            # Algoritmo do Oscar Buzz Score (RN7)
│   ├── controle_carga.py        # Retry HTTP, checkpoint, quarentena JSONL e advisory lock
│   ├── carga_tmdb.py            # Rotinas A3 (plataformas), A5 (filmes/créditos) e A7 (streaming BR)
│   ├── carga_omdb.py            # Rotina A6 (notas IMDb/Metascore, prêmios e gênero Biografia)
│   └── executar_carga.py        # CLI unificada (--live padrão e --demo offline)
├── docker-compose.yml           # Orquestração do PostgreSQL 16 com inicialização automática
├── requirements.txt             # Dependências Python
├── .env.example                 # Modelo de variáveis de ambiente
└── README.md                    # Guia de execução em máquina limpa
```

---

## Como Executar em Máquina Limpa (Passo a Passo)

### 1. Clonar e configurar variáveis de ambiente
```bash
git clone https://github.com/Pereira-Sousa/oscar-tracker.git
cd oscar-tracker

# Linux/macOS:
cp .env.example .env
# Windows (PowerShell):
Copy-Item .env.example .env
```
Edite o `.env` caso queira informar suas chaves `TMDB_API_KEY` e `OMDB_API_KEY` para executar a carga real das APIs públicas.

---

### 2. Subir o Banco de Dados (PostgreSQL 16)

#### Opção A: Via Docker Compose (Recomendado)
O `docker-compose.yml` sobe o PostgreSQL 16 e executa automaticamente `ddl.sql`, `indices.sql` e `seed.sql` na primeira inicialização:
```bash
docker compose up -d
```
*(Para recriar o banco do zero após mudanças no DDL, execute `docker compose down -v && docker compose up -d`.)*

#### Opção B: Via PostgreSQL Local
Crie o usuário/banco alinhados ao `.env` (padrão: `POSTGRES_USER=oscar_user`, `POSTGRES_DB=oscar_tracker`) ou ajuste o `.env` para o usuário local (ex.: `postgres`), e aplique os scripts na ordem:
```bash
createdb -U oscar_user oscar_tracker
psql -U oscar_user -d oscar_tracker -f database/ddl.sql
psql -U oscar_user -d oscar_tracker -f database/indices.sql
psql -U oscar_user -d oscar_tracker -f database/seed.sql
```

---

### 3. Instalar Dependências Python
```bash
python -m venv venv

# Windows (PowerShell):
.\venv\Scripts\Activate.ps1
# Linux/macOS:
source venv/bin/activate

pip install -r requirements.txt
```

---

### 4. Popular o Banco de Dados

#### Opção A: Carga Real via APIs Públicas (`--live`, modo padrão)
Com `TMDB_API_KEY` (e opcionalmente `OMDB_API_KEY`) configuradas no `.env`, executa a cadeia **A3 → A5 → A6 → A7**:
```bash
# Carga da temporada vigente (Edição 2027) com limite rápido de 30 filmes para teste/apresentação
python scripts/executar_carga.py --ano 2027 --limite 30

# Carga completa da edição (piso padrão de popularidade >= 5.0)
python scripts/executar_carga.py --ano 2027

# Executar apenas uma etapa específica (plataformas | tmdb | omdb | streaming)
python scripts/executar_carga.py --ano 2027 --etapa streaming
```

#### Opção B: Carga de Amostra Offline (`--demo`)
Para avaliação imediata sem chaves de API externas. Popula **25 obras distribuídas nas edições 2024, 2025 e 2027** (incluindo 12 filmes reais da temporada 2026 com títulos `LANCADO` e `FUTURO`), respeitando integralmente todas as constraints e triggers do banco (`RN1–RN15`):
```bash
python scripts/executar_carga.py --demo
```

---

### 5. Iniciar a Aplicação Web
```bash
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Acesse no navegador:
* **`http://localhost:8000/`** — Linha do Tempo dos Elegíveis (C1 + C4) e Modal da Ficha Técnica (C2).
* **`http://localhost:8000/radar`** — Radar Oficial por Categoria (C3).
* **`http://localhost:8000/docs`** — Documentação interativa Swagger/OpenAPI para testar todos os endpoints (`GET /api/linha-do-tempo`, `GET /api/filmes/{tmdb_id}`, `GET /api/radar`, `POST /api/candidaturas`, `PATCH /api/candidaturas/status`).

#### Exemplos de Curadoria Transacional (A8 e A9)
```bash
# A8: Registrar candidatura (com SELECT ... FOR UPDATE)
curl -X POST http://localhost:8000/api/candidaturas \
  -H "Content-Type: application/json" \
  -d '{"tmdb_id": 1170608, "id_categoria": 1, "status": "COTADO"}'

# A9: Avançar status (UPDATE otimista condicionado ao status anterior)
curl -X PATCH http://localhost:8000/api/candidaturas/status \
  -H "Content-Type: application/json" \
  -d '{"tmdb_id": 1170608, "id_categoria": 1, "seq_candidatura": 1, "status_anterior": "COTADO", "novo_status": "INDICADO"}'
```

---

## Solução de Problemas Rápida (Troubleshooting)

* **Porta `5432` já está em uso na máquina (`Bind for 0.0.0.0:5432 failed`):**
  Altere `POSTGRES_PORT=5433` no arquivo `.env` e rode novamente:
  ```bash
  docker compose up -d --force-recreate
  ```
  Tanto o `docker-compose.yml` quanto a aplicação (`app/config.py`) passarão a usar automaticamente a porta `5433`.

* **Alternativa sem Python local (executar a aplicação também via Docker):**
  Caso não queira configurar `venv` local (ou encontre incompatibilidade de compilação de pacotes no Windows/MSYS2), após subir o banco com `docker compose up -d`, execute a aplicação e a carga diretamente em um container `python:3.12-slim` conectado à rede do Docker Compose:
  ```bash
  docker run -d --name oscar_tracker_app \
    --network oscar-tracker_default \
    -p 8000:8000 \
    -v "${PWD}:/app" -w /app \
    -e POSTGRES_HOST=db -e POSTGRES_PORT=5432 \
    -e POSTGRES_USER=oscar_user -e POSTGRES_PASSWORD=oscar_secret -e POSTGRES_DB=oscar_tracker \
    python:3.12-slim sh -c "pip install --no-cache-dir -r requirements.txt && python scripts/executar_carga.py --demo && uvicorn app.main:app --host 0.0.0.0 --port 8000"
  ```
  Para rodar a carga `--live` nesse container (usando as chaves do `.env`):
  ```bash
  docker exec -it oscar_tracker_app python scripts/executar_carga.py --ano 2027 --limite 30
  ```

---

## Algoritmo do Oscar Buzz Score (RN7)

Implementado em `scripts/buzz_score.py`, normaliza cada componente disponível para a escala `0..100` e redistribui proporcionalmente os pesos quando algum componente é nulo (ex.: filmes `FUTURO` usam apenas `G` e `P`, com divisor `0.30`):

$$\text{Score} = \frac{\sum (\text{Peso}_i \times \text{Valor}_i)}{\sum \text{Peso}_i}$$

| Componente | Métrica | Peso Base | Normalização (0 a 100) |
| :--- | :--- | :---: | :--- |
| **C (Crítica)** | Metascore (OMDb) | `0.35` | Valor nominal (0 a 100) |
| **F (Prêmios)** | Awards (OMDb) | `0.20` | $\min(100, 10 \times V + 3 \times I)$ |
| **G (Gênero)** | `peso_academia` (RN2) | `0.20` | Média dos pesos dos gêneros $\times 100$ |
| **A (Público)** | Nota IMDb (OMDb) | `0.15` | $\text{imdb\_rating} \times 10$ |
| **P (Popularidade)** | TMDB Popularity | `0.10` | $\min\left(100, \frac{\ln(1 + \text{pop})}{\ln(1 + 500)} \times 100\right)$ |

---

## Política de Versionamento (Git Flow)

* `main`: Branch principal estável e auditada.
* `feature/<nome-da-etapa>`: Branches de desenvolvimento derivadas para revisão prévia antes do merge (`git merge --no-ff`).

---

## Equipe do Projeto

* Clécio Gabriel de Oliveira Felix
* Lucas Emanuel da Paz Ribeiro
* Lucas Pereira de Sousa
* Vitor Fraifer Palhano dos Anjos

*Universidade Federal do Rio Grande do Norte (UFRN) — Instituto Metrópole Digital (IMD)*
