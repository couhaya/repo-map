# repo-map

Индекс Python-репозитория на Tree-sitter: определения, imports, вызовы, запросы к приближенному
call graph и карта изменений `impact` между двумя коммитами.

## Запуск

Нужен только [uv](https://docs.astral.sh/uv/getting-started/installation/). Версии зафиксированы
в `uv.lock` (Python 3.12, tree-sitter 0.25.2).

```bash
uv sync
uv run repo-map --help
```

Для запросов на FastAPI клонируйте его рядом с проектом, на зафиксированный коммит:

```bash
cd ..
git clone https://github.com/fastapi/fastapi.git
git -C fastapi checkout 95f8322
cd repo-map
```

`--root` указывает на каталог пакета (`../fastapi/fastapi`), а не на корень клона.
Весь вывод это один JSON в stdout.

Команда `impact` читает коммиты из объектов Git и не зависит от того, какой коммит сейчас
выбран в клоне, но нужные коммиты в нем должны быть: `git -C ../fastapi fetch origin`
(для неглубокого клона `fetch --unshallow origin`).

## Запросы

```bash
# где определен символ (учитывает imports и re-export): fastapi.FastAPI -> fastapi.applications.FastAPI
uv run repo-map definition fastapi.FastAPI --root ../fastapi/fastapi

# где символ импортируется и вызывается
uv run repo-map references fastapi.openapi.utils.get_openapi --root ../fastapi/fastapi

# какие функции, методы, классы или модули вызывают символ
uv run repo-map callers fastapi.openapi.utils.get_openapi --root ../fastapi/fastapi

# что вызывает метод: внутренние цели, внешние вызовы (external) и неразрешенные (unresolved)
uv run repo-map callees fastapi.applications.FastAPI.openapi --root ../fastapi/fastapi

# кратчайший путь в приближенном call graph (null, если пути нет)
uv run repo-map path fastapi.applications.FastAPI.openapi fastapi.openapi.utils.get_openapi_path --root ../fastapi/fastapi
```

Последний запрос возвращает путь
`FastAPI.openapi -> fastapi.openapi.utils.get_openapi -> fastapi.openapi.utils.get_openapi_path`.

Ошибки: неизвестный символ дает пустой stdout, сообщение `repo-map: unknown symbol: ...` в stderr
и код выхода 1; неверные аргументы дают код 2.

## Карта изменений (`impact`)

```bash
uv run repo-map impact --root ROOT --base BASE --head HEAD [--html FILE]
```

Команда сравнивает две ревизии пакета прямо из объектов Git, не переключая рабочую копию. Поэтому
пакет может отсутствовать в рабочей копии или в одной из ревизий. `BASE` и `HEAD` принимают хеши,
теги, ветки и другие имена ревизий.

Она находит добавленные (`added`), измененные (`modified`) и удаленные (`removed`) определения,
добавляет их вызывающих на глубину до 2 (`context`) и печатает один JSON-объект. С флагом `--html`
тот же JSON выводится в stdout, а отчет записывается в указанный файл: автономная интерактивная
карта, которая работает локально без сети. Фрагменты кода берутся из Git, из той ревизии, к которой
относится узел.

### Публичные проверки на FastAPI

Отчет по PR #14463 (изменение в `get_openapi_path`):

```bash
uv run repo-map impact --root ../fastapi/fastapi \
  --base 6ab68c62b86c5d222659a37cb2abbd4a52136a94 \
  --head 08dad5c69fbeac83616226b4d56b6c79b8683767 \
  --html impact.html
```

Отчет по PR #16076 (удалена функция `get_flat_dependant`):

```bash
uv run repo-map impact --root ../fastapi/fastapi \
  --base 87095aa581bdd0439c68ac0ec8744f1cb6e0b8df \
  --head 7bcb78d10d818b05791a34b41d6e84f0e8871013 \
  --html impact-removed.html
```

### Свой PR для защиты: FastAPI PR #97 «Additional Responses»

- PR: https://github.com/fastapi/fastapi/pull/97
- `BASE`: `c59ddc8a24a6f45dcef5731b093154b49258044e`, версия до слияния (первый родитель merge-коммита)
- `HEAD`: `ad471307e2be2b4cc668ac0bbc336055a6dc55a5`, merge-коммит PR

```bash
uv run repo-map impact --root ../fastapi/fastapi \
  --base c59ddc8a24a6f45dcef5731b093154b49258044e \
  --head ad471307e2be2b4cc668ac0bbc336055a6dc55a5 \
  --html impact-pr97.html
```

Diff затрагивает четыре файла пакета: `fastapi/applications.py`, `fastapi/openapi/utils.py`,
`fastapi/routing.py` и `fastapi/utils.py`.

**Какой вызов нашел по карте.** `get_openapi_path` (`fastapi/openapi/utils.py`) и
`get_flat_models_from_routes` (`fastapi/utils.py`) изменены в PR. Их общий вызывающий
`fastapi.openapi.utils.get_openapi` в PR не менялся, поэтому он узел `context` глубины 1.
Выше по цепочке стоит `fastapi.applications.FastAPI.openapi`, `context` глубины 2:
`FastAPI.openapi -> get_openapi -> get_openapi_path` и `get_openapi -> get_flat_models_from_routes`.
Эти вызовы находятся за пределами правки, но получают ее последствия.

**Что проверил бы на ревью.**

- `get_flat_models_from_routes` теперь собирает модели и из `route.response_fields`. Нужно
  убедиться, что они попадают в `definitions`, на которые ссылается новый код в `get_openapi_path`.
- Схема, которую строит `FastAPI.openapi`, не должна меняться для маршрутов без `responses`.
- Ключи `responses` могут быть и числом, и строкой (`Dict[Union[int, str], ...]`): их нужно
  одинаково сериализовать в OpenAPI.

## Формат JSON

Запросы `definition`, `references`, `callers`, `callees` и `path` выводят формат из условия первой
практики без дополнительных полей.

`impact` выводит один объект:

| поле | значение |
|---|---|
| `schema_version` | `1` |
| `base`, `head` | полные хеши коммитов |
| `nodes` | измененные определения и вызывающие узлы |
| `edges` | пары `from` и `to` с идентификаторами узлов, от вызывающего к вызываемому в одном коммите |

Поля узла: `id`, `qualified_name`, `kind`, `change` (`added`, `modified`, `removed`, `context`),
`revision` (`base` или `head`), `file`, `line`, `depth` (`0`, `1` или `2`) и
`snippet` (`line` и `text`). Идентификаторы и порядок массивов одинаковы при повторном запуске на
тех же коммитах.

Коды выхода `impact`:

| ситуация | stdout | stderr | код |
|---|---|---|---|
| успех (пустой diff дает пустые `nodes` и `edges`) | один JSON | пусто | 0 |
| неизвестная ревизия, ошибка чтения Git или записи HTML | пусто | сообщение | 1 |
| неверные аргументы, `--root` вне Git-репозитория, путь пакета не каталог ни в одной ревизии | пусто | сообщение | 2 |

## Устройство

| модуль | что делает |
|---|---|
| `symbols.py` | модули, классы, функции и методы с qualified names |
| `imports.py` | шесть форм import, относительные импорты разворачиваются в абсолютные имена |
| `calls.py` | call sites, области видимости и разрешение вызова (`internal` / `external` / `unresolved`) |
| `index.py` | таблица привязок imports, разрешение имен и re-export, сбор references |
| `graph.py` | call graph на NetworkX: callers, callees, кратчайший путь |
| `impact.py` | сравнение ревизий Git, поиск `added` / `modified` / `removed`, вызывающие `context`, JSON и HTML-отчет |

## Спецификации OpenSpec

Актуальные спецификации лежат в `openspec/specs/`, архивы изменений `add-impact-report` и
`show-removed-definitions` в `openspec/changes/archive/`. Замечания к черновику второго пакета
записаны в `REVIEW.md`.

## Проверки

```bash
uv run pytest -q
uv run pytest -q -m fastapi                                   # публичные smoke tests первой практики, нужен ../fastapi
uv run pytest -q -rs checks/test_impact.py -k 'not part1'     # публичные проверки impact, полный набор части 2.2
uv run pytest -q checks/test_impact.py -k test_regression_removed_base_context  # регрессия: обход BASE и ревизии сниппетов
uv run pytest -q -rs checks/test_impact.py -k 'not removed'   # набор части 2.1 (без удаленных определений)
uv run ruff check .
uv run ruff format --check .
openspec validate --all --strict --no-interactive
```
