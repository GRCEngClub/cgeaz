# Submission evidence package

The grader cannot log into Azure. This folder is the proof the live pipeline ran.

Capture these files from the running subscription **before** teardown. Do not commit
`plan.json`, `*.tfplan`, or `.terraform/`.

```
submission/
  plans/              human-readable terraform plan per stage
  identities.json     az role assignment list
  reports/            generated POA&M, SAR, and SSP artifacts
  run-history.json    timer run history
  worm-denied.json    the blocked delete
```

## Capture

```bash
mkdir -p submission/plans submission/reports

for stage in 01-foundation 02-activation 03-evidence-store 04-reporting 06-enforcement; do
  terraform -chdir="stages/$stage" plan -no-color -input=false \
    > "submission/plans/${stage}.txt"
done

az role assignment list --all --include-inherited -o json > submission/identities.json
```

Copy the latest objects from the WORM `reports` container into `submission/reports/`.

Write `run-history.json` from Cosmos `runId` / `collectedAt` values and Function
invocation times. Write `worm-denied.json` from the Lab 4 delete that fails with
`BlobImmutableDueToPolicy`.
