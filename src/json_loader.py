
import json
from pathlib import Path
from typing import Any, Iterable


class JsonLoaderError(Exception):
    """Ошибка при загрузке JSON-файлов."""
    pass


def load_json_files(file_paths: Iterable[str | Path]) -> dict[str, list[dict[str, Any]]]:
    """
    Загружает несколько JSON-файлов и объединяет их содержимое.

    Каждый файл должен содержать два раздела:
    - entities — список сущностей;
    - relations — список отношений.

    Дубликаты не удаляются и не объединяются.
    """

    result = {
        "entities": [],
        "relations": []
    }

    file_paths = list(file_paths)

    if not file_paths:
        raise JsonLoaderError("Не указаны JSON-файлы для загрузки.")

    for file_path in file_paths:
        path = Path(file_path)

        if not path.exists():
            raise JsonLoaderError(
                f"Файл не найден: {path}"
            )

        if not path.is_file():
            raise JsonLoaderError(
                f"Указанный путь не является файлом: {path}"
            )

        try:
            with path.open("r", encoding="utf-8-sig") as file:
                data = json.load(file)

        except json.JSONDecodeError as error:
            raise JsonLoaderError(
                f"Ошибка чтения JSON в файле {path}: {error}"
            ) from error

        except OSError as error:
            raise JsonLoaderError(
                f"Не удалось открыть файл {path}: {error}"
            ) from error

        if not isinstance(data, dict):
            raise JsonLoaderError(
                f"Корень JSON должен быть объектом: {path}"
            )

        for section in ("entities", "relations"):
            if section not in data:
                raise JsonLoaderError(
                    f"В файле {path} отсутствует раздел '{section}'."
                )

            if not isinstance(data[section], list):
                raise JsonLoaderError(
                    f"Раздел '{section}' должен быть списком: {path}"
                )

        result["entities"].extend(data["entities"])
        result["relations"].extend(data["relations"])

    return result
