# Range syntax

semverlite follows the npm `node-semver` range grammar. Each row shows a range
and the plain comparators it means (`python -m semverlite desugar <range>`
prints the right-hand column).

## X-ranges

| Range     | Means              |
|-----------|--------------------|
| `*`       | `>=0.0.0`          |
| `1`       | `>=1.0.0 <2.0.0`   |
| `1.x`     | `>=1.0.0 <2.0.0`   |
| `1.2`     | `>=1.2.0 <1.3.0`   |
| `>=1.2`   | `>=1.2.0`          |
| `>1.2`    | `>=1.3.0`          |
| `<1.2`    | `<1.2.0`           |
| `<=1.2`   | `<1.3.0`           |

## Tilde

Allows patch-level changes if a minor version is given, minor-level changes if not.

| Range     | Means              |
|-----------|--------------------|
| `~1.2.3`  | `>=1.2.3 <1.3.0`   |
| `~1.2`    | `>=1.2.0 <1.3.0`   |
| `~1`      | `>=1.0.0 <2.0.0`   |
| `~0.2.3`  | `>=0.2.3 <0.3.0`   |

## Caret

Allows changes that do not modify the left-most non-zero element of
`[major, minor, patch]`. For versions `>=1.0.0` that means minor and patch
updates; for `0.x` it means patch updates only; for `0.0.x` it means no updates.
When a component is missing (`^1.2`, `^0.0`, `^0.x`), the left-most *given*
component decides: a missing component counts as a wildcard, not as a zero.

| Range            | Means                        |
|------------------|------------------------------|
| `^1.2.3`         | `>=1.2.3 <2.0.0`             |
| `^0.2.3`         | `>=0.2.3 <0.3.0`             |
| `^0.0.3`         | `>=0.0.3 <0.0.4`             |
| `^1.2.3-beta.2`  | `>=1.2.3-beta.2 <2.0.0`      |
| `^0.0.3-beta`    | `>=0.0.3-beta <0.0.4`        |
| `^1.2`           | `>=1.2.0 <2.0.0`             |
| `^1.x`           | `>=1.0.0 <2.0.0`             |
| `^0.2`           | `>=0.2.0 <0.3.0`             |
| `^0.0`           | `>=0.0.0 <0.1.0`             |
| `^0.0.x`         | `>=0.0.0 <0.1.0`             |
| `^0.x`           | `>=0.0.0 <1.0.0`             |
| `^0`             | `>=0.0.0 <1.0.0`             |

## Hyphen ranges

| Range             | Means               |
|-------------------|---------------------|
| `1.2.3 - 2.3.4`   | `>=1.2.3 <=2.3.4`   |
| `1.2 - 2.3.4`     | `>=1.2.0 <=2.3.4`   |
| `1.2.3 - 2.3`     | `>=1.2.3 <2.4.0`    |
| `1.2.3 - 2`       | `>=1.2.3 <3.0.0`    |

## Prereleases

A prerelease version (`1.2.3-alpha.7`) only satisfies a comparator set if at
least one comparator in that set names a prerelease with the same
`major.minor.patch`. So `>1.2.3-alpha.3` matches `1.2.3-alpha.7` but not
`3.4.5-alpha.9`, and `^1.2.3` never matches `1.3.0-beta`.
