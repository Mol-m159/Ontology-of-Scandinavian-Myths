"""
Объединение RDF-графа, полученного из JSON, с существующим A-Box.
"""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import Any

from rdflib import Graph, RDF, RDFS, URIRef
from rdflib.namespace import OWL


def load_abox(path: str | Path, format: str = "turtle") -> Graph:
    """
    Загружает существующий A-Box в RDF-граф.
    """
    file_path = Path(path)
    if not file_path.is_file():
        raise FileNotFoundError(f"Файл A-Box не найден: {file_path}")

    graph = Graph()
    try:
        graph.parse(str(file_path), format=format)
    except Exception as exc:
        raise ValueError(
            f"Не удалось прочитать A-Box '{file_path}': {exc}"
        ) from exc

    return graph


def load_tbox(path: str | Path, format: str = "turtle") -> Graph:
    """Загружает T-Box, используемый для проверки классов и OWL-свойств."""
    file_path = Path(path)
    if not file_path.is_file():
        raise FileNotFoundError(f"Файл T-Box не найден: {file_path}")

    graph = Graph()
    try:
        graph.parse(str(file_path), format=format)
    except Exception as exc:
        raise ValueError(
            f"Не удалось прочитать T-Box '{file_path}': {exc}"
        ) from exc

    return graph


def _copy_graph(source: Graph) -> Graph:
    """Создаёт независимую копию графа и сохраняет namespace bindings."""
    result = Graph()
    for prefix, namespace in source.namespaces():
        result.bind(prefix, namespace)
    for triple in source:
        result.add(triple)
    return result


def _class_ancestors(tbox: Graph) -> dict[URIRef, set[URIRef]]:
    """
    Строит множество суперклассов для каждого класса с учётом транзитивности.
    Сам класс включается в собственное множество.
    """
    parents: dict[URIRef, set[URIRef]] = defaultdict(set)

    for child, parent in tbox.subject_objects(RDFS.subClassOf):
        if isinstance(child, URIRef) and isinstance(parent, URIRef):
            parents[child].add(parent)

    classes = set(parents)
    classes.update(
        class_uri for class_uri in tbox.subjects(RDF.type, OWL.Class)
        if isinstance(class_uri, URIRef)
    )
    for parent_set in parents.values():
        classes.update(parent_set)

    ancestors: dict[URIRef, set[URIRef]] = {}
    for class_uri in classes:
        found: set[URIRef] = set()
        pending = list(parents.get(class_uri, set()))

        while pending:
            parent = pending.pop()
            if parent in found:
                continue
            found.add(parent)
            pending.extend(parents.get(parent, set()) - found)

        found.add(class_uri)
        ancestors[class_uri] = found

    return ancestors


def _incompatible_class_pairs(
    graph: Graph,
    ancestors: dict[URIRef, set[URIRef]],
) -> list[dict[str, str]]:
    """
    Ищет ресурсы с несколькими несопоставимыми классами.

    Классы считаются совместимыми, если один является подклассом другого.
    Например, Deity + Character — совместимая пара; Deity + Creature —
    конфликт, поскольку классы находятся в разных ветвях иерархии T-Box.
    """
    conflicts: list[dict[str, str]] = []

    for subject in set(graph.subjects(RDF.type, None)):
        types = {
            class_uri
            for class_uri in graph.objects(subject, RDF.type)
            if isinstance(class_uri, URIRef)
            and class_uri in ancestors
        }

        ordered_types = sorted(types, key=str)
        for index, first in enumerate(ordered_types):
            for second in ordered_types[index + 1:]:
                compatible = (
                    first in ancestors.get(second, {second})
                    or second in ancestors.get(first, {first})
                )
                if not compatible:
                    conflicts.append({
                        "kind": "incompatible_classes",
                        "subject": str(subject),
                        "class_1": str(first),
                        "class_2": str(second),
                        "message": (
                            "У одного ресурса обнаружены классы из "
                            "несопоставимых ветвей иерархии T-Box."
                        ),
                    })

    return conflicts


def _property_characteristics(tbox: Graph) -> dict[str, set[URIRef]]:
    """Считывает функциональные, асимметричные и иррефлексивные свойства."""
    characteristics = {
        "functional": set(tbox.subjects(RDF.type, OWL.FunctionalProperty)),
        "asymmetric": set(tbox.subjects(RDF.type, OWL.AsymmetricProperty)),
        "irreflexive": set(tbox.subjects(RDF.type, OWL.IrreflexiveProperty)),
    }
    return characteristics


def _property_conflicts(
    graph: Graph,
    characteristics: dict[str, set[URIRef]],
) -> list[dict[str, str]]:
    """Проверяет нарушения объявленных в T-Box характеристик object properties."""
    conflicts: list[dict[str, str]] = []

    # Функциональное свойство: у одного субъекта не должно быть разных объектов.
    for predicate in characteristics["functional"]:
        by_subject: dict[Any, set[Any]] = defaultdict(set)
        for subject, obj in graph.subject_objects(predicate):
            by_subject[subject].add(obj)

        for subject, objects in by_subject.items():
            if len(objects) > 1:
                conflicts.append({
                    "kind": "functional_property",
                    "subject": str(subject),
                    "predicate": str(predicate),
                    "objects": " | ".join(sorted(map(str, objects))),
                    "message": (
                        "Функциональное свойство имеет несколько разных "
                        "значений для одного субъекта."
                    ),
                })

    # Иррефлексивное свойство: субъект не может ссылаться сам на себя.
    for predicate in characteristics["irreflexive"]:
        for subject, obj in graph.subject_objects(predicate):
            if subject == obj:
                conflicts.append({
                    "kind": "irreflexive_property",
                    "subject": str(subject),
                    "predicate": str(predicate),
                    "object": str(obj),
                    "message": "Иррефлексивное свойство связано с самим собой.",
                })

    # Асимметричное свойство: обратная пара утверждений недопустима.
    for predicate in characteristics["asymmetric"]:
        pairs = set(graph.subject_objects(predicate))
        for subject, obj in pairs:
            if subject != obj and (obj, predicate, subject) in pairs:
                left, right = sorted((str(subject), str(obj)))
                key = (left, right, str(predicate))
                # Добавляем одну запись на неупорядоченную пару.
                if not any(
                    item.get("_key") == key for item in conflicts
                ):
                    conflicts.append({
                        "kind": "asymmetric_property",
                        "subject": left,
                        "predicate": str(predicate),
                        "object": right,
                        "message": (
                            "Для асимметричного свойства присутствуют "
                            "оба направления связи."
                        ),
                        "_key": key,
                    })

    for conflict in conflicts:
        conflict.pop("_key", None)

    return conflicts


def _format_report(
    existing_graph: Graph,
    new_graph: Graph,
    merged_graph: Graph,
    conflicts: list[dict[str, str]],
) -> dict[str, Any]:
    existing_triples = set(existing_graph)
    new_triples = set(new_graph)
    merged_triples = set(merged_graph)

    duplicate_triples = existing_triples & new_triples
    added_triples = new_triples - existing_triples

    existing_entities = set(existing_graph.subjects(RDF.type, None))
    new_entities = set(new_graph.subjects(RDF.type, None))

    return {
        "existing_triples": len(existing_triples),
        "incoming_triples": len(new_triples),
        "added_triples": len(added_triples),
        "duplicate_triples": len(duplicate_triples),
        "merged_triples": len(merged_triples),
        "new_entities": len(new_entities - existing_entities),
        "already_existing_entities": len(new_entities & existing_entities),
        "conflict_count": len(conflicts),
        "conflicts": conflicts,
        # Множества оставлены в отчёте для подробного аудита.
        "added_triples_details": sorted(
            (tuple(map(str, triple)) for triple in added_triples)
        ),
        "duplicate_triples_details": sorted(
            (tuple(map(str, triple)) for triple in duplicate_triples)
        ),
    }


def merge_graphs(
    existing_graph: Graph,
    new_graph: Graph,
    tbox_path: str | Path | None = None,
    tbox_graph: Graph | None = None,
    verbose: bool = False,
) -> tuple[Graph, dict[str, Any]]:
    """
    Объединяет новый RDF-граф с существующим A-Box.

    Идентичные тройки сохраняются в одном экземпляре. Различающиеся
    литералы и отношения не удаляются: они остаются отдельными RDF-тройками.
    Проверяются конфликты типов и OWL-характеристики свойств, объявленные
    в переданном T-Box.

    Args:
        existing_graph: существующий A-Box.
        new_graph: граф, полученный, например, через convert_to_rdf().
        tbox_path: путь к T-Box (необязателен, если передан tbox_graph).
        tbox_graph: уже загруженный T-Box.
        verbose: печатать отчёт о ходе объединения.

    Returns:
        (merged_graph, report): новый объединённый граф и словарь отчёта.
    """
    if not isinstance(existing_graph, Graph):
        raise TypeError("existing_graph должен быть экземпляром rdflib.Graph.")
    if not isinstance(new_graph, Graph):
        raise TypeError("new_graph должен быть экземпляром rdflib.Graph.")
    if tbox_graph is not None and not isinstance(tbox_graph, Graph):
        raise TypeError("tbox_graph должен быть экземпляром rdflib.Graph.")

    if tbox_graph is None and tbox_path is not None:
        tbox_graph = load_tbox(tbox_path)

    merged_graph = _copy_graph(existing_graph)
    merged_graph += new_graph

    conflicts: list[dict[str, str]] = []
    if tbox_graph is not None:
        ancestors = _class_ancestors(tbox_graph)
        conflicts.extend(_incompatible_class_pairs(merged_graph, ancestors))

        characteristics = _property_characteristics(tbox_graph)
        conflicts.extend(_property_conflicts(merged_graph, characteristics))

    report = _format_report(
        existing_graph,
        new_graph,
        merged_graph,
        conflicts,
    )

    if verbose:
        print("[RDF MERGER] Объединение завершено.")
        print(f"  Троек в исходном A-Box: {report['existing_triples']}")
        print(f"  Троек во входящем графе: {report['incoming_triples']}")
        print(f"  Добавлено новых троек: {report['added_triples']}")
        print(f"  Совпадающих троек: {report['duplicate_triples']}")
        print(f"  Троек в объединённом графе: {report['merged_triples']}")
        print(f"  Новых сущностей: {report['new_entities']}")
        print(f"  Уже существовавших сущностей: {report['already_existing_entities']}")
        print(f"  Обнаружено конфликтов: {report['conflict_count']}")

        for conflict in conflicts:
            print(
                f"  [КОНФЛИКТ: {conflict['kind']}] "
                f"{conflict['message']} "
                f"Детали: {conflict}"
            )

    return merged_graph, report


def merge_with_abox(
    abox_path: str | Path,
    new_graph: Graph,
    tbox_path: str | Path | None = None,
    verbose: bool = False,
    abox_format: str = "turtle",
    tbox_format: str = "turtle",
) -> tuple[Graph, dict[str, Any]]:
    """
    Загружает A-Box в граф и запускает merge_graphs.

    """
    existing_graph = load_abox(abox_path, format=abox_format)

    tbox_graph = None
    if tbox_path is not None:
        tbox_graph = load_tbox(tbox_path, format=tbox_format)

    return merge_graphs(
        existing_graph=existing_graph,
        new_graph=new_graph,
        tbox_graph=tbox_graph,
        verbose=verbose,
    )
