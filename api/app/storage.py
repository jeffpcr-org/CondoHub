"""Recebimento e armazenamento dos arquivos enviados à API (fotos da solicitação de manutenção).

Regras:
- Formatos aceitos: JPEG, PNG e WebP. A extensão do nome precisa estar na lista **e** o
  conteúdo precisa começar com a assinatura do formato: um .exe renomeado para .jpg é recusado.
- Tamanho máximo em `settings.max_upload_bytes` (padrão 10 MB). A leitura para no primeiro byte
  além do limite, sem carregar o restante.
- O arquivo é gravado com nome aleatório (o nome original fica só no banco, para exibição) em
  `settings.upload_dir` e entregue inline (abre no navegador), sempre com `nosniff` e CSP
  restrita, para o navegador não interpretar o arquivo como página.
- Arquivo e banco andam juntos: o arquivo gravado é apagado se a transação for desfeita.
"""

import os
import secrets
import unicodedata
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from sqlalchemy import event
from sqlalchemy.orm import Session
from starlette.datastructures import UploadFile

from app.config import settings
from app.errors import AppError, NotFound

URL_PREFIX = "/files/"
CHUNK = 64 * 1024


@dataclass(frozen=True)
class FileType:
    content_type: str
    extension: str

    def matches(self, head: bytes) -> bool:
        if self.extension == "jpg":
            return head.startswith(b"\xff\xd8\xff")
        if self.extension == "png":
            return head.startswith(b"\x89PNG\r\n\x1a\n")
        if self.extension == "webp":
            return head[:4] == b"RIFF" and head[8:12] == b"WEBP"
        return False


JPEG = FileType("image/jpeg", "jpg")
PNG = FileType("image/png", "png")
WEBP = FileType("image/webp", "webp")
ALLOWED_EXTENSIONS: dict[str, FileType] = {"jpg": JPEG, "jpeg": JPEG, "png": PNG, "webp": WEBP}
ALLOWED_LABEL = "uma imagem JPG, PNG ou WebP"


@dataclass(frozen=True)
class ValidatedFile:
    content: bytes
    file_type: FileType
    original_name: str

    @property
    def size(self) -> int:
        return len(self.content)


def max_size_label() -> str:
    mb = settings.max_upload_bytes / (1024 * 1024)
    return f"{mb:g} MB" if mb >= 1 else f"{settings.max_upload_bytes // 1024} KB"


def _clean_name(name: str | None) -> str:
    """Nome original só para exibição: sem diretórios nem caracteres de controle."""
    base = PurePosixPath((name or "").replace("\\", "/")).name
    base = "".join(ch for ch in unicodedata.normalize("NFC", base) if unicodedata.category(ch)[0] != "C").strip()
    return base[:200] or "arquivo"


def validate_upload(
    upload: UploadFile, allowed: dict[str, FileType] = ALLOWED_EXTENSIONS, label: str = ALLOWED_LABEL
) -> ValidatedFile:
    name = _clean_name(upload.filename)
    extension = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    file_type = allowed.get(extension)
    if file_type is None:
        raise AppError(415, "invalid_file_type", f"Formato não aceito em {name}. Envie {label}")

    upload.file.seek(0)
    chunks, size = [], 0
    while chunk := upload.file.read(CHUNK):
        size += len(chunk)
        if size > settings.max_upload_bytes:
            raise AppError(413, "file_too_large", f"{name} passa do limite de {max_size_label()}")
        chunks.append(chunk)
    content = b"".join(chunks)
    if not content:
        raise AppError(422, "empty_file", f"O arquivo {name} está vazio")
    if not file_type.matches(content[:16]):
        raise AppError(415, "invalid_file_type", f"O conteúdo de {name} não é um {extension.upper()} válido")
    return ValidatedFile(content=content, file_type=file_type, original_name=name)


# ---------------------------------------------------------------- disco


def _root() -> Path:
    return settings.upload_dir.resolve()


def path_for(file_url: str) -> Path:
    """Caminho no disco de um file_url gerado aqui. Recusa qualquer coisa fora da pasta de uploads."""
    if not file_url.startswith(URL_PREFIX):
        raise NotFound("Arquivo")
    root = _root()
    path = (root / file_url[len(URL_PREFIX):]).resolve()
    if not path.is_relative_to(root) or path == root:
        raise NotFound("Arquivo")
    return path


def _pending(db: Session) -> list[str]:
    """Arquivos gravados na transação atual. Os listeners são registrados uma vez por sessão."""
    pending = db.info.get("storage_pending")
    if pending is None:
        pending = db.info["storage_pending"] = []

        @event.listens_for(db, "after_commit")
        def _after_commit(session):
            pending.clear()

        @event.listens_for(db, "after_soft_rollback")
        def _after_rollback(session, previous_transaction):
            for url in pending:
                _remove(url)
            pending.clear()

    return pending


def _remove(file_url: str) -> None:
    try:
        path_for(file_url).unlink(missing_ok=True)
    except (NotFound, OSError):
        pass


def save(db: Session, folder: str, file: ValidatedFile) -> str:
    """Grava o arquivo com nome aleatório e devolve o file_url. Desfeito junto com a transação."""
    db.connection()  # garante transação aberta: sem ela, o rollback não dispara a limpeza
    directory = _root() / folder
    directory.mkdir(parents=True, exist_ok=True)
    name = f"{secrets.token_urlsafe(24)}.{file.file_type.extension}"
    final = directory / name
    temporary = directory / f".{name}.part"
    with open(temporary, "xb") as handle:
        handle.write(file.content)
    os.chmod(temporary, 0o640)
    os.replace(temporary, final)
    url = f"{URL_PREFIX}{folder}/{name}"
    _pending(db).append(url)
    return url


def is_empty_part(upload: UploadFile) -> bool:
    """Campo de arquivo enviado sem arquivo escolhido (formulário HTML manda uma parte vazia)."""
    return not upload.filename and not upload.size


# ---------------------------------------------------------------- download

MEDIA_TYPES = {t.extension: t.content_type for t in ALLOWED_EXTENSIONS.values()}


def serve(file_url: str):
    from fastapi.responses import FileResponse

    path = path_for(file_url)
    extension = path.suffix.lstrip(".")
    if path.name.startswith(".") or extension not in MEDIA_TYPES or not path.is_file():
        raise NotFound("Arquivo")
    return FileResponse(
        path,
        media_type=MEDIA_TYPES[extension],
        filename=path.name,
        content_disposition_type="inline",
        headers={
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'; sandbox",
            "Cache-Control": "private, max-age=3600",
        },
    )
