# Team workflow

## Branches

```
main                         final, graded code. Only Evan merges into it, only from dev.
  └── dev                    integration + testing. Only Evan merges into it.
        ├── feature/<name>-<part>     one branch per person per part
        ├── feature/<name>-<part>
        └── ...
```

Rules:
- **Never push directly to `main` or `dev`.** All changes arrive through pull requests.
- Each person works on their own `feature/...` branch, created from `dev`.
- Pull requests go into **`dev`** (it is the default branch, so GitHub picks it automatically).
- Evan reviews every pull request and is the only one who merges.
- When `dev` is tested and stable, Evan opens a pull request from `dev` into `main`.

Branch names: `feature/<your first name>-<part>`, lowercase, e.g. `feature/evan-config-storage`.

## Who owns what

| Person | Current part | Branch |
|---|---|---|
| Evan Lowther | TODO | |
| Zarraf Rayan | TODO | |
| Labib Hossain | TODO | |
| Lauren Hylan | TODO | |

The modules for Stage 1 (see "Progress checklist" in the README) don't depend on each other,
so they split well: config + storage, logger, messages + bitfield, and `peerProcess.main`/`__init__`.

## Day-to-day (teammates)

Start a new part:
```
git checkout dev
git pull
git checkout -b feature/<name>-<part>
```

Work and save progress (commit often):
```
git add <files>
git commit -m "Implement load_common and load_peers"
git push -u origin feature/<name>-<part>     # first push; later just `git push`
```

Pick up changes others merged into dev while you work:
```
git pull origin dev
```

When your part is done and its tests pass:
```
python -m py_compile *.py
python -m pytest tests/test_<module>.py
```
Then open a pull request into `dev`, either on GitHub ("Compare & pull request") or with
`gh pr create --base dev`. Fill in the template. GitHub automatically requests Evan's review and runs the tests.

After it is merged:
```
git checkout dev
git pull
git branch -d feature/<name>-<part>
```

## Reviewing and merging (Evan)

Review a teammate's PR:
```
gh pr checkout <number>          # test the branch locally
python -m pytest tests/ -q
python tools/run_local.py --peers 3
```
Then approve and merge it into `dev` on GitHub ("Squash and merge" keeps dev's history clean).

Promote `dev` to `main` once a stage is tested:
```
gh pr create --base main --head dev --title "Stage N: <summary>"
```
Merge it with "Create a merge commit" so main keeps the full history.

## Automatic tests

Every pull request into `dev` or `main` runs `.github/workflows/tests.yml`: it compiles
everything and runs pytest. Until every module is implemented, tests for unfinished modules
will fail. That is expected. What matters is that the tests for the modules in the PR pass.
