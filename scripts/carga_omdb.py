"""
Rotina de integracao com a OMDb API (Etapa 3 - Funcao A6: atualizar_avaliacoes_criticas).
Consulta apenas filmes LANCADOS com imdb_id preenchido, priorizando filmes sem nota
e filmes com candidatura (Secao 4.3.2), validando dominios RN7 e gravando notas,
vinculo com Biografia e oscar_buzz_score em uma unica transacao por filme (Secao 4.3.3).
"""
from typing import Any, Dict, Optional, Tuple
import httpx

from app.database import get_db_cursor
from scripts.buzz_score import calcular_oscar_buzz_score
from scripts.controle_carga import (
    deve_interromper_por_quarentena,
    registrar_quarentena,
    requisitar_com_retry,
)

OMDB_BASE_URL = "https://www.omdbapi.com/"


def _parse_imdb_rating(raw_rating: Optional[str]) -> Tuple[Optional[float], bool]:
    """Retorna (valor, valido). 'N/A' ou vazio e valido como nulo."""
    if raw_rating is None or str(raw_rating).strip().upper() in ("", "N/A"):
        return None, True
    try:
        val = float(str(raw_rating).strip())
        if 0.0 <= val <= 10.0:
            return round(val, 1), True
        return None, False
    except ValueError:
        return None, False


def _parse_metascore(raw_metascore: Optional[str]) -> Tuple[Optional[int], bool]:
    """Retorna (valor, valido). 'N/A' ou vazio e valido como nulo."""
    if raw_metascore is None or str(raw_metascore).strip().upper() in ("", "N/A"):
        return None, True
    try:
        val = int(str(raw_metascore).strip())
        if 0 <= val <= 100:
            return val, True
        return None, False
    except ValueError:
        return None, False


def atualizar_filme_omdb(
    cur,
    client: httpx.Client,
    tmdb_id: int,
    imdb_id: str,
    api_key: str,
) -> Dict[str, Any]:
    """
    Unidade transacional por filme da Funcao A6 (atualizar_avaliacoes_criticas).
    """
    if not imdb_id or not api_key:
        return {"status": "ignorado_sem_imdb", "tmdb_id": tmdb_id}

    params = {"apikey": api_key, "i": imdb_id}
    try:
        resp = requisitar_com_retry(client, OMDB_BASE_URL, params=params)
        if resp.status_code != 200:
            registrar_quarentena("A6", tmdb_id, f"HTTP {resp.status_code} na OMDb para {imdb_id}")
            return {"status": "quarentena", "tmdb_id": tmdb_id}
        dados = resp.json()
    except Exception as exc:
        registrar_quarentena("A6", tmdb_id, f"Erro de rede/JSON na OMDb: {exc}")
        return {"status": "quarentena", "tmdb_id": tmdb_id}

    if dados.get("Response") != "True":
        erro_msg = str(dados.get("Error") or "Resposta negativa da OMDb")
        if "limit" in erro_msg.lower():
            return {"status": "limite_diario", "tmdb_id": tmdb_id, "erro": erro_msg}
        registrar_quarentena("A6", tmdb_id, f"OMDb Error: {erro_msg}", {"imdb_id": imdb_id})
        return {"status": "quarentena", "tmdb_id": tmdb_id}

    # Validacao estrita de dominios (RN7 + Secao 4.3.2)
    imdb_rating, rating_ok = _parse_imdb_rating(dados.get("imdbRating"))
    metascore, meta_ok = _parse_metascore(dados.get("Metascore"))

    if not rating_ok or not meta_ok:
        registrar_quarentena(
            "A6",
            tmdb_id,
            "RN7: imdb_rating ou metascore fora do dominio ou nao numerico",
            {"imdb_id": imdb_id, "imdbRating": dados.get("imdbRating"), "Metascore": dados.get("Metascore")},
        )
        return {"status": "quarentena", "tmdb_id": tmdb_id}

    awards_text = dados.get("Awards")
    if awards_text is not None and str(awards_text).strip().upper() in ("", "N/A"):
        awards_text = None

    # Se a OMDb contem o genero 'Biography', vincula ao genero Biografia (RN2)
    generos_texto = str(dados.get("Genre") or "")
    generos_lista = [g.strip().lower() for g in generos_texto.split(",") if g.strip()]
    if "biography" in generos_lista:
        cur.execute(
            """
            INSERT INTO filme_genero (tmdb_id, id_genero)
            SELECT %s, id_genero FROM genero WHERE nome = 'Biografia'
            ON CONFLICT DO NOTHING;
            """,
            (tmdb_id,),
        )

    # Busca popularidade e pesos dos generos atualizados para recalcular o Buzz Score
    cur.execute(
        """
        SELECT f.popularidade, ARRAY_AGG(g.peso_academia) AS pesos
        FROM filme f
        LEFT JOIN filme_genero fg ON f.tmdb_id = fg.tmdb_id
        LEFT JOIN genero g ON fg.id_genero = g.id_genero
        WHERE f.tmdb_id = %s
        GROUP BY f.tmdb_id, f.popularidade;
        """,
        (tmdb_id,),
    )
    row = cur.fetchone()

    popularidade = float(row["popularidade"]) if row and row["popularidade"] is not None else 0.0
    pesos = [float(p) for p in (row["pesos"] or []) if p is not None]

    novo_score = calcular_oscar_buzz_score(
        popularity=popularidade,
        generos_pesos=pesos,
        imdb_rating=imdb_rating,
        metascore=metascore,
        awards_text=awards_text,
    )

    # Gravacao das notas e do score recalculado na mesma transacao (Secao 4.3.3)
    cur.execute(
        """
        UPDATE filme
        SET imdb_rating = %s,
            metascore = %s,
            premios_texto = %s,
            oscar_buzz_score = %s
        WHERE tmdb_id = %s;
        """,
        (imdb_rating, metascore, awards_text, novo_score, tmdb_id),
    )

    return {
        "status": "atualizado",
        "tmdb_id": tmdb_id,
        "imdb_rating": imdb_rating,
        "metascore": metascore,
        "buzz_score": novo_score,
    }


def atualizar_avaliacoes_criticas(
    ano_edicao: int,
    api_key: str,
    max_requisicoes: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Orquestracao completa da Funcao A6 para uma edicao:
      - Seleciona apenas filmes LANCADOS (release_date <= CURRENT_DATE) com imdb_id
      - Prioriza: (1) sem nota, (2) com candidatura, (3) demais (Secao 4.3.2)
      - Contabiliza filmes ignorados por nao terem imdb_id
      - Respeita limite diario da OMDb e disjuntor de 20% em quarentena
    """
    with get_db_cursor(commit=False) as cur:
        cur.execute("SELECT 1 FROM edicao WHERE ano_edicao = %s;", (ano_edicao,))
        if not cur.fetchone():
            raise ValueError(f"Edição {ano_edicao} não está cadastrada em EDICAO.")

        cur.execute(
            """
            SELECT COUNT(*) AS sem_imdb
            FROM filme
            WHERE ano_edicao = %s
              AND release_date <= CURRENT_DATE
              AND (imdb_id IS NULL OR btrim(imdb_id) = '');
            """,
            (ano_edicao,),
        )
        ignorados_sem_imdb = int(cur.fetchone()["sem_imdb"])

        cur.execute(
            """
            SELECT f.tmdb_id, f.imdb_id
            FROM filme f
            WHERE f.ano_edicao = %s
              AND f.release_date <= CURRENT_DATE
              AND f.imdb_id IS NOT NULL
              AND btrim(f.imdb_id) <> ''
            ORDER BY
                CASE
                    WHEN f.imdb_rating IS NULL AND f.metascore IS NULL THEN 1
                    WHEN EXISTS (SELECT 1 FROM candidatura c WHERE c.tmdb_id = f.tmdb_id) THEN 2
                    ELSE 3
                END,
                f.popularidade DESC,
                f.tmdb_id ASC;
            """,
            (ano_edicao,),
        )
        filmes = cur.fetchall()

    if max_requisicoes is not None:
        filmes = filmes[:max_requisicoes]

    resumo: Dict[str, Any] = {
        "atualizados": 0,
        "ignorados_sem_imdb": ignorados_sem_imdb,
        "quarentena": 0,
        "limite_diario_atingido": False,
        "interrompido_quarentena": False,
    }

    processados = 0
    with httpx.Client(timeout=15.0) as client:
        for row in filmes:
            processados += 1
            tmdb_id = int(row["tmdb_id"])
            imdb_id = str(row["imdb_id"])

            with get_db_cursor(commit=True) as cur:
                res = atualizar_filme_omdb(cur, client, tmdb_id, imdb_id, api_key)

            st = res["status"]
            if st == "atualizado":
                resumo["atualizados"] += 1
            elif st == "limite_diario":
                resumo["limite_diario_atingido"] = True
                break
            elif st == "quarentena":
                resumo["quarentena"] += 1
                if deve_interromper_por_quarentena(processados, resumo["quarentena"]):
                    resumo["interrompido_quarentena"] = True
                    break

    return resumo
