# semverlite

Small, dependency-free semantic versioning for Python 3.9+.

```
python -m semverlite satisfies 1.4.0 "^1.2.3"        # yes
python -m semverlite max-satisfying "~1.2" 1.2.0 1.2.9 1.3.0   # 1.2.9
python -m semverlite desugar "^1.2.3"                 # >=1.2.3 <2.0.0
python -m semverlite sort 1.0.0 1.0.0-rc.1 0.9.9
```

Library:

```python
from semverlite import satisfies, max_satisfying, parse_range
satisfies("1.4.0", "^1.2.3")
```

Range syntax: [docs/RANGES.md](docs/RANGES.md).

Run the tests: `python3 -m unittest discover -s tests`
