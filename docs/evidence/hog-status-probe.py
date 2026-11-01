"""Probe Hog's BuildApp return handling without importing Vitis or creating files."""
import ast
import json
from pathlib import Path
from types import SimpleNamespace

source = Path('/home/george/repos/Hog/Other/Python/VitisUnified/AppCommands.py')
tree = ast.parse(source.read_text())
function = next(node for node in tree.body
                if isinstance(node, ast.FunctionDef) and node.name == 'BuildApp')
results = []
for returned in [0, 1, 2, None, 'SUCCESS', 'FAILURE']:
    app = SimpleNamespace(build=lambda target=None, value=returned: value)
    client = SimpleNamespace(get_component=lambda name: app)
    scope = {
        'PrintInfo': lambda *args: None,
        'PrintError': lambda *args: None,
        'InitVitisWorkspace': lambda path: client,
        'vitis': SimpleNamespace(dispose=lambda: None),
    }
    exec(compile(ast.Module(body=[function], type_ignores=[]), str(source), 'exec'), scope)
    results.append({'vendor_status': returned,
                    'hog_success': scope['BuildApp']('probe', '/tmp/not-created')})
print(json.dumps(results, indent=2))
