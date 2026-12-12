"""Check the provenance of both slices against immutable upstream snapshots."""

import ast
import hashlib
import urllib.request
from pathlib import Path

FILES = [
    (
        "lm-sys/FastChat/587d5cfa1609a43d192cedb8441cac3c17db105d/fastchat/llm_judge/show_result.py",
        "c96416259853da00935c639051828760a02084a415696f984237ceb172cdc7e0",
        ['df = df[df["score"] != -1]', 'df_3 = df[["model", "score"]].groupby(["model"]).mean()'],
    ),
    (
        "embeddings-benchmark/mteb/b5ae8513b93e43710c629f080e4fbce38d9ca484/mteb/benchmarks/_create_table.py",
        "d925ebd5d7893fa56a6205a8ccd85badcecb12f82bff08e3ca04e70497f13bdc",
        ['overall_subset_mean = detailed_data.groupby("model_name")["score"].mean()'],
    ),
]


def verify():
    for local, (path, digest, snippets) in zip(["fastchat.py", "mteb.py"], FILES, strict=True):
        with urllib.request.urlopen("https://raw.githubusercontent.com/" + path, timeout=30) as fp:
            data = fp.read()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError("upstream checksum mismatch for " + path)
        assignments = {
            ast.dump(n): n.lineno for n in ast.walk(ast.parse(data)) if isinstance(n, ast.Assign)
        }
        lines = [assignments[ast.dump(ast.parse(s).body[0])] for s in snippets]
        expected = [ast.parse(s.replace('"model_name"', '"model"')).body[0] for s in snippets]
        expected[-1] = ast.Return(value=expected[-1].value)
        actual = ast.parse(Path(__file__).with_name(local).read_bytes()).body[-1].body
        if list(map(ast.dump, actual)) != list(map(ast.dump, expected)):
            raise ValueError("local scoring slice drifted: " + local)
        print("verified", path, lines)


if __name__ == "__main__":
    verify()
