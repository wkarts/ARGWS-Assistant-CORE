"""Inventory native FastAPI routes, including routes hidden from OpenAPI.

Call inventory(app, application, source_root, revision) from a disposable host.
This does not execute handlers and never marks a route as proven from its existence.
"""
from __future__ import annotations
import ast
import hashlib
import inspect
import json
import textwrap
from pathlib import Path


def inventory(app, application, source_root, revision):
    from fastapi.routing import APIRoute, APIWebSocketRoute
    from fastapi.openapi.utils import get_openapi
    root = Path(source_root).resolve()
    result = []
    routes = []
    for route in app.routes:
        if hasattr(route, 'effective_route_contexts'):
            # Recent FastAPI versions preserve included routers lazily. Materialize
            # metadata with the effective prefix and native dependencies, no calls.
            for context in route.effective_route_contexts():
                if isinstance(context.original_route, APIRoute):
                    routes.append(APIRoute(context.path, context.endpoint, methods=list(context.methods),
                        dependencies=context.dependencies, response_model=context.response_model, name=context.name,
                        openapi_extra=context.openapi_extra))
                elif isinstance(context.original_route, APIWebSocketRoute):
                    routes.append(context.starlette_route)
        else: routes.append(route)
    for route in routes:
        if not isinstance(route, (APIRoute, APIWebSocketRoute)):
            continue
        try:
            code = textwrap.dedent(inspect.getsource(route.endpoint))
            source = str(Path(inspect.getsourcefile(route.endpoint)).resolve().relative_to(root))
            line = inspect.getsourcelines(route.endpoint)[1]
            tree = ast.parse(code)
        except (OSError, TypeError, ValueError):
            code, source, line, tree = '', route.endpoint.__module__, 0, ast.parse('')
        permissions = sorted({arg.value for node in ast.walk(tree) if isinstance(node, ast.Call)
            and ((isinstance(node.func, ast.Name) and node.func.id in {'require', 'require_permission'})
                 or (isinstance(node.func, ast.Attribute) and node.func.attr == 'require'))
            for arg in node.args if isinstance(arg, ast.Constant) and isinstance(arg.value, str)})
        # Hidden portal aliases retain their own paths and native dependencies.
        schema = {}
        if isinstance(route, APIRoute):
            old = route.include_in_schema
            try:
                route.include_in_schema = True
                schema = get_openapi(title=application, version='inventory', routes=[route])
            finally:
                route.include_in_schema = old
        for method in sorted(getattr(route, 'methods', {'WEBSOCKET'}) or ()):
            key = method + ' ' + route.path
            operation = schema.get('paths', {}).get(route.path, {}).get(method.lower(), {})
            result.append({
                'id': application + '.' + hashlib.sha256(key.encode()).hexdigest()[:20],
                'application': application, 'module': route.endpoint.__module__.removeprefix('app.'),
                'method': method, 'path': route.path, 'handler': route.endpoint.__qualname__,
                'source': source, 'line': line, 'source_sha256': hashlib.sha256(code.encode()).hexdigest(),
                'revision': revision, 'permissions': permissions,
                'native_guards': [dep.call.__module__ + '.' + dep.call.__name__ for dep in route.dependant.dependencies
                                  if hasattr(dep.call, '__name__')],
                'schema': operation, 'definitions': schema.get('components', {}).get('schemas', {}),
                'risk': 'unreviewed', 'query': False, 'preview': False, 'execution': False,
                'confirmation': 'unreviewed', 'reversal': 'unreviewed', 'evidence': [],
                'state': 'faltante',
                'reason': 'Rota nativa inventariada; existência da API e testes manuais não comprovam integração pelo agente.',
            })
    return sorted(result, key=lambda item: (item['module'], item['path'], item['method']))


def save(rows, target):
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps({'inventory_version': 1, 'operations': rows}, ensure_ascii=False, indent=2) + '\n')
    md = ['# Matriz de operações nativas', '',
          'A existência de uma rota não comprova cobertura do assistente. Cada estado requer evidência na revisão entregue.', '',
          '| Aplicação | Módulo | Operação nativa | Permissão / risco | Consulta / prévia / execução | Confirmação / reversão | Evidência | Estado |',
          '|---|---|---|---|---|---|---|---|']
    for row in rows:
        md.append('| ' + ' | '.join([row['application'], row['module'], f"`{row['method']} {row['path']}`",
            ', '.join(row['permissions']) or 'Guarda nativa; a revisar', 'Não comprovadas',
            'A revisar', f"{row['source']}:{row['line']}", row['state']]) + ' |')
    target.with_suffix('.md').write_text('\n'.join(md) + '\n')
