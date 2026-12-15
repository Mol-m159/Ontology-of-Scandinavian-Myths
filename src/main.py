from json_loader import load_json_files
from validator import validate_data
from normalizer import normalize_data
from entity_merger import merge_entities
from rdf_converter import convert_to_rdf
from rdf_merger import merge_with_abox
from rdf_exporter import export_graph

import json
from pathlib import Path
from rdflib import Graph
from pyshacl import validate


SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_DIR = SCRIPT_DIR.parent
ONTOLOGY_DIR = PROJECT_DIR / "ontology"
INPUN_DIR = PROJECT_DIR / "data"

TBOX_FILE = ONTOLOGY_DIR / "tbox_norse_mythology.ttl"
ABOX_FILE = ONTOLOGY_DIR / "abox_norse_mythology.ttl"

OUTPUT_FILE = ONTOLOGY_DIR / "abox_norse_mythology_updated.ttl"

JSON_SCHEMA = PROJECT_DIR / "sourse/norse_mythology_json_schema.json"
CONSTRAINTS_FILE = ONTOLOGY_DIR / "causes_constraints.ttl"
VALIDATION_REPORT_FILE = ONTOLOGY_DIR / "shacl_validation_report.ttl"


files = [
    INPUN_DIR / "abox_worlds_fragment.json",
    INPUN_DIR / "abox_fragment_02.json",
    INPUN_DIR / "abox_fragment_03.json",
    INPUN_DIR / "abox_fragment_04.json",
    INPUN_DIR / "abox_fragment_05.json",
    INPUN_DIR / "abox_fragment_06.json",
    INPUN_DIR / "abox_fragment_07.json",
    INPUN_DIR / "abox_heroes_fragment.json",
]


def load_schema(schema_path):
    """Загружает JSON Schema из файла."""
    path = Path(schema_path)

    with path.open("r", encoding="utf-8") as file:
        return json.load(file)

def valid_data(data, schema):
    report = validate_data(
        data,
        schema
    )

    if not report["valid"]:
        print("Обнаружены ошибки:")
        
        for error in report["errors"]:
            print("-", error)
    else:
        print("Данные успешно прошли проверку.")
    
schema = load_schema(JSON_SCHEMA)




loaded_data = load_json_files(files)


print("Загружено сущностей:", len(loaded_data["entities"]))
print("Загружено отношений:", len(loaded_data["relations"]))


valid_data(loaded_data, schema)

normalized_data = normalize_data(
    loaded_data,
    schema
)

valid_data(normalized_data, schema)

merge_data, conflicts = merge_entities(
    normalized_data,
    schema,
    verbose=True, #False
    return_conflicts=True
)

valid_data(merge_data, schema)

rdf_graph = convert_to_rdf(
    merge_data,
    verbose=True
)

merged_graph, report = merge_with_abox(
    abox_path=ABOX_FILE,
    new_graph=rdf_graph,
    tbox_path=TBOX_FILE,
    verbose=True
)


if not CONSTRAINTS_FILE.exists():
    raise FileNotFoundError(
        f"Файл SHACL-ограничений не найден: {CONSTRAINTS_FILE}"
    )

constraints_graph = Graph()
constraints_graph.parse(CONSTRAINTS_FILE, format="turtle")

print(f"Файл ограничений: {CONSTRAINTS_FILE.name}")
print("Проверяется ацикличность отношения :causes...")

conforms, validation_report, validation_text = validate(
    data_graph=merged_graph,
    shacl_graph=constraints_graph,
    inference="none",
    abort_on_first=False,
    allow_infos=True,
    allow_warnings=True,
    meta_shacl=False,
    advanced=True,
    inplace=False,
)

validation_report.serialize(
    destination=str(VALIDATION_REPORT_FILE),
    format="turtle",
)

print(f"Отчёт SHACL сохранён: {VALIDATION_REPORT_FILE}")

if conforms:
    print("[OK] SHACL-проверка пройдена: циклы в :causes не обнаружены.")
else:
    print("[ОШИБКА] SHACL-проверка не пройдена.")
    print("Обнаружены нарушения ограничений:")
    print(validation_text)

    raise ValueError(
        "Граф не прошёл SHACL-валидацию. "
        f"Подробности находятся в {VALIDATION_REPORT_FILE}"
    )


export_report = export_graph(
    graph=merged_graph,
    output_path=OUTPUT_FILE,
    rdf_format="turtle",
    verify=True,
    verbose=True
)
