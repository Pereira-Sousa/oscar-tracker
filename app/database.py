from contextlib import contextmanager
from typing import Optional
import psycopg
from psycopg.rows import dict_row

from app.config import settings

VALID_ISOLATION_LEVELS = {
    "READ COMMITTED",
    "REPEATABLE READ",
    "SERIALIZABLE",
}


def get_connection():
    """Retorna uma nova conexao com o PostgreSQL com row_factory=dict_row."""
    return psycopg.connect(
        host=settings.POSTGRES_HOST,
        port=settings.POSTGRES_PORT,
        dbname=settings.POSTGRES_DB,
        user=settings.POSTGRES_USER,
        password=settings.POSTGRES_PASSWORD,
        row_factory=dict_row,
        connect_timeout=3,
    )


@contextmanager
def get_db_cursor(
    commit: bool = True,
    isolation_level: Optional[str] = None,
    read_only: bool = False,
):
    """
    Context manager para operacoes de banco com commit/rollback automaticos.
    Suporta configuracao explicita de nivel de isolamento e modo READ ONLY
    (ex.: REPEATABLE READ READ ONLY para a consulta C2 - Secao 4.3.3).
    """
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            if isolation_level or read_only:
                clausulas = []
                if isolation_level:
                    nivel = isolation_level.upper().strip()
                    if nivel not in VALID_ISOLATION_LEVELS:
                        raise ValueError(f"Nível de isolamento inválido: {isolation_level}")
                    clausulas.append(f"ISOLATION LEVEL {nivel}")
                if read_only:
                    clausulas.append("READ ONLY")
                cur.execute(f"SET TRANSACTION {', '.join(clausulas)};")
            yield cur
        if commit and not read_only:
            conn.commit()
        else:
            conn.rollback()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
