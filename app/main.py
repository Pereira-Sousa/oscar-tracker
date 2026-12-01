"""
Aplicacao Web Oscar Tracker (FastAPI + PostgreSQL 16 via psycopg3).
Implementa as consultas principais da Etapa 3 (C1, C2, C3, C4) e os endpoints
de curadoria (A8 e A9) com garantias transacionais da Secao 4.3.3.
"""
from collections import OrderedDict
import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
import httpx
import psycopg
from pydantic import BaseModel, Field

from app.config import settings
from app.database import get_db_cursor
from scripts.carga_tmdb import CREW_JOBS_MAP, TMDB_BASE_URL, obter_headers, obter_params

app = FastAPI(
    title="Oscar Tracker API",
    description="Monitor Analítico e Rastreador de Filmes para a Temporada do Oscar - IMD0401 (UFRN)",
    version="1.1.0",
)

BASE_DIR = Path(__file__).resolve().parent
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))

MESES_PT = {
    1: "Janeiro",
    2: "Fevereiro",
    3: "Março",
    4: "Abril",
    5: "Maio",
    6: "Junho",
    7: "Julho",
    8: "Agosto",
    9: "Setembro",
    10: "Outubro",
    11: "Novembro",
    12: "Dezembro",
}

STATUS_FILME_VALIDOS = {"LANCADO", "FUTURO", "TODOS"}
MODALIDADES_VALIDAS = {"ASSINATURA", "ALUGUEL", "COMPRA"}
ORDENS_VALIDAS = {"BUZZ_SCORE_DESC", "DATA_ASC", "POPULARIDADE_DESC"}
STATUS_CANDIDATURA_VALIDOS = {"COTADO", "INDICADO", "VENCEDOR"}


# ============================================================================
# HELPERS DE VALIDACAO DE ENTRADA (Erro 400 com nome do campo - Spec C1/C3/C4)
# ============================================================================
def _parse_optional_int(valor: Optional[str], campo: str) -> Optional[int]:
    if valor is None or str(valor).strip() == "":
        return None
    try:
        return int(str(valor).strip())
    except ValueError:
        raise HTTPException(status_code=400, detail=f"Parâmetro inválido: {campo} deve ser um número inteiro.")


def _parse_optional_float(valor: Optional[str], campo: str) -> Optional[float]:
    if valor is None or str(valor).strip() == "":
        return None
    try:
        return float(str(valor).strip().replace(",", "."))
    except ValueError:
        raise HTTPException(status_code=400, detail=f"Parâmetro inválido: {campo} deve ser um número decimal.")


def _parse_optional_str(valor: Optional[str]) -> Optional[str]:
    if valor is None:
        return None
    limpo = valor.strip()
    return limpo if limpo != "" else None


def resolver_edicao_padrao(cur) -> int:
    """
    Regra da Spec C4 (pagina 27):
    Retorna a edicao mais antiga cuja data_cerimonia ainda nao passou.
    Caso todas ja tenham passado, retorna a edicao mais recente cadastrada.
    """
    cur.execute(
        """
        SELECT ano_edicao
        FROM edicao
        WHERE data_cerimonia >= CURRENT_DATE
        ORDER BY data_cerimonia ASC
        LIMIT 1;
        """
    )
    row = cur.fetchone()
    if row:
        return int(row["ano_edicao"])

    cur.execute("SELECT ano_edicao FROM edicao ORDER BY ano_edicao DESC LIMIT 1;")
    row = cur.fetchone()
    if row:
        return int(row["ano_edicao"])

    raise HTTPException(
        status_code=503,
        detail="Nenhuma edição cadastrada em EDICAO. Execute database/seed.sql antes de iniciar a aplicação.",
    )


def _garantir_edicao_existe(cur, ano_edicao: int) -> Dict[str, Any]:
    cur.execute(
        "SELECT ano_edicao, inicio_elegibilidade, fim_elegibilidade, data_cerimonia FROM edicao WHERE ano_edicao = %s;",
        (ano_edicao,),
    )
    row = cur.fetchone()
    if not row:
        raise HTTPException(status_code=400, detail=f"Parâmetro inválido: ano ({ano_edicao}) não existe em EDICAO.")
    return row


def _agrupar_filmes_por_mes(filmes: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Agrupa filmes por (ano, mes) em ordem cronologica, mantendo a ordenacao interna escolhida."""
    grupos: Dict[tuple, Dict[str, Any]] = {}
    for f in filmes:
        rd = f["release_date"]
        if isinstance(rd, str):
            rd = datetime.date.fromisoformat(rd[:10])
        chave = (rd.year, rd.month)
        if chave not in grupos:
            grupos[chave] = {
                "ano": rd.year,
                "mes_num": rd.month,
                "mes_nome": MESES_PT.get(rd.month, str(rd.month)),
                "filmes": [],
            }
        grupos[chave]["filmes"].append(f)

    return [grupos[k] for k in sorted(grupos.keys())]


# ============================================================================
# FUNCAO C4: listar_opcoes_de_filtro
# ============================================================================
def obter_opcoes_filtro(ano_edicao: Optional[int] = None) -> Dict[str, Any]:
    with get_db_cursor(commit=False, read_only=True) as cur:
        if ano_edicao is None:
            ano_resolvido = resolver_edicao_padrao(cur)
        else:
            _garantir_edicao_existe(cur, ano_edicao)
            ano_resolvido = ano_edicao

        cur.execute("SELECT ano_edicao, data_cerimonia FROM edicao ORDER BY ano_edicao DESC;")
        edicoes = cur.fetchall()

        cur.execute(
            """
            SELECT DISTINCT g.id_genero, g.nome
            FROM genero g
            JOIN filme_genero fg ON g.id_genero = fg.id_genero
            JOIN filme f ON fg.tmdb_id = f.tmdb_id
            WHERE f.ano_edicao = %s
            ORDER BY g.nome;
            """,
            (ano_resolvido,),
        )
        generos = cur.fetchall()

        cur.execute(
            """
            SELECT DISTINCT p.provider_id, p.nome, p.logo_path
            FROM plataforma p
            JOIN disponibilidade d ON p.provider_id = d.provider_id
            JOIN filme f ON d.tmdb_id = f.tmdb_id
            WHERE f.ano_edicao = %s
            ORDER BY p.nome;
            """,
            (ano_resolvido,),
        )
        plataformas = cur.fetchall()

        cur.execute("SELECT id_categoria, nome, escopo FROM categoria ORDER BY escopo, nome;")
        categorias = cur.fetchall()

        return {
            "ano_edicao": ano_resolvido,
            "edicoes": edicoes,
            "generos": generos,
            "plataformas": plataformas,
            "categorias": categorias,
            "modalidades": ["ASSINATURA", "ALUGUEL", "COMPRA"],
            "meses": [{"num": num, "nome": nome} for num, nome in MESES_PT.items()],
        }


# ============================================================================
# FUNCAO C1: consultar_linha_do_tempo
# ============================================================================
def consultar_linha_do_tempo(
    ano_edicao: Optional[int] = None,
    mes: Optional[int] = None,
    status_filme: str = "TODOS",
    id_genero: Optional[int] = None,
    provider_id: Optional[int] = None,
    modalidade: Optional[str] = None,
    id_categoria: Optional[int] = None,
    nota_min: Optional[float] = None,
    nota_max: Optional[float] = None,
    busca: Optional[str] = None,
    ordem: str = "BUZZ_SCORE_DESC",
    pagina: int = 1,
    tamanho_pagina: int = 20,
) -> Dict[str, Any]:
    # Validacoes previas (Spec C1: entrada invalida retorna 400 com nome do campo e nada e lido)
    if mes is not None and not (1 <= mes <= 12):
        raise HTTPException(status_code=400, detail="Parâmetro inválido: mes deve estar entre 1 e 12.")

    status_norm = (status_filme or "TODOS").upper()
    if status_norm not in STATUS_FILME_VALIDOS:
        raise HTTPException(status_code=400, detail="Parâmetro inválido: status deve ser LANCADO, FUTURO ou TODOS.")

    mod_norm = modalidade.upper() if modalidade else None
    if mod_norm is not None and mod_norm not in MODALIDADES_VALIDAS:
        raise HTTPException(status_code=400, detail="Parâmetro inválido: modalidade deve ser ASSINATURA, ALUGUEL ou COMPRA.")

    if nota_min is not None and not (0.0 <= nota_min <= 10.0):
        raise HTTPException(status_code=400, detail="Parâmetro inválido: nota_min deve estar entre 0.0 e 10.0.")
    if nota_max is not None and not (0.0 <= nota_max <= 10.0):
        raise HTTPException(status_code=400, detail="Parâmetro inválido: nota_max deve estar entre 0.0 e 10.0.")
    if nota_min is not None and nota_max is not None and nota_min > nota_max:
        raise HTTPException(status_code=400, detail="Parâmetro inválido: nota_min não pode ser maior que nota_max.")

    ordem_norm = (ordem or "BUZZ_SCORE_DESC").upper()
    if ordem_norm not in ORDENS_VALIDAS:
        raise HTTPException(status_code=400, detail="Parâmetro inválido: ordem inválida.")

    if pagina < 1:
        raise HTTPException(status_code=400, detail="Parâmetro inválido: pagina deve ser >= 1.")
    if not (1 <= tamanho_pagina <= 50):
        raise HTTPException(status_code=400, detail="Parâmetro inválido: tamanho_pagina deve estar entre 1 e 50.")

    with get_db_cursor(commit=False, read_only=True) as cur:
        if ano_edicao is None:
            ano_resolvido = resolver_edicao_padrao(cur)
        else:
            _garantir_edicao_existe(cur, ano_edicao)
            ano_resolvido = ano_edicao

        # Valida existencia de chaves estrangeiras de filtro quando informadas (Spec C1)
        if id_genero is not None:
            cur.execute("SELECT 1 FROM genero WHERE id_genero = %s;", (id_genero,))
            if not cur.fetchone():
                raise HTTPException(status_code=400, detail="Parâmetro inválido: id_genero não existe em GENERO.")
        if provider_id is not None:
            cur.execute("SELECT 1 FROM plataforma WHERE provider_id = %s;", (provider_id,))
            if not cur.fetchone():
                raise HTTPException(status_code=400, detail="Parâmetro inválido: provider_id não existe em PLATAFORMA.")
        if id_categoria is not None:
            cur.execute("SELECT 1 FROM categoria WHERE id_categoria = %s;", (id_categoria,))
            if not cur.fetchone():
                raise HTTPException(status_code=400, detail="Parâmetro inválido: id_categoria não existe em CATEGORIA.")

        filtros = ["f.ano_edicao = %(ano_edicao)s"]
        params: Dict[str, Any] = {"ano_edicao": ano_resolvido}

        if status_norm == "LANCADO":
            filtros.append("f.release_date <= CURRENT_DATE")
        elif status_norm == "FUTURO":
            filtros.append("f.release_date > CURRENT_DATE")

        if mes is not None:
            filtros.append("EXTRACT(MONTH FROM f.release_date) = %(mes)s")
            params["mes"] = mes

        if id_genero is not None:
            filtros.append(
                "EXISTS (SELECT 1 FROM filme_genero fg WHERE fg.tmdb_id = f.tmdb_id AND fg.id_genero = %(id_genero)s)"
            )
            params["id_genero"] = id_genero

        if provider_id is not None and mod_norm is not None:
            filtros.append(
                "EXISTS (SELECT 1 FROM disponibilidade d WHERE d.tmdb_id = f.tmdb_id AND d.provider_id = %(provider_id)s AND d.modalidade = %(modalidade)s)"
            )
            params["provider_id"] = provider_id
            params["modalidade"] = mod_norm
        elif provider_id is not None:
            filtros.append(
                "EXISTS (SELECT 1 FROM disponibilidade d WHERE d.tmdb_id = f.tmdb_id AND d.provider_id = %(provider_id)s)"
            )
            params["provider_id"] = provider_id
        elif mod_norm is not None:
            filtros.append(
                "EXISTS (SELECT 1 FROM disponibilidade d WHERE d.tmdb_id = f.tmdb_id AND d.modalidade = %(modalidade)s)"
            )
            params["modalidade"] = mod_norm

        if id_categoria is not None:
            filtros.append(
                "EXISTS (SELECT 1 FROM candidatura c WHERE c.tmdb_id = f.tmdb_id AND c.id_categoria = %(id_categoria)s)"
            )
            params["id_categoria"] = id_categoria

        # RN7: filtro de nota usa imdb_rating e exclui filmes sem nota (NULL)
        if nota_min is not None:
            filtros.append("f.imdb_rating >= %(nota_min)s")
            params["nota_min"] = nota_min
        if nota_max is not None:
            filtros.append("f.imdb_rating <= %(nota_max)s")
            params["nota_max"] = nota_max

        if busca:
            filtros.append("(f.titulo ILIKE %(busca)s OR f.titulo_original ILIKE %(busca)s)")
            params["busca"] = f"%{busca}%"

        order_clause = "f.oscar_buzz_score DESC, f.popularidade DESC"
        if ordem_norm == "DATA_ASC":
            order_clause = "f.release_date ASC, f.oscar_buzz_score DESC"
        elif ordem_norm == "POPULARIDADE_DESC":
            order_clause = "f.popularidade DESC, f.oscar_buzz_score DESC"

        offset = (pagina - 1) * tamanho_pagina
        params["limit"] = tamanho_pagina
        params["offset"] = offset
        where_str = " AND ".join(filtros)

        # Unica consulta com COUNT(*) OVER() para enxergar snapshot consistente (Secao 4.3.3)
        query = f"""
            SELECT
                COUNT(*) OVER() AS total_registros,
                f.tmdb_id,
                f.imdb_id,
                f.titulo,
                f.titulo_original,
                f.poster_path,
                f.release_date,
                f.duracao_min,
                f.popularidade,
                f.imdb_rating,
                f.metascore,
                f.oscar_buzz_score,
                CASE WHEN f.release_date <= CURRENT_DATE THEN 'LANCADO' ELSE 'FUTURO' END AS status_derivado,
                COALESCE(
                    (SELECT JSON_AGG(JSON_BUILD_OBJECT('id_genero', g.id_genero, 'nome', g.nome) ORDER BY g.nome)
                     FROM filme_genero fg
                     JOIN genero g ON fg.id_genero = g.id_genero
                     WHERE fg.tmdb_id = f.tmdb_id),
                    '[]'::json
                ) AS generos,
                COALESCE(
                    (SELECT JSON_AGG(JSON_BUILD_OBJECT(
                        'provider_id', p.provider_id,
                        'nome', p.nome,
                        'modalidade', d.modalidade,
                        'logo_path', p.logo_path
                    ) ORDER BY d.modalidade, p.nome)
                     FROM disponibilidade d
                     JOIN plataforma p ON d.provider_id = p.provider_id
                     WHERE d.tmdb_id = f.tmdb_id),
                    '[]'::json
                ) AS streamings,
                COALESCE(
                    (SELECT COUNT(*) FROM candidatura c WHERE c.tmdb_id = f.tmdb_id),
                    0
                ) AS total_candidaturas
            FROM filme f
            WHERE {where_str}
            ORDER BY {order_clause}
            LIMIT %(limit)s OFFSET %(offset)s;
        """
        cur.execute(query, params)
        filmes = cur.fetchall()

        if filmes:
            total = int(filmes[0]["total_registros"])
        else:
            cur.execute(f"SELECT COUNT(*) AS total FROM filme f WHERE {where_str};", params)
            total = int(cur.fetchone()["total"])

        return {
            "ano_edicao": ano_resolvido,
            "filmes": filmes,
            "filmes_por_mes": _agrupar_filmes_por_mes(filmes),
            "total": total,
            "pagina": pagina,
            "tamanho_pagina": tamanho_pagina,
            "total_paginas": (total + tamanho_pagina - 1) // tamanho_pagina if total > 0 else 1,
        }


# ============================================================================
# FUNCAO C2: obter_ficha_tecnica_filme
# Secao 4.3.3: unica transacao somente leitura no nivel REPEATABLE READ
# ============================================================================
def obter_ficha_tecnica_filme(tmdb_id: int) -> Dict[str, Any]:
    with get_db_cursor(commit=False, isolation_level="REPEATABLE READ", read_only=True) as cur:
        cur.execute(
            """
            SELECT
                f.*,
                e.data_cerimonia,
                CASE WHEN f.release_date <= CURRENT_DATE THEN 'LANCADO' ELSE 'FUTURO' END AS status_derivado
            FROM filme f
            JOIN edicao e ON f.ano_edicao = e.ano_edicao
            WHERE f.tmdb_id = %s;
            """,
            (tmdb_id,),
        )
        filme = cur.fetchone()
        if not filme:
            raise HTTPException(status_code=404, detail="Filme não encontrado.")

        cur.execute(
            "SELECT codigo_pais FROM filme_pais_origem WHERE tmdb_id = %s ORDER BY codigo_pais;",
            (tmdb_id,),
        )
        paises = [r["codigo_pais"] for r in cur.fetchall()]

        cur.execute(
            """
            SELECT g.id_genero, g.nome, g.peso_academia
            FROM genero g
            JOIN filme_genero fg ON g.id_genero = fg.id_genero
            WHERE fg.tmdb_id = %s
            ORDER BY g.nome;
            """,
            (tmdb_id,),
        )
        generos = cur.fetchall()

        cur.execute(
            """
            SELECT p.provider_id, p.nome, p.logo_path, d.modalidade, d.data_coleta
            FROM disponibilidade d
            JOIN plataforma p ON d.provider_id = p.provider_id
            WHERE d.tmdb_id = %s
            ORDER BY d.modalidade, p.nome;
            """,
            (tmdb_id,),
        )
        streamings = cur.fetchall()

        cur.execute(
            """
            SELECT p.tmdb_person_id, p.nome, p.profile_path, c.character_name, c.ordem_elenco
            FROM credito c
            JOIN profissional p ON c.tmdb_person_id = p.tmdb_person_id
            WHERE c.tmdb_id = %s AND c.funcao = 'ELENCO'
            ORDER BY c.ordem_elenco ASC NULLS LAST;
            """,
            (tmdb_id,),
        )
        elenco = cur.fetchall()

        cur.execute(
            """
            SELECT p.tmdb_person_id, p.nome, p.profile_path, c.funcao
            FROM credito c
            JOIN profissional p ON c.tmdb_person_id = p.tmdb_person_id
            WHERE c.tmdb_id = %s AND c.funcao <> 'ELENCO'
            ORDER BY c.funcao, p.nome;
            """,
            (tmdb_id,),
        )
        equipe = cur.fetchall()

        cur.execute(
            """
            SELECT
                c.seq_candidatura,
                c.status,
                cat.id_categoria,
                cat.nome AS categoria_nome,
                cat.escopo,
                p.tmdb_person_id,
                p.nome AS profissional_nome,
                p.profile_path AS profissional_profile_path
            FROM candidatura c
            JOIN categoria cat ON c.id_categoria = cat.id_categoria
            LEFT JOIN profissional p ON c.tmdb_person_id = p.tmdb_person_id
            WHERE c.tmdb_id = %s
            ORDER BY
                CASE c.status
                    WHEN 'VENCEDOR' THEN 1
                    WHEN 'INDICADO' THEN 2
                    ELSE 3
                END,
                cat.nome;
            """,
            (tmdb_id,),
        )
        candidaturas = cur.fetchall()

        return {
            **filme,
            "paises": paises,
            "generos": generos,
            "streamings": streamings,
            "elenco": elenco,
            "equipe": equipe,
            "candidaturas": candidaturas,
        }


# ============================================================================
# FUNCAO C3: listar_radar_por_categoria
# ============================================================================
def listar_radar_por_categoria(
    ano_edicao: Optional[int] = None,
    id_categoria: Optional[int] = None,
    status: Optional[str] = None,
) -> Dict[str, Any]:
    status_norm = status.upper() if status else None
    if status_norm is not None and status_norm not in STATUS_CANDIDATURA_VALIDOS:
        raise HTTPException(status_code=400, detail="Parâmetro inválido: status deve ser COTADO, INDICADO ou VENCEDOR.")

    with get_db_cursor(commit=False, read_only=True) as cur:
        if ano_edicao is None:
            ano_resolvido = resolver_edicao_padrao(cur)
        else:
            _garantir_edicao_existe(cur, ano_edicao)
            ano_resolvido = ano_edicao

        if id_categoria is not None:
            cur.execute("SELECT 1 FROM categoria WHERE id_categoria = %s;", (id_categoria,))
            if not cur.fetchone():
                raise HTTPException(status_code=400, detail="Parâmetro inválido: id_categoria não existe em CATEGORIA.")

        cat_filter = "WHERE c.id_categoria = %(id_categoria)s" if id_categoria is not None else ""
        status_filter = "AND cand.status = %(status)s" if status_norm is not None else ""

        params: Dict[str, Any] = {"ano_edicao": ano_resolvido}
        if id_categoria is not None:
            params["id_categoria"] = id_categoria
        if status_norm is not None:
            params["status"] = status_norm

        # Unica instrucao SQL (Secao 4.3.3) trazendo categorias + candidaturas + profile_path (Spec C3)
        query = f"""
            SELECT
                c.id_categoria,
                c.nome AS categoria_nome,
                c.escopo,
                c.funcao_exigida,
                cand.seq_candidatura,
                cand.status,
                f.tmdb_id,
                f.titulo,
                f.titulo_original,
                f.poster_path,
                f.oscar_buzz_score,
                p.tmdb_person_id,
                p.nome AS profissional_nome,
                p.profile_path AS profissional_profile_path
            FROM categoria c
            LEFT JOIN (
                candidatura cand
                JOIN filme f ON cand.tmdb_id = f.tmdb_id AND f.ano_edicao = %(ano_edicao)s
                LEFT JOIN profissional p ON cand.tmdb_person_id = p.tmdb_person_id
            ) ON cand.id_categoria = c.id_categoria {status_filter}
            {cat_filter}
            ORDER BY
                c.escopo,
                c.nome,
                CASE cand.status
                    WHEN 'VENCEDOR' THEN 1
                    WHEN 'INDICADO' THEN 2
                    WHEN 'COTADO' THEN 3
                    ELSE 4
                END,
                f.oscar_buzz_score DESC NULLS LAST;
        """
        cur.execute(query, params)
        rows = cur.fetchall()

        mapa: "OrderedDict[int, Dict[str, Any]]" = OrderedDict()
        for r in rows:
            cid = int(r["id_categoria"])
            if cid not in mapa:
                mapa[cid] = {
                    "id_categoria": cid,
                    "nome": r["categoria_nome"],
                    "escopo": r["escopo"],
                    "funcao_exigida": r["funcao_exigida"],
                    "candidaturas": [],
                    "por_status": {"VENCEDOR": [], "INDICADO": [], "COTADO": []},
                    "total": 0,
                }
            if r["tmdb_id"] is not None:
                item = {
                    "seq_candidatura": r["seq_candidatura"],
                    "status": r["status"],
                    "tmdb_id": r["tmdb_id"],
                    "titulo": r["titulo"],
                    "titulo_original": r["titulo_original"],
                    "poster_path": r["poster_path"],
                    "oscar_buzz_score": r["oscar_buzz_score"],
                    "tmdb_person_id": r["tmdb_person_id"],
                    "profissional_nome": r["profissional_nome"],
                    "profissional_profile_path": r["profissional_profile_path"],
                }
                mapa[cid]["candidaturas"].append(item)
                mapa[cid]["por_status"][r["status"]].append(item)
                mapa[cid]["total"] += 1

        return {"ano_edicao": ano_resolvido, "categorias": list(mapa.values())}


# ============================================================================
# FUNCAO A8: registrar_candidatura (Spec A8 + Secao 4.3.3)
# ============================================================================
class RegistrarCandidaturaInput(BaseModel):
    tmdb_id: int
    id_categoria: int
    tmdb_person_id: Optional[int] = None
    status: str = Field(default="COTADO")


def _buscar_credito_faltante_tmdb(tmdb_id: int, tmdb_person_id: int, funcao_exigida: str) -> Optional[Dict[str, Any]]:
    """
    Chamada a TMDB executada FORA da transacao de banco (Secao 4.3.3),
    para trazer credito de profissional fora do recorte Top 10 da RN10.
    """
    if not settings.TMDB_API_KEY:
        return None
    url = f"{TMDB_BASE_URL}/movie/{tmdb_id}/credits"
    try:
        with httpx.Client(timeout=12.0) as client:
            resp = client.get(url, params=obter_params(settings.TMDB_API_KEY), headers=obter_headers(settings.TMDB_API_KEY))
            if resp.status_code != 200:
                return None
            dados = resp.json()
    except httpx.HTTPError:
        return None

    if funcao_exigida == "ELENCO":
        for cast in dados.get("cast") or []:
            if cast.get("id") == tmdb_person_id:
                return {
                    "tmdb_person_id": tmdb_person_id,
                    "nome": (cast.get("name") or "").strip(),
                    "profile_path": cast.get("profile_path"),
                    "known_for_department": cast.get("known_for_department") or "Acting",
                    "funcao": "ELENCO",
                    "character_name": (cast.get("character") or "").strip() or "Não informado",
                    "credit_id": cast.get("credit_id"),
                    "ordem_elenco": cast.get("order"),
                }
    else:
        for crew in dados.get("crew") or []:
            if crew.get("id") == tmdb_person_id and CREW_JOBS_MAP.get(crew.get("job")) == funcao_exigida:
                return {
                    "tmdb_person_id": tmdb_person_id,
                    "nome": (crew.get("name") or "").strip(),
                    "profile_path": crew.get("profile_path"),
                    "known_for_department": crew.get("department"),
                    "funcao": funcao_exigida,
                    "character_name": None,
                    "credit_id": crew.get("credit_id"),
                    "ordem_elenco": None,
                }
    return None


def registrar_candidatura(payload: RegistrarCandidaturaInput) -> Dict[str, Any]:
    status_norm = payload.status.upper().strip()
    if status_norm not in STATUS_CANDIDATURA_VALIDOS:
        raise HTTPException(status_code=400, detail="Parâmetro inválido: status deve ser COTADO, INDICADO ou VENCEDOR.")

    # Pre-leitura fora da transacao para saber se precisara consultar TMDB (RN10 + Secao 4.3.3)
    credito_tmdb: Optional[Dict[str, Any]] = None
    with get_db_cursor(commit=False, read_only=True) as cur:
        cur.execute("SELECT escopo, funcao_exigida FROM categoria WHERE id_categoria = %s;", (payload.id_categoria,))
        cat_pre = cur.fetchone()
        if not cat_pre:
            raise HTTPException(status_code=404, detail="Categoria não encontrada.")

        if cat_pre["escopo"] == "INDIVIDUAL" and payload.tmdb_person_id is not None:
            cur.execute(
                "SELECT 1 FROM credito WHERE tmdb_id = %s AND tmdb_person_id = %s AND funcao = %s;",
                (payload.tmdb_id, payload.tmdb_person_id, cat_pre["funcao_exigida"]),
            )
            if not cur.fetchone():
                credito_tmdb = _buscar_credito_faltante_tmdb(
                    payload.tmdb_id, payload.tmdb_person_id, cat_pre["funcao_exigida"]
                )

    # Transacao atomica com bloqueio de linha em FILME (SELECT ... FOR UPDATE - Secao 4.3.3)
    try:
        with get_db_cursor(commit=True) as cur:
            cur.execute("SELECT tmdb_id, ano_edicao FROM filme WHERE tmdb_id = %s FOR UPDATE;", (payload.tmdb_id,))
            if not cur.fetchone():
                raise HTTPException(status_code=404, detail="Filme não encontrado.")

            cur.execute("SELECT escopo, funcao_exigida FROM categoria WHERE id_categoria = %s;", (payload.id_categoria,))
            cat = cur.fetchone()
            if not cat:
                raise HTTPException(status_code=404, detail="Categoria não encontrada.")

            if cat["escopo"] == "FILME" and payload.tmdb_person_id is not None:
                raise HTTPException(status_code=400, detail="RN13: Profissional não deve ser informado em categoria FILME.")
            if cat["escopo"] == "INDIVIDUAL" and payload.tmdb_person_id is None:
                raise HTTPException(status_code=400, detail="RN13: Profissional obrigatório em categoria INDIVIDUAL.")

            if credito_tmdb and credito_tmdb.get("nome"):
                cur.execute(
                    """
                    INSERT INTO profissional (tmdb_person_id, nome, profile_path, known_for_department)
                    VALUES (%s, %s, %s, %s)
                    ON CONFLICT (tmdb_person_id) DO UPDATE SET
                        nome = EXCLUDED.nome,
                        profile_path = COALESCE(EXCLUDED.profile_path, profissional.profile_path);
                    """,
                    (
                        credito_tmdb["tmdb_person_id"],
                        credito_tmdb["nome"],
                        credito_tmdb["profile_path"],
                        credito_tmdb["known_for_department"],
                    ),
                )
                cur.execute(
                    """
                    INSERT INTO credito (tmdb_id, tmdb_person_id, funcao, character_name, credit_id, ordem_elenco)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    ON CONFLICT (tmdb_id, tmdb_person_id, funcao) DO NOTHING;
                    """,
                    (
                        payload.tmdb_id,
                        credito_tmdb["tmdb_person_id"],
                        credito_tmdb["funcao"],
                        credito_tmdb["character_name"],
                        credito_tmdb["credit_id"],
                        credito_tmdb["ordem_elenco"],
                    ),
                )

            cur.execute(
                """
                SELECT COALESCE(MAX(seq_candidatura), 0) + 1 AS prox_seq
                FROM candidatura
                WHERE tmdb_id = %s AND id_categoria = %s;
                """,
                (payload.tmdb_id, payload.id_categoria),
            )
            prox_seq = int(cur.fetchone()["prox_seq"])

            cur.execute(
                """
                INSERT INTO candidatura (tmdb_id, id_categoria, seq_candidatura, tmdb_person_id, status)
                VALUES (%s, %s, %s, %s, %s)
                RETURNING tmdb_id, id_categoria, seq_candidatura, tmdb_person_id, status;
                """,
                (payload.tmdb_id, payload.id_categoria, prox_seq, payload.tmdb_person_id, status_norm),
            )
            criada = cur.fetchone()
            return criada
    except psycopg.errors.UniqueViolation:
        raise HTTPException(status_code=409, detail="RN6: Candidatura duplicada para este filme/categoria/profissional.")
    except psycopg.errors.RaiseException as exc:
        raise HTTPException(status_code=400, detail=str(exc).splitlines()[0])


# ============================================================================
# FUNCAO A9: atualizar_status_candidatura (Spec A9 + Secao 4.3.3)
# ============================================================================
class AtualizarStatusCandidaturaInput(BaseModel):
    tmdb_id: int
    id_categoria: int
    seq_candidatura: int
    status_anterior: str
    novo_status: str


def atualizar_status_candidatura(payload: AtualizarStatusCandidaturaInput) -> Dict[str, Any]:
    anterior = payload.status_anterior.upper().strip()
    novo = payload.novo_status.upper().strip()
    if anterior not in STATUS_CANDIDATURA_VALIDOS or novo not in {"INDICADO", "VENCEDOR"}:
        raise HTTPException(status_code=400, detail="Parâmetro inválido: novo_status deve ser INDICADO ou VENCEDOR.")

    try:
        with get_db_cursor(commit=True) as cur:
            cur.execute(
                "SELECT status FROM candidatura WHERE tmdb_id = %s AND id_categoria = %s AND seq_candidatura = %s;",
                (payload.tmdb_id, payload.id_categoria, payload.seq_candidatura),
            )
            atual = cur.fetchone()
            if not atual:
                raise HTTPException(status_code=404, detail="Candidatura não encontrada.")

            # UPDATE otimista condicionado ao status lido anteriormente (Secao 4.3.3)
            cur.execute(
                """
                UPDATE candidatura
                SET status = %s
                WHERE tmdb_id = %s
                  AND id_categoria = %s
                  AND seq_candidatura = %s
                  AND status = %s
                RETURNING tmdb_id, id_categoria, seq_candidatura, tmdb_person_id, status;
                """,
                (novo, payload.tmdb_id, payload.id_categoria, payload.seq_candidatura, anterior),
            )
            atualizada = cur.fetchone()
            if not atualizada:
                raise HTTPException(
                    status_code=409,
                    detail="Conflito de concorrência: outro curador alterou o status desta candidatura. Recarregue os dados.",
                )
            return atualizada
    except psycopg.errors.RaiseException as exc:
        raise HTTPException(status_code=400, detail=str(exc).splitlines()[0])


# ============================================================================
# ROTAS HTML (Interface Web)
# ============================================================================
def _renderizar_erro_db(request: Request, erro: Exception) -> HTMLResponse:
    return templates.TemplateResponse(
        request=request,
        name="erro_db.html",
        context={"erro_detalhe": str(erro)},
        status_code=503,
    )


@app.get("/", response_class=HTMLResponse)
def index_page(
    request: Request,
    ano: Optional[str] = None,
    mes: Optional[str] = None,
    status: str = "TODOS",
    genero: Optional[str] = None,
    plataforma: Optional[str] = None,
    modalidade: Optional[str] = None,
    categoria: Optional[str] = None,
    nota_min: Optional[str] = None,
    nota_max: Optional[str] = None,
    busca: Optional[str] = None,
    ordem: str = "BUZZ_SCORE_DESC",
    pagina: Optional[str] = "1",
):
    ano_int = _parse_optional_int(ano, "ano")
    mes_int = _parse_optional_int(mes, "mes")
    genero_int = _parse_optional_int(genero, "genero")
    plataforma_int = _parse_optional_int(plataforma, "plataforma")
    categoria_int = _parse_optional_int(categoria, "categoria")
    nota_min_f = _parse_optional_float(nota_min, "nota_min")
    nota_max_f = _parse_optional_float(nota_max, "nota_max")
    pagina_int = _parse_optional_int(pagina, "pagina") or 1
    modalidade_clean = _parse_optional_str(modalidade)
    busca_clean = _parse_optional_str(busca)

    try:
        filtros_opcoes = obter_opcoes_filtro(ano_int)
        ano_ativo = filtros_opcoes["ano_edicao"]
        resultado = consultar_linha_do_tempo(
            ano_edicao=ano_ativo,
            mes=mes_int,
            status_filme=status,
            id_genero=genero_int,
            provider_id=plataforma_int,
            modalidade=modalidade_clean,
            id_categoria=categoria_int,
            nota_min=nota_min_f,
            nota_max=nota_max_f,
            busca=busca_clean,
            ordem=ordem,
            pagina=pagina_int,
            tamanho_pagina=20,
        )
    except psycopg.OperationalError as exc:
        return _renderizar_erro_db(request, exc)

    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "filmes": resultado["filmes"],
            "filmes_por_mes": resultado["filmes_por_mes"],
            "total": resultado["total"],
            "pagina_atual": resultado["pagina"],
            "total_paginas": resultado["total_paginas"],
            "opcoes": filtros_opcoes,
            "ano_selecionado": ano_ativo,
            "mes_selecionado": mes_int,
            "status_selecionado": status.upper(),
            "genero_selecionado": genero_int,
            "plataforma_selecionada": plataforma_int,
            "modalidade_selecionada": modalidade_clean.upper() if modalidade_clean else None,
            "categoria_selecionada": categoria_int,
            "nota_min_selecionada": nota_min_f,
            "nota_max_selecionada": nota_max_f,
            "busca_selecionada": busca_clean or "",
            "ordem_selecionada": ordem.upper(),
        },
    )


@app.get("/radar", response_class=HTMLResponse)
def radar_page(
    request: Request,
    ano: Optional[str] = None,
    categoria: Optional[str] = None,
    status: Optional[str] = None,
):
    ano_int = _parse_optional_int(ano, "ano")
    categoria_int = _parse_optional_int(categoria, "categoria")
    status_clean = _parse_optional_str(status)

    try:
        filtros_opcoes = obter_opcoes_filtro(ano_int)
        ano_ativo = filtros_opcoes["ano_edicao"]
        radar = listar_radar_por_categoria(
            ano_edicao=ano_ativo,
            id_categoria=categoria_int,
            status=status_clean,
        )
    except psycopg.OperationalError as exc:
        return _renderizar_erro_db(request, exc)

    return templates.TemplateResponse(
        request=request,
        name="radar.html",
        context={
            "categorias_radar": radar["categorias"],
            "opcoes": filtros_opcoes,
            "ano_selecionado": ano_ativo,
            "categoria_selecionada": categoria_int,
            "status_selecionado": status_clean.upper() if status_clean else None,
        },
    )


# ============================================================================
# ROTAS API JSON (C1, C2, C3, C4, A8, A9)
# ============================================================================
@app.get("/api/opcoes-filtro")
def api_opcoes_filtro(ano: Optional[int] = None):
    try:
        return obter_opcoes_filtro(ano)
    except psycopg.OperationalError as exc:
        raise HTTPException(status_code=503, detail=f"PostgreSQL indisponível: {exc}")


@app.get("/api/linha-do-tempo")
def api_linha_do_tempo(
    ano: Optional[int] = None,
    mes: Optional[int] = None,
    status: str = "TODOS",
    genero: Optional[int] = None,
    plataforma: Optional[int] = None,
    modalidade: Optional[str] = None,
    categoria: Optional[int] = None,
    nota_min: Optional[float] = None,
    nota_max: Optional[float] = None,
    busca: Optional[str] = None,
    ordem: str = "BUZZ_SCORE_DESC",
    pagina: int = 1,
    tamanho_pagina: int = 20,
):
    try:
        return consultar_linha_do_tempo(
            ano_edicao=ano,
            mes=mes,
            status_filme=status,
            id_genero=genero,
            provider_id=plataforma,
            modalidade=modalidade,
            id_categoria=categoria,
            nota_min=nota_min,
            nota_max=nota_max,
            busca=_parse_optional_str(busca),
            ordem=ordem,
            pagina=pagina,
            tamanho_pagina=tamanho_pagina,
        )
    except psycopg.OperationalError as exc:
        raise HTTPException(status_code=503, detail=f"PostgreSQL indisponível: {exc}")


@app.get("/api/filmes/{tmdb_id}")
def api_detalhe_filme(tmdb_id: int):
    try:
        return obter_ficha_tecnica_filme(tmdb_id)
    except psycopg.OperationalError as exc:
        raise HTTPException(status_code=503, detail=f"PostgreSQL indisponível: {exc}")


@app.get("/api/radar")
def api_radar(
    ano: Optional[int] = None,
    categoria: Optional[int] = None,
    status: Optional[str] = None,
):
    try:
        return listar_radar_por_categoria(ano_edicao=ano, id_categoria=categoria, status=status)
    except psycopg.OperationalError as exc:
        raise HTTPException(status_code=503, detail=f"PostgreSQL indisponível: {exc}")


@app.post("/api/candidaturas", status_code=201)
def api_registrar_candidatura(payload: RegistrarCandidaturaInput):
    try:
        return registrar_candidatura(payload)
    except psycopg.OperationalError as exc:
        raise HTTPException(status_code=503, detail=f"PostgreSQL indisponível: {exc}")


@app.patch("/api/candidaturas/status")
def api_atualizar_status_candidatura(payload: AtualizarStatusCandidaturaInput):
    try:
        return atualizar_status_candidatura(payload)
    except psycopg.OperationalError as exc:
        raise HTTPException(status_code=503, detail=f"PostgreSQL indisponível: {exc}")
