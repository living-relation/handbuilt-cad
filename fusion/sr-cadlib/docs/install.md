# Install

SR CADLib is a library, not a Fusion add-in. Do not add it in the Scripts and Add-Ins dialog. An agent loads it from a Fusion MCP `execute_python` script (or the script runner) after the repo is on the Python path.

## Requirements

- Autodesk Fusion
- A local clone of handbuilt-cad (handbuilt-cad setup makes it; the library is in `fusion/sr-cadlib/`)

## Put the library on the path

The library ships inside the handbuilt-cad clone on the machine that runs Fusion (the session hook names that clone as `CAD_HOME`). In the script the agent sends to Fusion, insert the library folder before importing:

```python
import sys
sys.path.insert(0, "/path/to/handbuilt-cad/fusion/sr-cadlib")  # replace with the local clone path
import sr_cadlib as cad
```

Optional, for a persistent install in that machine's Python:

```
pip install -e /path/to/handbuilt-cad/fusion/sr-cadlib
```

Confirm:

```python
import sr_cadlib as cad
print(cad.MM, cad.IN)
```

`MM` and `IN` work without Fusion. Calls that build or save geometry need Fusion to be running.

## Uninstall

Remove the folder from `sys.path` (or uninstall the editable package). The library goes away with the handbuilt-cad clone.

## Next

[Usage](usage.md)
