"""Expose the canonical repository schema as installed package data."""

from pathlib import Path
import shutil

from setuptools.command.build_py import build_py as _build_py
from setuptools import setup


class build_py(_build_py):
    def run(self):
        super().run()
        canonical = Path(__file__).parent / "schema" / "gclu-graph.schema.json"
        if not canonical.is_file():
            raise RuntimeError(f"canonical graph schema is missing: {canonical}")
        output = Path(self.build_lib) / "gclu_compiler" / "schema" / canonical.name
        output.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(canonical, output)
        self._schema_output = str(output)

    def get_outputs(self, include_bytecode=1):
        outputs = super().get_outputs(include_bytecode)
        schema_output = getattr(self, "_schema_output", None)
        if schema_output is not None:
            outputs.append(schema_output)
        return outputs


setup(cmdclass={"build_py": build_py})
