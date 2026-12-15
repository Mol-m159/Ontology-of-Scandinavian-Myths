
from pathlib import Path

from rdflib import Graph, Namespace
from rdflib.namespace import RDF
from owlrl import DeductiveClosure, OWLRL_Semantics
from pyshacl import validate


SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_DIR = SCRIPT_DIR.parent

ONTOLOGY_DIR = PROJECT_DIR / "ontology"

TBOX_FILE = ONTOLOGY_DIR / "tbox_norse_mythology.ttl"
ABOX_FILE = ONTOLOGY_DIR / "abox_norse_mythology.ttl"
CONSTRAINTS_FILE = ONTOLOGY_DIR / "causes_constraints.ttl"

OUTPUT_FILE = ONTOLOGY_DIR / "abox_norse_mythology_inferred.ttl"
VALIDATION_REPORT_FILE = ONTOLOGY_DIR / "causes_validation_report.ttl"


N = Namespace("http://example.org/norse-mythology#")


graph = Graph()

graph.parse(TBOX_FILE, format="turtle")
graph.parse(ABOX_FILE, format="turtle")

print("=" * 60)
print("СЕМАНТИЧЕСКИЙ ВЫВОД: СКАНДИНАВСКАЯ МИФОЛОГИЯ")
print("=" * 60)

print(f"\nT-Box: {TBOX_FILE.name}")
print(f"A-Box: {ABOX_FILE.name}")

initial_triples = set(graph)

print(f"\nКоличество исходных триплетов: {len(initial_triples)}")


triples_before_reasoning = set(graph)


print("\nЗапуск OWL 2 RL Reasoner...")

DeductiveClosure(OWLRL_Semantics).expand(graph)

print("Семантический вывод завершён.")


print("\\nПРОВЕРКА SHACL-ОГРАНИЧЕНИЙ")
print("-" * 60)

if not CONSTRAINTS_FILE.exists():
    raise FileNotFoundError(
        f"Файл SHACL-ограничений не найден: {CONSTRAINTS_FILE}"
    )

constraints_graph = Graph()
constraints_graph.parse(CONSTRAINTS_FILE, format="turtle")

print(f"Файл ограничений: {CONSTRAINTS_FILE.name}")
print("Проверяется ацикличность отношения :causes...")

conforms, validation_report, validation_text = validate(
    data_graph=graph,
    shacl_graph=constraints_graph,
    inference="none",
    abort_on_first=False,
    allow_infos=True,
    allow_warnings=True,
    meta_shacl=False,
    advanced=True,
    inplace=False,
)

if conforms:
    print("[OK] SHACL-проверка пройдена: циклы в :causes не обнаружены.")
else:
    print("[ОШИБКА] SHACL-проверка не пройдена.")
    print("Обнаружены нарушения ограничений:")
    print(validation_text)

validation_report.serialize(
    destination=str(VALIDATION_REPORT_FILE),
    format="turtle",
)
print(f"Отчёт SHACL сохранён: {VALIDATION_REPORT_FILE}")

if not conforms:
    raise ValueError(
        "Граф не прошёл SHACL-валидацию. "
        f"Подробности находятся в {VALIDATION_REPORT_FILE}"
    )

inferred_triples = set(graph) - triples_before_reasoning

relevant_inferences = [
    triple
    for triple in inferred_triples
    if str(triple[0]).startswith(str(N))
]

print("\nРЕЗУЛЬТАТЫ ВЫВОДА")
print("-" * 60)

print(f"Исходных триплетов: {len(initial_triples)}")
print(f"После Reasoner: {len(graph)}")
print(f"Всего новых триплетов: {len(inferred_triples)}")
print(f"Новых фактов онтологии: {len(relevant_inferences)}")



print("\nНОВЫЕ ВЫВЕДЕННЫЕ ФАКТЫ")
print("-" * 60)

for subject, predicate, obj in sorted(
    relevant_inferences,
    key=lambda triple: tuple(map(str, triple))
):
    print(f"{subject.n3(graph.namespace_manager)}")
    print(f"    {predicate.n3(graph.namespace_manager)}")
    print(f"    {obj.n3(graph.namespace_manager)}")
    print()


checks = [
    (
        "Один является персонажем",
        (N.Odin, RDF.type, N.Character)
    ),
    (
        "Один является мифологической сущностью",
        (N.Odin, RDF.type, N.MythologicalEntity)
    ),
    (
        "Гунгнир является артефактом",
        (N.Gungnir, RDF.type, N.Artifact)
    ),
    (
        "Гунгнир является мифологической сущностью",
        (N.Gungnir, RDF.type, N.MythologicalEntity)
    ),
    (
        "Вили является ребёнком Бора (обратное свойство)",
        (N.Vili, N.childOf, N.Bor)
    ),
    (
        "Ве является ребёнком Бора (обратное свойство)",
        (N.Ve, N.childOf, N.Bor)
    ),
    (
        "Один является ребёнком Бора (обратное свойство)",
        (N.Odin, N.childOf, N.Bor)
    )
]

print("\nПРОВЕРКА СЕМАНТИЧЕСКОГО ВЫВОДА")
print("-" * 60)

for description, triple in checks:
    result = triple in graph

    status = "OK" if result else "НЕ ВЫВЕДЕНО"

    print(f"[{status}] {description}")



queries = {
    "Противостояние групп и их участников": """
        PREFIX : <http://example.org/norse-mythology#>

        SELECT DISTINCT ?group1 ?member1 ?group2 ?member2
        WHERE {
            ?group1 a :Group .
            ?group2 a :Group .
            ?group1 :opposes ?group2 .
            ?member1 :memberOf ?group1 .
            ?member2 :memberOf ?group2 .
        }
    """,

    "Персонажи, участвующие в одном событии": """
        PREFIX : <http://example.org/norse-mythology#>

        SELECT DISTINCT ?character1 ?character2 ?event
        WHERE {
            ?character1 :participatesIn ?event .
            ?character2 :participatesIn ?event .
            FILTER(?character1 != ?character2)
        }
    """,

    "Божества и принадлежащие им артефакты": """
        PREFIX : <http://example.org/norse-mythology#>
        PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>

        SELECT DISTINCT ?deity ?artifact ?artifactClass ?myth
        WHERE {
            ?deity a :Deity .
            ?deity :owns ?artifact .
            ?artifact rdf:type ?artifactClass .

            VALUES ?artifactClass {
                :Weapon
                :Artifact
            }

            OPTIONAL {
                ?artifact :appearsIn ?myth .
            }
        }
    """,

    "Места и их принадлежность мирам": """
        PREFIX : <http://example.org/norse-mythology#>
        PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>

        SELECT DISTINCT ?location ?locationType ?world ?worldType
        WHERE {
            ?location :locatedIn ?world .
            ?location rdf:type ?locationType .
            ?world rdf:type ?worldType .

            VALUES ?locationType {
                :Location
                :Place
            }

            VALUES ?worldType {
                :World
                :Place
            }
        }
    """,

    "Родственные отношения с учётом обратных свойств": """
        PREFIX : <http://example.org/norse-mythology#>
        PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>

        SELECT DISTINCT ?parent ?parentType ?child ?childType
        WHERE {
            ?parent :parentOf ?child .
            ?child :childOf ?parent .

            ?parent rdf:type ?parentType .
            ?child rdf:type ?childType .

            VALUES ?parentType {
                :Deity
                :Character
            }

            VALUES ?childType {
                :Deity
                :Character
            }
        }
    """,

    "Связи сущностей с мифом": """
        PREFIX : <http://example.org/norse-mythology#>

        SELECT DISTINCT ?entity ?relation ?myth
        WHERE {
            {
                ?entity :appearsIn ?myth .
                BIND("appearsIn" AS ?relation)
            }
            UNION
            {
                ?entity :describes ?myth .
                BIND("describes" AS ?relation)
            }
        }
    """
}



print("\n" + "=" * 60)
print("РАСШИРЕННАЯ ПРОВЕРКА СЕМАНТИЧЕСКОГО ВЫВОДА")
print("=" * 60)

for title, query in queries.items():

    print(f"\nЗАПРОС: {title}")
    print("-" * 60)

    results = graph.query(query)

    count = 0

    for row in results:
        count += 1
        print(" | ".join(
            str(value).split("#")[-1]
            for value in row
        ))

    print(f"\nНайдено результатов: {count}")



graph.serialize(
    destination=str(OUTPUT_FILE),
    format="turtle"
)

print("\n" + "=" * 60)
print("РЕЗУЛЬТАТ СОХРАНЁН")
print(OUTPUT_FILE)
print("=" * 60)
