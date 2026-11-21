"""Execute named notebooks with this Python environment and save completed outputs.

Example: python scripts/run_notebooks.py 13 14
Requires requirements-notebooks.txt. Notebooks run from the repository root.
The original file is replaced only after every cell finishes successfully.
"""

import argparse
import json
from pathlib import Path
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]


def run_notebook(path, timeout=1800):
    import nbformat
    from nbclient import NotebookClient
    from jupyter_client import KernelManager
    from jupyter_client.kernelspec import KernelSpecManager

    path = Path(path).resolve()
    notebook = nbformat.read(path, as_version=4)
    with tempfile.TemporaryDirectory(prefix="midnight-theater-kernel-") as directory:
        spec = Path(directory) / "midnight-theater"
        spec.mkdir()
        (spec / "kernel.json").write_text(json.dumps({
            "argv": [sys.executable, "-m", "ipykernel_launcher", "-f", "{connection_file}"],
            "display_name": "Midnight Theater", "language": "python",
        }), encoding="utf-8")
        manager = KernelManager(kernel_name="midnight-theater",
                                kernel_spec_manager=KernelSpecManager(kernel_dirs=[directory]))
        client = NotebookClient(notebook, km=manager, timeout=timeout,
                                resources={"metadata": {"path": str(ROOT)}})
        try:
            client.execute()
        finally:
            if manager.has_kernel:
                manager.shutdown_kernel(now=True)
        temporary = path.with_suffix(".ipynb.tmp")
        nbformat.write(notebook, temporary)
        temporary.replace(path)
    print(f"Executed and saved {path.relative_to(ROOT)}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("notebooks", nargs="+", help="Notebook numbers (13) or repository paths")
    parser.add_argument("--timeout", type=int, default=1800, help="Timeout per cell in seconds")
    args = parser.parse_args()
    for value in args.notebooks:
        if value.isdigit():
            matches = sorted((ROOT / "notebooks").glob(f"{int(value):02d}_*.ipynb"))
            if len(matches) != 1:
                parser.error(f"Expected one notebook for {value}, found {len(matches)}")
            path = matches[0]
        else:
            path = ROOT / value
        run_notebook(path, args.timeout)


if __name__ == "__main__":
    main()
