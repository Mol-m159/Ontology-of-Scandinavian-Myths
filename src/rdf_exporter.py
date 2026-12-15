"""Экспорт итогового RDF-графа онтологии.

Модуль отвечает только за сериализацию готового RDF-графа в файл.

Основная функция:
    export_graph(graph, output_path, rdf_format="turtle")

Возвращает словарь с параметрами экспорта. По умолчанию после записи
выполняется проверка: файл повторно загружается в RDFLib, а число троек
сверяется с исходным графом.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path
from typing import Any

from rdflib import Graph


_FORMAT_ALIASES = {
    "ttl": "turtle",
    "turtle": "turtle",
    "nt": "nt",
    "n-triples": "nt",
    "xml": "xml",
    "rdfxml": "xml",
    "rdf/xml": "xml",
    "json-ld": "json-ld",
    "jsonld": "json-ld",
    "n3": "n3",
    "trig": "trig",
    "trix": "trix",
}

_FILE_EXTENSIONS = {
    "turtle": ".ttl",
    "nt": ".nt",
    "xml": ".rdf",
    "json-ld": ".jsonld",
    "n3": ".n3",
    "trig": ".trig",
    "trix": ".trix",
}


def _normalize_format(rdf_format: str) -> str:
    """Нормализует название формата и сообщает о неподдерживаемом формате."""
    if not isinstance(rdf_format, str) or not rdf_format.strip():
        raise ValueError("Формат RDF должен быть непустой строкой.")

    normalized = _FORMAT_ALIASES.get(rdf_format.strip().lower())
    if normalized is None:
        available = ", ".join(sorted(_FORMAT_ALIASES))
        raise ValueError(
            f"Неподдерживаемый формат RDF: {rdf_format!r}. "
            f"Доступные обозначения: {available}."
        )
    return normalized


def export_graph(
    graph: Graph,
    output_path: str | os.PathLike[str] = "ontology/abox_norse_mythology_updated.ttl",
    rdf_format: str = "turtle",
    *,
    encoding: str = "utf-8",
    create_dirs: bool = True,
    verify: bool = True,
    verbose: bool = False,
) -> dict[str, Any]:
    """Сохраняет RDF-граф в файл и, при необходимости, проверяет результат.

    Args:
        graph: Готовый RDFLib Graph, например результат merge_with_abox().
        output_path: Путь к выходному файлу.
        rdf_format: Формат сериализации: turtle, nt, xml, json-ld, n3, trig или trix.
        encoding: Кодировка файла.
        create_dirs: Создать родительские каталоги, если их ещё нет.
        verify: Повторно загрузить файл и сравнить число троек.
        verbose: Выводить ход экспорта в консоль.

    Returns:
        Словарь с путём, форматом, количеством троек и результатом проверки.

    Raises:
        TypeError: Если graph не является экземпляром rdflib.Graph.
        ValueError: Если формат не поддерживается.
        OSError: Если каталог или файл невозможно создать/записать.
        RuntimeError: Если проверка сохранённого файла не пройдена.
    """
    if not isinstance(graph, Graph):
        raise TypeError("Параметр graph должен быть экземпляром rdflib.Graph.")

    fmt = _normalize_format(rdf_format)
    destination = Path(output_path).expanduser()
    if not destination.name:
        raise ValueError("Необходимо указать имя выходного файла.")

    parent = destination.parent
    if create_dirs:
        parent.mkdir(parents=True, exist_ok=True)
    elif not parent.exists():
        raise FileNotFoundError(f"Каталог не существует: {parent}")

    triple_count = len(graph)
    if verbose:
        print("[rdf_exporter] Начало экспорта RDF-графа")
        print(f"[rdf_exporter] Формат: {fmt}")
        print(f"[rdf_exporter] Троек для сохранения: {triple_count}")
        print(f"[rdf_exporter] Файл: {destination}")

    serialized = graph.serialize(format=fmt, encoding=encoding)
    if isinstance(serialized, str):
        file_bytes = serialized.encode(encoding)
    else:
        file_bytes = bytes(serialized)

    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            prefix=f".{destination.name}.",
            suffix=".tmp",
            dir=str(parent),
            delete=False,
        ) as temporary_file:
            temporary_file.write(file_bytes)
            temporary_file.flush()
            os.fsync(temporary_file.fileno())
            temporary_path = Path(temporary_file.name)

        os.replace(temporary_path, destination)
        temporary_path = None
    finally:
        if temporary_path is not None:
            try:
                temporary_path.unlink(missing_ok=True)
            except OSError:
                pass

    verification_passed: bool | None = None
    verified_triples: int | None = None

    if verify:
        check_graph = Graph()
        check_graph.parse(destination.as_posix(), format=fmt)
        verified_triples = len(check_graph)
        verification_passed = verified_triples == triple_count

        if not verification_passed:
            raise RuntimeError(
                "Проверка экспорта не пройдена: "
                f"в исходном графе {triple_count} троек, "
                f"после повторной загрузки {verified_triples}."
            )

    report: dict[str, Any] = {
        "output_path": str(destination.resolve()),
        "format": fmt,
        "encoding": encoding,
        "triple_count": triple_count,
        "file_size_bytes": destination.stat().st_size,
        "verified": verification_passed,
        "verified_triples": verified_triples,
    }

    if verbose:
        print(f"[rdf_exporter] Файл записан: {report['output_path']}")
        print(f"[rdf_exporter] Размер: {report['file_size_bytes']} байт")
        if verify:
            print(
                "[rdf_exporter] Проверка: успешно; "
                f"повторно загружено троек: {verified_triples}"
            )
        print("[rdf_exporter] Экспорт завершён")

    return report


def export_turtle(
    graph: Graph,
    output_path: str | os.PathLike[str] = "ontology/abox_norse_mythology_updated.ttl",
    *,
    verify: bool = True,
    verbose: bool = False,
) -> dict[str, Any]:
    return export_graph(
        graph=graph,
        output_path=output_path,
        rdf_format="turtle",
        verify=verify,
        verbose=verbose,
    )

