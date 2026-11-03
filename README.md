# repo-map

Индекс Python-репозитория на Tree-sitter: определения, imports, вызовы и пять запросов
к приближенному call graph.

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

## Формат JSON

Формат из условия, без дополнительных полей.

## Устройство

| модуль | что делает |
|---|---|
| `symbols.py` | модули, классы, функции и методы с qualified names |
| `imports.py` | шесть форм import, относительные импорты разворачиваются в абсолютные имена |
| `calls.py` | call sites, области видимости и разрешение вызова (`internal` / `external` / `unresolved`) |
| `index.py` | таблица привязок imports, разрешение имен и re-export, сбор references |
| `graph.py` | call graph на NetworkX: callers, callees, кратчайший путь |

## Проверки

```bash
uv run pytest -q
uv run pytest -q -m fastapi   # публичные smoke tests, нужен ../fastapi
uv run ruff check .
uv run ruff format --check .
```
