# Bug: caret ranges on 0.x versions let breaking releases through

One of our users pinned a dependency with `^0.2.1` and our resolver handed them
`0.3.0`, which broke their build:

```
$ python3 -m semverlite max-satisfying "^0.2.1" 0.2.1 0.2.5 0.3.0
0.3.0
```

It should print `0.2.5`. Below 1.0.0 a minor bump is a breaking change, and
`docs/RANGES.md` already says how `^` is supposed to work (it follows npm's
rules). The code just doesn't do what the doc says.

Please fix caret ranges so they behave exactly as `docs/RANGES.md` describes,
including the partial forms in that table (`^1.2`, `^0.2`, `^0.0`, `^0.x`, `^0`
and so on) and caret ranges on prerelease versions. `desugar` output should
match the right-hand column of the table. Don't change how any other kind of
range behaves.

Constraints: Python 3.9, standard library only. Existing tests run with
`python3 -m unittest discover -s tests`. Add tests for what you fix.
