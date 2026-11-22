# Retrieval failure analysis

The known rank-five regression is fixed on exposed material. New cohort contains **0 baseline-reference regressions** and 20 annotated queries with incomplete corrected evidence. Unknown-reference queries: 3. Full coverage alone must not hide these failures.

New baseline-relative regression IDs: `[]`. Conflict-signal losses: `[]`. Relative to legacy linked5, corrected policy loses partial/full reference coverage on `['hotpot-5ae1b1aa5542997283cd223f']`; these are distinct from original-baseline regressions.

The guard only recognizes explicit normalized title links/anchors. It does not prove semantic necessity, eliminate nested aliases, resolve ambiguous entities, guarantee zero-lexical-overlap discovery or protect every unlinked baseline tail. Title mentions can be incidental. This limitation was retained after new outcomes; there was no post-hoc alternative, hidden cap increase or default promotion. Literal quote coverage also cannot measure generated reasoning or safe removal.


Literal diagnosis of missing reference instances: {"positive_rank_not_selected": 30, "quote_outside_ranked100": 1}. Counts are reference instances, not independent tasks. Full quote/rank details are in `failure-mechanisms.json`; this post-evaluation analysis did not change the policy.

All incomplete new annotated cases:

- `hotpot-5a73830d55429908901be2da`: 0.0 → 0.0; tail guard False.
- `hotpot-5a7624b85542992db947372c`: 0.5 → 0.5; tail guard False.
- `hotpot-5a77ba6c55429967ab10524c`: 0.6666666666666666 → 0.6666666666666666; tail guard False.
- `hotpot-5a8c30f6554299240d9c20d1`: 0.5 → 0.5; tail guard False.
- `hotpot-5a8f155e554299458435d54c`: 0.0 → 0.5; tail guard False.
- `hotpot-5a8f38fa55429924144829f5`: 0.0 → 0.5; tail guard False.
- `hotpot-5a9064d05542990a9849360f`: 0.4 → 0.4; tail guard False.
- `hotpot-5ab1e76c554299449642c800`: 0.6666666666666666 → 0.6666666666666666; tail guard False.
- `hotpot-5ab55b0c554299488d4d995e`: 0.3333333333333333 → 0.3333333333333333; tail guard False.
- `hotpot-5ab9587d55429970cfb8ea7e`: 0.5 → 0.5; tail guard False.
- `hotpot-5abe535055429976d4830aea`: 0.0 → 0.0; tail guard False.
- `hotpot-5ac00f795542996f0d89cb16`: 0.25 → 0.25; tail guard True.
- `hotpot-5ac275f155429921a00aaf82`: 0.5 → 0.5; tail guard True.
- `hotpot-5ac38bf355429939154137ba`: 0.5 → 0.5; tail guard False.
- `hotpot-5ac3b0885542995ef918c1f8`: 0.3333333333333333 → 0.3333333333333333; tail guard False.
- `hotpot-5ac4ec9955429924173fb4da`: 0.3333333333333333 → 0.3333333333333333; tail guard False.
- `hotpot-5ae1b1aa5542997283cd223f`: 0.5 → 0.5; tail guard True.
- `hotpot-5ae2cda55542992decbdcdb7`: 0.3333333333333333 → 0.3333333333333333; tail guard True.
- `hotpot-5ae5305b5542990ba0bbb1f5`: 0.5 → 0.5; tail guard False.
- `hotpot-5ae5ffbb5542996de7b71ad4`: 0.5 → 0.5; tail guard False.

`failure-details.json` preserves each question, unmodified reference annotations, selected/ranked IDs, before/after coverage and guard state. `per-task-changes.json` retains all methods' gains and losses. Resource errors remain in raw measurement errors and failure artifacts; failed batches: 0 for the candidate. Existing known historical resource failures are not erased. The no-regression requirement is met on this sample.
