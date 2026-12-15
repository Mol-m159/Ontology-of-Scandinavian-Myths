
import json
from pathlib import Path
from typing import Any


class ValidatorConfigurationError(Exception):
    """Ошибка загрузки или настройки JSON Schema."""
    pass



def get_class_ancestors(class_name: str, classes: dict) -> set[str]:
    """
    Возвращает класс и всех его родителей
    согласно иерархии x-ontology.classes.
    """

    ancestors = set()
    stack = [class_name]

    while stack:
        current = stack.pop()

        if current in ancestors:
            continue

        ancestors.add(current)

        class_info = classes.get(current, {})
        parents = class_info.get("parents", [])

        stack.extend(parents)

    return ancestors


def validate_references(
    data: dict,
    ontology: dict
) -> list[str]:
    """
    Проверяет:
    - существование ID в subject и object;
    - отсутствие конфликтующих типов у одного ID;
    - соответствие domain и range отношений.
    """

    errors = []

    entities = data.get("entities", [])
    relations = data.get("relations", [])

    classes = ontology.get("classes", {})
    object_properties = ontology.get("objectProperties", {})

    # Собираем типы сущностей по ID.
    entity_types = {}

    for entity in entities:
        if not isinstance(entity, dict):
            continue

        entity_id = entity.get("id")
        entity_type = entity.get("type")

        if not entity_id or not entity_type:
            continue

        entity_types.setdefault(entity_id, set()).add(entity_type)

    # Один ID не должен обозначать разные классы.
    for entity_id, types in entity_types.items():
        if len(types) > 1:
            errors.append(
                f"ID '{entity_id}' используется с разными типами: "
                f"{', '.join(sorted(types))}."
            )

    # Проверяем отношения.
    for index, relation in enumerate(relations):
        if not isinstance(relation, dict):
            continue

        subject = relation.get("subject")
        predicate = relation.get("predicate")
        obj = relation.get("object")

        if not subject or not predicate or not obj:
            continue

        relation_number = index + 1

        if subject not in entity_types:
            errors.append(
                f"Отношение №{relation_number}: "
                f"сущность subject '{subject}' не найдена."
            )
            continue

        if obj not in entity_types:
            errors.append(
                f"Отношение №{relation_number}: "
                f"сущность object '{obj}' не найдена."
            )
            continue

        property_info = object_properties.get(predicate)

        if not property_info:
            errors.append(
                f"Отношение №{relation_number}: "
                f"неизвестное свойство '{predicate}'."
            )
            continue

        expected_domain = property_info.get("domain")
        expected_range = property_info.get("range")

        subject_types = entity_types[subject]
        object_types = entity_types[obj]

        # Проверяем domain.
        for actual_type in subject_types:
            ancestors = get_class_ancestors(actual_type, classes)

            if isinstance(expected_domain, list):
                # Для нескольких допустимых классов достаточно,
                # чтобы субъект принадлежал хотя бы одному из них.
                if not any(domain in ancestors for domain in expected_domain):
                    errors.append(
                        f"Relation '{predicate}': subject '{subject}' "
                        f"has incompatible domain. Expected one of "
                        f"{expected_domain}, found {ancestors}."
                    )
            else:
                if expected_domain not in ancestors:
                    errors.append(
                        f"Relation '{predicate}': subject '{subject}' "
                        f"has incompatible domain. Expected {expected_domain}, "
                        f"found {ancestors}."
                    )

        # Проверяем range.
        for actual_type in object_types:
            ancestors = get_class_ancestors(actual_type, classes)

            if expected_range not in ancestors:
                errors.append(
                    f"Отношение №{relation_number} ({predicate}): "
                    f"тип object '{actual_type}' не соответствует "
                    f"range '{expected_range}'."
                )

    return errors


def validate_data(
    data: dict,
    schema
) -> dict:
    """
    Проверяет данные по JSON Schema и проверяет
    связность сущностей и отношений.

    Возвращает отчет:
    {
        "valid": bool,
        "errors": []
    }
    """

    try:
        from jsonschema import Draft202012Validator
    except ImportError as error:
        raise ValidatorConfigurationError(
            "Не установлена библиотека jsonschema. "
            "Выполните: pip install jsonschema"
        ) from error

    # Проверяем корректность самой схемы.
    Draft202012Validator.check_schema(schema)

    validator = Draft202012Validator(schema)

    errors = []

    # Проверка структуры и типов данных.
    schema_errors = sorted(
        validator.iter_errors(data),
        key=lambda error: list(map(str, error.absolute_path))
    )

    for error in schema_errors:
        location = ".".join(
            str(part) for part in error.absolute_path
        ) or "корень JSON"

        errors.append(
            f"Ошибка в '{location}': {error.message}"
        )

    # Дополнительные проверки возможны, только если структура верхнего уровня корректна.
    if (
        isinstance(data, dict)
        and isinstance(data.get("entities"), list)
        and isinstance(data.get("relations"), list)
    ):
        ontology = schema.get("x-ontology", {})

        errors.extend(
            validate_references(data, ontology)
        )

    return {
        "valid": len(errors) == 0,
        "errors": errors
    }
