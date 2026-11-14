"""Corpo de requisição em JSON ou formulário (multipart/form-data) na mesma rota.

As rotas que recebem arquivo continuam aceitando JSON, para não quebrar quem já usa. Use
`form_or_json(Modelo, files={"campo": máximo})` como dependência: ela entrega os dados validados
pelo modelo e os arquivos de cada campo. Os arquivos ainda não estão validados: o service chama
`storage.validate_upload` depois das regras de negócio que vêm antes (ex.: inadimplência).
"""

import json
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from typing import Any

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, ValidationError
from starlette.datastructures import UploadFile

from app import storage
from app.config import settings
from app.errors import AppError

FORM_TYPES = ("multipart/form-data", "application/x-www-form-urlencoded")
FORM_OVERHEAD = 64 * 1024  # campos de texto e cabeçalhos das partes


@dataclass
class Payload[M: BaseModel]:
    data: M
    files: dict[str, list[UploadFile]] = field(default_factory=dict)

    def first(self, name: str) -> UploadFile | None:
        items = self.files.get(name) or []
        return items[0] if items else None


def _validation_error(exc: ValidationError) -> RequestValidationError:
    return RequestValidationError(
        [{**e, "loc": ("body", *e["loc"])} for e in exc.errors(include_url=False, include_context=False)]
    )


def validate_model[M: BaseModel](model: type[M], value: Any) -> M:
    try:
        return model.model_validate(value)
    except ValidationError as exc:
        raise _validation_error(exc) from None


def check_content_length(request: Request, max_files: int = 1) -> None:
    """Recusa cedo um corpo maior que o permitido, sem ler nada (quando o cliente informa o tamanho)."""
    length = request.headers.get("content-length")
    if length and length.isdigit() and int(length) > settings.max_upload_bytes * max_files + FORM_OVERHEAD:
        raise AppError(413, "file_too_large", f"O arquivo passa do limite de {storage.max_size_label()}")


def form_or_json[M: BaseModel](
    model: type[M], files: dict[str, int], list_fields: tuple[str, ...] = ()
) -> Callable[[Request], AsyncIterator[Payload[M]]]:
    """`files`: campo de arquivo → quantidade máxima. `list_fields`: campos de texto repetíveis."""
    total = sum(files.values())

    async def dependency(request: Request) -> AsyncIterator[Payload[M]]:
        content_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
        if content_type in FORM_TYPES:
            check_content_length(request, total)
            form = await request.form(max_files=total + 1, max_fields=50)
            try:
                fields: dict[str, Any] = {}
                uploads: dict[str, list[UploadFile]] = {name: [] for name in files}
                for key, value in form.multi_items():
                    if isinstance(value, str):
                        if value == "":  # campo vazio de formulário = não informado
                            continue
                        if key in list_fields:
                            fields.setdefault(key, []).append(value)
                        else:
                            fields[key] = value
                    elif key in files:
                        if not storage.is_empty_part(value):
                            uploads[key].append(value)
                    else:
                        raise AppError(422, "unexpected_file", f"Campo de arquivo não esperado: {key}")
                for name, limit in files.items():
                    if len(uploads[name]) > limit:
                        raise AppError(422, "too_many_files", f"Envie no máximo {limit} arquivo(s) em {name}")
                yield Payload(data=validate_model(model, fields), files=uploads)
            finally:
                await form.close()
            return

        if content_type not in ("application/json", ""):
            raise AppError(415, "unsupported_media_type", "Envie application/json ou multipart/form-data")
        try:
            body = json.loads(await request.body() or b"null")
        except ValueError:
            raise RequestValidationError(
                [{"type": "json_invalid", "loc": ("body",), "msg": "JSON inválido", "input": None}]
            ) from None
        yield Payload(data=validate_model(model, body))

    return dependency


def openapi_body(model: type[BaseModel], files: dict[str, tuple[int, str]]) -> dict:
    """requestBody do OpenAPI com os dois formatos. `files`: campo → (máximo, descrição)."""
    schema = model.model_json_schema()
    file_props = {}
    for name, (limit, description) in files.items():
        item = {"type": "string", "format": "binary"}
        file_props[name] = {**item, "description": description} if limit == 1 else {
            "type": "array", "items": item, "maxItems": limit, "description": description,
        }
    return {
        "requestBody": {
            "required": True,
            "content": {
                "application/json": {"schema": schema},
                "multipart/form-data": {
                    "schema": {
                        "title": f"{model.__name__}Form",
                        "type": "object",
                        "required": schema.get("required", []),
                        "properties": {**schema["properties"], **file_props},
                    }
                },
            },
        }
    }
