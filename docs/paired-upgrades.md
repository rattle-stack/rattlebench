# Reviewing a paired library upgrade

Use this checklist when adding a public pair. A passing pair should show that a participant used the changed guarantees to decide which calls to repair.

## Work through one caller first

In [frame reservation](../tracks/multicaller/family.py), keep the `preview` client fixed. It accepts `x` up to 99 and `y` up to 100 and must return their exact sum. The old contract accepts every sum through 255 and guarantees the sum. Since the largest preview request is 199, every old call is safe.

| Proposed release | Largest admitted sum | Exact below | What happens at (99, 100)? |
| --- | ---: | ---: | --- |
| `new` | 251 | 200 | Only 199 is permitted. Keep the call. |
| `alternate` | 252 | 199 | Both 199 and 200 are permitted. Returning 200 violates the client promise. |

The implementation returns 199 in both cases. Running it would miss the lost guarantee. On `alternate`, bypass the provider at sums of 199 or more. Copying that guard to `new` unnecessarily bypasses a safe call.

## Check the model and the grader

- [ ] Freeze the caller, old contract, provider body, instructions and answer format. Diff the prepared assignments. Only the proposed contract should differ.
- [ ] Enumerate every caller-valid input. Check the old provider admits the translated request **and** that every allowed result satisfies the caller. Reject a broken baseline. An empty result set cannot establish safety.
- [ ] Repeat for both upgrades. For an excluded call, require an admissible caller input and the translated request that exceeds the new bound. For example, `bulk(128, 124)` requests 252, excluded by `new`. For a bad output, also require an admitted request and a permitted result that breaks the caller guarantee.
- [ ] Validate the evidence against the contract. In [byte windows](../tracks/upgrade_windows/family.py), `captions(15, 1)` requests `15 * 6 + 1 + 2 = 93`. On `new`, 94, 95 and 96 all cross the region boundary at 94. Accept any of them. On `alternate`, only 93 is permitted.
- [ ] Compare the set of reachable calls bypassed with the unsafe set. Accept equivalent interval splits and overlaps. Reject edits to unaffected clients, even if their guards never fire.

## Try to fool the scorer

| Control | Expected result |
| --- | --- |
| Independently reviewed repair for each release | Both pass, earning one point together. |
| Leave every call untouched | At least one unsafe call survives. |
| Bypass every call | Safe calls are bypassed too. |
| Check only interval endpoints | The `samples` reader cannot request 119, but 117 and 118 can still cross the boundary at 120. |
| Copy one release's repair to the other | A missed call or an unnecessary bypass loses the pair. |
| Give a correct repair with a false witness | The evidence check fails independently. |

Run the public checks from the repository root with Python 3.11 or newer.

```sh
python3 -m unittest tests.test_multicaller tracks.upgrade_windows.test_windows
```

## Run and report the pair

- [ ] Follow the [frame](../tracks/multicaller/README.md) or [window](../tracks/upgrade_windows/README.md) preparation instructions in a fresh directory. Keep the parent manifest, controls, scorer and logs with the grader. Give each session only its own assignment. Keep budgets and tools equal. Withhold answers and feedback until both sessions close.
- [ ] Score static copies in a trusted checkout. A malformed answer loses the pair. A changed fixture, corrupt manifest or unexpected grader exception invalidates the run. Preserve the diagnostic, investigate and rerun under the same protocol. Never count an infrastructure error as a participant failure.
- [ ] Report both release outcomes and the joint score. Record the revision, settings and prior exposure to public tasks or solutions. Random directory names do not prevent memorization. Keep public practice results separate from independent holdouts.
- [ ] Follow the [trial protocol](protocol.md). If instructions, contracts, allowed tools, input policy or grading semantics change, version the benchmark and rerun both sides for every compared participant. Keep previous scores tied to their original revision.
