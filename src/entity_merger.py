
from copy import deepcopy
import json


def _print(verbose, message):
    """Выводит сообщение, только если включён подробный режим."""
    if verbose:
        print(message)


def _get_entity_schema(entity_type, schema):
    """
    Находит описание класса сущности в JSON Schema.
    Возвращает None, если схема не передана или класс не найден.
    """
    if not schema:
        return None

    definitions = schema.get("$defs", {})
    return definitions.get(entity_type)


def _allows_array(entity_type, attribute, schema):
    """
    Проверяет, разрешает ли JSON Schema массив для атрибута.

    Если схема не передана, считаем, что массив допустим.
    Это соответствует общему правилу объединения значений.
    """
    if not schema:
        return True

    entity_schema = _get_entity_schema(entity_type, schema)

    if not entity_schema:
        return False

    property_schema = entity_schema.get("properties", {}).get(attribute)

    if not property_schema:
        return False

    allowed_types = []

    if "type" in property_schema:
        allowed_types.append(property_schema["type"])

    for option in property_schema.get("oneOf", []):
        if "type" in option:
            allowed_types.append(option["type"])

    return "array" in allowed_types


def _to_list(value):
    """Преобразует одиночное значение в список."""
    if isinstance(value, list):
        return deepcopy(value)

    return [deepcopy(value)]


def _unique_values(values):
    """Удаляет точные повторы, сохраняя исходный порядок."""
    result = []

    for value in values:
        if value not in result:
            result.append(value)

    return result


def _merge_attribute(
    entity_id,
    entity_type,
    attribute,
    old_value,
    new_value,
    schema,
    conflicts,
    verbose
):
    """
    Объединяет значения одного атрибута.

    Правила:
    - одинаковые значения не дублируются;
    - разные значения объединяются в список, если схема разрешает массив;
    - если массив запрещён, старое значение остаётся в сущности,
      а конфликт сохраняется отдельно.
    """

    old_values = _to_list(old_value)
    new_values = _to_list(new_value)

    combined_values = _unique_values(old_values + new_values)

    if len(combined_values) == len(old_values):
        _print(
            verbose,
            f"    [БЕЗ ИЗМЕНЕНИЙ] {attribute}: "
            f"новое значение уже присутствует"
        )
        return deepcopy(old_value)

    if len(combined_values) == 1:
        return combined_values[0]

    if _allows_array(entity_type, attribute, schema):
        _print(
            verbose,
            f"    [ОБЪЕДИНЕНИЕ] {attribute}: "
            f"{old_value!r} + {new_value!r}"
        )
        return combined_values

    conflict = {
        "entity_id": entity_id,
        "entity_type": entity_type,
        "attribute": attribute,
        "existing_value": deepcopy(old_value),
        "incoming_value": deepcopy(new_value),
        "reason": (
            "Разные значения атрибута, "
            "но JSON Schema не разрешает массив"
        )
    }

    conflicts.append(conflict)

    _print(
        verbose,
        f"    [КОНФЛИКТ АТРИБУТА] {attribute}: "
        f"схема не разрешает объединить значения в массив"
    )

    return deepcopy(old_value)


def _merge_entity(existing, incoming, schema, conflicts, verbose):
    """Объединяет атрибуты двух сущностей с одинаковым id."""

    entity_id = existing["id"]
    existing_type = existing.get("type")
    incoming_type = incoming.get("type")

    _print(verbose, f"\n  Объединение сущности: {entity_id}")

    # Разные типы одной сущности — отдельный конфликт.
    if existing_type != incoming_type:
        conflict = {
            "entity_id": entity_id,
            "existing_type": existing_type,
            "incoming_type": incoming_type,
            "existing_entity": deepcopy(existing),
            "incoming_entity": deepcopy(incoming),
            "reason": "Одинаковый id имеет разные типы сущности"
        }

        conflicts.append(conflict)

        _print(
            verbose,
            f"    [КОНФЛИКТ ТИПОВ] "
            f"{existing_type!r} != {incoming_type!r}"
        )

        # Не смешиваем атрибуты сущностей разных классов.
        return existing

    # Проходим по атрибутам входящей сущности.
    for attribute, new_value in incoming.items():

        # id и type не объединяются.
        if attribute in ("id", "type"):
            continue

        # Атрибута ещё нет — просто добавляем.
        if attribute not in existing:
            existing[attribute] = deepcopy(new_value)

            _print(
                verbose,
                f"    [ДОБАВЛЕНИЕ АТРИБУТА] "
                f"{attribute}: {new_value!r}"
            )
            continue

        old_value = existing[attribute]

        existing[attribute] = _merge_attribute(
            entity_id=entity_id,
            entity_type=existing_type,
            attribute=attribute,
            old_value=old_value,
            new_value=new_value,
            schema=schema,
            conflicts=conflicts,
            verbose=verbose
        )

    return existing


def _relation_key(relation):
    """
    Создаёт ключ отношения для поиска дубликатов.
    Порядок полей в исходном словаре значения не имеет.
    """
    return (
        relation.get("subject"),
        relation.get("predicate"),
        relation.get("object")
    )


def _merge_relations(relations, verbose):
    """Удаляет повторяющиеся отношения, сохраняя порядок."""

    unique_relations = []
    seen = set()

    for relation in relations:
        key = _relation_key(relation)

        if key in seen:
            _print(
                verbose,
                f"  [ДУБЛЬ ОТНОШЕНИЯ] "
                f"{key[0]} --{key[1]}--> {key[2]}"
            )
            continue

        seen.add(key)
        unique_relations.append(deepcopy(relation))

        _print(
            verbose,
            f"  [ОТНОШЕНИЕ] "
            f"{key[0]} --{key[1]}--> {key[2]}"
        )

    return unique_relations


def merge_entities(
    data,
    schema=None,
    verbose=False,
    return_conflicts=False
):
    """
    Объединяет сущности и отношения из общего набора данных.

    Параметры:
        data:
            Словарь с ключами entities и relations.

        schema:
            Загруженная JSON Schema.
            Нужна, чтобы учитывать, какие атрибуты
            допускают массивы значений.

        verbose:
            Если True, выводит в консоль все основные операции.

        return_conflicts:
            Если True, возвращает также список конфликтов.

    Возвращает:
        По умолчанию:
            {"entities": [...], "relations": [...]}

        Если return_conflicts=True:
            (merged_data, conflicts)
    """

    if not isinstance(data, dict):
        raise TypeError("data должен быть словарём")

    if "entities" not in data or "relations" not in data:
        raise ValueError(
            "В data должны присутствовать ключи "
            "'entities' и 'relations'"
        )

    entities = data["entities"]
    relations = data["relations"]

    if not isinstance(entities, list):
        raise TypeError("data['entities'] должен быть списком")

    if not isinstance(relations, list):
        raise TypeError("data['relations'] должен быть списком")

    _print(verbose, "\n========== ОБЪЕДИНЕНИЕ СУЩНОСТЕЙ ==========")

    merged_entities = {}
    conflicts = []

    # Обрабатываем сущности по очереди.
    for entity in entities:
        if not isinstance(entity, dict):
            raise TypeError(
                f"Каждая сущность должна быть словарём: {entity!r}"
            )

        if "id" not in entity:
            raise ValueError(
                f"У сущности отсутствует id: {entity!r}"
            )

        entity_id = entity["id"]

        if entity_id not in merged_entities:
            merged_entities[entity_id] = deepcopy(entity)

            _print(
                verbose,
                f"\n[НОВАЯ СУЩНОСТЬ] "
                f"{entity_id} (тип: {entity.get('type')})"
            )
        else:
            _merge_entity(
                existing=merged_entities[entity_id],
                incoming=entity,
                schema=schema,
                conflicts=conflicts,
                verbose=verbose
            )

    _print(verbose, "\n========== ОБЪЕДИНЕНИЕ ОТНОШЕНИЙ ==========")

    merged_relations = _merge_relations(relations, verbose)

    merged_data = {
        "entities": list(merged_entities.values()),
        "relations": merged_relations
    }

    _print(verbose, "\n========== РЕЗУЛЬТАТ ==========")
    _print(verbose, f"Сущностей после объединения: {len(merged_data['entities'])}")
    _print(verbose, f"Отношений после объединения: {len(merged_data['relations'])}")
    _print(verbose, f"Зафиксировано конфликтов: {len(conflicts)}")

    if verbose and conflicts:
        print("\n========== СПИСОК КОНФЛИКТОВ ==========")

        for number, conflict in enumerate(conflicts, start=1):
            print(f"\nКонфликт {number}:")
            print(json.dumps(
                conflict,
                ensure_ascii=False,
                indent=4
            ))

    if return_conflicts:
        return merged_data, conflicts

    return merged_data
