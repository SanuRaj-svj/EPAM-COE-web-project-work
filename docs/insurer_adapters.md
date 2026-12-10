# Insurer Adapter Architecture

The policy extraction pipeline uses one generic implementation as the default.
Insurer-specific behavior must be isolated behind `InsurerAdapter`.

## Adapter contract

An adapter may supply:

- heading hints;
- clause-number patterns;
- table/header hints.

Adapters must not:

- replace source policy wording;
- infer legal coverage;
- overwrite exact extracted evidence;
- bypass the generic validation pipeline.

## Current status

Only the generic adapter is registered. ICICI Lombard Elevate is the available
documented policy sample. HDFC ERGO, Niva Bupa and Care Health documents are
not present in the repository and have not been evaluated.
