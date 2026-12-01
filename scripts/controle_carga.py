"""
Utilitarios de controle operacional das rotinas de carga (Secoes 4.3.2 e 4.3.3):
  - Requisicoes HTTP com retry exponencial (HTTP 429, 5xx e erros de rede)
  - Fila de quarentena em arquivo JSONL fora do esquema de dominio
  - Marcador de progresso (checkpoint) para retomada apos falha
  - Trava de execucao (PostgreSQL advisory lock) para impedir cargas simultaneas
"""
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
import json
import time
from typing import Any, Dict, Optional

import httpx

STATE_DIR = Path(__file__).resolve().parent / ".state"
QUARENTENA_FILE = STATE_DIR / "quarentena.jsonl"
CHECKPOINT_FILE = STATE_DIR / "checkpoint.json"

# Chave inteira fixa para pg_try_advisory_lock das rotinas A5/A6/A7
ADVISORY_LOCK_CARGA_ID = 401001


def _garantir_state_dir() -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)


def registrar_quarentena(rotina: str, identificador: Any, motivo: str, payload: Optional[Dict[str, Any]] = None) -> None:
    """Registra registro invalido na fila de quarentena (Secao 4.3.2)."""
    _garantir_state_dir()
    registro = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "rotina": rotina,
        "identificador": identificador,
        "motivo": motivo,
        "payload": payload,
    }
    with QUARENTENA_FILE.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(registro, ensure_ascii=False, default=str) + "\n")


def carregar_checkpoint(rotina: str, ano_edicao: int) -> Optional[int]:
    """Retorna o ultimo tmdb_id processado com sucesso para (rotina, ano_edicao)."""
    if not CHECKPOINT_FILE.exists():
        return None
    try:
        dados = json.loads(CHECKPOINT_FILE.read_text(encoding="utf-8"))
        chave = f"{rotina}:{ano_edicao}"
        valor = dados.get(chave)
        return int(valor) if valor is not None else None
    except Exception:
        return None


def salvar_checkpoint(rotina: str, ano_edicao: int, ultimo_tmdb_id: int) -> None:
    """Persiste o ultimo tmdb_id processado para permitir retomada (Secao 4.3.2)."""
    _garantir_state_dir()
    dados: Dict[str, Any] = {}
    if CHECKPOINT_FILE.exists():
        try:
            dados = json.loads(CHECKPOINT_FILE.read_text(encoding="utf-8"))
        except Exception:
            dados = {}
    dados[f"{rotina}:{ano_edicao}"] = int(ultimo_tmdb_id)
    CHECKPOINT_FILE.write_text(json.dumps(dados, indent=2, ensure_ascii=False), encoding="utf-8")


def limpar_checkpoint(rotina: str, ano_edicao: int) -> None:
    """Remove checkpoint ao concluir o lote completo da rotina."""
    if not CHECKPOINT_FILE.exists():
        return
    try:
        dados = json.loads(CHECKPOINT_FILE.read_text(encoding="utf-8"))
        chave = f"{rotina}:{ano_edicao}"
        if chave in dados:
            del dados[chave]
            CHECKPOINT_FILE.write_text(json.dumps(dados, indent=2, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


def deve_interromper_por_quarentena(total_processados: int, total_quarentena: int, limite_proporcao: float = 0.20, minimo_amostra: int = 5) -> bool:
    """
    Disjuntor da Secao 4.3.2: interrompe a rotina se mais de 20% dos registros
    forem enviados para quarentena (apos um minimo de amostra para evitar falso positivo).
    """
    if total_processados < minimo_amostra:
        return False
    return (total_quarentena / total_processados) > limite_proporcao


def requisitar_com_retry(
    client: httpx.Client,
    url: str,
    params: Optional[Dict[str, Any]] = None,
    headers: Optional[Dict[str, str]] = None,
    tentativas: int = 3,
    backoff_inicial: float = 1.0,
) -> httpx.Response:
    """
    Executa GET HTTP repetindo ate 3 vezes em erros temporarios (HTTP 429, 5xx ou falha de rede),
    conforme Secao 4.3.2.
    """
    ultima_excecao: Optional[Exception] = None
    ultima_resp: Optional[httpx.Response] = None

    for tentativa in range(1, tentativas + 1):
        try:
            resp = client.get(url, params=params, headers=headers)
            ultima_resp = resp
            if resp.status_code == 429 or resp.status_code >= 500:
                if tentativa < tentativas:
                    retry_after = resp.headers.get("Retry-After")
                    espera = float(retry_after) if (retry_after and retry_after.isdigit()) else backoff_inicial * (2 ** (tentativa - 1))
                    time.sleep(espera)
                    continue
            return resp
        except httpx.HTTPError as exc:
            ultima_excecao = exc
            if tentativa < tentativas:
                time.sleep(backoff_inicial * (2 ** (tentativa - 1)))
                continue
            raise

    if ultima_resp is not None:
        return ultima_resp
    if ultima_excecao is not None:
        raise ultima_excecao
    raise RuntimeError(f"Falha inesperada ao requisitar {url}")


@contextmanager
def adquirir_trava_carga(get_connection_fn, lock_id: int = ADVISORY_LOCK_CARGA_ID):
    """
    Trava de execucao via PostgreSQL advisory lock (Secao 4.3.3).
    Impede que duas rotinas de carga (A5/A6/A7) rodem simultaneamente.
    """
    conn = get_connection_fn()
    adquirida = False
    try:
        conn.autocommit = True
        with conn.cursor() as cur:
            cur.execute("SELECT pg_try_advisory_lock(%s) AS locked;", (lock_id,))
            row = cur.fetchone()
            adquirida = bool(row["locked"]) if isinstance(row, dict) else bool(row[0])
        if not adquirida:
            raise RuntimeError(
                "Outra rotina de carga já está em execução (advisory lock ocupado). "
                "Aguarde o término antes de iniciar nova sincronização."
            )
        yield
    finally:
        if adquirida:
            try:
                with conn.cursor() as cur:
                    cur.execute("SELECT pg_advisory_unlock(%s);", (lock_id,))
            except Exception:
                pass
        conn.close()
