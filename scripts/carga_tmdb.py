"""
Rotinas de integracao com a TMDB API (Etapa 3 - Funcoes A3, A5 e A7):
  - A3: carregar_plataformas_tmdb
  - A5: descobrir_filmes_temporada + sincronizar_filme_tmdb + sincronizar_filmes_temporada
  - A7: atualizar_catalogo_streaming_filme + atualizar_catalogo_streaming
"""
from datetime import date
from typing import Any, Dict, List, Optional, Tuple
import httpx

from app.database import get_db_cursor
from scripts.buzz_score import calcular_oscar_buzz_score
from scripts.controle_carga import (
    carregar_checkpoint,
    deve_interromper_por_quarentena,
    limpar_checkpoint,
    registrar_quarentena,
    requisitar_com_retry,
    salvar_checkpoint,
)

TMDB_BASE_URL = "https://api.themoviedb.org/3"

CREW_JOBS_MAP: Dict[str, str] = {
    "Director": "DIRETOR",
    "Screenplay": "ROTEIRISTA",
    "Writer": "ROTEIRISTA",
    "Producer": "PRODUTOR",
    "Original Music Composer": "COMPOSITOR",
    "Director of Photography": "DIRETOR_FOTOGRAFIA",
    "Editor": "MONTADOR",
}

MODALIDADES_MAP: Dict[str, str] = {
    "flatrate": "ASSINATURA",
    "rent": "ALUGUEL",
    "buy": "COMPRA",
}


def obter_headers(api_key: str) -> Dict[str, str]:
    if api_key.startswith("ey"):  # Token Bearer v4
        return {"Authorization": f"Bearer {api_key}", "accept": "application/json"}
    return {"accept": "application/json"}


def obter_params(api_key: str, extras: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    params = extras.copy() if extras else {}
    if not api_key.startswith("ey"):
        params["api_key"] = api_key
    return params


def _validar_data_iso(valor: Optional[str]) -> Optional[date]:
    if not valor or len(valor) < 10:
        return None
    try:
        return date.fromisoformat(valor[:10])
    except ValueError:
        return None


def extrair_estreia_comercial_eua(release_dates_payload: Dict[str, Any], release_principal: Optional[str]) -> Optional[date]:
    """
    Obtem a menor data de estreia comercial nos EUA (tipo 2 = limitado ou 3 = amplo)
    conforme RN1. Usa a data principal do filme como fallback quando ausente.
    """
    for item in release_dates_payload.get("results", []):
        if item.get("iso_3166_1") == "US":
            datas_validas: List[date] = []
            for rd in item.get("release_dates", []):
                if rd.get("type") in (2, 3):
                    dt = _validar_data_iso(rd.get("release_date"))
                    if dt is not None:
                        datas_validas.append(dt)
            if datas_validas:
                return min(datas_validas)

    return _validar_data_iso(release_principal)


# ============================================================================
# FUNCAO A3: carregar_plataformas
# ============================================================================
def carregar_plataformas_tmdb(cur, api_key: str, client: Optional[httpx.Client] = None) -> Dict[str, int]:
    """
    Funcao A3: carregar_plataformas
    Busca as plataformas ativas no Brasil na TMDB e realiza upsert em lote.
    Nao remove plataformas existentes (podem estar em DISPONIBILIDADE).
    """
    url = f"{TMDB_BASE_URL}/watch/providers/movie"
    params = obter_params(api_key, {"watch_region": "BR"})
    headers = obter_headers(api_key)

    fechar_client = client is None
    http_client = client or httpx.Client(timeout=15.0)
    try:
        resp = requisitar_com_retry(http_client, url, params=params, headers=headers)
        resp.raise_for_status()
        dados = resp.json()
    finally:
        if fechar_client:
            http_client.close()

    cur.execute("SELECT provider_id FROM plataforma;")
    existentes = {row["provider_id"] for row in cur.fetchall()}

    inseridas = 0
    atualizadas = 0
    for prov in dados.get("results", []):
        p_id = prov.get("provider_id")
        nome = prov.get("provider_name")
        logo = prov.get("logo_path")
        if p_id is None or not nome:
            continue
        cur.execute(
            """
            INSERT INTO plataforma (provider_id, nome, logo_path)
            VALUES (%s, %s, %s)
            ON CONFLICT (provider_id) DO UPDATE
            SET nome = EXCLUDED.nome,
                logo_path = COALESCE(EXCLUDED.logo_path, plataforma.logo_path);
            """,
            (p_id, nome, logo),
        )
        if p_id in existentes:
            atualizadas += 1
        else:
            inseridas += 1
            existentes.add(p_id)

    return {"inseridas": inseridas, "atualizadas": atualizadas}


# ============================================================================
# FUNCAO A5: descobrir_filmes_temporada + sincronizar_filme_tmdb
# ============================================================================
def descobrir_filmes_temporada(
    client: httpx.Client,
    inicio_elegibilidade: date,
    fim_elegibilidade: date,
    api_key: str,
    popularidade_minima: float = 5.0,
    max_filmes: Optional[int] = None,
) -> List[int]:
    """
    Consulta paginada ao endpoint /discover/movie da TMDB (Secao 4.3.1):
      - region=US, with_release_type=2|3 (estreia comercial nos cinemas)
      - janela [inicio_elegibilidade, fim_elegibilidade]
      - ordenado por popularity.desc, parando abaixo do piso definido
      - ignora genero Cinema TV (10770) e deduplica tmdb_id entre paginas (Secao 4.3.2)
    """
    url = f"{TMDB_BASE_URL}/discover/movie"
    headers = obter_headers(api_key)
    ids_descobertos: List[int] = []
    vistos = set()

    pagina = 1
    total_paginas = 1
    atingiu_piso = False

    while pagina <= total_paginas and pagina <= 500 and not atingiu_piso:
        params = obter_params(
            api_key,
            {
                "region": "US",
                "with_release_type": "2|3",
                "release_date.gte": inicio_elegibilidade.isoformat(),
                "release_date.lte": fim_elegibilidade.isoformat(),
                "sort_by": "popularity.desc",
                "without_genres": "10770",
                "include_adult": "false",
                "language": "pt-BR",
                "page": pagina,
            },
        )
        resp = requisitar_com_retry(client, url, params=params, headers=headers)
        resp.raise_for_status()
        dados = resp.json()
        total_paginas = int(dados.get("total_pages") or 1)
        resultados = dados.get("results") or []
        if not resultados:
            break

        for item in resultados:
            pop = float(item.get("popularity") or 0.0)
            if pop < popularidade_minima:
                atingiu_piso = True
                break
            movie_id = item.get("id")
            if movie_id and movie_id not in vistos:
                vistos.add(movie_id)
                ids_descobertos.append(int(movie_id))
                if max_filmes and len(ids_descobertos) >= max_filmes:
                    return ids_descobertos

        pagina += 1

    return ids_descobertos


def _buscar_sinopse_ingles(client: httpx.Client, movie_id: int, api_key: str) -> Optional[str]:
    """Fallback da Secao 4.3.2: busca sinopse em en-US quando pt-BR vem vazia."""
    url = f"{TMDB_BASE_URL}/movie/{movie_id}"
    resp = requisitar_com_retry(
        client,
        url,
        params=obter_params(api_key, {"language": "en-US"}),
        headers=obter_headers(api_key),
    )
    if resp.status_code == 200:
        overview = (resp.json().get("overview") or "").strip()
        return overview or None
    return None


def _agrupar_elenco_top10(cast_raw: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Seleciona os 10 primeiros do cast por cast[].order (RN10).
    Se o mesmo ator interpretar dois personagens no mesmo filme, gera um unico
    credito ELENCO com os personagens separados por ' / ' (Secao 4.3.2).
    """
    ordenado = sorted(cast_raw, key=lambda x: x.get("order", 999))[:10]
    agrupado: Dict[int, Dict[str, Any]] = {}

    for item in ordenado:
        person_id = item.get("id")
        nome = (item.get("name") or "").strip()
        if not person_id or not nome:
            continue
        char = (item.get("character") or "").strip() or "Não informado"
        ordem = item.get("order")
        if ordem is not None and int(ordem) < 0:
            ordem = 0

        if person_id not in agrupado:
            agrupado[person_id] = {
                "person_id": int(person_id),
                "nome": nome,
                "profile_path": item.get("profile_path"),
                "known_for_department": item.get("known_for_department") or "Acting",
                "characters": [char],
                "credit_id": item.get("credit_id"),
                "ordem": int(ordem) if ordem is not None else None,
            }
        else:
            if char not in agrupado[person_id]["characters"]:
                agrupado[person_id]["characters"].append(char)

    resultado = []
    for dados in agrupado.values():
        dados["character_name"] = " / ".join(dados["characters"])[:255]
        resultado.append(dados)
    return resultado


def _agrupar_crew_chave(crew_raw: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Filtra funcoes-chave da equipe tecnica (RN10/RN11) e deduplica por (person_id, funcao),
    ex.: Screenplay e Writer mapeiam ambos para ROTEIRISTA (Secao 4.3.2).
    """
    vistos = set()
    resultado = []
    for item in crew_raw:
        job = item.get("job")
        funcao_db = CREW_JOBS_MAP.get(job)
        if not funcao_db:
            continue
        person_id = item.get("id")
        nome = (item.get("name") or "").strip()
        if not person_id or not nome:
            continue
        chave = (int(person_id), funcao_db)
        if chave in vistos:
            continue
        vistos.add(chave)
        resultado.append(
            {
                "person_id": int(person_id),
                "nome": nome,
                "profile_path": item.get("profile_path"),
                "known_for_department": item.get("department"),
                "funcao": funcao_db,
                "credit_id": item.get("credit_id"),
            }
        )
    return resultado


def sincronizar_filme_tmdb(
    cur,
    client: httpx.Client,
    movie_id: int,
    ano_edicao: int,
    api_key: str,
    generos_map: Dict[int, Tuple[int, float]],
) -> Dict[str, Any]:
    """
    Unidade transacional por filme da Funcao A5 (sincronizar_filmes_temporada):
      - Busca detalhes em pt-BR (com fallback de sinopse em en-US), release_dates e credits
      - Aplica RN1 (estreia comercial EUA), RN2 (minimo 1 genero, preserva Biografia),
        RN7 (recalcula oscar_buzz_score preservando notas OMDb existentes),
        RN8 (reassociacao de edicao ou pendencia se edicao de destino nao existir),
        RN10/RN11 (recorte de creditos preservando candidatos)
    """
    url_movie = f"{TMDB_BASE_URL}/movie/{movie_id}"
    params = obter_params(api_key, {"language": "pt-BR", "append_to_response": "credits,release_dates"})
    headers = obter_headers(api_key)

    resp = requisitar_com_retry(client, url_movie, params=params, headers=headers)
    if resp.status_code == 404:
        return {"status": "removido_fonte", "tmdb_id": movie_id}
    if resp.status_code != 200:
        registrar_quarentena("A5", movie_id, f"HTTP {resp.status_code} ao buscar /movie/{movie_id}")
        return {"status": "quarentena", "tmdb_id": movie_id}

    filme = resp.json()
    gen_ids = [g.get("id") for g in filme.get("genres", []) if g.get("id") is not None]

    # Filmes de Cinema TV (10770) sao ignorados conforme spec A5 / RN2
    if 10770 in gen_ids:
        return {"status": "ignorado_tv", "tmdb_id": movie_id}

    titulo = (filme.get("title") or filme.get("original_title") or "").strip()
    titulo_original = (filme.get("original_title") or titulo).strip()
    if not titulo:
        registrar_quarentena("A5", movie_id, "Titulo ausente na resposta da TMDB", {"id": movie_id})
        return {"status": "quarentena", "tmdb_id": movie_id}

    # RN1: data de estreia comercial nos EUA (tipos 2 ou 3) ou fallback para release_date principal
    release_date = extrair_estreia_comercial_eua(filme.get("release_dates") or {}, filme.get("release_date"))
    if release_date is None:
        registrar_quarentena("A5", movie_id, "RN1: Data de lancamento ausente ou invalida", {"release_date": filme.get("release_date")})
        return {"status": "quarentena", "tmdb_id": movie_id}

    # RN2: exige ao menos 1 genero mapeado na base
    ids_generos_db = [generos_map[g_id][0] for g_id in gen_ids if g_id in generos_map]
    if not ids_generos_db:
        registrar_quarentena("A5", movie_id, "RN2: Nenhum genero mapeado encontrado para o filme", {"genres": gen_ids})
        return {"status": "quarentena", "tmdb_id": movie_id}

    # RN8: determina a edicao cuja janela cobre release_date
    cur.execute(
        """
        SELECT ano_edicao
        FROM edicao
        WHERE %s BETWEEN inicio_elegibilidade AND fim_elegibilidade
        LIMIT 1;
        """,
        (release_date,),
    )
    edicao_row = cur.fetchone()
    if not edicao_row:
        # Edicao de destino ainda nao cadastrada: nao altera filme existente e marca pendencia (RN8)
        return {"status": "pendente", "tmdb_id": movie_id, "titulo": titulo, "release_date": release_date.isoformat()}

    ano_destino = int(edicao_row["ano_edicao"])

    # Verifica se o filme ja existe (e guarda dados da OMDb para recalculo fiel do Buzz Score)
    cur.execute(
        """
        SELECT ano_edicao, imdb_rating, metascore, premios_texto
        FROM filme
        WHERE tmdb_id = %s;
        """,
        (movie_id,),
    )
    filme_existente = cur.fetchone()

    sinopse = (filme.get("overview") or "").strip() or None
    if sinopse is None:
        sinopse = _buscar_sinopse_ingles(client, movie_id, api_key)

    poster_path = filme.get("poster_path") or None
    runtime_raw = filme.get("runtime")
    duracao_min = int(runtime_raw) if (isinstance(runtime_raw, int) and runtime_raw > 0) else None
    popularidade = max(0.0, float(filme.get("popularity") or 0.0))
    imdb_id = (filme.get("imdb_id") or "").strip() or None

    # Upsert inicial em FILME (score sera consolidado logo apos atualizar generos)
    cur.execute(
        """
        INSERT INTO filme (
            tmdb_id, imdb_id, titulo, titulo_original, sinopse, poster_path,
            release_date, duracao_min, popularidade, oscar_buzz_score, ano_edicao
        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 0.00, %s)
        ON CONFLICT (tmdb_id) DO UPDATE SET
            imdb_id = COALESCE(EXCLUDED.imdb_id, filme.imdb_id),
            titulo = EXCLUDED.titulo,
            titulo_original = EXCLUDED.titulo_original,
            sinopse = COALESCE(EXCLUDED.sinopse, filme.sinopse),
            poster_path = COALESCE(EXCLUDED.poster_path, filme.poster_path),
            release_date = EXCLUDED.release_date,
            duracao_min = COALESCE(EXCLUDED.duracao_min, filme.duracao_min),
            popularidade = EXCLUDED.popularidade,
            ano_edicao = EXCLUDED.ano_edicao;
        """,
        (
            movie_id,
            imdb_id,
            titulo,
            titulo_original,
            sinopse,
            poster_path,
            release_date,
            duracao_min,
            popularidade,
            ano_destino,
        ),
    )

    # Paises de Origem (1FN)
    paises = filme.get("origin_country") or [p.get("iso_3166_1") for p in filme.get("production_countries", [])]
    cur.execute("DELETE FROM filme_pais_origem WHERE tmdb_id = %s;", (movie_id,))
    for p in sorted(set(filter(None, paises))):
        cur.execute(
            """
            INSERT INTO filme_pais_origem (tmdb_id, codigo_pais)
            VALUES (%s, %s) ON CONFLICT DO NOTHING;
            """,
            (movie_id, str(p)[:10]),
        )

    # Generos N:M — substitui APENAS generos da TMDB, preservando 'Biografia' da OMDb (RN2)
    cur.execute(
        """
        DELETE FROM filme_genero
        WHERE tmdb_id = %s
          AND id_genero IN (SELECT id_genero FROM genero WHERE tmdb_genre_id IS NOT NULL);
        """,
        (movie_id,),
    )
    for db_id in set(ids_generos_db):
        cur.execute(
            """
            INSERT INTO filme_genero (tmdb_id, id_genero)
            VALUES (%s, %s) ON CONFLICT DO NOTHING;
            """,
            (movie_id, db_id),
        )

    # Recalcula oscar_buzz_score considerando todos os generos atuais (incl. Biografia) + notas existentes
    cur.execute(
        """
        SELECT g.peso_academia
        FROM filme_genero fg
        JOIN genero g ON g.id_genero = fg.id_genero
        WHERE fg.tmdb_id = %s;
        """,
        (movie_id,),
    )
    pesos_atuais = [float(r["peso_academia"]) for r in cur.fetchall()]
    imdb_rating = float(filme_existente["imdb_rating"]) if (filme_existente and filme_existente["imdb_rating"] is not None) else None
    metascore = int(filme_existente["metascore"]) if (filme_existente and filme_existente["metascore"] is not None) else None
    premios_texto = filme_existente["premios_texto"] if filme_existente else None

    score_recalculado = calcular_oscar_buzz_score(
        popularity=popularidade,
        generos_pesos=pesos_atuais,
        imdb_rating=imdb_rating,
        metascore=metascore,
        awards_text=premios_texto,
    )
    cur.execute("UPDATE filme SET oscar_buzz_score = %s WHERE tmdb_id = %s;", (score_recalculado, movie_id))

    # Creditos: Top 10 Cast + Crew Chave (RN10 e RN11)
    credits = filme.get("credits") or {}
    elenco = _agrupar_elenco_top10(credits.get("cast") or [])
    equipe = _agrupar_crew_chave(credits.get("crew") or [])

    creditos_novos = set()
    creditos_gravados = 0

    for cast in elenco:
        cur.execute(
            """
            INSERT INTO profissional (tmdb_person_id, nome, profile_path, known_for_department)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (tmdb_person_id) DO UPDATE SET
                nome = EXCLUDED.nome,
                profile_path = COALESCE(EXCLUDED.profile_path, profissional.profile_path),
                known_for_department = COALESCE(EXCLUDED.known_for_department, profissional.known_for_department);
            """,
            (cast["person_id"], cast["nome"], cast["profile_path"], cast["known_for_department"]),
        )
        cur.execute(
            """
            INSERT INTO credito (tmdb_id, tmdb_person_id, funcao, character_name, credit_id, ordem_elenco)
            VALUES (%s, %s, 'ELENCO', %s, %s, %s)
            ON CONFLICT (tmdb_id, tmdb_person_id, funcao) DO UPDATE SET
                character_name = EXCLUDED.character_name,
                credit_id = COALESCE(EXCLUDED.credit_id, credito.credit_id),
                ordem_elenco = EXCLUDED.ordem_elenco;
            """,
            (movie_id, cast["person_id"], cast["character_name"], cast["credit_id"], cast["ordem"]),
        )
        creditos_novos.add((cast["person_id"], "ELENCO"))
        creditos_gravados += 1

    for crew in equipe:
        cur.execute(
            """
            INSERT INTO profissional (tmdb_person_id, nome, profile_path, known_for_department)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (tmdb_person_id) DO UPDATE SET
                nome = EXCLUDED.nome,
                profile_path = COALESCE(EXCLUDED.profile_path, profissional.profile_path),
                known_for_department = COALESCE(EXCLUDED.known_for_department, profissional.known_for_department);
            """,
            (crew["person_id"], crew["nome"], crew["profile_path"], crew["known_for_department"]),
        )
        cur.execute(
            """
            INSERT INTO credito (tmdb_id, tmdb_person_id, funcao, character_name, credit_id, ordem_elenco)
            VALUES (%s, %s, %s, NULL, %s, NULL)
            ON CONFLICT (tmdb_id, tmdb_person_id, funcao) DO UPDATE SET
                credit_id = COALESCE(EXCLUDED.credit_id, credito.credit_id);
            """,
            (movie_id, crew["person_id"], crew["funcao"], crew["credit_id"]),
        )
        creditos_novos.add((crew["person_id"], crew["funcao"]))
        creditos_gravados += 1

    # Remove creditos fora do recorte, PRESERVANDO creditos de profissionais com candidatura (RN10)
    cur.execute(
        """
        SELECT cr.tmdb_person_id, cr.funcao
        FROM credito cr
        WHERE cr.tmdb_id = %s
          AND NOT EXISTS (
              SELECT 1
              FROM candidatura cand
              JOIN categoria cat ON cat.id_categoria = cand.id_categoria
              WHERE cand.tmdb_id = cr.tmdb_id
                AND cand.tmdb_person_id = cr.tmdb_person_id
                AND cat.escopo = 'INDIVIDUAL'
                AND cat.funcao_exigida = cr.funcao
          );
        """,
        (movie_id,),
    )
    creditos_removidos = 0
    for row in cur.fetchall():
        par = (int(row["tmdb_person_id"]), row["funcao"])
        if par not in creditos_novos:
            cur.execute(
                "DELETE FROM credito WHERE tmdb_id = %s AND tmdb_person_id = %s AND funcao = %s;",
                (movie_id, par[0], par[1]),
            )
            creditos_removidos += 1

    if filme_existente is None:
        acao = "inserido"
    elif int(filme_existente["ano_edicao"]) != ano_destino:
        acao = "reassociado"
    else:
        acao = "atualizado"

    return {
        "status": acao,
        "tmdb_id": movie_id,
        "titulo": titulo,
        "ano_edicao": ano_destino,
        "buzz_score": score_recalculado,
        "creditos_gravados": creditos_gravados,
        "creditos_removidos": creditos_removidos,
    }


def sincronizar_filmes_temporada(
    ano_edicao: int,
    api_key: str,
    popularidade_minima: float = 5.0,
    max_filmes: Optional[int] = None,
    retomar_checkpoint: bool = True,
) -> Dict[str, Any]:
    """
    Orquestracao completa da Funcao A5 (sincronizar_filmes_temporada):
      - Uma transacao propria por filme (Secao 4.3.3)
      - Checkpoint apos cada filme e disjuntor de 20% em quarentena (Secao 4.3.2)
    """
    with get_db_cursor(commit=False) as cur:
        cur.execute(
            "SELECT inicio_elegibilidade, fim_elegibilidade FROM edicao WHERE ano_edicao = %s;",
            (ano_edicao,),
        )
        edicao = cur.fetchone()
        if not edicao:
            raise ValueError(f"Edição {ano_edicao} não está cadastrada em EDICAO.")

        cur.execute("SELECT id_genero, tmdb_genre_id, peso_academia FROM genero WHERE tmdb_genre_id IS NOT NULL;")
        generos_map = {
            int(r["tmdb_genre_id"]): (int(r["id_genero"]), float(r["peso_academia"]))
            for r in cur.fetchall()
        }

        # Filmes ja existentes na base continuam sendo atualizados mesmo abaixo do piso (Secao 4.3.1)
        cur.execute("SELECT tmdb_id FROM filme WHERE ano_edicao = %s ORDER BY tmdb_id;", (ano_edicao,))
        ids_existentes = [int(r["tmdb_id"]) for r in cur.fetchall()]

    resumo = {
        "inseridos": 0,
        "atualizados": 0,
        "reassociados": 0,
        "pendentes": 0,
        "ignorados_tv": 0,
        "removidos_fonte": [],
        "quarentena": 0,
        "creditos_gravados": 0,
        "creditos_removidos": 0,
        "interrompido_quarentena": False,
    }

    with httpx.Client(timeout=20.0) as client:
        ids_descobertos = descobrir_filmes_temporada(
            client=client,
            inicio_elegibilidade=edicao["inicio_elegibilidade"],
            fim_elegibilidade=edicao["fim_elegibilidade"],
            api_key=api_key,
            popularidade_minima=popularidade_minima,
            max_filmes=max_filmes,
        )

        # Combina descobertos + ja cadastrados sem duplicar, mantendo ordem deterministica
        todos_ids = list(dict.fromkeys(ids_descobertos + ids_existentes))
        if max_filmes:
            todos_ids = todos_ids[:max_filmes]

        ultimo_cp = carregar_checkpoint("A5", ano_edicao) if retomar_checkpoint else None
        if ultimo_cp is not None and ultimo_cp in todos_ids:
            idx = todos_ids.index(ultimo_cp)
            todos_ids = todos_ids[idx + 1 :]
            print(f"  [A5] Retomando a partir do checkpoint (após tmdb_id={ultimo_cp}). Restam {len(todos_ids)} filmes.")

        processados = 0
        for movie_id in todos_ids:
            processados += 1
            try:
                with get_db_cursor(commit=True) as cur:
                    res = sincronizar_filme_tmdb(
                        cur=cur,
                        client=client,
                        movie_id=movie_id,
                        ano_edicao=ano_edicao,
                        api_key=api_key,
                        generos_map=generos_map,
                    )
            except Exception as exc:
                registrar_quarentena("A5", movie_id, f"Erro transacional: {exc}")
                resumo["quarentena"] += 1
                if deve_interromper_por_quarentena(processados, resumo["quarentena"]):
                    resumo["interrompido_quarentena"] = True
                    break
                continue

            st = res["status"]
            if st == "inserido":
                resumo["inseridos"] += 1
            elif st == "atualizado":
                resumo["atualizados"] += 1
            elif st == "reassociado":
                resumo["reassociados"] += 1
            elif st == "pendente":
                resumo["pendentes"] += 1
            elif st == "ignorado_tv":
                resumo["ignorados_tv"] += 1
            elif st == "removido_fonte":
                resumo["removidos_fonte"].append(movie_id)
            elif st == "quarentena":
                resumo["quarentena"] += 1

            resumo["creditos_gravados"] += res.get("creditos_gravados", 0)
            resumo["creditos_removidos"] += res.get("creditos_removidos", 0)
            salvar_checkpoint("A5", ano_edicao, movie_id)

            if deve_interromper_por_quarentena(processados, resumo["quarentena"]):
                resumo["interrompido_quarentena"] = True
                break

    if not resumo["interrompido_quarentena"]:
        limpar_checkpoint("A5", ano_edicao)

    return resumo


# ============================================================================
# FUNCAO A7: atualizar_catalogo_streaming
# ============================================================================
def atualizar_catalogo_streaming_filme(
    cur,
    client: httpx.Client,
    tmdb_id: int,
    api_key: str,
    plataformas_conhecidas: set,
) -> Dict[str, int]:
    """
    Atualiza as ofertas de streaming no Brasil (flatrate/rent/buy) de um filme
    dentro de uma unica transacao (RN3, RN4 e Secao 4.3.3).
    """
    url = f"{TMDB_BASE_URL}/movie/{tmdb_id}/watch/providers"
    resp = requisitar_com_retry(client, url, params=obter_params(api_key), headers=obter_headers(api_key))
    if resp.status_code != 200:
        return {"inseridas": 0, "mantidas": 0, "removidas": 0, "erro": 1}

    br_data = (resp.json().get("results") or {}).get("BR") or {}

    ofertas_novas = set()
    provedores_info: Dict[int, Tuple[str, Optional[str]]] = {}
    for mod_key, mod_db in MODALIDADES_MAP.items():
        for prov in br_data.get(mod_key) or []:
            p_id = prov.get("provider_id")
            p_nome = prov.get("provider_name")
            p_logo = prov.get("logo_path")
            if p_id is not None and p_nome:
                ofertas_novas.add((int(p_id), mod_db))
                provedores_info[int(p_id)] = (p_nome, p_logo)

    # Se aparecer provider_id ainda nao cadastrado, garante cadastro em PLATAFORMA (spec A7)
    faltantes = {p_id for p_id, _ in ofertas_novas if p_id not in plataformas_conhecidas}
    if faltantes:
        carregar_plataformas_tmdb(cur, api_key, client=client)
        cur.execute("SELECT provider_id FROM plataforma;")
        plataformas_conhecidas.clear()
        plataformas_conhecidas.update(int(r["provider_id"]) for r in cur.fetchall())
        for p_id in faltantes:
            if p_id not in plataformas_conhecidas and p_id in provedores_info:
                p_nome, p_logo = provedores_info[p_id]
                cur.execute(
                    """
                    INSERT INTO plataforma (provider_id, nome, logo_path)
                    VALUES (%s, %s, %s)
                    ON CONFLICT (provider_id) DO NOTHING;
                    """,
                    (p_id, p_nome, p_logo),
                )
                plataformas_conhecidas.add(p_id)

    cur.execute("SELECT provider_id, modalidade FROM disponibilidade WHERE tmdb_id = %s;", (tmdb_id,))
    ofertas_atuais = {(int(r["provider_id"]), r["modalidade"]) for r in cur.fetchall()}

    para_remover = ofertas_atuais - ofertas_novas
    para_manter = ofertas_atuais & ofertas_novas
    para_inserir = ofertas_novas - ofertas_atuais

    for p_id, mod_db in para_remover:
        cur.execute(
            "DELETE FROM disponibilidade WHERE tmdb_id = %s AND provider_id = %s AND modalidade = %s;",
            (tmdb_id, p_id, mod_db),
        )

    for p_id, mod_db in para_manter:
        cur.execute(
            "UPDATE disponibilidade SET data_coleta = CURRENT_DATE WHERE tmdb_id = %s AND provider_id = %s AND modalidade = %s;",
            (tmdb_id, p_id, mod_db),
        )

    for p_id, mod_db in para_inserir:
        cur.execute(
            """
            INSERT INTO disponibilidade (tmdb_id, provider_id, modalidade, data_coleta)
            VALUES (%s, %s, %s, CURRENT_DATE)
            ON CONFLICT (tmdb_id, provider_id, modalidade) DO UPDATE SET data_coleta = CURRENT_DATE;
            """,
            (tmdb_id, p_id, mod_db),
        )

    return {"inseridas": len(para_inserir), "mantidas": len(para_manter), "removidas": len(para_remover), "erro": 0}


def atualizar_catalogo_streaming(ano_edicao: int, api_key: str) -> Dict[str, int]:
    """
    Executa Funcao A7 para todos os filmes da edicao, com uma transacao por filme.
    """
    with get_db_cursor(commit=False) as cur:
        cur.execute("SELECT 1 FROM edicao WHERE ano_edicao = %s;", (ano_edicao,))
        if not cur.fetchone():
            raise ValueError(f"Edição {ano_edicao} não está cadastrada em EDICAO.")

        cur.execute("SELECT tmdb_id FROM filme WHERE ano_edicao = %s ORDER BY tmdb_id;", (ano_edicao,))
        filmes_ids = [int(r["tmdb_id"]) for r in cur.fetchall()]

        cur.execute("SELECT provider_id FROM plataforma;")
        plataformas_conhecidas = {int(r["provider_id"]) for r in cur.fetchall()}

    totais = {"filmes": 0, "inseridas": 0, "mantidas": 0, "removidas": 0, "erros": 0}
    with httpx.Client(timeout=15.0) as client:
        for tmdb_id in filmes_ids:
            with get_db_cursor(commit=True) as cur:
                res = atualizar_catalogo_streaming_filme(cur, client, tmdb_id, api_key, plataformas_conhecidas)
            totais["filmes"] += 1
            totais["inseridas"] += res["inseridas"]
            totais["mantidas"] += res["mantidas"]
            totais["removidas"] += res["removidas"]
            totais["erros"] += res["erro"]

    return totais
