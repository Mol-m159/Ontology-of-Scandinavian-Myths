from copy import deepcopy


def get_string_fields(schema):
    """
    Определяет строковые атрибуты сущностей по JSON Schema.
    Учитывает поля, заданные как string или как oneOf: string/array.
    """
    string_fields = set()

    for definition in schema.get("$defs", {}).values():
        properties = definition.get("properties", {})

        for field_name, field_schema in properties.items():
            if field_name in {"id", "type"}:
                continue

            field_types = set()

            if "type" in field_schema:
                field_types.add(field_schema["type"])

            for option in field_schema.get("oneOf", []):
                if "type" in option:
                    field_types.add(option["type"])

            if "string" in field_types or "array" in field_types:
                string_fields.add(field_name)

    return string_fields


def normalize_string(value):
    """
    Убирает пробелы в начале и конце строки.
    Внутреннее содержимое не изменяет.
    """
    return value.strip()


def normalize_value(value):
    """
    Нормализует строку или массив строк.
    Сохраняет исходный формат значения.
    Удаляет пустые и повторяющиеся элементы массива.
    """
    if isinstance(value, str):
        normalized = normalize_string(value)

        if not normalized:
            return None

        return normalized

    if isinstance(value, list):
        normalized_values = []
        seen = set()

        for item in value:
            if isinstance(item, str):
                item = normalize_string(item)

                if not item:
                    continue

                if item in seen:
                    continue

                seen.add(item)

            normalized_values.append(item)

        if not normalized_values:
            return None

        return normalized_values

    return value


def normalize_entity(entity, string_fields):
    """Нормализует одну сущность."""
    entity = deepcopy(entity)

    if not isinstance(entity, dict):
        return entity

    # ID нормализуется одинаково во всех сущностях.
    if isinstance(entity.get("id"), str):
        entity["id"] = normalize_string(entity["id"])

    for field in string_fields:
        if field not in entity:
            continue

        normalized = normalize_value(entity[field])

        # Пустые необязательные атрибуты удаляются.
        if normalized is None:
            del entity[field]
        else:
            entity[field] = normalized

    return entity


def normalize_relation(relation):
    """Нормализует одну связь между сущностями."""
    relation = deepcopy(relation)

    if not isinstance(relation, dict):
        return relation

    for field in ("subject", "predicate", "object"):
        if isinstance(relation.get(field), str):
            relation[field] = normalize_string(relation[field])

    return relation


def normalize_data(data, schema):
    """
    Нормализует общий набор данных:
    {
        "entities": [...],
        "relations": [...]
    }

    Исходный словарь не изменяется.
    """
    if not isinstance(data, dict):
        raise TypeError("Ожидается словарь с entities и relations.")

    if not isinstance(data.get("entities"), list):
        raise ValueError("Поле entities должно быть списком.")

    if not isinstance(data.get("relations"), list):
        raise ValueError("Поле relations должно быть списком.")

    string_fields = get_string_fields(schema)

    normalized_data = {
        "entities": [
            normalize_entity(entity, string_fields)
            for entity in data["entities"]
        ],
        "relations": [
            normalize_relation(relation)
            for relation in data["relations"]
        ]
    }

    return normalized_data


