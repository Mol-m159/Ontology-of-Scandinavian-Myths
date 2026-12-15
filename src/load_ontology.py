from pathlib import Path
from urllib.parse import urlencode

import requests

from rdflib import Graph, URIRef, BNode, Literal
from owlrl import DeductiveClosure, OWLRL_Semantics


ROOT = Path(__file__).resolve().parent.parent

ONTOLOGY_DIR = ROOT / "ontology"

TBOX_PATH = ONTOLOGY_DIR / "tbox_norse_mythology.ttl"
ABOX_PATH = ONTOLOGY_DIR / "abox_norse_mythology_updated.ttl"

OUTPUT_PATH = ONTOLOGY_DIR / "norse_mythology_inferred.ttl"

FUSEKI_URL = "http://localhost:3030"
DATASET = "ds"

GRAPH_URI = "http://example.org/norse-mythology"

AUTH = ("admin", "admin")

UPLOAD_URL = (
    f"{FUSEKI_URL}/{DATASET}/data?"
    + urlencode({"graph": GRAPH_URI})
)


def load_graph(path: Path) -> Graph:
    """Загружает RDF-граф из файла в формате Turtle."""

    if not path.exists():
        raise FileNotFoundError(f"Файл не найден: {path}")

    graph = Graph()
    graph.parse(path, format="turtle")

    print(f"Загружен {path.name}: {len(graph)} триплетов")

    return graph


def validate_rdf_graph(graph: Graph, stage: str) -> None:
    """Проверяет структуру RDF-графа без изменения его содержимого."""

    print(f"\nПроверка RDF-графа: {stage}")

    invalid_triples = []

    for subject, predicate, obj in graph:

        valid_subject = isinstance(subject, (URIRef, BNode))
        valid_predicate = isinstance(predicate, URIRef)
        valid_object = isinstance(obj, (URIRef, BNode, Literal))

        if not (
            valid_subject
            and valid_predicate
            and valid_object
        ):
            invalid_triples.append(
                (subject, predicate, obj)
            )

    if invalid_triples:
        print(
            f"Обнаружено некорректных триплетов: "
            f"{len(invalid_triples)}"
        )

        for triple in invalid_triples[:20]:
            print("\nНекорректный триплет:")
            print(f"Субъект:  {repr(triple[0])}")
            print(f"Предикат: {repr(triple[1])}")
            print(f"Объект:   {repr(triple[2])}")

        raise ValueError(
            f"Проверка RDF не пройдена: {stage}"
        )

    print(f"Проверка пройдена: {len(graph)} триплетов")

def create_export_graph(graph: Graph) -> Graph:
    """
    Создаёт отдельную копию графа для экспорта в Fuseki.

    Исходный граф не изменяется.
    В экспортную копию включаются только триплеты,
    соответствующие структуре стандартного RDF.
    """

    export_graph = Graph()

    for prefix, namespace in graph.namespaces():
        export_graph.bind(prefix, namespace)

    excluded_triples = 0

    for subject, predicate, obj in graph:

        valid_subject = isinstance(subject, (URIRef, BNode))
        valid_predicate = isinstance(predicate, URIRef)
        valid_object = isinstance(obj, (URIRef, BNode, Literal))

        if (
            valid_subject
            and valid_predicate
            and valid_object
        ):
            export_graph.add((subject, predicate, obj))
        else:
            excluded_triples += 1

    print("\nПодготовка графа для экспорта:")
    print(f"Полный граф: {len(graph)} триплетов")
    print(f"Исключено некорректных триплетов: {excluded_triples}")
    print(f"Экспортный граф: {len(export_graph)} триплетов")

    return export_graph

def merge_graphs(tbox: Graph, abox: Graph) -> Graph:
    """Объединяет T-Box и A-Box в один RDF-граф."""

    graph = Graph()

    for triple in tbox:
        graph.add(triple)

    for triple in abox:
        graph.add(triple)

    print(f"\nОбъединённый граф: {len(graph)} триплетов")

    return graph


def run_reasoning(graph: Graph) -> Graph:
    """Выполняет логический вывод OWL 2 RL."""

    print("\nВыполнение логического вывода OWL 2 RL...")

    DeductiveClosure(
        OWLRL_Semantics,
        axiomatic_triples=False,
        datatype_axioms=False
    ).expand(graph)

    print(f"После логического вывода: {len(graph)} триплетов")

    return graph


def save_graph(graph: Graph) -> None:
    """Сохраняет экспортный RDF-граф в формате Turtle."""

    graph.serialize(
        destination=str(OUTPUT_PATH),
        format="turtle"
    )

    print(f"\nРезультат сохранён: {OUTPUT_PATH}")

def verify_saved_graph() -> Graph:
    """Повторно загружает сохранённый граф и проверяет его корректность."""

    print("\nПроверка сериализованного Turtle-файла...")

    saved_graph = load_graph(OUTPUT_PATH)

    validate_rdf_graph(
        saved_graph,
        "Сериализованный граф с результатами логического вывода"
    )

    return saved_graph


def upload_to_fuseki(graph_path: Path) -> None:
    """Заменяет содержимое именованного графа в Fuseki результатами логического вывода."""

    print("\nПроверка доступности Fuseki...")

    try:
        ping = requests.get(
            f"{FUSEKI_URL}/$/ping",
            auth=AUTH,
            timeout=10
        )

        ping.raise_for_status()

    except requests.RequestException as error:
        raise RuntimeError(
            f"Fuseki недоступен: {error}"
        ) from error

    print("Fuseki доступен.")

    print("\nЗагрузка графа в Fuseki...")

    try:
        response = requests.put(
            UPLOAD_URL,
            data=graph_path.read_bytes(),
            headers={
                "Content-Type": "text/turtle; charset=utf-8"
            },
            auth=AUTH,
            timeout=300
        )

        print(f"HTTP-статус: {response.status_code}")
        print(f"Ответ сервера: {response.text}")

        response.raise_for_status()

    except requests.RequestException as error:
        print(f"\nОшибка загрузки в Fuseki: {error}")
        raise

    print("\nЗагрузка успешно завершена!")
    print(f"Набор данных: {DATASET}")
    print(f"Именованный граф: {GRAPH_URI}")


def main():

    tbox = load_graph(TBOX_PATH)
    abox = load_graph(ABOX_PATH)

    validate_rdf_graph(tbox, "T-Box")
    validate_rdf_graph(abox, "A-Box")


    graph = merge_graphs(tbox, abox)

    validate_rdf_graph(graph, "Объединённый граф")

    graph = run_reasoning(graph)

 
    print(
        f"\nПолный результат OWL 2 RL сохранён в памяти: "
        f"{len(graph)} триплетов"
    )

    export_graph = create_export_graph(graph)

    validate_rdf_graph(
        export_graph,
        "Экспортный граф"
    )

    save_graph(export_graph)

    verified_graph = verify_saved_graph()

    upload_to_fuseki(OUTPUT_PATH)

    print("ИМПОРТ УСПЕШНО ЗАВЕРШЁН")
    print(f"Полный результат OWL 2 RL: {len(graph)} триплетов")
    print(f"Экспортный граф: {len(verified_graph)} триплетов")



if __name__ == "__main__":
    main()