import ast
import io
import json
from pathlib import Path
import sys
import tempfile
import tomllib
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import strict_json
import check_features

BAD = ('{"PRIVATE_KEY":"PRIVATE_VALUE","PRIVATE_KEY":false}',
       '{"outer":[{"PRIVATE_KEY":1,"PRIVATE_KEY":"PRIVATE_VALUE"}]}',
       '{"key":1,"k\\u0065y":2}')
CLEAN = '{"outer":[{"key":1},{"key":2}],"null":null,"number":1.5}'


class UniqueJsonTests(unittest.TestCase):
    def test_recursive_parser_and_stream(self):
        for loader in (strict_json.loads, lambda text: strict_json.load(io.StringIO(text))):
            for document in BAD:
                with self.subTest(document=document), self.assertRaisesRegex(
                        strict_json.DuplicateJsonMember, '^JSON document contains duplicate members$'):
                    loader(document)
            self.assertEqual(loader(CLEAN), json.loads(CLEAN))

    def test_every_script_parse_site_uses_the_strict_parser(self):
        # Exercise the parser selected at every source ingress, including deferred
        # argparse callbacks, without running publication or remote commands.
        count = 0
        for path in Path(__file__).resolve().parents[1].glob('*.py'):
            if path.name == 'strict_json.py':
                continue
            tree = ast.parse(path.read_text())
            for node in ast.walk(tree):
                if not isinstance(node, ast.Attribute) or node.attr not in ('loads', 'load', 'JSONDecoder'):
                    continue
                if not isinstance(node.value, ast.Name) or node.value.id not in ('json', 'strict_json'):
                    continue
                with self.subTest(path=path.name, line=node.lineno):
                    self.assertEqual(node.value.id, 'strict_json')
                    loader = eval(compile(ast.Expression(node), str(path), 'eval'), {'strict_json': strict_json})
                    self.assertEqual(loader(CLEAN), json.loads(CLEAN))
                    for document in BAD:
                        with self.assertRaises(strict_json.DuplicateJsonMember):
                            loader(document)
                    count += 1
        self.assertGreater(count, 30)


