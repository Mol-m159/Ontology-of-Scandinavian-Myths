"""
Преобразование JSON-данных онтологии в RDF-граф.

T-Box: http://example.org/norse-mythology#
Ожидаемая структура входных данных:
{
    "entities": [{"id": "...", "type": "Deity", ...}],
    "relations": [
        {"subject": "...", "predicate": "owns", "object": "..."}
    ]
}

Важно:
- URI сущностей строятся из их id: BASE_URI + URL-кодированный id.
- Это позволяет объединять результат с существующим A-Box, если id совпадают
  с локальными именами ресурсов в Turtle (например, Odin -> #Odin).
- Значения свойств из T-Box с диапазоном rdf:langString получают язык
  по умолчанию "ru".
- Source.language имеет тип xsd:language, Source.publicationDate — xsd:gYear.
- Конвертер не выполняет OWL reasoning и не выводит обратные/транзитивные связи.
"""

from __future__ import annotations

from typing import Any, Iterable
from urllib.parse import quote

from rdflib import Graph, Literal, Namespace, RDF, URIRef
from rdflib.namespace import XSD


BASE_URI = "http://example.org/norse-mythology#"
NM = Namespace(BASE_URI)


# Классы, объявленные в T-Box.
ENTITY_CLASSES = {
    "MythologicalEntity",
    "Character",
    "Deity",
    "Creature",
    "Hero",
    "Group",
    "Place",
    "Location",
    "World",
    "Artifact",
    "Weapon",
    "Event",
    "Myth",
    "Source",
}


# Допустимые datatype properties для каждого типа сущности.
TYPE_DATATYPE_PROPERTIES = {
    "MythologicalEntity": {"name", "description"},
    "Character": {"name", "description", "gender", "origin", "aliases"},
    "Deity": {
        "name", "description", "gender", "origin", "aliases",
        "domain", "symbols", "powers",
    },
    "Creature": {
        "name", "description", "gender", "origin", "aliases",
        "creatureType", "appearance", "abilities",
    },
    "Hero": {
        "name", "description", "gender", "origin", "aliases",
        "epithet", "notableDeeds",
    },
    "Group": {"name", "description", "groupType", "purpose"},
    "Place": {"name", "description"},
    "Location": {
        "name", "description", "locationType", "geographicalDescription",
    },
    "World": {
        "name", "description", "cosmologicalRole", "characteristics",
    },
    "Artifact": {
        "name", "description", "artifactType", "material", "properties",
    },
    "Weapon": {
        "name", "description", "artifactType", "material", "properties",
        "weaponType", "specialAbilities",
    },
    "Event": {
        "name", "description", "eventType", "timePeriod", "significance",
    },
    "Myth": {"name", "description", "narrative", "theme"},
    "Source": {
        "name", "description", "author", "sourceType",
        "language", "publicationDate",
    },
}


# Имена datatype properties совпадают с локальными именами в T-Box.
DATATYPE_PROPERTIES = {
    property_name: NM[property_name]
    for property_names in TYPE_DATATYPE_PROPERTIES.values()
    for property_name in property_names
}

# Диапазоны свойств, отличающиеся от rdf:langString.
SPECIAL_DATATYPES = {
    "language": XSD.language,
    "publicationDate": XSD.gYear,
}


# Object properties, объявленные в T-Box и JSON Schema.
OBJECT_PROPERTIES = {
    "appearsIn": NM.appearsIn,
    "causes": NM.causes,
    "childOf": NM.childOf,
    "describes": NM.describes,
    "livesIn": NM.livesIn,
    "locatedIn": NM.locatedIn,
    "memberOf": NM.memberOf,
    "opposes": NM.opposes,
    "owns": NM.owns,
    "parentOf": NM.parentOf,
    "participatesIn": NM.participatesIn,
    "relatedTo": NM.relatedTo,
    "rulesOver": NM.rulesOver,
    "spouseOf": NM.spouseOf,
    "uses": NM.uses,
}


def _entity_uri(entity_id: str, base_uri: str) -> URIRef:
    """Строит URI ресурса из id, сохраняя совместимость с локальными именами A-Box."""
    encoded_id = quote(entity_id, safe="-._~")
    return URIRef(f"{base_uri}{encoded_id}")


def _as_values(value: Any, *, entity_id: str, property_name: str) -> list[str]:
    """Приводит строку или массив строк к списку."""
    if isinstance(value, str):
        return [value]

    if isinstance(value, list):
        if not all(isinstance(item, str) for item in value):
            raise TypeError(
                f"Сущность '{entity_id}': свойство '{property_name}' "
                "должно содержать строку или массив строк."
            )
        return value

    raise TypeError(
        f"Сущность '{entity_id}': свойство '{property_name}' "
        "должно содержать строку или массив строк."
    )


def _literal(
    value: str,
    property_name: str,
    language: str,
) -> Literal:
    """Создаёт литерал согласно диапазону datatype property в T-Box."""
    datatype = SPECIAL_DATATYPES.get(property_name)

    if datatype is not None:
        return Literal(value, datatype=datatype)

    # В T-Box диапазон большинства текстовых свойств задан как rdf:langString.
    return Literal(value, lang=language)


def _validate_entity(entity: Any, index: int) -> tuple[str, str]:
    if not isinstance(entity, dict):
        raise TypeError(f"entities[{index}] должен быть JSON-объектом.")

    entity_id = entity.get("id")
    entity_type = entity.get("type")

    if not isinstance(entity_id, str) or not entity_id.strip():
        raise ValueError(f"У сущности entities[{index}] отсутствует непустой строковый id.")

    if not isinstance(entity_type, str) or entity_type not in ENTITY_CLASSES:
        raise ValueError(
            f"У сущности '{entity_id}' неизвестный type: {entity_type!r}. "
            f"Допустимые типы: {', '.join(sorted(ENTITY_CLASSES))}."
        )

    return entity_id, entity_type


def _add_entities(
    graph: Graph,
    entities: list[Any],
    base_uri: str,
    language: str,
    verbose: bool,
) -> dict[str, str]:
    """Добавляет типы и атрибуты сущностей. Возвращает id -> type."""
    known_types: dict[str, str] = {}

    for index, entity in enumerate(entities):
        entity_id, entity_type = _validate_entity(entity, index)

        previous_type = known_types.get(entity_id)
        if previous_type is not None and previous_type != entity_type:
            raise ValueError(
                f"Конфликт типов для id '{entity_id}': "
                f"'{previous_type}' и '{entity_type}'."
            )
        known_types[entity_id] = entity_type

        subject = _entity_uri(entity_id, base_uri)
        graph.add((subject, RDF.type, NM[entity_type]))

        allowed_properties = TYPE_DATATYPE_PROPERTIES[entity_type]
        for property_name, value in entity.items():
            if property_name in {"id", "type"} or value is None:
                continue

            if property_name not in allowed_properties:
                raise ValueError(
                    f"Сущность '{entity_id}' типа '{entity_type}' содержит "
                    f"неподдерживаемое свойство '{property_name}'."
                )

            predicate = DATATYPE_PROPERTIES[property_name]
            values = _as_values(
                value,
                entity_id=entity_id,
                property_name=property_name,
            )

            for item in values:
                graph.add((
                    subject,
                    predicate,
                    _literal(item, property_name, language),
                ))

        if verbose:
            print(
                f"[RDF] Сущность добавлена: id='{entity_id}', "
                f"type='{entity_type}'."
            )

    return known_types


def _add_relations(
    graph: Graph,
    relations: list[Any],
    base_uri: str,
    verbose: bool,
) -> None:
    """Добавляет объектные свойства между URI сущностей."""
    for index, relation in enumerate(relations):
        if not isinstance(relation, dict):
            raise TypeError(f"relations[{index}] должен быть JSON-объектом.")

        missing = [
            key for key in ("subject", "predicate", "object")
            if key not in relation
        ]
        if missing:
            raise ValueError(
                f"В relations[{index}] отсутствуют поля: {', '.join(missing)}."
            )

        subject_id = relation["subject"]
        predicate_name = relation["predicate"]
        object_id = relation["object"]

        if not isinstance(subject_id, str) or not subject_id.strip():
            raise ValueError(f"В relations[{index}] поле subject должно быть непустой строкой.")
        if not isinstance(object_id, str) or not object_id.strip():
            raise ValueError(f"В relations[{index}] поле object должно быть непустой строкой.")
        if not isinstance(predicate_name, str) or predicate_name not in OBJECT_PROPERTIES:
            raise ValueError(
                f"В relations[{index}] неизвестный predicate: {predicate_name!r}. "
                f"Допустимые предикаты: {', '.join(sorted(OBJECT_PROPERTIES))}."
            )

        triple = (
            _entity_uri(subject_id, base_uri),
            OBJECT_PROPERTIES[predicate_name],
            _entity_uri(object_id, base_uri),
        )
        was_present = triple in graph
        graph.add(triple)

        if verbose:
            status = "дубликат" if was_present else "добавлено"
            print(
                f"[RDF] Отношение {status}: "
                f"{subject_id} --{predicate_name}--> {object_id}"
            )


def convert_to_rdf(
    data: dict[str, Any],
    base_uri: str = BASE_URI,
    language: str = "ru",
    verbose: bool = False,
) -> Graph:
    """
    Преобразует объединённый JSON-объект в rdflib.Graph.

    Args:
        data: объект с обязательными списками entities и relations.
        base_uri: namespace ресурсов. Для объединения с текущим A-Box
                  оставьте значение по умолчанию.
        language: языковая метка для литералов rdf:langString (по умолчанию ru).
        verbose: выводить ли информацию о добавляемых сущностях и отношениях.

    Returns:
        rdflib.Graph: RDF-граф, готовый к объединению с существующим A-Box.

    Raises:
        TypeError / ValueError: при некорректной структуре или неизвестных
                                типах, свойствах и предикатах.
    """
    if not isinstance(data, dict):
        raise TypeError("data должен быть словарём (JSON-объектом).")

    if not isinstance(base_uri, str) or not base_uri:
        raise ValueError("base_uri должен быть непустой строкой.")

    if not base_uri.endswith(("#", "/")):
        raise ValueError("base_uri должен заканчиваться символом '#' или '/'.")

    if not isinstance(language, str) or not language.strip():
        raise ValueError("language должен быть непустым языковым тегом.")

    entities = data.get("entities")
    relations = data.get("relations")

    if not isinstance(entities, list):
        raise TypeError("Поле data['entities'] должно быть списком.")
    if not isinstance(relations, list):
        raise TypeError("Поле data['relations'] должно быть списком.")

    graph = Graph()
    graph.bind("nm", Namespace(base_uri))
    graph.bind("rdf", RDF)
    graph.bind("xsd", XSD)

    _add_entities(graph, entities, base_uri, language, verbose)
    _add_relations(graph, relations, base_uri, verbose)

    if verbose:
        print(f"[RDF] Конвертация завершена. Всего уникальных троек: {len(graph)}.")

    return graph