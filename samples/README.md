# Official sample files

Put the two sample zips from Canvas here. They are not committed (the course
says not to submit data files), so each teammate downloads them once.

1. On Canvas, go to **Files → Project** and download:
   - `project_config_file_small.zip` (9 peers, 2 seeds, ~2 MB file)
   - `project_config_file_large.zip` (6 peers, 1 seed, ~24 MB file; the demo-sized one)
2. Move both zips into this `samples/` folder **as-is**. Don't unzip or rename them.

The folder should then look like:

```
samples/
  README.md
  project_config_file_small.zip
  project_config_file_large.zip
```

## Testing with them

From the project root:

```
python tools/run_local.py --sample small    # launch all 9 peers, then verify
python tools/run_local.py --sample large    # launch all 6 peers, then verify
```

The zips can't be used directly: their peer folders are named `1001/` instead of
`peer_1001/`, and every peer is on port 6001 on old CISE hostnames. The tools
unpack a copy into `runs/`, rename the folders, and switch every peer to
`localhost` with its own port. The zips themselves are never modified.

To run the peers by hand in separate terminals instead, see
"Testing with the official samples" in the main README.
